"""系统状态、启动自检、初始化向导、设置、同步中心、备份、角色、机库与通用搜索路由。"""

from __future__ import annotations

from fastapi import APIRouter

from api.events import publish_event
from core.paths import USR_DB_PATH
from services.esi.implant_loader import load_implants

from . import characters, diagnostics, esi_auth, hangars, init, search, settings, sync_jobs, update
from .settings import get_system_status

router = APIRouter()
router.include_router(init.router)
router.include_router(settings.router)
router.include_router(sync_jobs.router)
router.include_router(diagnostics.router)
router.include_router(characters.router)
router.include_router(esi_auth.router)
router.include_router(hangars.router)
router.include_router(search.router)
router.include_router(update.router)

__all__ = ["USR_DB_PATH", "get_system_status", "load_implants", "publish_event", "router"]
