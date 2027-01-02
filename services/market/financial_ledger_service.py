"""长期财务账本业务编排服务：归档读写、动态重放缓存、人工纠偏、燃料块开关与 CSV 导出。"""

from __future__ import annotations

import csv
import io
import threading
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from core.cache_generation import register_cache_invalidator
from core.container import get_container
from core.logger import log
from domain.financial_ledger import compute_financial_ledger
from services.esi import esi_oauth_tokens as _tk
from services.esi import esi_wallet_archive
from services.infra import name_resolver, user_settings

_FUEL_BLOCKS_GROUP_ID = 1136
_LEDGER_FUEL_KEY = "financial_fuel_blocks_as_expense"
_LEDGER_SYNCED_AT_KEY = "financial_ledger_synced_at"
_CACHE_TTL_S = 30.0
_CACHE_LOCK = threading.Lock()
_CACHE: dict[tuple[Any, ...], tuple[float, dict[str, Any]]] = {}


def invalidate_financial_ledger_cache(*_args: Any, **_kwargs: Any) -> None:
    """清空财务账本动态重放缓存。"""
    with _CACHE_LOCK:
        _CACHE.clear()


def get_ledger_settings() -> dict[str, Any]:
    """读取财务账本口径设置（含燃料块归类开关与上次同步时间）。"""
    s = user_settings.load_settings()
    return {
        "fuel_blocks_as_expense": bool(s.get(_LEDGER_FUEL_KEY, False)),
        "last_synced_at": str(s.get(_LEDGER_SYNCED_AT_KEY) or ""),
    }


def update_ledger_settings(*, fuel_blocks_as_expense: bool | None = None) -> dict[str, Any]:
    """更新财务账本口径设置并立即失效缓存。"""
    updates: dict[str, Any] = {}
    if fuel_blocks_as_expense is not None:
        updates[_LEDGER_FUEL_KEY] = bool(fuel_blocks_as_expense)
    if updates:
        user_settings.save_settings(updates)
        invalidate_financial_ledger_cache()
    return get_ledger_settings()


def _range_since_iso(range_key: str) -> str | None:
    key = str(range_key or "30d").strip().lower()
    if key == "all":
        return None
    days = 7 if key == "7d" else 90 if key == "90d" else 30
    return (datetime.now(UTC) - timedelta(days=days)).strftime("%Y-%m-%dT00:00:00Z")


def _parse_scope_owner(owner: str | None) -> tuple[str, int] | None:
    raw = str(owner or "all").strip()
    if not raw or raw == "all" or ":" not in raw:
        return None
    o_type, o_id_str = raw.split(":", 1)
    if o_type in ("character", "corporation") and o_id_str.isdigit():
        return o_type, int(o_id_str)
    return None


def _load_fuel_block_type_ids() -> set[int]:
    try:
        rows = get_container().db.query_all(
            "ref",
            "SELECT type_id FROM item WHERE group_id = ?",
            (_FUEL_BLOCKS_GROUP_ID,),
        )
        return {int(r["type_id"]) for r in rows if r["type_id"]}
    except Exception:
        log.debug("读取燃料块 type_id 集合失败，返回空集", exc_info=True)
        return set()


def _load_market_ref_prices(type_ids: set[int]) -> dict[int, float]:
    if not type_ids:
        return {}
    prices: dict[int, float] = {}
    ids = sorted(tid for tid in type_ids if tid > 0)
    try:
        with get_container().db.connect("mkt") as conn:
            for start in range(0, len(ids), 400):
                batch = ids[start : start + 400]
                ph = ",".join("?" for _ in batch)
                for row in conn.execute(
                    f"SELECT type_id, sell_price, buy_price FROM market_prices "
                    f"WHERE region_id = 10000002 AND type_id IN ({ph})",
                    tuple(batch),
                ).fetchall():
                    tid = int(row[0] or 0)
                    px = float(row[1] or row[2] or 0.0)
                    if tid > 0 and px > 0:
                        prices[tid] = px
    except Exception:
        log.debug("读取 Jita 参考价失败，估算成本回落为 0", exc_info=True)
    return prices


def _resolve_type_names(type_ids: set[int]) -> dict[int, str]:
    ids = sorted(tid for tid in type_ids if tid > 0)
    if not ids:
        return {}
    try:
        conn = get_container().db.direct_connect("ref")
        try:
            return name_resolver.resolve_item_names_batch(conn, ids)
        finally:
            conn.close()
    except Exception:
        log.debug("财务账本补齐物品名称失败", exc_info=True)
        return {}


def _load_archive_data() -> tuple[
    list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]
]:
    db = get_container().db
    with db.connect("user") as conn:
        esi_wallet_archive.ensure_financial_ledger_tables(conn)
        txs = [
            dict(r) for r in conn.execute("SELECT * FROM wallet_transactions_archive ORDER BY date_iso ASC").fetchall()
        ]
        journals = [
            dict(r) for r in conn.execute("SELECT * FROM wallet_journal_archive ORDER BY date_iso ASC").fetchall()
        ]
        lots = [
            dict(r) for r in conn.execute("SELECT * FROM cost_lot_entries ORDER BY occurred_at ASC, id ASC").fetchall()
        ]

    owners_seen: dict[tuple[str, int], dict[str, Any]] = {}
    for t_row in _tk.list_token_rows():
        cid = int(t_row.get("character_id") or 0)
        if cid > 0:
            owners_seen[("character", cid)] = {
                "key": f"character:{cid}",
                "owner_type": "character",
                "owner_id": cid,
                "label": str(t_row.get("character_name") or cid),
            }
    for row in (*txs, *journals, *lots):
        ot = str(row.get("owner_type") or "")
        oid = int(row.get("owner_id") or 0)
        if ot in ("character", "corporation") and oid > 0 and (ot, oid) not in owners_seen:
            prefix = "军团" if ot == "corporation" else "角色"
            owners_seen[(ot, oid)] = {
                "key": f"{ot}:{oid}",
                "owner_type": ot,
                "owner_id": oid,
                "label": f"{prefix} #{oid}",
            }
    return txs, journals, lots, list(owners_seen.values())


def _compute_cached(
    *,
    owner: str = "all",
    range_key: str = "30d",
    exclude_internal: bool = True,
) -> dict[str, Any]:
    cfg = get_ledger_settings()
    fuel_as_exp = bool(cfg["fuel_blocks_as_expense"])
    cache_key = (str(owner or "all"), str(range_key or "30d"), bool(exclude_internal), fuel_as_exp)
    now = time.monotonic()
    with _CACHE_LOCK:
        hit = _CACHE.get(cache_key)
        if hit and (now - hit[0]) < _CACHE_TTL_S:
            return hit[1]

    txs, journals, lots, owners = _load_archive_data()
    owned_ids = {int(o["owner_id"]) for o in owners}
    all_tids = {int(r.get("type_id") or 0) for r in txs if int(r.get("type_id") or 0) > 0}
    all_tids.update(int(r.get("type_id") or 0) for r in lots if int(r.get("type_id") or 0) > 0)

    computed = compute_financial_ledger(
        transactions=txs,
        journals=journals,
        cost_lots=lots,
        owned_entity_ids=owned_ids,
        market_ref_prices=_load_market_ref_prices(all_tids),
        fuel_block_type_ids=_load_fuel_block_type_ids(),
        type_names=_resolve_type_names(all_tids),
        scope_owner=_parse_scope_owner(owner),
        since_iso=_range_since_iso(range_key),
        exclude_internal=bool(exclude_internal),
        fuel_blocks_as_expense=fuel_as_exp,
    )
    computed["owners"] = owners
    computed["settings"] = cfg
    computed["range_key"] = range_key
    computed["owner"] = owner or "all"
    computed["exclude_internal"] = bool(exclude_internal)

    with _CACHE_LOCK:
        _CACHE[cache_key] = (now, computed)
    return computed


def sync_financial_ledger(*, include_corp: bool | None = None) -> dict[str, Any]:
    """执行 ESI 钱包交易/流水增量归档、私有单物品合同入账与工业自产成本补录，并更新缓存。"""
    from services.market import financial_ledger_enrichment as enrich_svc

    eff_corp = bool(user_settings.get_include_corp_wallet()) if include_corp is None else bool(include_corp)
    res = esi_wallet_archive.sync_wallet_archive(include_corp=eff_corp)
    owned_ids = {int(x) for x in (res.get("owned_entity_ids") or [])}
    contracts_res: dict[str, Any] = {}
    industrial_res: dict[str, Any] = {}
    if res.get("ok"):
        try:
            contracts_res = enrich_svc.sync_private_single_item_contracts(
                owned_entity_ids=owned_ids,
                include_corp=eff_corp,
            )
        except Exception as exc:
            log.warning("私有单物品合同入账跳过: %s", exc, exc_info=True)
            contracts_res = {"ok": False, "error": str(exc)}
        try:
            industrial_res = enrich_svc.backfill_industrial_cost_lots(include_corp=eff_corp)
        except Exception as exc:
            log.warning("工业自产成本补录跳过: %s", exc, exc_info=True)
            industrial_res = {"ok": False, "error": str(exc)}
        user_settings.save_settings({_LEDGER_SYNCED_AT_KEY: datetime.now().strftime("%Y-%m-%d %H:%M:%S")})
        invalidate_financial_ledger_cache()
    res["contracts"] = contracts_res
    res["industrial"] = industrial_res
    return res


def _is_esi_configured() -> bool:
    """检查本地是否存在至少 1 个已授权 ESI 角色账号。"""
    try:
        from services.esi import esi_oauth_tokens

        return bool(esi_oauth_tokens.list_token_rows())
    except Exception:
        log.debug("检测 ESI 配置状态失败", exc_info=True)
        return False


def _load_base_material_ids(type_ids: list[int]) -> set[int]:
    """查询属于基础原料类（EVE SDE category_id in 4/42/43）的 type_id 集合。"""
    if not type_ids:
        return set()
    out: set[int] = set()
    try:
        rows = get_container().db.query_by_ids(
            "ref",
            "SELECT type_id FROM item WHERE category_id IN (4, 42, 43) AND type_id IN ({placeholders})",
            list(dict.fromkeys(int(t) for t in type_ids if int(t) > 0)),
        )
        for r in rows:
            out.add(int(r["type_id"]))
    except Exception:
        log.debug("查询基础原料分类失败", exc_info=True)
    return out


def get_financial_overview(
    *,
    owner: str = "all",
    range_key: str = "30d",
    exclude_internal: bool = True,
) -> dict[str, Any]:
    """返回财务仪表盘总览 KPI、双曲线序列、4 项费用拆解与 Top 10 摘要。"""
    data = _compute_cached(owner=owner, range_key=range_key, exclude_internal=exclude_internal)
    return {
        "ok": True,
        "owner": data["owner"],
        "range_key": data["range_key"],
        "exclude_internal": data["exclude_internal"],
        "esi_configured": _is_esi_configured(),
        "owners": data["owners"],
        "settings": data["settings"],
        "kpi": data["kpi"],
        "expense_breakdown": data["expense_breakdown"],
        "daily_series": data["daily_series"],
        "top_profit": data["top_profit"],
        "top_loss": data["top_loss"],
    }


def get_financial_items(
    *,
    owner: str = "all",
    range_key: str = "30d",
    exclude_internal: bool = True,
    mode: str = "all",
    q: str = "",
    only_sold: bool = True,
    hide_materials: bool = False,
) -> dict[str, Any]:
    """返回全量单品/产线盈亏榜（默认仅展示已售出物品，支持隐藏基础原料与商贸/工业/未匹配筛选）。"""
    data = _compute_cached(owner=owner, range_key=range_key, exclude_internal=exclude_internal)
    items = list(data["items"])
    if only_sold:
        items = [x for x in items if float(x.get("sold_qty") or 0) > 0]
    m = str(mode or "all").strip().lower()
    if m == "trade":
        items = [x for x in items if not x.get("is_industrial")]
    elif m == "industrial":
        items = [x for x in items if x.get("is_industrial")]
    elif m == "unmatched":
        items = [x for x in items if float(x.get("unmatched_qty") or 0) > 0]
    if hide_materials and items:
        mat_ids = _load_base_material_ids([int(x.get("type_id") or 0) for x in items])
        if mat_ids:
            items = [x for x in items if int(x.get("type_id") or 0) not in mat_ids]
    kw = str(q or "").strip().lower()
    if kw:
        items = [x for x in items if kw in str(x.get("name") or "").lower() or kw in str(x.get("type_id") or "")]
    return {
        "ok": True,
        "items": items,
        "total": len(items),
    }


def add_manual_ledger_entry(
    *,
    type_id: int,
    side: str,
    quantity: int,
    unit_price: float,
    date_iso: str = "",
) -> dict[str, Any]:
    """向 wallet_transactions_archive 写入一条离线手动记账记录（负 transaction_id 避免与 ESI 冲突）。"""
    norm_side = str(side or "").strip().lower()
    if norm_side not in ("buy", "sell"):
        return {"ok": False, "error": "side must be 'buy' or 'sell'"}
    tid = int(type_id)
    qty = int(quantity)
    price = float(unit_price)
    if tid <= 0 or qty <= 0 or price <= 0:
        return {"ok": False, "error": "type_id, quantity and unit_price must be positive"}
    iso = str(date_iso or "").strip()
    if not iso:
        iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    is_buy = 1 if norm_side == "buy" else 0
    db = get_container().db
    with db.connect("user") as conn:
        esi_wallet_archive.ensure_financial_ledger_tables(conn)
        row = conn.execute(
            "SELECT MIN(transaction_id) FROM wallet_transactions_archive WHERE owner_type = 'manual'"
        ).fetchone()
        next_tx_id = min(-1, (int(row[0]) - 1) if row and row[0] is not None else -1)
        conn.execute(
            "INSERT INTO wallet_transactions_archive "
            "(owner_type, owner_id, division, transaction_id, date_iso, type_id, quantity, unit_price, is_buy) "
            "VALUES ('manual', 0, 1, ?, ?, ?, ?, ?, ?)",
            (next_tx_id, iso, tid, qty, price, is_buy),
        )
        if norm_side == "buy":
            conn.execute(
                """
                INSERT INTO cost_lot_entries (
                    owner_type, owner_id, type_id, quantity, unit_cost,
                    manual_unit_cost, source_kind, source_ref_id,
                    included_job_tax, cost_basis, is_ignored, occurred_at
                ) VALUES ('manual', 0, ?, ?, ?, NULL, 'manual_buy', ?, 0, 'actual', 0, ?)
                ON CONFLICT(source_kind, owner_type, owner_id, source_ref_id, type_id) DO UPDATE SET
                    quantity = excluded.quantity,
                    unit_cost = excluded.unit_cost,
                    is_ignored = 0,
                    occurred_at = excluded.occurred_at
                """,
                (tid, float(qty), price, next_tx_id, iso),
            )
        conn.commit()
    invalidate_financial_ledger_cache()
    return {
        "ok": True,
        "transaction_id": next_tx_id,
        "owner_type": "manual",
        "type_id": tid,
        "side": norm_side,
        "quantity": qty,
        "unit_price": price,
        "date_iso": iso,
    }


def get_item_lots(type_id: int, *, owner: str = "all") -> dict[str, Any]:
    """下钻查询指定物品的原始成本入库批次与卖出交易明细。"""
    tid = int(type_id)
    scope = _parse_scope_owner(owner)
    db = get_container().db
    with db.connect("user") as conn:
        esi_wallet_archive.ensure_financial_ledger_tables(conn)
        if scope is None:
            lots = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM cost_lot_entries WHERE type_id = ? ORDER BY occurred_at DESC, id DESC LIMIT 200",
                    (tid,),
                ).fetchall()
            ]
            sells = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM wallet_transactions_archive WHERE type_id = ? AND is_buy = 0 ORDER BY date_iso DESC LIMIT 200",
                    (tid,),
                ).fetchall()
            ]
        else:
            ot, oid = scope
            lots = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM cost_lot_entries WHERE type_id = ? AND owner_type = ? AND owner_id = ? ORDER BY occurred_at DESC, id DESC LIMIT 200",
                    (tid, ot, oid),
                ).fetchall()
            ]
            sells = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM wallet_transactions_archive WHERE type_id = ? AND is_buy = 0 AND owner_type = ? AND owner_id = ? ORDER BY date_iso DESC LIMIT 200",
                    (tid, ot, oid),
                ).fetchall()
            ]
    ref_px = _load_market_ref_prices({tid}).get(tid, 0.0)
    return {
        "ok": True,
        "type_id": tid,
        "market_ref_price": ref_px,
        "lots": lots,
        "sells": sells,
    }


def patch_ledger_entry(
    kind: str,
    entry_id: int,
    *,
    is_ignored: bool | None = None,
    manual_unit_cost: float | None = None,
    adopt_estimated: bool = False,
    type_id: int | None = None,
    owner_type: str | None = None,
    owner_id: int | None = None,
) -> dict[str, Any]:
    """人工纠偏：支持忽略/恢复批次或交易、手动覆写单位成本或一键采纳市场估算成本。

    可选传入 ``owner_type`` + ``owner_id`` 限定作用域，防止跨主体误改同名 ``transaction_id`` / ``journal_id``。
    忽略/恢复手动买入交易时，同步联动 ``cost_lot_entries`` 中对应的 ``manual_buy`` 批次。
    """
    k = str(kind or "").strip().lower()
    eid = int(entry_id)
    has_owner = owner_type is not None and owner_id is not None
    owner_sql = " AND owner_type = ? AND owner_id = ?" if has_owner else ""
    owner_params: tuple[Any, ...] = (
        (str(owner_type), int(owner_id)) if (owner_type is not None and owner_id is not None) else ()
    )
    db = get_container().db
    with db.connect("user") as conn:
        esi_wallet_archive.ensure_financial_ledger_tables(conn)
        if k == "lot":
            if adopt_estimated and type_id:
                ref_px = _load_market_ref_prices({int(type_id)}).get(int(type_id), 0.0)
                if ref_px > 0:
                    conn.execute(
                        f"UPDATE cost_lot_entries SET manual_unit_cost = ?, cost_basis = 'estimated_market' WHERE id = ?{owner_sql}",
                        (ref_px, eid, *owner_params),
                    )
            if manual_unit_cost is not None:
                conn.execute(
                    f"UPDATE cost_lot_entries SET manual_unit_cost = ? WHERE id = ?{owner_sql}",
                    (max(0.0, float(manual_unit_cost)), eid, *owner_params),
                )
            if is_ignored is not None:
                conn.execute(
                    f"UPDATE cost_lot_entries SET is_ignored = ? WHERE id = ?{owner_sql}",
                    (1 if is_ignored else 0, eid, *owner_params),
                )
        elif k == "transaction":
            if is_ignored is not None:
                flag = 1 if is_ignored else 0
                conn.execute(
                    f"UPDATE wallet_transactions_archive SET is_ignored = ? WHERE transaction_id = ?{owner_sql}",
                    (flag, eid, *owner_params),
                )
                if (not has_owner or (str(owner_type) == "manual" and owner_id == 0)) and eid < 0:
                    conn.execute(
                        "UPDATE cost_lot_entries SET is_ignored = ? "
                        "WHERE source_kind = 'manual_buy' AND owner_type = 'manual' AND owner_id = 0 AND source_ref_id = ?",
                        (flag, eid),
                    )
        elif k == "journal":
            if is_ignored is not None:
                conn.execute(
                    f"UPDATE wallet_journal_archive SET is_ignored = ? WHERE journal_id = ?{owner_sql}",
                    (1 if is_ignored else 0, eid, *owner_params),
                )
        else:
            return {"ok": False, "error": f"不支持的条目类型: {kind}"}
        conn.commit()
    invalidate_financial_ledger_cache()
    return {"ok": True, "kind": k, "id": eid}


def export_ledger_csv(
    *,
    owner: str = "all",
    range_key: str = "30d",
    exclude_internal: bool = True,
) -> str:
    """导出 UTF-8 BOM CSV 单品与产线盈亏对账表。"""
    data = _compute_cached(owner=owner, range_key=range_key, exclude_internal=exclude_internal)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "type_id",
            "name",
            "is_industrial",
            "cost_basis",
            "bought_qty",
            "sold_qty",
            "revenue",
            "matched_cogs",
            "realized_profit",
            "roi_pct",
            "unmatched_qty",
            "unmatched_revenue",
            "estimated_cost",
            "estimated_profit",
            "on_pool_qty",
            "pool_avg_cost",
        ]
    )
    for row in data["items"]:
        writer.writerow(
            [
                row["type_id"],
                row["name"],
                1 if row["is_industrial"] else 0,
                row["cost_basis"],
                row["bought_qty"],
                row["sold_qty"],
                row["revenue"],
                row["cogs"],
                row["realized_profit"],
                row["roi_pct"],
                row["unmatched_qty"],
                row["unmatched_revenue"],
                row["estimated_cost"],
                row["estimated_profit"],
                row["on_pool_qty"],
                row["pool_avg_cost"],
            ]
        )
    return "\ufeff" + buf.getvalue()


register_cache_invalidator(invalidate_financial_ledger_cache)
