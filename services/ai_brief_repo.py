"""AI 研判缓存、历史与交易画像的数据访问层（零运行时 DDL，表结构由 schema_migrations v25/v6 管理）。"""

from __future__ import annotations

import json
import time
from typing import Any

from core.logger import log

__all__ = [
    "fetch_brief_history_rows",
    "fetch_latest_market_prices",
    "fetch_latest_sell_prices",
    "insert_brief_history_rows",
    "load_persisted_ai_briefs",
    "load_trading_profile_row",
    "save_persisted_ai_brief",
    "save_trading_profile_row",
]


def _get_db() -> Any:
    from services.database_manager import get_db

    return get_db()


def load_trading_profile_row() -> tuple[Any, Any, Any] | None:
    """从 user.db 读取单行交易画像 (capital, focus, risk)。"""
    try:
        with _get_db().connect("user") as conn:
            row = conn.execute("SELECT capital, focus, risk FROM ai_trading_profile WHERE id = 1").fetchone()
            if row:
                return (row[0], row[1], row[2])
    except Exception:
        log.debug("读取 AI 交易画像失败，使用默认值", exc_info=True)
    return None


def save_trading_profile_row(capital: str, focus: str, risk: str) -> None:
    """持久化用户交易画像到 user.db（best-effort）。"""
    try:
        now = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
        with _get_db().connect("user") as conn:
            conn.execute(
                "INSERT INTO ai_trading_profile(id, capital, focus, risk, updated_at) "
                "VALUES (1, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET capital=excluded.capital, focus=excluded.focus, "
                "risk=excluded.risk, updated_at=excluded.updated_at",
                (capital, focus, risk, now),
            )
            conn.commit()
    except Exception:
        log.debug("保存 AI 交易画像失败", exc_info=True)


def fetch_latest_market_prices(region_id: int, type_ids: list[int]) -> dict[int, tuple[float | None, float | None]]:
    """批量查询指定星域最新 (sell_price, buy_price)。"""
    clean_ids = sorted({int(t) for t in type_ids if int(t) > 0})
    if not clean_ids:
        return {}
    out: dict[int, tuple[float | None, float | None]] = {}
    try:
        placeholders = ",".join("?" for _ in clean_ids)
        with _get_db().connect("mkt") as conn:
            rows = conn.execute(
                f"SELECT mp.type_id, mp.sell_price, mp.buy_price FROM market_prices mp "
                f"WHERE mp.region_id = ? AND mp.type_id IN ({placeholders}) "
                f"AND mp.fetch_time = ("
                f"  SELECT MAX(fetch_time) FROM market_prices "
                f"  WHERE type_id = mp.type_id AND region_id = mp.region_id"
                f")",
                [int(region_id), *clean_ids],
            ).fetchall()
            for tid_r, sell_r, buy_r in rows:
                sell_v = round(float(sell_r), 2) if (sell_r is not None and float(sell_r) > 0) else None
                buy_v = round(float(buy_r), 2) if (buy_r is not None and float(buy_r) > 0) else None
                out[int(tid_r)] = (sell_v, buy_v)
    except Exception:
        log.debug("补齐候选标的现价失败", exc_info=True)
    return out


def fetch_latest_sell_prices(type_ids: list[int]) -> dict[int, float]:
    """从 mkt.market_prices 查询最新 Jita 卖价（用于历史研判回测，0 LLM token）。"""
    clean_ids = sorted({int(t) for t in type_ids if int(t) > 0})
    if not clean_ids:
        return {}
    prices: dict[int, float] = {}
    try:
        from core.constants import TRADE_HUB_IDS

        region_id = int(TRADE_HUB_IDS.get("Jita", 10000002))
        placeholders = ",".join("?" for _ in clean_ids)
        with _get_db().connect("mkt") as conn:
            rows = conn.execute(
                f"SELECT mp.type_id, mp.sell_price FROM market_prices mp "
                f"WHERE mp.region_id = ? AND mp.type_id IN ({placeholders}) "
                f"AND mp.fetch_time = ("
                f"  SELECT MAX(fetch_time) FROM market_prices "
                f"  WHERE type_id = mp.type_id AND region_id = mp.region_id"
                f")",
                [region_id, *clean_ids],
            ).fetchall()
            for tid, sell_p in rows:
                if sell_p is not None and float(sell_p) > 0:
                    prices[int(tid)] = float(sell_p)
    except Exception:
        log.debug("查询市场现价失败（用于 AI 研判回测）", exc_info=True)
    return prices


def insert_brief_history_rows(rows: list[tuple[Any, ...]]) -> None:
    """批量写入 ai_brief_history 归档记录（best-effort）。"""
    if not rows:
        return
    try:
        with _get_db().connect("user") as conn:
            conn.executemany(
                "INSERT INTO ai_brief_history"
                "(created_at, scope, category, direction, title, type_id, item_name, base_price) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
            conn.commit()
    except Exception:
        log.debug("归档 AI 研判历史失败", exc_info=True)


def fetch_brief_history_rows(limit: int = 30) -> list[Any]:
    """读取最近研判卡片原始行。"""
    try:
        with _get_db().connect("user") as conn:
            return list(
                conn.execute(
                    "SELECT created_at, scope, category, direction, title, type_id, item_name, base_price "
                    "FROM ai_brief_history ORDER BY id DESC LIMIT ?",
                    (max(1, int(limit)),),
                ).fetchall()
            )
    except Exception:
        log.debug("读取 AI 研判历史失败", exc_info=True)
        return []


def load_persisted_ai_briefs() -> dict[str, dict[str, Any]]:
    """从 market.db 的 ai_brief_cache 读取各范围最近一次 AI 投资研判。"""
    out: dict[str, dict[str, Any]] = {}
    try:
        db = _get_db()
        if hasattr(db, "connect"):
            with db.connect("mkt") as conn:
                rows = conn.execute("SELECT scope, payload_json FROM ai_brief_cache").fetchall()
        else:
            conn = db.get_connection("market")
            rows = conn.execute("SELECT scope, payload_json FROM ai_brief_cache").fetchall()
        for row in rows:
            sc = str(row[0] or "").strip()
            raw = str(row[1] or "").strip()
            if not sc or not raw:
                continue
            try:
                data = json.loads(raw)
                if isinstance(data, dict):
                    out[sc] = data
            except Exception:
                log.warning("解析持久化 AI 研判 JSON 失败: scope=%s", sc, exc_info=True)
                continue
    except Exception:
        log.warning("读取持久化 AI 研判缓存失败", exc_info=True)
    return out


def save_persisted_ai_brief(scope: str, entry: dict[str, Any]) -> None:
    """将最新一次 AI 投资研判按 scope 持久化到 market.db。"""
    sc = str(scope or "market").strip() or "market"
    try:
        db = _get_db()
        payload = json.dumps(entry, ensure_ascii=False)
        updated_at = str(entry.get("updated_at") or "")
        if hasattr(db, "connect"):
            with db.connect("mkt") as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO ai_brief_cache (scope, payload_json, updated_at) VALUES (?, ?, ?)",
                    (sc, payload, updated_at),
                )
                conn.commit()
        else:
            conn = db.get_connection("market")
            conn.execute(
                "INSERT OR REPLACE INTO ai_brief_cache (scope, payload_json, updated_at) VALUES (?, ?, ?)",
                (sc, payload, updated_at),
            )
            conn.commit()
    except Exception:
        log.warning("保存持久化 AI 研判缓存失败: scope=%s", sc, exc_info=True)
