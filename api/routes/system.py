"""系统状态、设置、主题、同步中心、备份、角色、机库与通用搜索路由。"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from api.events import publish_event
from api.jobs import get_job_manager
from api.scheduler import get_price_freshness
from core.constants import TRADE_HUBS
from core.container import get_container
from core.logger import log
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
        from services.scoring_service import invalidate_cache

        invalidate_cache()
        get_container().scoring_service().invalidate_cache()
    except Exception:
        log.warning("价格更新后清理 scoring_service 缓存失败", exc_info=True)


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
    """提交指定数据域的后台同步任务并返回任务 ID。"""

    def _run(_token: Any, report: Any) -> dict[str, Any]:
        report(0, 1, f"正在同步数据域: {domain}")
        norm = domain.strip()
        if norm in ("smart", "all", "init", ""):
            res = data_sync_service.run_data_sync(None, force=force)
        elif norm == "prices":
            raw_regions = user_settings.load_settings().get("update_regions")
            valid_regions = (
                [str(r) for r in raw_regions if str(r) in TRADE_HUBS] if isinstance(raw_regions, list) else []
            )
            if valid_regions and set(valid_regions) != set(TRADE_HUBS):
                st_map = {row["key"]: row for row in data_sync_service.get_sync_status()}
                st = st_map.get("prices", {})
                if not force and st.get("isFresh"):
                    res = {
                        "updated": False,
                        "cache_generation": data_sync_service.get_cache_generation(),
                        "outcomes": {
                            "prices": {"status": "skipped", "summary": f"仍在有效期内（{st.get('ageText', '')}）"}
                        },
                        "statuses": data_sync_service.get_sync_status(),
                    }
                else:
                    from services.importers import getprices

                    def _pct_cb(_pct: int, msg: str) -> None:
                        if msg:
                            report(0, 1, str(msg))

                    getprices.run_price_update(regions=valid_regions, progress_cb=_pct_cb)
                    summary = f"实时市场价格已更新（{', '.join(valid_regions)}）"
                    data_sync_service._record_sync_meta("prices", "ok", summary)
                    gen = data_sync_service.bump_cache_generation(_emit=False)
                    try:
                        from services.market_chain_service import clear_market_chain_caches

                        clear_market_chain_caches()
                    except Exception:
                        log.debug("清理 market_chain 缓存失败", exc_info=True)
                    data_sync_service._emit_sync_event(["prices"], gen)
                    res = {
                        "updated": True,
                        "cache_generation": gen,
                        "outcomes": {"prices": {"status": "ok", "summary": summary}},
                        "statuses": data_sync_service.get_sync_status(),
                    }
            else:
                res = data_sync_service.run_data_sync(["prices"], force=force)
        else:
            res = data_sync_service.run_data_sync([norm], force=force)

        outcomes = res.get("outcomes") if isinstance(res, dict) else None
        prices_outcome = outcomes.get("prices") if isinstance(outcomes, dict) else None
        prices_ok = isinstance(prices_outcome, dict) and prices_outcome.get("status") == "ok"
        if prices_ok:
            _invalidate_scoring_caches()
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
        solar_system_id=payload.get("system_id"),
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
        inventory_manager.update_hangar_config(hangar_id, facility_type, tax_val, rigs)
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
        "output": "default_deposit_hangar_id",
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
