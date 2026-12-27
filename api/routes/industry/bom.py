"""BOM 成本、原料穿透、决策树与定价策略路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from core.constants import (
    TRADE_HUB_IDS,
)
from core.container import get_container
from core.logger import log
from services.industry import (
    bom_decision_service,
    plan_job_kinds,
)
from services.infra import name_resolver, user_settings
from services.infra.event_bus import EVENT_PLANS_CHANGED, get_event_bus
from services.market import item_valuation_service

from .._i18n_text import text as t
from .schemas import (
    BpStrategyPatchRequest,
    MinSavePctRequest,
    PricingOverrideRequest,
    TargetChildHoursPatchRequest,
    _compute_subitem_costs,
    _load_plan_or_404,
    _material_needs_map,
)

router = APIRouter()


def _build_raw_penetration(
    plan: dict[str, Any],
    *,
    total_mult: int,
    mat_hub: str,
    mat_mult: float,
    revenue: float,
    job_cost: float,
    market_fee: float,
    research_cost: float,
    is_science: bool,
) -> dict[str, Any] | None:
    """将制造/反应计划递归拆解到底层叶子原料（矿物/PI），对比买单价与卖单价穿透成本与利润。"""
    if is_science:
        return None
    prod_tid = int(plan.get("product_type_id") or 0)
    if prod_tid <= 0:
        return None
    try:
        from services.industry import bom_expander

        c = get_container()
        act = plan_job_kinds.normalize(plan.get("activity"))
        per_run_out = 1
        with c.db.connect("bp") as bp_conn:
            row = bp_conn.execute(
                "SELECT quantity FROM blueprint_products WHERE product_type_id = ? AND activity = ? LIMIT 1",
                (prod_tid, act),
            ).fetchone()
            if row and row[0]:
                per_run_out = max(1, int(row[0]))
        total_out_qty = max(1, int(total_mult) * per_run_out)
        me_level = int(plan.get("me_level") or 0)
        flat = bom_expander.get_flat_materials(
            type_id=prod_tid,
            quantity=total_out_qty,
            bp_me=me_level,
            price_hub=mat_hub,
            price_type="buy",
        )
        if not flat:
            return None

        tids = list({int(m["type_id"]) for m in flat if m.get("type_id")})
        hub_rid = TRADE_HUB_IDS.get(mat_hub, 10000002)
        price_map: dict[int, tuple[float, float]] = {}
        if tids:
            ph = ",".join("?" for _ in tids)
            with c.db.connect("mkt") as mkt_conn:
                for tid_r, sell_p, buy_p in mkt_conn.execute(
                    f"SELECT type_id, sell_price, buy_price FROM market_prices "
                    f"WHERE region_id = ? AND type_id IN ({ph})",
                    (hub_rid, *tids),
                ).fetchall():
                    price_map[int(tid_r)] = (float(buy_p or 0.0) * mat_mult, float(sell_p or 0.0) * mat_mult)

        qty_by_tid: dict[int, float] = {}
        name_by_tid: dict[int, str] = {}
        fallback_price_by_tid: dict[int, float] = {}
        for m in flat:
            mid = int(m.get("type_id") or 0)
            qty = float(m.get("total_qty") or m.get("quantity") or m.get("qty") or 0.0)
            if mid <= 0 or qty <= 0:
                continue
            qty_by_tid[mid] = qty_by_tid.get(mid, 0.0) + qty
            if mid not in name_by_tid:
                name_by_tid[mid] = str(m.get("name") or f"#{mid}")
            if mid not in fallback_price_by_tid:
                fallback_price_by_tid[mid] = float(m.get("unit_price") or 0.0) * mat_mult

        materials: list[dict[str, Any]] = []
        raw_buy_cost = 0.0
        raw_sell_cost = 0.0
        for mid, qty in qty_by_tid.items():
            bp, sp = price_map.get(mid, (fallback_price_by_tid.get(mid, 0.0), 0.0))
            eff_buy = bp if bp > 0 else sp
            eff_sell = sp if sp > 0 else bp
            buy_sub = round(eff_buy * qty, 2)
            sell_sub = round(eff_sell * qty, 2)
            raw_buy_cost += buy_sub
            raw_sell_cost += sell_sub
            materials.append(
                {
                    "type_id": mid,
                    "name": name_by_tid.get(mid, f"#{mid}"),
                    "qty": round(qty, 2),
                    "buy_price": round(eff_buy, 4),
                    "sell_price": round(eff_sell, 4),
                    "buy_subtotal": buy_sub,
                    "sell_subtotal": sell_sub,
                }
            )
        materials.sort(key=lambda x: x["buy_subtotal"], reverse=True)
        total_cost_buy = round(raw_buy_cost + job_cost + market_fee + research_cost, 2)
        profit_buy = round(revenue - total_cost_buy, 2)
        margin_buy_pct = round(profit_buy / total_cost_buy * 100.0, 2) if total_cost_buy > 0 else 0.0
        total_cost_sell = round(raw_sell_cost + job_cost + market_fee + research_cost, 2)
        profit_sell = round(revenue - total_cost_sell, 2)
        margin_sell_pct = round(profit_sell / total_cost_sell * 100.0, 2) if total_cost_sell > 0 else 0.0
        return {
            "total_out_qty": total_out_qty,
            "mat_hub": mat_hub,
            "raw_buy_cost": round(raw_buy_cost, 2),
            "raw_sell_cost": round(raw_sell_cost, 2),
            "total_cost_buy": total_cost_buy,
            "profit_buy": profit_buy,
            "margin_buy_pct": margin_buy_pct,
            "total_cost_sell": total_cost_sell,
            "profit_sell": profit_sell,
            "margin_sell_pct": margin_sell_pct,
            "materials": materials,
        }
    except Exception:
        log.debug("计算递归底料买单穿透失败 plan_id=%s", plan.get("id"), exc_info=True)
        return None


@router.get("/plans/{plan_id}/cost-breakdown")
def get_plan_cost_breakdown(
    plan_id: int,
    price_type_mat: str | None = Query(default=None),
    price_type_prod: str | None = Query(default=None),
    mat_mult: float | None = Query(default=None),
    prod_mult: float | None = Query(default=None),
) -> dict[str, Any]:
    """返回指定计划的统一成本明细（默认跟随顶栏价格设置、含子项自制折算与递归底料买单穿透）。"""
    from domain.formulas import material_total_for_runs
    from services.esi.char_config_resolver import resolve_char_config

    plan = _load_plan_or_404(plan_id)
    ps = user_settings.get_price_settings()
    raw_price_type_mat = (price_type_mat or str(ps.get("mat_price_type") or "sell")).strip().lower()
    eff_price_type_mat = raw_price_type_mat if raw_price_type_mat in ("sell", "buy", "tiered") else "sell"
    eff_price_type_prod = (price_type_prod or str(ps.get("prod_price_type") or "sell")).strip().lower()
    eff_mat_mult = float(mat_mult if mat_mult is not None else (ps.get("mat_mult") or 1.0))
    eff_prod_mult = float(prod_mult if prod_mult is not None else (ps.get("prod_mult") or 1.0))
    mat_hub = str(plan.get("mat_hub") or ps.get("mat_hub") or "Jita")

    plan_input = {
        **plan,
        "me": int(plan.get("me_level") or 0),
        "te": int(plan.get("te_level") or 0),
    }
    plan_char = str(plan.get("char_name") or "").strip()
    char_config = resolve_char_config(char_name=plan_char) or {} if plan_char else {}
    c = get_container()
    try:
        base_dto = item_valuation_service.evaluate_plan_cost_breakdown(
            plan_input,
            char_config=char_config,
            price_type_mat=eff_price_type_mat,
            price_type_prod=eff_price_type_prod,
            mat_mult=eff_mat_mult,
            prod_mult=eff_prod_mult,
            container=c,
        )
        metrics = base_dto.get("metrics") or {}
        total_mult = int(base_dto.get("total_mult") or 1)
        sub_cost_map: dict[int, Any] = {}
        try:
            gid = plan.get("group_id") or plan.get("group_number")
            my_lvl = int(plan.get("sub_level") or plan.get("child_level") or 0)
            if gid:
                sub_cost_map = _compute_subitem_costs(
                    int(gid),
                    my_lvl,
                    char_config,
                    price_type_mat=eff_price_type_mat,
                    price_type_prod=eff_price_type_prod,
                    mat_mult=eff_mat_mult,
                    prod_mult=eff_prod_mult,
                    need_by_type=_material_needs_map(metrics, total_mult),
                )
        except Exception:
            log.warning("计算拆解子项成本失败 plan_id=%s", plan_id, exc_info=True)
            sub_cost_map = {}

        if sub_cost_map:
            dto = item_valuation_service.evaluate_plan_cost_breakdown(
                plan_input,
                char_config=char_config,
                price_type_mat=eff_price_type_mat,
                price_type_prod=eff_price_type_prod,
                mat_mult=eff_mat_mult,
                prod_mult=eff_prod_mult,
                sub_cost_map=sub_cost_map,
                container=c,
            )
            metrics = dto.get("metrics") or metrics
        else:
            dto = base_dto
    except Exception as exc:
        log.warning("计算计划成本明细失败 plan_id=%s", plan_id, exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=t(f"成本核算失败: {exc}", f"Cost calculation failed: {exc}"),
        ) from exc

    raw_materials = metrics.get("materials") or []
    structure_mat_saving = float(metrics.get("structure_mat_saving", 1.0) or 1.0)
    me_level = int(plan.get("me_level") or 0)
    mat_ids = [int(m["type_id"]) for m in raw_materials if m.get("type_id")]
    make_costs: dict[int, float] = {}
    if mat_ids:
        try:
            make_costs = c.scoring_service().manufacturing_unit_costs(
                mat_ids,
                mat_hub=mat_hub,
                price_type_mat=eff_price_type_mat,
                mat_mult=eff_mat_mult,
                char_config=char_config,
                hangar_id=int(plan.get("mat_hangar_id") or 0) or None,
                facility_tax_pct=float(plan.get("facility_tax") or 0.0),
            )
        except Exception:
            log.warning("计算材料自制成本失败 plan_id=%s", plan_id, exc_info=True)
            make_costs = {}

    norm_materials: list[dict[str, Any]] = []
    for mat in raw_materials:
        mid = int(mat.get("type_id") or 0)
        base_qty = int(mat.get("base_qty") or 0)
        total_qty = mat.get("total_qty")
        if total_qty is None:
            total_qty = material_total_for_runs(
                mat,
                total_mult,
                me_level=me_level,
                structure_mat_saving=structure_mat_saving,
            )
        total_qty_f = float(total_qty or 0.0)
        total_base = base_qty * total_mult
        reduction_pct = round((1.0 - total_qty_f / total_base) * 100.0, 1) if total_base > 0 else 0.0
        sub = sub_cost_map.get(mid) if mid else None
        raw_name = str(mat.get("name") or "")
        if sub is not None:
            covered = total_qty_f if sub.covered_qty is None else min(total_qty_f, float(sub.covered_qty))
            gap = max(0.0, total_qty_f - covered)
            subtotal = covered * float(sub.unit_cost) + gap * float(mat.get("unit_price") or 0.0)
            unit_price = subtotal / total_qty_f if total_qty_f > 0 else 0.0
            display_name = (
                t(
                    f"{raw_name}（自制 {covered:,.0f}/{total_qty_f:,.0f}）",
                    f"{raw_name} (made in-house {covered:,.0f}/{total_qty_f:,.0f})",
                )
                if sub.covered_qty is not None
                else t(f"{raw_name}（自制）", f"{raw_name} (made in-house)")
            )
        else:
            unit_price = float(mat.get("unit_price") or 0.0)
            subtotal = unit_price * total_qty_f
            display_name = raw_name
        norm_materials.append(
            {
                "type_id": mid,
                "name": display_name,
                "base_qty": base_qty,
                "reduction_pct": reduction_pct,
                "total_qty": total_qty_f,
                "unit_price": unit_price,
                "make_cost": make_costs.get(mid) if mid else None,
                "subtotal": subtotal,
            }
        )

    act = plan_job_kinds.normalize(plan.get("activity"))
    is_sci = plan_job_kinds.is_science(act)
    raw_bd = metrics.get("breakdown")
    bd: dict[str, Any] = raw_bd if isinstance(raw_bd, dict) else {}
    total_mult_i = max(1, int(dto.get("total_mult") or 1))
    job_cost = round(
        float(bd.get("installation_fee") or bd.get("reaction_install_fee") or 0.0) * total_mult_i,
        2,
    )
    broker_fee = round((float(bd.get("broker_init") or 0.0) + float(bd.get("broker_relist") or 0.0)) * total_mult_i, 2)
    sales_tax = round(float(bd.get("sales_tax") or 0.0) * total_mult_i, 2)
    market_fee = round(broker_fee + sales_tax, 2)
    research_cost = round(float(bd.get("research_cost") or 0.0) * total_mult_i, 2)
    revenue = round(float(metrics.get("revenue") or (float(bd.get("revenue") or 0.0) * total_mult_i)), 2)
    eff_mat_cost = round(float(dto.get("material_cost") or 0.0), 2)
    eff_total_cost = round(
        float(metrics.get("total_cost", bd.get("total_cost", eff_mat_cost)) or eff_mat_cost)
        if is_sci
        else (eff_mat_cost + job_cost + market_fee + research_cost),
        2,
    )
    raw_penetration = _build_raw_penetration(
        plan,
        total_mult=total_mult_i,
        mat_hub=mat_hub,
        mat_mult=eff_mat_mult,
        revenue=revenue,
        job_cost=job_cost,
        market_fee=market_fee,
        research_cost=research_cost,
        is_science=is_sci,
    )
    return {
        "plan_id": plan_id,
        "product_name": plan.get("product_name") or "",
        "activity": act,
        "is_science": is_sci,
        "is_cost_only": bool(metrics.get("is_cost_only", bd.get("is_cost_only", is_sci and act != "invention"))),
        "unit_research_cost": float(metrics.get("unit_research_cost", bd.get("unit_research_cost", 0.0)) or 0.0),
        "job_cost": job_cost,
        "broker_fee": broker_fee,
        "sales_tax": sales_tax,
        "market_fee": market_fee,
        "research_cost": research_cost,
        "revenue": revenue,
        "breakdown": bd,
        "price_context": {
            "mat_hub": mat_hub,
            "price_type_mat": eff_price_type_mat,
            "price_type_prod": eff_price_type_prod,
            "mat_mult": eff_mat_mult,
            "prod_mult": eff_prod_mult,
        },
        "raw_penetration": raw_penetration,
        **dto,
        "total_cost": eff_total_cost,
        "materials": norm_materials,
    }


@router.get("/plans/{plan_id}/decision-tree")
def get_plan_decision_tree(
    plan_id: int,
    price_mode: str | None = Query(default="tiered"),
    min_save_pct: float | None = Query(default=None, ge=0.0, le=50.0),
) -> dict[str, Any]:
    """返回指定计划的自底向上 BOM 制造/外购决策树、三方案对比与分级缺料清单。"""
    plan = _load_plan_or_404(plan_id)
    result = bom_decision_service.build_plan_decision_tree(
        plan,
        price_mode=price_mode,
        min_save_pct=min_save_pct,
    )
    with get_container().db.connect("ref") as ref_conn:
        name_resolver.localize_nested_item_names(ref_conn, result)
    return result


@router.patch("/pricing/min-save-pct")
def set_min_save_pct_route(body: MinSavePctRequest) -> dict[str, Any]:
    """持久化自制推荐的最小省钱率门槛（百分比 0~50）。"""
    saved = user_settings.set_min_make_save_pct(body.min_save_pct)
    get_event_bus().publish(EVENT_PLANS_CHANGED, {"action": "min_save_pct", "min_save_pct": saved})
    return {"ok": True, "min_save_pct": saved}


@router.patch("/pricing/target-child-hours")
def patch_target_child_hours_route(body: TargetChildHoursPatchRequest) -> dict[str, Any]:
    """持久化拆解子项自动拆分并行的目标单线工期（小时，0 表示不自动拆）。"""
    saved = user_settings.set_target_child_hours(body.target_child_hours)
    get_event_bus().publish(EVENT_PLANS_CHANGED, {"action": "target_child_hours", "target_child_hours": saved})
    return {"ok": True, "target_child_hours": saved}


@router.patch("/pricing/bp-strategy")
def patch_bp_strategy_route(body: BpStrategyPatchRequest) -> dict[str, Any]:
    """持久化蓝图复用策略与极小残图过滤开关。"""
    strategy = user_settings.get_bp_reuse_strategy()
    ignore_tiny = user_settings.get_ignore_tiny_scraps()
    if body.bp_reuse_strategy is not None:
        strategy = user_settings.set_bp_reuse_strategy(body.bp_reuse_strategy)
    if body.ignore_tiny_scraps is not None:
        ignore_tiny = user_settings.set_ignore_tiny_scraps(body.ignore_tiny_scraps)
    get_event_bus().publish(
        EVENT_PLANS_CHANGED,
        {"action": "bp_strategy", "bp_reuse_strategy": strategy, "ignore_tiny_scraps": ignore_tiny},
    )
    return {"ok": True, "bp_reuse_strategy": strategy, "ignore_tiny_scraps": ignore_tiny}


@router.patch("/pricing/override")
def set_pricing_override(body: PricingOverrideRequest) -> dict[str, Any]:
    """设置或清除单品采购定价方向覆写（buy/sell，传空/auto 恢复分级默认）。"""
    if int(body.type_id) <= 0:
        raise HTTPException(status_code=400, detail=t("无效的 type_id", "Invalid type_id"))
    overrides = user_settings.set_material_price_override(int(body.type_id), body.order_type)
    get_event_bus().publish(
        EVENT_PLANS_CHANGED,
        {"action": "pricing_override", "type_id": int(body.type_id), "order_type": body.order_type},
    )
    return {"ok": True, "overrides": {str(k): v for k, v in overrides.items()}}
