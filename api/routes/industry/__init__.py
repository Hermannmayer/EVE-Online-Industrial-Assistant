"""工业生产域路由聚合器，统一挂载各业务子路由并保持 URL 契约不变。"""

from fastapi import APIRouter

from . import blueprints, bom, esi_jobs, execution, parallel, plans, research, workbench
from .workbench import get_procurement

router = APIRouter()
router.include_router(plans.router)
router.include_router(execution.router)
router.include_router(bom.router)
router.include_router(blueprints.router)
router.include_router(parallel.router)
router.include_router(research.router)
router.include_router(workbench.router)
router.include_router(esi_jobs.router)

__all__ = ["get_procurement", "router"]
