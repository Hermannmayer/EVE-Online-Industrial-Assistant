"""应用版本检测、安装包后台下载与启动安装路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from services.infra import update_service

router = APIRouter()


@router.get("/update/check")
def check_update(force: bool = Query(default=False)) -> dict[str, Any]:
    """检查是否存在新版本；默认 12 小时内存节流缓存，传 ``force=true`` 强制刷新。"""
    return update_service.check_for_update(force=force)


@router.post("/update/download")
def download_update(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """启动后台线程流式下载更新安装包到 ``downloads/`` 目录。"""
    body = payload or {}
    result = update_service.start_download(
        url=body.get("url"),
        sha256=body.get("sha256"),
        filename=body.get("filename"),
    )
    if result.get("ok") is False:
        raise HTTPException(status_code=400, detail=result.get("error") or "启动更新下载失败")
    return result


@router.get("/update/download/status")
def download_status() -> dict[str, Any]:
    """查询当前更新安装包下载进度与校验结果。"""
    return update_service.get_download_status()


@router.post("/update/open-installer")
def open_installer() -> dict[str, Any]:
    """打开已下载的安装包；若尚未完成则打开 ``downloads/`` 目录。"""
    return update_service.open_installer_or_dir()
