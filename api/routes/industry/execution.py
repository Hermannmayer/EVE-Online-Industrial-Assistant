"""开工门禁、占用、执行、完工、甘特图与资源导入路由。"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from core.constants import (
    PLAN_RUNNING_STATUSES,
    PLAN_STATUS_PENDING,
    TRADE_HUBS,
)
from core.container import get_container
from core.logger import log
from services.industry import (
    industry_view_service,
    launcher_service,
    plan_completion_service,
    plan_execution,
    plan_gantt,
    plan_job_kinds,
    plan_service,
)
from services.infra import name_resolver, user_settings
from services.infra.event_bus import EVENT_INVENTORY_CHANGED, EVENT_PLANS_CHANGED, EVENT_PRICES_UPDATED, get_event_bus
from services.storage import inventory_manager

from .._i18n_text import text as t
from .schemas import (
    CompleteBatchRequest,
    CompletePreflightRequest,
    PriceSettingsPatchRequest,
    RefreshPricesRequest,
    StartableFillRequest,
    _activity_label,
    _compute_occupancy_payload,
    _launcher_block_short_label,
    _launcher_status_label,
    _price_types,
    _recalculate_active_plans,
)

router = APIRouter()


@router.get("/occupancy")
def get_occupancy() -> dict[str, Any]:
    """返回各角色制造/反应/科研产线占用快照。"""
    plans = plan_service.load_plans("全部")
    return _compute_occupancy_payload(plans)


@router.get("/launcher")
def get_launcher(
    category: str = Query(default=""),
    char_name: str = Query(default=""),
) -> dict[str, Any]:
    """返回产线启动小助手所需的占用快照及五态计划列表（排除已完成、默认材料库回退、树形排序）。"""
    from services.esi.char_capacity import capacity_line_for_category, line_label, max_lines_for_category
    from services.esi.char_config_resolver import get_character_list
    from services.industry.plan_start_check import can_force_start, plan_start_block

    c = get_container()
    try:
        plan_execution.expire_overdue_plans(c.db)
    except Exception:
        log.debug("启动器刷新同步到期计划失败", exc_info=True)

    all_plans = plan_service.load_plans_for_wizard()
    industry_view_service.annotate_material_status(all_plans)
    occupancy = _compute_occupancy_payload(all_plans)
    usage_map: dict[str, dict[str, int]] = occupancy.get("usage") or {}
    default_mat_hid = inventory_manager.get_default_mat_hangar_and_system()[0]
    chars = list(get_character_list() or [])

    cats = frozenset({category}) if category and category != "全部" else None
    char_filter = char_name.strip() or None
    _full, visible = launcher_service.filter_launcher_plans(
        all_plans,
        cats=cats,
        char_filter=char_filter,
        collapsed=set(),
    )

    hangar_ids = {int(p.get("mat_hangar_id") or default_mat_hid or 0) for p in visible}
    hangar_ids.discard(0)
    stocks = industry_view_service.fetch_material_stock(hangar_ids) if hangar_ids else {}

    enriched: list[dict[str, Any]] = []
    for p in visible:
        row = dict(p)
        pid = int(row.get("id") or 0)
        status = str(row.get("status") or "").lower()
        level = int(row.get("child_level") or row.get("sub_level") or 0)
        pending_children = int(row.get("_pending_children") or 0)
        eff_hid = int(row.get("mat_hangar_id") or default_mat_hid or 0) or None
        cat = capacity_line_for_category(str(row.get("category") or ""))

        rem = plan_execution.remaining_seconds(row)
        total_sec = int(row.get("calculated_time") or 0)
        rem_text = launcher_service.fmt_remaining(row)
        if status in PLAN_RUNNING_STATUSES:
            duration_text = t(f"剩 {rem_text}", f"{rem_text} left") if rem_text else launcher_service.fmt_hms(total_sec)
            duration_tip = t(
                f"总时长 {launcher_service.fmt_hms(total_sec)}",
                f"Total time {launcher_service.fmt_hms(total_sec)}",
            )
        elif status == "ready":
            duration_text, duration_tip = t("待下线", "Ready to complete"), ""
        else:
            duration_text, duration_tip = launcher_service.fmt_hms(total_sec), t("预计总时长", "Estimated total time")

        shortfall_count = 0
        if status == PLAN_STATUS_PENDING and eff_hid:
            shortfall_count = launcher_service.compute_shortfall_count(
                row,
                mat_hangar_id=eff_hid,
                stock=stocks.get(eff_hid),
                all_plans=all_plans,
            )

        bp_short: str | None = None
        if pid and status == PLAN_STATUS_PENDING:
            try:
                bp_short = plan_execution.binding_shortfall(pid, mat_hangar_id=eff_hid)
            except Exception:
                log.debug("启动器蓝图流程预检失败 plan_id=%s", pid, exc_info=True)
                bp_short = None

        blueprint_ready = True
        if pid:
            try:
                blueprint_ready = bool(plan_execution.plan_blueprint_ready(row))
            except Exception:
                log.debug("启动器蓝图就绪判定失败 plan_id=%s", pid, exc_info=True)
                blueprint_ready = True

        block = (
            plan_start_block(
                row,
                eff_hid,
                all_plans,
                shortfall_count=shortfall_count,
                bp_short=bp_short,
                blueprint_ready=blueprint_ready,
            )
            if pid
            else None
        )
        block_code, block_reason = block if block else (None, None)
        force_ok = (
            can_force_start(
                row,
                eff_hid,
                all_plans,
                shortfall_count=shortfall_count,
                bp_short=bp_short,
                blueprint_ready=blueprint_ready,
            )
            if pid
            else False
        )

        action_kind, action_text, action_tip = "none", "", ""
        if pid and level == 0 and pending_children > 0:
            action_kind = "toggle"
            action_text = t(f"折叠({pending_children})", f"Collapse ({pending_children})")
        elif pid and status == "ready":
            action_kind = "complete"
            action_text = t("可下线", "Complete")
            action_tip = t(
                "产出已跑完，点击下线（成品入库、消耗绑定流程）",
                "Output is finished; click to complete (deposit products and consume bound runs)",
            )
        elif pid and block_reason is None and status == PLAN_STATUS_PENDING:
            action_kind = "start"
            action_text = t("启动", "Start")
        elif pid and force_ok and status == PLAN_STATUS_PENDING:
            action_kind = "start"
            action_text = _launcher_short_label(block_code, status)
            action_tip = t(f"{block_reason}，点击后需确认", f"{block_reason}; confirmation required after clicking")
        elif pid:
            action_kind = "blocked"
            action_text = _launcher_short_label(block_code, status)
            action_tip = block_reason or _launcher_status_label(status) or status or t("不可启动", "Cannot start")

        executor_options: list[dict[str, str]] = []
        if action_kind == "start":
            row_chars = list(chars)
            plan_char = str(row.get("char_name") or "").strip()
            if plan_char and plan_char not in row_chars:
                row_chars.insert(0, plan_char)
            for cname in row_chars:
                remaining_slots = max_lines_for_category(cname, cat) - int(usage_map.get(cname or "", {}).get(cat, 0))
                executor_options.append(
                    {
                        "label": t(
                            f"{cname}（剩 {max(remaining_slots, 0)} 条）",
                            f"{cname} ({max(remaining_slots, 0)} lines left)",
                        ),
                        "value": cname,
                    }
                )

        row["remaining_sec"] = rem
        row["remaining_text"] = rem_text
        row["duration_text"] = duration_text
        row["duration_tip"] = duration_tip
        row["shortfall_count"] = shortfall_count
        row["mat_hangar_id_effective"] = eff_hid
        row["bp_short"] = bp_short
        row["blueprint_ready"] = blueprint_ready
        row["block_code"] = block_code
        row["block_reason"] = block_reason
        row["can_force_start"] = force_ok
        row["action_kind"] = action_kind
        row["action_text"] = action_text
        row["action_tip"] = action_tip
        row["line_type"] = cat
        row["line_label"] = line_label(cat)
        row["executor_options"] = executor_options
        row["indent"] = level
        enriched.append(row)

    return {
        "occupancy": occupancy,
        "default_mat_hangar_id": default_mat_hid,
        "plans": enriched,
        "total": len(all_plans),
        "shown": len(enriched),
    }


def _launcher_short_label(code: str | None, status: str) -> str:
    return _launcher_block_short_label(code) or _launcher_status_label(status) or t("不可启动", "Cannot start")


@router.get("/gantt")
def get_gantt() -> dict[str, Any]:
    """返回甘特图排期数据（复用 `services/plan_gantt.py` 并接入事件驱动缓存）。"""
    from services.industry.plan_view_cache import get_or_compute_gantt

    c = get_container()
    expired = 0
    try:
        expired = int(plan_execution.expire_overdue_plans(c.db) or 0)
    except Exception:
        log.debug("甘特图刷新同步到期计划失败", exc_info=True)

    def _compute() -> dict[str, Any]:
        plans = plan_service.load_plans("全部")
        by_id = {int(p["id"]): p for p in plans if p.get("id") is not None}
        now = datetime.now(UTC)
        raw_rows = plan_gantt.build_rows(plans, now=now)
        rows: list[dict[str, Any]] = []
        for r in raw_rows:
            pid = int(r.get("planId") or 0)
            src = by_id.get(pid, {})
            act = plan_job_kinds.normalize(src.get("activity"))
            start_h = float(r.get("start") or 0.0)
            dur_h = float(r.get("duration") or 0.0)
            end_text = str(r.get("endText") or "")
            rows.append(
                {
                    **r,
                    "plan_id": pid,
                    "product_name": str(r.get("name") or src.get("product_name") or ""),
                    "indent": int(src.get("child_level") or src.get("sub_level") or 0),
                    "group_id": int(src.get("group_id") or src.get("group_number") or 0),
                    "activity": act,
                    "activity_label": _activity_label(act),
                    "category": str(src.get("category") or "manufacturing"),
                    "status": str(src.get("status") or ""),
                    "start_hours": round(start_h, 4),
                    "duration_hours": round(dur_h, 4),
                    "end_hours": round(start_h + dur_h, 4),
                    "end_text": end_text,
                }
            )
        total_h = plan_gantt.max_hours(raw_rows)
        return {
            "rows": rows,
            "axis_start_ms": plan_gantt.axis_start_ms(now),
            "total_hours": total_h,
            "max_hours": total_h,
        }

    return get_or_compute_gantt(_compute, expired_count=expired)


@router.get("/startable")
def get_startable(
    hangar_id: int | None = Query(default=None),
    activity: str = Query(default="manufacturing"),
    limit: int = Query(default=120, ge=1, le=500),
    only_startable: bool = Query(default=True),
) -> dict[str, Any]:
    """按材料机库库存反查可开工蓝图/制品（复用 `services/bom_expander.reverse_lookup`）。"""
    from services.industry.bom_expander import reverse_lookup

    default_hid, default_sys = inventory_manager.get_default_mat_hangar_and_system()
    eff_hid = int(hangar_id) if hangar_id is not None else default_hid
    if not eff_hid:
        return {"hangar_id": None, "solar_system_id": None, "items": [], "count": 0}

    stock = inventory_manager.get_hangar_stock(eff_hid)
    raw_rows = reverse_lookup(stock, activity=activity, limit=limit)
    items: list[dict[str, Any]] = []
    for row in raw_rows:
        runs = int(row.get("runs") or 0)
        if only_startable and runs <= 0:
            continue
        missing = [[int(tid), int(qty)] for tid, qty in (row.get("missing") or ())]
        items.append(
            {
                "product_type_id": int(row["product_type_id"]),
                "product_name": str(row.get("product_name") or ""),
                "name": str(row.get("product_name") or ""),
                "blueprint_type_id": int(row["blueprint_type_id"]),
                "me_level": int(row.get("me_level") or 0),
                "te_level": int(row.get("te_level") or 0),
                "runs": runs,
                "missing": missing,
                "missing_count": len(missing),
                "material_count": int(row.get("material_count") or 0),
                "selected": runs > 0,
            }
        )
    with get_container().db.connect("ref") as ref_conn:
        for name_key in ("product_name", "name"):
            name_resolver.localize_stored_item_names(ref_conn, items, id_key="product_type_id", name_key=name_key)
    sys_id = inventory_manager.get_hangar_system_id(eff_hid) or default_sys
    return {
        "hangar_id": eff_hid,
        "solar_system_id": sys_id,
        "items": items,
        "count": len(items),
    }


@router.post("/startable/fill")
def fill_startable_plans(body: StartableFillRequest) -> dict[str, Any]:
    """将反查选中的可开工候选批量创建为 pending 生产计划。"""
    if not body.items:
        return {"ok": True, "created": 0, "plan_ids": [], "failed": []}

    default_hid, default_sys = inventory_manager.get_default_mat_hangar_and_system()
    eff_hid = body.hangar_id if body.hangar_id is not None else default_hid
    sys_id = inventory_manager.get_hangar_system_id(eff_hid) if eff_hid else default_sys
    deposit_hid = (
        body.deposit_hangar_id
        if body.deposit_hangar_id is not None
        else inventory_manager.get_default_finished_hangar_id()
    )
    ps = user_settings.get_price_settings()
    mat_hub = str(ps.get("mat_hub") or "Jita")
    prod_hub = str(ps.get("prod_hub") or mat_hub)
    c = get_container()

    plan_ids: list[int] = []
    failed: list[str] = []
    for item in body.items:
        name = item.name.strip()
        if not name:
            with c.db.connect("ref") as ref_conn:
                name = name_resolver.resolve_item_display_names_batch(ref_conn, [item.product_type_id]).get(
                    int(item.product_type_id), str(item.product_type_id)
                )
        try:
            pid = plan_service.insert_plan(
                item.product_type_id,
                name,
                {
                    "runs": item.runs,
                    "parallels": item.parallels,
                    "me": item.me_level,
                    "te": item.te_level,
                    "char": body.char_name.strip(),
                },
                mat_hub=mat_hub,
                sell_hub=prod_hub,
                facility="",
                solar_system_id=sys_id,
                mat_hangar_id=eff_hid,
                deposit_hangar_id=deposit_hid,
                metrics={},
            )
            if pid > 0:
                plan_ids.append(pid)
            else:
                failed.append(name)
        except Exception:
            log.warning("从库存填充创建计划失败 product_type_id=%s", item.product_type_id, exc_info=True)
            failed.append(name)

    if plan_ids:
        get_event_bus().publish(
            EVENT_PLANS_CHANGED,
            {"action": "fill_from_stock", "count": len(plan_ids), "plan_ids": plan_ids},
        )
    return {"ok": len(failed) == 0, "created": len(plan_ids), "plan_ids": plan_ids, "failed": failed}


@router.get("/price-settings")
def get_price_settings_route() -> dict[str, Any]:
    """返回当前工业价格源与采购/自制策略设置及可选项。"""
    ps = user_settings.get_price_settings()
    broker_pct, broker_src, broker_manual = user_settings.get_buy_order_broker_info(
        hub=str(ps.get("mat_hub") or "Jita")
    )
    return {
        **ps,
        "buy_order_broker_pct": broker_pct,
        "buy_order_broker_source": broker_src,
        "buy_order_broker_is_manual": broker_manual,
        "min_buy_net_save_pct": user_settings.get_min_buy_net_save_pct(),
        "min_buy_net_save_isk": user_settings.get_min_buy_net_save_isk(),
        "min_make_save_pct": user_settings.get_min_make_save_pct(),
        "min_make_save_isk": user_settings.get_min_make_save_isk(),
        "target_child_hours": user_settings.get_target_child_hours(),
        "bp_reuse_strategy": user_settings.get_bp_reuse_strategy(),
        "ignore_tiny_scraps": user_settings.get_ignore_tiny_scraps(),
        "hubs": list(TRADE_HUBS),
        "price_types": list(_price_types()),
    }


@router.patch("/price-settings")
def patch_price_settings_route(body: PriceSettingsPatchRequest) -> dict[str, Any]:
    """更新工业价格源与策略门槛设置并持久化到 settings.json，可选同步重算活跃计划。"""
    patch = body.model_dump(exclude_unset=True)
    should_recalc = bool(patch.pop("recalculate", True))
    current = dict(user_settings.get_price_settings())

    for hub_key in ("mat_hub", "prod_hub"):
        if hub_key in patch and patch[hub_key] is not None:
            if patch[hub_key] not in TRADE_HUBS:
                raise HTTPException(
                    status_code=400,
                    detail=t(f"不支持的贸易中心: {patch[hub_key]}", f"Unsupported trade hub: {patch[hub_key]}"),
                )

    changed = False
    if "buy_order_broker_pct" in body.model_fields_set:
        user_settings.set_buy_order_broker_pct(patch.pop("buy_order_broker_pct", None))
        changed = True
    strategy_keys = (
        ("min_buy_net_save_pct", user_settings.set_min_buy_net_save_pct),
        ("min_buy_net_save_isk", user_settings.set_min_buy_net_save_isk),
        ("min_make_save_pct", user_settings.set_min_make_save_pct),
        ("min_make_save_isk", user_settings.set_min_make_save_isk),
        ("target_child_hours", user_settings.set_target_child_hours),
        ("bp_reuse_strategy", user_settings.set_bp_reuse_strategy),
    )
    for key, setter in strategy_keys:
        if key in patch:
            val = patch.pop(key)
            if val is not None:
                setter(val)
                changed = True

    price_changed = False
    for k, v in patch.items():
        if v is not None and current.get(k) != v:
            current[k] = v
            price_changed = True
            changed = True

    if price_changed:
        user_settings.save_settings({"price_settings": current})

    recalculated = 0
    failed: list[str] = []
    if changed and should_recalc:
        recalculated, failed = _recalculate_active_plans(get_container().db)

    if changed:
        get_event_bus().publish(EVENT_PLANS_CHANGED, {"action": "price_settings", "recalculated": recalculated})

    broker_pct, broker_src, broker_manual = user_settings.get_buy_order_broker_info(
        hub=str(current.get("mat_hub") or "Jita")
    )
    return {
        "ok": True,
        "changed": changed,
        "recalculated": recalculated,
        "failed": failed,
        "settings": current,
        **current,
        "buy_order_broker_pct": broker_pct,
        "buy_order_broker_source": broker_src,
        "buy_order_broker_is_manual": broker_manual,
        "min_buy_net_save_pct": user_settings.get_min_buy_net_save_pct(),
        "min_buy_net_save_isk": user_settings.get_min_buy_net_save_isk(),
        "min_make_save_pct": user_settings.get_min_make_save_pct(),
        "min_make_save_isk": user_settings.get_min_make_save_isk(),
        "target_child_hours": user_settings.get_target_child_hours(),
        "bp_reuse_strategy": user_settings.get_bp_reuse_strategy(),
    }


@router.post("/refresh-prices")
def refresh_prices(body: RefreshPricesRequest | None = None) -> dict[str, Any]:
    """收集活跃计划关联物品并重算价格与利润（`fetch_remote=True` 时异步提交单飞任务）。"""
    req = body or RefreshPricesRequest()
    all_ids, is_cached = plan_service.collect_refresh_type_ids()
    if req.fetch_remote and all_ids:
        from api.jobs import get_job_manager
        from services.importers.getprices import run_price_update

        regions = list(req.regions) if req.regions else None

        def _job(token: Any, report: Any) -> dict[str, Any]:
            report(0, 1, t("正在远程拉取市场行情…", "Fetching market prices remotely…"))
            res = run_price_update(
                regions=regions,
                progress_cb=lambda _pct, msg: report(0, 1, str(msg)) if msg else None,
                should_stop=lambda: token.cancelled,
            )
            if isinstance(res, dict) and res.get("cancelled"):
                return {"ok": False, "cancelled": True}
            updated, failed = _recalculate_active_plans(get_container().db)
            bus = get_event_bus()
            bus.publish(
                EVENT_PRICES_UPDATED,
                {"action": "industry_refresh", "type_count": len(all_ids), "remote_updated": True},
            )
            bus.publish(EVENT_PLANS_CHANGED, {"action": "refresh_prices", "updated": updated})
            report(1, 1, t("行情更新并重算完成", "Market prices updated and recalculated"))
            return {"ok": True, "updated": updated, "failed": failed, "type_count": len(all_ids)}

        job = get_job_manager().submit(
            "data_sync",
            t("刷新市场行情（工业）", "Refresh market prices (industry)"),
            _job,
            dedup_key="data_sync:prices",
        )
        return {
            "ok": True,
            "async": True,
            "job_id": job.id,
            "status": job.status,
            "type_count": len(all_ids),
            "cached_count": is_cached,
        }

    updated, failed = _recalculate_active_plans(get_container().db)
    bus = get_event_bus()
    bus.publish(
        EVENT_PRICES_UPDATED,
        {"action": "industry_refresh", "type_count": len(all_ids), "remote_updated": False},
    )
    bus.publish(EVENT_PLANS_CHANGED, {"action": "refresh_prices", "updated": updated})
    return {
        "ok": True,
        "async": False,
        "type_count": len(all_ids),
        "cached_count": is_cached,
        "remote_updated": False,
        "updated": updated,
        "failed": failed,
    }


@router.post("/save-prices")
def save_prices() -> dict[str, Any]:
    """保存活跃计划及其原料的当前 Jita 价格快照。"""
    count = plan_service.save_price_snapshots()
    get_event_bus().publish(EVENT_PLANS_CHANGED, {"action": "save_prices", "count": count})
    return {"ok": True, "count": count}


def _select_plans_for_completion(plan_ids: list[int]) -> list[dict[str, Any]]:
    rows = plan_service.load_plans("全部")
    if plan_ids:
        wanted = {int(pid) for pid in plan_ids if pid}
        return [p for p in rows if int(p.get("id") or 0) in wanted]
    return [p for p in rows if str(p.get("status") or "").lower() == "ready"]


@router.post("/plans/complete-preflight")
def complete_preflight(body: CompletePreflightRequest | None = None) -> dict[str, Any]:
    """批量下线预检：逐行检查蓝图流程缺口并列出待回填实际产出的发明计划。"""
    req = body or CompletePreflightRequest()
    c = get_container()
    plans = _select_plans_for_completion(req.plan_ids)
    hangars = inventory_manager.get_hangars()
    default_hid = inventory_manager.get_default_finished_hangar_id()

    shortfalls: list[dict[str, Any]] = []
    inventions: list[dict[str, Any]] = []
    plan_items: list[dict[str, Any]] = []
    for p in plans:
        pid = int(p.get("id") or 0)
        name = str(p.get("product_name") or pid)
        short = None
        if pid:
            try:
                short = plan_execution.binding_shortfall(pid)
            except Exception:
                log.debug("下线预检蓝图短板查询失败 plan_id=%s", pid, exc_info=True)
        if short:
            shortfalls.append({"plan_id": pid, "name": name, "reason": short})
        pending_inv = plan_completion_service.is_pending_invention(p)
        inv_info = plan_completion_service.invention_row(p, container=c) if pending_inv else None
        if inv_info:
            inventions.append(inv_info)
        plan_items.append(
            {
                "plan_id": pid,
                "name": name,
                "status": str(p.get("status") or ""),
                "activity": plan_job_kinds.normalize(p.get("activity")),
                "deposit_hangar_id": p.get("deposit_hangar_id") or default_hid,
                "bp_short": short,
                "needs_invention_outcome": pending_inv,
                "invention": inv_info,
            }
        )

    return {
        "plans": plan_items,
        "count": len(plan_items),
        "shortfalls": shortfalls,
        "has_bp_short": len(shortfalls) > 0,
        "inventions": inventions,
        "has_pending_inventions": len(inventions) > 0,
        "hangars": hangars,
        "default_deposit_hangar_id": default_hid,
    }


@router.post("/plans/complete-batch")
def complete_batch(body: CompleteBatchRequest) -> dict[str, Any]:
    """批量下线结算：支持逐行入库机库、蓝图缺口强制放行与发明实际产出回填。"""
    c = get_container()
    default_hid = int(body.default_deposit_hangar_id or body.deposit_hangar_id or 0)
    if body.items:
        id_order = [int(it.plan_id) for it in body.items]
        hangar_map = {int(it.plan_id): int(it.deposit_hangar_id or default_hid or 0) for it in body.items}
    else:
        id_order = [int(pid) for pid in body.plan_ids if int(pid) > 0]
        hangar_map = dict.fromkeys(id_order, default_hid)

    all_plans = {int(p["id"]): p for p in plan_service.load_plans("全部") if p.get("id") is not None}
    targets = [all_plans[pid] for pid in id_order if pid in all_plans]
    if not targets:
        return {"ok": True, "completed": 0, "deposited": 0, "removed": 0, "failed": [], "skipped": [], "notices": []}

    hangar_ids = [hangar_map.get(int(p["id"]), default_hid) for p in targets]
    outcome_map: dict[int, tuple[int, int]] = {}
    for key, val in body.outcomes.items():
        if str(key).isdigit():
            outcome_map[int(key)] = (int(val.actual_output_runs), int(val.actual_bpc_count))

    def _provider(pending_plans: list[dict[str, Any]]) -> dict[int, tuple[int, int]]:
        return {int(p["id"]): outcome_map[int(p["id"])] for p in pending_plans if int(p.get("id") or 0) in outcome_map}

    res = plan_completion_service.complete_plans(
        targets,
        default_hid,
        ask_outcome=bool(outcome_map),
        allow_bp_short=body.allow_bp_short,
        update_hangar=True,
        hangar_ids=hangar_ids,
        outcome_provider=_provider if outcome_map else None,
        container=c,
    )
    if int(res.get("completed") or 0) > 0:
        bus = get_event_bus()
        bus.publish(EVENT_PLANS_CHANGED, {"action": "complete_batch", "completed": int(res["completed"])})
        bus.publish(EVENT_INVENTORY_CHANGED, {"action": "complete_batch", "deposited": int(res.get("deposited") or 0)})
        try:
            from services.storage import asset_snapshot_service

            asset_snapshot_service.record_snapshot()
        except Exception:
            log.debug("批量完工后刷新总净资产快照跳过", exc_info=True)
    return {"ok": len(res.get("failed") or []) == 0, **res}


@router.get("/hangars/{hangar_id}/material-coverage")
def get_hangar_material_coverage(hangar_id: int) -> dict[str, Any]:
    """返回指定机库内原料对关联活跃计划的覆盖率详情。"""
    hangar_name = inventory_manager.get_hangar_name(hangar_id) or t(f"机库 #{hangar_id}", f"Hangar #{hangar_id}")
    plans = plan_execution.get_plans_for_mat_hangar(hangar_id)
    with get_container().db.connect("ref") as ref_conn:
        name_resolver.localize_stored_item_names(ref_conn, plans, id_key="product_type_id", name_key="product_name")
    status_cn = {
        "pending": t("待生产", "Pending"),
        "in_progress": t("生产中", "In progress"),
        "running": t("生产中", "In progress"),
        "ready": t("待完成", "Ready to complete"),
    }
    if not plans:
        return {
            "hangar_id": hangar_id,
            "hangar_name": hangar_name,
            "plans": [],
            "plans_summary": t("关联计划 0 条", "0 related plans"),
            "items": [],
            "missing_kind": 0,
            "missing_total": 0,
            "coverage_pct": 100.0,
        }

    names = [
        t(
            f"「{p.get('product_name') or p.get('product_type_id', '')}」"
            f"({status_cn.get(str(p.get('status') or ''), str(p.get('status') or ''))})",
            f'"{p.get("product_name") or p.get("product_type_id", "")}" '
            f"({status_cn.get(str(p.get('status') or ''), str(p.get('status') or ''))})",
        )
        for p in plans
    ]
    head = " | ".join(names[:6])
    summary = (
        t(f"{head} 等 {len(plans)} 条计划", f"{head} and {len(plans)} plans in total")
        if len(plans) > 6
        else t(f"{head} · 共 {len(plans)} 条计划", f"{head} · {len(plans)} plans in total")
    )

    rows = plan_execution.aggregate_material_requirements(plans, hangar_id)
    total_need = sum(int(r.get("need") or 0) for r in rows)
    total_covered = sum(min(int(r.get("need") or 0), int(r.get("owned") or 0)) for r in rows)
    missing_kind = sum(1 for r in rows if int(r.get("missing") or 0) > 0)
    missing_total = sum(int(r.get("missing") or 0) for r in rows)
    coverage_pct = round((total_covered / total_need) * 100.0, 2) if total_need > 0 else 100.0

    return {
        "hangar_id": hangar_id,
        "hangar_name": hangar_name,
        "plans": [
            {
                "id": int(p["id"]),
                "product_type_id": int(p.get("product_type_id") or 0),
                "product_name": str(p.get("product_name") or ""),
                "status": str(p.get("status") or ""),
            }
            for p in plans
            if p.get("id") is not None
        ],
        "plans_summary": summary,
        "items": rows,
        "missing_kind": missing_kind,
        "missing_total": missing_total,
        "coverage_pct": coverage_pct,
    }
