"""ESI 角色技能/增效体导入、全角色钱包挂单同步及游戏内 UI 交互动作服务。"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Any

from core.char_settings_common import apply_skill_queue_finished
from core.logger import log
from services.esi import esi_oauth_resources as _rs
from services.esi import esi_oauth_scopes as _sc
from services.esi import esi_oauth_tokens as _tk
from services.infra.database_manager import get_db

from .esi_oauth_scopes import _TIMEOUT, EsiAuthRevoked, EsiScopeMissing, _utc_now

_get_json = _rs._get_json


def _resolve_skill_names(skill_ids: list[int]) -> dict[int, str]:
    if not skill_ids:
        return {}
    from services.infra.name_resolver import resolve_item_names_batch

    conn = get_db().direct_connect("ref")
    try:
        return resolve_item_names_batch(conn, skill_ids)
    finally:
        conn.close()


async def _import_async(
    character_name: str | None,
    *,
    force_browser: bool = False,
    requested_scopes: Sequence[str] | None = None,
    cancel_event: threading.Event | None = None,
    on_stage: Callable[[str], None] | None = None,
    decouple_skills: bool = False,
) -> dict[str, Any]:
    from services.esi.client import APIClient

    async with APIClient(timeout=30) as client:
        access, char_id, resolved_name = await _tk._obtain_token(
            client,
            character_name,
            force_browser=force_browser,
            requested_scopes=requested_scopes,
            cancel_event=cancel_event,
            on_stage=on_stage,
        )
        if on_stage is not None:
            on_stage("syncing_skills")
        base = f"{_sc.ESI_BASE}/characters/{char_id}"
        try:
            skills_raw = await _get_json(client, f"{base}/skills/", access) or {}
            queue_raw = await _get_json(client, f"{base}/skillqueue/", access) or []
            implants_raw = await _get_json(client, f"{base}/implants/", access) or []
        except Exception as exc:
            if not decouple_skills:
                raise
            log.warning("ESI 令牌已保存，但技能/增效体同步失败 char_id=%s: %s", char_id, exc)
            return {
                "character_id": char_id,
                "character_name": resolved_name,
                "skills": {},
                "implants": [],
                "token_saved": True,
                "skills_synced": False,
                "skills_error": str(exc),
            }

    levels: dict[int, int] = {}
    for entry in skills_raw.get("skills", []) if isinstance(skills_raw, dict) else []:
        skill_id = int(entry.get("skill_id") or 0)
        if skill_id:
            levels[skill_id] = int(entry.get("active_skill_level") or entry.get("trained_skill_level") or 0)

    if isinstance(queue_raw, list):
        levels = apply_skill_queue_finished(levels, queue_raw, _utc_now())

    names = _resolve_skill_names(list(levels))
    esi_skills = {name: levels[sid] for sid, name in names.items() if not name.isdigit()}
    implants = [int(t) for t in implants_raw if isinstance(t, int)] if isinstance(implants_raw, list) else []
    return {
        "character_id": char_id,
        "character_name": resolved_name,
        "skills": esi_skills,
        "implants": implants,
        "token_saved": True,
        "skills_synced": True,
        "skills_error": "",
    }


def import_character_esi_payload(
    character_name: str | None = None,
    *,
    force_browser: bool = False,
    requested_scopes: Sequence[str] | None = None,
    cancel_event: threading.Event | None = None,
    on_stage: Callable[[str], None] | None = None,
    decouple_skills: bool = False,
) -> dict[str, Any]:
    """同步入口：从 ESI 获取单个角色的技能与增效体（有绑定且非强制浏览器则静默刷新）。

    返回 ``{character_id, character_name, skills: {中文技能名: 等级}, implants: [type_id]}``。
    """

    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(
            _import_async(
                character_name,
                force_browser=force_browser,
                requested_scopes=requested_scopes,
                cancel_event=cancel_event,
                on_stage=on_stage,
                decouple_skills=decouple_skills,
            )
        )
    finally:
        loop.close()
        try:
            get_db().close_thread_connections()
        except Exception:
            log.debug("ESI 导入回收线程 DB 连接失败", exc_info=True)


def _map_order(raw: dict[str, Any], char_id: int) -> dict[str, Any]:
    """ESI 订单对象映射为 `open_orders` 记录；`is_buy_order` 缺失代表卖单（0）。"""
    return {
        "order_id": int(raw.get("order_id") or 0),
        "is_buy": 1 if raw.get("is_buy_order") else 0,
        "price": float(raw.get("price") or 0.0),
        "volume_total": int(raw.get("volume_total") or 0),
        "volume_remain": int(raw.get("volume_remain") or 0),
        "location_id": int(raw.get("location_id") or 0),
        "location_name": "",
        "type_id": int(raw.get("type_id") or 0),
        "type_name": "",
        "issued": str(raw.get("issued") or ""),
        "duration": int(raw.get("duration") or 0),
        "char_id": int(char_id),
        "is_corp": 1 if raw.get("is_corporation") else 0,
        "escrow": float(raw.get("escrow") or 0.0),
        "unit_cost": 0.0,
    }


def _fill_order_names(records: list[dict[str, Any]]) -> None:
    """用本地 reference.db 批量补齐挂单的 `type_name` 与 NPC 空间站 `location_name`。"""
    if not records:
        return
    from services.infra.name_resolver import resolve_item_names_batch, resolve_stations_by_ids

    type_ids = sorted({int(r["type_id"]) for r in records if int(r.get("type_id") or 0) > 0})
    loc_ids = {int(r["location_id"]) for r in records if 0 < int(r.get("location_id") or 0) < 1_000_000_000_000}

    type_names: dict[int, str] = {}
    if type_ids:
        try:
            conn = get_db().direct_connect("ref")
            try:
                type_names = resolve_item_names_batch(conn, type_ids)
            finally:
                conn.close()
        except Exception:
            log.debug("ESI 挂单补齐物品名失败", exc_info=True)

    station_names: dict[int, tuple[str, str]] = {}
    if loc_ids:
        try:
            station_names = resolve_stations_by_ids(loc_ids)
        except Exception:
            log.debug("ESI 挂单补齐空间站名失败", exc_info=True)

    for rec in records:
        tid = int(rec.get("type_id") or 0)
        lid = int(rec.get("location_id") or 0)
        if tid in type_names and not str(type_names[tid]).isdigit():
            rec["type_name"] = str(type_names[tid])
        if lid in station_names:
            rec["location_name"] = str(station_names[lid][0] or "")


def _is_npc_corporation(corp_id: int) -> bool:
    """判断是否为 CCP NPC 军团（ID 区间 1,000,000 ~ 1,999,999），NPC 军团无可读军团钱包。"""
    cid = int(corp_id or 0)
    return 1_000_000 <= cid < 2_000_000


async def _sync_wallets_and_orders_async(
    include_corp: bool,
    progress_cb: Any = None,
    should_stop: Any = None,
) -> dict[str, Any]:
    from services.esi.client import APIClient

    def _stopped() -> bool:
        return bool(should_stop and should_stop())

    rows = _tk.list_token_rows()
    if not rows:
        raise RuntimeError("还没有绑定任何角色 —— 请先在人物设置里「从 ESI 添加角色」")

    corp_seen: set[int] = set()
    corp_total = 0.0
    orders: list[dict[str, Any]] = []
    groups: set[tuple[int, int]] = set()
    char_errors: list[str] = []
    corp_errors: dict[int, str] = {}
    personal_wallet_total = 0.0
    ok_chars = 0
    total = len(rows)
    base = _sc.ESI_BASE

    async with APIClient(timeout=30) as client:
        for idx, row in enumerate(rows, start=1):
            if _stopped():
                break
            name = str(row.get("character_name") or "")
            if callable(progress_cb):
                progress_cb(idx - 1, total, f"正在同步角色 ({idx}/{total}): {name}")
            try:
                access, char_id, _char_name = await _tk._obtain_token(
                    client,
                    name,
                    force_browser=False,
                    allow_browser=False,
                )
                wallet = await _get_json(
                    client,
                    f"{base}/characters/{int(char_id)}/wallet/",
                    access,
                    scope_hint="钱包",
                )
                char_orders = await _get_json(
                    client,
                    f"{base}/characters/{int(char_id)}/orders/",
                    access,
                    scope_hint="挂单",
                )
            except (EsiAuthRevoked, EsiScopeMissing) as exc:
                char_errors.append(f"{name}：{exc}")
                continue
            except Exception as exc:
                log.exception("ESI 同步角色失败 name=%s", name)
                char_errors.append(f"{name}：{exc}")
                continue

            ok_chars += 1
            personal_wallet_total += float(wallet or 0.0)
            orders.extend(_map_order(o, int(char_id)) for o in (char_orders or []) if isinstance(o, dict))
            groups.add((int(char_id), 0))
            groups.add((int(char_id), 1))

            if not include_corp or _stopped():
                continue
            try:
                detail = await _get_json(client, f"{base}/characters/{int(char_id)}/", access)
                corp_id = int((detail or {}).get("corporation_id") or 0)
                if corp_id and not _is_npc_corporation(corp_id) and corp_id not in corp_seen:
                    try:
                        corp_rows = await _get_json(
                            client,
                            f"{base}/corporations/{corp_id}/wallets/",
                            access,
                            scope_hint="军团钱包",
                        )
                        corp_total += float(sum(float(d.get("balance") or 0.0) for d in (corp_rows or [])))
                        corp_seen.add(corp_id)
                        corp_errors.pop(corp_id, None)
                    except EsiScopeMissing:
                        if corp_id not in corp_seen:
                            corp_errors[corp_id] = (
                                f"{name} 的军团钱包：读不到（缺授权，或该角色没有军团会计权限）——"
                                f"先在人物设置里重新授权一次；仍失败就是角色权限不够"
                            )
                    except EsiAuthRevoked as exc:
                        if corp_id not in corp_seen:
                            corp_errors[corp_id] = f"{name} 的军团钱包：{exc}"
            except Exception as exc:
                log.exception("ESI 军团钱包拉取失败 name=%s", name)
                corp_errors[-(int(char_id) or idx)] = f"{name} 的军团钱包：{exc}"

    errors = [*char_errors, *corp_errors.values()]

    if _stopped():
        return {
            "ok": False,
            "cancelled": True,
            "chars": ok_chars,
            "orders_count": 0,
            "wallet_total": None,
            "personal_wallet_total": None,
            "corp_total": None,
            "include_corp": include_corp,
            "errors": errors,
        }

    if not ok_chars:
        raise RuntimeError("；".join(errors) or "没有可同步的角色")

    personal_ok = len(char_errors) == 0 and ok_chars > 0
    if personal_ok:
        p_val = round(personal_wallet_total, 2)
        c_val = round(corp_total, 2) if (include_corp and corp_seen) else 0.0
        effective_personal: float | None = p_val
        effective_corp: float | None = c_val
        effective_total: float | None = round(p_val + c_val, 2)
    else:
        effective_personal = None
        effective_corp = None
        effective_total = None

    return {
        "orders": orders,
        "groups": groups,
        "wallet_total": effective_total,
        "personal_wallet_total": effective_personal,
        "corp_total": effective_corp,
        "include_corp": include_corp,
        "chars": ok_chars,
        "errors": errors,
    }


def sync_all_characters_wallet_and_orders(
    include_corp: bool | None = None,
    progress_cb: Any = None,
    should_stop: Any = None,
) -> dict[str, Any]:
    """同步全部已绑定 ESI 角色的钱包余额（可选含军团钱包）与未结挂单并覆盖落库。

    返回 ``{ok, chars, orders_count, wallet_total, personal_wallet_total, corp_total, include_corp, errors}``。
    当任一角色个人钱包失败时，`wallet_total` 置为 None 且不覆写本地钱包余额；
    军团钱包失败或角色无权限时不阻塞个人钱包落库，并在 `errors` 中返回告警。
    """
    from services.infra import query_dashboard_service, user_settings
    from services.storage import asset_snapshot_service

    effective_include_corp = (
        bool(user_settings.get_include_corp_wallet()) if include_corp is None else bool(include_corp)
    )

    loop = asyncio.new_event_loop()
    try:
        payload = loop.run_until_complete(
            _sync_wallets_and_orders_async(effective_include_corp, progress_cb, should_stop)
        )
    finally:
        loop.close()

    if payload.get("cancelled"):
        return payload

    records = [r for r in (payload.get("orders") or []) if int(r.get("order_id") or 0) > 0]
    _fill_order_names(records)
    groups: set[tuple[int, int]] = set(payload.get("groups") or set())
    bridge_res: dict[str, Any] = {}
    if groups:
        from services.storage import order_inventory_bridge

        old_orders = query_dashboard_service.snapshot_orders()
        char_ids = {int(cid) for cid, _ in groups if int(cid) > 0}
        try:
            bridge_res = order_inventory_bridge.reconcile_orders_with_trade_hangar(
                old_orders,
                records,
                char_ids=char_ids or None,
                source="esi",
            )
        except Exception:
            log.warning("ESI 挂单与商业机库桥接对账失败", exc_info=True)
            bridge_res = {}
        # 含 (0, 0) 以清理旧版无归属历史行
        query_dashboard_service.replace_order_groups(groups | {(0, 0)}, records)
        events = bridge_res.get("events") or []
        if events:
            query_dashboard_service.write_order_events(events)

    wallet_total = payload.get("wallet_total")
    personal_wallet_total = payload.get("personal_wallet_total")
    corp_total = payload.get("corp_total")
    if wallet_total is not None:
        asset_snapshot_service.set_wallet_balance(float(wallet_total))
        asset_snapshot_service.set_wallet_breakdown(
            personal=personal_wallet_total,
            corp=(corp_total if effective_include_corp else 0.0),
        )
        try:
            asset_snapshot_service.record_snapshot(wallet=float(wallet_total))
        except Exception:
            log.warning("ESI 钱包同步后记录资产快照失败", exc_info=True)
    elif bridge_res.get("events"):
        try:
            asset_snapshot_service.record_snapshot()
        except Exception:
            log.warning("ESI 挂单成交后刷新资产快照失败", exc_info=True)

    user_settings.set_esi_orders_synced_at(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    if callable(progress_cb):
        total = int(payload.get("chars") or 0)
        progress_cb(total, total, f"已同步 {total} 个角色 / {len(records)} 条挂单")
    return {
        "ok": True,
        "cancelled": False,
        "chars": int(payload.get("chars") or 0),
        "orders_count": len(records),
        "wallet_total": wallet_total,
        "personal_wallet_total": personal_wallet_total,
        "corp_total": corp_total,
        "include_corp": effective_include_corp,
        "need_sync_trade_hangar": bool(bridge_res.get("need_sync_trade_hangar")),
        "trade_hangar_id": bridge_res.get("trade_hangar_id"),
        "errors": list(payload.get("errors") or []),
    }


async def _open_contract_in_game_async(character_id: int, contract_id: int) -> dict[str, Any]:
    """调用 ESI `POST /ui/openwindow/contract/` 远程在游戏客户端弹出指定合同窗口。"""

    cid = int(contract_id)
    try:
        access_token, _, char_name = await _tk.get_valid_access_token(int(character_id))
    except EsiAuthRevoked:
        return {"ok": False, "code": "auth_revoked", "message": "ESI 授权已失效，请重新授权"}
    except Exception as exc:
        log.debug("获取角色授权令牌失败 character_id=%s: %s", character_id, exc)
        return {"ok": False, "code": "not_authorized", "message": f"未找到可用授权: {exc}"}

    url = f"{_sc.ESI_BASE}/ui/openwindow/contract/?contract_id={cid}"
    headers = {"Authorization": f"Bearer {access_token}"}
    try:
        import aiohttp

        from services.esi.client import GLOBAL_ESI_LIMITER

        await GLOBAL_ESI_LIMITER.acquire()
        async with aiohttp.ClientSession(trust_env=True, timeout=_TIMEOUT) as session:
            async with session.post(url, headers=headers) as resp:
                if resp.status in (200, 204):
                    return {
                        "ok": True,
                        "code": "ok",
                        "contract_id": cid,
                        "character_id": int(character_id),
                        "character_name": char_name,
                        "message": f"已向角色 {char_name} 发送游戏内打开合同 #{cid} 指令",
                    }
                body = await resp.text()
                if resp.status == 403:
                    return {
                        "ok": False,
                        "code": "missing_scope",
                        "status": 403,
                        "message": "当前角色缺少 esi-ui.open_window.v1 权限，请在 CCP 开发者后台勾选后重新授权角色",
                    }
                if resp.status == 401:
                    return {
                        "ok": False,
                        "code": "auth_revoked",
                        "status": 401,
                        "message": "ESI 令牌已失效，请重新授权角色",
                    }
                return {
                    "ok": False,
                    "code": "esi_error",
                    "status": resp.status,
                    "message": f"ESI 返回 HTTP {resp.status}: {body[:200]}",
                }
    except Exception as exc:
        log.warning("请求游戏内打开合同失败 character_id=%s contract_id=%s: %s", character_id, contract_id, exc)
        return {"ok": False, "code": "network_error", "message": f"请求游戏内打开合同失败: {exc}"}


def open_contract_in_game(character_id: int, contract_id: int) -> dict[str, Any]:
    """同步入口：调用 ESI 远程在 EVE 客户端打开指定合同窗口。"""
    return asyncio.run(_open_contract_in_game_async(character_id, contract_id))


async def _open_market_in_game_async(character_id: int, type_id: int) -> dict[str, Any]:
    """调用 ESI `POST /ui/openwindow/marketdetails/` 远程在游戏客户端弹出指定物品市场窗口。"""

    tid = int(type_id)
    try:
        access_token, _, char_name = await _tk.get_valid_access_token(int(character_id))
    except EsiAuthRevoked:
        msg = "ESI 授权已失效，请重新授权"
        return {"ok": False, "code": "auth_revoked", "message": msg, "error": msg}
    except Exception as exc:
        log.debug("获取角色授权令牌失败（打开市场）character_id=%s: %s", character_id, exc)
        msg = f"未找到可用授权: {exc}"
        return {"ok": False, "code": "not_authorized", "message": msg, "error": msg}

    url = f"{_sc.ESI_BASE}/ui/openwindow/marketdetails/?type_id={tid}"
    headers = {"Authorization": f"Bearer {access_token}"}
    try:
        import aiohttp

        from services.esi.client import GLOBAL_ESI_LIMITER

        await GLOBAL_ESI_LIMITER.acquire()
        async with aiohttp.ClientSession(trust_env=True, timeout=_TIMEOUT) as session:
            async with session.post(url, headers=headers) as resp:
                if resp.status in (200, 204):
                    return {
                        "ok": True,
                        "code": "ok",
                        "type_id": tid,
                        "character_id": int(character_id),
                        "character_name": char_name,
                        "message": f"已向角色 {char_name} 发送游戏内打开市场详情（#{tid}）指令",
                    }
                body = await resp.text()
                if resp.status == 403:
                    msg = "当前角色缺少 esi-ui.open_window.v1 权限，请在 CCP 开发者后台勾选后重新授权角色"
                    return {"ok": False, "code": "missing_scope", "status": 403, "message": msg, "error": msg}
                if resp.status == 401:
                    msg = "ESI 令牌已失效，请重新授权角色"
                    return {"ok": False, "code": "auth_revoked", "status": 401, "message": msg, "error": msg}
                msg = f"ESI 返回 HTTP {resp.status}: {body[:200]}"
                return {"ok": False, "code": "esi_error", "status": resp.status, "message": msg, "error": msg}
    except Exception as exc:
        log.warning("请求游戏内打开市场窗口失败 character_id=%s type_id=%s: %s", character_id, type_id, exc)
        msg = f"请求游戏内打开市场窗口失败: {exc}"
        return {"ok": False, "code": "network_error", "message": msg, "error": msg}


def open_market_in_game(character_id: int, type_id: int) -> dict[str, Any]:
    """同步入口：调用 ESI 远程在 EVE 客户端打开指定物品市场详情窗口。"""
    return asyncio.run(_open_market_in_game_async(character_id, type_id))


async def _set_autopilot_waypoint_async(
    character_id: int,
    destination_id: int,
    *,
    add_to_beginning: bool = False,
    clear_other_waypoints: bool = False,
) -> dict[str, Any]:
    """调用 ESI `POST /ui/autopilot/waypoint/` 远程设置角色自动驾驶航点。"""

    dst_id = int(destination_id)
    try:
        access_token, _, char_name = await _tk.get_valid_access_token(int(character_id))
    except EsiAuthRevoked:
        return {"ok": False, "code": "auth_revoked", "message": "ESI 授权已失效，请重新授权"}
    except Exception as exc:
        log.debug("获取角色授权令牌失败 character_id=%s: %s", character_id, exc)
        return {"ok": False, "code": "not_authorized", "message": f"未找到可用授权: {exc}"}

    url = f"{_sc.ESI_BASE}/ui/autopilot/waypoint/"
    params = {
        "destination_id": str(dst_id),
        "add_to_beginning": "true" if add_to_beginning else "false",
        "clear_other_waypoints": "true" if clear_other_waypoints else "false",
    }
    headers = {"Authorization": f"Bearer {access_token}"}
    try:
        import aiohttp

        from services.esi.client import GLOBAL_ESI_LIMITER

        await GLOBAL_ESI_LIMITER.acquire()
        async with aiohttp.ClientSession(trust_env=True, timeout=_TIMEOUT) as session:
            async with session.post(url, params=params, headers=headers) as resp:
                if resp.status in (200, 204):
                    return {
                        "ok": True,
                        "code": "ok",
                        "destination_id": dst_id,
                        "character_id": int(character_id),
                        "character_name": char_name,
                        "message": f"已为角色 {char_name} 设置航点 {dst_id}",
                    }
                body = await resp.text()
                if resp.status == 403:
                    return {
                        "ok": False,
                        "code": "missing_scope",
                        "status": 403,
                        "message": "当前角色缺少 esi-ui.write_waypoint.v1 权限，请在开发者后台勾选后重新授权角色",
                    }
                if resp.status == 401:
                    return {
                        "ok": False,
                        "code": "auth_revoked",
                        "status": 401,
                        "message": "ESI 令牌已失效，请重新授权角色",
                    }
                return {
                    "ok": False,
                    "code": "esi_error",
                    "status": resp.status,
                    "message": f"ESI 返回 HTTP {resp.status}: {body[:200]}",
                }
    except Exception as exc:
        log.warning("设置航点失败 character_id=%s destination_id=%s: %s", character_id, destination_id, exc)
        return {"ok": False, "code": "network_error", "message": f"设置航点失败: {exc}"}


def set_autopilot_waypoint(
    character_id: int,
    destination_id: int,
    *,
    add_to_beginning: bool = False,
    clear_other_waypoints: bool = False,
) -> dict[str, Any]:
    """同步入口：调用 ESI 远程为 EVE 客户端设置自动驾驶航点。"""
    return asyncio.run(
        _set_autopilot_waypoint_async(
            character_id,
            destination_id,
            add_to_beginning=add_to_beginning,
            clear_other_waypoints=clear_other_waypoints,
        )
    )


async def _get_character_location_async(character_id: int) -> dict[str, Any]:
    """调用 ESI `GET /characters/{character_id}/location/` 获取角色当前所在星系并补全本地名称与安等。"""

    cid = int(character_id)
    try:
        access_token, _, char_name = await _tk.get_valid_access_token(cid)
    except EsiAuthRevoked:
        return {"ok": False, "code": "auth_revoked", "message": "ESI 授权已失效，请重新授权"}
    except Exception as exc:
        log.debug("获取角色授权令牌失败 character_id=%s: %s", character_id, exc)
        return {"ok": False, "code": "not_authorized", "message": f"未找到可用授权: {exc}"}

    url = f"{_sc.ESI_BASE}/characters/{cid}/location/"
    headers = {"Authorization": f"Bearer {access_token}"}
    try:
        import aiohttp

        from services.esi.client import GLOBAL_ESI_LIMITER

        await GLOBAL_ESI_LIMITER.acquire()
        async with aiohttp.ClientSession(trust_env=True, timeout=_TIMEOUT) as session:
            async with session.get(url, headers=headers) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    sid = int((data or {}).get("solar_system_id") or 0)
                    sys_name = str(sid)
                    sec: float | None = None
                    if sid > 0:
                        row = get_db().query_one(
                            "ref",
                            "SELECT solar_system_name, security FROM solar_system WHERE solar_system_id = ?",
                            (sid,),
                        )
                        if row is not None:
                            sys_name = str(row["solar_system_name"] or sid)
                            sec = round(float(row["security"] or 0.0), 2)
                    return {
                        "ok": True,
                        "code": "ok",
                        "character_id": cid,
                        "character_name": char_name,
                        "solar_system_id": sid,
                        "solar_system_name": sys_name,
                        "security": sec,
                        "station_id": (data or {}).get("station_id"),
                        "structure_id": (data or {}).get("structure_id"),
                    }
                body = await resp.text()
                if resp.status == 403:
                    return {
                        "ok": False,
                        "code": "missing_scope",
                        "status": 403,
                        "message": "当前角色缺少 esi-location.read_location.v1 权限，请在开发者后台勾选后重新授权角色",
                    }
                if resp.status == 401:
                    return {
                        "ok": False,
                        "code": "auth_revoked",
                        "status": 401,
                        "message": "ESI 令牌已失效，请重新授权角色",
                    }
                return {
                    "ok": False,
                    "code": "esi_error",
                    "status": resp.status,
                    "message": f"ESI 返回 HTTP {resp.status}: {body[:200]}",
                }
    except Exception as exc:
        log.warning("获取角色位置失败 character_id=%s: %s", cid, exc)
        return {"ok": False, "code": "network_error", "message": f"获取角色位置失败: {exc}"}


def get_character_location(character_id: int) -> dict[str, Any]:
    """同步入口：获取角色当前所在星系 ID、名称与安全等级。"""
    return asyncio.run(_get_character_location_async(character_id))
