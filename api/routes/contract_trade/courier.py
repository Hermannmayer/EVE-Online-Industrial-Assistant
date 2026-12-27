"""公开快递合同同步、秒读快照、三档路由、智能派单与星系/ESI航点 API。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from api.jobs import CancelToken, ProgressReporter, get_job_manager
from core.constants import TRADE_HUB_SYSTEM_IDS
from core.logger import log
from services.esi import character_trade_profile, data_sync_service, esi_oauth_service
from services.infra.database_manager import get_db
from services.market import courier_scanner_service, logistics
from services.market.system_kills_service import get_system_kill_map

from ._events import publish_event

router = APIRouter()

_RISK_PRESET_NAMES = (
    "Uedama",
    "Niarja",
    "Ahbazon",
    "Tama",
    "Rancer",
    "Sivala",
    "Amamake",
    "Old Man Star",
    "Jita",
    "Perimeter",
    "Maurasi",
    "Sobaseki",
)


def _parse_int_set(raw: Any) -> set[int]:
    if isinstance(raw, (list, tuple, set)):
        return {int(x) for x in raw if str(x).strip().isdigit()}
    out: set[int] = set()
    for part in str(raw or "").split(","):
        s = part.strip()
        if s.isdigit():
            out.add(int(s))
    return out


def _parse_int_list(raw: Any) -> list[int]:
    if isinstance(raw, (list, tuple)):
        return [int(x) for x in raw if str(x).strip().isdigit()]
    out: list[int] = []
    for part in str(raw or "").split(","):
        s = part.strip()
        if s.isdigit():
            out.append(int(s))
    return out


def _resolve_authorized_char(char_name: str = "") -> dict[str, Any] | None:
    tokens = esi_oauth_service.list_token_rows()
    if not tokens:
        return None
    name = str(char_name or "").strip()
    if name:
        target = next((r for r in tokens if str(r.get("character_name") or "") == name), None)
        if target is not None:
            return target
        try:
            _cfg_name, cfg_entry = character_trade_profile._resolve_char_config_entry(char_name=name)
            if cfg_entry:
                esi_cid = int(cfg_entry.get("esi_character_id") or 0)
                esi_ename = str(cfg_entry.get("esi_name") or "").strip()
                if esi_cid > 0:
                    target = next((r for r in tokens if int(r.get("character_id") or 0) == esi_cid), None)
                    if target is not None:
                        return target
                if esi_ename:
                    target = next(
                        (r for r in tokens if str(r.get("character_name") or "").strip() == esi_ename),
                        None,
                    )
                    if target is not None:
                        return target
        except Exception:
            log.debug("解析角色配置映射失败 char_name=%s", name, exc_info=True)
    return tokens[0]


@router.post("/contracts/courier/sync")
def trigger_courier_sync(region_id: int = Query(default=10000002, ge=10000001)) -> dict[str, Any]:
    """委托统一数据同步引擎后台同步公开快递合同与星系击杀热度，完成后通过 SSE 推送。"""
    rid = int(region_id)

    def _run(token: CancelToken, report: ProgressReporter) -> dict[str, Any]:
        try:
            res = data_sync_service.run_data_sync(
                ["contracts", "system_kills"],
                force=True,
                region_id=rid,
                progress_cb=lambda msg: report(0, 1, msg),
                should_stop=lambda: token.cancelled,
            )
            outcomes = res.get("outcomes") if isinstance(res, dict) else None
            err_items = [
                f"{k}: {v.get('error') or v.get('summary') or '同步失败'}"
                for k, v in (outcomes or {}).items()
                if isinstance(v, dict) and v.get("status") == "error"
            ]
            if err_items:
                raise RuntimeError("；".join(err_items))
            payload = {"ok": True, "region_id": rid, "result": res}
            publish_event("courier_contracts_updated", payload)
            publish_event("contracts_updated", {"kind": "courier_sync", "region_id": rid})
            report(1, 1, "公开快递合同与击杀热度同步完成")
            return payload
        except Exception as exc:
            publish_event("courier_contracts_updated", {"ok": False, "region_id": rid, "error": str(exc)})
            raise

    job = get_job_manager().submit(
        "data_sync",
        "同步公开快递合同与击杀热度",
        _run,
        dedup_key="data_sync:contracts",
    )
    return {"ok": True, "started": True, "region_id": rid, **job.to_dict()}


@router.get("/contracts/courier/scan")
def api_scan_courier_contracts(
    region_id: int | None = None,
    region_ids: str = "",
    npc_only: bool = True,
    highsec_only: bool = True,
    avoid_gank_systems: bool = True,
    avoid_systems: str = "",
    route_mode: str = "highsec",
    safe_whitelist: str = "",
    shortcut_max_kills: int = Query(default=1, ge=0),
    start_system_id: int = Query(default=0, ge=0),
    dest_system_id: int = Query(default=0, ge=0),
    max_detour_jumps: int = Query(default=3, ge=0),
    corridor_only: bool = False,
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
        region_ids=_parse_int_list(region_ids) or None,
        npc_only=npc_only,
        highsec_only=highsec_only,
        avoid_gank_systems=avoid_gank_systems,
        avoid_systems=_parse_int_set(avoid_systems),
        route_mode=route_mode,
        safe_whitelist=_parse_int_set(safe_whitelist),
        shortcut_max_kills=shortcut_max_kills,
        start_system_id=start_system_id,
        dest_system_id=dest_system_id,
        max_detour_jumps=max_detour_jumps,
        corridor_only=corridor_only,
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
    route_mode = payload.get("route_mode")
    avoid_gank = bool(payload.get("avoid_gank_systems", True))
    avoid_set = _parse_int_set(payload.get("avoid_systems"))
    whitelist = _parse_int_set(payload.get("safe_whitelist"))
    shortcut_max_kills = max(0, int(payload.get("shortcut_max_kills", 1)))
    kill_map = get_system_kill_map() if (avoid_gank or route_mode in ("highsec", "safe_shortcut")) else {}

    return logistics.plan_multi_courier_route(
        start_sys,
        contracts,
        ship_capacity_m3=ship_cap,
        max_collateral_isk=max_col,
        route_opts={
            "highsec_only": highsec_only,
            "route_mode": route_mode,
            "safe_whitelist": whitelist,
            "shortcut_max_kills": shortcut_max_kills,
            "avoid_systems": avoid_set,
            "gank_kill_threshold": 5 if avoid_gank else 0,
            "kill_map": kill_map,
        },
        timeout_ms=50.0,
    )


@router.post("/contracts/courier/recommend-chains")
def api_recommend_courier_chains(payload: dict[str, Any]) -> dict[str, Any]:
    """一键智能派单推荐顺路拼单链，或基于 `anchor_contract_id` 找顺路加单。"""
    start_sys = int(payload.get("start_system_id") or TRADE_HUB_SYSTEM_IDS["Jita"])
    ship_cap = max(1.0, float(payload.get("ship_capacity_m3") or 62500.0))
    max_col = max(1.0, float(payload.get("max_collateral_isk") or 1_500_000_000.0))
    highsec_only = bool(payload.get("highsec_only", True))
    route_mode = payload.get("route_mode")
    avoid_gank = bool(payload.get("avoid_gank_systems", True))
    avoid_set = _parse_int_set(payload.get("avoid_systems"))
    whitelist = _parse_int_set(payload.get("safe_whitelist"))
    shortcut_max_kills = max(0, int(payload.get("shortcut_max_kills", 1)))
    anchor_raw = payload.get("anchor_contract_id")
    anchor_id = int(anchor_raw) if anchor_raw is not None and str(anchor_raw).strip().isdigit() else None
    max_chains = max(1, min(int(payload.get("max_chains") or 5), 20))
    max_per_chain = max(1, min(int(payload.get("max_contracts_per_chain") or 8), 10))
    dest_sys = int(payload.get("dest_system_id") or 0)
    strategy = str(payload.get("strategy") or "balanced")
    max_total_jumps = int(payload.get("max_total_jumps") or 0)
    raw_detour = payload.get("max_detour_jumps")
    max_detour_jumps = int(raw_detour) if raw_detour is not None else 5
    min_reward_isk = float(payload.get("min_reward_isk") or 0.0)
    min_isk_per_jump = float(payload.get("min_isk_per_jump") or 0.0)
    kill_map = get_system_kill_map() if (avoid_gank or route_mode in ("highsec", "safe_shortcut")) else {}

    candidates = [c for c in (payload.get("candidates") or []) if isinstance(c, dict)]
    if not candidates:
        rids = _parse_int_list(payload.get("region_ids")) or None
        rid = int(payload["region_id"]) if payload.get("region_id") else None
        scan = courier_scanner_service.scan_courier_contracts(
            region_id=rid,
            region_ids=rids,
            npc_only=bool(payload.get("npc_only", True)),
            highsec_only=highsec_only,
            avoid_gank_systems=avoid_gank,
            avoid_systems=avoid_set,
            route_mode=route_mode,
            safe_whitelist=whitelist,
            shortcut_max_kills=shortcut_max_kills,
            start_system_id=start_sys,
            dest_system_id=dest_sys,
            max_volume_m3=ship_cap,
            max_collateral_isk=max_col,
            limit=500,
        )
        candidates = list(scan.get("items") or [])

    return logistics.recommend_courier_chains(
        start_sys,
        candidates,
        ship_capacity_m3=ship_cap,
        max_collateral_isk=max_col,
        route_opts={
            "highsec_only": highsec_only,
            "route_mode": route_mode,
            "safe_whitelist": whitelist,
            "shortcut_max_kills": shortcut_max_kills,
            "avoid_systems": avoid_set,
            "gank_kill_threshold": 5 if avoid_gank else 0,
            "kill_map": kill_map,
        },
        anchor_contract_id=anchor_id,
        max_chains=max_chains,
        max_contracts_per_chain=max_per_chain,
        dest_system_id=dest_sys,
        strategy=strategy,
        max_total_jumps=max_total_jumps,
        max_detour_jumps=max_detour_jumps,
        min_reward_isk=min_reward_isk,
        min_isk_per_jump=min_isk_per_jump,
    )


@router.get("/contracts/courier/systems/search")
def api_search_courier_systems(
    q: str = "",
    limit: int = Query(default=30, ge=1, le=100),
) -> dict[str, Any]:
    """按星系名或星域中英文名模糊搜索 `ref.solar_system`，附实时近 1h 击杀数据。"""
    kw = q.strip()
    kill_map = get_system_kill_map()
    if kw.isdigit():
        rows = get_db().query_all(
            "ref",
            "SELECT ss.solar_system_id, ss.solar_system_name, ss.security, "
            "r.region_name, r.zh_name "
            "FROM solar_system ss LEFT JOIN region r ON r.region_id = ss.region_id "
            "WHERE ss.solar_system_id = ? LIMIT ?",
            (int(kw), limit),
        )
    elif kw:
        like = f"%{kw}%"
        rows = get_db().query_all(
            "ref",
            "SELECT ss.solar_system_id, ss.solar_system_name, ss.security, "
            "r.region_name, r.zh_name "
            "FROM solar_system ss LEFT JOIN region r ON r.region_id = ss.region_id "
            "WHERE ss.solar_system_name LIKE ? OR r.region_name LIKE ? OR r.zh_name LIKE ? "
            "ORDER BY CASE WHEN LOWER(ss.solar_system_name) = LOWER(?) THEN 0 "
            "WHEN LOWER(ss.solar_system_name) LIKE LOWER(?) THEN 1 ELSE 2 END, "
            "ss.security DESC LIMIT ?",
            (like, like, like, kw, f"{kw}%", limit),
        )
    else:
        rows = get_db().query_all(
            "ref",
            "SELECT ss.solar_system_id, ss.solar_system_name, ss.security, "
            "r.region_name, r.zh_name "
            "FROM solar_system ss LEFT JOIN region r ON r.region_id = ss.region_id "
            "WHERE ss.security >= 0.9 ORDER BY ss.solar_system_name ASC LIMIT ?",
            (limit,),
        )

    items: list[dict[str, Any]] = []
    for r in rows:
        sid = int(r["solar_system_id"])
        ship_k, pod_k = kill_map.get(sid, (0, 0))
        items.append(
            {
                "solar_system_id": sid,
                "name": str(r["solar_system_name"] or sid),
                "region_name": str(r["zh_name"] or r["region_name"] or ""),
                "security": round(float(r["security"] or 0.0), 2),
                "ship_kills": ship_k,
                "pod_kills": pod_k,
            }
        )
    return {"items": items}


@router.get("/contracts/courier/risk-presets")
def api_courier_risk_presets() -> dict[str, Any]:
    """返回常见高危瓶颈与贸易周边星系的真实 ID、名称、安等及近 1h 击杀数据。"""
    kill_map = get_system_kill_map()
    placeholders = ",".join("?" for _ in _RISK_PRESET_NAMES)
    rows = get_db().query_all(
        "ref",
        f"SELECT ss.solar_system_id, ss.solar_system_name, ss.security, "
        f"r.region_name, r.zh_name "
        f"FROM solar_system ss LEFT JOIN region r ON r.region_id = ss.region_id "
        f"WHERE ss.solar_system_name IN ({placeholders})",
        _RISK_PRESET_NAMES,
    )
    by_name: dict[str, dict[str, Any]] = {}
    for r in rows:
        sid = int(r["solar_system_id"])
        name = str(r["solar_system_name"] or sid)
        ship_k, pod_k = kill_map.get(sid, (0, 0))
        by_name[name] = {
            "solar_system_id": sid,
            "name": name,
            "region_name": str(r["zh_name"] or r["region_name"] or ""),
            "security": round(float(r["security"] or 0.0), 2),
            "ship_kills": ship_k,
            "pod_kills": pod_k,
        }
    ordered = [by_name[n] for n in _RISK_PRESET_NAMES if n in by_name]
    return {"items": ordered}


@router.post("/contracts/courier/waypoint")
def api_set_courier_waypoint(payload: dict[str, Any]) -> dict[str, Any]:
    """调用 ESI 远程为已授权角色设置自动驾驶航点。"""
    dst_raw = payload.get("destination_id")
    if dst_raw is None or not str(dst_raw).strip().isdigit():
        return {"ok": False, "code": "invalid_destination", "message": "缺少有效的 destination_id"}
    target = _resolve_authorized_char(str(payload.get("char_name") or ""))
    if target is None:
        return {"ok": False, "code": "not_authorized", "message": "尚未绑定任何 ESI 角色，请先在人物设置中完成授权"}
    return esi_oauth_service.set_autopilot_waypoint(
        int(target["character_id"]),
        int(dst_raw),
        add_to_beginning=bool(payload.get("add_to_beginning", False)),
        clear_other_waypoints=bool(payload.get("clear_other_waypoints", False)),
    )


@router.get("/contracts/courier/character-location")
def api_get_courier_character_location(char_name: str = "") -> dict[str, Any]:
    """返回当前授权角色所在星系 ID、名称与安等。"""
    target = _resolve_authorized_char(char_name)
    if target is None:
        return {"ok": False, "code": "not_authorized", "message": "尚未绑定任何 ESI 角色，请先在人物设置中完成授权"}
    return esi_oauth_service.get_character_location(int(target["character_id"]))
