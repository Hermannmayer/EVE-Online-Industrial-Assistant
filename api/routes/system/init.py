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
from core.paths import blueprint_db_path, market_db_path, reference_db_path, user_db_path
from services.infra import init_check, init_service, user_settings
from services.infra.event_bus import EVENT_PRICES_UPDATED, get_event_bus
from services.storage import history_parquet_store

from .._i18n_text import is_english
from .._i18n_text import text as t
from .common import (
    _ESI_PROBE_CACHE,
    _ESI_PROBE_LOCK,
    _format_init_step_detail,
    _invalidate_scoring_caches,
    _probe_esi_status,
    _size_mb,
)

router = APIRouter()

_INIT_STEP_NAMES_EN = {
    "schema": "Database schema",
    "items": "Item data",
    "price_baseline": "Price baseline",
    "industry": "Industry data",
    "implants": "Implant data",
    "rigs": "Structure rig data",
    "blueprints": "Blueprint data",
    "sde_core": "SDE extended data (systems/facilities)",
    "icons": "Item icons",
    "sde_data": "SDE extended data (categories)",
}


def _step_name(key: str, name: str) -> str:
    """初始化步骤显示名；en-US 用英文步骤名。"""
    return _INIT_STEP_NAMES_EN.get(key, name) if is_english() else name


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
    with _INIT_STATE_LOCK:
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
    with _ESI_PROBE_LOCK:
        if now - float(_ESI_PROBE_CACHE.get("ts", 0.0)) < 15.0:
            return bool(_ESI_PROBE_CACHE["ok"]), str(_ESI_PROBE_CACHE["detail"])
    ok, detail = _probe_esi_status(timeout_s)
    with _ESI_PROBE_LOCK:
        _ESI_PROBE_CACHE["ts"] = time.monotonic()
        _ESI_PROBE_CACHE["ok"] = bool(ok)
        _ESI_PROBE_CACHE["detail"] = str(detail)
    return bool(ok), str(detail)


@router.get("/startup-checks")
def get_startup_checks() -> dict[str, Any]:
    """执行启动自检：四库存在性、SDE 物品表、行情缓存、Parquet 历史引擎与用户配置。"""
    ref_path = reference_db_path()
    mkt_path = market_db_path()
    bp_path = blueprint_db_path()
    usr_path = user_db_path()
    ref_ok = Path(ref_path).exists()
    mkt_ok = Path(mkt_path).exists()
    bp_ok = Path(bp_path).exists()
    usr_ok = Path(usr_path).exists()
    item_count = init_check.check_items() if ref_ok else 0
    price_count = init_check.check_prices() if mkt_ok else 0
    pq_ready = history_parquet_store.has_parquet_history()
    cfg_ok = True
    cfg_detail = t("已加载", "Loaded")
    try:
        user_settings.load_settings()
    except Exception as exc:
        log.warning("启动自检读取用户配置失败", exc_info=True)
        cfg_ok = False
        cfg_detail = t(f"读取失败：{exc}", f"Failed to read: {exc}")

    steps = [
        {
            "key": "db_ref",
            "label": "reference.db",
            "name": "reference.db",
            "ok": ref_ok,
            "ready": ref_ok,
            "state": "ready" if ref_ok else "missing",
            "detail": f"{_size_mb(ref_path)} MB" if ref_ok else t("文件缺失", "File missing"),
        },
        {
            "key": "db_mkt",
            "label": "market.db",
            "name": "market.db",
            "ok": mkt_ok,
            "ready": mkt_ok,
            "state": "ready" if mkt_ok else "missing",
            "detail": f"{_size_mb(mkt_path)} MB" if mkt_ok else t("文件缺失", "File missing"),
        },
        {
            "key": "db_bp",
            "label": "blueprint.db",
            "name": "blueprint.db",
            "ok": bp_ok,
            "ready": bp_ok,
            "state": "ready" if bp_ok else "missing",
            "detail": f"{_size_mb(bp_path)} MB" if bp_ok else t("文件缺失", "File missing"),
        },
        {
            "key": "db_user",
            "label": "user.db",
            "name": "user.db",
            "ok": usr_ok,
            "ready": usr_ok,
            "state": "ready" if usr_ok else "missing",
            "detail": f"{_size_mb(usr_path)} MB" if usr_ok else t("文件缺失", "File missing"),
        },
        {
            "key": "sde_items",
            "label": t("SDE 物品表", "SDE item table"),
            "name": t("SDE 物品表", "SDE item table"),
            "ok": item_count > 0,
            "ready": item_count > 0,
            "state": "ready" if item_count > 0 else "missing",
            "detail": t(f"{item_count} 条记录", f"{item_count} records"),
        },
        {
            "key": "market_prices",
            "label": t("行情缓存", "Price cache"),
            "name": t("行情缓存", "Price cache"),
            "ok": price_count > 0,
            "ready": price_count > 0,
            "state": "ready" if price_count > 0 else "missing",
            "detail": t(f"{price_count} 条价格", f"{price_count} prices"),
        },
        {
            "key": "parquet",
            "label": t("Parquet 历史引擎", "Parquet history engine"),
            "name": t("Parquet 历史引擎", "Parquet history engine"),
            "ok": pq_ready,
            "ready": pq_ready,
            "state": "ready" if pq_ready else "missing",
            "detail": t("已就绪", "Ready") if pq_ready else t("未生成（可选）", "Not generated (optional)"),
        },
        {
            "key": "user_settings",
            "label": t("用户配置", "User settings"),
            "name": t("用户配置", "User settings"),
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
                "name": _step_name(step.key, step.name),
                "label": _step_name(step.key, step.name),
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
    esi_ok, esi_detail = _cached_probe_esi(3.0) if probe_esi else (False, t("已跳过探测", "Probe skipped"))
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
        with _ESI_PROBE_LOCK:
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
                    _INIT_STATE["step_states"][k] = {
                        **v,
                        "status": "cancelled",
                        "detail": t("已取消", "Cancelled"),
                    }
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
                    "detail": t("用户已跳过", "Skipped by user"),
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
            return {
                "ok": True,
                "action": "retry_failed",
                "targets": [],
                "summary": t("没有需要重试的步骤", "No steps to retry"),
            }
        selected_keys = failed_keys
    elif action == "retry" and single_step:
        if single_step not in valid_keys:
            raise HTTPException(
                status_code=400,
                detail=t(f"无效的初始化步骤 key: {single_step}", f"Invalid initialization step key: {single_step}"),
            )
        selected_keys = [single_step]
    elif isinstance(raw_keys, list) and raw_keys:
        selected_keys = [str(k).strip() for k in raw_keys if str(k).strip() in valid_keys]
        if not selected_keys:
            raise HTTPException(
                status_code=400,
                detail=t("没有有效的初始化步骤 key", "No valid initialization step keys"),
            )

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
            missing_non_icons = [
                s.key
                for s in init_service.STEPS
                if not status_map.get(s.key, False) and s.key not in skipped and s.key != "icons"
            ]
            if missing_non_icons:
                targets = missing_non_icons
                if not status_map.get("icons", False) and "icons" not in skipped:
                    with _INIT_STATE_LOCK:
                        _INIT_STATE["step_states"]["icons"] = {
                            "status": "skipped",
                            "progress": 0,
                            "detail": t("可选：支持按需补全，不阻塞进入", "Optional: can be fetched later"),
                        }
            elif not status_map.get("icons", False) and "icons" not in skipped:
                targets = ["icons"]
            else:
                targets = []

        if not targets:
            with _INIT_STATE_LOCK:
                _INIT_STATE["running"] = False
                _INIT_STATE["eta_sec"] = None
            report(1, 1, t("所有初始化步骤均已就绪", "All initialization steps are ready"))
            return {
                "ok": True,
                "targets": [],
                "results": {},
                "summary": t("所有步骤已就绪", "All steps ready"),
            }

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
                _INIT_STATE["step_states"][k] = {
                    "status": "pending",
                    "progress": 0,
                    "detail": t("等待执行", "Waiting to run"),
                }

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
            return t(f"（预计剩余 {eta}s）", f" (about {eta}s remaining)")

        def _on_started(key: str, name: str) -> None:
            with lock:
                cur_done = done_count
            with _INIT_STATE_LOCK:
                _INIT_STATE["step_states"][key] = {
                    "status": "running",
                    "progress": 0,
                    "detail": t("正在执行...", "Running..."),
                }
            report(
                cur_done,
                total,
                t(f"正在执行：{name}", f"Running: {name}") + _update_eta(cur_done),
            )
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
            prefix = _step_name(_key, step_label.name) if step_label else _key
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
            prefix = _step_name(key, step_label.name) if step_label else key
            state_txt = t("完成", "Done") if ok else t(f"失败：{msg}", f"Failed: {msg}")
            report(cur_done, total, f"{prefix} {state_txt}{_update_eta(cur_done)}")
            _emit_init_snapshot(force=True)

        svc.step_started.connect(_on_started)
        svc.step_progress.connect(_on_progress)
        svc.step_completed.connect(_on_completed)

        run_started_at = time.monotonic()
        with _INIT_STATE_LOCK:
            _INIT_STATE["started_at"] = run_started_at
        stop_watch = threading.Event()

        def _watch_cancel() -> None:
            while not stop_watch.wait(0.25):
                if token.cancelled:
                    svc.cancel()
                    return

        watcher = threading.Thread(target=_watch_cancel, daemon=True, name="init-cancel-watch")
        watcher.start()
        try:
            svc.start(targets, use_seed=not force)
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
                if _INIT_STATE.get("started_at") == run_started_at:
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
            "summary": t("初始化完成", "Initialization complete")
            if all_ok
            else t("部分步骤未完成", "Some steps incomplete"),
        }

    pre_started_at = time.monotonic()
    with _INIT_STATE_LOCK:
        _INIT_STATE["running"] = True
        if _INIT_STATE["started_at"] is None:
            _INIT_STATE["started_at"] = pre_started_at
    try:
        job = get_job_manager().submit(
            "init", t("数据初始化向导", "Data initialization wizard"), _run, dedup_key="init_wizard"
        )
    except Exception:
        with _INIT_STATE_LOCK:
            if _INIT_STATE.get("started_at") == pre_started_at:
                _INIT_STATE["running"] = False
                _INIT_STATE["started_at"] = None
        raise
    with _INIT_STATE_LOCK:
        _INIT_STATE["job_id"] = job.id
    return job.to_dict()
