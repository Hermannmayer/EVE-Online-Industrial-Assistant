"""市场监测与脉搏 API（Watchlist / 产业链大盘 / 异动 / 单品详情 / PLEX&SP / LP / 宏观矩阵 / MER / AI 简报）。"""

from __future__ import annotations

import json
import math
import os
import time
from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from core.cache import TtlLRUCache
from core.constants import TRADE_HUB_IDS
from core.eve_formulas import calc_broker_rate, calc_sales_tax_rate
from core.logger import log
from core.paths import data_dir
from core.skill_keys import ACCOUNTING, BROKER_RELATIONS
from services.infra.database_manager import get_db
from services.infra.event_bus import EVENT_WATCHLIST_CHANGED, get_event_bus
from services.market.multibuy_helper import format_multibuy
from services.storage import history_parquet_store

router = APIRouter()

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
_ALERT_SOURCE_LABELS: dict[str, str] = {
    "inventory": "机库库存",
    "plan": "制造计划",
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


def _pulse_cache_gen() -> int:
    try:
        from services.esi.data_sync_service import get_cache_generation

        return int(get_cache_generation())
    except Exception:
        return 0


# ════════════════════════════════════════════════════════════════
#  通用纯函数与本地查询工具
# ════════════════════════════════════════════════════════════════


def _sp_holdings_path() -> str:
    """返回 PLEX / 脑抽 / 脑浆持仓成本 JSON 路径（模块级函数，便于测试 monkeypatch 隔离）。"""
    return os.path.join(data_dir(), "sp_holdings_cost.json")


def _load_sp_holdings_disk() -> dict[str, Any]:
    path = _sp_holdings_path()
    default = {
        "plexQty": 0,
        "plexCost": 0.0,
        "extQty": 0,
        "extCost": 0.0,
        "injQty": 0,
        "injCost": 0.0,
    }
    if not os.path.exists(path):
        return default
    try:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
        if not isinstance(raw, dict):
            return default
        return {
            "plexQty": max(0, int(_parse_float_opt(raw.get("plexQty")) or 0)),
            "plexCost": max(0.0, float(_parse_float_opt(raw.get("plexCost")) or 0.0)),
            "extQty": max(0, int(_parse_float_opt(raw.get("extQty")) or 0)),
            "extCost": max(0.0, float(_parse_float_opt(raw.get("extCost")) or 0.0)),
            "injQty": max(0, int(_parse_float_opt(raw.get("injQty")) or 0)),
            "injCost": max(0.0, float(_parse_float_opt(raw.get("injCost")) or 0.0)),
        }
    except Exception:
        log.warning("读取 sp_holdings_cost.json 失败 path=%s", path, exc_info=True)
        return default


def _save_sp_holdings_disk(holdings: dict[str, Any]) -> None:
    path = _sp_holdings_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(holdings, fh, ensure_ascii=False, indent=2)
    os.replace(tmp_path, path)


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
                int(dict(r)["type_id"]): str(
                    dict(r).get("zh_name") or dict(r).get("en_name") or f"Type #{dict(r)['type_id']}"
                )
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
                    int(dict(r)["cid"]): str(dict(r).get("zh_name") or dict(r).get("en_name") or "")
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
    ph = ",".join("?" for _ in clean)
    since = (date.today() - timedelta(days=max(1, int(days)))).isoformat()

    if _table_exists("mkt", "price_history"):
        try:
            rows = get_db().query_all(
                "mkt",
                f"SELECT type_id, date, average FROM price_history "
                f"WHERE region_id = ? AND date >= ? AND average > 0 AND type_id IN ({ph}) "
                f"ORDER BY type_id ASC, date ASC",
                (int(region_id), since, *clean),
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


def _watchlist_table_name() -> str | None:
    if _table_exists("user", "watchlist_items"):
        return "watchlist_items"
    if _table_exists("user", "watchlist"):
        return "watchlist"
    return None


def _resolve_added_price(type_id: int, region_id: int) -> float | None:
    candidates = [int(region_id)]
    if _DEFAULT_REGION_ID not in candidates:
        candidates.append(_DEFAULT_REGION_ID)
    for rid in candidates:
        prices = _latest_prices_map([int(type_id)], rid)
        sell = prices.get(int(type_id), {}).get("sell_price")
        if sell is not None and float(sell) > 0:
            return float(sell)
    return None


def _find_watchlist_row(db: Any, table: str, item_id: int) -> dict[str, Any] | None:
    row = db.query_one("user", f"SELECT * FROM {table} WHERE id = ? LIMIT 1", (int(item_id),))
    if row is not None:
        return dict(row)
    row = db.query_one("user", f"SELECT * FROM {table} WHERE type_id = ? LIMIT 1", (int(item_id),))
    return dict(row) if row is not None else None


def _enrich_watchlist_row(
    r: dict[str, Any],
    names: dict[int, str],
    prices_by_region: dict[int, dict[int, dict[str, Any]]],
    default_rid: int,
) -> dict[str, Any]:
    tid = int(r.get("type_id") or 0)
    rid = int(r.get("region_id") or _resolve_region_id(r.get("region"), None) or default_rid)
    p = prices_by_region.get(rid, {}).get(tid, {})
    buy_th = _parse_pos_float_opt(r.get("price_threshold_buy", r.get("buy_threshold")))
    sell_th = _parse_pos_float_opt(r.get("price_threshold_sell", r.get("sell_threshold")))
    last_buy = _parse_pos_float_opt(p.get("buy_price", r.get("last_buy_price")))
    last_sell = _parse_pos_float_opt(p.get("sell_price", r.get("last_sell_price")))
    added_price = _parse_pos_float_opt(r.get("added_price"))

    added_chg_pct: float | None = None
    if added_price and added_price > 0 and last_sell and last_sell > 0:
        added_chg_pct = round((last_sell - added_price) / added_price * 100.0, 2)

    buy_dist_pct: float | None = None
    if buy_th and buy_th > 0 and last_buy and last_buy > 0:
        buy_dist_pct = round((last_buy - buy_th) / buy_th * 100.0, 2)

    sell_dist_pct: float | None = None
    if sell_th and sell_th > 0 and last_sell and last_sell > 0:
        sell_dist_pct = round((sell_th - last_sell) / sell_th * 100.0, 2)

    buy_hit = bool(buy_th is not None and buy_th > 0 and last_buy is not None and last_buy > 0 and last_buy <= buy_th)
    sell_hit = bool(
        sell_th is not None and sell_th > 0 and last_sell is not None and last_sell > 0 and last_sell >= sell_th
    )
    alert_triggered = buy_hit or sell_hit
    if buy_hit and sell_hit:
        alert_side = "both"
    elif buy_hit:
        alert_side = "buy"
    elif sell_hit:
        alert_side = "sell"
    else:
        alert_side = None

    note_val = str(r.get("note") or "")
    return {
        **r,
        "name": names.get(tid, f"Type #{tid}"),
        "icon_url": f"/api/icons/{tid}.png" if tid > 0 else "",
        "region": r.get("region") or _REGION_NAME_BY_ID.get(rid, str(rid)),
        "region_id": rid,
        "note": note_val,
        "notes": note_val,
        "price_threshold_buy": buy_th,
        "price_threshold_sell": sell_th,
        "buy_threshold": buy_th,
        "sell_threshold": sell_th,
        "added_price": added_price,
        "added_chg_pct": added_chg_pct,
        "last_buy_price": last_buy,
        "last_sell_price": last_sell,
        "buy_dist_pct": buy_dist_pct,
        "sell_dist_pct": sell_dist_pct,
        "alert_triggered": alert_triggered,
        "alert_side": alert_side,
    }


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


def _range_stats_from_points(points: list[dict[str, Any]]) -> dict[str, Any]:
    """计算归一化序列区间统计（起止值、涨跌幅、最大回撤、样本点数）。"""
    vals = [float(p["value"]) for p in points if p.get("value") is not None]
    if not vals:
        return {"count": 0, "start": None, "end": None, "chg_pct": None, "max_drawdown_pct": None}
    start = vals[0]
    end = vals[-1]
    chg_pct = round((end / start - 1.0) * 100.0, 2) if start > 0 else None
    peak = vals[0]
    max_dd = 0.0
    for v in vals:
        if v > peak:
            peak = v
        if peak > 0:
            dd = (v / peak - 1.0) * 100.0
            if dd < max_dd:
                max_dd = dd
    return {
        "count": len(vals),
        "start": round(start, 2),
        "end": round(end, 2),
        "chg_pct": chg_pct,
        "max_drawdown_pct": round(max_dd, 2),
    }


def _mer_diagnosis(cards: list[dict[str, Any]], breadth: dict[str, Any]) -> list[dict[str, str]]:
    """把 5 张 MER 指数与市场广度压成 2–4 条规则推导结论（对齐 market_pulse_formatters._diagnosis）。"""
    out: list[dict[str, str]] = []
    by_key = {str(c.get("key") or ""): c for c in cards}
    cpi = by_key.get("cpi")
    mpi = by_key.get("mpi")
    pri = by_key.get("pri")
    if cpi and cpi.get("chg30") is not None:
        v = float(cpi["chg30"])
        if v >= 3.0:
            out.append(
                {
                    "text": f"CPI 近 30 日 {v:+.2f}%：消费品物价整体走强，库存成品可适当逢高分批挂卖。",
                    "tone": "positive",
                }
            )
        elif v <= -3.0:
            out.append(
                {"text": f"CPI 近 30 日 {v:+.2f}%：物价承压回调，成品挂单避免长时间高位排队。", "tone": "negative"}
            )
        else:
            out.append({"text": f"CPI 近 30 日 {v:+.2f}%：消费品价格区间震荡，整体通胀温和。", "tone": "neutral"})
    if mpi and cpi and mpi.get("chg30") is not None and cpi.get("chg30") is not None:
        diff = float(mpi["chg30"]) - float(cpi["chg30"])
        if diff >= 3.0:
            out.append(
                {
                    "text": f"矿价（MPI）较消费品（CPI）强 {diff:+.2f}pp：上游原料涨幅快于成品，制造毛利承压。",
                    "tone": "warning",
                }
            )
        elif diff <= -3.0:
            out.append(
                {
                    "text": f"矿价（MPI）较消费品（CPI）弱 {diff:+.2f}pp：原料成本相对走低，利好常规制造。",
                    "tone": "positive",
                }
            )
    if pri and pri.get("chg30") is not None:
        pv = float(pri["chg30"])
        out.append(
            {
                "text": f"产成品指数（PRI）近 30 日 {pv:+.2f}%：反映主要工业制成品景气度。",
                "tone": "positive" if pv > 0 else ("negative" if pv < 0 else "neutral"),
            }
        )
    adv = breadth.get("advancers")
    dec = breadth.get("decliners")
    if adv is not None and dec is not None:
        total = max(1, int(adv) + int(dec))
        ratio = int(adv) / total * 100.0
        tone = "positive" if ratio >= 55 else ("negative" if ratio <= 45 else "neutral")
        out.append(
            {
                "text": f"市场宽度：涨 {int(adv)} / 跌 {int(dec)} / 平 {int(breadth.get('unchanged') or 0)}（上涨占比 {ratio:.1f}%）。",
                "tone": tone,
            }
        )
    return out


# ════════════════════════════════════════════════════════════════
#  1. Watchlist 全闭环
# ════════════════════════════════════════════════════════════════


@router.get("/watchlist")
def list_watchlist(
    region: str | None = Query(default=None),
    region_id: int | None = Query(default=None),
    sort: str = Query(default="updated"),
) -> dict[str, Any]:
    """查询关注物品列表，支持 5 枢纽筛选、added_price 涨跌幅、距预警线距离与 icon_url。"""
    table = _watchlist_table_name()
    if not table:
        return {"items": [], "hubs": _HUB_LIST, "total": 0}
    db = get_db()
    rows = [dict(r) for r in db.query_all("user", f"SELECT * FROM {table} ORDER BY id DESC")]
    filter_rid: int | None = None
    if region_id and int(region_id) > 0:
        filter_rid = int(region_id)
    elif region and region.strip():
        key = region.strip().lower()
        if key not in ("all", "全部"):
            filter_rid = _REGION_ID_BY_NAME.get(key)

    if filter_rid is not None:
        rows = [
            r
            for r in rows
            if int(r.get("region_id") or _resolve_region_id(r.get("region"), None) or _DEFAULT_REGION_ID) == filter_rid
        ]

    type_ids = [int(r["type_id"]) for r in rows if r.get("type_id")]
    names = _resolve_type_names(type_ids)
    tids_by_region: dict[int, list[int]] = {}
    for r in rows:
        tid = int(r.get("type_id") or 0)
        if tid <= 0:
            continue
        rid = int(r.get("region_id") or _resolve_region_id(r.get("region"), None) or _DEFAULT_REGION_ID)
        tids_by_region.setdefault(rid, []).append(tid)
    prices_by_region = {rid: _latest_prices_map(tids, rid) for rid, tids in tids_by_region.items()}
    enriched = [_enrich_watchlist_row(r, names, prices_by_region, _DEFAULT_REGION_ID) for r in rows]

    sort_key = (sort or "updated").strip().lower()
    if sort_key == "name":
        enriched.sort(key=lambda x: str(x.get("name") or ""))
    elif sort_key == "chg_desc":
        enriched.sort(key=lambda x: (x["added_chg_pct"] is None, -(x["added_chg_pct"] or 0.0)))
    elif sort_key == "chg_asc":
        enriched.sort(key=lambda x: (x["added_chg_pct"] is None, x["added_chg_pct"] or 0.0))
    elif sort_key == "alert":
        enriched.sort(key=lambda x: (not x["alert_triggered"], int(x.get("id") or 0)))

    return {"items": enriched, "hubs": _HUB_LIST, "total": len(enriched)}


@router.get("/watchlist/alerts")
def watchlist_alerts(
    cooldown_minutes: float = Query(default=0.0, ge=0.0, le=1440.0),
    accounting_level: int = Query(default=5, ge=0, le=5),
    broker_level: int = Query(default=5, ge=0, le=5),
) -> dict[str, Any]:
    """60 秒关注列表告警轮询接口：复用 `watchlist_manager.check_price_changes` 返回触发条目与摘要。"""
    sales_tax_pct, broker_fee_pct = _calc_tax_rates(accounting_level, broker_level)
    alerts: list[dict[str, Any]] = []
    try:
        from services.market import watchlist_manager

        raw_alerts = watchlist_manager.check_price_changes(
            cooldown_minutes=float(cooldown_minutes),
            sales_tax_rate=sales_tax_pct / 100.0,
            broker_fee_rate=broker_fee_pct / 100.0,
        )
        alerts = [a for a in (raw_alerts or []) if isinstance(a, dict)]
    except Exception:
        log.warning("执行关注列表告警检测失败", exc_info=True)
        return {"count": 0, "threshold_count": 0, "alerts": [], "summary": ""}

    threshold_alerts = [a for a in alerts if str(a.get("alert_type") or "") != "price_change"]
    summary = " · ".join(str(a.get("message") or a.get("name") or "") for a in (threshold_alerts or alerts)[:3])
    return {
        "count": len(alerts),
        "threshold_count": len(threshold_alerts),
        "alerts": alerts,
        "summary": summary,
    }


@router.get("/watchlist/{item_id}/detail")
def watchlist_item_detail(
    item_id: int,
    days: int = Query(default=90, ge=7, le=365),
    include_materials: bool = Query(default=True),
) -> dict[str, Any]:
    """关注物品详情：5 周期价格对比(1d/7d/14d/30d/90d)、参考线、笔记、2 级 BOM 归一化曲线 + 6 列 BOM 成本表。"""
    table = _watchlist_table_name()
    if not table:
        raise HTTPException(status_code=404, detail="关注列表表不存在")
    db = get_db()
    cur = _find_watchlist_row(db, table, item_id)
    if cur is None:
        raise HTTPException(status_code=404, detail=f"关注列表中未找到 id/type_id={item_id}")

    tid = int(cur.get("type_id") or 0)
    rid = int(cur.get("region_id") or _resolve_region_id(cur.get("region"), None) or _DEFAULT_REGION_ID)
    names = _resolve_type_names([tid])
    prices = _latest_prices_map([tid], rid)
    item_info = _enrich_watchlist_row(cur, names, {rid: prices}, _DEFAULT_REGION_ID)

    hist_rows, source = _read_item_history(tid, rid, max(int(days), 95))
    pairs = [(str(r.get("date") or "")[:10], float(r.get("average") or 0.0)) for r in hist_rows if r.get("average")]
    anchor = date.fromisoformat(pairs[-1][0]) if pairs else date.today()
    cur_sell = item_info.get("last_sell_price") or (pairs[-1][1] if pairs else None)
    cur_buy = item_info.get("last_buy_price")
    added_price = item_info.get("added_price")

    def _cmp_row(label: str, caliber: str, ref_price: float | None, period: str) -> dict[str, Any]:
        cur_sell_f = _parse_pos_float_opt(cur_sell)
        delta = (
            round(cur_sell_f - ref_price, 2)
            if (cur_sell_f is not None and ref_price is not None and ref_price > 0)
            else None
        )
        pct = (
            round((cur_sell_f - ref_price) / ref_price * 100.0, 2)
            if (cur_sell_f is not None and delta is not None and ref_price is not None and ref_price > 0)
            else None
        )
        return {
            "period": period,
            "label": label,
            "caliber": caliber,
            "price": round(ref_price, 2) if ref_price is not None else None,
            "delta": delta,
            "pct": pct,
        }

    comparisons = [
        _cmp_row("当前", "挂单卖价", cur_sell, "current"),
        _cmp_row("加入时", "加入锚点", added_price, "added"),
    ]
    for offset in _DETAIL_OFFSETS:
        comparisons.append(_cmp_row(f"{offset}天前", "成交均价", _nearest_price(pairs, offset, anchor), f"{offset}d"))

    ref_lines: list[dict[str, Any]] = []
    if item_info.get("price_threshold_buy"):
        ref_lines.append(
            {"value": item_info["price_threshold_buy"], "label": "进料预警", "color": "#50fa7b", "kind": "buy_alert"}
        )
    if item_info.get("price_threshold_sell"):
        ref_lines.append(
            {"value": item_info["price_threshold_sell"], "label": "止盈预警", "color": "#ff5555", "kind": "sell_alert"}
        )
    if added_price:
        ref_lines.append({"value": added_price, "label": "加入锚点", "color": "#8be9fd", "kind": "added"})

    candles = _build_candles_with_ma(hist_rows[-int(days) :])
    bom_rows: list[dict[str, Any]] = []
    bom_series: list[dict[str, Any]] = []
    bom_hint = ""
    if include_materials and tid > 0:
        try:
            from services.industry.bom_expander import expand_bom

            hub_name = _REGION_NAME_BY_ID.get(rid, "Jita")
            expanded = expand_bom(
                type_id=tid,
                quantity=1,
                bp_me=0,
                price_hub=hub_name,
                price_type="sell",
                max_depth=_BOM_MAX_DEPTH,
            )
            nodes = _bom_nodes_flatten(expanded.get("tree") if isinstance(expanded, dict) else None, _BOM_MAX_DEPTH)
            node_tids = [int(n["type_id"]) for n in nodes]
            snaps = _read_price_snapshots(node_tids, rid, days=max(int(days), 35))
            latest_map = _latest_prices_map(node_tids, rid)

            picked: list[dict[str, Any]] = []
            for n in nodes:
                ntid = int(n["type_id"])
                pts = snaps.get(ntid) or []
                latest_p = _parse_pos_float_opt(latest_map.get(ntid, {}).get("sell_price")) or (
                    pts[-1][1] if pts else n.get("unit_price")
                )
                ago_30 = _nearest_price(pts, 30, anchor) if pts else None
                chg_30 = (
                    round((latest_p - ago_30) / ago_30 * 100.0, 2) if (latest_p and ago_30 and ago_30 > 0) else None
                )
                row_data = {
                    "type_id": ntid,
                    "name": n["name"],
                    "level": int(n["level"]),
                    "indent": int(n["indent"]),
                    "qty": n["qty"],
                    "price": round(latest_p, 2) if latest_p is not None else None,
                    "price_30d_ago": round(ago_30, 2) if ago_30 is not None else None,
                    "chg_30d_pct": chg_30,
                    "caliber": "挂单卖价",
                }
                bom_rows.append(row_data)
                if pts:
                    picked.append({"node": n, "pts": pts, "price": latest_p or 0.0})

            picked.sort(key=lambda it: (int(it["node"]["level"]) != 0, -float(it["price"]) * float(it["node"]["qty"])))
            for idx, it in enumerate(picked[:_BOM_MAX_SERIES]):
                pts = it["pts"][-int(days) :]
                base_val = pts[0][1] if pts and pts[0][1] > 0 else 1.0
                bom_series.append(
                    {
                        "type_id": int(it["node"]["type_id"]),
                        "label": str(it["node"]["name"]),
                        "color": _SERIES_COLORS[idx % len(_SERIES_COLORS)],
                        "points": [
                            {"date": d, "raw_price": round(v, 4), "value": round(v / base_val * 100.0, 2)}
                            for d, v in pts
                        ],
                    }
                )
            bom_hint = (
                f"已展开 {len(bom_rows)} 个 2 级 BOM 节点，叠加 {len(bom_series)} 条归一化曲线（基期=100）。"
                if bom_rows
                else "该物品暂无可展开的蓝图制造链。"
            )
        except Exception:
            log.debug("展开关注物品 2 级 BOM 失败 type_id=%s", tid, exc_info=True)
            bom_hint = "展开制造材料失败，请稍后重试。"

    return {
        "item": item_info,
        "note": item_info["note"],
        "notes": item_info["notes"],
        "source": source,
        "latest_buy_price": cur_buy,
        "latest_sell_price": cur_sell,
        "comparisons": comparisons,
        "ref_lines": ref_lines,
        "candles": candles,
        "bom_rows": bom_rows,
        "bom_series": bom_series,
        "bom_hint": bom_hint,
    }


@router.post("/watchlist")
def add_watchlist_item(payload: dict[str, Any]) -> dict[str, Any]:
    """向关注列表添加或更新物品（新增时记录 added_price 锚点）。"""
    db = get_db()
    tid = int(payload.get("type_id") or 0)
    if tid <= 0:
        raise HTTPException(status_code=400, detail="type_id 必须为正整数")
    rid = _resolve_region_id(payload.get("region"), payload.get("region_id"))
    note = str(payload.get("note") if "note" in payload else (payload.get("notes") or ""))
    buy_th = _parse_pos_float_opt(payload.get("price_threshold_buy", payload.get("buy_threshold")))
    sell_th = _parse_pos_float_opt(payload.get("price_threshold_sell", payload.get("sell_threshold")))
    vol_ratio = _parse_pos_float_opt(payload.get("volume_ratio_threshold"))
    min_spread = _parse_pos_float_opt(payload.get("min_net_spread_pct"))
    added_price: float | None = None
    row_id: int | None = None
    table = _watchlist_table_name() or "watchlist_items"
    if table == "watchlist_items":
        existing = db.query_one(
            "user",
            "SELECT id, added_price FROM watchlist_items WHERE type_id = ? AND region_id = ?",
            (tid, rid),
        )
        if existing:
            row_id = int(existing["id"])
            added_price = existing["added_price"]
            db.execute_write(
                "user",
                "UPDATE watchlist_items SET note = ?, price_threshold_buy = ?, price_threshold_sell = ?, "
                "volume_ratio_threshold = ?, min_net_spread_pct = ?, "
                "updated_at = datetime('now') WHERE id = ?",
                (note, buy_th, sell_th, vol_ratio, min_spread, row_id),
            )
        else:
            added_price = _resolve_added_price(tid, rid)
            db.execute_write(
                "user",
                "INSERT INTO watchlist_items (type_id, region_id, note, price_threshold_buy, price_threshold_sell, "
                "volume_ratio_threshold, min_net_spread_pct, added_price) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (tid, rid, note, buy_th, sell_th, vol_ratio, min_spread, added_price),
            )
            created = db.query_one(
                "user",
                "SELECT id FROM watchlist_items WHERE type_id = ? AND region_id = ? ORDER BY id DESC LIMIT 1",
                (tid, rid),
            )
            row_id = int(created["id"]) if created else None
    else:
        region_name = str(payload.get("region") or _REGION_NAME_BY_ID.get(rid, "Jita"))
        db.execute_write(
            "user",
            "INSERT OR IGNORE INTO watchlist (type_id, region, note) VALUES (?, ?, ?)",
            (tid, region_name, note),
        )
    get_event_bus().publish(
        EVENT_WATCHLIST_CHANGED,
        {"action": "add", "id": row_id, "type_id": tid, "region_id": rid},
    )
    return {"ok": True, "id": row_id, "type_id": tid, "region_id": rid, "added_price": added_price}


@router.patch("/watchlist/{item_id}")
def update_watchlist_item(item_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    """更新关注物品的买卖价阈值与备注（优先按主键 id 精确操作，兼容按 type_id 兜底）。"""
    table = _watchlist_table_name()
    if not table:
        raise HTTPException(status_code=404, detail="关注列表表不存在")
    db = get_db()
    cur = _find_watchlist_row(db, table, item_id)
    if cur is None:
        raise HTTPException(status_code=404, detail=f"关注列表中未找到 id/type_id={item_id}")
    row_id = int(cur["id"])
    has_note = "note" in payload or "notes" in payload
    raw_note = payload.get("note") if "note" in payload else payload.get("notes")
    note = str(raw_note or "") if has_note else str(cur.get("note") or "")
    if table == "watchlist_items":
        buy_th = (
            _parse_pos_float_opt(payload.get("price_threshold_buy", payload.get("buy_threshold")))
            if ("price_threshold_buy" in payload or "buy_threshold" in payload)
            else cur.get("price_threshold_buy")
        )
        sell_th = (
            _parse_pos_float_opt(payload.get("price_threshold_sell", payload.get("sell_threshold")))
            if ("price_threshold_sell" in payload or "sell_threshold" in payload)
            else cur.get("price_threshold_sell")
        )
        vol_ratio = (
            _parse_pos_float_opt(payload.get("volume_ratio_threshold"))
            if "volume_ratio_threshold" in payload
            else cur.get("volume_ratio_threshold")
        )
        min_spread = (
            _parse_pos_float_opt(payload.get("min_net_spread_pct"))
            if "min_net_spread_pct" in payload
            else cur.get("min_net_spread_pct")
        )
        db.execute_write(
            "user",
            "UPDATE watchlist_items SET note = ?, price_threshold_buy = ?, price_threshold_sell = ?, "
            "volume_ratio_threshold = ?, min_net_spread_pct = ?, updated_at = datetime('now') WHERE id = ?",
            (note, buy_th, sell_th, vol_ratio, min_spread, row_id),
        )
        updated = db.query_one("user", "SELECT * FROM watchlist_items WHERE id = ? LIMIT 1", (row_id,))
        get_event_bus().publish(
            EVENT_WATCHLIST_CHANGED,
            {"action": "update", "id": row_id, "type_id": int(cur.get("type_id") or 0)},
        )
        item_dict = dict(updated) if updated else {}
        if item_dict:
            item_dict["notes"] = str(item_dict.get("note") or "")
        return {"ok": True, "item": item_dict}

    db.execute_write("user", "UPDATE watchlist SET note = ? WHERE id = ?", (note, row_id))
    get_event_bus().publish(
        EVENT_WATCHLIST_CHANGED,
        {"action": "update", "id": row_id, "type_id": int(cur.get("type_id") or 0)},
    )
    return {"ok": True, "id": row_id, "type_id": int(cur.get("type_id") or 0), "note": note, "notes": note}


@router.delete("/watchlist/{item_id}")
def delete_watchlist_item(item_id: int) -> dict[str, Any]:
    """从关注列表移除物品（优先按主键 id 精确删除，兼容按 type_id 兜底）。"""
    table = _watchlist_table_name()
    deleted_id: int | None = None
    deleted_tid: int | None = None
    if table:
        db = get_db()
        cur = _find_watchlist_row(db, table, item_id)
        if cur is not None:
            deleted_id = int(cur["id"])
            deleted_tid = int(cur.get("type_id") or 0)
            db.execute_write("user", f"DELETE FROM {table} WHERE id = ?", (deleted_id,))
            get_event_bus().publish(
                EVENT_WATCHLIST_CHANGED,
                {"action": "delete", "id": deleted_id, "type_id": deleted_tid},
            )
    return {"ok": True, "id": deleted_id, "type_id": deleted_tid if deleted_tid is not None else int(item_id)}


# ════════════════════════════════════════════════════════════════
#  2. Pulse 概览 + 异动 + 单品详情 + K 线
# ════════════════════════════════════════════════════════════════


_overview_cache = TtlLRUCache(max_size=32, ttl_seconds=30)


@router.get("/overview")
def pulse_overview(
    region_id: int = Query(default=_DEFAULT_REGION_ID),
    days: int = Query(default=90, ge=7, le=365),
    chain_key: str = Query(default=""),
    catalog_query: str = Query(default=""),
    catalog_role: str = Query(default="product"),
) -> dict[str, Any]:
    """市场脉冲概览：指数卡片、动态产业链剪刀差曲线与产业链目录表（带 30 秒 TTL 缓存）。"""
    rid = int(region_id)
    req_key = (chain_key or "").strip()
    cat_q = (catalog_query or "").strip()
    cat_role = (catalog_role or "product").strip() or "product"
    cache_gen = 0
    try:
        from services.esi.data_sync_service import get_cache_generation

        cache_gen = int(get_cache_generation())
    except Exception:
        log.debug("读取缓存代际失败，退回 0", exc_info=True)
    cache_key = f"{rid}|{int(days)}|{req_key}|{cat_q}|{cat_role}|{cache_gen}"
    cached = _overview_cache.get(cache_key)
    if isinstance(cached, dict):
        return cached

    pq_ready = history_parquet_store.has_parquet_history()
    latest = history_parquet_store.query_latest_history_date() if pq_ready else None

    index_cards: list[dict[str, Any]] = []
    try:
        from services.market.market_index_service import get_index_cards

        index_cards = list(get_index_cards(region_id=rid) or [])
    except Exception:
        log.debug("获取 index_cards 失败", exc_info=True)

    chains: list[dict[str, Any]] = []
    try:
        from services.market.market_chain_service import get_dynamic_chains

        chains = list(get_dynamic_chains(region_id=rid, days=int(days)) or [])
    except Exception:
        log.warning("调用 get_dynamic_chains 失败", exc_info=True)

    active_chain = None
    if chains:
        req_key = (chain_key or "").strip()
        active_chain = next((c for c in chains if str(c.get("key") or "") == req_key), None) or chains[0]

    catalog: list[dict[str, Any]] = []
    selected_key = str(active_chain.get("key") or "") if isinstance(active_chain, dict) else ""
    if selected_key:
        try:
            from services.market.market_chain_service import search_chain_catalog

            catalog = list(
                search_chain_catalog(
                    selected_key,
                    region_id=rid,
                    query=(catalog_query or "").strip(),
                    role=(catalog_role or "product").strip() or "product",
                )
                or []
            )
        except Exception:
            log.debug("调用 search_chain_catalog 失败 key=%s", selected_key, exc_info=True)
            if isinstance(active_chain, dict):
                catalog = list(active_chain.get("components") or [])

    raw_indices: list[dict[str, Any]] = []
    if _table_exists("mkt", "market_index_daily"):
        try:
            raw_indices = [
                dict(r)
                for r in get_db().query_all(
                    "mkt",
                    "SELECT * FROM market_index_daily ORDER BY date DESC LIMIT 60",
                )
            ]
        except Exception:
            log.debug("读取 market_index_daily 失败", exc_info=True)

    result: dict[str, Any] = {
        "region_id": rid,
        "days": int(days),
        "parquet_ready": pq_ready,
        "latest_date": latest,
        "selected_chain_key": selected_key,
        "index_cards": index_cards,
        "indices": raw_indices,
        "chains": chains,
        "active_chain": active_chain,
        "catalog": catalog,
    }
    _overview_cache.set(cache_key, result)
    return result


@router.get("/chain/{chain_key}")
def pulse_single_chain(
    chain_key: str,
    region_id: int = Query(default=_DEFAULT_REGION_ID),
    days: int = Query(default=90, ge=7, le=365),
    catalog_query: str = Query(default=""),
    catalog_role: str = Query(default="product"),
) -> dict[str, Any]:
    """轻量单链查询：仅读取/计算指定产业链与目录，不重算 MER 与其他链。"""
    rid = int(region_id)
    req_key = (chain_key or "").strip()
    if not req_key:
        raise HTTPException(status_code=400, detail="chain_key 不能为空")
    cat_q = (catalog_query or "").strip()
    cat_role = (catalog_role or "product").strip() or "product"
    cache_key = f"{rid}|{int(days)}|{req_key}|{cat_q}|{cat_role}|{_pulse_cache_gen()}"
    cached = _PULSE_CHAIN_CACHE.get(cache_key)
    if isinstance(cached, dict):
        return cached

    active_chain = None
    try:
        from services.market.market_chain_service import get_dynamic_chains

        chains = list(get_dynamic_chains(region_id=rid, days=int(days)) or [])
        active_chain = next((c for c in chains if str(c.get("key") or "") == req_key), None)
    except Exception:
        log.warning("查询单链失败 chain_key=%s", req_key, exc_info=True)

    if active_chain is None:
        raise HTTPException(status_code=404, detail=f"未找到产业链：{req_key}")

    catalog: list[dict[str, Any]] = []
    try:
        from services.market.market_chain_service import search_chain_catalog

        catalog = list(
            search_chain_catalog(
                req_key,
                region_id=rid,
                query=(catalog_query or "").strip(),
                role=(catalog_role or "product").strip() or "product",
            )
            or []
        )
    except Exception:
        log.debug("查询单链 catalog 失败 chain_key=%s", req_key, exc_info=True)
        catalog = list(active_chain.get("components") or [])

    payload = {"ok": True, "chain": active_chain, "catalog": catalog}
    _PULSE_CHAIN_CACHE.set(cache_key, payload)
    return payload


@router.get("/movers")
def pulse_movers(
    region_id: int = Query(default=_DEFAULT_REGION_ID),
    min_daily_isk: float = Query(default=500_000_000.0, ge=0.0),
    accounting_level: int = Query(default=5, ge=0, le=5),
    broker_level: int = Query(default=5, ge=0, le=5),
    limit: int = Query(default=_MOVER_CAP, ge=1, le=100),
) -> dict[str, Any]:
    """市场异动：3 类核心交易信号表 + 涨跌/价差桶 + 影响我的生产计划成本异动表。"""
    rid = int(region_id)
    sales_tax_pct, broker_fee_pct = _calc_tax_rates(accounting_level, broker_level)
    plan_sig = ""
    try:
        with get_db().connect("user") as uconn:
            r = uconn.execute("SELECT COUNT(*), COALESCE(MAX(id), 0) FROM production_plans").fetchone()
            if r:
                plan_sig = f"{r[0]}:{r[1]}"
    except Exception:
        log.debug("读取市场异动计划签名失败", exc_info=True)
    movers_key = f"{rid}|{float(min_daily_isk):.0f}|{int(accounting_level)}|{int(broker_level)}|{int(limit)}|{plan_sig}|{_pulse_cache_gen()}"
    cached_movers = _PULSE_MOVERS_CACHE.get(movers_key)
    if isinstance(cached_movers, dict):
        return cached_movers
    filtered: dict[str, Any] = {
        "gainers": [],
        "losers": [],
        "spread_expanders": [],
        "pullback_materials": [],
        "volume_spikes": [],
        "net_spread_ops": [],
        "min_daily_isk": float(min_daily_isk),
        "sales_tax_pct": sales_tax_pct,
        "broker_fee_pct": broker_fee_pct,
    }
    try:
        from services.market.market_chain_service import get_filtered_movers

        res = get_filtered_movers(
            region_id=rid,
            min_daily_isk=float(min_daily_isk),
            sales_tax_pct=sales_tax_pct,
            broker_fee_pct=broker_fee_pct,
            limit=int(limit),
        )
        if isinstance(res, dict):
            filtered.update(res)
    except Exception:
        log.warning("调用 get_filtered_movers 失败", exc_info=True)

    plan_cost_impacts: list[dict[str, Any]] = []
    try:
        from services.market.market_chain_service import get_plan_cost_impacts

        plan_cost_impacts = list(get_plan_cost_impacts(region_id=rid, limit=int(limit)) or [])
    except Exception:
        log.debug("调用 get_plan_cost_impacts 失败", exc_info=True)

    affected_alerts: list[dict[str, Any]] = []
    try:
        from services.market.market_chain_service import get_affected_plan_alerts

        raw_alerts = list(get_affected_plan_alerts(region_id=rid, days=7, limit=int(limit)) or [])
        for a in raw_alerts:
            if not isinstance(a, dict):
                continue
            src = str(a.get("source") or "")
            affected_alerts.append({**a, "source_label": _ALERT_SOURCE_LABELS.get(src, src or "产线/机库")})
    except Exception:
        log.debug("调用 get_affected_plan_alerts 失败", exc_info=True)

    movers_payload = {
        "region_id": rid,
        "min_daily_isk": float(min_daily_isk),
        "sales_tax_pct": sales_tax_pct,
        "broker_fee_pct": broker_fee_pct,
        "signals": {
            "pullback_materials": filtered.get("pullback_materials", []),
            "volume_spikes": filtered.get("volume_spikes", []),
            "net_spread_ops": filtered.get("net_spread_ops", []),
        },
        "gainers": filtered.get("gainers", []),
        "losers": filtered.get("losers", []),
        "spread_expanders": filtered.get("spread_expanders", []),
        "pullback_materials": filtered.get("pullback_materials", []),
        "volume_spikes": filtered.get("volume_spikes", []),
        "net_spread_ops": filtered.get("net_spread_ops", []),
        "plan_cost_impacts": plan_cost_impacts,
        "affected_alerts": affected_alerts,
    }
    _PULSE_MOVERS_CACHE.set(movers_key, movers_payload)
    return movers_payload


@router.get("/item/{type_id}/detail")
def pulse_item_detail(
    type_id: int,
    region_id: int = Query(default=_DEFAULT_REGION_ID),
    days: int = Query(default=90, ge=7, le=365),
    accounting_level: int = Query(default=5, ge=0, le=5),
    broker_level: int = Query(default=5, ge=0, le=5),
    hangar_id: int | None = Query(default=None),
) -> dict[str, Any]:
    """单品详情抽屉：价格带、工业锚点 pills、1-tick 市场建议、7 列上游 BOM 传导表与 K 线均线。"""
    tid = int(type_id)
    rid = int(region_id)
    sales_tax_pct, broker_fee_pct = _calc_tax_rates(accounting_level, broker_level)

    kline_raw: dict[str, Any] = {}
    try:
        from services.market.market_chain_service import get_item_kline

        kline_raw = dict(get_item_kline(tid, region_id=rid, days=int(days)) or {})
    except Exception:
        log.debug("调用 get_item_kline 失败 type_id=%s", tid, exc_info=True)

    raw_candles = list(kline_raw.get("candles") or [])
    if not raw_candles:
        eff_rid = _PLEX_REGION_ID if (tid == _PLEX_TYPE_ID and rid == _DEFAULT_REGION_ID) else rid
        hist_rows, source = _read_item_history(tid, eff_rid, int(days))
        candles = _build_candles_with_ma(hist_rows)
    else:
        source = "market_chain"
        candles = _build_candles_with_ma(raw_candles)

    price_band = [{"date": c["date"], "low": c["low"], "high": c["high"], "average": c["average"]} for c in candles]
    volume_bars = [{"date": c["date"], "volume": c["volume"]} for c in candles]

    names = _resolve_type_names([tid])
    item_name = str(kline_raw.get("name") or names.get(tid) or f"Type #{tid}")
    if item_name.isdigit():
        item_name = names.get(tid, f"Type #{tid}")

    anchors: list[dict[str, Any]] = []
    try:
        from services.market.market_chain_service import get_item_industrial_anchors

        anchors = list(get_item_industrial_anchors(tid, region_id=rid, hangar_id=hangar_id) or [])
    except Exception:
        log.debug("调用 get_item_industrial_anchors 失败 type_id=%s", tid, exc_info=True)

    advice: dict[str, Any] = {}
    try:
        from services.market.market_advice_service import get_trade_advice

        advice = dict(
            get_trade_advice(
                tid,
                region_id=rid,
                broker_pct=broker_fee_pct,
                sales_tax_pct=sales_tax_pct,
            )
            or {}
        )
    except Exception:
        log.warning("调用 get_trade_advice 失败 type_id=%s", tid, exc_info=True)

    transmission_chain: list[dict[str, Any]] = []
    try:
        from services.market.market_chain_service import get_transmission_chain

        transmission_chain = list(get_transmission_chain(tid, depth=_BOM_MAX_DEPTH, region_id=rid) or [])
    except Exception:
        log.debug("调用 get_transmission_chain 失败 type_id=%s", tid, exc_info=True)

    latest_quote = _latest_prices_map([tid], rid).get(tid, {})
    return {
        "type_id": tid,
        "name": item_name,
        "icon_url": f"/api/icons/{tid}.png",
        "region_id": rid,
        "source": source,
        "latest_buy_price": kline_raw.get("buy_price", latest_quote.get("buy_price")),
        "latest_sell_price": kline_raw.get("sell_price", latest_quote.get("sell_price")),
        "price_band": price_band,
        "volume_bars": volume_bars,
        "anchors": anchors,
        "ref_lines": anchors,
        "advice": advice,
        "transmission_chain": transmission_chain,
        "candles": candles,
        "intraday": list(kline_raw.get("intraday") or []),
        "multibuy_text": _strip_multibuy_text(format_multibuy([{"name": item_name, "quantity": 1}])),
    }


@router.get("/item/{type_id}/kline")
def item_kline(
    type_id: int,
    days: int = Query(default=120, ge=7, le=365),
    region_id: int = Query(default=_DEFAULT_REGION_ID),
) -> dict[str, Any]:
    """读取单品日线（优先 DuckDB Parquet，回退 SQLite）并计算 MA5/MA10/MA20。"""
    eff_region_id = (
        _PLEX_REGION_ID if (int(type_id) == _PLEX_TYPE_ID and int(region_id) == _DEFAULT_REGION_ID) else int(region_id)
    )
    rows, source = _read_item_history(int(type_id), eff_region_id, int(days))
    if not rows and eff_region_id != int(region_id):
        rows, source = _read_item_history(int(type_id), int(region_id), int(days))
    candles = _build_candles_with_ma(rows)
    names = _resolve_type_names([int(type_id)])
    latest_price = _latest_prices_map([int(type_id)], int(region_id)).get(int(type_id), {})
    return {
        "type_id": int(type_id),
        "name": names.get(int(type_id), f"Type #{type_id}"),
        "region_id": int(region_id),
        "source": source,
        "latest_buy_price": latest_price.get("buy_price"),
        "latest_sell_price": latest_price.get("sell_price"),
        "items": candles,
    }


# ════════════════════════════════════════════════════════════════
#  3. PLEX & SP 农场
# ════════════════════════════════════════════════════════════════


def _build_sp_holdings_view(
    holdings: dict[str, Any],
    plex_price: float,
    ext_price: float,
    inj_price: float,
    sales_tax_pct: float,
) -> dict[str, Any]:
    tax_rate = max(0.0, float(sales_tax_pct)) / 100.0

    def _row(key: str, type_id: int, label: str, qty: int, cost: float, mkt: float) -> dict[str, Any]:
        pnl_unit = (mkt * (1.0 - tax_rate) - cost) if (mkt > 0 and cost > 0) else None
        pnl_total = (pnl_unit * qty) if (pnl_unit is not None and qty > 0) else None
        pnl_pct = (pnl_unit / cost * 100.0) if (pnl_unit is not None and cost > 0) else None
        return {
            "key": key,
            "type_id": type_id,
            "label": label,
            "qty": qty,
            "cost": round(cost, 2),
            "market_price": round(mkt, 2) if mkt > 0 else None,
            "pnl_unit": round(pnl_unit, 2) if pnl_unit is not None else None,
            "pnl_total": round(pnl_total, 2) if pnl_total is not None else None,
            "pnl_pct": round(pnl_pct, 2) if pnl_pct is not None else None,
        }

    rows = [
        _row("plex", _PLEX_TYPE_ID, "PLEX", int(holdings["plexQty"]), float(holdings["plexCost"]), plex_price),
        _row(
            "ext",
            _SKILL_EXTRACTOR_TYPE_ID,
            "技能提取器",
            int(holdings["extQty"]),
            float(holdings["extCost"]),
            ext_price,
        ),
        _row(
            "inj",
            _SKILL_INJECTOR_TYPE_ID,
            "大型技能注入器",
            int(holdings["injQty"]),
            float(holdings["injCost"]),
            inj_price,
        ),
    ]
    total_pnl = sum(float(r["pnl_total"] or 0.0) for r in rows)
    has_active = any(r["pnl_total"] is not None for r in rows)
    return {
        **holdings,
        "rows": rows,
        "total_pnl": round(total_pnl, 2) if has_active else None,
        "sales_tax_pct": sales_tax_pct,
    }


@router.get("/plex")
def pulse_plex(
    region_id: int = Query(default=_DEFAULT_REGION_ID),
    days: int = Query(default=365, ge=7, le=365),
    remap_mode: str = Query(default="mapped"),
    implant_bonus: int = Query(default=4, ge=0, le=5),
    biology_level: int = Query(default=5, ge=0, le=5),
    sp_tier: str = Query(default="5to50m"),
    accounting_level: int = Query(default=5, ge=0, le=5),
    broker_level: int = Query(default=5, ge=0, le=5),
    monthly_plex: float = Query(default=500.0, ge=50.0, le=1000.0),
    use_accounting_tax: bool = Query(default=True),
) -> dict[str, Any]:
    """返回 PLEX K 线、SP 训练档案、SP 成本表、1/3/5/10 账号收益曲线、90d/365d 分位线及持仓成本盈亏。"""
    rid = int(region_id)
    eff_acc = int(accounting_level) if use_accounting_tax else 0
    sales_tax_pct, broker_fee_pct = _calc_tax_rates(eff_acc, broker_level)
    plex_key = (
        f"{rid}|{int(days)}|{remap_mode}|{int(implant_bonus)}|{int(biology_level)}|"
        f"{sp_tier}|{eff_acc}|{int(broker_level)}|{float(monthly_plex):.0f}|{_pulse_cache_gen()}"
    )
    cached_plex = _PULSE_PLEX_CACHE.get(plex_key)
    if isinstance(cached_plex, dict):
        return cached_plex

    baro: dict[str, Any] = {}
    try:
        from services.market.market_chain_service import get_economic_barometer, recompute_economic_barometer_in_memory

        raw_baro = get_economic_barometer(
            region_id=rid,
            days=max(365, int(days)),
            remap_mode=remap_mode,
            implant_bonus=int(implant_bonus),
            biology_level=int(biology_level),
            sp_tier=sp_tier,
            sales_tax_pct=sales_tax_pct,
            monthly_plex=float(monthly_plex),
        )
        if isinstance(raw_baro, dict) and raw_baro:
            if raw_baro.get("_raw_series"):
                baro = dict(
                    recompute_economic_barometer_in_memory(
                        raw_baro,
                        days=int(days),
                        remap_mode=remap_mode,
                        implant_bonus=int(implant_bonus),
                        biology_level=int(biology_level),
                        sp_tier=sp_tier,
                        sales_tax_pct=sales_tax_pct,
                        monthly_plex=float(monthly_plex),
                    )
                    or raw_baro
                )
            else:
                baro = dict(raw_baro)
    except Exception:
        log.warning("调用 get_economic_barometer 失败", exc_info=True)

    plex_rows, source = _read_item_history(_PLEX_TYPE_ID, _PLEX_REGION_ID, int(days))
    if not plex_rows:
        plex_rows, source = _read_item_history(_PLEX_TYPE_ID, rid, int(days))
    injector_rows, _ = _read_item_history(_SKILL_INJECTOR_TYPE_ID, rid, int(days))
    extractor_rows, _ = _read_item_history(_SKILL_EXTRACTOR_TYPE_ID, rid, int(days))

    plex_price = float(_parse_pos_float_opt(baro.get("plex_price")) or 0.0)
    ext_price = float(_parse_pos_float_opt(baro.get("extractor_price")) or 0.0)
    inj_price = float(_parse_pos_float_opt(baro.get("injector_price")) or 0.0)
    holdings_view = _build_sp_holdings_view(
        _load_sp_holdings_disk(),
        plex_price=plex_price,
        ext_price=ext_price,
        inj_price=inj_price,
        sales_tax_pct=sales_tax_pct,
    )

    tube_series = list(baro.get("brain_profit_bars") or [])
    mg_series = list(baro.get("brain_monthly_gross_series") or [])
    mn_series = list(baro.get("brain_monthly_net_series") or [])
    dates = list(baro.get("dates") or [])
    account_curves = {
        str(n): {
            "chars": n,
            "monthly_gross": [round(float(v) * n, 2) if v is not None else None for v in mg_series],
            "monthly_net": [round(float(v) * n, 2) if v is not None else None for v in mn_series],
        }
        for n in (1, 3, 5, 10)
    }

    plex_payload = {
        "type_id": _PLEX_TYPE_ID,
        "name": "伊甸币 (PLEX)",
        "source": source,
        "days": int(days),
        "use_accounting_tax": bool(use_accounting_tax),
        "accounting_level": eff_acc,
        "broker_level": int(broker_level),
        "sales_tax_pct": sales_tax_pct,
        "broker_fee_pct": broker_fee_pct,
        "plex_price": baro.get("plex_price"),
        "plex_chg_7d": baro.get("plex_chg_7d"),
        "extractor_price": baro.get("extractor_price"),
        "extractor_chg_7d": baro.get("extractor_chg_7d"),
        "injector_price": baro.get("injector_price"),
        "injector_chg_7d": baro.get("injector_chg_7d"),
        "brain_net_profit": baro.get("brain_net_profit"),
        "brain_margin_pct": baro.get("brain_margin_pct"),
        "omega_monthly_isk": baro.get("omega_monthly_isk"),
        "skill_farm_monthly_net": baro.get("skill_farm_monthly_net"),
        "single_slot_monthly_gross": baro.get("single_slot_monthly_gross"),
        "breakeven_plex_isk": baro.get("breakeven_plex_isk"),
        "breakeven_plex_500": baro.get("breakeven_plex_500"),
        "price_basis_text": baro.get("price_basis_text"),
        "percentiles": {
            "pct_90d": baro.get("plex_pct_90d"),
            "pct_365d": baro.get("plex_pct_365d"),
            "low_365d": baro.get("plex_low_365d"),
            "high_365d": baro.get("plex_high_365d"),
        },
        "training_profile": baro.get("training_profile"),
        "sp_cost_table": list(baro.get("sp_cost_table") or []),
        "dates": dates,
        "plex_candles": list(baro.get("plex_candles") or _build_candles_with_ma(plex_rows)),
        "plex_series": list(baro.get("plex_series") or []),
        "brain_tube_series": tube_series,
        "account_curves": account_curves,
        "holdings": holdings_view,
        "history": plex_rows,
        "sp": {
            "injector_history": injector_rows,
            "extractor_history": extractor_rows,
        },
    }
    _PULSE_PLEX_CACHE.set(plex_key, plex_payload)
    return plex_payload


@router.post("/plex/holdings")
def save_plex_holdings(payload: dict[str, Any]) -> dict[str, Any]:
    """保存 PLEX / 技能提取器 / 技能注入器持仓成本，或从机库自动同步数量。"""
    current = _load_sp_holdings_disk()
    if bool(payload.get("sync_from_assets")):
        try:
            from services.storage import inventory_manager

            hangars = inventory_manager.get_hangars() or []
            counts = {_PLEX_TYPE_ID: 0, _SKILL_EXTRACTOR_TYPE_ID: 0, _SKILL_INJECTOR_TYPE_ID: 0}
            for hg in hangars:
                hid = int(hg.get("id") or 0)
                if hid <= 0:
                    continue
                for row in inventory_manager.get_inventory_rows(hid) or []:
                    tid = int(row.get("type_id") or 0)
                    if tid in counts:
                        counts[tid] += int(row.get("quantity") or 0)
            current["plexQty"] = counts[_PLEX_TYPE_ID]
            current["extQty"] = counts[_SKILL_EXTRACTOR_TYPE_ID]
            current["injQty"] = counts[_SKILL_INJECTOR_TYPE_ID]
        except Exception as exc:
            log.warning("从机库同步 PLEX/SP 持仓数量失败", exc_info=True)
            raise HTTPException(status_code=500, detail=f"从机库同步持仓失败：{exc}") from exc
    else:
        for qty_key in ("plexQty", "extQty", "injQty"):
            if qty_key in payload:
                current[qty_key] = max(0, int(_parse_float_opt(payload.get(qty_key)) or 0))
        for cost_key in ("plexCost", "extCost", "injCost"):
            if cost_key in payload:
                current[cost_key] = max(0.0, float(_parse_float_opt(payload.get(cost_key)) or 0.0))

    try:
        _save_sp_holdings_disk(current)
    except Exception as exc:
        log.warning("保存 sp_holdings_cost.json 失败", exc_info=True)
        raise HTTPException(status_code=500, detail=f"保存持仓成本失败：{exc}") from exc

    return {"ok": True, "holdings": current}


# ════════════════════════════════════════════════════════════════
#  4. LP 商店兑换率与 BPC 缺口拆解
# ════════════════════════════════════════════════════════════════


@router.get("/lp")
def pulse_lp(
    region_id: int = Query(default=_DEFAULT_REGION_ID),
    limit: int = Query(default=200, ge=10, le=500),
    faction: str = Query(default=""),
    corp_id: int = Query(default=0),
    q: str = Query(default=""),
    price_basis: str = Query(default="sell"),
    offer_type: str = Query(default="all"),
    min_daily_isk: float = Query(default=0.0, ge=0.0),
    min_liquidity: float = Query(default=0.0, ge=0.0),
    min_profit: float = Query(default=-1e18),
    sort_by: str = Query(default="isk_per_lp"),
    fav_only: bool = Query(default=False),
    favorite_corps: str = Query(default=""),
    accounting_level: int = Query(default=5, ge=0, le=5),
    broker_level: int = Query(default=5, ge=0, le=5),
    solar_system_id: int | None = Query(default=None),
) -> dict[str, Any]:
    """LP 商店兑换排行：复用 `getlpstore.get_lp_exchange_rates`，含税费、BPC BOM 成本与 12 列完整指标。"""
    sales_tax_pct, broker_fee_pct = _calc_tax_rates(accounting_level, broker_level)
    try:
        from services.importers.getlpstore import get_lp_exchange_rates

        res = get_lp_exchange_rates(
            region_id=int(region_id),
            limit=0,
            min_daily_isk=float(min_daily_isk),
            faction=(faction or "").strip(),
            corp_id=int(corp_id or 0),
            price_mode=(price_basis or "sell").strip().lower(),
            query=(q or "").strip(),
            offer_type=(offer_type or "all").strip().lower(),
            sales_tax_pct=sales_tax_pct,
            broker_fee_pct=broker_fee_pct,
            solar_system_id=solar_system_id,
        )
    except Exception:
        log.warning("调用 get_lp_exchange_rates 失败", exc_info=True)
        return {
            "synced": False,
            "updated_at": None,
            "items": [],
            "factions": [],
            "corps": [],
            "total": 0,
            "hint": "LP 商店数据计算失败，请确认本地数据表已同步。",
        }

    if not res.get("synced"):
        return {
            "synced": False,
            "updated_at": res.get("updated_at"),
            "items": [],
            "factions": list(res.get("factions") or []),
            "corps": list(res.get("corps") or []),
            "total": 0,
            "hint": "本地暂无 lp_store_offers 数据，请先在顶部「数据同步」更新 LP 商店。",
        }

    fav_set = {s.strip() for s in (favorite_corps or "").split(",") if s.strip()}
    rows = [dict(r) for r in list(res.get("rows") or []) if isinstance(r, dict)]
    filtered: list[dict[str, Any]] = []
    for r in rows:
        if fav_only and fav_set and str(r.get("corp_name") or "").strip() not in fav_set:
            continue
        if float(r.get("net_profit") or 0.0) < min_profit:
            continue
        if float(r.get("liquidity_score") or 0.0) < min_liquidity:
            continue
        tid = int(r.get("type_id") or 0)
        r["icon_url"] = f"/api/icons/{tid}.png" if tid > 0 else ""
        r["is_favorite_corp"] = str(r.get("corp_name") or "").strip() in fav_set
        filtered.append(r)

    sk = (sort_by or "isk_per_lp").strip().lower()
    if sk == "liquidity":
        filtered.sort(key=lambda x: (-float(x.get("liquidity_score") or 0.0), -float(x.get("isk_per_lp") or 0.0)))
    elif sk == "daily_isk":
        filtered.sort(key=lambda x: (-float(x.get("daily_isk_30d") or 0.0), -float(x.get("isk_per_lp") or 0.0)))
    elif sk == "instant_isk_per_lp":
        filtered.sort(key=lambda x: (-float(x.get("instant_isk_per_lp") or 0.0), -float(x.get("daily_isk_30d") or 0.0)))
    else:
        filtered.sort(key=lambda x: (-float(x.get("isk_per_lp") or 0.0), -float(x.get("daily_isk_30d") or 0.0)))

    return {
        "synced": True,
        "updated_at": res.get("updated_at"),
        "sales_tax_pct": sales_tax_pct,
        "broker_fee_pct": broker_fee_pct,
        "items": filtered[: int(limit)],
        "total": len(filtered),
        "factions": list(res.get("factions") or []),
        "corps": list(res.get("corps") or []),
        "hint": None,
    }


@router.get("/lp/{offer_id}/bpc-gaps")
def pulse_lp_bpc_gaps(
    offer_id: int,
    hangar_id: int | None = Query(default=None),
    region_id: int = Query(default=_DEFAULT_REGION_ID),
    runs: int = Query(default=1, ge=1, le=1000),
    me: float = Query(default=0.0, ge=0.0, le=10.0),
) -> dict[str, Any]:
    """返回 LP BPC 兑品的缺口原料拆解（复用 `bom_cost_engine.get_bpc_material_gaps`）。"""
    bpc_type_id = int(offer_id)
    if _table_exists("mkt", "lp_store_offers"):
        try:
            row = get_db().query_one(
                "mkt",
                "SELECT type_id FROM lp_store_offers WHERE offer_id = ? LIMIT 1",
                (int(offer_id),),
            )
            if row and row["type_id"]:
                bpc_type_id = int(row["type_id"])
        except Exception:
            log.debug("从 lp_store_offers 反查 offer_id=%s 的 type_id 失败", offer_id, exc_info=True)

    try:
        from services.industry.bom_cost_engine import get_bpc_material_gaps

        gaps = get_bpc_material_gaps(
            bpc_type_id,
            hangar_id=hangar_id,
            region_id=int(region_id),
            runs=int(runs),
            me=float(me),
        )
    except Exception as exc:
        log.warning("调用 get_bpc_material_gaps 失败 offer_id=%s bpc_type_id=%s", offer_id, bpc_type_id, exc_info=True)
        raise HTTPException(status_code=500, detail=f"计算 BPC 缺口失败：{exc}") from exc

    gaps["offer_id"] = int(offer_id)
    gaps["multibuy_text"] = _strip_multibuy_text(str(gaps.get("multibuy_text") or ""))
    return gaps


# ════════════════════════════════════════════════════════════════
#  5. 宏观矩阵
# ════════════════════════════════════════════════════════════════


@router.get("/macro")
def pulse_macro(
    region_id: int = Query(default=_DEFAULT_REGION_ID),
    include_components: bool = Query(default=False),
    sort_by: str = Query(default="chg_7d"),
    sort_desc: bool = Query(default=True),
) -> dict[str, Any]:
    """汇总 6 大宏观板块收益矩阵（支持 `include_components=true` 全成分展开与排序）。"""
    rid = int(region_id)
    matrix: dict[str, Any] | None = None
    try:
        from services.market.market_chain_service import get_macro_sector_matrix

        raw = get_macro_sector_matrix(region_id=rid)
        if isinstance(raw, dict) and raw.get("sectors"):
            matrix = dict(raw)
    except Exception:
        log.warning("调用 get_macro_sector_matrix 失败，将回退 market_index_daily", exc_info=True)

    sectors: list[dict[str, Any]] = []
    updated_date: str | None = None
    if matrix is not None:
        updated_date = matrix.get("updated_date")
        for sec in list(matrix.get("sectors") or []):
            if not isinstance(sec, dict):
                continue
            item = dict(sec)
            if not include_components:
                item.pop("all_items", None)
            sectors.append(item)
    elif _table_exists("mkt", "market_index_daily"):
        rows = [
            dict(r)
            for r in get_db().query_all(
                "mkt",
                "SELECT type_id, date, price, volume FROM market_index_daily "
                "WHERE region_id = ? ORDER BY type_id ASC, date ASC",
                (rid,),
            )
        ]
        grouped: dict[int, list[dict[str, Any]]] = {}
        for r in rows:
            grouped.setdefault(int(r["type_id"]), []).append(r)
        names = _resolve_type_names(list(grouped.keys()))

        def _pct(pts: list[dict[str, Any]], offset: int) -> float | None:
            if len(pts) <= offset:
                return None
            base = float(pts[-1 - offset].get("price") or 0.0)
            cur = float(pts[-1].get("price") or 0.0)
            if base <= 0:
                return None
            return round((cur - base) / base * 100.0, 2)

        for tid, pts in grouped.items():
            latest = pts[-1]
            updated_date = updated_date or str(latest.get("date") or "")
            sectors.append(
                {
                    "key": f"idx_{tid}",
                    "name": names.get(tid, f"指数 #{tid}"),
                    "item_count": 1,
                    "daily_isk_30d": float(latest.get("price") or 0.0) * float(latest.get("volume") or 0.0),
                    "chg_1d": _pct(pts, 1),
                    "chg_7d": _pct(pts, 7),
                    "chg_30d": _pct(pts, 30),
                    "chg_90d": _pct(pts, 90),
                    "benchmarks": [],
                }
            )

    sk = (sort_by or "chg_7d").strip()
    if sk == "name":
        sectors.sort(key=lambda s: str(s.get("name") or ""), reverse=bool(sort_desc))
    elif sk in ("chg_1d", "chg_7d", "chg_30d", "chg_90d", "daily_isk_30d", "item_count"):
        sectors.sort(
            key=lambda s: (
                s.get(sk) is None,
                -(float(s.get(sk) or 0.0)) if sort_desc else float(s.get(sk) or 0.0),
            )
        )

    return {
        "region_id": rid,
        "updated_date": updated_date,
        "include_components": bool(include_components),
        "sectors": sectors,
    }


# ════════════════════════════════════════════════════════════════
#  6. 经典 MER 指标
# ════════════════════════════════════════════════════════════════


@router.get("/mer")
def pulse_mer(
    region_id: int = Query(default=_DEFAULT_REGION_ID),
    days: int = Query(default=180, ge=7, le=365),
    key: str = Query(default="cpi"),
    show_ma7: bool = Query(default=False),
) -> dict[str, Any]:
    """经典 MER 5 指数视图：指数卡、归一化曲线含区间统计、市场宽度/背离、3 张异动/篮子表、5 枢纽状态。"""
    rid = int(region_id)
    mer_key = f"{rid}|{int(days)}|{(key or 'cpi').strip()}|{bool(show_ma7)}|{_pulse_cache_gen()}"
    cached_mer = _PULSE_MER_CACHE.get(mer_key)
    if isinstance(cached_mer, dict):
        return cached_mer
    dashboard: dict[str, Any] = {"cards": [], "series": []}
    try:
        from services.market.market_index_service import get_dashboard

        res = get_dashboard(region_id=rid)
        if isinstance(res, dict):
            dashboard = res
    except Exception:
        log.warning("调用 market_index_service.get_dashboard 失败", exc_info=True)

    breadth: dict[str, Any] = {"date": None, "advancers": None, "decliners": None, "unchanged": None, "turnover": None}
    try:
        from services.market.market_index_service import get_breadth

        res_b = get_breadth(region_id=rid)
        if isinstance(res_b, dict):
            breadth = res_b
    except Exception:
        log.debug("调用 get_breadth 失败", exc_info=True)

    turnover_series: list[dict[str, Any]] = []
    hub_status: list[dict[str, Any]] = []
    try:
        from services.market.market_pulse_service import get_hub_snapshot_rows, get_turnover_series

        turnover_series = list(get_turnover_series(rid, days=30) or [])
        hub_status = list(get_hub_snapshot_rows(hub_min_days=_HUB_MIN_DAYS) or [])
    except Exception:
        log.debug("调用 market_pulse_service 失败", exc_info=True)

    cards = list(dashboard.get("cards") or [])
    raw_series = list(dashboard.get("series") or [])
    normalized_series: list[dict[str, Any]] = []
    selected_members: list[dict[str, Any]] = []
    target_key = (key or "cpi").strip().lower()
    active_chg: float | None = None

    for idx, s in enumerate(raw_series):
        s_key = str(s.get("key") or "")
        pts = list(s.get("points") or [])[-int(days) :]
        base_val = float(pts[0].get("value") or 0.0) if pts else 0.0
        norm_pts: list[dict[str, Any]] = []
        values: list[float] = []
        for p in pts:
            val = float(p.get("value") or 0.0)
            norm_v = round(val / base_val * 100.0, 2) if base_val > 0 else val
            values.append(norm_v)
            norm_pts.append({"date": str(p.get("date") or ""), "raw_value": round(val, 2), "value": norm_v})
        ma7 = _compute_ma(values, 7) if show_ma7 else None
        if ma7 is not None:
            for i, mv in enumerate(ma7):
                norm_pts[i]["ma7"] = mv
        entry = {
            "key": s_key,
            "label": str(s.get("label") or s_key),
            "color": _SERIES_COLORS[idx % len(_SERIES_COLORS)],
            "points": norm_pts,
            "stats": _range_stats_from_points(norm_pts),
        }
        normalized_series.append(entry)
        if s_key.lower() == target_key or (not selected_members and idx == 0):
            selected_members = list(s.get("members") or [])[:_MER_MEMBER_CAP]
            if len(norm_pts) >= 2 and norm_pts[-2]["value"] > 0:
                active_chg = round((norm_pts[-1]["value"] / norm_pts[-2]["value"] - 1.0) * 100.0, 2)

    divergence_msg = ""
    divergence_flag = False
    turnover_chg_pct: float | None = None
    if len(turnover_series) >= 2:
        last_t = float(turnover_series[-1].get("isk") or 0.0)
        prev_t = float(turnover_series[-2].get("isk") or 0.0)
        if prev_t > 0:
            turnover_chg_pct = round((last_t - prev_t) / prev_t * 100.0, 2)
            if (
                active_chg is not None
                and active_chg > _DIVERGENCE_CHG_PCT
                and turnover_chg_pct < _DIVERGENCE_TURNOVER_PCT
            ):
                divergence_flag = True
                divergence_msg = f"量价背离：指数 {active_chg:+.2f}% 而成交额环比 {turnover_chg_pct:+.1f}%"

    qualified_movers: list[dict[str, Any]] = []
    market_movers: list[dict[str, Any]] = []
    try:
        from services.market.market_movers_service import get_movers

        qualified_movers = list(get_movers(days=3, limit=_MOVER_CAP, region_id=rid, qualified_only=True) or [])
        market_movers = list(get_movers(days=3, limit=_MOVER_CAP, region_id=rid, qualified_only=False) or [])
    except Exception:
        log.debug("调用 get_movers 失败", exc_info=True)

    mer_payload = {
        "region_id": rid,
        "days": int(days),
        "selected_key": target_key,
        "show_ma7": bool(show_ma7),
        "cards": cards,
        "series": normalized_series,
        "diagnosis": _mer_diagnosis(cards, breadth),
        "breadth": {
            **breadth,
            "turnover_series": turnover_series,
            "turnover_chg_pct": turnover_chg_pct,
            "divergence": divergence_flag,
            "divergence_message": divergence_msg,
        },
        "tables": {
            "members": selected_members,
            "qualified_movers": qualified_movers,
            "market_movers": market_movers,
        },
        "hubs": hub_status,
    }
    _PULSE_MER_CACHE.set(mer_key, mer_payload)
    return mer_payload


# ════════════════════════════════════════════════════════════════
#  7. AI 投资简报
# ════════════════════════════════════════════════════════════════


@router.get("/ai-brief/alerts")
def ai_brief_alerts(
    region_id: int = Query(default=_DEFAULT_REGION_ID),
    hangar_id: int | None = Query(default=None),
) -> dict[str, Any]:
    """0-token 事件驱动告警检测（复用 `market_chain_service.compute_ai_alert_triggers`）。"""
    try:
        from services.market.market_chain_service import compute_ai_alert_triggers

        res = compute_ai_alert_triggers(region_id=int(region_id), hangar_id=hangar_id)
        if isinstance(res, dict):
            return res
    except Exception:
        log.debug("调用 compute_ai_alert_triggers 失败", exc_info=True)
    return {"count": 0, "triggers": [], "summary": ""}


@router.get("/ai-brief/preview")
def ai_brief_preview(
    scope: str = Query(default="market"),
    region_id: int = Query(default=_DEFAULT_REGION_ID),
) -> dict[str, Any]:
    """返回 3 个作用域（market / watchlist / inventory）的 0-token 实时预览统计。"""
    sc = (scope or "market").strip().lower()
    if sc not in ("market", "watchlist", "inventory", "all"):
        sc = "market"
    rid = int(region_id)

    try:
        from services.ai.ai_brief_service import _collect_market_brief_snapshot

        snap = _collect_market_brief_snapshot(sc)
    except Exception:
        log.debug("采集 AI 简报预览快照失败 scope=%s", sc, exc_info=True)
        snap = {}

    if sc == "watchlist":
        items = list(snap.get("watchlist") or [])
        return {
            "scope": sc,
            "label": "我的关注",
            "watchlist_count": len(items),
            "summary": f"范围：我的关注（{len(items)} 项）",
            "region_id": rid,
        }
    if sc == "inventory":
        alerts = list(snap.get("alerts") or [])
        plans = list(snap.get("plan_impacts") or snap.get("plans") or [])
        return {
            "scope": sc,
            "label": "我的机库与产线",
            "alert_count": len(alerts),
            "plan_count": len(plans),
            "summary": f"范围：我的机库与产线（预警 {len(alerts)} 条 · 制造计划 {len(plans)} 条）",
            "region_id": rid,
        }
    chains = list(snap.get("chains") or [])
    sectors = list(snap.get("macro_sectors") or [])
    return {
        "scope": sc,
        "label": "综合大盘",
        "chain_count": len(chains),
        "sector_count": len(sectors),
        "summary": f"范围：综合大盘（{len(sectors)} 板块 · {len(chains)} 产业链 · PLEX/SP · LP）",
        "region_id": rid,
    }


@router.get("/ai-brief/profile")
def get_ai_brief_profile() -> dict[str, Any]:
    """读取用户 AI 交易画像（资金规模 / 主攻方向 / 风险偏好）。"""
    try:
        from services.ai.ai_brief_service import _load_ai_trading_profile

        return dict(_load_ai_trading_profile())
    except Exception:
        log.debug("读取 AI 交易画像失败", exc_info=True)
        return {"capital": "10-50b", "focus": "manufacturing", "risk": "balanced"}


@router.patch("/ai-brief/profile")
def update_ai_brief_profile(payload: dict[str, Any]) -> dict[str, Any]:
    """更新并持久化用户 AI 交易画像。"""
    try:
        from services.ai.ai_brief_service import (
            _load_ai_trading_profile,
            _normalize_profile_capital,
            _normalize_profile_focus,
            _normalize_profile_risk,
            _save_ai_trading_profile,
        )

        cur = _load_ai_trading_profile()
        cap = _normalize_profile_capital(str(payload.get("capital") or cur.get("capital") or "10-50b"))
        foc = _normalize_profile_focus(str(payload.get("focus") or cur.get("focus") or "manufacturing"))
        rsk = _normalize_profile_risk(str(payload.get("risk") or cur.get("risk") or "balanced"))
        _save_ai_trading_profile(cap, foc, rsk)
        return {"ok": True, "profile": {"capital": cap, "focus": foc, "risk": rsk}}
    except Exception as exc:
        log.warning("保存 AI 交易画像失败", exc_info=True)
        raise HTTPException(status_code=500, detail=f"保存交易画像失败：{exc}") from exc


@router.post("/ai-brief/generate")
def generate_ai_brief(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """生成结构化 AI 市场简报与机会/风险卡片；无 AI key 或调用失败时优雅降级本地规则简报。"""
    body = payload or {}
    sc = str(body.get("scope") or "market").strip().lower() or "market"
    if sc not in ("market", "watchlist", "inventory", "all"):
        sc = "market"

    from services.ai.ai_brief_service import (
        _build_fallback_market_brief,
        _collect_market_brief_snapshot,
        _detect_ai_brief_mode_label,
        _is_ai_brief_ready,
        _load_ai_trading_profile,
        _load_persisted_ai_briefs,
        _parse_llm_brief_json,
        _record_ai_brief_history,
        _save_persisted_ai_brief,
    )

    try:
        snap = _collect_market_brief_snapshot(sc)
    except Exception:
        log.warning("采集 AI 简报快照失败 scope=%s", sc, exc_info=True)
        snap = {"scope": sc}

    persisted = _load_persisted_ai_briefs()
    prev_cards = list((persisted.get(sc) or {}).get("cards") or [])
    profile = _load_ai_trading_profile()
    mode_label = _detect_ai_brief_mode_label()
    degraded = True
    error_msg = ""
    summary: list[str] = []
    cards: list[dict[str, Any]] = []

    try:
        from services.ai import ai_settings

        config = ai_settings.load_ai_config()
        if _is_ai_brief_ready(config):
            from services.ai import ai_chat_store
            from services.ai.ai_client import AiClient
            from services.ai.tools import build_system_prompt

            compact_snap: dict[str, Any] = {}
            for k, v in (snap or {}).items():
                if isinstance(v, list):
                    compact_snap[k] = v[:20]
                else:
                    compact_snap[k] = v
            system_prompt = build_system_prompt("brief")
            user_prompt = (
                f"用户画像：{json.dumps(profile, ensure_ascii=False)}\n"
                f"本地市场快照：{json.dumps(compact_snap, ensure_ascii=False)}"
            )
            resp = AiClient(config).chat(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                response_format={"type": "json_object"},
                timeout=60.0,
            )
            if resp.usage.total > 0:
                try:
                    cost = resp.usage.cost_cny(config.price_in, config.price_out)
                    ai_chat_store.record_usage(
                        prompt_tokens=resp.usage.prompt_tokens,
                        completion_tokens=resp.usage.completion_tokens,
                        cost_cny=cost,
                        cached_tokens=resp.usage.cached_tokens,
                        reasoning_tokens=resp.usage.reasoning_tokens,
                    )
                except Exception:
                    log.debug("AI 简报记账失败", exc_info=True)
            raw_reply = str(resp.content or "")
            parsed = _parse_llm_brief_json(raw_reply, snapshot=snap, prev_cards=prev_cards) if raw_reply else None
            if parsed is not None:
                summary, cards = parsed
                degraded = False
            else:
                error_msg = "AI 响应未返回有效 JSON，已自动降级为本地规则研判。"
    except Exception as exc:
        log.warning("调用 AI 模型生成简报失败，已降级为本地规则研判", exc_info=True)
        error_msg = f"AI 调用失败（{exc}），已降级为本地规则研判。"

    if not summary and not cards:
        summary, cards = _build_fallback_market_brief(snap, prev_cards=prev_cards)
        if not degraded:
            degraded = True

    updated_at = time.strftime("%Y-%m-%d %H:%M", time.localtime())
    entry = {
        "scope": sc,
        "summary": summary,
        "cards": cards,
        "mode_label": "本地规则研判（降级）" if degraded else mode_label,
        "degraded": degraded,
        "updated_at": updated_at,
        "profile": profile,
        "error": error_msg,
    }
    try:
        _save_persisted_ai_brief(sc, entry)
        _record_ai_brief_history(sc, cards)
    except Exception:
        log.debug("持久化 AI 简报历史失败", exc_info=True)
    return entry


@router.get("/ai-brief/history")
def get_ai_brief_history(limit: int = Query(default=30, ge=1, le=200)) -> dict[str, Any]:
    """返回最近 AI 研判卡片的 7 日历史复盘列表与 KPI 胜率统计。"""
    try:
        from services.ai.ai_brief_service import _compute_ai_brief_history_stats, _load_ai_brief_history

        rows = _load_ai_brief_history(limit=int(limit))
        stats = _compute_ai_brief_history_stats(rows)
        return {"items": rows, "stats": stats, "total": len(rows)}
    except Exception:
        log.debug("读取 AI 简报历史复盘失败", exc_info=True)
        return {
            "items": [],
            "stats": {
                "total": 0,
                "judged": 0,
                "hits": 0,
                "misses": 0,
                "observing": 0,
                "winRateText": "—",
                "avgChgText": "—",
            },
            "total": 0,
        }
