"""市场监测与脉搏路由共享的常量、缓存与跨路由 helper。"""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, timedelta
from typing import Any

from core.cache import TtlLRUCache
from core.constants import TRADE_HUB_IDS
from core.eve_formulas import calc_broker_rate, calc_sales_tax_rate
from core.logger import log
from core.skill_keys import ACCOUNTING, BROKER_RELATIONS
from services.infra import name_resolver
from services.infra.database_manager import get_db
from services.storage import history_parquet_store

_REGION_ID_BY_NAME: dict[str, int] = {k.lower(): int(v) for k, v in TRADE_HUB_IDS.items()}


_REGION_NAME_BY_ID: dict[int, str] = {int(v): k for k, v in TRADE_HUB_IDS.items()}


_HUB_LIST: list[dict[str, Any]] = [{"name": name, "region_id": int(rid)} for name, rid in TRADE_HUB_IDS.items()]


_DEFAULT_REGION_ID = int(TRADE_HUB_IDS.get("Jita", 10000002))


_PLEX_TYPE_ID = 44992


_PLEX_REGION_ID = 19000001


_SKILL_INJECTOR_TYPE_ID = 40520


_SKILL_EXTRACTOR_TYPE_ID = 40519


_DETAIL_OFFSETS: tuple[int, ...] = (1, 7, 14, 30, 90)


_BOM_MAX_DEPTH = 2


_BOM_MAX_SERIES = 8


_SERIES_COLORS: tuple[str, ...] = (
    "#58a6ff",
    "#3fb950",
    "#f0883e",
    "#bc8cff",
    "#39c5cf",
    "#d29922",
    "#f85149",
    "#a5d6ff",
)


_ALERT_SOURCE_LABELS: dict[str, tuple[str, str]] = {
    "inventory": ("机库库存", "Hangar stock"),
    "plan": ("制造计划", "Manufacturing plans"),
}


_DIVERGENCE_CHG_PCT = 0.5


_DIVERGENCE_TURNOVER_PCT = -5.0


_HUB_MIN_DAYS = 20


_MER_MEMBER_CAP = 20


_MOVER_CAP = 20


_PULSE_CHAIN_CACHE = TtlLRUCache(max_size=48, ttl_seconds=180)


_PULSE_MOVERS_CACHE = TtlLRUCache(max_size=24, ttl_seconds=60)


_PULSE_PLEX_CACHE = TtlLRUCache(max_size=24, ttl_seconds=180)


_PULSE_MER_CACHE = TtlLRUCache(max_size=24, ttl_seconds=300)


_PULSE_ALERTS_CACHE = TtlLRUCache(max_size=64, ttl_seconds=60)


def clear_pulse_caches() -> None:
    """清空市场脉搏路由级全部进程内 TTL 缓存。"""
    _PULSE_CHAIN_CACHE.invalidate()
    _PULSE_MOVERS_CACHE.invalidate()
    _PULSE_PLEX_CACHE.invalidate()
    _PULSE_MER_CACHE.invalidate()
    _PULSE_ALERTS_CACHE.invalidate()
    _overview_cache.invalidate()


def _pulse_cache_gen() -> int:
    try:
        from core.cache_generation import get_cache_generation

        return int(get_cache_generation())
    except Exception:
        return 0


def _strip_multibuy_text(text: str) -> str:
    """移除 Multibuy 物品名末尾可能混入的 `*`，避免 EVE 客户端解析失败。"""
    if not text:
        return ""
    cleaned_lines: list[str] = []
    for raw_line in str(text).splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = line.rsplit(None, 1)
        if len(parts) == 2 and parts[1].isdigit():
            name = parts[0].rstrip("*").strip()
            if name:
                cleaned_lines.append(f"{name} {parts[1]}")
        else:
            cleaned_lines.append(line.rstrip("*").strip())
    return "\n".join(cleaned_lines)


def _table_exists(db_key: str, table_name: str) -> bool:
    row = get_db().query_one(
        db_key,  # type: ignore[arg-type]
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    )
    return row is not None


def _resolve_region_id(region: str | None = None, region_id: int | None = None) -> int:
    if region_id and int(region_id) > 0:
        return int(region_id)
    key = (region or "").strip().lower()
    if key in _REGION_ID_BY_NAME:
        return _REGION_ID_BY_NAME[key]
    if region and region.strip():
        from services.market import market_source_registry as _ms_reg

        norm_sid = _ms_reg.resolve_source_id(region)
        is_builtin, builtin_rid = _ms_reg.is_builtin_region_source(norm_sid)
        if is_builtin:
            return int(builtin_rid)
        src = _ms_reg.get_source(norm_sid)
        if src and src.get("region_id"):
            return int(src["region_id"])
    return _DEFAULT_REGION_ID


def _calc_tax_rates(accounting_level: int, broker_level: int) -> tuple[float, float]:
    """返回 `(sales_tax_pct, broker_fee_pct)`（百分比数值，如 3.6 表示 3.6%）。"""
    acc = max(0, min(5, int(accounting_level)))
    brk = max(0, min(5, int(broker_level)))
    sales_tax_pct = float(calc_sales_tax_rate({ACCOUNTING: acc}))
    try:
        broker_fee_pct = max(0.0, float(calc_broker_rate({BROKER_RELATIONS: brk}, market_data={})))
    except Exception:
        log.debug("计算经纪人费率失败，回退线性公式", exc_info=True)
        broker_fee_pct = max(0.0, 3.0 - 0.3 * brk)
    return sales_tax_pct, broker_fee_pct


def _parse_float_opt(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        num = float(value)
        if not math.isfinite(num):
            return None
        return num
    except (TypeError, ValueError):
        return None


def _parse_pos_float_opt(value: Any) -> float | None:
    num = _parse_float_opt(value)
    if num is None or num < 0:
        return None
    return num


def _resolve_type_names(type_ids: list[int]) -> dict[int, str]:
    clean = sorted({int(t) for t in type_ids if int(t) > 0})
    if not clean:
        return {}
    db = get_db()
    ph = ",".join("?" for _ in clean)
    if _table_exists("ref", "item"):
        try:
            rows = db.query_all(
                "ref",
                f"SELECT type_id, zh_name, en_name FROM item WHERE type_id IN ({ph})",
                tuple(clean),
            )
            return {
                int(dict(r)["type_id"]): name_resolver.pick_item_name(dict(r).get("zh_name"), dict(r).get("en_name"))
                or f"Type #{dict(r)['type_id']}"
                for r in rows
            }
        except Exception:
            log.debug("从 item 解析物品名称失败", exc_info=True)
    if _table_exists("ref", "invTypes"):
        try:
            rows = db.query_all(
                "ref",
                f"SELECT typeID, typeName FROM invTypes WHERE typeID IN ({ph})",
                tuple(clean),
            )
            return {int(dict(r)["typeID"]): str(dict(r)["typeName"]) for r in rows}
        except Exception:
            log.debug("从 invTypes 解析物品名称失败", exc_info=True)
    return {}


def _resolve_corp_names(corp_ids: list[int]) -> dict[int, str]:
    clean = sorted({int(c) for c in corp_ids if int(c) > 0})
    if not clean:
        return {}
    db = get_db()
    if _table_exists("ref", "npc_corporation"):
        ph = ",".join("?" for _ in clean)
        try:
            rows = db.query_all(
                "ref",
                f"SELECT corporation_id AS cid, zh_name, en_name FROM npc_corporation WHERE corporation_id IN ({ph})",
                tuple(clean),
            )
            if rows:
                return {
                    int(dict(r)["cid"]): name_resolver.pick_item_name(dict(r).get("zh_name"), dict(r).get("en_name"))
                    for r in rows
                    if dict(r).get("zh_name") or dict(r).get("en_name")
                }
        except Exception:
            log.debug("从 npc_corporation 解析军团名称失败", exc_info=True)
    for table, id_col, name_col in (
        ("invNames", "itemID", "itemName"),
        ("crpNPCCorporations", "corporationID", "corporationName"),
    ):
        if not _table_exists("ref", table):
            continue
        ph = ",".join("?" for _ in clean)
        try:
            rows = db.query_all(
                "ref",
                f"SELECT {id_col} AS cid, {name_col} AS cname FROM {table} WHERE {id_col} IN ({ph})",
                tuple(clean),
            )
            if rows:
                return {int(dict(r)["cid"]): str(dict(r)["cname"]) for r in rows if dict(r).get("cname")}
        except Exception:
            log.debug("解析军团名称失败 table=%s", table, exc_info=True)
    return {}


def _latest_prices_map(type_ids: list[int], region_id: int = _DEFAULT_REGION_ID) -> dict[int, dict[str, Any]]:
    clean = sorted({int(t) for t in type_ids if int(t) > 0})
    if not clean or not _table_exists("mkt", "market_prices"):
        return {}
    ph = ",".join("?" for _ in clean)
    try:
        rows = get_db().query_all(
            "mkt",
            f"SELECT type_id, buy_price, sell_price, buy_volume, sell_volume, fetch_time "
            f"FROM market_prices WHERE region_id = ? AND type_id IN ({ph})",
            (int(region_id), *clean),
        )
        out: dict[int, dict[str, Any]] = {}
        for raw in rows:
            r = dict(raw)
            tid = int(r["type_id"])
            if tid not in out or str(r.get("fetch_time") or "") >= str(out[tid].get("fetch_time") or ""):
                out[tid] = r
        return out
    except Exception:
        log.debug("批量查询最新市场报价失败", exc_info=True)
        return {}


def _compute_ma(values: list[float], window: int) -> list[float | None]:
    out: list[float | None] = []
    acc = 0.0
    for idx, val in enumerate(values):
        acc += val
        if idx >= window:
            acc -= values[idx - window]
        if idx >= window - 1:
            out.append(round(acc / window, 4))
        else:
            out.append(None)
    return out


def _read_item_history(type_id: int, region_id: int, days: int) -> tuple[list[dict[str, Any]], str]:
    if history_parquet_store.has_parquet_history():
        try:
            rows = history_parquet_store.query_item_history(type_id, region_id=region_id, days=days)
            if rows:
                return rows, "parquet"
        except Exception:
            log.debug("读取 Parquet 历史失败，回退 SQLite type_id=%s", type_id, exc_info=True)
    if not _table_exists("mkt", "price_history"):
        return [], "none"
    try:
        raw_rows = get_db().query_all(
            "mkt",
            "SELECT date, average, highest, lowest, volume, order_count "
            "FROM price_history WHERE type_id = ? AND region_id = ? "
            "ORDER BY date DESC LIMIT ?",
            (int(type_id), int(region_id), max(1, int(days))),
        )
        rows = [dict(r) for r in reversed(raw_rows)]
        return rows, "sqlite"
    except Exception:
        log.warning("读取 SQLite price_history 失败 type_id=%s", type_id, exc_info=True)
        return [], "error"


def _read_price_snapshots(
    type_ids: list[int],
    region_id: int,
    days: int = 90,
) -> dict[int, list[tuple[str, float]]]:
    """从 `user.price_snapshots` 或 `mkt.price_history` 批量读取 `{type_id: [(date, price), ...]}`。"""
    clean = sorted({int(t) for t in type_ids if int(t) > 0})
    if not clean:
        return {}
    out: dict[int, list[tuple[str, float]]] = {}
    since = (datetime.now(UTC).date() - timedelta(days=max(1, int(days)))).isoformat()

    if history_parquet_store.has_parquet_history():
        for tid in clean:
            try:
                p_rows = history_parquet_store.query_item_history(tid, region_id=int(region_id), days=days)
                if p_rows:
                    out[tid] = [
                        (str(r.get("date") or "")[:10], float(r.get("average") or 0.0))
                        for r in p_rows
                        if float(r.get("average") or 0.0) > 0
                    ]
            except Exception:
                log.debug("Parquet 批量快照读取失败 type_id=%s", tid, exc_info=True)

    missing_hist = [t for t in clean if t not in out]
    if missing_hist and _table_exists("mkt", "price_history"):
        mph = ",".join("?" for _ in missing_hist)
        try:
            rows = get_db().query_all(
                "mkt",
                f"SELECT type_id, date, average FROM price_history "
                f"WHERE region_id = ? AND date >= ? AND average > 0 AND type_id IN ({mph}) "
                f"ORDER BY type_id ASC, date ASC",
                (int(region_id), since, *missing_hist),
            )
            for raw in rows:
                r = dict(raw)
                out.setdefault(int(r["type_id"]), []).append((str(r["date"])[:10], float(r["average"])))
        except Exception:
            log.debug("批量读取 price_history 失败", exc_info=True)

    missing = [tid for tid in clean if tid not in out]
    if missing and _table_exists("user", "price_snapshots"):
        mph = ",".join("?" for _ in missing)
        try:
            rows = get_db().query_all(
                "user",
                f"SELECT type_id, fetched_at, sell_price FROM price_snapshots "
                f"WHERE region_id = ? AND sell_price > 0 AND type_id IN ({mph}) "
                f"ORDER BY type_id ASC, fetched_at ASC",
                (int(region_id), *missing),
            )
            daily_last: dict[tuple[int, str], float] = {}
            for raw in rows:
                r = dict(raw)
                tid = int(r["type_id"])
                day = str(r["fetched_at"])[:10]
                if day >= since:
                    daily_last[(tid, day)] = float(r["sell_price"])
            for (tid, day), val in sorted(daily_last.items()):
                out.setdefault(tid, []).append((day, val))
        except Exception:
            log.debug("批量读取 price_snapshots 失败", exc_info=True)
    return out


def _nearest_price(pairs: list[tuple[str, float]], offset_days: int, anchor: date) -> float | None:
    if not pairs:
        return None
    target = anchor - timedelta(days=int(offset_days))
    max_gap = max(3, int(offset_days * 0.25))
    best: tuple[int, float] | None = None
    for day_str, value in pairs:
        try:
            d = date.fromisoformat(day_str[:10])
        except ValueError:
            continue
        gap = abs((d - target).days)
        if gap <= max_gap and (best is None or gap < best[0]):
            best = (gap, float(value))
    return best[1] if best is not None else None


def _build_candles_with_ma(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    closes: list[float] = []
    for r in rows:
        raw_avg = r.get("average")
        raw_close = r.get("close")
        val = raw_avg if raw_avg is not None else raw_close
        closes.append(float(_parse_float_opt(val) or 0.0))
    ma5 = _compute_ma(closes, 5)
    ma10 = _compute_ma(closes, 10)
    ma20 = _compute_ma(closes, 20)
    candles: list[dict[str, Any]] = []
    for idx, r in enumerate(rows):
        avg = closes[idx]
        high_opt = _parse_float_opt(r.get("highest") if r.get("highest") is not None else r.get("high"))
        low_opt = _parse_float_opt(r.get("lowest") if r.get("lowest") is not None else r.get("low"))
        high = high_opt if high_opt is not None else avg
        low = low_opt if low_opt is not None else avg
        prev_avg = closes[idx - 1] if idx > 0 else avg
        raw_open = _parse_float_opt(r.get("open"))
        raw_close = _parse_float_opt(r.get("close"))
        open_p = raw_open if raw_open is not None else prev_avg
        close_p = raw_close if raw_close is not None else avg
        candles.append(
            {
                "date": str(r.get("date") or ""),
                "open": round(open_p, 4),
                "close": round(close_p, 4),
                "low": round(min(low, open_p, close_p), 4),
                "high": round(max(high, open_p, close_p), 4),
                "average": round(avg, 4),
                "volume": int(r.get("volume") or 0),
                "order_count": int(r.get("order_count") or 0),
                "ma5": ma5[idx],
                "ma10": ma10[idx],
                "ma20": ma20[idx],
            }
        )
    return candles


def _bom_nodes_flatten(tree: dict[str, Any] | None, max_depth: int = _BOM_MAX_DEPTH) -> list[dict[str, Any]]:
    if not isinstance(tree, dict) or not tree.get("type_id"):
        return []
    out: list[dict[str, Any]] = []
    seen: set[tuple[int, int]] = set()

    def _walk(node: dict[str, Any], level: int) -> None:
        tid = int(node.get("type_id") or 0)
        if tid <= 0 or (tid, level) in seen:
            return
        seen.add((tid, level))
        qty = float(node.get("quantity") or node.get("qty") or 1.0)
        out.append(
            {
                "type_id": tid,
                "name": str(node.get("name") or node.get("zh_name") or f"Type #{tid}"),
                "level": level,
                "indent": level * 12,
                "qty": qty,
                "unit_price": _parse_pos_float_opt(node.get("unit_price") or node.get("price")),
            }
        )
        if level >= max_depth:
            return
        for child in list(node.get("children") or node.get("materials") or []):
            if isinstance(child, dict):
                _walk(child, level + 1)

    _walk(tree, 0)
    return out


_overview_cache = TtlLRUCache(max_size=32, ttl_seconds=30)


from core.cache_generation import register_cache_invalidator as _register_cache_inv  # noqa: E402

_register_cache_inv(clear_pulse_caches)
