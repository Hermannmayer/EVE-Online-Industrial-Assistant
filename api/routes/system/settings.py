"""系统状态、设置与价格时效路由。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter

from api.events import publish_event
from api.scheduler import get_price_freshness
from core.paths import BP_DB_PATH, MKT_DB_PATH, REF_DB_PATH, USR_DB_PATH
from services.esi import char_config_resolver, data_sync_service
from services.infra import user_settings
from services.storage import history_parquet_store

from .common import _RHINE_DEFAULTS, _format_sync_domain, _localized_trade_hubs, _size_mb

router = APIRouter()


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
    if "language" in payload:
        lang = str(payload.get("language") or "").strip()
        if lang in user_settings.SUPPORTED_LANGUAGE_SETTINGS:
            payload = {**payload, "language": lang}
        else:
            payload = {k: v for k, v in payload.items() if k != "language"}
    if "update_check_enabled" in payload:
        payload = {**payload, "update_check_enabled": bool(payload["update_check_enabled"])}
    if "update_manifest_url" in payload:
        payload = {**payload, "update_manifest_url": str(payload.get("update_manifest_url") or "").strip()}
    if "update_mirror_prefix" in payload:
        payload = {**payload, "update_mirror_prefix": str(payload.get("update_mirror_prefix") or "").strip()}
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
