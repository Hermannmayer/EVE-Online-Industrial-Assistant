"""应用版本检测、安装包后台下载与启动安装路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from services.infra import update_service

router = APIRouter()


@router.get("/update/check")
def check_update(
    force: bool = Query(default=False),
    mirror: str | None = Query(default=None),
) -> dict[str, Any]:
    """检查是否存在新版本；默认 12 小时内存节流缓存，传 ``force=true`` 强制刷新。"""
    return update_service.check_for_update(force=force, mirror=mirror)


@router.post("/update/download")
def download_update(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """启动后台线程流式下载更新安装包到 ``downloads/`` 目录。"""
    body = payload or {}
    result = update_service.start_download(
        url=body.get("url") or body.get("download_url"),
        sha256=body.get("sha256"),
        filename=body.get("filename"),
        mirror=body.get("mirror"),
        version=body.get("version"),
    )
    if result.get("ok") is False:
        raise HTTPException(status_code=400, detail=result.get("error") or "启动更新下载失败")
    return result


@router.get("/update/download/status")
def download_status() -> dict[str, Any]:
    """查询当前更新安装包下载进度与校验结果。"""
    return update_service.get_download_status()


@router.post("/update/download/cancel")
def cancel_download() -> dict[str, Any]:
    """取消当前正在进行的更新安装包下载，并保留临时分片以便断点续传。"""
    return update_service.cancel_download()


@router.post("/update/open-installer")
def open_installer(
    payload: dict[str, Any] | None = None,
    silent: bool = Query(default=True),
) -> dict[str, Any]:
    """打开已通过 SHA256 校验的安装包（默认静默升级并自动重启）；否则仅打开 ``downloads/`` 目录。"""
    body = payload or {}
    use_silent = bool(body["silent"]) if "silent" in body else bool(silent)
    return update_service.open_installer_or_dir(dir_only=False, silent=use_silent)


@router.post("/update/open-dir")
def open_dir() -> dict[str, Any]:
    """仅打开 ``downloads/`` 下载目录，不直接执行安装包。"""
    return update_service.open_installer_or_dir(dir_only=True)
