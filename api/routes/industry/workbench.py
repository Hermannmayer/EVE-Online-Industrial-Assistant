"""单计划决策工作台、采购聚合与一键优化路由。"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query

from core.constants import (
    PLAN_STATUS_PENDING,
)
from core.container import get_container
from core.logger import log
from services.industry import (
    bom_decision_service,
    bp_flow_planner,
    industry_dialog_queries,
    plan_execution,
    plan_job_kinds,
    plan_service,
    procurement_service,
)
from services.infra import name_resolver, user_settings
from services.infra.event_bus import EVENT_INVENTORY_CHANGED, EVENT_PLANS_CHANGED, get_event_bus
from services.storage import inventory_clipboard_service, inventory_manager

from .._i18n_text import text as t
from .parallel import apply_decompose_plan
from .schemas import (
    DecisionApplyRequest,
    DecomposeApplyRequest,
    ProcurementWalletImportRequest,
    _compute_occupancy_payload,
    _display_procurement_name,
    _load_plan_or_404,
    _recalculate_active_plans,
)

router = APIRouter()


@router.get("/procurement")
def get_procurement(
    hub: str = Query(default="Jita"),
    price_type: str = Query(default="tiered"),
) -> dict[str, Any]:
    """聚合当前活跃计划待采购材料（需采购/挂买单/拖卖单/缺蓝图/已备足与剪贴板文本）。"""
    active_plans, default_hid, title = procurement_service.load_procurement_context()
    rows, complete_all_text = procurement_service.compute_procurement_state(
        active_plans,
        default_mat_hangar_id=default_hid,
        hub_text=hub,
        price_type=price_type,
        deleted_ids=set(),
        manual_overrides={},
    )
    need_buy = [r for r in rows if float(r.get("to_buy") or 0) > 0]
    if str(price_type or "tiered").strip().lower() == "tiered":
        broker_pct = user_settings.get_buy_order_broker_pct(hub=hub)
        min_net_pct = user_settings.get_min_buy_net_save_pct()
        min_net_isk = user_settings.get_min_buy_net_save_isk()
        for r in need_buy:
            if r.get("is_override") or r.get("order_type") != "buy":
                continue
            buy_p = float(r.get("buy_price") or 0.0)
            sell_p = float(r.get("sell_price") or 0.0)
            qty = float(r.get("to_buy") or 0.0)
            if buy_p <= 0 or sell_p <= 0 or qty <= 0:
                continue
            gross_save = (sell_p - buy_p) * qty
            broker_cost = buy_p * qty * (broker_pct / 100.0)
            net_save = gross_save - broker_cost
            sell_total = sell_p * qty
            net_save_pct = (net_save / sell_total * 100.0) if sell_total > 0 else 0.0
            if net_save <= 0 or net_save_pct < min_net_pct or net_save < min_net_isk:
                r["order_type"] = "sell"
                r["auto_promoted_sell"] = True
                r["liquidity_reason"] = t(
                    f"扣中介费({broker_pct:g}%)净省 {net_save:,.0f} ISK ({net_save_pct:.1f}%) 未达门槛",
                    f"After the broker fee ({broker_pct:g}%), the net saving of {net_save:,.0f} ISK "
                    f"({net_save_pct:.1f}%) is below the threshold",
                )
                r["price"] = sell_p
                r["total"] = sell_total
    buy_order_items = [r for r in need_buy if r.get("order_type") == "buy"]
    sell_order_items = [r for r in need_buy if r.get("order_type") != "buy"]
    in_stock = [r for r in rows if float(r.get("to_buy") or 0) <= 0]
    clipboard_text, total_buy_qty = procurement_service.format_buy_clipboard_lines(
        need_buy,
        display_name_fn=_display_procurement_name,
    )
    buy_clipboard_text, _ = procurement_service.format_buy_clipboard_lines(
        buy_order_items,
        display_name_fn=_display_procurement_name,
    )
    sell_clipboard_text, _ = procurement_service.format_buy_clipboard_lines(
        sell_order_items,
        display_name_fn=_display_procurement_name,
    )
    missing_blueprints: list[dict[str, Any]] = []
    try:
        c = get_container()
        bp_res = industry_dialog_queries.get_blueprint_requirements(c.db)
        needed = bp_res.get("needed") or {}
        bp_inv = bp_res.get("bp_inv") or {}
        for bp_id, info in needed.items():
            inv = bp_inv.get(bp_id) or {}
            is_bpo = bool(inv.get("is_bpo", False))
            if is_bpo:
                continue
            need_runs = int(info.get("needed_runs") or 0)
            owned_runs = int(inv.get("total_runs") or 0)
            missing_runs = max(0, need_runs - owned_runs)
            if missing_runs > 0 or int(inv.get("count") or 0) == 0:
                missing_blueprints.append(
                    {
                        "blueprint_type_id": int(bp_id),
                        "blueprint_name": name_resolver.localize_blueprint_name(str(info.get("name") or bp_id)),
                        "name": name_resolver.localize_blueprint_name(str(info.get("name") or bp_id)),
                        "need": need_runs,
                        "owned": owned_runs,
                        "missing": missing_runs if missing_runs > 0 else need_runs,
                    }
                )
    except Exception:
        log.debug("读取缺蓝图汇总失败", exc_info=True)
    summary = procurement_service.format_summary_text(rows, hub_text=hub, price_type=price_type)
    ready_plan_ids = [int(p["id"]) for p in active_plans if p.get("status") == "ready" and p.get("id")]
    return {
        "title": title,
        "summary": summary,
        "complete_all_text": complete_all_text,
        "items": rows,
        "need_buy": need_buy,
        "buy_order_items": buy_order_items,
        "sell_order_items": sell_order_items,
        "buy_clipboard_text": buy_clipboard_text,
        "sell_clipboard_text": sell_clipboard_text,
        "missing_blueprints": missing_blueprints,
        "in_stock": in_stock,
        "clipboard_text": clipboard_text,
        "total_buy_qty": total_buy_qty,
        "ready_plan_ids": ready_plan_ids,
        "count": len(rows),
    }


@router.get("/summary/{kind}")
def get_industry_summary(
    kind: Literal["blueprints", "materials", "outputs", "char_usage"],
) -> dict[str, Any]:
    """返回蓝图需求 / 填料汇总 / 产出汇总 / 人物产线占用四类汇总数据。"""
    c = get_container()

    if kind == "char_usage":
        plans = plan_service.load_plans("全部")
        return {"kind": kind, **_compute_occupancy_payload(plans, planned=True)}

    if kind == "blueprints":
        res = industry_dialog_queries.get_blueprint_requirements(c.db)
        needed = res.get("needed") or {}
        bp_inv = res.get("bp_inv") or {}
        rows: list[dict[str, Any]] = []
        for bp_id, info in needed.items():
            inv = bp_inv.get(bp_id) or {}
            owned_count = int(inv.get("count") or 0)
            bpo_count = int(inv.get("bpo_count") or 0)
            bpc_count = max(0, owned_count - bpo_count)
            total_runs = int(inv.get("total_runs") or 0)
            is_bpo = bool(inv.get("is_bpo", False))
            avail_raw = inv.get("available_runs")
            is_inf = is_bpo or (isinstance(avail_raw, float) and avail_raw == float("inf"))
            rows.append(
                {
                    "blueprint_type_id": int(bp_id),
                    "name": name_resolver.localize_blueprint_name(str(info.get("name") or bp_id)),
                    "needed_runs": int(info.get("needed_runs") or 0),
                    "source": str(info.get("source") or ""),
                    "owned_count": owned_count,
                    "count": owned_count,
                    "bpo_count": bpo_count,
                    "bpc_count": bpc_count,
                    "total_runs": total_runs,
                    "bpc_runs": total_runs,
                    "is_bpo": is_bpo,
                    "best_me": int(inv.get("best_me") or 0),
                    "best_te": int(inv.get("best_te") or 0),
                    "available_runs": None if is_inf else float(avail_raw or total_runs),
                    "available_runs_text": t("无限", "Unlimited") if is_inf else str(total_runs),
                    "raw_info": info,
                    "raw_inv": {
                        **inv,
                        "available_runs": None if is_inf else float(avail_raw or total_runs),
                    },
                }
            )
        return {"kind": kind, "status": res.get("status", "ok"), "items": rows, "count": len(rows)}

    if kind == "materials":
        mat_res = industry_dialog_queries.get_materials_summary(c.db)
        if not mat_res:
            return {"kind": kind, "items": [], "count": 0}
        materials = mat_res.get("materials") or {}
        inventory = mat_res.get("inventory") or {}
        prices = mat_res.get("prices") or {}
        rows = []
        for tid, info in materials.items():
            if isinstance(info, dict):
                raw_qty = info.get("total_qty", info.get("quantity", 0))
                mat_name = info.get("name") or str(tid)
                volume = float(info.get("volume") or 0.0)
            else:
                raw_qty = info
                mat_name = str(tid)
                volume = 0.0
            qty = float(raw_qty or 0)
            in_stock = float(inventory.get(tid) or 0)
            missing = max(0.0, qty - in_stock)
            price_info = prices.get(tid)
            if isinstance(price_info, dict):
                unit_price = float(price_info.get("sell") or price_info.get("sell_price") or price_info.get("buy") or 0)
            else:
                unit_price = float(price_info or 0)
            rows.append(
                {
                    "type_id": int(tid),
                    "name": mat_name,
                    "volume": volume,
                    "needed": qty,
                    "in_stock": in_stock,
                    "missing": missing,
                    "unit_price": unit_price,
                    "missing_cost": missing * unit_price,
                }
            )
        rows.sort(key=lambda r: r["missing_cost"], reverse=True)
        return {"kind": kind, "items": rows, "count": len(rows)}

    outputs = industry_dialog_queries.get_output_summary(c.db) or []
    if outputs:
        with c.db.connect("ref") as ref_conn:
            name_resolver.localize_stored_item_names(ref_conn, outputs, id_key="product_type_id", name_key="plan_name")
    return {"kind": kind, "items": outputs, "count": len(outputs)}


def _auto_parallel_children_for_group(db: Any, gnum: int, target_hours: float) -> int:
    """按目标单线工期、max_production_limit 与复用策略自动规划子项并行及方案 A 异构绑图。"""
    if gnum <= 0:
        return 0
    adjusted = 0
    try:
        all_plans = [
            p
            for p in plan_service.load_plans("全部")
            if int(p.get("group_number") or 0) == int(gnum)
            and int(p.get("sub_level") or p.get("child_level") or 0) > 0
            and str(p.get("status") or "").lower() == PLAN_STATUS_PENDING
        ]
        for child in all_plans:
            cid = int(child.get("id") or 0)
            runs_i = max(1, int(child.get("runs") or 1))
            par_i = max(1, int(child.get("parallels") or 1))
            sec_f = float(child.get("calculated_time") or 0.0)
            total_runs = max(1, runs_i * par_i)
            unit_sec = (sec_f / runs_i) if sec_f > 0 else 60.0
            alloc = bp_flow_planner.plan_blueprint_flow_allocation(
                db,
                child,
                total_runs=total_runs,
                unit_sec=unit_sec,
                target_hours=float(target_hours),
                exclude_plan_id=cid,
            )
            new_p = int(alloc["parallels"])
            new_runs = int(alloc["runs"])
            time_runs = int(alloc.get("bottleneck_runs") or new_runs)
            new_sec = max(1, int(round(unit_sec * time_runs))) if sec_f > 0 else int(sec_f)
            if new_p != par_i or new_runs != runs_i:
                with db.connect("user") as conn:
                    conn.execute(
                        "UPDATE production_plans SET parallels = ?, runs = ?, calculated_time = ? WHERE id = ?",
                        (new_p, new_runs, new_sec, cid),
                    )
                adjusted += 1
            if alloc.get("runs_by_bp"):
                bp_ids = [int(a["id"]) for a in alloc["allocations"]]
                plan_execution.bind_blueprints(cid, bp_ids, runs_by_bp=alloc["runs_by_bp"])
    except Exception:
        log.debug("按流程复用策略自动拆分并行子项失败 group=%s", gnum, exc_info=True)
    return adjusted


@router.post("/plans/{plan_id}/decision-apply")
def apply_plan_decision(plan_id: int, body: DecisionApplyRequest) -> dict[str, Any]:
    """按选中的自制组件集合一键应用母项 BOM 拆解并移除未选中的外购子项。"""
    plan = _load_plan_or_404(plan_id)
    if int(plan.get("sub_level") or plan.get("child_level") or 0) != 0:
        raise HTTPException(
            status_code=400,
            detail=t(
                "仅母项（sub_level=0）可执行拆解决策",
                "Only parent plans (sub_level=0) can apply decomposition decisions",
            ),
        )
    dt = bom_decision_service.build_plan_decision_tree(plan, price_mode=None)
    all_makeable = {int(t) for t in dt.get("all_makeable_ids") or [] if t}
    keep_make = {int(t) for t in body.make_type_ids if int(t) > 0}
    removed_type_ids = sorted(all_makeable - keep_make)
    user_settings.set_plan_manual_decision(plan_id, body.is_manual)
    res = apply_decompose_plan(plan_id, DecomposeApplyRequest(removed_type_ids=removed_type_ids))
    gnum = int(res.get("group_number") or 0)
    if gnum > 0:
        _auto_parallel_children_for_group(get_container().db, gnum, user_settings.get_target_child_hours())
    return {**res, "is_manual_decision": body.is_manual}


@router.post("/plans/apply-optimal-all")
def apply_optimal_all_plans() -> dict[str, Any]:
    """一键将全表未手调的待产母项按当前分级口径与省钱门槛应用最优拆解方案。"""
    c = get_container()
    manual_ids = user_settings.get_manual_decision_plan_ids()
    all_plans = plan_service.load_plans("全部")
    mothers = [
        p
        for p in all_plans
        if int(p.get("sub_level") or p.get("child_level") or 0) == 0
        and str(p.get("status") or "").lower() == PLAN_STATUS_PENDING
        and plan_job_kinds.normalize(p.get("activity")) in ("manufacturing", "reaction")
    ]
    applied = 0
    unchanged = 0
    skipped_manual = 0
    skipped_names: list[str] = []
    touched_groups: set[int] = set()
    for plan in mothers:
        pid = int(plan.get("id") or 0)
        if pid in manual_ids:
            skipped_manual += 1
            skipped_names.append(str(plan.get("product_name") or pid))
            continue
        dt = bom_decision_service.build_plan_decision_tree(plan, price_mode=None)
        rec = {int(t) for t in dt.get("recommended_make_ids") or [] if t}
        cur = {int(t) for t in dt.get("existing_make_ids") or [] if t}
        if rec == cur:
            unchanged += 1
            continue
        all_makeable = {int(t) for t in dt.get("all_makeable_ids") or [] if t}
        removed_type_ids = sorted(all_makeable - rec)
        res = apply_decompose_plan(pid, DecomposeApplyRequest(removed_type_ids=removed_type_ids))
        gnum = int(res.get("group_number") or 0)
        if gnum > 0:
            touched_groups.add(gnum)
        applied += 1

    target_hours = user_settings.get_target_child_hours()
    split_children = 0
    for gnum in sorted(touched_groups):
        split_children += _auto_parallel_children_for_group(c.db, gnum, target_hours)
    if applied > 0:
        try:
            _recalculate_active_plans(c.db)
        except Exception:
            log.debug("全表最优后重算计划利润率失败", exc_info=True)
        get_event_bus().publish(
            EVENT_PLANS_CHANGED,
            {"action": "apply_optimal_all", "applied": applied, "skipped_manual": skipped_manual},
        )
    return {
        "ok": True,
        "applied": applied,
        "unchanged": unchanged,
        "skipped_manual": skipped_manual,
        "skipped_names": skipped_names,
        "split_children": split_children,
    }


def _snapshot_hangar_items(hangar_id: int) -> tuple[dict[int, tuple[int, float]], dict[int, str]]:
    """读取机库当前 `(数量, 成本价)` 快照与物品名，供入库 diff 使用。"""
    items = inventory_manager.get_items(hangar_id)
    snap: dict[int, tuple[int, float]] = {}
    name_map: dict[int, str] = {}
    lang = name_resolver.current_item_language()
    for row in items:
        tid = int(row.get("type_id") or 0)
        if not tid:
            continue
        add_qty = int(row.get("quantity") or 0)
        add_cost = float(row.get("cost_price") or 0.0)
        prev_qty, prev_cost = snap.get(tid, (0, 0.0))
        new_qty = prev_qty + add_qty
        avg_cost = (prev_qty * prev_cost + add_qty * add_cost) / new_qty if new_qty > 0 else add_cost
        snap[tid] = (new_qty, avg_cost)
        display = name_resolver.pick_item_name(row.get("zh_name"), row.get("en_name"), lang)
        if display and (lang == "en-US" or row.get("zh_name")):
            name_map[tid] = display
    return snap, name_map


@router.post("/procurement/import-wallet")
def import_procurement_wallet(body: ProcurementWalletImportRequest) -> dict[str, Any]:
    """解析钱包交易买入行并加权入库至对应原料机库（复用 `inventory_clipboard_service` 与 `inventory_manager`）。"""
    from services.storage.inventory_import import compute_import_diff

    default_hid = inventory_manager.get_default_mat_hangar_and_system()[0]
    hangar_id = int(body.hangar_id or default_hid or 0)
    if hangar_id <= 0:
        raise HTTPException(
            status_code=400,
            detail=t(
                "请指定有效的 hangar_id 或配置默认材料机库",
                "Specify a valid hangar_id or configure a default material hangar",
            ),
        )

    stats: dict[str, Any] = {}
    parsed_preview: list[dict[str, Any]] = []
    unmatched_count = 0
    total_cost = 0.0
    if isinstance(body.items, list):
        raw_items = body.items
    elif body.text.strip():
        parsed, stats = inventory_clipboard_service.parse_purchase_clipboard(body.text)
        raw_items = []
        for r in parsed:
            tid = r.get("type_id")
            qty = int(r.get("qty") or 0)
            up = float(r.get("unit_price") or 0.0)
            matched = tid is not None
            if not matched:
                unmatched_count += 1
            else:
                total_cost += qty * up
            parsed_preview.append(
                {
                    "time": str(r.get("time") or ""),
                    "type_id": int(tid) if tid is not None else None,
                    "name": str(r.get("zh_name") or r.get("raw_name") or ""),
                    "raw_name": str(r.get("raw_name") or ""),
                    "qty": qty,
                    "unit_price": round(up, 2),
                    "total_price": round(qty * up, 2),
                    "seller": str(r.get("seller") or ""),
                    "status": str(r.get("status") or ("matched" if matched else "unmatched")),
                }
            )
            raw_items.append({"type_id": tid, "qty": qty, "unit_price": up, "selected": matched})
    else:
        raise HTTPException(status_code=400, detail=t("请提供 text 或 items", "Provide text or items"))

    before, names_before = _snapshot_hangar_items(hangar_id)
    data: list[tuple[int, int, float, int | None]] = []
    for entry in raw_items:
        if not isinstance(entry, dict):
            continue
        selected = entry.get("selected") if "selected" in entry else entry.get("checked", True)
        if not selected:
            continue
        tid_raw = entry.get("type_id")
        if not tid_raw:
            unmatched_count += 1
            continue
        try:
            if isinstance(tid_raw, bool):
                raise ValueError("type_id cannot be bool")
            tid = int(tid_raw)
            raw_qty = entry.get("qty", entry.get("quantity", 0))
            if isinstance(raw_qty, bool):
                raise ValueError("qty cannot be bool")
            qty = int(raw_qty or 0)
            raw_up = entry.get("unit_price", entry.get("cost_price", 0.0))
            if isinstance(raw_up, bool):
                raise ValueError("unit_price cannot be bool")
            up = float(raw_up or 0.0)
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=f"导入条目数值格式无效: {exc}") from exc
        if up < 0 or up != up or up == float("inf"):
            raise HTTPException(status_code=400, detail="导入条目单价必须为非负有限数值")
        if qty <= 0:
            continue
        if isinstance(body.items, list):
            total_cost += qty * up
        data.append((tid, qty, up, None))

    added, _moved = inventory_manager.apply_inventory_import(hangar_id, data, "incremental") if data else (0, 0)
    after, names_after = _snapshot_hangar_items(hangar_id)
    changes = compute_import_diff(
        before, after, {**names_before, **names_after}, list(dict.fromkeys([*before, *after]))
    )
    if added > 0:
        bus = get_event_bus()
        bus.publish(EVENT_INVENTORY_CHANGED, {"action": "import_wallet", "hangar_id": hangar_id, "added": added})
        bus.publish(
            EVENT_PLANS_CHANGED, {"action": "procurement_import_wallet", "hangar_id": hangar_id, "added": added}
        )

    return {
        "ok": True,
        "hangar_id": hangar_id,
        "added": added,
        "unmatched_count": unmatched_count,
        "sales_skipped": int(stats.get("sales") or 0),
        "unparsed_lines": int(stats.get("unparsed") or 0),
        "total_cost": round(total_cost, 2),
        "changes": changes,
        "items": parsed_preview,
    }
