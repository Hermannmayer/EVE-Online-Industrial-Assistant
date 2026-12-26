"""系统状态、启动自检、初始化向导、设置、同步中心、备份、角色、机库与通用搜索路由。"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from api.events import publish_event
from api.jobs import get_job_manager
from api.scheduler import get_price_freshness
from core.char_settings_common import (
    ALL_SKILLS,
    SKILL_CATEGORIES,
    calc_broker_fee,
    calc_max_orders,
    calc_relist_discount,
    calc_sales_tax,
    merge_esi_skill_levels,
    union_skill_levels,
)
from core.char_settings_common import (
    TRADE_HUBS as CHAR_TRADE_HUBS,
)
from core.container import get_container
from core.logger import log
from core.paths import BP_DB_PATH, MKT_DB_PATH, REF_DB_PATH, USR_DB_PATH
from services.esi import char_config_resolver, data_sync_service, esi_oauth_service
from services.esi.implant_loader import load_implants
from services.industry.hangar_industry_config import (
    FACILITY_TYPE_LABELS,
    STRUCTURE_BASE,
    get_rig_catalog,
    parse_rigs,
    resolve_hangar_industry_config,
    validate_rig_set,
)
from services.infra import db_backup, init_check, init_service, user_settings
from services.infra.database_manager import get_db
from services.infra.event_bus import (
    EVENT_CHAR_CONFIG_CHANGED,
    EVENT_HANGAR_CONFIG_CHANGED,
    EVENT_PRICES_UPDATED,
    get_event_bus,
)
from services.storage import history_parquet_store, inventory_manager

router = APIRouter()

_RHINE_DEFAULTS: dict[str, Any] = {
    "accent": "orange",
    "bg_mode": "horizon",
    "transition": "iris",
    "logo_style": "cell",
    "splash_enabled": True,
    "toast_enabled": True,
}

_TRADE_HUBS = [
    {"name": "Jita", "label": "吉他 (Jita)", "region_id": 10000002},
    {"name": "Amarr", "label": "艾玛 (Amarr)", "region_id": 10000043},
    {"name": "Dodixie", "label": "多迪谢 (Dodixie)", "region_id": 10000032},
    {"name": "Rens", "label": "伦斯 (Rens)", "region_id": 10000030},
    {"name": "Hek", "label": "赫克 (Hek)", "region_id": 10000042},
]

_IMPLANT_SLOT_TITLES: dict[str, str] = {
    "A": "插槽 A — 生产与研究",
    "B": "插槽 B — 精炼与采矿",
    "C": "插槽 C — 通用",
}

_DEFAULT_HANGAR_KEY_MAP = {
    "research": "default_research_hangar_id",
    "mat": "default_mat_hangar_id",
    "output": "default_deposit_hangar_id",
    "trade": "default_trade_hangar_id",
}

_REFINING_BASE_SKILLS = frozenset({"提炼学概论", "提炼效率理论"})


def _size_mb(path_str: str) -> float:
    p = Path(path_str)
    if not p.exists():
        return 0.0
    return round(p.stat().st_size / (1024 * 1024), 2)


def _format_sync_domain(item: dict[str, Any]) -> dict[str, Any]:
    age_text = item.get("ageText")
    is_fresh = bool(item.get("isFresh", False))
    return {
        "domain": item.get("key", ""),
        "key": item.get("key", ""),
        "label": item.get("label", ""),
        "source": item.get("source", ""),
        "ageText": age_text,
        "last_updated": age_text,
        "isFresh": is_fresh,
        "stale": not is_fresh,
        "status": item.get("status", ""),
        "summary": item.get("summary", ""),
    }


def _remove_temp_file(path_str: str) -> None:
    try:
        Path(path_str).unlink(missing_ok=True)
    except OSError:
        log.debug("清理临时导出备份文件失败: %s", path_str, exc_info=True)


def _invalidate_scoring_caches() -> None:
    try:
        from services.market.scoring_service import invalidate_cache

        invalidate_cache()
        get_container().scoring_service().invalidate_cache()
    except Exception:
        log.warning("价格更新后清理 scoring_service 缓存失败", exc_info=True)


def _probe_esi_status(timeout_s: float = 3.0) -> tuple[bool, str]:
    req = urllib.request.Request(
        "https://esi.evetech.net/status/",
        headers={"User-Agent": "EVE-Industrial-Assistant/init-probe"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            if resp.status == 200:
                return True, "ESI 连接正常"
            return False, f"ESI 返回 HTTP {resp.status}"
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        log.debug("ESI 连通探测失败", exc_info=True)
        return False, f"ESI 不可达：{exc}"


def _format_init_step_detail(step_key: str, done: bool) -> str:
    if done:
        return "已就绪"
    hints = {
        "schema": "待建表或迁移",
        "items": "物品表或市场树未就绪",
        "price_baseline": "market_prices 为空",
        "blueprints": "蓝图数据未就绪",
        "implants": "植入体 dogma 数据未就绪",
        "icons": "图标缓存未达 80%",
        "industry": "工业系统成本指数未就绪",
        "rigs": "结构改装件数据未就绪",
        "sde_core": "SDE 星系/空间站/精炼数据未就绪",
        "sde_data": "SDE 分类或蓝图名未就绪",
    }
    return hints.get(step_key, "待初始化")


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
_ESI_PROBE_CACHE: dict[str, Any] = {"ts": 0.0, "ok": False, "detail": "未探测"}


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


@router.get("/status")
def get_system_status() -> dict[str, Any]:
    """返回各数据库存在性、Parquet 状态、价格时效、角色列表与贸易中心常量。"""
    dbs = {
        "ref": {"exists": Path(REF_DB_PATH).exists(), "size_mb": _size_mb(REF_DB_PATH)},
        "mkt": {"exists": Path(MKT_DB_PATH).exists(), "size_mb": _size_mb(MKT_DB_PATH)},
        "user": {"exists": Path(USR_DB_PATH).exists(), "size_mb": _size_mb(USR_DB_PATH)},
        "bp": {"exists": Path(BP_DB_PATH).exists(), "size_mb": _size_mb(BP_DB_PATH)},
    }
    pq_ready = history_parquet_store.has_parquet_history()
    return {
        "databases": dbs,
        "parquet": {
            "ready": pq_ready,
            "path": str(history_parquet_store.default_parquet_dir()),
            "latest_date": history_parquet_store.query_latest_history_date() if pq_ready else None,
        },
        "price_freshness": get_price_freshness(),
        "characters": char_config_resolver.get_character_list(),
        "trade_hubs": _TRADE_HUBS,
        "sync_domains": [_format_sync_domain(item) for item in data_sync_service.get_sync_status()],
    }


@router.get("/settings")
def get_settings() -> dict[str, Any]:
    """读取用户设置字典（补齐莱茵视觉默认值，不回传明文 API Key）。"""
    data = dict(user_settings.load_settings())
    rhine = dict(_RHINE_DEFAULTS)
    if isinstance(data.get("rhine"), dict):
        rhine.update(data["rhine"])
    data["rhine"] = rhine
    data.setdefault("theme", "rhine-lab-dark")
    data.setdefault("font_size", 13)
    data.setdefault("auto_update_enabled", True)
    data.setdefault("update_interval", 30)
    data.setdefault("update_regions", ["Jita"])
    data.setdefault("backup_enabled", True)
    raw_keep = data.get("backup_keep")
    try:
        keep_val = int(raw_keep) if raw_keep is not None else user_settings.BACKUP_KEEP_DEFAULT
    except (TypeError, ValueError):
        keep_val = user_settings.BACKUP_KEEP_DEFAULT
    data["backup_keep"] = (
        keep_val if keep_val in user_settings.BACKUP_KEEP_ALLOWED else user_settings.BACKUP_KEEP_DEFAULT
    )
    return data


@router.patch("/settings")
def patch_settings(payload: dict[str, Any]) -> dict[str, Any]:
    """合并更新用户设置并向所有窗口广播 theme/settings 变更。"""
    current = dict(user_settings.load_settings())
    if "rhine" in payload and isinstance(payload["rhine"], dict):
        merged_rhine = dict(current.get("rhine") or _RHINE_DEFAULTS)
        merged_rhine.update(payload["rhine"])
        payload = {**payload, "rhine": merged_rhine}
    if "ui_layout" in payload and isinstance(payload["ui_layout"], dict):
        merged_layout = dict(current.get("ui_layout") or {})
        merged_layout.update(payload["ui_layout"])
        payload = {**payload, "ui_layout": merged_layout}
    if "backup_keep" in payload:
        try:
            keep_val = int(payload["backup_keep"])
        except (TypeError, ValueError):
            keep_val = user_settings.BACKUP_KEEP_DEFAULT
        payload = {
            **payload,
            "backup_keep": keep_val
            if keep_val in user_settings.BACKUP_KEEP_ALLOWED
            else user_settings.BACKUP_KEEP_DEFAULT,
        }
    user_settings.save_settings(payload)
    updated: dict[str, Any] = get_settings()
    publish_event("settings_changed", {"keys": list(payload.keys())})
    return updated


@router.put("/ui-layout/{key:path}")
def set_ui_layout(key: str, payload: dict[str, Any]) -> dict[str, Any]:
    """持久化表格列宽、分栏比例、侧栏折叠等 UI 布局状态。"""
    current = dict(user_settings.load_settings())
    layout = dict(current.get("ui_layout") or {})
    layout[key] = payload.get("value")
    user_settings.save_settings({"ui_layout": layout})
    return {"ok": True, "key": key, "value": layout[key]}


@router.get("/price-freshness")
def price_freshness() -> dict[str, Any]:
    """返回当前市场价格缓存时效与颜色状态。"""
    return get_price_freshness()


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
        report(0, 1, f"正在同步数据域: {domain}")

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
                f"{k}: {v.get('error') or v.get('summary') or '同步失败'}"
                for k, v in outcomes.items()
                if isinstance(v, dict) and v.get("status") == "error"
            ]
            if err_items:
                raise RuntimeError("；".join(err_items))

        prices_outcome = outcomes.get("prices") if isinstance(outcomes, dict) else None
        prices_ok = isinstance(prices_outcome, dict) and prices_outcome.get("status") == "ok"
        if prices_ok:
            _invalidate_scoring_caches()
            get_event_bus().publish(EVENT_PRICES_UPDATED, {"domain": domain, "force": force})
            publish_event("price_freshness", get_price_freshness())
        report(1, 1, f"数据同步完成: {domain}")
        return {"ok": True, "domain": domain, "result": res}

    job = get_job_manager().submit("data_sync", f"同步数据: {domain}", _run, dedup_key=dedup_key)
    return job.to_dict()


@router.get("/jobs")
def list_jobs(limit: int = 30) -> list[dict[str, Any]]:
    """列出最近后台任务状态。"""
    return get_job_manager().list_recent(limit=limit)


@router.get("/jobs/{job_id}")
def get_job(job_id: str) -> dict[str, Any]:
    """查询单个后台任务状态。"""
    job = get_job_manager().get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"未找到任务: {job_id}")
    return job


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str) -> dict[str, Any]:
    """请求取消指定运行中的后台任务。"""
    ok = get_job_manager().cancel(job_id)
    if not ok:
        raise HTTPException(status_code=404, detail=f"未找到任务: {job_id}")
    return {"ok": True, "id": job_id}


@router.get("/backups")
def list_backups() -> dict[str, Any]:
    """列出 user.db 历史备份文件与备份目录。"""
    bdir = str(db_backup.backup_dir())
    items: list[dict[str, Any]] = []
    for raw_path in db_backup.list_backups():
        p = Path(raw_path)
        try:
            st = p.stat()
            items.append(
                {
                    "filename": p.name,
                    "path": str(p),
                    "mtime": st.st_mtime,
                    "size": st.st_size,
                }
            )
        except OSError:
            log.debug("读取备份文件元数据失败: %s", raw_path, exc_info=True)
    return {"backup_dir": bdir, "items": items}


@router.post("/backups/create")
def create_backup() -> dict[str, Any]:
    """立即执行一次 user.db 备份。"""
    keep = user_settings.get_backup_keep()
    path = db_backup.backup_user_db(keep=keep)
    if not path:
        raise HTTPException(status_code=500, detail="创建 user.db 备份失败")
    return {"ok": True, "path": str(path), "keep": keep}


@router.post("/backups/restore")
def restore_backup(payload: dict[str, Any]) -> dict[str, Any]:
    """还原指定的备份文件到 user.db。"""
    target = str(payload.get("path") or "").strip()
    if not target:
        raise HTTPException(status_code=400, detail="缺少备份文件路径")
    db_backup.restore_user_db(target)
    return {"ok": True, "restored": target}


@router.get("/backups/export")
def export_backup() -> FileResponse:
    """导出剥离 esi_tokens 后的干净 user.db 副本并在下载完成后清理临时文件。"""
    if not Path(USR_DB_PATH).exists():
        raise HTTPException(status_code=404, detail="user.db 不存在")
    fd, temp_path = tempfile.mkstemp(prefix="user-export-", suffix=".db")
    os.close(fd)
    exported = db_backup.export_user_db(temp_path)
    if not exported:
        _remove_temp_file(temp_path)
        raise HTTPException(status_code=500, detail="导出 user.db 失败")
    return FileResponse(
        path=exported,
        filename="user.db",
        media_type="application/octet-stream",
        background=BackgroundTask(_remove_temp_file, exported),
    )


@router.post("/backups/open-dir")
def open_backup_dir() -> dict[str, Any]:
    """在系统文件管理器中打开备份目录。"""
    target = Path(db_backup.backup_dir())
    target.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        os.startfile(str(target))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(target)])
    else:
        subprocess.Popen(["xdg-open", str(target)])
    return {"ok": True, "path": str(target)}


@router.get("/characters/schema")
def get_characters_schema() -> dict[str, Any]:
    """导出人物设置完整 Schema：技能分类、中文技能名、25 矿石专精、A/B/C 增效体目录与 4 大交易中心。"""
    categories = [
        {"name": cat_name, "icon": icon_key, "skills": list(skills)} for cat_name, icon_key, skills in SKILL_CATEGORIES
    ]
    all_skills = list(dict.fromkeys(s for _c, _i, skills in SKILL_CATEGORIES for s in skills))
    ore_specs: list[str] = []
    for cat_name, _icon_key, skills in SKILL_CATEGORIES:
        if cat_name == "精炼":
            ore_specs = [s for s in skills if s not in _REFINING_BASE_SKILLS]
            break

    implants = load_implants()
    slots: list[dict[str, Any]] = []
    for slot_key in ("A", "B", "C"):
        slot_items = [
            {
                "type_id": int(imp["type_id"]),
                "zh_name": str(imp["zh_name"]),
                "en_name": str(imp["en_name"]),
                "bonus_desc": str(imp.get("bonus_desc") or ""),
                "slot": str(imp.get("slot") or "C"),
            }
            for imp in implants
            if str(imp.get("slot") or "C") == slot_key
        ]
        slots.append(
            {
                "key": slot_key,
                "title": _IMPLANT_SLOT_TITLES[slot_key],
                "items": slot_items,
            }
        )

    hubs = [
        {
            "key": hub_key,
            "name": hub_name,
            "faction": faction_name,
            "corp": corp_name,
        }
        for hub_key, hub_name, faction_name, corp_name in CHAR_TRADE_HUBS
    ]
    return {
        "skill_categories": categories,
        "all_skills": all_skills,
        "ore_specializations": ore_specs,
        "implant_slots": slots,
        "trade_hubs": hubs,
    }


@router.post("/characters/calc-market")
def calc_character_market(payload: dict[str, Any]) -> dict[str, Any]:
    """根据传入技能字典与各中心声望，复用 core.char_settings_common 实时计算交易费率。"""
    raw_skills = payload.get("skills")
    skills: dict[str, int] = raw_skills if isinstance(raw_skills, dict) else {}
    raw_standings = payload.get("standings")
    standings: dict[str, Any] = raw_standings if isinstance(raw_standings, dict) else {}

    sales_tax = calc_sales_tax(skills)
    relist_discount = calc_relist_discount(skills)
    max_orders = calc_max_orders(skills)
    hub_results: list[dict[str, Any]] = []
    for hub_key, hub_name, faction_name, corp_name in CHAR_TRADE_HUBS:
        raw_entry = standings.get(hub_key)
        entry: dict[str, Any] = raw_entry if isinstance(raw_entry, dict) else {}
        faction_s = float(entry.get("faction_standing", 5.0))
        corp_s = float(entry.get("corp_standing", 5.0))
        broker_fee = calc_broker_fee(skills, faction_s, corp_s)
        hub_results.append(
            {
                "key": hub_key,
                "name": hub_name,
                "faction": faction_name,
                "corp": corp_name,
                "faction_standing": faction_s,
                "corp_standing": corp_s,
                "broker_fee": broker_fee,
                "sales_tax": sales_tax,
                "relist_discount": relist_discount,
                "max_orders": max_orders,
            }
        )
    return {
        "sales_tax": sales_tax,
        "relist_discount": relist_discount,
        "max_orders": max_orders,
        "hubs": hub_results,
    }


@router.get("/characters")
def get_characters() -> dict[str, Any]:
    """返回全部角色配置字典与角色名称列表。"""
    return {
        "names": char_config_resolver.get_character_list(),
        "data": char_config_resolver.load_all_data(),
    }


@router.put("/characters")
def save_characters(payload: dict[str, Any]) -> dict[str, Any]:
    """保存全量角色配置（禁止删空最后一个角色，完整保留中文技能字典/增效体/市场声望）。"""
    data = payload.get("data")
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="data 必须为角色配置对象")
    characters = data.get("characters")
    if isinstance(characters, dict) and len(characters) == 0:
        raise HTTPException(status_code=400, detail="至少需要保留 1 个角色")
    if characters is not None and not isinstance(characters, dict):
        raise HTTPException(status_code=400, detail="data.characters 必须为对象")
    char_config_resolver.save_all_data(data)
    get_event_bus().publish(EVENT_CHAR_CONFIG_CHANGED, {"source": "api"})
    return {"ok": True, "names": char_config_resolver.get_character_list()}


def _new_character_dict() -> dict[str, Any]:
    default_market = {hub_key: {"faction_standing": 5.0, "corp_standing": 5.0} for hub_key, *_ in CHAR_TRADE_HUBS}
    return {
        "skills": {},
        "implants": [None, None, None],
        "market": {k: dict(v) for k, v in default_market.items()},
    }


def _implants_to_three_slots(type_ids: list[int]) -> tuple[list[int | None], list[int]]:
    catalog = {int(imp["type_id"]): str(imp["slot"]) for imp in load_implants()}
    by_slot: dict[str, int] = {}
    unknown: list[int] = []
    for tid in type_ids:
        slot = catalog.get(int(tid))
        if slot is None:
            unknown.append(int(tid))
        else:
            by_slot.setdefault(slot, int(tid))
    return [by_slot.get(key) for key in ("A", "B", "C")], unknown


@router.post("/characters/esi-import")
def import_character_from_esi(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """从 ESI OAuth 导入或刷新单个角色的技能与三槽增效体并持久化。"""
    body = payload if isinstance(payload, dict) else {}
    target_name = str(body.get("character_name") or "").strip() or None
    force_browser = bool(body.get("force_browser", False))

    try:
        esi_payload = esi_oauth_service.import_character_esi_payload(
            character_name=target_name,
            force_browser=force_browser,
        )
    except Exception as exc:
        log.warning("ESI 角色导入失败 target=%s force_browser=%s: %s", target_name, force_browser, exc)
        raise HTTPException(status_code=502, detail=str(exc) or "从 ESI 导入失败") from exc

    char_name = str(esi_payload.get("character_name") or "").strip()
    if not char_name:
        raise HTTPException(status_code=502, detail="ESI 未返回有效角色名称")

    esi_skills = {str(k): int(v or 0) for k, v in dict(esi_payload.get("skills") or {}).items()}
    all_data = dict(char_config_resolver.load_all_data() or {})
    characters = dict(all_data.get("characters") or {})

    if char_name in characters and isinstance(characters[char_name], dict):
        entry = dict(characters[char_name])
        old_skills = dict(entry.get("skills") or {})
        merged = merge_esi_skill_levels(old_skills, esi_skills, ALL_SKILLS)
        entry["skills"] = merged
        matched = sum(1 for name in merged if name in esi_skills)
        note = f"已更新「{char_name}」：{matched}/{len(merged)} 个技能拿到等级"
    else:
        entry = _new_character_dict()
        skills_map = union_skill_levels(characters, esi_skills, ALL_SKILLS)
        entry["skills"] = skills_map
        matched = sum(1 for name in skills_map if name in esi_skills)
        note = f"已添加角色「{char_name}」：{matched}/{len(skills_map)} 个技能拿到等级"

    raw_implants = [int(t) for t in (esi_payload.get("implants") or [])]
    slots, unknown = _implants_to_three_slots(raw_implants)
    if any(slot is not None for slot in slots):
        entry["implants"] = slots
    note += f"；{sum(1 for slot in slots if slot is not None)} 个增效体"
    if unknown:
        note += f"（{len(unknown)} 个不属于本应用可选的工业增效体，已忽略）"

    characters[char_name] = entry
    all_data["characters"] = characters
    all_data["current"] = char_name
    char_config_resolver.save_all_data(all_data)
    get_event_bus().publish(EVENT_CHAR_CONFIG_CHANGED, {"source": "esi", "character_name": char_name})

    return {
        "ok": True,
        "character_name": char_name,
        "note": note,
        "current": char_name,
        "names": list(characters.keys()),
        "data": all_data,
    }


@router.get("/hangars/rig-catalog")
def get_hangar_rig_catalog(facility_type: str = "raitaru") -> dict[str, Any]:
    """返回设施本体加成说明及指定设施类型可装配的结构改装件分类目录。"""
    ft = (facility_type or "npc").strip()
    if ft not in STRUCTURE_BASE:
        raise HTTPException(status_code=400, detail=f"未知设施类型: {ft}")
    facilities = [
        {
            "key": k,
            "label": FACILITY_TYPE_LABELS.get(k, k),
            "mat": float(v["mat"]),
            "cost": float(v["cost"]),
            "time": float(v["time"]),
            "reaction_time": float(v.get("reaction_time", v["time"])),
            "rig_size": v["rig_size"],
        }
        for k, v in STRUCTURE_BASE.items()
    ]
    items = get_rig_catalog(ft)
    grouped: dict[str, dict[str, Any]] = {}
    for item in items:
        cat_key = str(item["category_key"])
        bucket = grouped.setdefault(
            cat_key,
            {
                "category_key": cat_key,
                "category_label": str(item["category_label"]),
                "items": [],
            },
        )
        bucket["items"].append(item)
    return {
        "facility_type": ft,
        "rig_size": STRUCTURE_BASE[ft]["rig_size"],
        "facilities": facilities,
        "categories": list(grouped.values()),
        "items": items,
    }


@router.get("/hangars")
def list_hangars() -> dict[str, Any]:
    """返回全部机库列表（附带 `system_name`）及四类默认机库 ID。"""
    from services.infra.name_resolver import resolve_system_display_names_batch

    raw_hangars = inventory_manager.get_hangars() if hasattr(inventory_manager, "get_hangars") else []
    sids = [int(h["solar_system_id"]) for h in raw_hangars if h.get("solar_system_id")]
    sys_names = resolve_system_display_names_batch(sids) if sids else {}
    hangars: list[dict[str, Any]] = []
    for h in raw_hangars:
        item = dict(h)
        sid = item.get("solar_system_id")
        item["system_name"] = sys_names.get(int(sid), "") if sid else ""
        hangars.append(item)
    settings = user_settings.load_settings()
    defaults = {
        "research": settings.get("default_research_hangar_id"),
        "mat": settings.get("default_mat_hangar_id"),
        "output": settings.get("default_deposit_hangar_id"),
        "trade": settings.get("default_trade_hangar_id"),
    }
    return {"hangars": hangars, "defaults": defaults}


@router.post("/hangars")
def create_hangar(payload: dict[str, Any]) -> dict[str, Any]:
    """新增机库（可选持久化 facility_tax / facility_type / rigs）并发布机库变更事件。"""
    name = str(payload.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="机库名称不能为空")
    hangar_id = inventory_manager.create_hangar(
        name,
        solar_system_id=payload.get("system_id") if "system_id" in payload else payload.get("solar_system_id"),
    )
    if hangar_id <= 0:
        raise HTTPException(status_code=400, detail="创建机库失败（名称可能已存在）")
    has_config = any(k in payload for k in ("facility_tax", "facility_type", "rigs"))
    if has_config:
        raw_tax = payload.get("facility_tax")
        tax_val: float | None = None
        if raw_tax is not None and raw_tax != "":
            try:
                tax_val = float(raw_tax)
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=400, detail="facility_tax 必须为数值") from exc
        facility_type = str(payload["facility_type"]).strip() if payload.get("facility_type") else "npc"
        raw_rigs = payload.get("rigs")
        rigs = [int(r) for r in raw_rigs] if isinstance(raw_rigs, list) else []
        problems = validate_rig_set(rigs, facility_type)
        if problems:
            raise HTTPException(status_code=400, detail="；".join(problems))
        inventory_manager.update_hangar_config(hangar_id, facility_type, tax_val, rigs)
    get_event_bus().publish(EVENT_HANGAR_CONFIG_CHANGED, {"hangar_id": hangar_id})
    return {"ok": True, "id": hangar_id}


@router.patch("/hangars/{hangar_id}")
def update_hangar(hangar_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    """修改机库名称、星系、设施类型、设施税及改装件（经 validate_rig_set 校验）并返回加成汇总。"""
    hangars = inventory_manager.get_hangars()
    current = next((h for h in hangars if int(h["id"]) == hangar_id), None)
    if current is None:
        raise HTTPException(status_code=404, detail=f"机库不存在: {hangar_id}")

    if "name" in payload:
        new_name = str(payload.get("name") or "").strip()
        if not new_name:
            raise HTTPException(status_code=400, detail="机库名称不能为空")
        try:
            inventory_manager.rename_hangar(hangar_id, new_name)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"重命名失败（名称可能已存在）: {exc}") from exc

    next_system_id = current.get("solar_system_id")
    if "solar_system_id" in payload or "system_id" in payload:
        raw_sys = payload["solar_system_id"] if "solar_system_id" in payload else payload["system_id"]
        if raw_sys is None or raw_sys == "":
            next_system_id = None
        else:
            try:
                next_system_id = int(raw_sys)
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=400, detail="solar_system_id 必须为整数或 null") from exc
        inventory_manager.update_hangar_system(hangar_id, next_system_id)

    next_ft = str(current.get("facility_type") or "npc")
    if "facility_type" in payload:
        raw_ft = payload.get("facility_type")
        next_ft = str(raw_ft).strip() if raw_ft else "npc"
        if next_ft not in STRUCTURE_BASE:
            raise HTTPException(status_code=400, detail=f"未知设施类型: {next_ft}")

    next_tax = current.get("facility_tax")
    if "facility_tax" in payload:
        raw_tax = payload.get("facility_tax")
        if raw_tax is None or raw_tax == "":
            next_tax = None
        else:
            try:
                next_tax = float(raw_tax)
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=400, detail="facility_tax 必须为数值或 null") from exc

    next_rigs = parse_rigs(current.get("rigs"))
    if "rigs" in payload:
        raw_rigs = payload.get("rigs")
        if raw_rigs is None:
            next_rigs = []
        elif isinstance(raw_rigs, list):
            try:
                next_rigs = [int(r) for r in raw_rigs]
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=400, detail="rigs 必须为整数数组") from exc
        else:
            raise HTTPException(status_code=400, detail="rigs 必须为整数数组")

    if any(k in payload for k in ("facility_type", "facility_tax", "rigs")):
        problems = validate_rig_set(next_rigs, next_ft)
        if problems:
            raise HTTPException(status_code=400, detail="；".join(problems))
        inventory_manager.update_hangar_config(hangar_id, next_ft, next_tax, next_rigs)

    updated = next((h for h in inventory_manager.get_hangars() if int(h["id"]) == hangar_id), None)
    resolved = resolve_hangar_industry_config(hangar_id, system_id=next_system_id)
    get_event_bus().publish(EVENT_HANGAR_CONFIG_CHANGED, {"hangar_id": hangar_id})
    return {
        "ok": True,
        "id": hangar_id,
        "hangar": updated,
        "bonuses": resolved,
    }


@router.get("/hangars/{hangar_id}/references")
def get_hangar_references(hangar_id: int) -> dict[str, Any]:
    """查询指定机库被哪些默认配置、生产计划、库存与蓝图引用。"""
    hangars = inventory_manager.get_hangars()
    if not any(int(h["id"]) == hangar_id for h in hangars):
        raise HTTPException(status_code=404, detail=f"机库不存在: {hangar_id}")

    refs = inventory_manager.hangar_references(hangar_id)
    settings = user_settings.load_settings()
    default_keys = [
        alias
        for alias, setting_key in _DEFAULT_HANGAR_KEY_MAP.items()
        if settings.get(setting_key) is not None and int(settings[setting_key]) == hangar_id
    ]
    with get_db().connect("user") as conn:
        mat_plans = int(
            conn.execute("SELECT COUNT(*) FROM production_plans WHERE mat_hangar_id = ?", (hangar_id,)).fetchone()[0]
        )
        dep_plans = int(
            conn.execute("SELECT COUNT(*) FROM production_plans WHERE deposit_hangar_id = ?", (hangar_id,)).fetchone()[
                0
            ]
        )
        inv_count = int(
            conn.execute("SELECT COUNT(*) FROM inventory_items WHERE hangar_id = ?", (hangar_id,)).fetchone()[0]
        )
        bp_count = int(
            conn.execute("SELECT COUNT(*) FROM user_blueprints WHERE hangar_id = ?", (hangar_id,)).fetchone()[0]
        )
    return {
        "ok": True,
        "hangar_id": hangar_id,
        "references": refs,
        "detail": {
            "default_keys": default_keys,
            "mat_plan_count": mat_plans,
            "deposit_plan_count": dep_plans,
            "inventory_count": inv_count,
            "blueprint_count": bp_count,
        },
    }


@router.delete("/hangars/{hangar_id}")
def delete_hangar(hangar_id: int, repoint_to: int | None = None) -> dict[str, Any]:
    """删除指定机库；传 repoint_to 时先将引用改指到目标机库再删除并发布变更事件。"""
    if repoint_to is not None:
        if repoint_to == hangar_id:
            raise HTTPException(status_code=400, detail="repoint_to 不能指向待删除机库自身")
        hangars = inventory_manager.get_hangars()
        if not any(int(h["id"]) == repoint_to for h in hangars):
            raise HTTPException(status_code=400, detail=f"目标机库不存在: {repoint_to}")
    inventory_manager.delete_hangar(hangar_id, repoint_to=repoint_to)
    get_event_bus().publish(
        EVENT_HANGAR_CONFIG_CHANGED, {"hangar_id": hangar_id, "deleted": True, "repoint_to": repoint_to}
    )
    return {"ok": True, "id": hangar_id, "repoint_to": repoint_to}


@router.put("/hangars/defaults")
def set_default_hangars(payload: dict[str, Any]) -> dict[str, Any]:
    """更新四类默认机库配置。"""
    for k, setting_key in _DEFAULT_HANGAR_KEY_MAP.items():
        if k in payload:
            val = payload[k]
            user_settings.set_default_hangar_id(setting_key, int(val) if val is not None else None)
    get_event_bus().publish(EVENT_HANGAR_CONFIG_CHANGED, {"defaults": True})
    return {"ok": True}


@router.get("/search/systems")
def search_systems(q: str = "", limit: int = 40) -> list[dict[str, Any]]:
    """模糊搜索 reference.db 星系表。"""
    kw = q.strip()
    if not kw:
        return [
            dict(r)
            for r in get_db().query_all(
                "ref",
                "SELECT solar_system_id, solar_system_name AS name, security FROM solar_system ORDER BY solar_system_name LIMIT ?",
                (min(limit, 100),),
            )
        ]
    like = f"%{kw}%"
    return [
        dict(r)
        for r in get_db().query_all(
            "ref",
            "SELECT solar_system_id, solar_system_name AS name, security FROM solar_system WHERE solar_system_name LIKE ? ORDER BY solar_system_name LIMIT ?",
            (like, min(limit, 100)),
        )
    ]


@router.get("/search/items")
def search_items(q: str = "", limit: int = 40) -> list[dict[str, Any]]:
    """模糊搜索 reference.db 物品表（中英文名或 type_id）。"""
    kw = q.strip()
    if not kw:
        return []
    if kw.isdigit():
        return [
            dict(r)
            for r in get_db().query_all(
                "ref",
                "SELECT type_id, zh_name, en_name FROM item WHERE type_id = ? LIMIT 1",
                (int(kw),),
            )
        ]
    like = f"%{kw}%"
    return [
        dict(r)
        for r in get_db().query_all(
            "ref",
            "SELECT type_id, zh_name, en_name FROM item WHERE zh_name LIKE ? OR en_name LIKE ? ORDER BY zh_name LIMIT ?",
            (like, like, min(limit, 100)),
        )
    ]
