"""启动自检与初始化向导路由。"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException

from api.events import publish_event
from api.jobs import get_job_manager
from api.scheduler import get_price_freshness
from core.logger import log
from core.paths import BP_DB_PATH, MKT_DB_PATH, REF_DB_PATH, USR_DB_PATH
from services.infra import init_check, init_service, user_settings
from services.infra.event_bus import EVENT_PRICES_UPDATED, get_event_bus
from services.storage import history_parquet_store

from .common import (
    _ESI_PROBE_CACHE,
    _format_init_step_detail,
    _invalidate_scoring_caches,
    _probe_esi_status,
    _size_mb,
)

router = APIRouter()

_INIT_STATE_LOCK = threading.RLock()

_INIT_STATE: dict[str, Any] = {
    "running": False,
    "job_id": None,
    "started_at": None,
    "step_states": {},
    "skipped_keys": set(),
    "eta_sec": None,
}

_INIT_LAST_PUSH_TS = 0.0


def _emit_init_snapshot(*, force: bool = False) -> None:
    """将当前初始化状态通过 SSE init_progress 事件推送给前端（默认 120ms 节流）。"""
    global _INIT_LAST_PUSH_TS
    now = time.monotonic()
    if not force and (now - _INIT_LAST_PUSH_TS) < 0.12:
        return
    _INIT_LAST_PUSH_TS = now
    try:
        publish_event("init_progress", get_init_status(probe_esi=False))
    except Exception:
        log.debug("推送 init_progress SSE 事件失败", exc_info=True)


def _cached_probe_esi(timeout_s: float = 3.0) -> tuple[bool, str]:
    """对 ESI 连通探测做 15s 内存缓存，避免初始化向导轮询频繁阻塞外网。"""
    now = time.monotonic()
    if now - float(_ESI_PROBE_CACHE.get("ts", 0.0)) < 15.0:
        return bool(_ESI_PROBE_CACHE["ok"]), str(_ESI_PROBE_CACHE["detail"])
    ok, detail = _probe_esi_status(timeout_s)
    _ESI_PROBE_CACHE["ts"] = now
    _ESI_PROBE_CACHE["ok"] = bool(ok)
    _ESI_PROBE_CACHE["detail"] = str(detail)
    return bool(ok), str(detail)


@router.get("/startup-checks")
def get_startup_checks() -> dict[str, Any]:
    """执行启动自检：四库存在性、SDE 物品表、行情缓存、Parquet 历史引擎与用户配置。"""
    ref_ok = Path(REF_DB_PATH).exists()
    mkt_ok = Path(MKT_DB_PATH).exists()
    bp_ok = Path(BP_DB_PATH).exists()
    usr_ok = Path(USR_DB_PATH).exists()
    item_count = init_check.check_items() if ref_ok else 0
    price_count = init_check.check_prices() if mkt_ok else 0
    pq_ready = history_parquet_store.has_parquet_history()
    cfg_ok = True
    cfg_detail = "已加载"
    try:
        user_settings.load_settings()
    except Exception as exc:
        log.warning("启动自检读取用户配置失败", exc_info=True)
        cfg_ok = False
        cfg_detail = f"读取失败：{exc}"

    steps = [
        {
            "key": "db_ref",
            "label": "reference.db",
            "name": "reference.db",
            "ok": ref_ok,
            "ready": ref_ok,
            "state": "ready" if ref_ok else "missing",
            "detail": f"{_size_mb(REF_DB_PATH)} MB" if ref_ok else "文件缺失",
        },
        {
            "key": "db_mkt",
            "label": "market.db",
            "name": "market.db",
            "ok": mkt_ok,
            "ready": mkt_ok,
            "state": "ready" if mkt_ok else "missing",
            "detail": f"{_size_mb(MKT_DB_PATH)} MB" if mkt_ok else "文件缺失",
        },
        {
            "key": "db_bp",
            "label": "blueprint.db",
            "name": "blueprint.db",
            "ok": bp_ok,
            "ready": bp_ok,
            "state": "ready" if bp_ok else "missing",
            "detail": f"{_size_mb(BP_DB_PATH)} MB" if bp_ok else "文件缺失",
        },
        {
            "key": "db_user",
            "label": "user.db",
            "name": "user.db",
            "ok": usr_ok,
            "ready": usr_ok,
            "state": "ready" if usr_ok else "missing",
            "detail": f"{_size_mb(USR_DB_PATH)} MB" if usr_ok else "文件缺失",
        },
        {
            "key": "sde_items",
            "label": "SDE 物品表",
            "name": "SDE 物品表",
            "ok": item_count > 0,
            "ready": item_count > 0,
            "state": "ready" if item_count > 0 else "missing",
            "detail": f"{item_count} 条记录",
        },
        {
            "key": "market_prices",
            "label": "行情缓存",
            "name": "行情缓存",
            "ok": price_count > 0,
            "ready": price_count > 0,
            "state": "ready" if price_count > 0 else "missing",
            "detail": f"{price_count} 条价格",
        },
        {
            "key": "parquet",
            "label": "Parquet 历史引擎",
            "name": "Parquet 历史引擎",
            "ok": pq_ready,
            "ready": pq_ready,
            "state": "ready" if pq_ready else "missing",
            "detail": "已就绪" if pq_ready else "未生成（可选）",
        },
        {
            "key": "user_settings",
            "label": "用户配置",
            "name": "用户配置",
            "ok": cfg_ok,
            "ready": cfg_ok,
            "state": "ready" if cfg_ok else "missing",
            "detail": cfg_detail,
        },
    ]
    all_ok = all(bool(s["ok"]) for s in steps if s["key"] != "parquet")
    return {"ok": all_ok, "ready": all_ok, "progress": 100, "steps": steps}


@router.get("/init/status")
def get_init_status(probe_esi: bool = True) -> dict[str, Any]:
    """返回 10 步数据初始化就绪状态、实时运行态与 ESI 连通探测结果。"""
    status_map = init_check.check_all()
    with _INIT_STATE_LOCK:
        running = bool(_INIT_STATE["running"])
        job_id = _INIT_STATE["job_id"]
        started_at = _INIT_STATE["started_at"]
        eta_sec = _INIT_STATE["eta_sec"]
        step_states = dict(_INIT_STATE["step_states"])
        skipped_keys = set(_INIT_STATE["skipped_keys"])

    steps: list[dict[str, Any]] = []
    for step in init_service.STEPS:
        done = bool(status_map.get(step.key, False))
        st_info = dict(step_states.get(step.key) or {})
        raw_status = str(st_info.get("status") or "").lower()
        if done and raw_status != "running":
            step_status = "completed"
        elif step.key in skipped_keys and not done:
            step_status = "skipped"
        elif raw_status in ("running", "failed", "error", "cancelled", "completed", "skipped"):
            step_status = "failed" if raw_status == "error" else raw_status
        else:
            step_status = "completed" if done else "pending"
        detail = str(st_info.get("detail") or "") or _format_init_step_detail(step.key, done)
        pct = int(st_info.get("progress", 100 if done else 0) or 0)
        steps.append(
            {
                "key": step.key,
                "name": step.name,
                "label": step.name,
                "critical": bool(step.critical),
                "needs_network": bool(step.needs_network),
                "depends_on": list(step.depends_on),
                "done": done,
                "ready": done,
                "status": step_status,
                "progress": max(0, min(100, pct)),
                "percent": max(0, min(100, pct)),
                "detail": detail,
            }
        )
    esi_ok, esi_detail = _cached_probe_esi(3.0) if probe_esi else (False, "已跳过探测")
    all_done = all(s["done"] for s in steps)
    critical_done = all(s["done"] for s in steps if s["critical"])
    elapsed_sec = int(max(0.0, time.monotonic() - started_at)) if running and started_at else 0
    return {
        "steps": steps,
        "running": running,
        "job_id": job_id,
        "elapsed_sec": elapsed_sec,
        "eta_sec": eta_sec if running else None,
        "all_done": all_done,
        "critical_done": critical_done,
        "missing_count": sum(1 for s in steps if not s["done"]),
        "esi": {"ok": esi_ok, "detail": esi_detail},
        "esi_ok": esi_ok,
        "network_ok": esi_ok,
        "net_text": esi_detail,
    }


@router.post("/init/run")
def run_init_wizard(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """通过后台任务池异步运行/控制真实 10 步数据初始化向导（支持 start/continue/retry/cancel/skip）。"""
    body = payload or {}
    action = str(body.get("action") or "").strip().lower()
    single_step = str(body.get("step") or "").strip()
    raw_keys = body.get("step_keys") or body.get("steps")
    force = bool(body.get("force", False))
    valid_keys = {s.key for s in init_service.STEPS}

    if action == "recheck":
        _ESI_PROBE_CACHE["ts"] = 0.0
        snap = get_init_status(probe_esi=True)
        publish_event("init_progress", snap)
        return {"ok": True, "action": "recheck", **snap}

    if action == "cancel":
        with _INIT_STATE_LOCK:
            cur_job_id = _INIT_STATE["job_id"]
            _INIT_STATE["running"] = False
            _INIT_STATE["eta_sec"] = None
            for k, v in list(_INIT_STATE["step_states"].items()):
                if v.get("status") == "running":
                    _INIT_STATE["step_states"][k] = {**v, "status": "cancelled", "detail": "已取消"}
        if cur_job_id:
            get_job_manager().cancel(str(cur_job_id))
        _emit_init_snapshot(force=True)
        return {"ok": True, "action": "cancel", "job_id": cur_job_id}

    if action == "skip":
        if single_step and single_step in valid_keys:
            with _INIT_STATE_LOCK:
                _INIT_STATE["skipped_keys"].add(single_step)
                _INIT_STATE["step_states"][single_step] = {
                    "status": "skipped",
                    "progress": 0,
                    "detail": "用户已跳过",
                }
        _emit_init_snapshot(force=True)
        return {"ok": True, "action": "skip", "step": single_step}

    selected_keys: list[str] | None = None
    if action == "retry_failed":
        with _INIT_STATE_LOCK:
            failed_keys = [
                k
                for k, v in _INIT_STATE["step_states"].items()
                if k in valid_keys and str(v.get("status") or "").lower() in ("failed", "error", "cancelled")
            ]
        if not failed_keys:
            return {"ok": True, "action": "retry_failed", "targets": [], "summary": "没有需要重试的步骤"}
        selected_keys = failed_keys
    elif action == "retry" and single_step:
        if single_step not in valid_keys:
            raise HTTPException(status_code=400, detail=f"无效的初始化步骤 key: {single_step}")
        selected_keys = [single_step]
    elif isinstance(raw_keys, list) and raw_keys:
        selected_keys = [str(k).strip() for k in raw_keys if str(k).strip() in valid_keys]
        if not selected_keys:
            raise HTTPException(status_code=400, detail="没有有效的初始化步骤 key")

    def _run(token: Any, report: Any) -> dict[str, Any]:
        status_map = init_check.check_all()
        with _INIT_STATE_LOCK:
            skipped = set(_INIT_STATE["skipped_keys"])
        if selected_keys is not None:
            targets = list(selected_keys)
            with _INIT_STATE_LOCK:
                for k in targets:
                    _INIT_STATE["skipped_keys"].discard(k)
        elif force:
            targets = [s.key for s in init_service.STEPS]
        else:
            targets = [s.key for s in init_service.STEPS if not status_map.get(s.key, False) and s.key not in skipped]

        if not targets:
            with _INIT_STATE_LOCK:
                _INIT_STATE["running"] = False
                _INIT_STATE["eta_sec"] = None
            report(1, 1, "所有初始化步骤均已就绪")
            return {"ok": True, "targets": [], "results": {}, "summary": "所有步骤已就绪"}

        total = len(targets)
        done_count = 0
        lock = threading.Lock()
        results: dict[str, dict[str, Any]] = {}
        start_ts = time.monotonic()
        with _INIT_STATE_LOCK:
            _INIT_STATE["running"] = True
            _INIT_STATE["started_at"] = start_ts
            _INIT_STATE["eta_sec"] = None
            for k in targets:
                _INIT_STATE["step_states"][k] = {"status": "pending", "progress": 0, "detail": "等待执行"}

        svc = init_service.InitService()

        def _update_eta(completed: int) -> str:
            if completed <= 0 or completed >= total:
                with _INIT_STATE_LOCK:
                    _INIT_STATE["eta_sec"] = None
                return ""
            elapsed = time.monotonic() - start_ts
            eta = int((elapsed / completed) * (total - completed))
            with _INIT_STATE_LOCK:
                _INIT_STATE["eta_sec"] = eta
            return f"（预计剩余 {eta}s）"

        def _on_started(key: str, name: str) -> None:
            with lock:
                cur_done = done_count
            with _INIT_STATE_LOCK:
                _INIT_STATE["step_states"][key] = {"status": "running", "progress": 0, "detail": "正在执行..."}
            report(cur_done, total, f"正在执行：{name}{_update_eta(cur_done)}")
            _emit_init_snapshot(force=True)

        def _on_progress(_key: str, pct: int, msg: str) -> None:
            with lock:
                cur_done = done_count
            with _INIT_STATE_LOCK:
                _INIT_STATE["step_states"][_key] = {
                    "status": "running",
                    "progress": max(0, min(100, int(pct))),
                    "detail": str(msg or ""),
                }
            step_label = init_service.STEP_MAP.get(_key)
            prefix = step_label.name if step_label else _key
            report(cur_done, total, f"{prefix} {pct}% {msg}{_update_eta(cur_done)}".strip())
            _emit_init_snapshot(force=False)

        def _on_completed(key: str, ok: bool, msg: str) -> None:
            nonlocal done_count
            with lock:
                done_count += 1
                cur_done = done_count
                results[key] = {"ok": bool(ok), "message": str(msg)}
            with _INIT_STATE_LOCK:
                _INIT_STATE["step_states"][key] = {
                    "status": "completed" if ok else "failed",
                    "progress": 100 if ok else 0,
                    "detail": str(msg or ("完成" if ok else "失败")),
                }
            step_label = init_service.STEP_MAP.get(key)
            prefix = step_label.name if step_label else key
            state_txt = "完成" if ok else f"失败：{msg}"
            report(cur_done, total, f"{prefix} {state_txt}{_update_eta(cur_done)}")
            _emit_init_snapshot(force=True)

        svc.step_started.connect(_on_started)
        svc.step_progress.connect(_on_progress)
        svc.step_completed.connect(_on_completed)

        stop_watch = threading.Event()

        def _watch_cancel() -> None:
            while not stop_watch.wait(0.25):
                if token.cancelled:
                    svc.cancel()
                    return

        watcher = threading.Thread(target=_watch_cancel, daemon=True, name="init-cancel-watch")
        watcher.start()
        try:
            svc.start(targets)
        finally:
            for sig, slot in (
                (svc.step_started, _on_started),
                (svc.step_progress, _on_progress),
                (svc.step_completed, _on_completed),
            ):
                try:
                    sig.disconnect(slot)
                except Exception:
                    log.debug("断开初始化信号失败", exc_info=True)
            stop_watch.set()
            watcher.join(timeout=1.0)
            with _INIT_STATE_LOCK:
                _INIT_STATE["running"] = False
                _INIT_STATE["eta_sec"] = None
            _emit_init_snapshot(force=True)

        if "price_baseline" in targets and results.get("price_baseline", {}).get("ok"):
            _invalidate_scoring_caches()
            get_event_bus().publish(EVENT_PRICES_UPDATED, {"domain": "init"})
            publish_event("price_freshness", get_price_freshness())

        all_ok = all(r.get("ok") for r in results.values()) and not token.cancelled
        return {
            "ok": all_ok,
            "targets": targets,
            "results": results,
            "errors": svc.get_errors(),
            "summary": "初始化完成" if all_ok else "部分步骤未完成",
        }

    job = get_job_manager().submit("init", "数据初始化向导", _run, dedup_key="init_wizard")
    with _INIT_STATE_LOCK:
        _INIT_STATE["job_id"] = job.id
        _INIT_STATE["running"] = True
        if _INIT_STATE["started_at"] is None:
            _INIT_STATE["started_at"] = time.monotonic()
    return job.to_dict()
