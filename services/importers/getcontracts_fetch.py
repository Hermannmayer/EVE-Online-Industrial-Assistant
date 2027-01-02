"""公开合同 ESI 分页拉取、物品明细、竞拍出价与发单人名称解析实现。"""

from __future__ import annotations

import asyncio
import inspect
from collections.abc import Callable
from datetime import UTC, datetime

import aiohttp

from core.constants import TRADE_HUB_IDS
from core.logger import log
from services.esi.client import GLOBAL_ESI_LIMITER, APIClient

ESI_BASE_URL = "https://esi.evetech.net/latest"
TRADE_REGIONS = list(TRADE_HUB_IDS.items())


def _parse_x_pages(headers: object) -> int:
    """安全解析 HTTP 响应头中的 X-Pages，兼容大小写与异常值。"""
    if not headers or not hasattr(headers, "get"):
        return 1
    raw = headers.get("X-Pages")
    if raw is None:
        raw = headers.get("x-pages")
    try:
        return max(1, int(str(raw).strip()))
    except (TypeError, ValueError):
        return 1


async def _fetch_contract_pages_detailed(
    session,
    region_id: int,
    *,
    should_stop: Callable[[], bool] | None = None,
) -> tuple[list[dict], bool]:
    """拉取一个区域的全部公开合同（分页），支持取消中断与失败早退。

    兼容 aiohttp.ClientSession 与 services.esi.client.APIClient。
    Returns:
        (contracts, complete)：complete=False 表示列表拉取不完整或已取消。
    """
    if should_stop is not None and should_stop():
        return [], False
    all_contracts: list[dict] = []
    complete = True
    url = f"{ESI_BASE_URL}/contracts/public/{region_id}/"
    has_fetch_state = isinstance(session, APIClient) or inspect.iscoroutinefunction(
        getattr(session, "fetch_state", None)
    )
    has_fetch_raw = inspect.iscoroutinefunction(getattr(session, "fetch_raw", None))
    is_api_client = has_fetch_state or has_fetch_raw

    if has_fetch_state:
        status, data, headers = await session.fetch_state(f"{url}?page=1")
        if status != 200 or data is None:
            log.warning(f"  区域 {region_id} 合同请求失败: HTTP {status}")
            return [], False
        total_pages = _parse_x_pages(headers)
    elif has_fetch_raw:
        headers = await session.get_headers(f"{url}?page=1")
        if headers is None:
            log.warning(f"  区域 {region_id} 合同请求失败: 页数探测失败")
            return [], False
        total_pages = _parse_x_pages(headers)
        data = await session.fetch_raw(f"{url}?page=1")
    else:
        await GLOBAL_ESI_LIMITER.acquire()
        async with session.get(url, params={"page": 1}) as resp:
            if resp.status != 200:
                log.warning(f"  区域 {region_id} 合同请求失败: HTTP {resp.status}")
                return [], False
            total_pages = _parse_x_pages(resp.headers)
            data = await resp.json()
    if not isinstance(data, list):
        return [], False
    all_contracts.extend(c for c in data if isinstance(c, dict) and "contract_id" in c)

    if total_pages <= 1:
        return all_contracts, complete

    sem = asyncio.Semaphore(20)

    async def get_page(p: int):
        nonlocal complete
        async with sem:
            try:
                if is_api_client:
                    data = await session.fetch_raw(f"{url}?page={p}")
                else:
                    await GLOBAL_ESI_LIMITER.acquire()
                    async with session.get(url, params={"page": p}) as resp:
                        data = await resp.json() if resp.status == 200 else None
                if isinstance(data, list):
                    return [c for c in data if isinstance(c, dict) and "contract_id" in c]
                complete = False
            except Exception:
                log.exception("拉取合同页 %d 失败", p)
                complete = False
        return []

    for batch_start in range(2, total_pages + 1, 10):
        if not complete or (should_stop is not None and should_stop()):
            complete = False
            break
        batch_end = min(batch_start + 10, total_pages + 1)
        pages = list(range(batch_start, batch_end))
        results = await asyncio.gather(*[get_page(p) for p in pages])
        for r in results:
            if r:
                all_contracts.extend(r)

    return all_contracts, complete


async def fetch_contract_pages(session: aiohttp.ClientSession, region_id: int) -> list[dict]:
    """拉取一个区域的全部公开合同（兼容旧签名，只返回列表）。"""
    contracts, _complete = await _fetch_contract_pages_detailed(session, region_id)
    return contracts


async def _fetch_contract_items_detailed(session, contract_ids: list[int]) -> tuple[dict[int, list[dict]], set[int]]:
    """并发拉取多个合同的物品列表。

    兼容 aiohttp.ClientSession 与 services.esi.client.APIClient。
    Returns:
        (items, failed_ids)：failed_ids 为拉取失败的 contract_id。
    """
    is_api_client = hasattr(session, "fetch_raw")
    sem = asyncio.Semaphore(20)
    result: dict[int, list[dict]] = {}
    failed_ids: set[int] = set()

    async def get_items(cid: int):
        url = f"{ESI_BASE_URL}/contracts/public/items/{cid}/"
        async with sem:
            try:
                if is_api_client:
                    data = await session.fetch_raw(url)
                    if data is None:
                        result[cid] = []
                        failed_ids.add(cid)
                    else:
                        result[cid] = data
                    return
                await GLOBAL_ESI_LIMITER.acquire()
                async with session.get(url) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        result[cid] = data if isinstance(data, list) else []
                    else:
                        result[cid] = []
                        failed_ids.add(cid)
            except Exception:
                log.exception("拉取合同物品失败, contract_id=%d", cid)
                result[cid] = []
                failed_ids.add(cid)

    for i in range(0, len(contract_ids), 50):
        batch = contract_ids[i : i + 50]
        await asyncio.gather(*[get_items(cid) for cid in batch])

    return result, failed_ids


async def fetch_contract_items(session: aiohttp.ClientSession, contract_ids: list[int]) -> dict[int, list[dict]]:
    """并发拉取多个合同的物品列表（兼容旧签名，只返回 dict）。"""
    items, _failed = await _fetch_contract_items_detailed(session, contract_ids)
    return items


#: `/universe/names/` 单次请求的 id 上限 —— ESI 文档给的就是 1000。
_NAMES_CHUNK = 1000

#: SQLite 变量上限防护（与 `contract_service._SQL_VAR_CHUNK` 同因）。
_SQL_VAR_CHUNK = 500


async def _fetch_issuer_names_async(
    ids: list[int],
    should_stop: Callable[[], bool] | None = None,
    *,
    init_db_fn: Callable | None = None,
    save_names_fn: Callable | None = None,
) -> int:
    """批量取名并落库。

    整批会因一个坏 id 全塌：ESI 的 `/universe/names/` 只要有一个 id 解析不出就整个
    POST 返 404，所以整批没解出来时退化成二分重试。解析失败的名字不写缓存。
    """
    if not ids:
        return 0
    if init_db_fn is None or save_names_fn is None:
        raise ValueError("_fetch_issuer_names_async 需要显式注入 init_db_fn 与 save_names_fn")

    await init_db_fn()
    written = 0

    async def _resolve_chunk(session, sub_chunk: list[int]) -> int:
        if not sub_chunk or (should_stop is not None and should_stop()):
            return 0
        try:
            data = await session.post(f"{ESI_BASE_URL}/universe/names/", json=sub_chunk)
        except Exception:
            log.exception("发布者批量取名失败，跳过本批 %d 个", len(sub_chunk))
            return 0
        if isinstance(data, list):
            return int(await save_names_fn(data))
        if len(sub_chunk) == 1:
            return 0
        mid = len(sub_chunk) // 2
        left_written = await _resolve_chunk(session, sub_chunk[:mid])
        right_written = await _resolve_chunk(session, sub_chunk[mid:])
        return left_written + right_written

    async with APIClient(timeout=60) as session:
        for start in range(0, len(ids), _NAMES_CHUNK):
            if should_stop is not None and should_stop():
                break
            chunk = ids[start : start + _NAMES_CHUNK]
            written += await _resolve_chunk(session, chunk)
    return written


def run_issuer_name_fill(
    ids: list[int],
    should_stop: Callable[[], bool] | None = None,
    *,
    init_db_fn: Callable | None = None,
    save_names_fn: Callable | None = None,
) -> int:
    """同步入口（供 QThread worker 调用）。返回写入的名字条数。"""
    try:
        return asyncio.run(
            _fetch_issuer_names_async(ids, should_stop, init_db_fn=init_db_fn, save_names_fn=save_names_fn)
        )
    except KeyboardInterrupt:
        log.warning("发布者取名被中断")
        return 0


async def _fetch_auction_bids_async(contract_id: int) -> dict[str, object]:
    """调用 ESI `/contracts/public/bids/{contract_id}/` 读取拍卖最新出价列表。"""
    cid = int(contract_id)
    url = f"{ESI_BASE_URL}/contracts/public/bids/{cid}/"
    try:
        async with APIClient(timeout=20) as session:
            data = await session.fetch_raw(url)
        if data is None:
            raise RuntimeError("ESI auction bids request failed or returned empty response")
    except Exception as exc:
        log.warning("拉取拍卖合同 #%d 出价失败: %s", cid, exc)
        return {
            "ok": False,
            "contract_id": cid,
            "bid_count": 0,
            "highest_bid": None,
            "latest_date_bid": "",
            "bids": [],
            "error": str(exc),
        }

    bids_raw = data if isinstance(data, list) else []
    bids: list[dict[str, object]] = []
    highest: float | None = None
    latest_date = ""
    for row in bids_raw:
        if not isinstance(row, dict):
            continue
        amt = float(row.get("amount") or 0.0)
        date_bid = str(row.get("date_bid") or "")
        bids.append(
            {
                "bid_id": int(row.get("bid_id") or 0),
                "amount": amt,
                "date_bid": date_bid,
            }
        )
        if highest is None or amt > highest:
            highest = amt
        if date_bid > latest_date:
            latest_date = date_bid
    bids.sort(key=lambda x: float(x["amount"]) if isinstance(x["amount"], (int, float)) else 0.0, reverse=True)
    return {
        "ok": True,
        "contract_id": cid,
        "bid_count": len(bids),
        "highest_bid": highest,
        "latest_date_bid": latest_date,
        "bids": bids[:20],
    }


def fetch_auction_bids(contract_id: int) -> dict[str, object]:
    """同步入口：读取单份拍卖合同的 ESI 最新实盘出价。"""
    return asyncio.run(_fetch_auction_bids_async(contract_id))


async def _fetch_single_contract_items_async(
    contract_id: int,
    *,
    save_items_batch_fn: Callable | None = None,
) -> list[dict]:
    """实时拉取单份公开合同的物品列表，成功时立即落库并返回列表，失败返回空列表且不写 fetched 标记。"""
    cid = int(contract_id)
    url = f"{ESI_BASE_URL}/contracts/public/items/{cid}/"
    try:
        async with APIClient(timeout=15) as session:
            data = await session.fetch_raw(url)
    except Exception as exc:
        log.warning("实时拉取合同 #%d 物品失败: %s", cid, exc)
        return []
    if not isinstance(data, list):
        return []
    if save_items_batch_fn is not None:
        await save_items_batch_fn({cid: data}, datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S"))
    return data


def fetch_single_contract_items(contract_id: int, *, save_items_batch_fn: Callable | None = None) -> list[dict]:
    """同步入口：实时拉取单份公开合同的物品详情并落库。"""
    return asyncio.run(_fetch_single_contract_items_async(contract_id, save_items_batch_fn=save_items_batch_fn))


#: 回写批大小 —— 它同时是停止延迟。
_ITEMS_WRITE_BATCH = 30


async def _fill_items_async(
    contract_ids: list[int],
    progress_cb: Callable[[int, int], None] | None,
    should_stop: Callable[[], bool] | None,
    *,
    init_db_fn: Callable | None = None,
    save_items_batch_fn: Callable | None = None,
) -> int:
    """分批拉物品 + 分批回写。返回写入的物品行数。"""
    if not contract_ids:
        return 0
    if init_db_fn is None or save_items_batch_fn is None:
        raise ValueError("_fill_items_async 需要显式注入 init_db_fn 与 save_items_batch_fn")

    await init_db_fn()
    written = 0
    total = len(contract_ids)
    done = 0

    async with APIClient(timeout=60) as session:
        for i in range(0, total, _ITEMS_WRITE_BATCH):
            if should_stop is not None and should_stop():
                log.info("  物品补齐被用户中断，已完成 %d/%d", done, total)
                break
            batch = contract_ids[i : i + _ITEMS_WRITE_BATCH]
            items, failed = await _fetch_contract_items_detailed(session, batch)
            ok_items = {cid: its for cid, its in items.items() if cid not in failed}
            if ok_items:
                written += await save_items_batch_fn(ok_items, datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S"))
            done += len(batch)
            if progress_cb is not None:
                progress_cb(done, total)

    return written


def run_items_fill(
    contract_ids: list[int],
    progress_cb: Callable[[int, int], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
    *,
    init_db_fn: Callable | None = None,
    save_items_batch_fn: Callable | None = None,
) -> int:
    """同步入口（供 QThread worker 调用）。"""
    try:
        return asyncio.run(
            _fill_items_async(
                contract_ids,
                progress_cb,
                should_stop,
                init_db_fn=init_db_fn,
                save_items_batch_fn=save_items_batch_fn,
            )
        )
    except KeyboardInterrupt:
        log.warning("物品补齐被中断")
        return 0


async def _fetch_and_save_list(
    region_ids: list[int],
    progress_cb: Callable[[int, str], None] | None = None,
    *,
    should_stop: Callable[[], bool] | None = None,
    init_db_fn: Callable | None = None,
    save_contract_list_fn: Callable | None = None,
) -> dict[int, int]:
    """阶段 A：只拉合同列表，每个星域拉完立刻落库，不等物品。"""
    if init_db_fn is None or save_contract_list_fn is None:
        raise ValueError("_fetch_and_save_list 需要显式注入 init_db_fn 与 save_contract_list_fn")
    await init_db_fn()
    fetch_time = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S.%f")
    counts: dict[int, int] = {}

    async with APIClient(timeout=45) as session:
        for idx, rid in enumerate(region_ids):
            if should_stop is not None and should_stop():
                break
            if progress_cb is not None:
                progress_cb(idx, f"拉取星域 {rid} 的合同列表...")
            log.info("  拉取星域 %s 的公开合同...", rid)
            if should_stop is not None:
                contracts, ok = await _fetch_contract_pages_detailed(session, rid, should_stop=should_stop)
            else:
                contracts, ok = await _fetch_contract_pages_detailed(session, rid)
            if should_stop is not None and should_stop():
                break
            counts[rid] = await save_contract_list_fn(rid, contracts, ok, fetch_time)
            log.info("    星域 %s: 落库 %d 条", rid, counts[rid])
            if progress_cb is not None:
                progress_cb(idx + 1, f"星域 {rid} 完成")

    return counts


def run_contract_update(
    region_ids: list[int] | None = None,
    progress_cb: Callable[[int, str], None] | None = None,
    *,
    should_stop: Callable[[], bool] | None = None,
    init_db_fn: Callable | None = None,
    save_contract_list_fn: Callable | None = None,
) -> dict[int, int]:
    """拉取合同列表（不含物品）—— UI 的「拉取合同」按钮走这条。

    Args:
        region_ids: 要拉取的星域 id 列表；None 则拉全部贸易中心。
        progress_cb: `(已完成的星域数, 阶段文案)`
        should_stop: 可选取消谓词。
    """
    ids = region_ids or [rid for _, rid in TRADE_REGIONS]
    try:
        return asyncio.run(
            _fetch_and_save_list(
                ids,
                progress_cb,
                should_stop=should_stop,
                init_db_fn=init_db_fn,
                save_contract_list_fn=save_contract_list_fn,
            )
        )
    except KeyboardInterrupt:
        log.warning("用户中断")
        return {}
