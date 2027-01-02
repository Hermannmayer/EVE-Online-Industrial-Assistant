"""自底向上 BOM 制造/外购决策树引擎（分级买/卖单定价，零 Qt 依赖）。"""

from __future__ import annotations

import math
from typing import Any

from core.container import get_container
from core.logger import log
from domain.formulas import FACILITY_TAX_NPC, calc_eiv, calc_job_cost_fees, calc_material_for_runs
from services.esi.char_config_resolver import resolve_char_config
from services.industry.bom_expander import _find_blueprint_for_product, _get_materials
from services.industry.plan_bp_select import best_inventory_blueprint
from services.infra import user_settings
from services.market import item_valuation_service, tiered_pricing

_MAX_DEPTH = 6


def _collect_existing_child_plans(db: Any, plan: dict[str, Any]) -> dict[int, dict[str, Any]]:
    """收集母项关联的活跃专属子项与共享子项（按 `source_mother_ids` 多母项引用识别共享）。"""
    from services.industry import plan_execution

    plan_id = int(plan.get("id") or 0)
    gid = int(plan.get("group_number") or plan.get("group_id") or 0)
    if gid <= 0 and plan_id <= 0:
        return {}
    out: dict[int, dict[str, Any]] = {}
    from services.industry.plan_bp_binding_analysis import evaluate_binding_coverage

    with db.connect("user") as conn:
        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(production_plans)").fetchall()}
        has_src = "source_mother_ids" in cols
        has_started = "started_at" in cols
        has_calc_time = "calculated_time" in cols
        has_activity = "activity" in cols
        select_cols = (
            "id, product_type_id, group_number, status, runs, parallels, "
            f"{'source_mother_ids' if has_src else 'NULL'}, "
            f"{'started_at' if has_started else 'NULL'}, "
            f"{'calculated_time' if has_calc_time else '0'}, " + ("COALESCE(activity, '')" if has_activity else "''")
        )
        rows = conn.execute(
            f"SELECT {select_cols} FROM production_plans "
            "WHERE sub_level > 0 AND status NOT IN ('completed', 'done', 'cancelled')",
        ).fetchall()
        bound_by_plan: dict[int, list[int]] = {}
        runs_by_plan: dict[int, dict[int, int]] = {}
        try:
            for pid_r, bid_r, r_used in conn.execute(
                "SELECT b.plan_id, b.blueprint_id, COALESCE(b.runs_used, 0) "
                "FROM plan_blueprint_bindings b "
                "ORDER BY b.blueprint_id"
            ).fetchall():
                pi, bi = int(pid_r), int(bid_r)
                bound_by_plan.setdefault(pi, []).append(bi)
                if r_used and int(r_used) > 0:
                    runs_by_plan.setdefault(pi, {})[bi] = int(r_used)
        except Exception:
            log.debug("读取子计划蓝图绑定失败", exc_info=True)
        for cid, tid, c_gid, status, c_runs, c_par, src_raw, started_at, calc_sec, c_activity in rows:
            if not tid:
                continue
            c_gid_i = int(c_gid or 0)
            sources = {int(x) for x in str(src_raw or "").split(",") if x.strip().isdigit()}
            is_shared = c_gid_i == -1 or len(sources) >= 2
            belongs_to_plan = (plan_id > 0 and plan_id in sources) or (not is_shared and gid > 0 and c_gid_i == gid)
            if not belongs_to_plan:
                continue
            rem = plan_execution.remaining_seconds(
                {"status": status, "started_at": started_at, "calculated_time": calc_sec}
            )
            tid_i = int(tid)
            cid_i = int(cid)
            runs_i = max(1, int(c_runs or 1))
            par_i = max(1, int(c_par or 1))
            cov = evaluate_binding_coverage(
                conn,
                bound_by_plan.get(cid_i, []),
                par_i,
                runs_i,
                activity=str(c_activity or ""),
                runs_map=runs_by_plan.get(cid_i),
            )
            entry = {
                "plan_id": cid_i,
                "status": str(status or "pending"),
                "runs": runs_i,
                "parallels": par_i,
                "calculated_time": int(calc_sec or 0),
                "bound_count": cov["capacity"],
                "need_count": cov["need"],
                "bound_runs": cov["total_bound_runs"],
                "total_runs_needed": cov["total_runs_needed"],
                "missing_runs": cov["missing_runs"],
                "bp_ready": cov["ready"],
                "is_shared": is_shared,
                "shared_mother_count": len(sources) if is_shared else 1,
                "remaining_sec": int(rem) if rem is not None else None,
            }
            if tid_i not in out or not is_shared:
                out[tid_i] = entry
    return out


def _load_hangar_inventory(db: Any, hangar_id: int | None) -> dict[int, float]:
    if not hangar_id:
        return {}
    with db.connect("user") as conn:
        rows = conn.execute(
            "SELECT type_id, SUM(quantity) FROM inventory_items WHERE hangar_id = ? GROUP BY type_id",
            (int(hangar_id),),
        ).fetchall()
    return {int(r[0]): float(r[1] or 0.0) for r in rows if r and r[0]}


def _build_raw_tree(
    bp_conn: Any,
    user_conn: Any,
    type_id: int,
    qty: float,
    *,
    depth: int,
    me_override: int | None,
    visited: frozenset[int],
    bp_cache: dict[int, dict[str, Any] | None],
    recipe_cache: dict[int, tuple[int, str, int, list[tuple[int, int]]] | None],
    collected_ids: set[int],
    structure_mat_saving: float = 1.0,
) -> dict[str, Any]:
    tid = int(type_id)
    collected_ids.add(tid)
    node: dict[str, Any] = {
        "type_id": tid,
        "qty": float(qty),
        "depth": depth,
        "is_root": depth == 0,
        "makeable": False,
        "activity": "manufacturing",
        "blueprint_type_id": None,
        "output_per_run": 1,
        "runs_needed": 0,
        "has_blueprint": False,
        "bp_me": 0,
        "bp_te": 0,
        "bp_runs_avail": None,
        "eiv_qty": 0,
        "children": [],
    }
    if depth >= _MAX_DEPTH or tid in visited or qty <= 0:
        return node

    if tid not in recipe_cache:
        act = "manufacturing"
        bp_info = _find_blueprint_for_product(bp_conn, tid, "manufacturing")
        if bp_info is None:
            act = "reaction"
            bp_info = _find_blueprint_for_product(bp_conn, tid, "reaction")
        if bp_info is None:
            recipe_cache[tid] = None
        else:
            bp_id, out_qty = int(bp_info[0]), max(int(bp_info[1] or 1), 1)
            mats = [(int(m[0]), int(m[1])) for m in _get_materials(bp_conn, bp_id, act)]
            recipe_cache[tid] = (bp_id, act, out_qty, mats) if mats else None

    rec = recipe_cache[tid]
    if rec is None:
        return node

    bp_id, act, out_qty, mats = rec
    if bp_id not in bp_cache:
        raw_bp = best_inventory_blueprint(user_conn, bp_id)
        if raw_bp is not None and "is_bpo" not in raw_bp and hasattr(user_conn, "execute"):
            bp_row = user_conn.execute(
                "SELECT is_bpo, COALESCE(runs, 0), COALESCE(quantity, 1) FROM user.user_blueprints "
                "WHERE blueprint_type_id=? ORDER BY is_bpo DESC, me_level DESC, te_level DESC LIMIT 1",
                (bp_id,),
            ).fetchone()
            if bp_row:
                raw_bp = {
                    **raw_bp,
                    "is_bpo": bool(bp_row[0]),
                    "runs": max(0, int(bp_row[1]) * max(1, int(bp_row[2]))),
                }
        bp_cache[bp_id] = raw_bp
    inv_bp = bp_cache[bp_id]

    if me_override is not None:
        eff_me = int(me_override)
    elif inv_bp is not None:
        raw_me = inv_bp.get("me") if "me" in inv_bp else inv_bp.get("me_level")
        eff_me = int(raw_me or 0)
    else:
        eff_me = 0
    if act == "reaction":
        eff_me = 0

    raw_te = (inv_bp.get("te") if "te" in inv_bp else inv_bp.get("te_level")) if inv_bp else 0
    runs_needed = max(1, math.ceil(float(qty) / out_qty))
    node.update(
        {
            "makeable": True,
            "activity": act,
            "blueprint_type_id": bp_id,
            "output_per_run": out_qty,
            "runs_needed": runs_needed,
            "has_blueprint": inv_bp is not None,
            "bp_me": eff_me,
            "bp_te": int(raw_te or 0),
            "bp_runs_avail": None if (not inv_bp or inv_bp.get("is_bpo")) else int(inv_bp.get("runs") or 0),
        }
    )

    next_visited = visited | {tid}
    children: list[dict[str, Any]] = []
    for mat_id, base_qty in mats:
        mid = int(mat_id)
        collected_ids.add(mid)
        need = float(
            calc_material_for_runs(
                int(base_qty),
                me_level=eff_me,
                runs=runs_needed,
                structure_mat_saving=structure_mat_saving if act != "reaction" else 1.0,
            )
        )
        if need <= 0:
            continue
        child = _build_raw_tree(
            bp_conn,
            user_conn,
            mid,
            need,
            depth=depth + 1,
            me_override=None,
            visited=next_visited,
            bp_cache=bp_cache,
            recipe_cache=recipe_cache,
            collected_ids=collected_ids,
            structure_mat_saving=structure_mat_saving,
        )
        child["eiv_qty"] = int(base_qty) * int(runs_needed)
        children.append(child)
    node["children"] = children
    return node


def _estimate_node_job_fee(
    pricing_svc: Any,
    node: dict[str, Any],
    *,
    system_id: int | None,
    hub: str,
    facility_tax_pct: float | None,
    structure_cost_mult: float = 1.0,
    adj_cache: dict[int, float],
) -> float:
    """按 EVE 加法公式估算节点作业安装费；EIV 取子节点 ME0 基础用量 `eiv_qty`。"""
    if not node["makeable"] or not node["children"]:
        return 0.0
    eiv_items: list[tuple[int, float]] = []
    for c in node["children"]:
        cid = int(c["type_id"])
        if cid not in adj_cache:
            adj_cache[cid] = float(pricing_svc.get_adjusted_price(cid) or 0.0)
        eiv_items.append((int(c.get("eiv_qty") or 0), adj_cache[cid]))
    eiv = calc_eiv(eiv_items)
    sci = float(pricing_svc.get_system_cost_index(system_id, node["activity"], hub) or 0.0)
    tax = float(facility_tax_pct) / 100.0 if facility_tax_pct is not None else FACILITY_TAX_NPC
    return float(
        calc_job_cost_fees(
            eiv=eiv,
            sci=sci,
            structure_mult=structure_cost_mult,
            facility_tax=tax,
        )["total_fee"]
    )


def _evaluate_node(
    node: dict[str, Any],
    *,
    prices: dict[int, dict[str, Any]],
    existing_child_plans: dict[int, dict[str, Any]],
    pricing_svc: Any,
    system_id: int | None,
    hub: str,
    facility_tax_pct: float | None,
    structure_cost_mult: float = 1.0,
    adj_cache: dict[int, float],
    all_makeable_ids: set[int],
    recommended_make_ids: set[int],
    min_save_pct: float = 5.0,
    min_save_isk: float = 0.0,
) -> dict[str, Any]:
    tid = int(node["type_id"])
    pinfo = prices.get(tid, {})
    unit_price = float(pinfo.get("unit_price") or 0.0)
    qty = float(node["qty"])
    outsource_total = qty * unit_price

    eval_children = [
        _evaluate_node(
            c,
            prices=prices,
            existing_child_plans=existing_child_plans,
            pricing_svc=pricing_svc,
            system_id=system_id,
            hub=hub,
            facility_tax_pct=facility_tax_pct,
            structure_cost_mult=structure_cost_mult,
            adj_cache=adj_cache,
            all_makeable_ids=all_makeable_ids,
            recommended_make_ids=recommended_make_ids,
            min_save_pct=min_save_pct,
            min_save_isk=min_save_isk,
        )
        for c in node["children"]
    ]

    is_root = bool(node["is_root"])
    makeable = bool(node["makeable"]) and bool(eval_children)
    child_info = None if is_root else existing_child_plans.get(tid)
    sell_vol = float(pinfo.get("sell_volume") or 0.0)
    daily_vol = float(pinfo.get("daily_volume") or 0.0)
    sell_price_v = float(pinfo.get("sell_price") or 0.0)
    sell_short = bool((sell_vol > 0 and qty > sell_vol) or (sell_vol == 0 and sell_price_v <= 0))
    make_savings_pct: float | None = None
    marginal_savings = False
    if not makeable:
        current_mode = "buy"
        recommended_mode = "buy"
        node_job_fee = 0.0
        make_total_optimal = None
        make_total_current = None
        make_savings = None
        optimal_cost = outsource_total
        current_cost = outsource_total
    else:
        node_job_fee = _estimate_node_job_fee(
            pricing_svc,
            node,
            system_id=system_id,
            hub=hub,
            facility_tax_pct=facility_tax_pct,
            structure_cost_mult=structure_cost_mult,
            adj_cache=adj_cache,
        )
        make_total_optimal = sum(float(c["optimal_cost"]) for c in eval_children) + node_job_fee
        make_total_current = sum(float(c["current_cost"]) for c in eval_children) + node_job_fee
        if is_root:
            current_mode = "make"
            recommended_mode = "make"
            make_savings = outsource_total - make_total_optimal
            make_savings_pct = round((make_savings / outsource_total * 100.0), 2) if outsource_total > 0 else 0.0
            optimal_cost = make_total_optimal
            current_cost = make_total_current
        else:
            all_makeable_ids.add(tid)
            make_savings = outsource_total - make_total_optimal
            make_savings_pct = round((make_savings / outsource_total * 100.0), 2) if outsource_total > 0 else 0.0
            if (make_savings > 0 and make_savings_pct >= min_save_pct and make_savings >= min_save_isk) or (
                sell_short and make_savings >= 0
            ):
                recommended_mode = "make"
                recommended_make_ids.add(tid)
            elif make_savings > 0:
                recommended_mode = "buy"
                marginal_savings = True
            else:
                recommended_mode = "buy"
            current_mode = "make" if child_info is not None else "buy"
            optimal_cost = make_total_optimal if recommended_mode == "make" else outsource_total
            current_cost = make_total_current if current_mode == "make" else outsource_total

    return {
        "type_id": tid,
        "child_plan_id": child_info["plan_id"] if child_info else None,
        "child_status": child_info["status"] if child_info else None,
        "child_remaining_sec": child_info["remaining_sec"] if child_info else None,
        "child_parallels": int(child_info["parallels"]) if child_info else None,
        "child_runs": int(child_info["runs"]) if child_info else None,
        "child_calculated_time": int(child_info["calculated_time"]) if child_info else None,
        "child_bound_count": int(child_info["bound_count"]) if child_info else None,
        "child_need_count": int(child_info["need_count"]) if child_info else None,
        "child_bound_runs": int(child_info["bound_runs"]) if child_info else None,
        "child_total_runs_needed": int(child_info["total_runs_needed"]) if child_info else None,
        "child_missing_runs": int(child_info["missing_runs"]) if child_info else None,
        "child_bp_ready": bool(child_info["bp_ready"]) if child_info else None,
        "is_shared": bool(child_info["is_shared"]) if child_info else False,
        "shared_mother_count": int(child_info["shared_mother_count"]) if child_info else 0,
        "name": str(pinfo.get("name") or tid),
        "group_name": str(pinfo.get("group_name") or ""),
        "volume": float(pinfo.get("volume") or 0.0),
        "qty": qty,
        "depth": int(node["depth"]),
        "is_root": is_root,
        "makeable": makeable,
        "activity": node["activity"],
        "blueprint_type_id": node["blueprint_type_id"],
        "has_blueprint": bool(node["has_blueprint"]),
        "bp_me": int(node["bp_me"]),
        "bp_te": int(node["bp_te"]),
        "bp_runs_avail": node["bp_runs_avail"],
        "runs_needed": int(node["runs_needed"]),
        "output_per_run": int(node["output_per_run"]),
        "order_type": str(pinfo.get("order_type") or "sell"),
        "default_order_type": str(pinfo.get("default_order_type") or "sell"),
        "is_override": bool(pinfo.get("is_override")),
        "fallback": bool(pinfo.get("fallback")),
        "auto_promoted_sell": bool(pinfo.get("auto_promoted_sell")),
        "liquidity_reason": str(pinfo.get("liquidity_reason") or ""),
        "sell_volume": sell_vol,
        "daily_volume": daily_vol,
        "sell_short": sell_short,
        "tier_label": str(pinfo.get("tier_label") or "非标/组件"),
        "buy_price": float(pinfo.get("buy_price") or 0.0),
        "sell_price": float(pinfo.get("sell_price") or 0.0),
        "unit_price": unit_price,
        "outsource_total": outsource_total,
        "node_job_fee": node_job_fee,
        "make_total_optimal": make_total_optimal,
        "make_total_current": make_total_current,
        "make_savings": make_savings,
        "make_savings_pct": make_savings_pct,
        "marginal_savings": marginal_savings,
        "recommended_mode": recommended_mode,
        "current_mode": current_mode,
        "optimal_cost": optimal_cost,
        "current_cost": current_cost,
        "children": eval_children,
    }


def _collect_leaves_and_missing(
    node: dict[str, Any],
    *,
    mode_field: str,
    leaf_qty: dict[int, dict[str, Any]],
    missing_bps: dict[int, dict[str, Any]],
) -> None:
    mode = node.get(mode_field) or "buy"
    if node["makeable"] and mode == "make" and node["children"]:
        if not node["is_root"] and not node["has_blueprint"]:
            tid = int(node["type_id"])
            missing_bps[tid] = {
                "type_id": tid,
                "name": node["name"],
                "blueprint_type_id": node["blueprint_type_id"],
                "runs_needed": node["runs_needed"],
            }
        for c in node["children"]:
            _collect_leaves_and_missing(c, mode_field=mode_field, leaf_qty=leaf_qty, missing_bps=missing_bps)
        return
    if node["is_root"]:
        return
    tid = int(node["type_id"])
    cur = leaf_qty.get(tid)
    if cur is None:
        leaf_qty[tid] = {
            "type_id": tid,
            "name": node["name"],
            "group_name": node["group_name"],
            "volume": node["volume"],
            "qty": float(node["qty"]),
            "unit_price": float(node["unit_price"]),
            "buy_price": float(node["buy_price"]),
            "sell_price": float(node["sell_price"]),
            "order_type": node["order_type"],
            "default_order_type": node["default_order_type"],
            "is_override": node["is_override"],
            "auto_promoted_sell": bool(node.get("auto_promoted_sell")),
            "liquidity_reason": str(node.get("liquidity_reason") or ""),
            "sell_volume": float(node.get("sell_volume") or 0.0),
            "daily_volume": float(node.get("daily_volume") or 0.0),
            "sell_short": bool(node.get("sell_short")),
            "tier_label": node["tier_label"],
        }
    else:
        cur["qty"] += float(node["qty"])


def _scenario_summary(cost: float, revenue: float, market_fee: float) -> dict[str, float]:
    total_cost = float(cost) + float(market_fee)
    profit = float(revenue) - total_cost
    margin_pct = (profit / total_cost * 100.0) if total_cost > 0 else 0.0
    return {
        "total_cost": round(total_cost, 2),
        "profit": round(profit, 2),
        "margin_pct": round(margin_pct, 2),
    }


def build_plan_decision_tree(
    plan: dict[str, Any],
    *,
    price_mode: str | None = None,
    mat_mult: float | None = None,
    prod_price_type: str | None = None,
    prod_mult: float | None = None,
    min_save_pct: float | None = None,
    min_save_isk: float | None = None,
    container: Any = None,
) -> dict[str, Any]:
    """构建单条计划的自底向上 BOM 制造/外购决策树与三方案对比。

    Returns:
        包含 `tree`、`scenarios`（全外购/当前配置/智能最优）、`leaf_materials`
        （区分 `buy_orders`/`sell_orders`）与 `missing_blueprints` 的结构化字典。
    """
    c = container if container is not None else get_container()
    ps = user_settings.get_price_settings()
    eff_mode = str(price_mode or ps.get("mat_price_type") or "tiered").strip().lower()
    if eff_mode not in ("tiered", "buy", "sell"):
        eff_mode = "tiered"
    eff_mat_mult = float(mat_mult if mat_mult is not None else (ps.get("mat_mult") or 1.0))
    eff_prod_type = str(prod_price_type or ps.get("prod_price_type") or "sell").strip().lower()
    eff_prod_mult = float(prod_mult if prod_mult is not None else (ps.get("prod_mult") or 1.0))
    eff_min_save_pct = max(
        0.0,
        min(50.0, float(min_save_pct) if min_save_pct is not None else user_settings.get_min_make_save_pct()),
    )
    eff_min_save_isk = max(
        0.0,
        float(min_save_isk) if min_save_isk is not None else user_settings.get_min_make_save_isk(),
    )
    mat_hub = str(plan.get("mat_hub") or ps.get("mat_hub") or "Jita")
    overrides = user_settings.get_material_price_overrides()

    runs = max(int(plan.get("runs") or 1), 1)
    parallels = max(int(plan.get("parallels") or 1), 1)
    total_runs = runs * parallels
    root_type_id = int(plan.get("product_type_id") or 0)
    me_level = int(plan.get("me_level") or 0)
    raw_facility_tax = plan.get("facility_tax")
    facility_tax_pct = float(raw_facility_tax) if raw_facility_tax is not None else None
    system_id = plan.get("solar_system_id")
    mat_hangar_id = int(plan.get("mat_hangar_id") or 0) or None

    from services.industry.hangar_industry_config import resolve_hangar_industry_config

    hangar_cfg = resolve_hangar_industry_config(
        mat_hangar_id,
        activity=str(plan.get("activity") or "manufacturing"),
        product_type_id=root_type_id,
        system_id=system_id,
        _db=c.db,
    )
    structure_mat_saving = float(hangar_cfg.get("structure_mat_saving") or 1.0)
    plan_cost_mult = float(plan.get("facility_cost_mult") or 1.0)
    structure_cost_mult = (
        plan_cost_mult if plan_cost_mult != 1.0 else float(hangar_cfg.get("structure_cost_mult") or 1.0)
    )
    if facility_tax_pct is None and hangar_cfg.get("facility_tax") is not None:
        facility_tax_pct = float(hangar_cfg["facility_tax"])

    existing_child_plans = _collect_existing_child_plans(c.db, plan)
    inv_map = _load_hangar_inventory(c.db, mat_hangar_id)

    collected_ids: set[int] = set()
    with c.db.connect("bp", "user") as conn:
        bp_info = _find_blueprint_for_product(conn, root_type_id, "manufacturing")
        if bp_info is None:
            bp_info = _find_blueprint_for_product(conn, root_type_id, "reaction")
        root_out_per_run = max(int(bp_info[1] or 1), 1) if bp_info else 1
        root_qty = total_runs * root_out_per_run
        raw_tree = _build_raw_tree(
            conn,
            conn,
            root_type_id,
            root_qty,
            depth=0,
            me_override=me_level,
            visited=frozenset(),
            bp_cache={},
            recipe_cache={},
            collected_ids=collected_ids,
            structure_mat_saving=structure_mat_saving,
        )

    pricing_svc = c.pricing_service
    prices = tiered_pricing.get_tiered_prices(
        c.db,
        pricing_svc,
        collected_ids,
        hub=mat_hub,
        global_mode=eff_mode,
        overrides=overrides,
        mat_mult=eff_mat_mult,
    )

    all_makeable_ids: set[int] = set()
    recommended_make_ids: set[int] = set()
    tree = _evaluate_node(
        raw_tree,
        prices=prices,
        existing_child_plans=existing_child_plans,
        pricing_svc=pricing_svc,
        system_id=system_id,
        hub=mat_hub,
        facility_tax_pct=facility_tax_pct,
        structure_cost_mult=structure_cost_mult,
        adj_cache={},
        all_makeable_ids=all_makeable_ids,
        recommended_make_ids=recommended_make_ids,
        min_save_pct=eff_min_save_pct,
        min_save_isk=eff_min_save_isk,
    )

    plan_char = str(plan.get("char_name") or "").strip()
    char_config = resolve_char_config(char_name=plan_char) or {} if plan_char else {}
    val_price_mat = "sell" if eff_mode == "tiered" else eff_mode
    try:
        val_dto = item_valuation_service.evaluate_plan_cost_breakdown(
            {**plan, "me": me_level, "te": int(plan.get("te_level") or 0)},
            char_config=char_config,
            price_type_mat=val_price_mat,
            price_type_prod=eff_prod_type,
            mat_mult=eff_mat_mult,
            prod_mult=eff_prod_mult,
            container=c,
        )
        m = val_dto.get("metrics") or {}
        bd = m.get("breakdown") or {}
        mult = max(int(val_dto.get("total_mult") or total_runs), 1)
        revenue = float(m.get("revenue") or 0.0)
        market_fee = (
            float(bd.get("broker_init") or 0.0)
            + float(bd.get("broker_relist") or 0.0)
            + float(bd.get("sales_tax") or 0.0)
        ) * mult
    except Exception:
        log.debug("计算根计划估值与税费失败，回退外购总额", exc_info=True)
        revenue = float(tree["outsource_total"])
        market_fee = 0.0

    all_outsource_cost = sum(float(ch["outsource_total"]) for ch in tree["children"]) + float(tree["node_job_fee"])
    current_cost = float(tree["current_cost"])
    optimal_cost = float(tree["optimal_cost"])

    all_out = _scenario_summary(all_outsource_cost, revenue, market_fee)
    cur_sc = _scenario_summary(current_cost, revenue, market_fee)
    opt_sc = _scenario_summary(optimal_cost, revenue, market_fee)
    opt_sc["savings_vs_outsource"] = round(all_outsource_cost - optimal_cost, 2)
    cur_sc["savings_vs_outsource"] = round(all_outsource_cost - current_cost, 2)

    leaf_qty: dict[int, dict[str, Any]] = {}
    missing_bps: dict[int, dict[str, Any]] = {}
    _collect_leaves_and_missing(tree, mode_field="current_mode", leaf_qty=leaf_qty, missing_bps=missing_bps)

    leaf_items: list[dict[str, Any]] = []
    for tid, info in sorted(leaf_qty.items(), key=lambda kv: -kv[1]["qty"] * kv[1]["unit_price"]):
        need = float(info["qty"])
        stock = float(inv_map.get(tid, 0.0))
        to_buy = max(0.0, need - stock)
        leaf_items.append(
            {
                **info,
                "needed": round(need, 2),
                "in_stock": round(stock, 2),
                "to_buy": round(to_buy, 2),
                "total": round(to_buy * float(info["unit_price"]), 2),
            }
        )

    buy_orders = [x for x in leaf_items if x["order_type"] == "buy"]
    sell_orders = [x for x in leaf_items if x["order_type"] == "sell"]

    root_plan_id = int(plan.get("id") or 0)
    root_bound_count = 0
    root_need_count = max(1, int(plan.get("parallels") or 1))
    root_total_runs = max(1, int(plan.get("runs") or 1) * root_need_count)
    root_bound_runs = 0
    root_missing_runs = root_total_runs
    root_bp_ready = False
    if root_plan_id > 0:
        from services.industry import plan_execution

        try:
            st = plan_execution.get_plan_binding_state(root_plan_id)
            root_bound_count = int(st.get("capacity") or 0)
            root_need_count = max(1, int(st.get("need") or root_need_count))
            root_total_runs = max(1, int(st.get("total_runs_needed") or root_total_runs))
            root_bound_runs = int(st.get("total_bound_runs") or 0)
            root_missing_runs = int(st.get("missing_runs") or 0)
            root_bp_ready = bool(st.get("ready", root_bound_count >= root_need_count and root_missing_runs == 0))
        except Exception:
            log.debug("读取根计划蓝图绑定状态失败 (plan_id=%s)", root_plan_id, exc_info=True)
            root_bound_count = 0

    return {
        "plan_id": root_plan_id,
        "root_bound_count": root_bound_count,
        "root_need_count": root_need_count,
        "root_bound_runs": root_bound_runs,
        "root_total_runs_needed": root_total_runs,
        "root_missing_runs": root_missing_runs,
        "root_bp_ready": root_bp_ready,
        "root_calculated_time": int(plan.get("calculated_time") or 0),
        "is_manual_decision": root_plan_id in user_settings.get_manual_decision_plan_ids(),
        "product_type_id": root_type_id,
        "product_name": tree["name"],
        "price_mode": eff_mode,
        "min_save_pct": round(eff_min_save_pct, 2),
        "min_save_isk": round(eff_min_save_isk, 2),
        "mat_hub": mat_hub,
        "revenue": round(revenue, 2),
        "market_fee": round(market_fee, 2),
        "tree": tree,
        "scenarios": {
            "all_outsource": all_out,
            "current_plan": cur_sc,
            "optimal_plan": opt_sc,
        },
        "all_makeable_ids": sorted(all_makeable_ids),
        "existing_make_ids": sorted(set(existing_child_plans) & all_makeable_ids),
        "shared_make_ids": sorted(
            tid for tid, info in existing_child_plans.items() if info["is_shared"] and tid in all_makeable_ids
        ),
        "recommended_make_ids": sorted(recommended_make_ids),
        "leaf_materials": {
            "all": leaf_items,
            "buy_orders": buy_orders,
            "sell_orders": sell_orders,
            "buy_total": round(sum(x["total"] for x in buy_orders), 2),
            "sell_total": round(sum(x["total"] for x in sell_orders), 2),
        },
        "missing_blueprints": list(missing_bps.values()),
        "overrides": {str(k): v for k, v in overrides.items()},
    }
