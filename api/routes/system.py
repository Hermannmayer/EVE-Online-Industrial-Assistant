"""系统状态、设置、主题、同步中心、备份、角色、机库与通用搜索路由。"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from api.events import publish_event
from api.jobs import get_job_manager
from api.scheduler import get_price_freshness
from core.paths import BP_DB_PATH, MKT_DB_PATH, REF_DB_PATH, USR_DB_PATH
from services import (
    char_config_resolver,
    data_sync_service,
    db_backup,
    history_parquet_store,
    inventory_manager,
    user_settings,
)
from services.database_manager import get_db
from services.event_bus import (
    EVENT_CHAR_CONFIG_CHANGED,
    EVENT_HANGAR_CONFIG_CHANGED,
    EVENT_PRICES_UPDATED,
    get_event_bus,
)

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


def _size_mb(path_str: str) -> float:
    p = Path(path_str)
    if not p.exists():
        return 0.0
    return round(p.stat().st_size / (1024 * 1024), 2)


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
        "sync_domains": [
            {
                "domain": item.get("key", ""),
                "label": item.get("label", ""),
                "last_updated": item.get("ageText"),
                "stale": not bool(item.get("isFresh", False)),
                "summary": item.get("summary", ""),
            }
            for item in data_sync_service.get_sync_status()
        ],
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
    data.setdefault("backup_keep", 14)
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
    user_settings.save_settings(payload)
    updated = get_settings()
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
    return [
        {
            "domain": item.get("key", ""),
            "label": item.get("label", ""),
            "last_updated": item.get("ageText"),
            "stale": not bool(item.get("isFresh", False)),
            "summary": item.get("summary", ""),
        }
        for item in data_sync_service.get_sync_status()
    ]


@router.post("/data-sync/{domain}")
def trigger_data_sync(domain: str, force: bool = False) -> dict[str, Any]:
    """提交指定数据域的后台同步任务并返回任务 ID。"""

    def _run(_token: Any, report: Any) -> dict[str, Any]:
        report(0, 1, f"正在同步数据域: {domain}")
        res = data_sync_service.run_data_sync(domain, force=force)
        if domain in ("all", "smart", "prices", "market"):
            get_event_bus().publish(EVENT_PRICES_UPDATED, {"domain": domain, "force": force})
            publish_event("price_freshness", get_price_freshness())
        report(1, 1, f"数据同步完成: {domain}")
        return {"ok": True, "domain": domain, "result": res}

    job = get_job_manager().submit("data_sync", f"同步数据: {domain}", _run)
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
    items = db_backup.list_backups()
    return {"backup_dir": bdir, "items": items}


@router.post("/backups/create")
def create_backup() -> dict[str, Any]:
    """立即执行一次 user.db 备份。"""
    path = db_backup.backup_user_db()
    return {"ok": True, "path": str(path)}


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
    """导出当前 user.db 为可下载文件。"""
    if not Path(USR_DB_PATH).exists():
        raise HTTPException(status_code=404, detail="user.db 不存在")
    return FileResponse(path=USR_DB_PATH, filename="user.db", media_type="application/octet-stream")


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


@router.get("/characters")
def get_characters() -> dict[str, Any]:
    """返回全部角色配置字典与角色名称列表。"""
    return {
        "names": char_config_resolver.get_character_list(),
        "data": char_config_resolver.load_all_data(),
    }


@router.put("/characters")
def save_characters(payload: dict[str, Any]) -> dict[str, Any]:
    """保存全量角色配置并发布角色配置变更事件。"""
    data = payload.get("data")
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="data 必须为角色配置对象")
    char_config_resolver.save_all_data(data)
    get_event_bus().publish(EVENT_CHAR_CONFIG_CHANGED, {"source": "api"})
    return {"ok": True, "names": char_config_resolver.get_character_list()}


@router.get("/hangars")
def list_hangars() -> dict[str, Any]:
    """返回全部机库列表及四类默认机库 ID。"""
    hangars = inventory_manager.get_hangars() if hasattr(inventory_manager, "get_hangars") else []
    settings = user_settings.load_settings()
    defaults = {
        "research": settings.get("default_research_hangar_id"),
        "mat": settings.get("default_mat_hangar_id"),
        "output": settings.get("default_output_hangar_id"),
        "trade": settings.get("default_trade_hangar_id"),
    }
    return {"hangars": hangars, "defaults": defaults}


@router.post("/hangars")
def create_hangar(payload: dict[str, Any]) -> dict[str, Any]:
    """新增机库并发布机库变更事件。"""
    name = str(payload.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="机库名称不能为空")
    hangar_id = inventory_manager.create_hangar(
        name,
        system_id=payload.get("system_id"),
        facility_tax=float(payload.get("facility_tax", 0.0) or 0.0),
    )
    get_event_bus().publish(EVENT_HANGAR_CONFIG_CHANGED, {"hangar_id": hangar_id})
    return {"ok": True, "id": hangar_id}


@router.delete("/hangars/{hangar_id}")
def delete_hangar(hangar_id: int) -> dict[str, Any]:
    """删除指定机库并发布机库变更事件。"""
    inventory_manager.delete_hangar(hangar_id)
    get_event_bus().publish(EVENT_HANGAR_CONFIG_CHANGED, {"hangar_id": hangar_id, "deleted": True})
    return {"ok": True, "id": hangar_id}


@router.put("/hangars/defaults")
def set_default_hangars(payload: dict[str, Any]) -> dict[str, Any]:
    """更新四类默认机库配置。"""
    key_map = {
        "research": "default_research_hangar_id",
        "mat": "default_mat_hangar_id",
        "output": "default_output_hangar_id",
        "trade": "default_trade_hangar_id",
    }
    for k, setting_key in key_map.items():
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
