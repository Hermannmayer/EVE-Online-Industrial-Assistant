"""批量完工预检、批量完工结算与机库原料覆盖率实现（自 api/routes/industry/execution.py 拆分）。"""

from __future__ import annotations

from typing import Any

from core.container import get_container
from core.logger import log
from services.industry import (
    plan_completion_service,
    plan_execution,
    plan_job_kinds,
    plan_service,
)
from services.infra import name_resolver
from services.infra.event_bus import EVENT_INVENTORY_CHANGED, EVENT_PLANS_CHANGED, get_event_bus
from services.storage import inventory_manager

from .._i18n_text import text as t
from .schemas import CompleteBatchRequest, CompletePreflightRequest


def _select_plans_for_completion(plan_ids: list[int]) -> list[dict[str, Any]]:
    rows = plan_service.load_plans("全部")
    if plan_ids:
        wanted = {int(pid) for pid in plan_ids if pid}
        return [p for p in rows if int(p.get("id") or 0) in wanted]
    return [p for p in rows if str(p.get("status") or "").lower() == "ready"]


def complete_preflight_impl(body: CompletePreflightRequest | None = None) -> dict[str, Any]:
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


def complete_batch_impl(body: CompleteBatchRequest) -> dict[str, Any]:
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


def get_hangar_material_coverage_impl(hangar_id: int) -> dict[str, Any]:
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


__all__ = [
    "complete_batch_impl",
    "complete_preflight_impl",
    "get_hangar_material_coverage_impl",
]
