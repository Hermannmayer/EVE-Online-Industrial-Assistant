"""生产计划树形列表字段补齐、子项省钱/蓝图缺口聚合与状态栏统计缓存。"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any, cast

from core.cache import TtlLRUCache
from core.cache_generation import register_cache_invalidator
from core.constants import (
    PLAN_RUNNING_STATUSES,
    PLAN_STATUS_PENDING,
    PLAN_TERMINAL_STATUSES,
    TRADE_HUB_IDS,
)
from core.container import get_container
from core.logger import log
from services.industry import (
    bp_flow_planner,
    launcher_service,
    plan_aggregator,
    plan_execution,
    plan_job_kinds,
    plan_service,
)
from services.infra import name_resolver, user_settings
from services.infra.event_bus import (
    EVENT_CHAR_CONFIG_CHANGED,
    EVENT_HANGAR_CONFIG_CHANGED,
    EVENT_INVENTORY_CHANGED,
    EVENT_PLANS_CHANGED,
    get_event_bus,
)
from services.storage import inventory_manager

from .._i18n_text import text as t
from .schemas import _activity_label, _recalculate_plan_metrics_safe


def _enrich_plan_list_rows(ordered: list[dict[str, Any]], db: Any) -> list[dict[str, Any]]:
    """为树形排序后的计划列表补齐 QML 20 列及前端扩展字段。"""
    from services.industry.plan_category import category_symbol

    bp_ids: set[int] = set()
    for p in ordered:
        for bid in p.get("bound_blueprint_ids") or []:
            if bid:
                bp_ids.add(int(bid))
        if p.get("assigned_blueprint_id"):
            bp_ids.add(int(p["assigned_blueprint_id"]))

    bp_runs_map: dict[int, tuple[bool, int]] = {}
    if bp_ids:
        try:
            with db.connect("user") as conn:
                ph = ",".join("?" for _ in bp_ids)
                for bid, is_bpo, qty, runs in conn.execute(
                    f"SELECT id, is_bpo, quantity, runs FROM user_blueprints WHERE id IN ({ph})",
                    tuple(bp_ids),
                ).fetchall():
                    bp_runs_map[int(bid)] = (bool(is_bpo), max(0, int(qty or 0) * int(runs or 0)))
        except Exception:
            log.debug("读取绑定蓝图可用流程失败", exc_info=True)

    child_groups = {
        int(p.get("group_id") or p.get("group_number") or 0)
        for p in ordered
        if not p.get("_synthetic")
        and int(p.get("child_level") or p.get("sub_level") or 0) > 0
        and not (int(p.get("group_id") or p.get("group_number") or 0) == -1 or plan_service._is_shared_child(p))
    }
    has_shared = any(
        not p.get("_synthetic")
        and (int(p.get("group_id") or p.get("group_number") or 0) == -1 or plan_service._is_shared_child(p))
        for p in ordered
    )

    by_group_tid: dict[tuple[int, int], int] = {}
    mother_by_group: dict[int, int] = {}
    for p in ordered:
        pid = p.get("id")
        if not pid or p.get("_synthetic"):
            continue
        gid = int(p.get("group_id") or p.get("group_number") or 0)
        tid = int(p.get("product_type_id") or 0)
        lvl = int(p.get("child_level") or p.get("sub_level") or 0)
        if gid and tid:
            by_group_tid[(gid, tid)] = int(pid)
        if gid and lvl == 0 and gid not in mother_by_group:
            mother_by_group[gid] = int(pid)

    now_utc = datetime.now(UTC)
    enriched: list[dict[str, Any]] = []
    for p in ordered:
        row = dict(p)
        is_syn = bool(row.get("_synthetic"))
        is_shared_row = (not is_syn) and (
            int(row.get("group_id") or row.get("group_number") or 0) == -1 or plan_service._is_shared_child(row)
        )
        if is_shared_row:
            row["group_id"] = -1
        row["is_shared"] = is_shared_row
        gid = int(row.get("group_id") or row.get("group_number") or 0)
        lvl = int(row.get("child_level") or row.get("sub_level") or 0)
        act = plan_job_kinds.normalize(row.get("activity"))
        cat = str(row.get("category") or "manufacturing")

        rem = None if is_syn else plan_execution.remaining_seconds(row, now=now_utc)
        rem_text = "" if is_syn else launcher_service.fmt_remaining(row)

        bound = list(row.get("bound_blueprint_ids") or [])
        if not bound and row.get("assigned_blueprint_id"):
            bound = [int(row["assigned_blueprint_id"])]
        bp_runs: int | None = None
        if bound:
            if any(bp_runs_map.get(int(bid), (False, 0))[0] for bid in bound):
                bp_runs = None
            else:
                bp_runs = sum(bp_runs_map.get(int(bid), (False, 0))[1] for bid in bound)

        parent_id: int | None = None
        if not is_syn and lvl > 0 and gid:
            ptid = int(row.get("component_parent_type_id") or 0)
            if ptid and (gid, ptid) in by_group_tid and by_group_tid[(gid, ptid)] != row.get("id"):
                parent_id = by_group_tid[(gid, ptid)]
            elif gid in mother_by_group and mother_by_group[gid] != row.get("id"):
                parent_id = mother_by_group[gid]

        raw_margin = float(row.get("margin") or 0.0)
        raw_mkt = row.get("market_margin")
        market_margin = (
            raw_margin if (raw_mkt is None or (float(raw_mkt) == 0.0 and raw_margin != 0.0)) else float(raw_mkt)
        )
        raw_pers = row.get("personal_margin")
        personal_margin = (
            market_margin
            if (raw_pers is None or (float(raw_pers) == 0.0 and market_margin != 0.0))
            else float(raw_pers)
        )

        row["indent"] = 0 if is_syn else lvl
        row["parent_id"] = parent_id
        row["has_children"] = (
            (has_shared if gid == -1 else (gid in child_groups)) if (is_syn or lvl == 0) and gid else False
        )
        row["activity"] = act
        row["activity_id"] = act
        row["activity_label"] = _activity_label(act)
        row["job_kind"] = plan_job_kinds.output_kind(act)
        row["category_symbol"] = category_symbol(cat)
        row["remaining_sec"] = rem
        row["remaining_text"] = rem_text
        row["me"] = int(row.get("me_level") or 0)
        row["te"] = int(row.get("te_level") or 0)
        row["bp_runs"] = bp_runs
        row["market_margin"] = float(market_margin or 0.0)
        row["personal_margin"] = float(personal_margin or 0.0)
        row["daily_output"] = float(row.get("daily_output") or 0.0)
        row["output_hangar"] = str(row.get("output_hangar") or "")
        row["bound_capacity"] = int(row.get("bound_capacity") or 0)
        row["need_blueprints"] = int(row.get("need_blueprints") or 1)
        row["material_waiting"] = int(row.get("material_waiting") or 0)
        row["material_status"] = row.get("material_status")
        row["material_short_tip"] = str(row.get("material_short_tip") or "")
        row["materials_ready"] = int(row.get("materials_ready") or 0)
        row["make_cost"] = row.get("make_cost")
        row["sub_savings"] = None
        row["sub_outsource_total"] = None
        row["sub_sell_short"] = False
        row["sub_reason"] = ""
        row["mat_hangar_id"] = row.get("mat_hangar_id")
        row["deposit_hangar_id"] = row.get("deposit_hangar_id")
        row["decryptor_type_id"] = row.get("decryptor_type_id")
        row["success_rate"] = row.get("success_rate")
        if not is_syn and plan_job_kinds.is_science(act):
            row["is_cost_only"] = act != "invention"
            sci_metrics = _recalculate_plan_metrics_safe(row) or {}
            raw_sci_bd = sci_metrics.get("breakdown")
            sci_bd: dict[str, Any] = raw_sci_bd if isinstance(raw_sci_bd, dict) else {}
            if sci_metrics:
                total_cost_val = float(
                    sci_metrics.get("total_cost") or sci_bd.get("total_cost") or row.get("material_cost") or 0.0
                )
                unit_cost_val = float(sci_metrics.get("unit_research_cost") or sci_bd.get("unit_research_cost") or 0.0)
                row["total_cost"] = total_cost_val
                row["unit_research_cost"] = unit_cost_val
                if unit_cost_val > 0:
                    row["make_cost"] = unit_cost_val
                row["is_cost_only"] = bool(sci_metrics.get("is_cost_only", act != "invention"))
                row["expected_runs"] = sci_bd.get("expected_runs")
                row["runs_per_bpc"] = sci_bd.get("runs_per_bpc")
                row["time_per_job"] = sci_bd.get("time_per_job")
                if sci_bd.get("total_time") is not None:
                    row["calculated_time"] = int(round(float(sci_bd.get("total_time") or 0)))
                if sci_bd.get("success_rate") is not None:
                    row["success_rate"] = float(sci_bd["success_rate"])
                if act == "invention":
                    row["downstream_available"] = bool(sci_bd.get("downstream_available", False))
                    row["downstream_product_type_id"] = int(sci_bd.get("downstream_product_type_id") or 0)
                    row["downstream_product_name"] = str(sci_bd.get("downstream_product_name") or "")
                    row["downstream_margin"] = float(sci_bd.get("expected_margin_pct") or 0.0)
                    row["output_me"] = int(sci_bd.get("output_me") or 2)
                    row["output_te"] = int(sci_bd.get("output_te") or 4)
                    if sci_bd.get("downstream_available"):
                        row["profit"] = float(sci_metrics.get("profit") or 0.0)
                        row["margin"] = float(sci_metrics.get("margin") or 0.0)
                        row["market_margin"] = float(sci_metrics.get("margin") or 0.0)
                        row["personal_margin"] = float(sci_metrics.get("margin") or 0.0)
                else:
                    row["profit"] = 0.0
                    row["margin"] = 0.0
                    row["market_margin"] = 0.0
                    row["personal_margin"] = 0.0
        enriched.append(row)

    _attach_children_sub_savings(enriched, db)
    _attach_children_bp_short_summary(enriched, db)
    with db.connect("ref") as ref_conn:
        name_resolver.localize_stored_item_names(ref_conn, enriched, id_key="product_type_id", name_key="product_name")
        name_resolver.localize_stored_item_names(
            ref_conn, enriched, id_key="downstream_product_type_id", name_key="downstream_product_name"
        )
    return enriched


def _attach_children_sub_savings(rows: list[dict[str, Any]], db: Any) -> None:
    """按不扣销售税的市场外购价 - 自制总成本计算子项真实省钱额与自制原因。"""
    from services.market import tiered_pricing

    children = [
        r
        for r in rows
        if not r.get("_synthetic")
        and int(r.get("indent") or r.get("child_level") or r.get("sub_level") or 0) > 0
        and r.get("product_type_id")
    ]
    if not children:
        return
    tids = sorted({int(r["product_type_id"]) for r in children if r.get("product_type_id")})
    if not tids:
        return
    ps = user_settings.get_price_settings()
    mat_hub = str(ps.get("mat_hub") or "Jita")
    mat_mode = str(ps.get("mat_price_type") or "tiered")
    price_map: dict[int, dict[str, Any]] = {}
    out_qty_map: dict[int, int] = {}
    try:
        price_map = tiered_pricing.get_tiered_prices(
            db,
            get_container().pricing_service,
            tids,
            hub=mat_hub,
            global_mode=mat_mode,
        )
    except Exception:
        log.debug("计算子项不扣税外购价失败", exc_info=True)
    try:
        ph = ",".join("?" for _ in tids)
        with db.connect("bp") as bconn:
            for tid_r, qty_r in bconn.execute(
                f"SELECT product_type_id, MAX(COALESCE(quantity, 1)) FROM blueprint_products "
                f"WHERE product_type_id IN ({ph}) AND activity IN ('manufacturing', 'reaction') "
                "GROUP BY product_type_id",
                tuple(tids),
            ).fetchall():
                out_qty_map[int(tid_r)] = max(1, int(qty_r or 1))
    except Exception:
        log.debug("读取子项单轮产出失败", exc_info=True)

    for r in children:
        tid = int(r["product_type_id"])
        runs = max(1, int(r.get("runs") or 1))
        par = max(1, int(r.get("parallels") or 1))
        per_run = max(1, out_qty_map.get(tid, 1))
        total_qty = float(runs * par * per_run)
        cost = float(r.get("cost") or r.get("material_cost") or 0.0)
        pinfo = price_map.get(tid) or {}
        unit_price = float(pinfo.get("sell_price") or pinfo.get("unit_price") or 0.0)
        sell_vol = float(pinfo.get("sell_volume") or 0.0)
        if unit_price <= 0.0 and sell_vol <= 0.0:
            r["sub_sell_short"] = True
            r["sub_reason"] = t("盘口缺货", "No sell orders")
            continue
        outsource_total = total_qty * unit_price
        savings = outsource_total - cost
        sell_short = bool(sell_vol > 0 and total_qty > sell_vol)
        r["sub_outsource_total"] = round(outsource_total, 2)
        r["sub_savings"] = round(savings, 2)
        r["sub_sell_short"] = sell_short
        if sell_short:
            r["sub_reason"] = t("盘口缺货", "No sell orders")
        elif savings >= 0:
            r["sub_reason"] = t("比外购省", "Cheaper than outsourcing")
        else:
            r["sub_reason"] = t("比外购贵", "Costlier than outsourcing")


def _attach_children_bp_short_summary(rows: list[dict[str, Any]], db: Any) -> None:
    """将每行实际蓝图流程缺口与子项（含共享子项）蓝图缺口聚合透出到首页母项行（统一复用 evaluate_binding_coverage）。"""
    from services.industry.plan_bp_binding_analysis import evaluate_binding_coverage

    bp_cov_map: dict[int, dict[str, Any]] = {}
    bound_by_plan: dict[int, list[int]] = {}
    runs_by_plan: dict[int, dict[int, int]] = {}
    with db.connect("user") as conn:
        try:
            for pid_r, bid_r, runs_used_r in conn.execute(
                "SELECT b.plan_id, b.blueprint_id, COALESCE(b.runs_used, 0) "
                "FROM plan_blueprint_bindings b "
                "ORDER BY b.blueprint_id"
            ).fetchall():
                pi, bi = int(pid_r), int(bid_r)
                bound_by_plan.setdefault(pi, []).append(bi)
                if runs_used_r and int(runs_used_r) > 0:
                    runs_by_plan.setdefault(pi, {})[bi] = int(runs_used_r)
        except Exception:
            log.debug("读取计划蓝图绑定汇总失败", exc_info=True)

        for r in rows:
            if r.get("_synthetic"):
                continue
            rid = int(r.get("id") or 0)
            par = max(1, int(r.get("parallels") or 1))
            runs = max(1, int(r.get("runs") or 1))
            activity = str(r.get("activity") or "")
            cov = evaluate_binding_coverage(
                conn,
                bound_by_plan.get(rid, []),
                par,
                runs,
                activity=activity,
                runs_map=runs_by_plan.get(rid),
            )
            bp_cov_map[rid] = cov
            r["bp_total_runs_needed"] = cov["total_runs_needed"]
            r["bp_bound_runs"] = cov["total_bound_runs"]
            r["bp_missing_runs"] = cov["missing_runs"]

    children_rows = [
        r
        for r in rows
        if not r.get("_synthetic") and int(r.get("indent") or r.get("child_level") or r.get("sub_level") or 0) > 0
    ]
    mother_short_map: dict[int, list[dict[str, Any]]] = {}
    group_short_map: dict[int, list[dict[str, Any]]] = {}

    for ch in children_rows:
        st = str(ch.get("status") or "").lower()
        if st in PLAN_TERMINAL_STATUSES:
            continue
        cid = int(ch.get("id") or 0)
        if not cid:
            continue
        cov_c = bp_cov_map.get(cid) or {}
        par, bound_c = int(cov_c.get("need") or max(1, int(ch.get("parallels") or 1))), int(cov_c.get("capacity") or 0)
        miss_r, is_short = int(ch.get("bp_missing_runs") or 0), not bool(cov_c.get("ready", False))
        if not is_short:
            continue
        bp_tid = ch.get("blueprint_type_id")
        max_lim = bp_flow_planner.get_blueprint_max_limit(
            db, int(bp_tid) if bp_tid else None, str(ch.get("activity") or "manufacturing")
        )
        copies_est = math.ceil(miss_r / max_lim) if (max_lim > 0 and miss_r > 0) else max(1, par - bound_c)
        detail = {
            "child_id": cid,
            "text": t(
                f"{ch.get('product_name') or cid}: 缺 {miss_r} 流程(约{copies_est}张)",
                f"{ch.get('product_name') or cid}: short {miss_r} runs (about {copies_est} BPCs)",
            ),
            "missing_runs": miss_r,
        }
        src_raw = str(ch.get("source_mother_ids") or "")
        sources = [int(x) for x in src_raw.split(",") if x.strip().isdigit()]
        if sources:
            for mid in sources:
                mother_short_map.setdefault(mid, []).append(detail)
        else:
            gid = int(ch.get("group_id") or ch.get("group_number") or 0)
            if gid > 0:
                group_short_map.setdefault(gid, []).append(detail)

    for r in rows:
        if r.get("_synthetic"):
            continue
        r["children_bp_short_count"] = 0
        r["children_bp_missing_runs"] = 0
        r["children_bp_short_details"] = []
        if int(r.get("indent") or r.get("child_level") or r.get("sub_level") or 0) != 0:
            continue
        rid = int(r.get("id") or 0)
        gid = int(r.get("group_id") or r.get("group_number") or 0)
        seen_cids: set[int] = set()
        merged: list[dict[str, Any]] = []
        for item in [*mother_short_map.get(rid, []), *group_short_map.get(gid, [])]:
            if item["child_id"] not in seen_cids:
                seen_cids.add(item["child_id"])
                merged.append(item)
        if merged:
            r["children_bp_short_count"] = len(merged)
            r["children_bp_missing_runs"] = sum(int(x["missing_runs"]) for x in merged)
            r["children_bp_short_details"] = [str(x["text"]) for x in merged[:6]]


_plan_stats_cache = TtlLRUCache(max_size=16, ttl_seconds=120)


def invalidate_plan_stats_cache() -> None:
    """清理生产计划状态栏统计缓存。"""
    _plan_stats_cache.invalidate()


def _on_plan_stats_invalidation(_payload: dict[str, Any]) -> None:
    invalidate_plan_stats_cache()


for _stats_evt in (
    EVENT_PLANS_CHANGED,
    EVENT_INVENTORY_CHANGED,
    EVENT_HANGAR_CONFIG_CHANGED,
    EVENT_CHAR_CONFIG_CHANGED,
    "prices_updated",
):
    get_event_bus().subscribe(_stats_evt, _on_plan_stats_invalidation)

register_cache_invalidator(invalidate_plan_stats_cache)


def _compute_plan_stats(rows: list[dict[str, Any]], db: Any) -> dict[str, Any]:
    """计算状态栏统计及备料中待采购金额/体积（带版本化短期缓存，变更事件自动失效）。"""
    ps = user_settings.get_price_settings()
    mat_hub = str(ps.get("mat_hub") or "Jita")
    mat_price_type = str(ps.get("mat_price_type") or "sell")
    mat_mult = float(ps.get("mat_mult") or 1.0)
    cache_key = f"stats:{mat_hub}:{mat_price_type}:{mat_mult}:" + ",".join(
        f"{p.get('id')}:{p.get('status')}:{p.get('materials_ready', 0)}:"
        f"{p.get('parallels', 0)}:{p.get('runs', 0)}:{p.get('me_level', 0)}"
        for p in rows
    )
    if (cached := _plan_stats_cache.get(cache_key)) is not None:
        return cast(dict[str, Any], cached)
    running = pending = ready = prepared_lines = 0
    procur: list[dict[str, Any]] = []
    for p in rows:
        st = str(p.get("status") or PLAN_STATUS_PENDING).lower()
        running += st in PLAN_RUNNING_STATUSES
        pending += st == PLAN_STATUS_PENDING
        ready += st == "ready"
        if p.get("materials_ready", 0):
            prepared_lines += int(p.get("parallels") or 0)
            if st == PLAN_STATUS_PENDING:
                procur.append(p)
    prep_buy_isk = prep_buy_vol = 0.0
    if procur:
        try:
            default_hid = inventory_manager.get_default_mat_hangar_and_system()[0]
            self_made = plan_aggregator.self_made_type_ids(rows)
            with db.connect("user", "ref", "bp", "mkt") as conn:
                _, cost, vol = plan_aggregator.aggregate_procurement(
                    conn,
                    procur,
                    hangar_id=None,
                    default_hangar_id=default_hid,
                    region_id=TRADE_HUB_IDS.get(mat_hub, 10000002),
                    price_type=mat_price_type,
                    price_mult=mat_mult,
                    self_made=self_made,
                )
                prep_buy_isk, prep_buy_vol = float(cost or 0.0), float(vol or 0.0)
        except Exception:
            log.debug("计算备料采购统计失败", exc_info=True)
    result = {
        "total": len(rows),
        "running": running,
        "pending": pending,
        "ready": ready,
        "prepared_lines": prepared_lines,
        "prep_buy_isk": round(prep_buy_isk, 2),
        "prep_buy_vol": round(prep_buy_vol, 2),
    }
    _plan_stats_cache.set(cache_key, result)
    return result
