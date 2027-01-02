"""市场价格数据查询仓库"""

from __future__ import annotations

import sqlite3

from core.constants import TRADE_HUB_IDS
from core.sql_utils import chunked, in_placeholders
from domain.market_depth import sell_price_reliable


class MarketRepository:
    """市场价格只读查询"""

    def __init__(self, db):
        self._db = db

    VALID_PRICE_COLS = {"buy": "buy_price", "sell": "sell_price"}

    def get_price(self, type_id: int, price_type: str, hub: str | None = None) -> float | None:
        """获取指定区域的价格。price_type: 'buy' / 'sell'"""
        col = self.VALID_PRICE_COLS.get(price_type)
        if col is None:
            return None
        with self._db.connect("mkt") as conn:
            if hub:
                rid = TRADE_HUB_IDS.get(hub, TRADE_HUB_IDS["Jita"])
                r = conn.execute(
                    f"SELECT {col} FROM market_prices WHERE type_id = ? AND region_id = ? AND {col} > 0 LIMIT 1",
                    (type_id, rid),
                ).fetchone()
                if r and r[0] is not None and float(r[0]) > 0:
                    return float(r[0])
                # 降级：该区域无数据，尝试其他区域
                r = conn.execute(
                    f"SELECT {col} FROM market_prices WHERE type_id = ? AND {col} IS NOT NULL AND {col} > 0 ORDER BY CASE WHEN region_id = 10000002 THEN 0 ELSE 1 END, region_id ASC LIMIT 1",
                    (type_id,),
                ).fetchone()
            else:
                r = conn.execute(
                    f"SELECT {col} FROM market_prices WHERE type_id = ? AND {col} IS NOT NULL AND {col} > 0 ORDER BY CASE WHEN region_id = 10000002 THEN 0 ELSE 1 END, region_id ASC LIMIT 1",
                    (type_id,),
                ).fetchone()
            return float(r[0]) if r and r[0] is not None and float(r[0]) > 0 else None

    def get_volume(self, type_id: int, vol_type: str = "total", hub: str | None = None) -> int:
        """获取指定区域盘口挂单量（buy/sell/total_volume），非历史成交量。"""
        with self._db.connect("mkt") as conn:
            if hub:
                rid = TRADE_HUB_IDS.get(hub, TRADE_HUB_IDS["Jita"])
                r = conn.execute(
                    "SELECT buy_volume, sell_volume FROM market_prices WHERE type_id = ? AND region_id = ? LIMIT 1",
                    (type_id, rid),
                ).fetchone()
                if r and (r[0] or r[1]):
                    if vol_type == "total":
                        return int(r[0] + r[1])
                    return int(r[0] if vol_type == "buy" else r[1])
                r = conn.execute(
                    "SELECT buy_volume, sell_volume FROM market_prices WHERE type_id = ? ORDER BY CASE WHEN region_id = 10000002 THEN 0 ELSE 1 END, region_id ASC LIMIT 1",
                    (type_id,),
                ).fetchone()
            else:
                r = conn.execute(
                    "SELECT buy_volume, sell_volume FROM market_prices WHERE type_id = ? ORDER BY CASE WHEN region_id = 10000002 THEN 0 ELSE 1 END, region_id ASC LIMIT 1",
                    (type_id,),
                ).fetchone()
            if not r:
                return 0
            if vol_type == "buy":
                return r[0] or 0
            elif vol_type == "sell":
                return r[1] or 0
            return (r[0] or 0) + (r[1] or 0)

    def get_latest_fetch_time(self) -> str | None:
        with self._db.connect("mkt") as conn:
            r = conn.execute("SELECT MAX(fetch_time) FROM market_prices").fetchone()
            return r[0] if r else None

    def has_any_prices(self) -> bool:
        """市场价表是否已有任意价格数据。"""
        with self._db.connect("mkt") as conn:
            r = conn.execute("SELECT COUNT(*) FROM market_prices").fetchone()
            return bool(r and r[0] > 0)

    def get_batch_market_snapshot(
        self, type_ids: list[int], region_id: int
    ) -> dict[int, dict[str, float | int | None]]:
        """批量获取指定区域的市场价/量快照。

        返回 {type_id: {"bp": buy_price, "sp": sell_price, "bv": buy_volume, "sv": sell_volume}}。
        """
        if not type_ids:
            return {}
        tids = list(dict.fromkeys(type_ids))
        result: dict[int, dict[str, float | int | None]] = {}
        with self._db.connect("mkt") as conn:
            for chunk in chunked(tids):
                ph = in_placeholders(len(chunk))
                rows = conn.execute(
                    f"SELECT type_id, buy_price, sell_price, buy_volume, sell_volume "
                    f"FROM market_prices WHERE region_id=? AND type_id IN ({ph})",
                    (region_id, *chunk),
                ).fetchall()
                for r in rows:
                    result[int(r[0])] = {
                        "bp": r[1],
                        "sp": r[2],
                        "bv": r[3] or 0,
                        "sv": r[4] or 0,
                    }
        return result

    def get_prices_by_region(
        self,
        type_ids: list[int],
        region_id: int,
        price_type: str,
        *,
        reliable_only: bool = False,
    ) -> dict[int, float]:
        """批量获取指定区域价格（buy/sell/avg）；<= 0 视为无价。

        reliable_only 为 True 且 price_type == 'sell' 时按 sell_price_reliable 过滤。
        """
        if not type_ids:
            return {}
        tids = list(dict.fromkeys(type_ids))
        result: dict[int, float] = {}
        avg = price_type == "avg"
        col = "sell_price" if price_type == "sell" else "buy_price"
        with self._db.connect("mkt") as conn:
            for chunk in chunked(tids):
                ph = in_placeholders(len(chunk))
                if avg:
                    rows = conn.execute(
                        f"SELECT type_id, sell_price, buy_price FROM market_prices"
                        f" WHERE type_id IN ({ph}) AND region_id = ?",
                        (*chunk, region_id),
                    ).fetchall()
                    for tid, sell, buy in rows:
                        sell_ok = sell is not None and float(sell) > 0
                        buy_ok = buy is not None and float(buy) > 0
                        if sell_ok and buy_ok:
                            result[int(tid)] = (float(sell) + float(buy)) / 2
                        elif sell_ok:
                            result[int(tid)] = float(sell)
                        elif buy_ok:
                            result[int(tid)] = float(buy)
                elif reliable_only and price_type == "sell":
                    rows = conn.execute(
                        f"SELECT type_id, sell_price, buy_price, buy_volume, sell_volume "
                        f"FROM market_prices WHERE type_id IN ({ph}) AND region_id = ?",
                        (*chunk, region_id),
                    ).fetchall()
                    for tid, sell, buy, bv, sv in rows:
                        if sell is not None and float(sell) > 0:
                            ok = sell_price_reliable(
                                {"sell_price": sell, "buy_price": buy, "buy_volume": bv, "sell_volume": sv}
                            )
                            if ok is True:
                                result[int(tid)] = float(sell)
                else:
                    rows = conn.execute(
                        f"SELECT type_id, {col} FROM market_prices WHERE type_id IN ({ph}) AND region_id = ?",
                        (*chunk, region_id),
                    ).fetchall()
                    for tid, price in rows:
                        if price is not None and float(price) > 0:
                            result[int(tid)] = float(price)
        return result

    def get_sell_prices(
        self,
        type_ids: list[int],
        region_id: int,
        *,
        reliable_only: bool = False,
    ) -> dict[int, float]:
        """批量获取指定区域卖单价（<= 0 视为无价）。"""
        return self.get_prices_by_region(type_ids, region_id, "sell", reliable_only=reliable_only)

    def get_price_by_region(self, type_id: int, price_type: str, region_id: int) -> float | None:
        """获取指定区域的价格；price_type: 'buy' / 'sell' / 'avg'，<= 0 返回 None。"""
        with self._db.connect("mkt") as conn:
            if price_type == "avg":
                r = conn.execute(
                    "SELECT buy_price, sell_price FROM market_prices WHERE type_id=? AND region_id=? LIMIT 1",
                    (type_id, region_id),
                ).fetchone()
                if not r:
                    return None
                vals = [float(v) for v in (r[0], r[1]) if v is not None and float(v) > 0]
                return float(sum(vals) / len(vals)) if vals else None
            col = self.VALID_PRICE_COLS.get(price_type)
            if col is None:
                return None
            r = conn.execute(
                f"SELECT {col} FROM market_prices WHERE type_id=? AND region_id=? LIMIT 1",
                (type_id, region_id),
            ).fetchone()
            return float(r[0]) if r and r[0] is not None and float(r[0]) > 0 else None

    def get_latest_price(self, type_id: int) -> tuple[float | None, float | None, int, int] | None:
        """获取指定物品最新一条价格记录 (buy_price, sell_price, buy_volume, sell_volume)。"""
        with self._db.connect("mkt") as conn:
            r = conn.execute(
                """
                SELECT buy_price, sell_price, buy_volume, sell_volume
                FROM market_prices
                WHERE type_id = ?
                ORDER BY fetch_time DESC
                LIMIT 1
                """,
                (type_id,),
            ).fetchone()
            if not r:
                return None
            return (r[0], r[1], int(r[2] or 0), int(r[3] or 0))

    def get_adjusted_price(self, type_id: int) -> float | None:
        """获取 ESI adjusted_price（EIV 计算用）。列不存在时回退 sell_price。"""
        with self._db.connect("mkt") as conn:
            try:
                r = conn.execute(
                    "SELECT adjusted_price FROM market_prices WHERE type_id = ? AND adjusted_price > 0 ORDER BY CASE WHEN region_id = 10000002 THEN 0 ELSE 1 END, region_id ASC LIMIT 1",
                    (type_id,),
                ).fetchone()
                return float(r[0]) if r else None
            except Exception:
                # 列不存在（旧数据库）→ 回退 sell_price
                r = conn.execute(
                    "SELECT sell_price FROM market_prices WHERE type_id = ? AND sell_price > 0 ORDER BY CASE WHEN region_id = 10000002 THEN 0 ELSE 1 END, region_id ASC LIMIT 1",
                    (type_id,),
                ).fetchone()
                return float(r[0]) if r else None

    def get_adjusted_prices(self, type_ids: list[int]) -> dict[int, float] | None:
        """批量获取 adjusted price（EIV 用），只返回 > 0 的行 —— 与 get_adjusted_price 同口径。

        返回 ``None`` 表示**该库没有 adjusted_price 列**（旧库）：调用方必须回落单条查询，
        由后者按「列不存在 → 回退 sell_price」的既有语义处理。
        返回空 dict 表示「列在，但这些 type 都没有可用值」—— 那是有结论的答案，
        调用方不必再逐条查一遍。
        """
        if not type_ids:
            return {}
        tids = list(dict.fromkeys(type_ids))
        result: dict[int, float] = {}
        with self._db.connect("mkt") as conn:
            for chunk in chunked(tids):
                ph = in_placeholders(len(chunk))
                try:
                    rows = conn.execute(
                        f"SELECT type_id, adjusted_price FROM market_prices WHERE type_id IN ({ph}) AND adjusted_price > 0 ORDER BY CASE WHEN region_id = 10000002 THEN 1 ELSE 0 END, region_id DESC",
                        tuple(chunk),
                    ).fetchall()
                except sqlite3.OperationalError:
                    return None
                for tid, price in rows:
                    if price is not None and float(price) > 0:
                        result[int(tid)] = float(price)
        return result

    def get_system_cost_index(
        self,
        system_id: int | None,
        activity: str = "manufacturing",
        hub: str = "Jita",
    ) -> float:
        """星系的制造成本指数（SCI）。`system_id=None` 时从 hub 名称推断，查无统一用默认值。

        数据在 `reference.db` 而非 `market.db`（唯一一个跨库的方法）。
        """
        from core.constants import DEFAULT_SYSTEM_COST_INDEX, TRADE_HUB_SYSTEM_IDS

        if system_id is None:
            system_id = TRADE_HUB_SYSTEM_IDS.get(hub)
        if system_id is None:
            return DEFAULT_SYSTEM_COST_INDEX
        with self._db.connect("ref") as conn:
            r = conn.execute(
                "SELECT cost_index FROM industry_system_costs WHERE solar_system_id = ? AND activity = ? LIMIT 1",
                (system_id, activity),
            ).fetchone()
            return float(r[0]) if r else DEFAULT_SYSTEM_COST_INDEX

    def get_price_with_meta(
        self,
        type_id: int,
        price_type: str,
        source_id: str | None = None,
        *,
        allow_fallback: bool = True,
    ) -> dict[str, object]:
        """统一多空间取价入口，并返回缺货兜底元数据 `{price, is_fallback, fallback_source, source_id}`。"""
        from services.market.market_source_registry import (
            BENCHMARK_SOURCE_ID,
            is_builtin_region_source,
            resolve_source_id,
        )

        col = self.VALID_PRICE_COLS.get(price_type)
        norm_sid = resolve_source_id(source_id)
        if col is None:
            return {"price": None, "is_fallback": False, "fallback_source": None, "source_id": norm_sid}

        is_builtin, rid = is_builtin_region_source(norm_sid)
        with self._db.connect("mkt") as conn:
            if is_builtin:
                r = conn.execute(
                    f"SELECT {col} FROM market_prices WHERE type_id = ? AND region_id = ? AND {col} > 0 LIMIT 1",
                    (int(type_id), rid),
                ).fetchone()
                if r and r[0] is not None and float(r[0]) > 0:
                    return {"price": float(r[0]), "is_fallback": False, "fallback_source": None, "source_id": norm_sid}
            else:
                has_tbl = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='source_market_prices'"
                ).fetchone()
                if has_tbl:
                    r = conn.execute(
                        f"SELECT {col} FROM source_market_prices WHERE source_id = ? AND type_id = ? AND {col} > 0 LIMIT 1",
                        (norm_sid, int(type_id)),
                    ).fetchone()
                    if r and r[0] is not None and float(r[0]) > 0:
                        return {
                            "price": float(r[0]),
                            "is_fallback": False,
                            "fallback_source": None,
                            "source_id": norm_sid,
                        }

            if allow_fallback and norm_sid != BENCHMARK_SOURCE_ID:
                fb = conn.execute(
                    f"SELECT {col} FROM market_prices WHERE type_id = ? AND region_id = 10000002 AND {col} > 0 LIMIT 1",
                    (int(type_id),),
                ).fetchone()
                if fb and fb[0] is not None and float(fb[0]) > 0:
                    return {
                        "price": float(fb[0]),
                        "is_fallback": True,
                        "fallback_source": BENCHMARK_SOURCE_ID,
                        "source_id": norm_sid,
                    }
        return {"price": None, "is_fallback": False, "fallback_source": None, "source_id": norm_sid}

    def get_batch_source_snapshot(
        self,
        type_ids: list[int],
        source_id: str | None = None,
        *,
        allow_fallback: bool = True,
    ) -> dict[int, dict[str, object]]:
        """批量获取任意 MarketSource（内置五大星域/低安站/玩家堡垒）的价格与兜底标记。"""
        from services.market.market_source_registry import (
            BENCHMARK_SOURCE_ID,
            is_builtin_region_source,
            resolve_source_id,
        )

        if not type_ids:
            return {}
        tids = list(dict.fromkeys(int(t) for t in type_ids))
        norm_sid = resolve_source_id(source_id)
        is_builtin, rid = is_builtin_region_source(norm_sid)
        out: dict[int, dict[str, object]] = {}

        with self._db.connect("mkt") as conn:
            has_src_tbl = bool(
                conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='source_market_prices'"
                ).fetchone()
            )
            for chunk in chunked(tids):
                ph = in_placeholders(len(chunk))
                if is_builtin:
                    rows = conn.execute(
                        f"SELECT type_id, buy_price, sell_price, buy_volume, sell_volume "
                        f"FROM market_prices WHERE region_id = ? AND type_id IN ({ph})",
                        (rid, *chunk),
                    ).fetchall()
                elif has_src_tbl:
                    rows = conn.execute(
                        f"SELECT type_id, buy_price, sell_price, buy_volume, sell_volume "
                        f"FROM source_market_prices WHERE source_id = ? AND type_id IN ({ph})",
                        (norm_sid, *chunk),
                    ).fetchall()
                else:
                    rows = []
                for tid, bp, sp, bv, sv in rows:
                    bp_f = float(bp or 0.0)
                    sp_f = float(sp or 0.0)
                    if bp_f > 0 or sp_f > 0:
                        out[int(tid)] = {
                            "bp": bp_f,
                            "sp": sp_f,
                            "bv": int(bv or 0),
                            "sv": int(sv or 0),
                            "is_fallback": False,
                            "fallback_source": None,
                        }

            if allow_fallback and norm_sid != BENCHMARK_SOURCE_ID:
                missing = [t for t in tids if t not in out]
                for chunk in chunked(missing):
                    ph = in_placeholders(len(chunk))
                    rows = conn.execute(
                        f"SELECT type_id, buy_price, sell_price, buy_volume, sell_volume "
                        f"FROM market_prices WHERE region_id = 10000002 AND type_id IN ({ph})",
                        tuple(chunk),
                    ).fetchall()
                    for tid, bp, sp, bv, sv in rows:
                        bp_f = float(bp or 0.0)
                        sp_f = float(sp or 0.0)
                        if bp_f > 0 or sp_f > 0:
                            out[int(tid)] = {
                                "bp": bp_f,
                                "sp": sp_f,
                                "bv": int(bv or 0),
                                "sv": int(sv or 0),
                                "is_fallback": True,
                                "fallback_source": BENCHMARK_SOURCE_ID,
                            }
        return out
