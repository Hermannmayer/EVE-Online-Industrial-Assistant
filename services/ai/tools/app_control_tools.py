"""AI 软件闭环操控工具：页面导航、实体高亮、数据同步触发、快递扫描/派单/星系提案与 ESI 游戏内操作。"""

from __future__ import annotations

import threading
import time
import uuid
from typing import Any

from core.constants import TRADE_HUB_SYSTEM_IDS
from services.infra.database_manager import get_db

_ESI_UI_LOCK = threading.Lock()
_LAST_ESI_UI_TS = 0.0
_ESI_UI_MIN_INTERVAL_S = 1.0

_CONTROL_PROPOSAL_TTL_S = 600.0
_CONTROL_PROPOSAL_MAX = 128
_CONTROL_PROPOSALS_LOCK = threading.Lock()
_ISSUED_CONTROL_PROPOSALS: dict[str, tuple[float, dict[str, Any]]] = {}

_VALID_PAGES = frozenset({"query", "estimate", "industry", "trade", "watchlist", "contract", "storage"})
_SYNC_DOMAIN_SET = frozenset(
    {"prices", "contracts", "system_kills", "character_esi", "industry", "history", "lp_store", "stale"}
)


def _is_auto_execution_mode() -> bool:
    """判断当前持久化 AI 配置是否处于 `auto` 执行模式（绝不信任模型自传参数）。"""
    from services.ai.ai_settings import is_configured, load_ai_config

    if not is_configured():
        return False
    exec_mode = str(getattr(load_ai_config(), "execution_mode", "confirm") or "confirm").strip().lower()
    return exec_mode == "auto"


def _prune_control_proposals_locked(now: float) -> None:
    expired = [pid for pid, (ts, _rec) in _ISSUED_CONTROL_PROPOSALS.items() if (now - ts) >= _CONTROL_PROPOSAL_TTL_S]
    for pid in expired:
        _ISSUED_CONTROL_PROPOSALS.pop(pid, None)
    if len(_ISSUED_CONTROL_PROPOSALS) > _CONTROL_PROPOSAL_MAX:
        overflow = len(_ISSUED_CONTROL_PROPOSALS) - _CONTROL_PROPOSAL_MAX
        oldest = sorted(_ISSUED_CONTROL_PROPOSALS.items(), key=lambda kv: kv[1][0])[:overflow]
        for pid, _val in oldest:
            _ISSUED_CONTROL_PROPOSALS.pop(pid, None)


def issue_control_proposal(
    action: str,
    title: str,
    action_args: dict[str, Any],
    *,
    items: list[dict[str, Any]],
) -> dict[str, Any]:
    """在服务端签发带 TTL 的 `app_control` 提案并保存可信动作载荷，供用户确认后一次性消费。"""
    pid = f"ctrl_{uuid.uuid4().hex[:16]}"
    now = time.monotonic()
    record = {"action": str(action), "title": str(title), "args": dict(action_args)}
    with _CONTROL_PROPOSALS_LOCK:
        _prune_control_proposals_locked(now)
        _ISSUED_CONTROL_PROPOSALS[pid] = (now, record)
        _prune_control_proposals_locked(now)
    return {
        "proposal_id": pid,
        "kind": "app_control",
        "action": str(action),
        "title": str(title),
        "items": items,
    }


def consume_control_proposal(proposal_id: str) -> tuple[dict[str, Any] | None, str | None]:
    """校验并一次性消费服务端签发的 `app_control` 提案；未签发或已过期返回 `(None, error_code)`。"""
    pid = str(proposal_id or "").strip()
    if not pid:
        return None, "control_token_missing"
    now = time.monotonic()
    with _CONTROL_PROPOSALS_LOCK:
        entry = _ISSUED_CONTROL_PROPOSALS.pop(pid, None)
        _prune_control_proposals_locked(now)
    if entry is None:
        return None, "control_token_invalid"
    issued_at, record = entry
    if (now - issued_at) >= _CONTROL_PROPOSAL_TTL_S:
        return None, "control_token_expired"
    return dict(record), None


def _run_sync_action(args: dict[str, Any]) -> dict[str, Any]:
    from services.esi import data_sync_service

    requested = list(args.get("domains") or ["stale"])
    force = bool(args.get("force", False))
    region_id = int(args.get("region_id") or 10000002)
    target_domains = None if "stale" in requested else requested
    if target_domains is None:
        force = False
    res = data_sync_service.run_data_sync(target_domains, force=force, region_id=region_id)
    return {"ok": True, "domains": requested, "force": force, "region_id": region_id, "result": res}


def _run_esi_set_waypoint(args: dict[str, Any]) -> dict[str, Any]:
    from services.esi import esi_oauth_service

    limit_err = _check_esi_rate_limit()
    if limit_err:
        return {"ok": False, "code": "rate_limited", "message": limit_err}
    char = _resolve_authorized_char(str(args.get("char_name") or ""))
    if char is None:
        return {
            "ok": False,
            "code": "not_authorized",
            "message": "尚未授权任何 ESI 角色。请前往「ESI 授权管理」登录角色并勾选 `esi-ui.write_waypoint.v1` 权限。",
        }
    dst_id = int(args.get("destination_id") or 0)
    if dst_id <= 0:
        return {"ok": False, "code": "invalid_destination", "message": "缺少有效的 destination_id"}
    res = esi_oauth_service.set_autopilot_waypoint(
        int(char["character_id"]),
        dst_id,
        add_to_beginning=bool(args.get("add_to_beginning", False)),
        clear_other_waypoints=bool(args.get("clear_other_waypoints", False)),
    )
    if res.get("code") == "missing_scope":
        res["message"] = "当前角色缺少 `esi-ui.write_waypoint.v1` 权限，请前往「ESI 授权管理」勾选该权限并重新授权。"
    return res


def _run_esi_open_contract(args: dict[str, Any]) -> dict[str, Any]:
    from services.esi import esi_oauth_service

    limit_err = _check_esi_rate_limit()
    if limit_err:
        return {"ok": False, "code": "rate_limited", "message": limit_err}
    char = _resolve_authorized_char(str(args.get("char_name") or ""))
    if char is None:
        return {
            "ok": False,
            "code": "not_authorized",
            "message": "尚未授权任何 ESI 角色。请前往「ESI 授权管理」登录角色并勾选 `esi-ui.open_window.v1` 权限。",
        }
    contract_id = int(args.get("contract_id") or 0)
    if contract_id <= 0:
        return {"ok": False, "code": "invalid_contract_id", "message": "缺少有效的 contract_id"}
    res = esi_oauth_service.open_contract_in_game(int(char["character_id"]), contract_id)
    if res.get("code") == "missing_scope":
        res["message"] = "当前角色缺少 `esi-ui.open_window.v1` 权限，请前往「ESI 授权管理」勾选该权限并重新授权。"
    return res


def _run_esi_open_market(args: dict[str, Any]) -> dict[str, Any]:
    from services.esi import esi_oauth_service

    limit_err = _check_esi_rate_limit()
    if limit_err:
        return {"ok": False, "code": "rate_limited", "message": limit_err}
    char = _resolve_authorized_char(str(args.get("char_name") or ""))
    if char is None:
        return {
            "ok": False,
            "code": "not_authorized",
            "message": "尚未授权任何 ESI 角色。请前往「ESI 授权管理」登录角色并勾选 `esi-ui.open_window.v1` 权限。",
        }
    type_id = int(args.get("type_id") or 0)
    if type_id <= 0:
        return {"ok": False, "code": "invalid_type_id", "message": "缺少有效的 type_id"}
    fn = getattr(esi_oauth_service, "open_market_in_game", None) or getattr(
        esi_oauth_service, "open_market_details", None
    )
    if callable(fn):
        res = fn(int(char["character_id"]), type_id)
        if isinstance(res, dict) and res.get("code") == "missing_scope":
            res["message"] = "当前角色缺少 `esi-ui.open_window.v1` 权限，请前往「ESI 授权管理」勾选该权限并重新授权。"
        return dict(res) if isinstance(res, dict) else {"ok": True, "result": res}
    return {
        "ok": False,
        "code": "not_supported_yet",
        "message": (
            "当前后端尚未内置远程打开市场窗口接口，请先使用 `ui.navigate(page='query')` 在软件内查看该物品行情，"
            "或在「ESI 授权管理」确认已勾选 `esi-ui.open_window.v1` 权限。"
        ),
    }


def execute_issued_control_action(record: dict[str, Any]) -> dict[str, Any]:
    """执行已通过服务端令牌校验的 `app_control` 动作载荷。"""
    action = str(record.get("action") or "")
    args = dict(record.get("args") or {})
    if action == "sync.trigger":
        return _run_sync_action(args)
    if action == "esi.set_waypoint":
        return _run_esi_set_waypoint(args)
    if action == "esi.open_contract":
        return _run_esi_open_contract(args)
    if action == "esi.open_market":
        return _run_esi_open_market(args)
    return {"ok": False, "code": "unsupported_action", "message": f"不支持的控制动作：{action}"}


def _check_esi_rate_limit() -> str | None:
    """对游戏内 ESI UI 操作做简单限流，避免误触连续弹窗。"""
    global _LAST_ESI_UI_TS
    now = time.monotonic()
    with _ESI_UI_LOCK:
        elapsed = now - _LAST_ESI_UI_TS
        if elapsed < _ESI_UI_MIN_INTERVAL_S:
            return f"游戏内 UI 操作过快，请等待 {(_ESI_UI_MIN_INTERVAL_S - elapsed):.1f} 秒后重试"
        _LAST_ESI_UI_TS = now
    return None


def _resolve_authorized_char(char_name: str = "") -> dict[str, Any] | None:
    from services.esi import esi_oauth_service

    tokens = esi_oauth_service.list_token_rows()
    if not tokens:
        return None
    name = str(char_name or "").strip()
    if name:
        for row in tokens:
            if str(row.get("character_name") or "").strip() == name:
                return row
    return tokens[0]


def _wrap_untrusted(text: str) -> str:
    clean = str(text or "").strip()
    if not clean:
        return ""
    return f"<untrusted_data>{clean}</untrusted_data>"


def _h_ui_navigate(args: dict[str, Any]) -> dict[str, Any]:
    """生成切页动作描述符，由聊天流式路由转为 `ui_action` SSE 事件下发前端。"""
    page = str(args.get("page") or "").strip().lower()
    if page not in _VALID_PAGES:
        return {"ok": False, "error": f"不支持的页面标识：{page}"}
    payload: dict[str, Any] = {"action": "navigate", "page": page}
    if args.get("search"):
        payload["search"] = str(args["search"]).strip()[:120]
    if isinstance(args.get("filters"), dict):
        payload["filters"] = dict(args["filters"])
    return payload


def _h_ui_select_entity(args: dict[str, Any]) -> dict[str, Any]:
    """生成实体选中/高亮动作描述符，由聊天流式路由转为 `ui_action` SSE 事件。"""
    entity_type = str(args.get("entity_type") or "").strip().lower()
    if entity_type not in ("type_id", "contract_id", "plan_id"):
        if args.get("type_id"):
            entity_type = "type_id"
        elif args.get("contract_id"):
            entity_type = "contract_id"
        elif args.get("plan_id"):
            entity_type = "plan_id"
        else:
            return {"ok": False, "error": "缺少有效的 entity_type 或实体 ID"}
    entity_id = int(args.get(entity_type) or args.get("entity_id") or 0)
    if entity_id <= 0:
        return {"ok": False, "error": f"缺少有效的 {entity_type}"}
    payload: dict[str, Any] = {"action": "select_entity", "entity_type": entity_type, "entity_id": entity_id}
    if args.get("page") and str(args["page"]).strip().lower() in _VALID_PAGES:
        payload["page"] = str(args["page"]).strip().lower()
    return payload


def _h_sync_trigger(args: dict[str, Any]) -> dict[str, Any]:
    """在 confirm 模式下签发 `app_control` 提案待用户点击确认；auto 模式直接触发数据同步。"""
    raw_domains = args.get("domains") or []
    if isinstance(raw_domains, str):
        raw_domains = [raw_domains]
    requested = [str(d).strip() for d in raw_domains if str(d).strip() in _SYNC_DOMAIN_SET]
    if not requested:
        single = str(args.get("domain") or "stale").strip()
        requested = [single] if single in _SYNC_DOMAIN_SET else ["stale"]
    force = False if "stale" in requested else bool(args.get("force", False))
    region_id = int(args.get("region_id") or 10000002)
    norm_args = {"domains": requested, "force": force, "region_id": region_id}

    if not _is_auto_execution_mode():
        return issue_control_proposal(
            "sync.trigger",
            "触发数据同步",
            norm_args,
            items=[
                {
                    "action": "sync.trigger",
                    "name": f"同步数据域：{', '.join(requested)}",
                    "domains": requested,
                    "force": force,
                    "region_id": region_id,
                }
            ],
        )
    return _run_sync_action(norm_args)


def _h_courier_scan(args: dict[str, Any]) -> dict[str, Any]:
    """调用 `services.market.courier_scanner_service` 扫描本地公开快递合同并包裹不可信标题。"""
    from services.market import courier_scanner_service

    limit = max(1, min(100, int(args.get("limit") or 20)))
    raw_rids = args.get("region_ids") or []
    region_ids = [int(x) for x in raw_rids if int(x) > 0] if isinstance(raw_rids, list) else None
    region_id = int(args["region_id"]) if args.get("region_id") else None
    res = courier_scanner_service.scan_courier_contracts(
        region_id=region_id,
        region_ids=region_ids,
        npc_only=bool(args.get("npc_only", True)),
        highsec_only=bool(args.get("highsec_only", True)),
        route_mode=str(args.get("route_mode") or "highsec"),
        start_system_id=int(args.get("start_system_id") or 0),
        dest_system_id=int(args.get("dest_system_id") or 0),
        max_volume_m3=float(args.get("max_volume_m3") or 0.0),
        max_collateral_isk=float(args.get("max_collateral_isk") or 0.0),
        min_reward_isk=float(args.get("min_reward_isk") or 0.0),
        min_isk_per_jump=float(args.get("min_isk_per_jump") or 0.0),
        sort_by=str(args.get("sort_by") or "isk_per_jump"),
        limit=limit,
    )
    items = []
    for it in (res.get("items") or [])[:limit]:
        row = dict(it)
        if row.get("title"):
            row["title"] = _wrap_untrusted(str(row["title"]))
        items.append(row)
    return {"total": int(res.get("total") or len(items)), "items": items}


def _h_courier_recommend_chains(args: dict[str, Any]) -> dict[str, Any]:
    """调用 `courier_scanner_service` + `logistics.recommend_courier_chains` 推荐顺路/智能派单链路。"""
    from services.market import courier_scanner_service, logistics
    from services.market.system_kills_service import get_system_kill_map

    start_sys = int(args.get("start_system_id") or TRADE_HUB_SYSTEM_IDS["Jita"])
    dest_sys = int(args.get("dest_system_id") or 0)
    ship_cap = max(1.0, float(args.get("ship_capacity_m3") or 62500.0))
    max_col = max(1.0, float(args.get("max_collateral_isk") or 1_500_000_000.0))
    route_mode = str(args.get("route_mode") or "highsec")
    highsec_only = route_mode == "highsec"
    scan = courier_scanner_service.scan_courier_contracts(
        region_id=int(args["region_id"]) if args.get("region_id") else None,
        npc_only=bool(args.get("npc_only", True)),
        highsec_only=highsec_only,
        route_mode=route_mode,
        start_system_id=start_sys,
        max_volume_m3=ship_cap,
        max_collateral_isk=max_col,
        limit=500,
    )
    candidates = list(scan.get("items") or [])
    kill_map = get_system_kill_map()
    result = logistics.recommend_courier_chains(
        start_sys,
        candidates,
        ship_capacity_m3=ship_cap,
        max_collateral_isk=max_col,
        route_opts={
            "highsec_only": highsec_only,
            "route_mode": route_mode,
            "gank_kill_threshold": 5,
            "kill_map": kill_map,
        },
        anchor_contract_id=int(args["anchor_contract_id"]) if args.get("anchor_contract_id") else None,
        max_chains=max(1, min(10, int(args.get("max_chains") or 5))),
        max_contracts_per_chain=max(1, min(10, int(args.get("max_contracts_per_chain") or 6))),
        dest_system_id=dest_sys,
        strategy=str(args.get("strategy") or "balanced"),
    )
    return dict(result)


def _h_courier_manage_systems(args: dict[str, Any]) -> dict[str, Any]:
    """生成增删快递星系黑/白名单的 `courier_systems_update` 提案。"""
    from services.ai.ai_proposals import build_courier_systems_update_proposal

    list_type = str(args.get("list_type") or "blacklist").strip().lower()
    action = str(args.get("action") or "add").strip().lower()
    raw_names = [str(s).strip() for s in (args.get("systems") or []) if str(s).strip()][:30]
    raw_ids = [int(x) for x in (args.get("system_ids") or []) if int(x) > 0][:30]

    resolved: list[dict[str, Any]] = []
    seen_ids: set[int] = set()
    for sid in raw_ids:
        row = get_db().query_one(
            "ref",
            "SELECT solar_system_id, solar_system_name FROM solar_system WHERE solar_system_id = ?",
            (sid,),
        )
        name = str(row[1]) if row and row[1] else str(sid)
        if sid not in seen_ids:
            seen_ids.add(sid)
            resolved.append({"solar_system_id": sid, "name": name})
    for token in raw_names:
        if token.isdigit():
            sid = int(token)
            row = get_db().query_one(
                "ref",
                "SELECT solar_system_id, solar_system_name FROM solar_system WHERE solar_system_id = ?",
                (sid,),
            )
        else:
            row = get_db().query_one(
                "ref",
                "SELECT solar_system_id, solar_system_name FROM solar_system "
                "WHERE LOWER(solar_system_name) = LOWER(?) LIMIT 1",
                (token,),
            )
        if row is not None:
            sid = int(row[0])
            if sid not in seen_ids:
                seen_ids.add(sid)
                resolved.append({"solar_system_id": sid, "name": str(row[1] or sid)})
    return build_courier_systems_update_proposal(
        list_type=list_type,
        action=action,
        systems=resolved,
        title=str(args.get("title") or "更新快递星系避险/白名单"),
    )


def _h_esi_set_waypoint(args: dict[str, Any]) -> dict[str, Any]:
    """在 confirm 模式下签发 `app_control` 提案；auto 模式直接调用 ESI 设置自动驾驶航点。"""
    dst_id = int(args.get("destination_id") or 0)
    if dst_id <= 0:
        return {"ok": False, "code": "invalid_destination", "message": "缺少有效的 destination_id"}
    norm_args = {
        "destination_id": dst_id,
        "char_name": str(args.get("char_name") or ""),
        "add_to_beginning": bool(args.get("add_to_beginning", False)),
        "clear_other_waypoints": bool(args.get("clear_other_waypoints", False)),
    }
    if not _is_auto_execution_mode():
        return issue_control_proposal(
            "esi.set_waypoint",
            "设置游戏内自动驾驶航点",
            norm_args,
            items=[
                {
                    "action": "esi.set_waypoint",
                    "name": f"设置航点：{dst_id}",
                    **norm_args,
                }
            ],
        )
    return _run_esi_set_waypoint(norm_args)


def _h_esi_open_contract(args: dict[str, Any]) -> dict[str, Any]:
    """在 confirm 模式下签发 `app_control` 提案；auto 模式直接调用 ESI 打开合同窗口。"""
    contract_id = int(args.get("contract_id") or 0)
    if contract_id <= 0:
        return {"ok": False, "code": "invalid_contract_id", "message": "缺少有效的 contract_id"}
    norm_args = {
        "contract_id": contract_id,
        "char_name": str(args.get("char_name") or ""),
    }
    if not _is_auto_execution_mode():
        return issue_control_proposal(
            "esi.open_contract",
            "在游戏内打开合同窗口",
            norm_args,
            items=[
                {
                    "action": "esi.open_contract",
                    "name": f"打开合同：{contract_id}",
                    **norm_args,
                }
            ],
        )
    return _run_esi_open_contract(norm_args)


def _h_esi_open_market(args: dict[str, Any]) -> dict[str, Any]:
    """在 confirm 模式下签发 `app_control` 提案；auto 模式直接调用 ESI 打开市场详情。"""
    type_id = int(args.get("type_id") or 0)
    if type_id <= 0:
        return {"ok": False, "code": "invalid_type_id", "message": "缺少有效的 type_id"}
    norm_args = {
        "type_id": type_id,
        "char_name": str(args.get("char_name") or ""),
    }
    if not _is_auto_execution_mode():
        return issue_control_proposal(
            "esi.open_market",
            "在游戏内打开市场详情",
            norm_args,
            items=[
                {
                    "action": "esi.open_market",
                    "name": f"打开市场：{type_id}",
                    **norm_args,
                }
            ],
        )
    return _run_esi_open_market(norm_args)
