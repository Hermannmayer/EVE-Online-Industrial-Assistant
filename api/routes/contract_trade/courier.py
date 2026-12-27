"""公开快递合同同步、秒读快照与多单避险拼车路线规划 API。"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Query

from core.constants import TRADE_HUB_SYSTEM_IDS
from services.market import courier_scanner_service, logistics
from services.market.system_kills_service import get_system_kill_map, refresh_system_kills

from ._events import publish_event

router = APIRouter()

_SYNC_TASKS: dict[int, asyncio.Task[None]] = {}


def _parse_avoid_systems(raw: str) -> set[int]:
    out: set[int] = set()
    for part in (raw or "").split(","):
        s = part.strip()
        if s.isdigit():
            out.add(int(s))
    return out


@router.post("/contracts/courier/sync")
async def trigger_courier_sync(region_id: int = Query(default=10000002, ge=10000001)) -> dict[str, Any]:
    """启动后台异步公开快递合同同步任务，完成后通过 SSE `courier_contracts_updated` 推送。"""
    rid = int(region_id)
    existing = _SYNC_TASKS.get(rid)
    if existing and not existing.done():
        return {"ok": True, "started": False, "region_id": rid, "message": "同步任务已在运行"}

    async def _run() -> None:
        try:
            await refresh_system_kills(force=False)
            res = await courier_scanner_service.sync_region_courier_contracts(rid)
            publish_event("courier_contracts_updated", res)
        except Exception as exc:
            publish_event("courier_contracts_updated", {"ok": False, "region_id": rid, "error": str(exc)})
        finally:
            _SYNC_TASKS.pop(rid, None)

    _SYNC_TASKS[rid] = asyncio.create_task(_run())
    return {"ok": True, "started": True, "region_id": rid}


@router.get("/contracts/courier/scan")
def api_scan_courier_contracts(
    region_id: int | None = None,
    npc_only: bool = True,
    highsec_only: bool = True,
    avoid_gank_systems: bool = True,
    avoid_systems: str = "",
    max_volume_m3: float = Query(default=0.0, ge=0.0),
    max_collateral_isk: float = Query(default=0.0, ge=0.0),
    min_reward_isk: float = Query(default=0.0, ge=0.0),
    min_isk_per_jump: float = Query(default=0.0, ge=0.0),
    q: str = "",
    sort_by: str = "isk_per_jump",
    limit: int = Query(default=500, ge=1, le=2000),
) -> dict[str, Any]:
    """秒读本地公开快递合同快照（绝不在读接口中发起 ESI 翻页）。"""
    return courier_scanner_service.scan_courier_contracts(
        region_id=region_id,
        npc_only=npc_only,
        highsec_only=highsec_only,
        avoid_gank_systems=avoid_gank_systems,
        avoid_systems=_parse_avoid_systems(avoid_systems),
        max_volume_m3=max_volume_m3,
        max_collateral_isk=max_collateral_isk,
        min_reward_isk=min_reward_isk,
        min_isk_per_jump=min_isk_per_jump,
        q=q,
        sort_by=sort_by,
        limit=limit,
    )


@router.post("/contracts/courier/plan-route")
def api_plan_courier_route(payload: dict[str, Any]) -> dict[str, Any]:
    """对勾选的 1–10 笔快递合同求解最优避险拼单装卸序列。"""
    start_sys = int(payload.get("start_system_id") or TRADE_HUB_SYSTEM_IDS["Jita"])
    contracts = [c for c in (payload.get("contracts") or []) if isinstance(c, dict)][:10]
    ship_cap = max(1.0, float(payload.get("ship_capacity_m3") or 62500.0))
    max_col = max(1.0, float(payload.get("max_collateral_isk") or 1_500_000_000.0))
    highsec_only = bool(payload.get("highsec_only", True))
    avoid_gank = bool(payload.get("avoid_gank_systems", True))
    avoid_raw = payload.get("avoid_systems") or []
    avoid_set = (
        {int(x) for x in avoid_raw if str(x).isdigit()}
        if isinstance(avoid_raw, list)
        else _parse_avoid_systems(str(avoid_raw))
    )
    kill_map = get_system_kill_map() if avoid_gank else {}

    return logistics.plan_multi_courier_route(
        start_sys,
        contracts,
        ship_capacity_m3=ship_cap,
        max_collateral_isk=max_col,
        route_opts={
            "highsec_only": highsec_only,
            "avoid_systems": avoid_set,
            "gank_kill_threshold": 5 if avoid_gank else 0,
            "kill_map": kill_map,
        },
        timeout_ms=50.0,
    )
