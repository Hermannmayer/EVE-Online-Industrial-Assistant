"""估价单行指标计算、精炼估值、蓝图制造利润折算与汇总函数（自 estimate_calc.py 拆分）。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.container import get_container
from core.logger import log
from services.industry import plan_service
from services.infra import user_settings


@dataclass(frozen=True, slots=True)
class EstimateRowInput:
    """单行估价指标计算的规范化输入参数。"""

    row_index: int
    type_id: int | None
    name: str
    raw_name: str
    en_name: str
    qty: int
    unit_volume: float
    portion_size: int
    sell_price: float
    buy_price: float
    discount: float
    custom_price: float | None
    me: int
    te: int
    selected: bool
    hub: str
    skills: dict[str, int]
    refine_params: dict[str, Any]
    char_name: str = ""
    is_blueprint: bool = False
    is_bpc: bool = False
    runs: int = 0
    merged_count: int = 1
    source_format: str = "hangar"


def _calc_blueprint_mfg_metrics(
    type_id: int,
    *,
    me: int,
    te: int,
    runs: int,
    hub: str,
    char_name: str,
) -> tuple[float | None, float | None]:
    """为蓝图行估算制造成本与预计利润；找不到制造产物或缺少价格数据时返回 `(None, None)`。"""
    try:
        bp_prod = get_container().db.query_one(
            "bp",
            "SELECT product_type_id FROM blueprint_products WHERE blueprint_type_id = ? AND activity = 'manufacturing' LIMIT 1",
            (int(type_id),),
        )
        if not bp_prod or not bp_prod[0]:
            return None, None
        product_tid = int(bp_prod[0])
        ps = user_settings.get_price_settings()
        eff_runs = max(1, int(runs or 1))
        metrics = plan_service.calculate_plan_metrics(
            {
                "product_type_id": product_tid,
                "runs": eff_runs,
                "parallels": 1,
                "me": me,
                "te": te,
                "mat_hub": hub or ps.get("mat_hub") or "Jita",
                "sell_hub": hub or ps.get("prod_hub") or "Jita",
                "char_name": char_name,
            },
            char_name=char_name,
            mat_price_type=str(ps.get("mat_price_type") or "tiered"),
            prod_price_type=str(ps.get("prod_price_type") or "sell"),
            mat_mult=float(ps.get("mat_mult") or 1.0),
            prod_mult=float(ps.get("prod_mult") or 1.0),
        )
        if not isinstance(metrics, dict):
            return None, None
        raw_cost = metrics.get("material_cost", metrics.get("total_cost"))
        raw_profit = metrics.get("profit", metrics.get("net_profit"))
        mfg_cost = round(float(raw_cost), 2) if raw_cost is not None else None
        mfg_profit = round(float(raw_profit), 2) if raw_profit is not None else None
        return mfg_cost, mfg_profit
    except Exception:
        log.debug("估价计算蓝图制造利润失败 bp_tid=%s", type_id, exc_info=True)
        return None, None


def _calc_row_refine(
    type_id: int,
    qty: int,
    *,
    discount: float,
    hub: str,
    skills: dict[str, int],
    refine_params: dict[str, Any],
) -> tuple[float | None, float | None, bool, str, bool]:
    """调用 `RefiningService.ore_skill_info` + `calc_value` 计算单行精炼估值。"""
    svc = get_container().refining_service
    try:
        is_ore, skill_name = svc.ore_skill_info(type_id)
        ore_skill = int(skills.get(skill_name, 0) or 0) if skill_name else 0
        result = svc.calc_value(
            type_id,
            quantity=qty,
            skills=skills,
            is_player_facility=refine_params["is_player_facility"],
            structure_type=refine_params["structure_type"],
            security_mult=refine_params["security_mult"],
            rig_mult=refine_params["rig_mult"],
            price_hub=hub,
            yield_override=refine_params["yield_override"],
            ore_skill=ore_skill,
            implant_bonus=refine_params["implant_bonus"],
        )
    except Exception:
        log.warning("精炼价值计算失败 type_id=%s qty=%s", type_id, qty, exc_info=True)
        return None, None, False, "", True

    if not result.get("output"):
        return None, None, is_ore, skill_name, False
    refine_val = round(float(result.get("total_value") or 0.0) * discount, 2)
    refine_yield = float(result["yield_rate"]) if result.get("yield_rate") is not None else None
    return refine_val, refine_yield, is_ore, skill_name, False


def _build_totals(rows: list[dict[str, Any]], *, only_selected: bool = False) -> dict[str, Any]:
    """汇总体积、卖/买/均价与精炼价值，同时提供短名与 `total_*` 字段。"""
    target = [r for r in rows if (not only_selected or (r.get("selected") and r.get("matched")))]
    total_volume = round(sum(float(r.get("volume") or 0.0) for r in target), 2)
    total_sell = sum(float(r.get("sell_total") or 0.0) for r in target)
    total_buy = sum(float(r.get("buy_total") or 0.0) for r in target)
    total_avg = (total_sell + total_buy) / 2.0 if (total_sell or total_buy) else 0.0
    refinable_vals = [float(r["refine_value"]) for r in target if r.get("refine_value") is not None]
    total_refine = round(sum(refinable_vals), 2)
    matched_count = sum(1 for r in target if r.get("matched"))
    unmatched_count = sum(1 for r in target if not r.get("matched"))
    return {
        "volume": total_volume,
        "sell": total_sell,
        "buy": total_buy,
        "avg": total_avg,
        "refine": total_refine,
        "total_volume": total_volume,
        "total_sell": total_sell,
        "total_buy": total_buy,
        "total_avg": total_avg,
        "total_refine": total_refine,
        "row_count": len(target),
        "matched_count": matched_count,
        "unmatched_count": unmatched_count,
        "refinable_count": len(refinable_vals),
    }


def compute_row_metrics(inp: EstimateRowInput) -> tuple[dict[str, Any], bool]:
    """根据 `EstimateRowInput` 构建标准估价行字典，返回 `(row_dict, refine_failed)`。"""
    matched = inp.type_id is not None and inp.type_id > 0
    safe_qty = max(1, int(inp.qty))
    safe_portion = max(1, int(inp.portion_size))
    safe_me = max(0, min(10, int(inp.me)))
    safe_te = max(0, min(20, int(inp.te)))
    safe_vol_unit = max(0.0, float(inp.unit_volume))
    volume = round(safe_vol_unit * safe_qty, 2)

    sell_unit = inp.sell_price * inp.discount if matched else 0.0
    buy_unit = inp.buy_price * inp.discount if matched else 0.0
    avg_unit = (sell_unit + buy_unit) / 2.0 if (sell_unit or buy_unit) else 0.0
    unit_price = inp.custom_price if inp.custom_price is not None else sell_unit

    sell_total = sell_unit * safe_qty
    buy_total = buy_unit * safe_qty
    avg_total = (sell_total + buy_total) / 2.0 if (sell_total or buy_total) else 0.0
    custom_total = (inp.custom_price * safe_qty) if inp.custom_price is not None else None

    refine_value: float | None = None
    refine_yield: float | None = None
    is_ore = False
    ore_skill_name = ""
    refine_failed = False
    refine_batches = (safe_qty // safe_portion) if matched else 0

    if matched and inp.type_id is not None:
        refine_value, refine_yield, is_ore, ore_skill_name, refine_failed = _calc_row_refine(
            inp.type_id,
            safe_qty,
            discount=inp.discount,
            hub=inp.hub,
            skills=inp.skills,
            refine_params=inp.refine_params,
        )

    mfg_cost: float | None = None
    mfg_profit: float | None = None
    if matched and inp.type_id is not None and inp.is_blueprint:
        mfg_cost, mfg_profit = _calc_blueprint_mfg_metrics(
            inp.type_id,
            me=safe_me,
            te=safe_te,
            runs=max(1, int(inp.runs or 1)),
            hub=inp.hub,
            char_name=inp.char_name,
        )

    row: dict[str, Any] = {
        "row_index": inp.row_index,
        "matched": matched,
        "selected": bool(inp.selected) if matched else False,
        "type_id": inp.type_id if matched else None,
        "name": inp.name,
        "raw_name": inp.raw_name,
        "en_name": inp.en_name,
        "qty": safe_qty,
        "_volume": safe_vol_unit,
        "unit_volume": safe_vol_unit,
        "volume": volume,
        "portion_size": safe_portion,
        "refine_batches": refine_batches,
        "sell_price": inp.sell_price if matched else 0.0,
        "buy_price": inp.buy_price if matched else 0.0,
        "unit_price": unit_price,
        "sell_unit": sell_unit,
        "buy_unit": buy_unit,
        "avg_unit": avg_unit,
        "sell_total": sell_total,
        "buy_total": buy_total,
        "avg_total": avg_total,
        "custom_price": inp.custom_price,
        "custom_total": custom_total,
        "refine_value": refine_value,
        "refine_yield": refine_yield,
        "is_ore": is_ore,
        "ore_skill_name": ore_skill_name,
        "me": safe_me,
        "te": safe_te,
        "bp_me": safe_me,
        "bp_te": safe_te,
        "is_blueprint": bool(inp.is_blueprint),
        "is_bpc": bool(inp.is_bpc),
        "runs": max(0, int(inp.runs)),
        "merged_count": max(1, int(inp.merged_count)),
        "source_format": inp.source_format,
        "mfg_cost": mfg_cost,
        "mfg_profit": mfg_profit,
    }
    return row, refine_failed


__all__ = [
    "EstimateRowInput",
    "_build_totals",
    "_calc_blueprint_mfg_metrics",
    "_calc_row_refine",
    "compute_row_metrics",
]
