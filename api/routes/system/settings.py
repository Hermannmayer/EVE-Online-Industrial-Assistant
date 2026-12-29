"""系统状态、设置与价格时效路由。"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException, Request

from api.events import publish_event
from api.scheduler import get_price_freshness
from core.paths import blueprint_db_path, market_db_path, reference_db_path, user_db_path
from services.esi import char_config_resolver, data_sync_service
from services.infra import user_settings
from services.storage import hangar_service, history_parquet_store

from .common import _RHINE_DEFAULTS, _format_sync_domain, _localized_trade_hubs, _size_mb

router = APIRouter()

_CLOSE_ACTION_ALLOWED: frozenset[str] = frozenset({"ask", "tray", "exit"})

_PATCHABLE_SETTINGS_KEYS: frozenset[str] = frozenset(
    {
        "theme",
        "rhine",
        "ui_layout",
        "font_size",
        "language",
        "auto_update_enabled",
        "update_interval",
        "update_regions",
        "backup_enabled",
        "backup_keep",
        "update_check_enabled",
        "update_manifest_url",
        "update_mirror_prefix",
        "appraisal_hotkey",
        "close_action",
        "price_settings",
        "mfg_score_params",
        "decompose_outsource_blacklist",
        *hangar_service._DEFAULT_HANGAR_SETTING_KEYS.keys(),
        "courier_avoid_systems",
        "courier_favorite_systems",
        "active_character_id",
        "active_char_name",
        "manual_decision_plan_ids",
    }
)


@router.get("/status")
def get_system_status() -> dict[str, Any]:
    """返回各数据库存在性、Parquet 状态、价格时效、角色列表与贸易中心常量。"""
    ref_path = reference_db_path()
    mkt_path = market_db_path()
    usr_path = user_db_path()
    bp_path = blueprint_db_path()
    dbs = {
        "ref": {"exists": Path(ref_path).exists(), "size_mb": _size_mb(ref_path)},
        "mkt": {"exists": Path(mkt_path).exists(), "size_mb": _size_mb(mkt_path)},
        "user": {"exists": Path(usr_path).exists(), "size_mb": _size_mb(usr_path)},
        "bp": {"exists": Path(bp_path).exists(), "size_mb": _size_mb(bp_path)},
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
        "trade_hubs": _localized_trade_hubs(),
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
    data.setdefault("update_check_enabled", True)
    data.setdefault("update_manifest_url", "")
    data.setdefault("update_mirror_prefix", "")
    data.setdefault("appraisal_hotkey", "CommandOrControl+Shift+E")
    raw_close_action = str(data.get("close_action") or "").strip()
    data["close_action"] = raw_close_action if raw_close_action in _CLOSE_ACTION_ALLOWED else "ask"
    data["language"] = user_settings.normalize_language_setting(data.get("language"))
    data["resolved_language"] = user_settings.normalize_language(data["language"])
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
    """合并更新用户设置（白名单过滤 + 锁内原子写）并广播 theme/settings 变更。"""
    filtered = {k: v for k, v in (payload or {}).items() if k in _PATCHABLE_SETTINGS_KEYS}
    applied_keys: list[str] = []

    def _mutate(current: dict[str, Any]) -> dict[str, Any]:
        patch = dict(filtered)
        if "rhine" in patch:
            if isinstance(patch["rhine"], dict):
                merged_rhine = dict(current.get("rhine") or _RHINE_DEFAULTS)
                merged_rhine.update(patch["rhine"])
                patch["rhine"] = merged_rhine
            else:
                patch.pop("rhine", None)
        if "ui_layout" in patch:
            if isinstance(patch["ui_layout"], dict):
                merged_layout = dict(current.get("ui_layout") or {})
                merged_layout.update(patch["ui_layout"])
                patch["ui_layout"] = merged_layout
            else:
                patch.pop("ui_layout", None)
        for _dict_key in ("price_settings", "mfg_score_params"):
            if _dict_key in patch:
                if isinstance(patch[_dict_key], dict):
                    patch[_dict_key] = _sanitize_finite_dict(patch[_dict_key])
                else:
                    patch.pop(_dict_key, None)
        if "backup_keep" in patch:
            raw_keep = patch["backup_keep"]
            try:
                keep_val = user_settings.BACKUP_KEEP_DEFAULT if isinstance(raw_keep, bool) else int(raw_keep)
            except (TypeError, ValueError, OverflowError):
                keep_val = user_settings.BACKUP_KEEP_DEFAULT
            patch["backup_keep"] = (
                keep_val if keep_val in user_settings.BACKUP_KEEP_ALLOWED else user_settings.BACKUP_KEEP_DEFAULT
            )
        if "language" in patch:
            lang = str(patch.get("language") or "").strip()
            if lang in user_settings.SUPPORTED_LANGUAGE_SETTINGS:
                patch["language"] = lang
            else:
                patch.pop("language", None)
        if "update_check_enabled" in patch:
            patch["update_check_enabled"] = bool(patch["update_check_enabled"])
        if "appraisal_hotkey" in patch:
            raw_hk = str(patch.get("appraisal_hotkey") or "").strip()
            if len(raw_hk) <= 64 and all(ch.isalnum() or ch in "+-_" for ch in raw_hk):
                patch["appraisal_hotkey"] = raw_hk
            else:
                patch.pop("appraisal_hotkey", None)
        if "close_action" in patch:
            raw_ca = str(patch.get("close_action") or "").strip()
            if raw_ca in _CLOSE_ACTION_ALLOWED:
                patch["close_action"] = raw_ca
            else:
                patch.pop("close_action", None)
        for _url_key in ("update_manifest_url", "update_mirror_prefix"):
            if _url_key in patch:
                _raw_url = str(patch.get(_url_key) or "").strip()
                if not _raw_url or urlparse(_raw_url).scheme in ("http", "https"):
                    patch[_url_key] = _raw_url
                else:
                    patch.pop(_url_key, None)
        applied_keys[:] = list(patch.keys())
        current.update(patch)
        return current

    if filtered:
        user_settings.update_settings(_mutate)
    updated: dict[str, Any] = get_settings()
    if applied_keys:
        publish_event("settings_changed", {"keys": applied_keys})
    return updated


_UI_LAYOUT_KEY_RE = re.compile(r"^[A-Za-z0-9._:/-]{1,120}$")
_UI_LAYOUT_MAX_BYTES = 16 * 1024


def _sanitize_finite_dict(data: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in data.items():
        if isinstance(v, float) and not math.isfinite(v):
            continue
        out[k] = v
    return out


@router.put("/ui-layout/{key:path}")
def set_ui_layout(key: str, payload: dict[str, Any]) -> dict[str, Any]:
    """原子持久化表格列宽、分栏比例、侧栏折叠等 UI 布局状态。"""
    if not _UI_LAYOUT_KEY_RE.match(key or ""):
        raise HTTPException(status_code=400, detail="Invalid ui_layout key")
    val = payload.get("value")
    try:
        serialized = json.dumps(val, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Invalid ui_layout value") from exc
    if len(serialized.encode("utf-8")) > _UI_LAYOUT_MAX_BYTES:
        raise HTTPException(status_code=400, detail="ui_layout value exceeds maximum size")

    def _mutate(current: dict[str, Any]) -> dict[str, Any]:
        layout = dict(current.get("ui_layout") or {})
        layout[key] = val
        current["ui_layout"] = layout
        return current

    user_settings.update_settings(_mutate)
    return {"ok": True, "key": key, "value": val}


@router.get("/price-freshness")
def price_freshness() -> dict[str, Any]:
    """返回当前市场价格缓存时效与颜色状态。"""
    return get_price_freshness()


_LOCAL_SHUTDOWN_HOSTS = frozenset({"127.0.0.1", "::1", "localhost", "testclient"})


@router.post("/shutdown")
def request_shutdown(request: Request) -> dict[str, Any]:
    """接收本地桌面壳的优雅退出通知并触发 uvicorn 收尾与 WAL checkpoint。"""
    client_host = request.client.host if request.client else ""
    if client_host and client_host not in _LOCAL_SHUTDOWN_HOSTS:
        raise HTTPException(status_code=403, detail="Shutdown endpoint is loopback-only")
    callback = getattr(request.app.state, "request_shutdown", None)
    if callable(callback):
        callback()
        return {"ok": True, "shutting_down": True}
    return {"ok": True, "shutting_down": False}
