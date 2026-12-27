"""数据同步与后台任务路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from api.events import publish_event
from api.jobs import get_job_manager
from api.scheduler import get_price_freshness
from services.esi import data_sync_service
from services.infra.event_bus import EVENT_PRICES_UPDATED, get_event_bus

from .._i18n_text import text as t
from .common import _format_sync_domain, _invalidate_scoring_caches

router = APIRouter()


@router.get("/data-sync/status")
def sync_status() -> list[dict[str, Any]]:
    """返回全部数据同步域鲜度信息。"""
    return [_format_sync_domain(item) for item in data_sync_service.get_sync_status()]


@router.post("/data-sync/{domain}")
def trigger_data_sync(domain: str, force: bool = False) -> dict[str, Any]:
    """提交指定数据域的后台同步任务并返回任务 ID（同域单飞去重）。"""
    norm = domain.strip()
    dedup_domain = "smart" if norm in ("smart", "all", "init", "") else norm
    dedup_key = f"data_sync:{dedup_domain}"

    def _run(token: Any, report: Any) -> dict[str, Any]:
        report(0, 1, t(f"正在同步数据域: {domain}", f"Syncing data domain: {domain}"))

        def should_stop() -> bool:
            return bool(token.cancelled)

        def _msg_cb(msg: str) -> None:
            if msg:
                report(0, 1, str(msg))

        if dedup_domain == "smart":
            res = data_sync_service.run_data_sync(
                None,
                force=force,
                progress_cb=_msg_cb,
                should_stop=should_stop,
            )
        else:
            res = data_sync_service.run_data_sync(
                [dedup_domain],
                force=force,
                progress_cb=_msg_cb,
                should_stop=should_stop,
            )

        outcomes = res.get("outcomes") if isinstance(res, dict) else None
        if isinstance(outcomes, dict):
            err_items = [
                f"{k}: {v.get('error') or v.get('summary') or t('同步失败', 'sync failed')}"
                for k, v in outcomes.items()
                if isinstance(v, dict) and v.get("status") == "error"
            ]
            if err_items:
                raise RuntimeError(t("；", "; ").join(err_items))

        prices_outcome = outcomes.get("prices") if isinstance(outcomes, dict) else None
        prices_ok = isinstance(prices_outcome, dict) and prices_outcome.get("status") == "ok"
        if prices_ok:
            _invalidate_scoring_caches()
            get_event_bus().publish(EVENT_PRICES_UPDATED, {"domain": domain, "force": force})
            publish_event("price_freshness", get_price_freshness())
        report(1, 1, t(f"数据同步完成: {domain}", f"Data sync complete: {domain}"))
        return {"ok": True, "domain": domain, "result": res}

    job = get_job_manager().submit(
        "data_sync",
        t(f"同步数据: {domain}", f"Sync data: {domain}"),
        _run,
        dedup_key=dedup_key,
    )
    return job.to_dict()


@router.get("/jobs")
def list_jobs(limit: int = Query(default=30, ge=1, le=2000)) -> list[dict[str, Any]]:
    """列出最近后台任务状态。"""
    return get_job_manager().list_recent(limit=limit)


@router.get("/jobs/{job_id}")
def get_job(job_id: str) -> dict[str, Any]:
    """查询单个后台任务状态。"""
    job = get_job_manager().get(job_id)
    if job is None:
        raise HTTPException(
            status_code=404,
            detail=t(f"未找到任务: {job_id}", f"Task not found: {job_id}"),
        )
    return job


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str) -> dict[str, Any]:
    """请求取消指定运行中的后台任务。"""
    ok = get_job_manager().cancel(job_id)
    if not ok:
        raise HTTPException(
            status_code=404,
            detail=t(f"未找到任务: {job_id}", f"Task not found: {job_id}"),
        )
    return {"ok": True, "id": job_id}
