"""统一多空间市场源流式同步引擎：ETag/304 跳过、order_id 去重聚合、403/404 熔断与 WAL 短事务写库。"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

from core.logger import log
from services.infra.database_manager import get_db
from services.infra.schema_migrations_mkt_bp import SOURCE_MARKET_PRICES_DDL
from services.market.market_source_registry import (
    STRUCTURE_MARKET_SCOPE,
    get_source,
    is_builtin_region_source,
    resolve_source_id,
)

ESI_BASE = "https://esi.evetech.net/latest"
ERROR_LIMIT_THRESHOLD = 20


def aggregate_orders_page(
    agg: dict[int, list[float]],
    orders: list[dict[str, Any]],
    *,
    filter_location_id: int | None = None,
    seen_order_ids: set[int] | None = None,
) -> int:
    """流式将一页 ESI 订单聚合进内存 `agg[type_id] = [buy_max, sell_min, buy_vol, sell_vol]`。

    - 若提供 `filter_location_id`（用于 `npc_station`），严格过滤买/卖单均 `location_id == filter_location_id`；
    - 若提供 `seen_order_ids`，按 `order_id` 去重，防范分页跨越 5 分钟缓存边界导致重复统计。
    """
    accepted = 0
    for order in orders:
        if not isinstance(order, dict):
            continue
        oid = int(order.get("order_id") or 0)
        if seen_order_ids is not None and oid > 0:
            if oid in seen_order_ids:
                continue
            seen_order_ids.add(oid)
        if filter_location_id is not None and int(order.get("location_id") or 0) != int(filter_location_id):
            continue
        tid = int(order.get("type_id") or 0)
        price = float(order.get("price") or 0.0)
        vol = int(order.get("volume_remain") or 0)
        if tid <= 0 or price <= 0 or vol <= 0:
            continue
        entry = agg.get(tid)
        if entry is None:
            entry = [0.0, 0.0, 0.0, 0.0]
            agg[tid] = entry
        if order.get("is_buy_order"):
            if price > entry[0]:
                entry[0] = price
            entry[2] += vol
        else:
            if entry[1] == 0.0 or price < entry[1]:
                entry[1] = price
            entry[3] += vol
        accepted += 1
    return accepted


def _is_not_expired(expires_at: str) -> bool:
    if not expires_at:
        return False
    try:
        dt = parsedate_to_datetime(expires_at)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt > datetime.now(UTC)
    except Exception:
        try:
            dt = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=UTC)
            return dt > datetime.now(UTC)
        except Exception:
            log.debug("解析市场源 expires_at 失败: %s", expires_at, exc_info=True)
            return False


def _update_source_state(
    source_id: str,
    *,
    status: str,
    last_error: str = "",
    etag: str | None = None,
    expires_at: str | None = None,
    last_sync_at: str | None = None,
    disable_auto_sync: bool = False,
) -> None:
    updates = ["status = ?", "last_error = ?"]
    params: list[Any] = [status, last_error]
    if etag is not None:
        updates.append("etag = ?")
        params.append(etag)
    if expires_at is not None:
        updates.append("expires_at = ?")
        params.append(expires_at)
    if last_sync_at is not None:
        updates.append("last_sync_at = ?")
        params.append(last_sync_at)
    if disable_auto_sync:
        updates.append("auto_sync = 0")
    params.append(source_id)
    with get_db().connect("user") as conn:
        conn.execute(f"UPDATE market_sources SET {', '.join(updates)} WHERE source_id = ?", tuple(params))
        conn.commit()


def _write_source_prices_tx(source_id: str, agg: dict[int, list[float]], updated_at: str) -> int:
    """单源 WAL 短事务串行写入聚合摘要表（绝不落盘全量原始盘口）。"""
    rows = [(source_id, int(tid), float(v[0]), float(v[1]), int(v[2]), int(v[3]), updated_at) for tid, v in agg.items()]
    with get_db().connect("mkt") as conn:
        conn.execute(SOURCE_MARKET_PRICES_DDL)
        conn.execute("DELETE FROM source_market_prices WHERE source_id = ?", (source_id,))
        if rows:
            conn.executemany(
                "INSERT INTO source_market_prices "
                "(source_id, type_id, buy_price, sell_price, buy_volume, sell_volume, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
        conn.commit()
    return len(rows)


async def _fetch_esi_page(
    session: Any,
    url: str,
    *,
    headers: dict[str, str],
) -> tuple[int, Any, dict[str, str]]:
    async with session.get(url, headers=headers) as resp:
        resp_headers = {str(k): str(v) for k, v in resp.headers.items()}
        if resp.status == 304:
            return 304, None, resp_headers
        if resp.status == 200:
            return 200, await resp.json(), resp_headers
        return int(resp.status), None, resp_headers


async def _update_source_state_async(
    source_id: str,
    *,
    status: str,
    last_error: str = "",
    etag: str | None = None,
    expires_at: str | None = None,
    last_sync_at: str | None = None,
    disable_auto_sync: bool = False,
) -> None:
    await asyncio.to_thread(
        _update_source_state,
        source_id,
        status=status,
        last_error=last_error,
        etag=etag,
        expires_at=expires_at,
        last_sync_at=last_sync_at,
        disable_auto_sync=disable_auto_sync,
    )


def _publish_source_prices_updated(source_id: str, rows: int) -> None:
    """写盘成功后失效评分缓存并广播价格更新事件。"""
    from services.infra.event_bus import EVENT_PRICES_UPDATED, get_event_bus
    from services.market import scoring_service

    scoring_service.invalidate_cache()
    get_event_bus().publish(EVENT_PRICES_UPDATED, {"source_id": source_id, "rows": rows})


async def sync_market_source_async(source_id: str, *, force: bool = False) -> dict[str, Any]:
    """异步流式同步单个自定义市场源，含 ETag/Expires 跳过、403/404 熔断与 Error-Limit 退避。"""
    import aiohttp

    norm = resolve_source_id(source_id)
    is_builtin, _rid = is_builtin_region_source(norm)
    if is_builtin:
        return {"ok": True, "source_id": norm, "skipped": True, "reason": "builtin_managed"}

    src = await asyncio.to_thread(get_source, norm)
    if src is None:
        return {"ok": False, "source_id": norm, "error": "市场源不存在"}

    if not force and _is_not_expired(src.get("expires_at", "")):
        return {"ok": True, "source_id": norm, "skipped": True, "reason": "not_expired"}

    kind = src["kind"]
    filter_loc: int | None = None
    headers: dict[str, str] = {"Accept": "application/json"}
    if src.get("etag") and not force:
        headers["If-None-Match"] = src["etag"]

    if kind == "structure":
        char_id = src.get("character_id")
        if not char_id:
            await _update_source_state_async(
                norm, status="auth_error", last_error="玩家堡垒未绑定抓取角色", disable_auto_sync=True
            )
            return {"ok": False, "source_id": norm, "status": "auth_error", "error": "玩家堡垒未绑定抓取角色"}
        from services.esi import esi_oauth_tokens

        try:
            token, _cid, _char_name = await esi_oauth_tokens.get_valid_access_token(int(char_id))
        except Exception as exc:
            await _update_source_state_async(
                norm, status="auth_error", last_error=f"绑定角色 Token 失效或未授权: {exc}", disable_auto_sync=True
            )
            return {"ok": False, "source_id": norm, "status": "auth_error", "error": str(exc)}
        if not token:
            await _update_source_state_async(
                norm, status="auth_error", last_error="绑定角色 Token 失效或未授权", disable_auto_sync=True
            )
            return {"ok": False, "source_id": norm, "status": "auth_error", "error": "绑定角色 Token 失效或未授权"}
        granted_scopes = esi_oauth_tokens._extract_granted_scopes(token)
        if STRUCTURE_MARKET_SCOPE not in granted_scopes:
            await _update_source_state_async(
                norm,
                status="auth_error",
                last_error=f"绑定角色缺少 {STRUCTURE_MARKET_SCOPE} 授权",
                disable_auto_sync=True,
            )
            return {"ok": False, "source_id": norm, "status": "auth_error", "error": f"缺少 {STRUCTURE_MARKET_SCOPE}"}
        headers["Authorization"] = f"Bearer {token}"
        base_url = f"{ESI_BASE}/markets/structures/{int(src['location_id'])}/"
    else:
        base_url = f"{ESI_BASE}/markets/{int(src['region_id'])}/orders/?order_type=all"
        if kind == "npc_station":
            filter_loc = int(src["location_id"])

    agg: dict[int, list[float]] = {}
    seen_ids: set[int] = set()
    new_etag = src.get("etag", "")
    new_expires = src.get("expires_at", "")
    timeout = aiohttp.ClientTimeout(total=30)

    try:
        async with aiohttp.ClientSession(trust_env=True, timeout=timeout) as session:
            page_sep = "&" if "?" in base_url else "?"
            status, body, rheaders = await _fetch_esi_page(session, f"{base_url}{page_sep}page=1", headers=headers)
            remain_raw = rheaders.get("X-ESI-Error-Limit-Remain") or rheaders.get("x-esi-error-limit-remain")
            if remain_raw is not None and int(remain_raw) < ERROR_LIMIT_THRESHOLD:
                msg = f"ESI Error-Limit 过低 ({remain_raw})，已触发保护退避"
                await _update_source_state_async(norm, status="stale", last_error=msg)
                return {"ok": False, "source_id": norm, "status": "stale", "error": msg}
            if status == 304:
                now_iso = datetime.now(UTC).isoformat(timespec="seconds")
                await _update_source_state_async(
                    norm,
                    status="ok",
                    last_error="",
                    expires_at=rheaders.get("Expires", new_expires),
                    last_sync_at=now_iso,
                )
                return {"ok": True, "source_id": norm, "not_modified": True, "rows": 0}
            if status == 403:
                await _update_source_state_async(
                    norm,
                    status="auth_error",
                    last_error="HTTP 403 无停靠/市场访问权限，已熔断自动同步",
                    disable_auto_sync=True,
                )
                return {"ok": False, "source_id": norm, "status": "auth_error", "error": "HTTP 403"}
            if status == 404:
                await _update_source_state_async(
                    norm,
                    status="not_found",
                    last_error="HTTP 404 堡垒或星域不存在，已熔断自动同步",
                    disable_auto_sync=True,
                )
                return {"ok": False, "source_id": norm, "status": "not_found", "error": "HTTP 404"}
            if status != 200 or not isinstance(body, list):
                msg = f"ESI 返回异常状态码 HTTP {status}"
                await _update_source_state_async(norm, status="stale", last_error=msg)
                return {"ok": False, "source_id": norm, "status": "stale", "error": msg}

            new_etag = rheaders.get("ETag") or rheaders.get("etag") or ""
            new_expires = rheaders.get("Expires") or rheaders.get("expires") or ""
            total_pages = max(1, int(rheaders.get("X-Pages") or rheaders.get("x-pages") or 1))
            aggregate_orders_page(agg, body, filter_location_id=filter_loc, seen_order_ids=seen_ids)
            del body

            for page in range(2, total_pages + 1):
                p_headers = {k: v for k, v in headers.items() if k != "If-None-Match"}
                p_status, p_body, p_rheaders = await _fetch_esi_page(
                    session, f"{base_url}{page_sep}page={page}", headers=p_headers
                )
                p_remain = p_rheaders.get("X-ESI-Error-Limit-Remain") or p_rheaders.get("x-esi-error-limit-remain")
                if p_remain is not None and int(p_remain) < ERROR_LIMIT_THRESHOLD:
                    msg = f"ESI Error-Limit 过低 ({p_remain})，中止后续分页"
                    await _update_source_state_async(norm, status="stale", last_error=msg)
                    return {"ok": False, "source_id": norm, "status": "stale", "error": msg}
                if p_status == 200 and isinstance(p_body, list):
                    aggregate_orders_page(agg, p_body, filter_location_id=filter_loc, seen_order_ids=seen_ids)
                    del p_body
                else:
                    msg = f"第 {page}/{total_pages} 页拉取失败 HTTP {p_status}，保留旧数据"
                    await _update_source_state_async(norm, status="stale", last_error=msg)
                    return {"ok": False, "source_id": norm, "status": "stale", "error": msg}
    except Exception as exc:
        log.warning("同步市场源失败 source_id=%s: %s", norm, exc)
        await _update_source_state_async(norm, status="stale", last_error=str(exc))
        return {"ok": False, "source_id": norm, "status": "stale", "error": str(exc)}

    now_iso = datetime.now(UTC).isoformat(timespec="seconds")
    written = await asyncio.to_thread(_write_source_prices_tx, norm, agg, now_iso)
    await _update_source_state_async(
        norm, status="ok", last_error="", etag=new_etag, expires_at=new_expires, last_sync_at=now_iso
    )
    await asyncio.to_thread(_publish_source_prices_updated, norm, written)
    return {"ok": True, "source_id": norm, "rows": written, "updated_at": now_iso}


def sync_market_source(source_id: str, *, force: bool = False) -> dict[str, Any]:
    """同步包装函数，供非 async 调用方触发单源刷新。"""
    return asyncio.run(sync_market_source_async(source_id, force=force))
