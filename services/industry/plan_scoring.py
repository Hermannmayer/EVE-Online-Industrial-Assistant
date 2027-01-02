"""生产计划级成本、材料汇总、逐线聚合与单件自制成本计算。"""

from __future__ import annotations

import inspect
from typing import cast

from core.constants import TRADE_HUB_SYSTEM_IDS
from core.logger import log
from domain.formulas import FACILITY_TAX_NPC, material_total_for_runs
from domain.research import SCIENCE_ACTIVITIES
from services.industry.research_scoring import _empty_plan_metrics, calculate_research_metrics


def _hub_to_system_id(hub: str) -> int | None:
    """将贸易中心名称映射为太阳系 ID。"""
    return TRADE_HUB_SYSTEM_IDS.get(hub)


def _call_reaction_score(svc, *args, **kwargs) -> dict:
    """调用评分服务的反应评分，只透传其签名接受的参数。

    ScoringService 的反应封装当前未暴露 ``is_alpha`` / ``structure_mat_saving`` /
    ``structure_time_mod``，直接传会抛 TypeError 并被上层吞成空指标。
    """
    try:
        params = inspect.signature(svc.calc_reaction_score).parameters
    except (TypeError, ValueError):
        return cast(dict, svc.calc_reaction_score(*args, **kwargs))
    if not any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        kwargs = {k: v for k, v in kwargs.items() if k in params}
    return cast(dict, svc.calc_reaction_score(*args, **kwargs))


def _sum_materials(
    per_line: list[dict],
    runs: int = 1,
    structure_mat_saving: float = 1.0,
) -> list[dict]:
    """将各并行线的单轮材料明细按 type_id 合并并逐线计算整批 total_qty。"""
    merged: dict[int, dict] = {}
    for result in per_line:
        line_me = int((result.get("breakdown") or {}).get("bp_me") or 0)
        for mat in result.get("materials", []) or []:
            tid = mat.get("type_id")
            if not tid:
                continue
            batch = material_total_for_runs(mat, runs, me_level=line_me, structure_mat_saving=structure_mat_saving)
            if tid in merged:
                row = merged[tid]
                row["qty"] = (row.get("qty") or 0) + (mat.get("qty") or 0)
                row["total_qty"] = (row.get("total_qty") or 0) + batch
                row["subtotal"] = round((row.get("unit_price") or 0) * row["qty"], 2)
            else:
                merged[tid] = {**mat, "total_qty": batch}
    return list(merged.values())


def _batch_materials(materials: list[dict], total_runs: int, me_level: int, saving: float) -> list[dict]:
    """为材料明细列表附加整批取整后的 total_qty，返回新列表避免污染缓存引用。"""
    return [
        {**mat, "total_qty": material_total_for_runs(mat, total_runs, me_level=me_level, structure_mat_saving=saving)}
        for mat in materials or []
    ]


def _unit_cost_with_overrides(result: dict, cost_overrides: dict[int, float], base: float) -> float:
    """按材料自制单价覆盖重算单件自制成本；output_qty <= 0 时原样返回 base。"""
    out_qty = float(result.get("output_qty") or 0.0)
    if out_qty <= 0:
        return base
    delta = 0.0
    for mat in result.get("materials") or []:
        tid = mat.get("type_id")
        if tid not in cost_overrides:
            continue
        qty = float(mat.get("qty") or 0.0)
        if qty <= 0:
            continue
        delta += (float(cost_overrides[tid]) - float(mat.get("unit_price") or 0.0)) * qty
    return round(base + delta / out_qty, 2)


def calculate_total_metrics(
    per_run: dict,
    runs: int = 1,
    parallels: int = 1,
) -> dict:
    """将 per-run 评分结果按 runs/parallels 缩放到计划总数值。

    Args:
        per_run: calc_manufacturing_score() 的返回 dict（含 profit_per_run 等）
        runs: 流程数
        parallels: 并行数

    Returns:
        更新后的 dict，包含 total_ 前缀的总数值字段。
    """
    total_mult = max(runs, 1) * max(parallels, 1)
    runs_only = max(runs, 1)
    raw_seconds = per_run.get("actual_time_seconds")
    if raw_seconds is not None:
        hours_per_run = float(raw_seconds) / 3600
        if hours_per_run <= 0:
            hours_per_run = float(per_run.get("hours_per_run", 0) or 1)
    else:
        hours_per_run = per_run.get("hours_per_run", 0) or 1
    profit_per_run = per_run.get("profit_per_run", 0) or 0
    breakdown = per_run.get("breakdown") or {}
    mat_cost = breakdown.get("material_cost", 0) or 0
    revenue_per_run = per_run.get("revenue_per_run", 0) or 0

    bp_me = int(breakdown.get("bp_me") or 0)
    structure_saving = float(breakdown.get("structure_mat_saving") or 1.0)
    parallels_n = max(parallels, 1)
    materials = [
        {
            **mat,
            "total_qty": material_total_for_runs(mat, runs_only, me_level=bp_me, structure_mat_saving=structure_saving)
            * parallels_n,
        }
        for mat in (per_run.get("materials") or [])
    ]
    total_mat_cost = sum((m.get("total_qty") or 0) * (m.get("unit_price") or 0) for m in materials)

    total_profit = profit_per_run * total_mult + (mat_cost * total_mult - total_mat_cost)
    research_cost_per_run = float(breakdown.get("research_cost") or 0.0)
    total_time_hours = hours_per_run * runs_only
    total_iskph = total_profit / total_time_hours if total_time_hours > 0 else 0
    daily_output = (24.0 / hours_per_run) * parallels_n if hours_per_run > 0 else 0

    total_revenue = revenue_per_run * total_mult
    total_cost = total_revenue - total_profit
    total_margin = total_profit / total_cost * 100 if total_cost > 0 else 0.0

    result = dict(per_run)
    result["materials"] = materials
    result.update(
        {
            "total_material_cost": round(total_mat_cost, 2),
            "total_profit": round(total_profit, 2),
            "total_time_hours": round(total_time_hours, 2),
            "total_time_seconds": total_time_hours * 3600,
            "total_isk_per_hour": round(total_iskph, 2),
            "total_daily_output": round(daily_output, 1),
            "total_margin_pct": round(total_margin, 2),
            "total_research_cost": round(research_cost_per_run * total_mult, 2),
        }
    )
    return result


def combine_per_line(per_line: list[dict], runs: int = 1) -> tuple[dict, dict]:
    """将各并行线单轮结果聚合为计划级 (per_run, total)。

    契约:
        - 材料/作业费/收入/利润按各线求和；生产时长取最慢线；日产出按各线求和。
        - per_run 保持单线单轮语义（取最差线），并附带 materials_all_lines。
    """
    runs = max(int(runs or 1), 1)
    worst = min(per_line, key=lambda r: r.get("profit_per_run", 0) or 0)
    hours = [
        (
            float(r["actual_time_seconds"]) / 3600
            if r.get("actual_time_seconds") is not None
            else float(r.get("hours_per_run", 0) or 0)
        )
        for r in per_line
    ]
    max_hours = max(hours) if hours else 0.0

    structure_saving = float((worst.get("breakdown") or {}).get("structure_mat_saving") or 1.0)
    materials_all_lines = _sum_materials(per_line, runs, structure_saving)
    old_mat = sum(float((r.get("breakdown") or {}).get("material_cost", 0) or 0) for r in per_line) * runs
    total_mat = sum((m.get("total_qty") or 0) * (m.get("unit_price") or 0) for m in materials_all_lines)

    total_revenue = sum((r.get("revenue_per_run", 0) or 0) for r in per_line) * runs
    total_fees = sum((r.get("fees_per_run", 0) or 0) for r in per_line) * runs
    total_profit = sum((r.get("profit_per_run", 0) or 0) for r in per_line) * runs + (old_mat - total_mat)
    total_research = sum(float((r.get("breakdown") or {}).get("research_cost") or 0.0) for r in per_line) * runs
    total_hours = max_hours * runs
    total_cost = total_revenue - total_profit

    per_run = dict(worst)
    per_run["materials_all_lines"] = materials_all_lines
    per_run["materials"] = _batch_materials(
        per_run.get("materials") or [],
        runs * max(len(per_line), 1),
        int((worst.get("breakdown") or {}).get("bp_me") or 0),
        structure_saving,
    )
    total = {
        "total_material_cost": round(total_mat, 2),
        "total_profit": round(total_profit, 2),
        "total_revenue": round(total_revenue, 2),
        "total_fees": round(total_fees, 2),
        "total_time_hours": round(total_hours, 2),
        "total_time_seconds": total_hours * 3600,
        "total_isk_per_hour": round(total_profit / total_hours, 2) if total_hours > 0 else 0.0,
        "total_daily_output": round(sum(24.0 / h for h in hours if h > 0), 1),
        "total_margin_pct": round(total_profit / total_cost * 100, 2) if total_cost > 0 else 0.0,
        "total_research_cost": round(total_research, 2),
    }
    return per_run, total


def bound_bpc_costs(db, plan_id: int | None) -> list[float]:
    """查询计划绑定蓝图的每流程成本列表（BPO 为 0，无绑定或查询失败返回 []）。"""
    if db is None or not plan_id:
        return []
    try:
        with db.connect("user") as conn:
            rows = conn.execute(
                "SELECT COALESCE(ub.cost_per_run, 0) "
                "FROM plan_blueprint_bindings b "
                "JOIN user_blueprints ub ON ub.id = b.blueprint_id "
                "WHERE b.plan_id = ? ORDER BY b.blueprint_id",
                (int(plan_id),),
            ).fetchall()
    except Exception:
        log.warning("读取计划绑定 BPC 成本失败，按无绑定成本处理: plan_id=%s", plan_id, exc_info=True)
        return []
    return [float(r[0] or 0.0) for r in rows]


def calculate_plan_metrics(
    plan_data: dict,
    char_config: dict,
    *,
    mat_hub: str | None = None,
    sell_hub: str | None = None,
    price_type_mat: str | None = None,
    price_type_prod: str | None = None,
    system_id: int | None = None,
    mat_mult: float = 1.0,
    prod_mult: float = 1.0,
) -> dict:
    """从一条生产计划数据计算所有派生指标。

    参数优先级：显式传入 override > plan_data 字段值 > 材料机库所在星系 > sell_hub 推断（默认 Jita）。

    Args:
        plan_data: 生产计划 dict（至少含 product_type_id, me_level, te_level, runs, parallels）
        char_config: 角色配置（含 skills, market 等）
        mat_hub: 覆盖材料贸易枢纽（不传则用 plan_data 的 mat_hub，为空则用 Jita）
        sell_hub: 覆盖销售枢纽（不传则用 plan_data 的 sell_hub，为空则用 Jita）
        price_type_mat: 覆盖材料价格类型（不传则用 "sell"）
        price_type_prod: 覆盖成品价格类型（不传则用 "sell"）
        system_id: 覆盖太阳系 ID
        mat_mult: 材料价格调整系数
        prod_mult: 成品价格调整系数

    Returns:
        dict 包含：material_cost, profit, margin, score, iskph, calculated_time(秒), daily_output，
        以及个人利润率输入 revenue/fees/materials/revenue_per_run/fees_per_run。
    """
    type_id = plan_data.get("product_type_id")
    if not type_id:
        return _empty_plan_metrics()

    me = int(plan_data.get("me_level", 0) or 0)
    te = int(plan_data.get("te_level", 0) or 0)
    runs = max(int(plan_data.get("runs", 1)), 1)
    parallels = max(int(plan_data.get("parallels", 1)), 1)

    resolved_mat_hub = mat_hub or plan_data.get("mat_hub") or "Jita"
    resolved_sell_hub = sell_hub or plan_data.get("sell_hub") or "Jita"
    resolved_price_type_mat = price_type_mat or "sell"
    use_tiered_mat = resolved_price_type_mat == "tiered"
    svc_price_type_mat = "sell" if use_tiered_mat else resolved_price_type_mat
    resolved_price_type_prod = price_type_prod or "sell"
    resolved_system_id = system_id if system_id is not None else plan_data.get("solar_system_id")

    from core.container import get_container
    from services.industry.hangar_industry_config import resolve_hangar_industry_config
    from services.storage.inventory_manager import get_hangar_system_id

    svc = get_container().scoring_service()
    if resolved_system_id is None:
        resolved_system_id = get_hangar_system_id(plan_data.get("mat_hangar_id"), _db=getattr(svc, "_db", None))
    effective_system_id = resolved_system_id if resolved_system_id is not None else _hub_to_system_id(resolved_sell_hub)

    plan_activity = str(plan_data.get("activity") or "manufacturing")
    hangar_cfg = resolve_hangar_industry_config(
        plan_data.get("mat_hangar_id"),
        activity=plan_activity,
        product_type_id=plan_data.get("product_type_id"),
        system_id=effective_system_id,
        _db=getattr(svc, "_db", None),
    )
    plan_mult = float(plan_data.get("facility_cost_mult", 1.0) or 1.0)
    structure_cost_mult = plan_mult if plan_mult != 1.0 else hangar_cfg["structure_cost_mult"]
    structure_bonus = structure_cost_mult - 1.0
    structure_time_mod = hangar_cfg["structure_time_mod"]
    structure_mat_saving = hangar_cfg["structure_mat_saving"]

    plan_tax = plan_data.get("facility_tax")
    hub_mkt = char_config.get("market", {}).get(resolved_sell_hub.lower(), {})
    if plan_tax is not None:
        fac_tax = plan_tax
    elif hangar_cfg["facility_tax"] is not None:
        fac_tax = hangar_cfg["facility_tax"]
    elif hub_mkt:
        fac_tax = hub_mkt.get("facility_tax", 0.0)
    else:
        fac_tax = FACILITY_TAX_NPC * 100

    per_run: dict = {}
    total: dict = {}
    try:
        activity = str(plan_data.get("activity") or "manufacturing")
        if activity in SCIENCE_ACTIVITIES:
            return calculate_research_metrics(
                plan_data,
                char_config,
                activity=activity,
                mat_hub=resolved_mat_hub,
                sell_hub=resolved_sell_hub,
                price_type_mat=svc_price_type_mat,
                price_type_prod=resolved_price_type_prod,
                system_id=effective_system_id,
                effective_system_id=effective_system_id,
                structure_cost_mult=structure_cost_mult,
                structure_time_mod=structure_time_mod,
                fac_tax=fac_tax,
                runs=runs,
                parallels=parallels,
                mfg_calc_fn=calculate_plan_metrics,
            )

        if activity == "reaction":
            per_run = _call_reaction_score(
                svc,
                type_id=type_id,
                char_config=char_config,
                is_alpha=bool((char_config or {}).get("is_alpha", False)),
                mat_source_hub=resolved_mat_hub,
                sell_hub=resolved_sell_hub,
                facility_tax_pct=fac_tax,
                price_type_mat=svc_price_type_mat,
                price_type_prod=resolved_price_type_prod,
                structure_cost_mult=structure_cost_mult,
                structure_mat_saving=structure_mat_saving,
                structure_time_mod=structure_time_mod,
                system_id=effective_system_id,
                mat_price_mult=mat_mult,
            )
            total = calculate_total_metrics(per_run, runs, parallels) or {}
        else:
            bpc_costs = bound_bpc_costs(getattr(svc, "_db", None), plan_data.get("id"))
            _positive_bpc_costs = [c for c in bpc_costs if c > 0]
            _single_bpc_cost = sum(_positive_bpc_costs) / len(_positive_bpc_costs) if _positive_bpc_costs else 0.0
            single_research_costs = {type_id: _single_bpc_cost} if _single_bpc_cost > 0 else None

            line_levels = [(int(a), int(b)) for a, b in (plan_data.get("line_levels") or [])]
            if any(pair != (me, te) for pair in line_levels):
                per_line = [
                    svc.calc_manufacturing_score(
                        type_id=type_id,
                        char_config=char_config,
                        is_alpha=bool((char_config or {}).get("is_alpha", False)),
                        bp_me=line_me,
                        bp_te=line_te,
                        mat_source_hub=resolved_mat_hub,
                        sell_hub=resolved_sell_hub,
                        facility_tax_pct=fac_tax,
                        price_type_mat=svc_price_type_mat,
                        price_type_prod=resolved_price_type_prod,
                        structure_bonus=structure_bonus,
                        structure_time_mod=structure_time_mod,
                        structure_mat_saving=structure_mat_saving,
                        system_id=effective_system_id,
                        mat_price_mult=mat_mult,
                        prod_price_mult=prod_mult,
                        research_costs=(
                            {type_id: bpc_costs[line_idx]}
                            if line_idx < len(bpc_costs) and bpc_costs[line_idx] > 0
                            else None
                        ),
                    )
                    for line_idx, (line_me, line_te) in enumerate(line_levels)
                ]
                per_run, total = combine_per_line(per_line, runs)
            else:
                per_run = svc.calc_manufacturing_score(
                    type_id=type_id,
                    char_config=char_config,
                    is_alpha=bool((char_config or {}).get("is_alpha", False)),
                    bp_me=me,
                    bp_te=te,
                    mat_source_hub=resolved_mat_hub,
                    sell_hub=resolved_sell_hub,
                    facility_tax_pct=fac_tax,
                    price_type_mat=svc_price_type_mat,
                    price_type_prod=resolved_price_type_prod,
                    structure_bonus=structure_bonus,
                    structure_time_mod=structure_time_mod,
                    structure_mat_saving=structure_mat_saving,
                    system_id=effective_system_id,
                    mat_price_mult=mat_mult,
                    prod_price_mult=prod_mult,
                    research_costs=single_research_costs,
                )
                total = calculate_total_metrics(per_run, runs, parallels) or {}
    except Exception:
        log.exception(
            "计划评分计算失败 type_id=%s me=%s te=%s",
            type_id,
            me,
            te,
        )

    revenue_per_run = per_run.get("revenue_per_run", 0) or 0
    fees_per_run = per_run.get("fees_per_run", 0) or 0
    total_mult = runs * parallels
    total_revenue = total.get("total_revenue")
    total_fees = total.get("total_fees")
    eff_revenue = float(total_revenue if total_revenue is not None else revenue_per_run * total_mult)
    eff_fees = float(total_fees if total_fees is not None else fees_per_run * total_mult)
    eff_mat_cost = float(total.get("total_material_cost", 0) or 0.0)
    eff_profit = float(total.get("total_profit", 0) or 0.0)
    eff_margin = float(total.get("total_margin_pct", 0) or 0.0)
    eff_iskph = float(total.get("total_isk_per_hour", 0) or 0.0)
    eff_materials = total.get("materials") or per_run.get("materials", [])
    eff_time_hours = float(total.get("total_time_hours", 0) or 0.0)
    eff_time_sec = round(total.get("total_time_seconds", eff_time_hours * 3600))

    if use_tiered_mat and eff_materials:
        from core.container import get_container
        from services.infra import user_settings
        from services.market import tiered_pricing

        mat_ids = [int(m["type_id"]) for m in eff_materials if m.get("type_id")]
        tiered_map = tiered_pricing.get_tiered_prices(
            svc._db,
            get_container().pricing_service,
            mat_ids,
            hub=resolved_mat_hub,
            global_mode="tiered",
            overrides=user_settings.get_material_price_overrides(),
            mat_mult=mat_mult,
        )
        if tiered_map:
            research_cost = float(total.get("total_research_cost") or 0.0)
            if not research_cost:
                research_cost = float((per_run.get("breakdown") or {}).get("research_cost") or 0.0) * total_mult
            new_mats: list[dict] = []
            new_cost = 0.0
            for m in eff_materials:
                mid = int(m.get("type_id") or 0)
                tinfo = tiered_map.get(mid)
                mc = dict(m)
                if tinfo is not None:
                    mc["unit_price"] = float(tinfo["unit_price"])
                    mc["order_type"] = str(tinfo["order_type"])
                tqty = mc.get("total_qty")
                if tqty is None:
                    tqty = material_total_for_runs(
                        mc,
                        total_mult,
                        me_level=me,
                        structure_mat_saving=structure_mat_saving,
                    )
                new_cost += float(tqty or 0.0) * float(mc.get("unit_price") or 0.0)
                new_mats.append(mc)
            eff_materials = new_mats
            eff_mat_cost = new_cost
            eff_profit = eff_revenue - eff_mat_cost - eff_fees - research_cost
            total_cost = eff_mat_cost + eff_fees + research_cost
            eff_margin = (eff_profit / total_cost * 100.0) if total_cost > 0 else 0.0
            if eff_time_hours > 0:
                eff_iskph = eff_profit / eff_time_hours

    return {
        "material_cost": round(eff_mat_cost, 2),
        "profit": round(eff_profit, 2),
        "margin": round(eff_margin, 2),
        "score": per_run.get("score", 0),
        "iskph": round(eff_iskph, 2),
        "calculated_time": eff_time_sec,
        "daily_output": round(total.get("total_daily_output", 0), 1),
        "revenue": round(eff_revenue, 2),
        "fees": round(eff_fees, 2),
        "materials": eff_materials,
        "materials_all_lines": per_run.get("materials_all_lines"),
        "revenue_per_run": revenue_per_run,
        "fees_per_run": fees_per_run,
        "structure_mat_saving": round(structure_mat_saving, 4),
        "structure_time_mod": round(structure_time_mod, 4),
        "structure_cost_mult": round(structure_cost_mult, 4),
        "facility_tax_pct": round(fac_tax, 3),
        "solar_system_id": effective_system_id,
        "status": per_run.get("status", ""),
        "breakdown": per_run.get("breakdown", {}),
    }


def reaction_product_ids(db, type_ids: list[int]) -> set[int]:
    """查询给定 type_ids 中属于反应产物的集合（分块防超 SQLite 参数上限）。"""
    ids = [int(t) for t in type_ids if t]
    if not ids:
        return set()
    found: set[int] = set()
    try:
        with db.connect("bp") as conn:
            for i in range(0, len(ids), 500):
                chunk = ids[i : i + 500]
                placeholders = ",".join("?" for _ in chunk)
                for r in conn.execute(
                    f"SELECT DISTINCT product_type_id FROM blueprint_products "
                    f"WHERE activity='reaction' AND product_type_id IN ({placeholders})",
                    tuple(chunk),
                ).fetchall():
                    found.add(int(r[0]))
        return found
    except Exception:
        log.exception("读反应产物清单失败")
        return set()


def best_blueprint_levels(db, type_ids: list[int]) -> dict[int, tuple[int, int]]:
    """查询用户库存中各制造产物对应最佳单张蓝图的 (ME, TE) 等级（排除测试蓝图，分块防超参数上限）。"""
    ids = [int(t) for t in type_ids if t]
    if not ids:
        return {}
    from services.storage.blueprint_reader import get_blueprint_products

    prod2bp: dict[int, int] = {}
    best: dict[int, tuple[int, int]] = {}
    try:
        with db.connect("bp", "user", "ref") as conn:
            for tid in ids:
                bp_row = get_blueprint_products(conn, tid, "manufacturing")
                if bp_row:
                    prod2bp[tid] = int(bp_row[0])
            if not prod2bp:
                return {}
            bps = sorted(set(prod2bp.values()))
            for i in range(0, len(bps), 500):
                chunk = bps[i : i + 500]
                bp_ph = ",".join("?" for _ in chunk)
                for r in conn.execute(
                    f"SELECT blueprint_type_id, me_level, te_level FROM user_blueprints "
                    f"WHERE blueprint_type_id IN ({bp_ph}) "
                    f"ORDER BY blueprint_type_id ASC, is_bpo DESC, me_level DESC, te_level DESC",
                    tuple(chunk),
                ).fetchall():
                    bpid = int(r[0])
                    if bpid not in best:
                        best[bpid] = (int(r[1] or 0), int(r[2] or 0))
    except Exception:
        log.exception("读最佳蓝图等级失败")
        return {}
    return {tid: best[bpid] for tid, bpid in prod2bp.items() if bpid in best}


def manufacturing_unit_costs(
    svc,
    type_ids: list[int] | set[int],
    *,
    mat_hub: str = "Jita",
    price_type_mat: str = "sell",
    mat_mult: float = 1.0,
    char_config: dict | None = None,
    system_id: int | None = None,
    facility_tax_pct: float = 0.0,
    hangar_id: int | None = None,
    cost_overrides: dict[int, float] | None = None,
) -> dict[int, float]:
    """批量计算物品的单件自制成本（覆盖制造与反应），算不出或无配方者不进结果。"""
    ids = sorted({int(t) for t in type_ids if t})
    if not ids:
        return {}
    use_tiered_mat = price_type_mat == "tiered"
    svc_price_type_mat = "sell" if use_tiered_mat else price_type_mat

    structure_cost_mult, structure_time_mod, structure_mat_saving = 1.0, 1.0, 1.0
    if hangar_id:
        from services.industry.hangar_industry_config import resolve_hangar_industry_config
        from services.storage.inventory_manager import get_hangar_system_id

        if system_id is None:
            system_id = get_hangar_system_id(hangar_id, _db=svc._db)
        cfg = resolve_hangar_industry_config(hangar_id, system_id=system_id, _db=svc._db)
        structure_cost_mult = float(cfg["structure_cost_mult"])
        structure_time_mod = float(cfg["structure_time_mod"])
        structure_mat_saving = float(cfg["structure_mat_saving"])
        if facility_tax_pct <= 0 and cfg.get("facility_tax") is not None:
            facility_tax_pct = float(cfg["facility_tax"])

    levels = svc._best_blueprint_levels(ids)
    reaction_ids = svc._reaction_product_ids(ids)
    out: dict[int, float] = {}
    for tid in ids:
        me, te = levels.get(tid, (0, 0))
        line_cost_mult = structure_cost_mult
        line_time_mod = structure_time_mod
        line_mat_saving = structure_mat_saving
        line_tax_pct = facility_tax_pct
        if hangar_id and tid not in reaction_ids:
            from services.industry.hangar_industry_config import resolve_hangar_industry_config

            mfg_cfg = resolve_hangar_industry_config(
                hangar_id,
                activity="manufacturing",
                product_type_id=tid,
                system_id=system_id,
                _db=svc._db,
            )
            line_cost_mult = float(mfg_cfg["structure_cost_mult"])
            line_time_mod = float(mfg_cfg["structure_time_mod"])
            line_mat_saving = float(mfg_cfg["structure_mat_saving"])
            if facility_tax_pct <= 0 and mfg_cfg.get("facility_tax") is not None:
                line_tax_pct = float(mfg_cfg["facility_tax"])
        elif hangar_id and tid in reaction_ids:
            from services.industry.hangar_industry_config import resolve_hangar_industry_config

            reaction_cfg = resolve_hangar_industry_config(
                hangar_id,
                activity="reaction",
                product_type_id=tid,
                system_id=system_id,
                _db=svc._db,
            )
            line_cost_mult = float(reaction_cfg["structure_cost_mult"])
            line_time_mod = float(reaction_cfg["structure_time_mod"])
            line_mat_saving = float(reaction_cfg["structure_mat_saving"])
            if facility_tax_pct <= 0 and reaction_cfg.get("facility_tax") is not None:
                line_tax_pct = float(reaction_cfg["facility_tax"])
        try:
            if tid in reaction_ids:
                result = _call_reaction_score(
                    svc,
                    tid,
                    char_config or {},
                    mat_source_hub=mat_hub,
                    sell_hub=mat_hub,
                    price_type_mat=svc_price_type_mat,
                    price_type_prod=svc_price_type_mat,
                    system_id=system_id,
                    facility_tax_pct=line_tax_pct,
                    structure_cost_mult=line_cost_mult,
                    structure_mat_saving=line_mat_saving,
                    structure_time_mod=line_time_mod,
                    mat_price_mult=mat_mult,
                )
            else:
                result = svc.calc_manufacturing_score(
                    tid,
                    char_config or {},
                    mat_source_hub=mat_hub,
                    sell_hub=mat_hub,
                    price_type_mat=svc_price_type_mat,
                    price_type_prod=svc_price_type_mat,
                    bp_me=me,
                    bp_te=te,
                    system_id=system_id,
                    facility_tax_pct=line_tax_pct,
                    structure_bonus=line_cost_mult - 1.0,
                    structure_time_mod=line_time_mod,
                    structure_mat_saving=line_mat_saving,
                    mat_price_mult=mat_mult,
                )
            if use_tiered_mat and isinstance(result, dict) and result.get("materials"):
                from core.container import get_container
                from services.infra import user_settings
                from services.market import tiered_pricing

                raw_mats = result.get("materials") or []
                mids = [int(m["type_id"]) for m in raw_mats if m.get("type_id")]
                tmap = tiered_pricing.get_tiered_prices(
                    svc._db,
                    get_container().pricing_service,
                    mids,
                    hub=mat_hub,
                    global_mode="tiered",
                    overrides=user_settings.get_material_price_overrides(),
                    mat_mult=mat_mult,
                )
                if tmap:
                    eff_mat_cost = 0.0
                    for m in raw_mats:
                        mid = int(m.get("type_id") or 0)
                        q = float(m.get("qty") or m.get("qty_per_run") or m.get("base_qty") or m.get("quantity") or 0.0)
                        u = float(tmap[mid]["unit_price"]) if mid in tmap else float(m.get("unit_price") or 0.0)
                        eff_mat_cost += q * u
                    bd = dict(result.get("breakdown") or {})
                    job_cost = float(bd.get("installation_fee") or bd.get("reaction_install_fee") or 0.0)
                    research_cost = float(bd.get("research_cost") or 0.0)
                    out_qty = float(result.get("output_qty") or 0.0)
                    result = dict(result)
                    result["cost_per_run"] = eff_mat_cost + job_cost
                    result["material_cost"] = eff_mat_cost
                    result["make_cost_per_unit"] = (
                        round((eff_mat_cost + job_cost + research_cost) / out_qty, 2) if out_qty > 0 else 0.0
                    )
        except Exception:
            log.exception("自制成本计算失败 type_id=%s", tid)
            continue
        cost = float(result.get("make_cost_per_unit") or 0.0)
        if result.get("status") or cost <= 0:
            continue
        if cost_overrides:
            cost = _unit_cost_with_overrides(result, cost_overrides, cost)
        out[tid] = cost
    return out
