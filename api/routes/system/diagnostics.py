"""user.db 备份恢复与本地存储诊断瘦身路由。"""

from __future__ import annotations

import gc
import os
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from core.logger import log
from services.infra import db_backup, db_maintenance, diagnostic_bundle, user_settings

from .._i18n_text import text as t
from .common import _remove_temp_file

router = APIRouter()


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
        raise HTTPException(status_code=500, detail=t("创建 user.db 备份失败", "Failed to create a user.db backup"))
    return {"ok": True, "path": str(path), "keep": keep}


@router.post("/backups/restore")
def restore_backup(payload: dict[str, Any]) -> dict[str, Any]:
    """还原指定的备份文件到 user.db（仅限备份目录内文件）。"""
    target = str(payload.get("path") or "").strip()
    if not target:
        raise HTTPException(status_code=400, detail=t("缺少备份文件路径", "Backup file path is required"))
    backup_root = Path(db_backup.backup_dir()).resolve()
    candidate = Path(target)
    resolved = (backup_root / candidate).resolve() if not candidate.is_absolute() else candidate.resolve()
    if not resolved.is_relative_to(backup_root):
        raise HTTPException(
            status_code=400,
            detail=t("只允许还原备份目录内的文件", "Only backup files inside the backup directory can be restored"),
        )
    if not resolved.exists():
        raise HTTPException(status_code=404, detail=t("备份文件不存在", "Backup file does not exist"))
    if not resolved.is_file():
        raise HTTPException(
            status_code=400, detail=t("目标路径不是有效备份文件", "Target path is not a valid backup file")
        )
    ok = db_backup.restore_user_db(str(resolved))
    if not ok:
        raise HTTPException(
            status_code=500,
            detail=t("还原 user.db 备份失败", "Failed to restore user.db backup"),
        )
    return {"ok": True, "restored": str(resolved)}


@router.get("/backups/export")
def export_backup() -> FileResponse:
    """导出剥离 esi_tokens 后的干净 user.db 副本并在下载完成后清理临时文件。"""
    if not Path(db_backup.user_db_path()).exists():
        raise HTTPException(status_code=404, detail=t("user.db 不存在", "user.db does not exist"))
    fd, temp_path = tempfile.mkstemp(prefix="user-export-", suffix=".db")
    os.close(fd)
    exported = db_backup.export_user_db(temp_path)
    if not exported:
        _remove_temp_file(temp_path)
        raise HTTPException(status_code=500, detail=t("导出 user.db 失败", "Failed to export user.db"))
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
    try:
        if os.name == "nt":
            os.startfile(str(target))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(target)])
        else:
            subprocess.Popen(["xdg-open", str(target)])
    except OSError as exc:
        raise HTTPException(
            status_code=500, detail=t("无法打开系统文件管理器", "Failed to open system file manager")
        ) from exc
    return {"ok": True, "path": str(target)}


@router.get("/diagnostics/bundle")
def export_diagnostics_bundle() -> FileResponse:
    """导出白名单脱敏排障诊断包（ZIP，不含数据库/令牌），下载完成后清理临时文件。"""
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    fd, temp_path = tempfile.mkstemp(prefix="eve-diag-", suffix=".zip")
    os.close(fd)
    try:
        exported = diagnostic_bundle.export_diagnostic_bundle(temp_path, mode="backend_healthy")
    except Exception as exc:
        _remove_temp_file(temp_path)
        raise HTTPException(
            status_code=500,
            detail=t("导出脱敏诊断包失败", "Failed to export redacted diagnostic bundle"),
        ) from exc
    return FileResponse(
        path=str(exported),
        filename=f"eve-diag-{stamp}.zip",
        media_type="application/zip",
        background=BackgroundTask(_remove_temp_file, str(exported)),
    )


@router.get("/storage/stats")
def storage_stats() -> dict[str, Any]:
    """返回四库体积、market.db 前 8 大表行数、Parquet 体积与可清理 SDE 原始包列表。"""
    return db_maintenance.get_storage_stats()


@router.post("/storage/cleanup")
def storage_cleanup(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """执行数据库热冷裁剪、可选 VACUUM 与白名单 SDE 原始包清理。"""
    body = payload or {}
    clean_sde = body.get("clean_sde_files")
    if clean_sde is not None and not isinstance(clean_sde, list):
        raise HTTPException(
            status_code=400,
            detail=t("clean_sde_files 必须是文件名数组", "clean_sde_files must be a list of filenames"),
        )
    return db_maintenance.cleanup_storage(
        prune_history=bool(body.get("prune_history", True)),
        prune_snapshots=bool(body.get("prune_snapshots", True)),
        prune_old_prices=bool(body.get("prune_old_prices", True)),
        vacuum=bool(body.get("vacuum", True)),
        clean_sde_files=clean_sde,
    )


@router.post("/release-memory")
def release_memory() -> dict[str, bool]:
    """释放空闲 DuckDB 句柄并触发一次 GC，供托盘休眠降内存调用。"""
    from services.storage.history_parquet_store import release_idle_duckdb

    release_idle_duckdb(force=True)
    gc.collect()
    return {"ok": True}
