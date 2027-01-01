"""个人与军团 ESI 在制工业产线读取、1:N 绑定、认领与确认完工路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from core.container import get_container
from core.logger import log
from services.industry import esi_job_sync_service, plan_service

router = APIRouter()


@router.get("/esi-jobs")
def get_esi_industry_jobs(
    scope: str = Query(default="all", pattern="^(all|personal|corp)$"),
) -> dict[str, Any]:
    """汇总个人/军团在制工业作业（军团优先去重并落库），返回对账差异与同类折叠聚合视图。"""
    return esi_job_sync_service.fetch_sync_and_reconcile(scope=scope)


@router.get("/esi-jobs/ownership-config")
def get_esi_job_ownership_config() -> dict[str, Any]:
    """读取军团产线归属档位与 `installer_id` ↔ 本地角色绑定配置。"""
    from services.industry import esi_job_dedup

    return esi_job_dedup.get_ownership_config()


@router.patch("/esi-jobs/ownership-config")
def patch_esi_job_ownership_config(payload: dict[str, Any]) -> dict[str, Any]:
    """保存军团产线归属档位与 `installer_id` ↔ 本地角色绑定配置并刷新总净资产快照。"""
    from services.industry import esi_job_dedup

    mode = payload.get("mode")
    bindings_raw = payload.get("installer_bindings")
    if mode is not None and str(mode).strip().lower() not in esi_job_dedup.VALID_OWNERSHIP_MODES:
        raise HTTPException(status_code=400, detail="mode 必须为 self_only 或 solo_corp")
    saved = esi_job_dedup.save_ownership_config(
        mode=str(mode) if mode is not None else None,
        installer_bindings=bindings_raw if isinstance(bindings_raw, dict) else None,
    )
    try:
        from services.storage import asset_snapshot_service

        asset_snapshot_service.record_snapshot()
    except Exception:
        log.debug("更新产线归属配置后刷新快照跳过", exc_info=True)
    return saved


@router.post("/esi-jobs/bind")
def bind_esi_job(payload: dict[str, Any]) -> dict[str, Any]:
    """将一条 ESI 产线绑定到指定本地生产计划（支持 1:N）。"""
    try:
        plan_id = int(payload["plan_id"])
        job_id = int(payload["job_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="请提供有效的 plan_id 与 job_id") from exc
    return esi_job_sync_service.bind_job_to_plan(plan_id, job_id, bind_mode="manual")


@router.delete("/esi-jobs/bind/{job_id}")
def unbind_esi_job(job_id: int) -> dict[str, Any]:
    """解除指定 ESI 产线与本地计划的绑定。"""
    return esi_job_sync_service.unbind_job(job_id)


@router.post("/esi-jobs/claim-plan")
def claim_esi_jobs_as_plan(payload: dict[str, Any]) -> dict[str, Any]:
    """从一组未绑定的 ESI 产线一键创建对应的本地运行中计划并建立绑定。"""
    job_ids_raw = payload.get("job_ids") or []
    job_ids = [int(j) for j in job_ids_raw if str(j).isdigit() and int(j) > 0]
    if not job_ids:
        raise HTTPException(status_code=400, detail="请提供至少一条 job_id")
    ph = ",".join("?" for _ in job_ids)
    rows = [
        dict(r)
        for r in get_container().db.query_all(
            "user", f"SELECT * FROM esi_industry_jobs WHERE job_id IN ({ph})", tuple(job_ids)
        )
    ]
    if not rows:
        raise HTTPException(status_code=404, detail="未找到对应的 ESI 产线记录，请先刷新实盘")
    first = rows[0]
    act_id = int(first.get("activity_id") or 1)
    prod_tid = int(first.get("product_type_id") or first.get("blueprint_type_id") or 0)
    bp_tid = int(first.get("blueprint_type_id") or prod_tid)
    total_runs = sum(max(1, int(r.get("runs") or 1)) for r in rows)
    parallels = len(rows)
    avg_runs = max(1, total_runs // parallels)
    activity_key = esi_job_sync_service._ACTIVITY_ID_TO_KEY.get(act_id, "manufacturing")
    names = esi_job_sync_service._resolve_type_names({prod_tid, bp_tid})
    from services.storage import hangar_service

    mat_hid, sys_id = hangar_service.get_default_mat_hangar_and_system()
    dep_hid = hangar_service.get_default_finished_hangar_id()
    plan_id = plan_service.insert_plan(
        prod_tid,
        names.get(prod_tid) or names.get(bp_tid) or str(prod_tid),
        {
            "runs": avg_runs,
            "parallels": parallels,
            "char_name": str(first.get("installer_name") or ""),
            "activity": activity_key,
            "blueprint_type_id": bp_tid,
            "mat_hangar_id": mat_hid,
            "deposit_hangar_id": dep_hid,
            "solar_system_id": sys_id,
        },
    )
    if plan_id <= 0:
        raise HTTPException(status_code=500, detail="创建本地计划失败")
    all_ready = all(str(r.get("status") or "").lower() == "ready" for r in rows)
    target_status = "ready" if all_ready else "in_progress"
    with get_container().db.connect("user") as conn:
        conn.execute(
            "UPDATE production_plans SET status = ?, mat_hangar_id = COALESCE(mat_hangar_id, ?), "
            "deposit_hangar_id = COALESCE(deposit_hangar_id, ?), solar_system_id = COALESCE(solar_system_id, ?) "
            "WHERE id = ?",
            (target_status, mat_hid, dep_hid, sys_id, plan_id),
        )
        conn.commit()
    for jid in job_ids:
        esi_job_sync_service.bind_job_to_plan(plan_id, jid, bind_mode="manual")
    from services.infra.event_bus import EVENT_PLANS_CHANGED, get_event_bus

    get_event_bus().publish(EVENT_PLANS_CHANGED, {"action": "claim_esi_jobs", "plan_id": plan_id})
    try:
        from services.storage import asset_snapshot_service

        asset_snapshot_service.record_snapshot()
    except Exception:
        log.debug("认领产线后刷新快照跳过", exc_info=True)
    return {"ok": True, "plan_id": plan_id, "job_ids": job_ids, "status": target_status}


@router.post("/esi-jobs/bind-and-start")
def bind_and_start_pending_plan(payload: dict[str, Any]) -> dict[str, Any]:
    """将游戏内已开工的 ESI 作业绑定到 `pending` 本地计划，并同步推进状态为 `in_progress`/`ready`。"""
    from datetime import UTC, datetime

    try:
        plan_id = int(payload["plan_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="请提供有效的 plan_id") from exc
    job_ids = [int(j) for j in (payload.get("job_ids") or []) if str(j).isdigit() and int(j) > 0]
    if not job_ids:
        raise HTTPException(status_code=400, detail="请提供至少一条 job_id")

    ph = ",".join("?" for _ in job_ids)
    with get_container().db.connect("user") as conn:
        plan_row = conn.execute("SELECT id, status FROM production_plans WHERE id = ?", (plan_id,)).fetchone()
        if not plan_row:
            raise HTTPException(status_code=404, detail="未找到对应的本地计划")
        job_rows = conn.execute(
            f"SELECT job_id, status FROM esi_industry_jobs WHERE job_id IN ({ph})", tuple(job_ids)
        ).fetchall()
        all_ready = bool(job_rows) and all(str(r[1] or "").lower() == "ready" for r in job_rows)
        next_status = "ready" if all_ready else "in_progress"
        now_iso = datetime.now(UTC).isoformat()
        conn.execute(
            "UPDATE production_plans SET status = ?, started_at = COALESCE(started_at, ?) WHERE id = ?",
            (next_status, now_iso, plan_id),
        )
        conn.commit()
    for jid in job_ids:
        esi_job_sync_service.bind_job_to_plan(plan_id, jid, bind_mode="manual")
    from services.infra.event_bus import EVENT_PLANS_CHANGED, get_event_bus

    get_event_bus().publish(EVENT_PLANS_CHANGED, {"action": "bind_and_start", "plan_id": plan_id})
    try:
        from services.storage import asset_snapshot_service

        asset_snapshot_service.record_snapshot()
    except Exception:
        log.debug("绑定并启动计划后刷新快照跳过", exc_info=True)
    return {"ok": True, "plan_id": plan_id, "job_ids": job_ids, "status": next_status}


@router.post("/esi-jobs/calibrate-plan")
def calibrate_plan_from_esi(payload: dict[str, Any]) -> dict[str, Any]:
    """按当前已绑定的在制/可交付 ESI 作业精确校准本地计划的轮数与线数。"""
    from services.industry import esi_job_matching
    from services.infra.event_bus import EVENT_PLANS_CHANGED, get_event_bus

    try:
        plan_id = int(payload["plan_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="请提供有效的 plan_id") from exc
    res = esi_job_matching.calibrate_plan_to_esi_runs(plan_id)
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=str(res.get("error") or "校准失败"))
    get_event_bus().publish(EVENT_PLANS_CHANGED, {"action": "calibrate_from_esi", **res})
    try:
        from services.storage import asset_snapshot_service

        asset_snapshot_service.record_snapshot()
    except Exception:
        log.debug("校准计划后刷新快照跳过", exc_info=True)
    return res


@router.post("/esi-jobs/confirm-complete")
def confirm_esi_complete(payload: dict[str, Any]) -> dict[str, Any]:
    """一键确认将指定本地计划推进为 `ready` 或走完整完工链路推进为 `completed` 并刷新快照。"""
    plan_ids_raw = payload.get("plan_ids") or []
    plan_ids = [int(p) for p in plan_ids_raw if str(p).isdigit() and int(p) > 0]
    target_status = str(payload.get("target_status") or "ready").strip().lower()
    if target_status not in ("ready", "completed"):
        raise HTTPException(status_code=400, detail="target_status 必须为 ready 或 completed")
    if not plan_ids:
        raise HTTPException(status_code=400, detail="请提供至少一条 plan_id")
    from services.infra.event_bus import EVENT_PLANS_CHANGED, get_event_bus

    if target_status == "completed":
        from services.industry import plan_completion_service
        from services.storage import hangar_service

        default_dep_hid = hangar_service.get_default_finished_hangar_id() or 0
        loaded_plans: list[dict[str, Any]] = []
        hangar_ids: list[int] = []
        for pid in plan_ids:
            p = plan_service.load_plan(pid)
            if p:
                loaded_plans.append(p)
                hangar_ids.append(int(p.get("deposit_hangar_id") or default_dep_hid or 0))
        details = plan_completion_service.complete_plans(
            loaded_plans,
            default_dep_hid,
            ask_outcome=False,
            allow_bp_short=True,
            update_hangar=True,
            hangar_ids=hangar_ids,
        )
        updated = int(details.get("completed") or 0)
        get_event_bus().publish(
            EVENT_PLANS_CHANGED, {"action": "confirm_esi_complete", "plan_ids": plan_ids, "updated": updated}
        )
        try:
            from services.storage import asset_snapshot_service

            asset_snapshot_service.record_snapshot()
        except Exception:
            log.debug("确认完工后刷新快照跳过", exc_info=True)
        return {"ok": True, "updated": updated, "status": target_status, "details": details}

    ph = ",".join("?" for _ in plan_ids)
    with get_container().db.connect("user") as conn:
        cur = conn.execute(
            f"UPDATE production_plans SET status = ? WHERE id IN ({ph})",
            (target_status, *plan_ids),
        )
        conn.commit()
    updated = int(cur.rowcount or 0)
    get_event_bus().publish(
        EVENT_PLANS_CHANGED, {"action": "confirm_esi_ready", "plan_ids": plan_ids, "updated": updated}
    )
    try:
        from services.storage import asset_snapshot_service

        asset_snapshot_service.record_snapshot()
    except Exception:
        log.debug("确认可交付后刷新快照跳过", exc_info=True)
    return {"ok": True, "updated": updated, "status": target_status}


@router.post("/esi-jobs/reconcile-dedup")
def reconcile_esi_dedup() -> dict[str, Any]:
    """一键去重对齐：自动绑定匹配计划、清理被 ESI 覆盖的多余重复本地占位计划并修正角色。"""
    from services.industry import esi_job_dedup
    from services.infra.event_bus import EVENT_PLANS_CHANGED, get_event_bus

    res = esi_job_dedup.reconcile_dedup_plans()
    get_event_bus().publish(EVENT_PLANS_CHANGED, {"action": "reconcile_dedup", **res})
    try:
        from services.storage import asset_snapshot_service

        asset_snapshot_service.record_snapshot()
    except Exception:
        log.debug("去重对齐后刷新快照跳过", exc_info=True)
    return res


@router.post("/esi-jobs/sync-char-assignments")
def sync_esi_char_assignments() -> dict[str, Any]:
    """一键按 ESI 修正角色分配，并将超员待开工计划均衡分配至空闲角色。"""
    from services.industry import esi_job_dedup
    from services.infra.event_bus import EVENT_PLANS_CHANGED, get_event_bus

    res = esi_job_dedup.sync_char_assignments_from_esi()
    get_event_bus().publish(EVENT_PLANS_CHANGED, {"action": "sync_char_assignments", **res})
    return res


@router.post("/esi-jobs/ignore-diff")
def ignore_esi_reconcile_diff(payload: dict[str, Any]) -> dict[str, Any]:
    """持久化忽略指定产线对账差异项，刷新后不再反复弹出黄色待确认横幅。"""
    diff_key = str(payload.get("diff_key") or "").strip()
    if not diff_key:
        diff_key = esi_job_sync_service.build_reconcile_diff_key(payload)
    if not diff_key or diff_key == "diff:0:0":
        raise HTTPException(status_code=400, detail="请提供有效的 diff_key 或 kind/plan_id/job_id")
    ignored = esi_job_sync_service.ignore_reconcile_diff(diff_key)
    return {"ok": True, "diff_key": diff_key, "ignored_keys": ignored}


@router.delete("/esi-jobs/ignore-diff")
def clear_ignored_esi_reconcile_diffs(diff_key: str | None = Query(default=None)) -> dict[str, Any]:
    """取消忽略单条对账差异（传入 `diff_key`）或清空全部已忽略项。"""
    ignored = esi_job_sync_service.clear_ignored_reconcile_diffs(diff_key)
    return {"ok": True, "ignored_keys": ignored}
