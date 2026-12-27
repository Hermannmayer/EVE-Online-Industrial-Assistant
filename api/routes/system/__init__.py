"""系统状态、启动自检、初始化向导、设置、同步中心、备份、角色、机库与通用搜索路由。"""

from __future__ import annotations

import sys
from types import ModuleType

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

_COMPAT_ATTRS = frozenset({"USR_DB_PATH", "publish_event", "load_implants"})


class _SystemRoutePackage(ModuleType):
    """让包级兼容导出的 monkeypatch 同步到实际持有该名称的子模块。"""

    def __setattr__(self, name: str, value: object) -> None:
        super().__setattr__(name, value)
        if name not in _COMPAT_ATTRS:
            return
        for module_name, module in list(sys.modules.items()):
            if module_name.startswith(__name__ + ".") and module is not sys.modules[__name__] and hasattr(module, name):
                setattr(module, name, value)


sys.modules[__name__].__class__ = _SystemRoutePackage

__all__ = ["USR_DB_PATH", "get_system_status", "load_implants", "publish_event", "router"]
