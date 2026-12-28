"""估价折算与转单服务：市场价格查询、人物技能精炼估值、蓝图制造利润折算、入库与转排产计划。"""

from __future__ import annotations

import math
import threading
from typing import Any

from fastapi import HTTPException

from api.routes.estimate_parser import _parse_float, _parse_int, _parse_opt_nonneg_float
from core.constants import HUB_NAMES, TRADE_HUB_IDS
from core.container import get_container
from core.logger import log
from services.esi.char_config_resolver import load_all_data, resolve_char_config
from services.industry import industry_dialog_queries, plan_service
from services.infra import user_settings
from services.infra.event_bus import EVENT_INVENTORY_CHANGED, EVENT_PLANS_CHANGED, get_event_bus
from services.storage import inventory_manager

_REFINE_MODES: tuple[str, str] = ("空间站", "玩家设施")
_PLAYER_FACILITY_TOKENS = frozenset(
    {
        "玩家设施",
        "player",
        "facility",
        "upwell",
        "player_facility",
        "tatara",
        "athanor",
        "citadel",
        "engineering_complex",
    }
)
_STRUCTURE_TYPES = frozenset({"citadel", "engineering_complex", "athanor", "tatara"})
_PORTION_COL_LOCK = threading.Lock()
_PORTION_COL_CACHE: dict[str, bool] = {}

#: EVE 舰船标准打包体积表（category_id=6，按 group_id 映射）。
_SHIP_PACKAGED_VOLUMES: dict[int, float] = {
    25: 2500.0,  # Frigate
    26: 10000.0,  # Cruiser
    27: 50000.0,  # Battleship
    28: 20000.0,  # Industrial / Hauler
    31: 500.0,  # Shuttle
    237: 2500.0,  # Corvette
    324: 2500.0,  # Assault Frigate
    358: 10000.0,  # Heavy Assault Cruiser
    380: 20000.0,  # Deep Space Transport
    419: 15000.0,  # Combat Battlecruiser
    420: 5000.0,  # Destroyer
    463: 3750.0,  # Mining Barge
    485: 1000000.0,  # Dreadnought
    513: 1000000.0,  # Freighter
    540: 15000.0,  # Command Ship
    541: 5000.0,  # Interdictor
    543: 3750.0,  # Exhumer
    547: 1000000.0,  # Carrier
    830: 2500.0,  # Covert Ops
    831: 2500.0,  # Interceptor
    832: 10000.0,  # Logistics
    833: 10000.0,  # Force Recon Ship
    893: 2500.0,  # Electronic Attack Ship
    894: 10000.0,  # Heavy Interdiction Cruiser
    898: 50000.0,  # Black Ops
    900: 50000.0,  # Marauder
    902: 1000000.0,  # Jump Freighter
    906: 10000.0,  # Combat Recon Ship
    941: 500000.0,  # Industrial Command Ship (Orca)
    963: 5000.0,  # Strategic Cruiser
    1022: 2500.0,  # Prototype Exploration Ship
    1201: 15000.0,  # Attack Battlecruiser
    1202: 20000.0,  # Blockade Runner
    1283: 2500.0,  # Expedition Frigate
    1305: 5000.0,  # Tactical Destroyer
    1527: 2500.0,  # Logistics Frigate
    1534: 5000.0,  # Command Destroyer
    1538: 1000000.0,  # Force Auxiliary
    1972: 10000.0,  # Flag Cruiser
}


def _fetch_ship_packaged_volumes(type_ids: list[int]) -> dict[int, float]:
    """查询舰船的打包体积；非舰船或未登记组返回空项，由调用方保留原体积。"""
    clean_ids = list(dict.fromkeys(int(t) for t in type_ids if int(t) > 0))
    if not clean_ids:
        return {}
    try:
        rows = get_container().db.query_by_ids(
            "ref",
            "SELECT type_id, category_id, group_id FROM item WHERE type_id IN ({placeholders})",
            clean_ids,
        )
    except Exception:
        log.debug("查询舰船打包体积失败，回退原始体积", exc_info=True)
        return {}
    out: dict[int, float] = {}
    for row in rows:
        if int(row["category_id"] or 0) == 6:
            pvol = _SHIP_PACKAGED_VOLUMES.get(int(row["group_id"] or 0))
            if pvol is not None:
                out[int(row["type_id"])] = pvol
    return out


def _resolve_hub_and_region(payload: dict[str, Any]) -> tuple[str, int]:
    """解析贸易中心与星域 ID（优先 hub/region，其次 region_id；默认 Jita）。"""
    raw_hub = str(payload.get("hub") or payload.get("region") or "").strip()
    raw_rid = payload.get("region_id")
    parsed_rid = _parse_int(raw_rid, 0) if raw_rid is not None and raw_rid != "" else 0

    if raw_hub and raw_hub in TRADE_HUB_IDS:
        hub = raw_hub
        rid = parsed_rid if parsed_rid > 0 else int(TRADE_HUB_IDS[hub])
        return hub, rid

    if parsed_rid > 0:
        hub = HUB_NAMES.get(parsed_rid, "Jita")
        return hub, parsed_rid

    return "Jita", int(TRADE_HUB_IDS["Jita"])


def _resolve_discount(payload: dict[str, Any]) -> float:
    """解析价格折扣乘数，约束到 `[0.01, 10.0]`（默认 `1.0`）。"""
    raw_disc = payload.get("discount")
    disc = _parse_float(raw_disc, 1.0) if raw_disc is not None and raw_disc != "" else 1.0
    if not math.isfinite(disc):
        disc = 1.0
    return max(0.01, min(10.0, disc))


def _resolve_char_skills(char_name_raw: Any) -> tuple[str, list[str], dict[str, int]]:
    """读取人物列表与指定/默认人物的真实技能表；未配置技能返回空 dict（按 0 级算）。"""
    try:
        all_data = load_all_data()
    except Exception:
        log.warning("估价读取角色配置失败", exc_info=True)
        return "", [], {}

    names = list((all_data.get("characters") or {}).keys())
    current = str(all_data.get("current") or "")
    default_char = current if current in names else (names[0] if names else "")
    requested = str(char_name_raw or "").strip()
    active = requested if requested in names else default_char
    if not active:
        return "", names, {}

    try:
        cfg = resolve_char_config(char_name=active)
    except Exception:
        log.warning("估价解析人物技能失败 char=%s", active, exc_info=True)
        return active, names, {}

    skills = cfg.get("skills") if isinstance(cfg, dict) else None
    clean_skills = dict(skills) if isinstance(skills, dict) else {}
    return active, names, clean_skills


def _resolve_refine_params(payload: dict[str, Any]) -> dict[str, Any]:
    """解析精炼场地/设施/产率覆写参数（不把旧版默认 `refine_rate` 当作技能覆写）。"""
    raw_flag = payload.get("is_player_facility")
    raw_mode = payload.get("facility", payload.get("mode", payload.get("refine_mode")))
    structure_type_raw = str(payload.get("structure_type") or "").strip().lower() or None

    if isinstance(raw_flag, bool):
        is_player_facility = raw_flag
    elif isinstance(raw_mode, bool):
        is_player_facility = raw_mode
    else:
        token = str(raw_mode or "").strip().lower()
        is_player_facility = token in _PLAYER_FACILITY_TOKENS
        if structure_type_raw is None and token in _STRUCTURE_TYPES:
            structure_type_raw = token

    if structure_type_raw is not None and structure_type_raw not in _STRUCTURE_TYPES:
        structure_type_raw = None

    raw_override = payload.get("yield_override", payload.get("station_eff"))
    yield_override: float | None = None
    if raw_override is not None and raw_override != "":
        cand = _parse_float(raw_override, -1.0)
        if 0.0 < cand <= 1.0:
            yield_override = cand

    security_mult = max(0.0, _parse_float(payload.get("security_mult"), 0.0))
    rig_mult = max(0.0, _parse_float(payload.get("rig_mult"), 0.0))
    implant_bonus = max(0.0, _parse_float(payload.get("implant_bonus"), 0.0))

    return {
        "is_player_facility": is_player_facility,
        "refine_mode": _REFINE_MODES[1] if is_player_facility else _REFINE_MODES[0],
        "structure_type": structure_type_raw,
        "yield_override": yield_override,
        "security_mult": security_mult,
        "rig_mult": rig_mult,
        "implant_bonus": implant_bonus,
    }


def _lookup_region_price_strict(type_id: int, price_type: str, region_id: int) -> float | None:
    """严格按星域查询 `market_prices` 最新非零挂单价，缺失时返回 `None`。"""
    col = "buy_price" if price_type == "buy" else "sell_price"
    row = get_container().db.query_one(
        "mkt",
        f"SELECT {col} FROM market_prices WHERE type_id = ? AND region_id = ? AND {col} > 0 "
        "ORDER BY fetch_time DESC LIMIT 1",
        (type_id, region_id),
    )
    if row and row[0] is not None and float(row[0]) > 0:
        return float(row[0])
    return None


def _lookup_prices(type_id: int, hub: str, region_id: int) -> tuple[float, float]:
    """查询指定中心/星域的原始卖价与买价，缺价时按 QML `PricingService.get_price` 跨星域回退。"""
    pricing = get_container().pricing_service
    hub_rid = int(TRADE_HUB_IDS.get(hub, 0))
    try:
        if region_id > 0 and region_id != hub_rid:
            sell_p = _lookup_region_price_strict(type_id, "sell", region_id)
            buy_p = _lookup_region_price_strict(type_id, "buy", region_id)
            if sell_p is None:
                sell_p = pricing.get_price(type_id, "sell", None)
            if buy_p is None:
                buy_p = pricing.get_price(type_id, "buy", None)
        else:
            sell_p = pricing.get_price(type_id, "sell", hub)
            buy_p = pricing.get_price(type_id, "buy", hub)
    except Exception:
        log.warning("估价获取市场价格失败 type_id=%s hub=%s region_id=%s", type_id, hub, region_id, exc_info=True)
        return 0.0, 0.0
    return float(sell_p or 0.0), float(buy_p or 0.0)


def _has_portion_size_column() -> bool:
    """检测当前 ref 库 `item` 表是否包含 `portion_size` 列（按库文件路径缓存，避免跨测试污染）。"""
    db = get_container().db
    try:
        conn = db.direct_connect("ref")
        try:
            db_list = conn.execute("PRAGMA database_list").fetchall()
            cache_key = str(db_list[0][2]) if db_list else "ref"
            with _PORTION_COL_LOCK:
                if cache_key in _PORTION_COL_CACHE:
                    return _PORTION_COL_CACHE[cache_key]
            cols = conn.execute("PRAGMA table_info(item)").fetchall()
            has_col = any(str(col[1]).lower() == "portion_size" for col in cols)
            with _PORTION_COL_LOCK:
                _PORTION_COL_CACHE[cache_key] = has_col
            return has_col
        finally:
            conn.close()
    except Exception:
        log.debug("检测 item.portion_size 列失败，默认回落 1", exc_info=True)
        return False


def _fetch_portion_sizes(type_ids: list[int]) -> dict[int, int]:
    """批量读取物品的 `portion_size`；若 ref 库缺少该列或查询异常则返回空字典（调用方默认 1）。"""
    clean_ids = list(dict.fromkeys(int(t) for t in type_ids if int(t) > 0))
    if not clean_ids or not _has_portion_size_column():
        return {}
    try:
        rows = get_container().db.query_by_ids(
            "ref",
            "SELECT type_id, portion_size FROM item WHERE type_id IN ({placeholders})",
            clean_ids,
        )
    except Exception:
        log.warning("查询 item.portion_size 失败，默认回落 1", exc_info=True)
        return {}
    out: dict[int, int] = {}
    for row in rows:
        tid = int(row["type_id"])
        raw_ps = row["portion_size"]
        out[tid] = max(1, int(raw_ps)) if raw_ps else 1
    return out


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
    """调用 `RefiningService.ore_skill_info` + `calc_value` 计算单行精炼估值。

    返回 `(refine_value, refine_yield, is_ore, ore_skill_name, failed)`；
    不可精炼或计算失败时 `refine_value` 为 `None`（区分于数值 0）。
    """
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
    """按 QML 口径汇总体积、卖/买/均价与精炼价值，同时提供短名与 `total_*` 字段。"""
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


def _compute_row_metrics(
    *,
    row_index: int,
    type_id: int | None,
    name: str,
    raw_name: str,
    en_name: str,
    qty: int,
    unit_volume: float,
    portion_size: int,
    sell_price: float,
    buy_price: float,
    discount: float,
    custom_price: float | None,
    me: int,
    te: int,
    selected: bool,
    hub: str,
    skills: dict[str, int],
    refine_params: dict[str, Any],
    char_name: str = "",
    is_blueprint: bool = False,
    is_bpc: bool = False,
    runs: int = 0,
    merged_count: int = 1,
    source_format: str = "hangar",
) -> tuple[dict[str, Any], bool]:
    """构建标准估价行字典，并返回 `(row_dict, refine_failed)`。"""
    matched = type_id is not None and type_id > 0
    safe_qty = max(1, int(qty))
    safe_portion = max(1, int(portion_size))
    safe_me = max(0, min(10, int(me)))
    safe_te = max(0, min(20, int(te)))
    safe_vol_unit = max(0.0, float(unit_volume))
    volume = round(safe_vol_unit * safe_qty, 2)

    sell_unit = sell_price * discount if matched else 0.0
    buy_unit = buy_price * discount if matched else 0.0
    avg_unit = (sell_unit + buy_unit) / 2.0 if (sell_unit or buy_unit) else 0.0
    unit_price = custom_price if custom_price is not None else sell_unit

    sell_total = sell_unit * safe_qty
    buy_total = buy_unit * safe_qty
    avg_total = (sell_total + buy_total) / 2.0 if (sell_total or buy_total) else 0.0
    custom_total = (custom_price * safe_qty) if custom_price is not None else None

    refine_value: float | None = None
    refine_yield: float | None = None
    is_ore = False
    ore_skill_name = ""
    refine_failed = False
    refine_batches = (safe_qty // safe_portion) if matched else 0

    if matched and type_id is not None:
        refine_value, refine_yield, is_ore, ore_skill_name, refine_failed = _calc_row_refine(
            type_id,
            safe_qty,
            discount=discount,
            hub=hub,
            skills=skills,
            refine_params=refine_params,
        )

    mfg_cost: float | None = None
    mfg_profit: float | None = None
    if matched and type_id is not None and is_blueprint:
        mfg_cost, mfg_profit = _calc_blueprint_mfg_metrics(
            type_id,
            me=safe_me,
            te=safe_te,
            runs=max(1, int(runs or 1)),
            hub=hub,
            char_name=char_name,
        )

    row: dict[str, Any] = {
        "row_index": row_index,
        "matched": matched,
        "selected": bool(selected) if matched else False,
        "type_id": type_id if matched else None,
        "name": name,
        "raw_name": raw_name,
        "en_name": en_name,
        "qty": safe_qty,
        "_volume": safe_vol_unit,
        "unit_volume": safe_vol_unit,
        "volume": volume,
        "portion_size": safe_portion,
        "refine_batches": refine_batches,
        "sell_price": sell_price if matched else 0.0,
        "buy_price": buy_price if matched else 0.0,
        "unit_price": unit_price,
        "sell_unit": sell_unit,
        "buy_unit": buy_unit,
        "avg_unit": avg_unit,
        "sell_total": sell_total,
        "buy_total": buy_total,
        "avg_total": avg_total,
        "custom_price": custom_price,
        "custom_total": custom_total,
        "refine_value": refine_value,
        "refine_yield": refine_yield,
        "is_ore": is_ore,
        "ore_skill_name": ore_skill_name,
        "me": safe_me,
        "te": safe_te,
        "bp_me": safe_me,
        "bp_te": safe_te,
        "is_blueprint": bool(is_blueprint),
        "is_bpc": bool(is_bpc),
        "runs": max(0, int(runs)),
        "merged_count": max(1, int(merged_count)),
        "source_format": source_format,
        "mfg_cost": mfg_cost,
        "mfg_profit": mfg_profit,
    }
    return row, refine_failed


def _empty_response(
    *,
    hub: str,
    region_id: int,
    discount: float,
    char_name: str,
    characters: list[str],
    refine_params: dict[str, Any],
    source_format: str = "hangar",
) -> dict[str, Any]:
    """构造空估价响应，确保字段与正常响应结构一致。"""
    empty_totals = _build_totals([])
    return {
        "hub": hub,
        "region": hub,
        "region_id": region_id,
        "discount": discount,
        "char_name": char_name,
        "characters": characters,
        "refine_mode": refine_params["refine_mode"],
        "is_player_facility": refine_params["is_player_facility"],
        "refine_failed": 0,
        "source_format": source_format,
        "merged_groups": 0,
        "items": [],
        "unmatched": [],
        "totals": empty_totals,
        "selected_totals": empty_totals,
    }


def _resolve_entry_cost(entry: dict[str, Any], price_basis: str, discount: float) -> float:
    """确定入库单位成本：显式 `cost_price`/`custom_price` > 指定基准单价（默认买价）。"""
    explicit_cost = _parse_opt_nonneg_float(entry.get("cost_price"))
    if explicit_cost is not None:
        return explicit_cost

    custom_price = _parse_opt_nonneg_float(entry.get("custom_price"))
    if custom_price is not None:
        return custom_price

    if price_basis == "sell":
        if entry.get("sell_unit") is not None:
            return max(0.0, _parse_float(entry.get("sell_unit"), 0.0))
        return max(0.0, _parse_float(entry.get("sell_price"), 0.0) * discount)

    if price_basis == "avg":
        if entry.get("avg_unit") is not None:
            return max(0.0, _parse_float(entry.get("avg_unit"), 0.0))
        sell_p = max(0.0, _parse_float(entry.get("sell_price"), 0.0))
        buy_p = max(0.0, _parse_float(entry.get("buy_price"), 0.0))
        return ((sell_p + buy_p) / 2.0) * discount if (sell_p or buy_p) else 0.0

    # 对齐 QML `EstimateBridge.addToHangar`：默认按买价 × 折扣入库
    if entry.get("buy_unit") is not None:
        return max(0.0, _parse_float(entry.get("buy_unit"), 0.0))
    return max(0.0, _parse_float(entry.get("buy_price"), 0.0) * discount)


def execute_add_to_hangar(payload: dict[str, Any]) -> dict[str, Any]:
    """将勾选且已匹配的估价行写入指定机库 `inventory_items`，并发布库存变更事件。"""
    inventory_manager.init_db()
    try:
        hangar_id = int(payload["hangar_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="请指定有效的 hangar_id") from exc

    price_basis = str(payload.get("price_basis") or "buy").strip().lower()
    if price_basis not in ("buy", "sell", "avg"):
        price_basis = "buy"
    discount = _resolve_discount(payload)

    raw_items = payload.get("items") or []
    if not isinstance(raw_items, list) or not raw_items:
        raise HTTPException(status_code=400, detail="items 不能为空")

    added = 0
    skipped = 0
    for entry in raw_items:
        if not isinstance(entry, dict):
            skipped += 1
            continue
        if entry.get("selected") is False or entry.get("matched") is False:
            skipped += 1
            continue
        tid = _parse_int(entry.get("type_id"), 0)
        qty = _parse_int(entry.get("qty", entry.get("quantity", 0)), 0)
        if tid <= 0 or qty <= 0:
            skipped += 1
            continue
        cost = _resolve_entry_cost(entry, price_basis, discount)
        item_id = inventory_manager.add_item(hangar_id, tid, qty, cost)
        if item_id > 0:
            added += 1
        else:
            skipped += 1

    if added > 0:
        get_event_bus().publish(
            EVENT_INVENTORY_CHANGED,
            {"source": "estimate", "hangar_id": hangar_id, "added": added},
        )
    return {
        "ok": True,
        "hangar_id": hangar_id,
        "price_basis": price_basis,
        "added": added,
        "skipped": skipped,
    }


def execute_estimate_to_plan(payload: dict[str, Any]) -> dict[str, Any]:
    """将选中的估价蓝图/成品行批量创建为工业排产计划，并在有新增时发布计划变更事件。"""
    raw_items = payload.get("items") or []
    if not isinstance(raw_items, list) or not raw_items:
        raise HTTPException(status_code=400, detail="items 不能为空")

    hub, _region_id = _resolve_hub_and_region(payload)
    char_name = str(payload.get("char_name") or "").strip()
    facility = str(payload.get("facility") or "玩家设施").strip() or "玩家设施"
    mat_hangar_id = payload.get("mat_hangar_id")
    deposit_hangar_id = payload.get("deposit_hangar_id")
    solar_system_id = payload.get("solar_system_id")
    ps = user_settings.get_price_settings()
    db = get_container().db

    created: list[dict[str, Any]] = []
    skipped = 0
    errors: list[str] = []

    for entry in raw_items:
        if not isinstance(entry, dict):
            skipped += 1
            continue
        if entry.get("selected") is False or entry.get("matched") is False:
            skipped += 1
            continue
        tid = _parse_int(entry.get("type_id"), 0)
        if tid <= 0:
            skipped += 1
            continue

        is_bp = bool(entry.get("is_blueprint")) or bool(entry.get("is_bpc"))
        resolved_pid = tid
        if is_bp:
            try:
                bp_prod = db.query_one(
                    "bp",
                    "SELECT product_type_id FROM blueprint_products WHERE blueprint_type_id = ? AND activity = 'manufacturing' LIMIT 1",
                    (tid,),
                )
                if bp_prod and bp_prod[0]:
                    resolved_pid = int(bp_prod[0])
                else:
                    skipped += 1
                    errors.append(f"蓝图 {entry.get('name') or tid} 未找到制造产物")
                    continue
            except Exception as exc:
                skipped += 1
                errors.append(f"解析蓝图产物失败 {tid}: {exc}")
                continue

        runs = max(1, _parse_int(entry.get("runs") or entry.get("qty", 1), 1))
        me = max(0, min(10, _parse_int(entry.get("me", entry.get("bp_me", 0)), 0)))
        te = max(0, min(20, _parse_int(entry.get("te", entry.get("bp_te", 0)), 0)))
        product_name = industry_dialog_queries.get_item_name(db, resolved_pid) or str(entry.get("name") or resolved_pid)

        metrics: dict[str, Any] = {}
        try:
            metrics = plan_service.calculate_plan_metrics(
                {
                    "product_type_id": resolved_pid,
                    "runs": runs,
                    "parallels": 1,
                    "me": me,
                    "te": te,
                    "mat_hub": hub or ps.get("mat_hub") or "Jita",
                    "sell_hub": hub or ps.get("prod_hub") or "Jita",
                    "facility": facility,
                    "char_name": char_name,
                    "solar_system_id": solar_system_id,
                },
                char_name=char_name,
                mat_price_type=str(ps.get("mat_price_type") or "tiered"),
                prod_price_type=str(ps.get("prod_price_type") or "sell"),
                mat_mult=float(ps.get("mat_mult") or 1.0),
                prod_mult=float(ps.get("prod_mult") or 1.0),
            )
        except Exception:
            log.debug("估价转排产预计算失败 product_type_id=%s", resolved_pid, exc_info=True)

        try:
            plan_id = plan_service.insert_plan(
                resolved_pid,
                product_name,
                {"runs": runs, "parallels": 1, "me": me, "te": te, "char": char_name},
                mat_hub=hub,
                sell_hub=hub,
                facility=facility,
                solar_system_id=solar_system_id,
                mat_hangar_id=_parse_int(mat_hangar_id, -1)
                if mat_hangar_id not in (None, "") and _parse_int(mat_hangar_id, -1) >= 0
                else None,
                deposit_hangar_id=_parse_int(deposit_hangar_id, -1)
                if deposit_hangar_id not in (None, "") and _parse_int(deposit_hangar_id, -1) >= 0
                else None,
                metrics=metrics,
            )
            if plan_id > 0:
                created.append(
                    {
                        "plan_id": plan_id,
                        "product_type_id": resolved_pid,
                        "product_name": product_name,
                        "runs": runs,
                    }
                )
            else:
                skipped += 1
                errors.append(f"创建计划失败：{product_name}")
        except Exception as exc:
            skipped += 1
            errors.append(f"创建计划异常 {product_name}: {exc}")

    if created:
        get_event_bus().publish(
            EVENT_PLANS_CHANGED,
            {"action": "batch_create", "source": "estimate", "count": len(created)},
        )

    return {
        "ok": True,
        "created": len(created),
        "plans": created,
        "skipped": skipped,
        "errors": errors,
    }
