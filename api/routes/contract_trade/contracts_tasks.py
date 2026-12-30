"""公共合同后台抓取、物品补齐与任务状态轮询路由。"""

from __future__ import annotations

import threading
import time
from typing import Any

from fastapi import APIRouter, HTTPException

from api.jobs import CancelToken, JobRecord, ProgressReporter, get_job_manager
from core.constants import TRADE_HUB_IDS
from core.logger import log
from services.esi import data_sync_service
from services.importers import getcontracts

from .._i18n_text import text as t
from ._events import publish_event

router = APIRouter()


class _ContractTaskTracker:
    """跟踪合同抓取与物品补齐任务，保证对 market.db 的写任务互斥且可取消。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._active_job_id: str | None = None
        self._active_token: CancelToken | None = None
        self._state: dict[str, Any] = {
            "busy": False,
            "task_id": "",
            "kind": "idle",
            "status": "idle",
            "region_id": None,
            "contract_type": "",
            "current": 0,
            "total": 0,
            "message": "",
            "error": "",
            "written": 0,
            "fetched_count": 0,
            "started_at": None,
            "finished_at": None,
            "cancelled": False,
        }

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._state)

    def _update(self, **kwargs: Any) -> dict[str, Any]:
        with self._lock:
            self._state.update(kwargs)
            snap = dict(self._state)
        publish_event("contracts_task_progress", snap)
        return snap

    def start(
        self,
        *,
        kind: str,
        title: str,
        region_id: int | None,
        contract_type: str,
        fn: Any,
    ) -> dict[str, Any]:
        with self._lock:
            if self._state.get("busy"):
                raise HTTPException(
                    status_code=409,
                    detail=t(
                        "已有合同后台任务正在运行，请先等待完成或取消",
                        "A contract background task is already running; wait for it to finish or cancel it first",
                    ),
                )
            started = time.time()
            self._state = {
                "busy": True,
                "task_id": "",
                "kind": kind,
                "status": "running",
                "region_id": region_id,
                "contract_type": contract_type,
                "current": 0,
                "total": 0,
                "message": title,
                "error": "",
                "written": 0,
                "fetched_count": 0,
                "started_at": started,
                "finished_at": None,
                "cancelled": False,
            }

        def _wrapped(token: CancelToken, report: ProgressReporter) -> Any:
            with self._lock:
                self._active_token = token
            try:
                res = fn(token, report, self._update)
                with self._lock:
                    cancelled = token.cancelled
                    self._state.update(
                        {
                            "busy": False,
                            "status": "cancelled" if cancelled else "completed",
                            "cancelled": cancelled,
                            "finished_at": time.time(),
                        }
                    )
                    if isinstance(res, dict):
                        self._state.update(res)
                    snap = dict(self._state)
                    self._active_job_id = None
                    self._active_token = None
                publish_event("contracts_task_progress", snap)
                publish_event("contracts_updated", {"kind": kind, "region_id": region_id, "status": snap["status"]})
                return res
            except Exception as exc:
                log.warning("合同后台任务失败: kind=%s error=%s", kind, exc, exc_info=True)
                with self._lock:
                    cancelled = token.cancelled
                    self._state.update(
                        {
                            "busy": False,
                            "status": "cancelled" if cancelled else "failed",
                            "error": str(exc),
                            "message": (
                                t(f"任务失败: {exc}", f"Task failed: {exc}")
                                if not cancelled
                                else t("任务已取消", "Task cancelled")
                            ),
                            "cancelled": cancelled,
                            "finished_at": time.time(),
                        }
                    )
                    snap = dict(self._state)
                    self._active_job_id = None
                    self._active_token = None
                publish_event("contracts_task_progress", snap)
                return {"error": str(exc)}

        try:
            rec: JobRecord = get_job_manager().submit(f"contracts_{kind}", title, _wrapped)
        except Exception as exc:
            with self._lock:
                self._state.update(
                    {
                        "busy": False,
                        "status": "failed",
                        "error": str(exc),
                        "message": t(f"提交任务失败: {exc}", f"Failed to submit task: {exc}"),
                        "finished_at": time.time(),
                    }
                )
            log.warning("提交合同后台任务失败: kind=%s", kind, exc_info=True)
            raise HTTPException(
                status_code=500,
                detail=t(f"提交任务失败: {exc}", f"Failed to submit task: {exc}"),
            ) from exc

        with self._lock:
            if self._state.get("busy"):
                self._active_job_id = rec.id
            self._state["task_id"] = rec.id
            snap = dict(self._state)
        publish_event("contracts_task_progress", snap)
        return snap

    def cancel(self) -> tuple[bool, str, dict[str, Any]]:
        with self._lock:
            if not self._state.get("busy"):
                return False, t("当前没有运行中的合同任务", "No running contract task"), dict(self._state)
            token = self._active_token
            job_id = self._active_job_id
            self._state["cancelled"] = True
            self._state["message"] = t("正在取消合同任务...", "Cancelling contract task...")
            snap = dict(self._state)
        if token is not None:
            token.cancel()
        if job_id:
            get_job_manager().cancel(job_id)
        publish_event("contracts_task_progress", snap)
        return True, t("已发送取消请求", "Cancellation request sent"), snap


_task_tracker = _ContractTaskTracker()


@router.get("/contracts/task-status")
def get_contracts_task_status() -> dict[str, Any]:
    """查询合同抓取或物品补齐后台任务状态。"""
    return _task_tracker.snapshot()


@router.post("/contracts/smart-sync")
def start_contracts_smart_sync(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """一键智能同步：优先走 EVE Ref 全服快照（支持 `force`），失败或指定 `esi` 时回退 ESI 并同时补齐交换与拍卖。"""
    import api.routes.contract_trade._contracts_common as _facade

    def _safe_int(val: Any, name: str) -> int:
        if isinstance(val, bool):
            raise HTTPException(status_code=400, detail=f"{name} must be an integer")
        try:
            return int(val)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=f"{name} must be an integer") from exc

    body = payload or {}
    raw_ids = body.get("region_ids")
    target_region_ids: list[int] = []
    if isinstance(raw_ids, list):
        target_region_ids = sorted({v for r in raw_ids if r is not None and (v := _safe_int(r, "region_ids")) > 0})
    raw_rid = body.get("region_id")
    if not target_region_ids:
        rid_val = _safe_int(raw_rid, "region_id") if raw_rid is not None else 0
        rid_single = rid_val if rid_val > 0 else int(TRADE_HUB_IDS["Jita"])
        target_region_ids = [rid_single]
    region_id = target_region_ids[0]
    contract_type = _facade._normalize_contract_type(str(body.get("contract_type") or "item_exchange"))
    raw_mf = body.get("max_fill")
    max_fill = max(1, min(_safe_int(raw_mf, "max_fill") if raw_mf is not None else 600, 5000))
    source = str(body.get("source") or "auto").strip().lower()
    if source not in ("auto", "everef", "esi"):
        source = "auto"
    force = bool(body.get("force", False))

    def _run(token: CancelToken, report: ProgressReporter, update_state: Any) -> dict[str, Any]:
        stopped = lambda: token.cancelled  # noqa: E731
        everef_err: Exception | None = None

        if source in ("auto", "everef"):
            try:
                from services.importers import everef_contracts  # type: ignore[attr-defined]

                sync_fn = getattr(everef_contracts, "sync_everef_contracts", None)
                if sync_fn is None:
                    raise ImportError("everef_contracts.sync_everef_contracts unavailable")
                msg_ev = t(
                    "正在通过 EVE Ref 同步全服公开合同快照...",
                    "Syncing full-universe public contracts via EVE Ref...",
                )
                update_state(current=0, total=1, message=msg_ev)
                report(0, 1, msg_ev)
                ev_res = sync_fn(force=force, should_stop=stopped)
                if stopped():
                    return {
                        "source": "everef",
                        "skipped": True,
                        "cancelled": True,
                        "message": t("同步已取消", "Sync cancelled"),
                    }
                if isinstance(ev_res, dict) and ev_res.get("ok") is False:
                    raise RuntimeError(str(ev_res.get("error") or ev_res.get("message") or "EVE Ref sync failed"))
                _facade._invalidate_contract_cache()
                skipped = bool(ev_res.get("skipped")) if isinstance(ev_res, dict) else False
                fetched_cnt = (
                    int(ev_res.get("contracts_count") or ev_res.get("contracts") or ev_res.get("fetched_count") or 0)
                    if isinstance(ev_res, dict)
                    else 0
                )
                written_cnt = (
                    int(ev_res.get("items_count") or ev_res.get("items") or ev_res.get("written") or 0)
                    if isinstance(ev_res, dict)
                    else 0
                )
                msg_done = (
                    t(
                        "EVE Ref 快照未更新，已秒级跳过（如需强制重下请勾选强制同步）",
                        "EVE Ref snapshot unchanged; skipped (use force to redownload)",
                    )
                    if skipped
                    else t(
                        f"EVE Ref 全服同步完成：合同 {fetched_cnt:,} 条，物品 {written_cnt:,} 行",
                        f"EVE Ref sync complete: {fetched_cnt:,} contracts, {written_cnt:,} items",
                    )
                )
                data_sync_service._record_sync_meta("contracts", "ok", msg_done)
                publish_event("contracts_updated", {"kind": "smart_sync_everef", "region_id": region_id})
                return {
                    "source": "everef",
                    "skipped": skipped,
                    "fetched_count": fetched_cnt,
                    "written": written_cnt,
                    "current": 1,
                    "total": 1,
                    "message": msg_done,
                }
            except Exception as exc:  # 捕获未安装或网络故障，auto 模式下回退 ESI
                everef_err = exc
                if source == "everef":
                    raise
                log.warning("EVE Ref 合同同步失败，自动回退 ESI: %s", exc, exc_info=True)

        fallback_prefix = (
            t("EVE Ref 暂不可用，已自动回退 ESI；", "EVE Ref unavailable, falling back to ESI; ")
            if everef_err is not None
            else ""
        )
        msg_list = fallback_prefix + t(
            f"阶段 1/2：正在拉取 {len(target_region_ids)} 个星域公开合同列表...",
            f"Phase 1/2: fetching public contract lists for {len(target_region_ids)} region(s)...",
        )
        update_state(current=0, total=2, message=msg_list)
        report(0, 2, msg_list)
        counts = getcontracts.run_contract_update(target_region_ids)
        fetched_total = int(sum(counts.values()))
        _facade._invalidate_contract_cache()
        publish_event("contracts_updated", {"kind": "smart_sync_list", "region_id": region_id})

        if token.cancelled:
            return {
                "source": "esi",
                "fetched_count": fetched_total,
                "written": 0,
                "message": t(
                    f"已取消（已落库 {fetched_total:,} 条列表）", f"Cancelled ({fetched_total:,} contracts stored)"
                ),
            }

        ids_seen: set[int] = set()
        ids: list[int] = []
        fill_types = ("item_exchange", "auction")
        for rid in target_region_ids:
            for ft in fill_types:
                for cid in getcontracts.list_contracts_needing_items_prioritized(rid, ft, limit=max_fill):
                    if cid not in ids_seen:
                        ids_seen.add(cid)
                        ids.append(cid)

        if not ids:
            summary_empty = fallback_prefix + t(
                f"已同步 {fetched_total:,} 条列表，交换/拍卖物品已全部补齐",
                f"Synced {fetched_total:,} contracts; exchange & auction items already filled",
            )
            data_sync_service._record_sync_meta("contracts", "ok", summary_empty)
            return {
                "source": "esi",
                "fetched_count": fetched_total,
                "written": 0,
                "current": 1,
                "total": 1,
                "message": summary_empty,
            }

        total_ids = len(ids)
        written_total = 0
        chunk_size = 30
        update_state(
            current=0,
            total=total_ids,
            fetched_count=fetched_total,
            message=fallback_prefix
            + t(
                f"阶段 2/2：优先流式补齐 {total_ids:,} 份交换/拍卖合同物品...",
                f"Phase 2/2: streaming items for {total_ids:,} exchange/auction contracts...",
            ),
        )
        for start in range(0, total_ids, chunk_size):
            if stopped():
                break
            batch = ids[start : start + chunk_size]

            def _on_sub(done_sub: int, _tot_sub: int, base: int = start) -> None:
                done = min(total_ids, base + done_sub)
                msg = fallback_prefix + t(
                    f"阶段 2/2：流式补齐中 {done:,}/{total_ids:,}（列表 {fetched_total:,}）",
                    f"Phase 2/2: filling {done:,}/{total_ids:,} (list {fetched_total:,})",
                )
                update_state(current=done, total=total_ids, message=msg)
                report(done, total_ids, msg)

            written_total += int(getcontracts.run_items_fill(batch, progress_cb=_on_sub, should_stop=stopped))
            _facade._invalidate_contract_cache()
            publish_event("contracts_updated", {"kind": "smart_sync_batch", "region_id": region_id})

        final_msg = fallback_prefix + (
            t(
                f"已取消（列表 {fetched_total:,} 条，已写入物品 {written_total:,} 行）",
                f"Cancelled ({fetched_total:,} list, {written_total:,} items written)",
            )
            if token.cancelled
            else t(
                f"智能同步完成：列表 {fetched_total:,} 条，优先补齐写入 {written_total:,} 行物品",
                f"Smart sync complete: {fetched_total:,} contracts, {written_total:,} items filled",
            )
        )
        if not token.cancelled:
            data_sync_service._record_sync_meta("contracts", "ok", final_msg)
        return {
            "source": "esi",
            "fetched_count": fetched_total,
            "written": written_total,
            "total": total_ids,
            "message": final_msg,
        }

    state = _task_tracker.start(
        kind="smart_sync",
        title=t(
            f"一键智能同步星域 {region_id} ({source})",
            f"Smart sync region {region_id} ({source})",
        ),
        region_id=region_id,
        contract_type=contract_type,
        fn=_run,
    )
    return {"ok": True, **state}


@router.post("/contracts/fetch")
def start_contracts_fetch(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """启动 ESI 公共合同列表抓取后台任务（按星域逐一落库，可取消）。"""
    import api.routes.contract_trade._contracts_common as _facade

    body = payload or {}
    raw_ids = body.get("region_ids")
    try:
        if isinstance(raw_ids, list) and raw_ids:
            region_ids = [int(r) for r in raw_ids if r is not None and not isinstance(r, bool) and int(r) > 0]
        elif body.get("region_id") is not None and not isinstance(body.get("region_id"), bool):
            rid_v = int(body["region_id"])
            region_ids = [rid_v] if rid_v > 0 else []
        elif body.get("region_id") is None:
            region_ids = [int(rid) for rid in TRADE_HUB_IDS.values()]
        else:
            raise ValueError("invalid region_id")
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=t("region_id 必须为整数", "region_id must be an integer")) from exc

    if not region_ids:
        raise HTTPException(
            status_code=400,
            detail=t("请至少提供一个有效的 region_id", "Provide at least one valid region_id"),
        )

    single_rid = region_ids[0] if len(region_ids) == 1 else None

    def _run(token: CancelToken, report: ProgressReporter, update_state: Any) -> dict[str, Any]:
        total_regions = len(region_ids)
        total_fetched = 0
        per_region: dict[str, int] = {}
        for idx, rid in enumerate(region_ids):
            if token.cancelled:
                update_state(
                    current=idx,
                    total=total_regions,
                    message=t(
                        f"已取消（已完成 {idx}/{total_regions} 个星域）",
                        f"Cancelled (completed {idx}/{total_regions} regions)",
                    ),
                )
                break
            msg = t(
                f"正在拉取星域 {rid} 的合同列表 ({idx + 1}/{total_regions})...",
                f"Fetching contract list for region {rid} ({idx + 1}/{total_regions})...",
            )
            update_state(current=idx, total=total_regions, message=msg)
            report(idx, total_regions, msg)
            counts = getcontracts.run_contract_update([rid])
            cnt = int(sum(counts.values()))
            per_region[str(rid)] = cnt
            total_fetched += cnt
            done_msg = t(
                f"星域 {rid} 落库 {cnt:,} 条合同 ({idx + 1}/{total_regions})",
                f"Region {rid}: stored {cnt:,} contracts ({idx + 1}/{total_regions})",
            )
            _facade._invalidate_contract_cache()
            update_state(current=idx + 1, total=total_regions, fetched_count=total_fetched, message=done_msg)
            report(idx + 1, total_regions, done_msg)

        final_msg = (
            t(
                f"已取消，共落库 {total_fetched:,} 条合同",
                f"Cancelled; stored {total_fetched:,} contracts in total",
            )
            if token.cancelled
            else t(
                f"已拉取并落库 {total_fetched:,} 条合同",
                f"Fetched and stored {total_fetched:,} contracts",
            )
        )
        return {
            "current": len(per_region),
            "total": total_regions,
            "fetched_count": total_fetched,
            "regions": per_region,
            "message": final_msg,
        }

    state = _task_tracker.start(
        kind="fetch",
        title=t(
            f"拉取 {len(region_ids)} 个星域公开合同",
            f"Fetching public contracts for {len(region_ids)} regions",
        ),
        region_id=single_rid,
        contract_type="",
        fn=_run,
    )
    return {"ok": True, **state}


@router.post("/contracts/fill-items")
def start_contracts_fill_items(payload: dict[str, Any]) -> dict[str, Any]:
    """启动合同发布者名字与物品明细后台补齐任务（协作式可取消）。"""
    import api.routes.contract_trade._contracts_common as _facade

    try:
        raw_rid = payload.get("region_id")
        if isinstance(raw_rid, bool):
            raise ValueError("bool")
        region_id = int(raw_rid) if raw_rid is not None and int(raw_rid) > 0 else int(TRADE_HUB_IDS["Jita"])
        contract_type = _facade._normalize_contract_type(str(payload.get("contract_type") or "item_exchange"))
        raw_cids = payload.get("contract_ids")
        contract_ids: list[int] | None = None
        if isinstance(raw_cids, list):
            if any(isinstance(c, bool) for c in raw_cids):
                raise ValueError("bool")
            contract_ids = [int(c) for c in raw_cids if c is not None and int(c) > 0]
        raw_iids = payload.get("issuer_ids")
        if isinstance(raw_iids, list) and any(isinstance(i, bool) for i in raw_iids):
            raise ValueError("bool")
        issuer_ids: list[int] = (
            sorted({int(i) for i in raw_iids if i is not None and int(i) > 0}) if isinstance(raw_iids, list) else []
        )
        raw_lim = payload.get("limit")
        if isinstance(raw_lim, bool):
            raise ValueError("bool")
        limit = max(1, min(int(raw_lim) if raw_lim is not None else 50000, 50000))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=t("参数必须为整数", "Numeric parameters must be integers")) from exc

    if contract_type == "courier" and not issuer_ids:
        return {
            "ok": False,
            "message": t(
                "运输合同没有物品详情，不需要补齐",
                "Courier contracts have no item details; nothing to fill",
            ),
            **_task_tracker.snapshot(),
        }

    def _run(token: CancelToken, report: ProgressReporter, update_state: Any) -> dict[str, Any]:
        stopped = lambda: token.cancelled  # noqa: E731
        names_written = 0
        if issuer_ids:
            resolving_msg = t(
                f"正在解析 {len(issuer_ids):,} 个发布者名字...",
                f"Resolving {len(issuer_ids):,} issuer names...",
            )
            update_state(message=resolving_msg)
            report(0, 1, resolving_msg)
            names_written = int(getcontracts.run_issuer_name_fill(issuer_ids, should_stop=stopped))

        if token.cancelled:
            return {
                "written": 0,
                "names_written": names_written,
                "message": t(
                    f"已取消（已解析 {names_written} 个发布者名字）",
                    f"Cancelled ({names_written} issuer names resolved)",
                ),
            }

        if contract_type == "courier":
            return {
                "written": 0,
                "names_written": names_written,
                "current": 1,
                "total": 1,
                "message": t(
                    f"已解析 {names_written} 个发布者名字",
                    f"Resolved {names_written} issuer names",
                ),
            }

        ids = (
            contract_ids
            if contract_ids is not None
            else getcontracts.list_contracts_needing_items(region_id, contract_type, limit=limit)
        )
        if not ids:
            msg = (
                t(f"已解析 {names_written} 个发布者名字", f"Resolved {names_written} issuer names")
                if names_written
                else t("没有待补齐的合同", "No contracts need filling")
            )
            return {"written": 0, "names_written": names_written, "current": 0, "total": 0, "message": msg}

        total = len(ids)
        filling_msg = t(
            f"正在补齐 {total:,} 份合同物品...",
            f"Filling items for {total:,} contracts...",
        )
        update_state(current=0, total=total, message=filling_msg)
        report(0, total, filling_msg)

        def _on_progress(done: int, tot: int) -> None:
            msg = t(f"物品补齐中... {done:,} / {tot:,}", f"Filling items... {done:,} / {tot:,}")
            update_state(current=done, total=tot, message=msg)
            report(done, tot, msg)

        written = int(getcontracts.run_items_fill(ids, progress_cb=_on_progress, should_stop=stopped))
        _facade._invalidate_contract_cache()
        parts = [
            t("已取消", "Cancelled") if token.cancelled else t("补齐完成", "Fill complete"),
            t(f"写入 {written:,} 条物品", f"wrote {written:,} items"),
        ]
        if names_written:
            parts.append(t(f"解析 {names_written:,} 个发布者名字", f"resolved {names_written:,} issuer names"))
        return {
            "written": written,
            "names_written": names_written,
            "total": total,
            "message": t("，", ", ").join(parts),
        }

    state = _task_tracker.start(
        kind="fill_items",
        title=t(
            f"补齐星域 {region_id} 合同物品 ({contract_type})",
            f"Fill contract items for region {region_id} ({contract_type})",
        ),
        region_id=region_id,
        contract_type=contract_type,
        fn=_run,
    )
    return {"ok": True, **state}


@router.post("/contracts/cancel")
def cancel_contracts_task() -> dict[str, Any]:
    """取消当前运行中的合同抓取或物品补齐任务。"""
    ok, msg, state = _task_tracker.cancel()
    return {"ok": ok, "message": msg, **state}
