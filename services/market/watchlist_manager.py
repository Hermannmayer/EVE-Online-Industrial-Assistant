"""
关注列表数据层 — 价格监控 CRUD / 阈值设置 / 价格变化检测
"""

import json
import threading

from core.constants import TRADE_HUB_IDS
from core.logger import log
from services.infra import name_resolver, user_settings
from services.infra.database_manager import DatabaseManager
from services.market import trade_math


def _message(zh: str, en: str) -> str:
    """按界面语言选择告警文案：en-US 返回 en，其余返回 zh。"""
    return en if user_settings.get_language() == "en-US" else zh


def _db() -> DatabaseManager:
    """惰性获取 DatabaseManager（经容器，消除模块级单例双轨）。

    必须在函数内 import：模块级 `from core.container import get_container` 会
    在 mock_db 的 patch 生效期间 import 时永久绑定 mock 引用，污染后续真实测试。
    """
    from core.container import get_container

    return get_container().db


# ── Schema ──

SCHEMA = """
CREATE TABLE IF NOT EXISTS watchlist_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    type_id INTEGER NOT NULL,
    region_id INTEGER NOT NULL DEFAULT 10000002,
    note TEXT,
    price_threshold_buy REAL,
    price_threshold_sell REAL,
    volume_ratio_threshold REAL,
    min_net_spread_pct REAL,
    last_alert_at TEXT,
    last_alerts_json TEXT,
    last_buy_price REAL,
    last_sell_price REAL,
    added_price REAL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

#: 「加入时价格」的取价市场：恒定 Jita 卖价（关注表要的是「加入时的市价」锚点，
#: 与关注的 region_id 无关）。取不到 → NULL，**不拿 0 冒充**。
_ADDED_PRICE_REGION_ID = TRADE_HUB_IDS["Jita"]

#: 进程内按条件独立冷却表：{(type_id, region_id, alert_type): last_ts_epoch}
_MAX_COOLDOWN_ENTRIES = 4096
_WATCHLIST_STATE_LOCK = threading.Lock()
_CONDITION_COOLDOWN: dict[tuple[int, int, str], float] = {}


def _record_condition_cooldown(key: tuple[int, int, str], now_ts: float) -> None:
    with _WATCHLIST_STATE_LOCK:
        if len(_CONDITION_COOLDOWN) >= _MAX_COOLDOWN_ENTRIES and key not in _CONDITION_COOLDOWN:
            # 淘汰最早记录的一批，保持有界
            oldest = sorted(_CONDITION_COOLDOWN.items(), key=lambda kv: kv[1])[: _MAX_COOLDOWN_ENTRIES // 4]
            for old_k, _ in oldest:
                _CONDITION_COOLDOWN.pop(old_k, None)
        _CONDITION_COOLDOWN[key] = now_ts


def _in_condition_cooldown(key: tuple[int, int, str], now_ts: float, cooldown_minutes: float) -> bool:
    if cooldown_minutes <= 0:
        return False
    with _WATCHLIST_STATE_LOCK:
        prev_ts = _CONDITION_COOLDOWN.get(key)
    if prev_ts is None:
        return False
    return (now_ts - prev_ts) < (cooldown_minutes * 60.0)


_ENSURED_DB_PATHS: set[str] = set()
_EXTRA_COLS_ENSURED: bool = False


def _db_file_key(conn) -> str:
    """Resolve the underlying DB file path for once-only DDL guarding (empty for in-memory)."""
    try:
        for row in conn.execute("PRAGMA database_list").fetchall():
            if len(row) >= 3 and row[1] == "main" and row[2]:
                return str(row[2])
    except Exception:
        log.debug("services/watchlist_manager.py:79 suppressed exception", exc_info=True)
        return ""
    return ""


def _ensure_extra_columns(conn, *, force: bool = False) -> None:
    """惰性为既有 watchlist_items 表补齐可选阈值与告警冷却列，并确保 (type_id, region_id) 唯一索引。"""
    global _EXTRA_COLS_ENSURED
    db_key = _db_file_key(conn)
    with _WATCHLIST_STATE_LOCK:
        if not force and db_key and db_key in _ENSURED_DB_PATHS:
            return
    try:
        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(watchlist_items)").fetchall()}
    except Exception:
        cols = set()
    if not cols:
        return
    for col, ddl in (
        ("volume_ratio_threshold", "ALTER TABLE watchlist_items ADD COLUMN volume_ratio_threshold REAL"),
        ("min_net_spread_pct", "ALTER TABLE watchlist_items ADD COLUMN min_net_spread_pct REAL"),
        ("last_alert_at", "ALTER TABLE watchlist_items ADD COLUMN last_alert_at TEXT"),
        ("last_alerts_json", "ALTER TABLE watchlist_items ADD COLUMN last_alerts_json TEXT"),
        ("buy_trigger_mode", "ALTER TABLE watchlist_items ADD COLUMN buy_trigger_mode TEXT DEFAULT 'sell'"),
    ):
        if col not in cols:
            try:
                conn.execute(ddl)
            except Exception:
                log.debug("services/watchlist_manager.py:104 suppressed exception", exc_info=True)
    # 去重后建立唯一索引（保留最新 id）
    try:
        conn.execute(
            """DELETE FROM watchlist_items
               WHERE id NOT IN (
                   SELECT MAX(id) FROM watchlist_items GROUP BY type_id, region_id
               )"""
        )
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_watchlist_type_region ON watchlist_items(type_id, region_id)"
        )
    except Exception:
        log.debug("services/watchlist_manager.py:117 suppressed exception", exc_info=True)
    with _WATCHLIST_STATE_LOCK:
        if db_key:
            _ENSURED_DB_PATHS.add(db_key)
        _EXTRA_COLS_ENSURED = True


def init_db():
    """初始化关注列表表"""
    with _db().connect("user") as conn:
        for stmt in SCHEMA.split(";"):
            s = stmt.strip()
            if s:
                conn.execute(s)
        _ensure_extra_columns(conn, force=True)


# ── CRUD ──


def _added_sell_price(conn, type_id: int, region_id: int | None = None) -> float | None:
    """加入关注那一刻的卖价：优先取当前关注 region_id，缺失时回退 Jita；仍无 → None。"""
    candidates: list[int] = []
    if region_id is not None:
        candidates.append(int(region_id))
    if _ADDED_PRICE_REGION_ID not in candidates:
        candidates.append(_ADDED_PRICE_REGION_ID)
    for rid in candidates:
        row = conn.execute(
            "SELECT sell_price FROM mkt.market_prices WHERE type_id = ? AND region_id = ? LIMIT 1",
            (type_id, rid),
        ).fetchone()
        if row and row["sell_price"]:
            return float(row["sell_price"])
    return None


def add_to_watchlist(
    type_id: int,
    region_id: int = 10000002,
    note: str = "",
    buy_threshold: float | None = None,
    sell_threshold: float | None = None,
    min_net_spread_pct: float | None = None,
) -> int:
    """添加物品到关注列表，返回新记录 id。

    同时记下加入时的卖价（优先当前 `region_id`，缺失时回退 Jita）——「加入时 → 现在」涨跌的锚点。
    价格库里没有这个物品时留 NULL（不是 0：0 会被读端当成「那时卖 0 ISK」）。
    """
    with _db().connect("user", "mkt") as conn:
        _ensure_extra_columns(conn)
        c = conn.cursor()
        c.execute(
            "SELECT id FROM watchlist_items WHERE type_id = ? AND region_id = ?",
            (type_id, region_id),
        )
        existing = c.fetchone()
        if existing:
            return int(existing[0])
        added_price = _added_sell_price(conn, type_id, region_id=region_id)
        c.execute(
            """INSERT INTO watchlist_items
               (type_id, region_id, note, price_threshold_buy, price_threshold_sell, min_net_spread_pct, added_price)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (type_id, region_id, note, buy_threshold, sell_threshold, min_net_spread_pct, added_price),
        )
        conn.commit()
        return c.lastrowid or 0


def remove_from_watchlist(item_id: int) -> bool:
    """删除关注列表中的物品"""
    with _db().connect("user") as conn:
        c = conn.cursor()
        c.execute("DELETE FROM watchlist_items WHERE id = ?", (item_id,))
        conn.commit()
        return c.rowcount > 0


def get_watchlist() -> list[dict]:
    """获取所有关注物品，JOIN item 表获取名称和市场价格"""
    with _db().connect("user", "ref", "mkt") as conn:
        _ensure_extra_columns(conn)
        c = conn.cursor()
        c.execute(
            """
            SELECT wi.id, wi.type_id, wi.region_id, wi.note,
                   wi.price_threshold_buy, wi.price_threshold_sell,
                   wi.last_buy_price, wi.last_sell_price,
                   wi.created_at, wi.updated_at,
                   i.zh_name, i.en_name,
                   mp.buy_price, mp.sell_price, wi.added_price,
                   wi.volume_ratio_threshold, wi.last_alert_at,
                   wi.min_net_spread_pct
            FROM watchlist_items wi
            LEFT JOIN ref.item i ON wi.type_id = i.type_id
            LEFT JOIN mkt.market_prices mp ON mp.type_id = wi.type_id
                AND mp.region_id = wi.region_id
            ORDER BY i.zh_name
            """
        )
        items = []
        for r in c.fetchall():
            buy_price = r[12]
            sell_price = r[13]
            items.append(
                {
                    "id": r[0],
                    "type_id": r[1],
                    "region_id": r[2],
                    "note": r[3] or "",
                    "buy_threshold": r[4],
                    "sell_threshold": r[5],
                    "last_buy_price": r[6],
                    "last_sell_price": r[7],
                    "created_at": r[8],
                    "updated_at": r[9],
                    "zh_name": r[10] or "",
                    "en_name": r[11] or "",
                    "buy_price": buy_price,
                    "sell_price": sell_price,
                    "added_price": r[14],
                    "volume_ratio_threshold": r[15],
                    "last_alert_at": r[16],
                    "min_net_spread_pct": r[17],
                }
            )
        return items


_UNSET: object = object()


def update_watchlist_item(
    item_id: int,
    note: object = _UNSET,
    buy_threshold: float | None = None,
    sell_threshold: float | None = None,
    min_net_spread_pct: object = _UNSET,
    *,
    conn=None,
) -> bool:
    """更新关注物品的备注或阈值（note / min_net_spread_pct 显式传 None 可清空，不传则保持不变）。"""
    from datetime import UTC, datetime

    updates: dict[str, object] = {}
    if note is not _UNSET:
        updates["note"] = None if note is None else str(note)
    if buy_threshold is not None:
        updates["price_threshold_buy"] = buy_threshold
    if sell_threshold is not None:
        updates["price_threshold_sell"] = sell_threshold
    if min_net_spread_pct is not _UNSET:
        import math

        _spread_val = 0.0
        if not isinstance(min_net_spread_pct, bool) and isinstance(min_net_spread_pct, (int, float, str)):
            try:
                _parsed = float(min_net_spread_pct)
                if math.isfinite(_parsed) and _parsed > 0:
                    _spread_val = _parsed
            except (TypeError, ValueError):
                _spread_val = 0.0
        updates["min_net_spread_pct"] = _spread_val if _spread_val > 0 else None
    if not updates:
        return False
    # 用 Python 时间戳（参数化写入），不能把字符串 "datetime('now')" 当值存进去
    updates["updated_at"] = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
    sets = ", ".join(f"{k} = ?" for k in updates)
    vals = list(updates.values()) + [item_id]
    if conn is not None:
        _ensure_extra_columns(conn)
        cur = conn.execute(f"UPDATE watchlist_items SET {sets} WHERE id = ?", vals)
        return bool(cur.rowcount > 0)
    with _db().connect("user") as owned_conn:
        _ensure_extra_columns(owned_conn)
        cur = owned_conn.execute(f"UPDATE watchlist_items SET {sets} WHERE id = ?", vals)
        owned_conn.commit()
        return bool(cur.rowcount > 0)


def update_thresholds(
    item_id: int,
    buy_threshold: float | None,
    sell_threshold: float | None,
    volume_ratio_threshold: float | None = None,
    min_net_spread_pct: float | None = None,
    buy_trigger_mode: str | None = None,
    conn=None,
) -> bool:
    """更新关注物品的买价/卖价/放量比/净价差阈值（允许传 None 清空阈值，支持外部事务 conn）。"""
    from datetime import UTC, datetime

    now_str = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
    mode_norm = str(buy_trigger_mode).strip().lower() if buy_trigger_mode is not None else None
    if mode_norm in ("sell", "buy"):
        sql = """UPDATE watchlist_items
                   SET price_threshold_buy = ?,
                       price_threshold_sell = ?,
                       volume_ratio_threshold = ?,
                       min_net_spread_pct = ?,
                       buy_trigger_mode = ?,
                       updated_at = ?
                   WHERE id = ?"""
        params: tuple[object, ...] = (
            buy_threshold,
            sell_threshold,
            volume_ratio_threshold,
            min_net_spread_pct,
            mode_norm,
            now_str,
            item_id,
        )
    else:
        sql = """UPDATE watchlist_items
                   SET price_threshold_buy = ?,
                       price_threshold_sell = ?,
                       volume_ratio_threshold = ?,
                       min_net_spread_pct = ?,
                       updated_at = ?
                   WHERE id = ?"""
        params = (buy_threshold, sell_threshold, volume_ratio_threshold, min_net_spread_pct, now_str, item_id)
    if conn is not None:
        _ensure_extra_columns(conn)
        cur = conn.execute(sql, params)
        return bool(cur.rowcount > 0)
    with _db().connect("user") as owned_conn:
        _ensure_extra_columns(owned_conn)
        cur = owned_conn.execute(sql, params)
        owned_conn.commit()
        return bool(cur.rowcount > 0)


def _in_cooldown(last_alert_at: str | None, now_dt, cooldown_hours: float) -> bool:
    from datetime import UTC, datetime

    if not last_alert_at or cooldown_hours <= 0:
        return False
    text = str(last_alert_at).strip()
    if not text:
        return False
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        prev = datetime.fromisoformat(text)
    except ValueError:
        return False
    if prev.tzinfo is None:
        prev = prev.replace(tzinfo=UTC)
    return bool((now_dt - prev.astimezone(UTC)).total_seconds() < cooldown_hours * 3600.0)


def _latest_volume_ratio(conn, type_id: int, region_id: int) -> float | None:
    """计算最新一日成交量 / 近 30 日均量；无表或无历史返回 None。"""
    try:
        has_hist = conn.execute(
            "SELECT 1 FROM mkt.sqlite_master WHERE type='table' AND name='price_history'"
        ).fetchone()
        if not has_hist:
            return None
        rows = conn.execute(
            """SELECT volume FROM mkt.price_history
               WHERE type_id = ? AND region_id = ? AND volume > 0
               ORDER BY date DESC LIMIT 30""",
            (type_id, region_id),
        ).fetchall()
    except Exception:
        log.debug("services/watchlist_manager.py:347 suppressed exception", exc_info=True)
        return None
    if len(rows) < 2:
        return None
    vols = [float(r[0] or 0.0) for r in rows]
    avg_v = sum(vols) / len(vols)
    if avg_v <= 0:
        return None
    return round(vols[0] / avg_v, 2)


def _parse_alert_map(raw: object) -> dict[str, str]:
    if not raw or not isinstance(raw, str):
        return {}
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            return {str(k): str(v) for k, v in data.items() if v}
    except Exception:
        log.debug("解析 watchlist last_alerts_json 失败，按空字典处理", exc_info=True)
    return {}


def check_price_changes(
    cooldown_hours: float | None = None,
    *,
    cooldown_minutes: float = 60.0,
    sales_tax_rate: float | None = None,
    broker_fee_rate: float = 0.03,
    sell_broker_fee_rate: float | None = None,
) -> list[dict]:
    """遍历关注列表，检测价格变动、买/卖价阈值穿越、放量异动与净价差翻正（按条件独立冷却）。

    兼容旧字段：`type_id`, `name`, `old_buy`, `new_buy`, `old_sell`, `new_sell`；
    新增结构化字段：`id`, `alert_type`, `message`, `current_price`, `threshold`。
    冷却优先级：若显式传入 `cooldown_hours`（兼容旧调用），折算为分钟；否则使用 `cooldown_minutes`（默认 60 分钟）。
    """
    from datetime import UTC, datetime

    now_dt = datetime.now(UTC)
    now_ts = now_dt.timestamp()
    now_iso = now_dt.isoformat()
    now_sql = now_dt.strftime("%Y-%m-%d %H:%M:%S")
    eff_cd_min = float(cooldown_hours) * 60.0 if cooldown_hours is not None else float(cooldown_minutes)
    eff_cd_hours = eff_cd_min / 60.0
    tax_r = max(0.0, trade_math.sales_tax_rate(5) if sales_tax_rate is None else float(sales_tax_rate))
    broker_r = max(0.0, float(broker_fee_rate))
    sell_broker_r = broker_r if sell_broker_fee_rate is None else max(0.0, float(sell_broker_fee_rate))

    with _db().connect("user", "ref", "mkt") as conn:
        _ensure_extra_columns(conn)
        c = conn.cursor()
        c.execute(
            """
            SELECT wi.id, wi.type_id, wi.region_id,
                   wi.last_buy_price, wi.last_sell_price,
                   wi.price_threshold_buy, wi.price_threshold_sell,
                   wi.volume_ratio_threshold, wi.min_net_spread_pct,
                   wi.last_alert_at, wi.last_alerts_json, wi.buy_trigger_mode,
                   mp.buy_price, mp.sell_price, i.zh_name, i.en_name
            FROM watchlist_items wi
            LEFT JOIN mkt.market_prices mp ON mp.type_id = wi.type_id
                AND mp.region_id = wi.region_id
            LEFT JOIN ref.item i ON wi.type_id = i.type_id
            """
        )
        changes: list[dict] = []
        alert_updates: list[tuple[float, float, str, str, str, int]] = []
        price_updates: list[tuple[float, float, str, int]] = []
        for row in c.fetchall():
            (
                w_id,
                type_id,
                region_id,
                old_buy,
                old_sell,
                buy_th,
                sell_th,
                vol_th,
                spread_th,
                last_alert_at,
                last_alerts_raw,
                buy_trigger_mode_raw,
                new_buy,
                new_sell,
                name,
                en_name,
            ) = row
            buy_trigger_mode = str(buy_trigger_mode_raw or "sell").strip().lower()
            if buy_trigger_mode not in ("sell", "buy"):
                buy_trigger_mode = "sell"
            tid_i = int(type_id)
            rid_i = int(region_id)
            new_buy = float(new_buy or 0.0)
            new_sell = float(new_sell or 0.0)
            old_buy = float(old_buy or 0.0)
            old_sell = float(old_sell or 0.0)
            item_name = name_resolver.pick_item_name(name, en_name) or str(type_id)

            price_changed = bool(
                (old_buy and new_buy and abs(new_buy - old_buy) > 0.01)
                or (old_sell and new_sell and abs(new_sell - old_sell) > 0.01)
                or (old_buy > 0 and new_buy == 0)
                or (old_sell > 0 and new_sell == 0)
            )
            alert_map = _parse_alert_map(last_alerts_raw)
            triggered_alert = False

            def _try_emit(
                alert_type: str,
                payload: dict,
                *,
                _tid: int = tid_i,
                _rid: int = rid_i,
                _alert_map: dict[str, str] = alert_map,
                _legacy_ts: str | None = last_alert_at,
            ) -> bool:
                key = (_tid, _rid, alert_type)
                persisted_ts = _alert_map.get(alert_type)
                if persisted_ts is None and not _alert_map and _legacy_ts and alert_type == "price_change":
                    persisted_ts = _legacy_ts
                if _in_cooldown(persisted_ts, now_dt, eff_cd_hours) or _in_condition_cooldown(key, now_ts, eff_cd_min):
                    return False
                _record_condition_cooldown(key, now_ts)
                _alert_map[alert_type] = now_iso
                changes.append(payload)
                return True

            buy_ref_price = new_sell if buy_trigger_mode == "sell" else new_buy
            buy_ref_label_zh = "卖一价" if buy_trigger_mode == "sell" else "买一价"
            buy_ref_label_en = "sell price" if buy_trigger_mode == "sell" else "buy price"
            if buy_th is not None and buy_ref_price > 0 and buy_ref_price <= float(buy_th):
                if _try_emit(
                    "buy_below",
                    {
                        "id": w_id,
                        "type_id": type_id,
                        "name": item_name,
                        "alert_type": "buy_below",
                        "message": _message(
                            f"{item_name} {buy_ref_label_zh}降至 {buy_ref_price:,.2f}（≤ 进料阈值 {float(buy_th):,.2f}）",
                            f"{item_name} {buy_ref_label_en} fell to {buy_ref_price:,.2f} (≤ threshold {float(buy_th):,.2f})",
                        ),
                        "current_price": buy_ref_price,
                        "threshold": float(buy_th),
                        "old_buy": old_buy,
                        "new_buy": new_buy,
                        "old_sell": old_sell,
                        "new_sell": new_sell,
                    },
                ):
                    triggered_alert = True

            if sell_th is not None and new_sell > 0 and new_sell >= float(sell_th):
                if _try_emit(
                    "sell_above",
                    {
                        "id": w_id,
                        "type_id": type_id,
                        "name": item_name,
                        "alert_type": "sell_above",
                        "message": _message(
                            f"{item_name} 卖价升至 {new_sell:,.2f}（≥ 阈值 {float(sell_th):,.2f}）",
                            f"{item_name} sell price rose to {new_sell:,.2f} (≥ threshold {float(sell_th):,.2f})",
                        ),
                        "current_price": new_sell,
                        "threshold": float(sell_th),
                        "old_buy": old_buy,
                        "new_buy": new_buy,
                        "old_sell": old_sell,
                        "new_sell": new_sell,
                    },
                ):
                    triggered_alert = True

            if vol_th is not None:
                vol_ratio = _latest_volume_ratio(conn, tid_i, rid_i)
                if vol_ratio is not None and vol_ratio >= float(vol_th):
                    if _try_emit(
                        "volume_spike",
                        {
                            "id": w_id,
                            "type_id": type_id,
                            "name": item_name,
                            "alert_type": "volume_spike",
                            "message": _message(
                                f"{item_name} 成交放量 {vol_ratio:.2f}x（≥ 阈值 {float(vol_th):.2f}x）",
                                f"{item_name} trading volume spiked to {vol_ratio:.2f}x "
                                f"(≥ threshold {float(vol_th):.2f}x)",
                            ),
                            "current_price": new_sell or new_buy,
                            "threshold": float(vol_th),
                            "old_buy": old_buy,
                            "new_buy": new_buy,
                            "old_sell": old_sell,
                            "new_sell": new_sell,
                        },
                    ):
                        triggered_alert = True

            if spread_th is not None and new_buy > 0 and new_sell > 0:
                unit_profit = trade_math.calc_unit_net_profit(
                    new_buy,
                    new_sell,
                    sales_tax=tax_r,
                    buy_broker_rate=broker_r,
                    sell_broker_rate=sell_broker_r,
                )
                net_spread_pct = (unit_profit / new_buy) * 100.0 if new_buy > 0 else 0.0
                if net_spread_pct >= float(spread_th):
                    if _try_emit(
                        "net_spread",
                        {
                            "id": w_id,
                            "type_id": type_id,
                            "name": item_name,
                            "alert_type": "net_spread",
                            "message": _message(
                                f"{item_name} 净价差达到 {net_spread_pct:.2f}%（≥ 阈值 {float(spread_th):.2f}%）",
                                f"{item_name} net spread reached {net_spread_pct:.2f}% "
                                f"(≥ threshold {float(spread_th):.2f}%)",
                            ),
                            "current_price": round(net_spread_pct, 2),
                            "threshold": float(spread_th),
                            "old_buy": old_buy,
                            "new_buy": new_buy,
                            "old_sell": old_sell,
                            "new_sell": new_sell,
                        },
                    ):
                        triggered_alert = True

            if price_changed:
                if _try_emit(
                    "price_change",
                    {
                        "id": w_id,
                        "type_id": type_id,
                        "name": item_name,
                        "alert_type": "price_change",
                        "message": _message(
                            f"{item_name} 价格变动：买 {old_buy:,.2f}→{new_buy:,.2f}，"
                            f"卖 {old_sell:,.2f}→{new_sell:,.2f}",
                            f"{item_name} price change: buy {old_buy:,.2f}→{new_buy:,.2f}, "
                            f"sell {old_sell:,.2f}→{new_sell:,.2f}",
                        ),
                        "current_price": new_sell or new_buy,
                        "threshold": None,
                        "old_buy": old_buy,
                        "new_buy": new_buy,
                        "old_sell": old_sell,
                        "new_sell": new_sell,
                    },
                ):
                    triggered_alert = True

            if triggered_alert:
                alert_updates.append(
                    (new_buy, new_sell, now_iso, json.dumps(alert_map, ensure_ascii=False), now_sql, w_id)
                )
            elif price_changed or (old_buy == 0 and new_buy > 0) or (old_sell == 0 and new_sell > 0):
                price_updates.append((new_buy, new_sell, now_sql, w_id))
        if alert_updates:
            c.executemany(
                """UPDATE watchlist_items
                   SET last_buy_price = ?, last_sell_price = ?, last_alert_at = ?, last_alerts_json = ?, updated_at = ?
                   WHERE id = ?""",
                alert_updates,
            )
        if price_updates:
            c.executemany(
                """UPDATE watchlist_items
                   SET last_buy_price = ?, last_sell_price = ?, updated_at = ?
                   WHERE id = ?""",
                price_updates,
            )
        conn.commit()
        return changes


check_alerts = check_price_changes
