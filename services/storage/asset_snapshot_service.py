"""物品查询页空闲态仪表盘 —— 资产快照采集/查询与钱包余额读写。

完整说明见 docs/dev/module-notes.md 的 services/asset_snapshot_service.py 一节。
"""

from __future__ import annotations

import math
import sqlite3
import threading

from core.container import get_container
from core.logger import log
from core.sql_utils import chunked, in_placeholders
from domain.market_depth import sell_price_reliable
from services.infra import user_settings
from services.infra.database_manager import DatabaseManager
from services.storage import inventory_manager

# 基线表 DDL（与 services.infra.schema_migrations 的 _USER_V17_TABLES_SQL / _ORDER_EVENTS_SQL 保持一致）
SCHEMA = """
CREATE TABLE IF NOT EXISTS asset_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snap_date TEXT NOT NULL UNIQUE,          -- YYYY-MM-DD（本地日期），每天一行
    total REAL DEFAULT 0,                    -- 总资产（库存 + 挂单 + 产线 + 钱包）
    orders REAL DEFAULT 0,                   -- 挂单金额（卖单按 sell 价、买单按 buy 价）
    inventory REAL DEFAULT 0,                -- 库存材料金额
    line_value REAL DEFAULT 0,               -- 运行中产线价值（制造中产线材料占用 × 卖单价）
    wallet REAL DEFAULT 0,                   -- 钱包余额（用户手填 + 订单变动自动增减）
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS open_orders (
    order_id INTEGER PRIMARY KEY,
    is_buy INTEGER DEFAULT 0,
    price REAL DEFAULT 0,
    volume_total INTEGER DEFAULT 0,
    volume_remain INTEGER DEFAULT 0,
    location_id INTEGER DEFAULT 0,
    location_name TEXT DEFAULT '',
    type_id INTEGER DEFAULT 0,
    type_name TEXT DEFAULT '',
    issued TEXT DEFAULT '',
    duration INTEGER DEFAULT 0,
    char_id INTEGER DEFAULT 0,               -- 挂单归属角色（ESI 给 character_id；日志导出取 charID 列）
    is_corp INTEGER DEFAULT 0,               -- 军团单标记（个人单/军团单是两份独立导出）
    imported_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS order_events (
    order_id INTEGER NOT NULL,
    applied_at TEXT NOT NULL,
    outcome TEXT DEFAULT '',        -- filled / cancelled
    is_buy INTEGER DEFAULT 0,
    price REAL DEFAULT 0,
    volume INTEGER DEFAULT 0,
    delta REAL DEFAULT 0,           -- 本次对钱包余额的增减（ISK，正=加）
    PRIMARY KEY (order_id, applied_at)
);
"""

# 钱包余额在 settings.json 里的键
_WALLET_KEY = "wallet_balance"
_WALLET_PERSONAL_KEY = "wallet_personal_balance"
_WALLET_CORP_KEY = "wallet_corp_balance"

#: 参与「运行中产线价值」的计划状态（与 `char_capacity.active_lines_by_category` 同口径）
_ACTIVE_STATUSES = ("in_progress", "running", "ready")
#: 只取制造产线（科研/反应/拷贝不计入 —— 用户明确要求）
_LINE_CATEGORY = "manufacturing"
#: 取价星域：Jita（与 `inventory_manager.get_total_value` 同口径，不引新设置）
_REGION_ID = 10000002

_INSERT_SQL = """
INSERT INTO asset_snapshots (snap_date, total, orders, inventory, line_value, wallet)
VALUES (date('now','localtime'), ?, ?, ?, ?, ?)
ON CONFLICT(snap_date) DO UPDATE SET
    total = excluded.total,
    orders = excluded.orders,
    inventory = excluded.inventory,
    line_value = excluded.line_value,
    wallet = excluded.wallet,
    created_at = datetime('now','localtime')
"""


def _default_db() -> DatabaseManager:
    """惰性获取 DatabaseManager（经容器）。"""
    return get_container().db


_SCHEMA_LOCK = threading.Lock()
_SCHEMA_READY_KEYS: set[str] = set()
_WALLET_LOCK = threading.Lock()


def _conn_cache_key(conn) -> str:
    try:
        rows = conn.execute("PRAGMA database_list").fetchall()
        for row in rows:
            if row[1] == "main" and row[2]:
                return str(row[2])
    except sqlite3.Error:
        pass
    return ""


def _ensure_missing_columns(conn, table: str, cols: list[tuple[str, str]]) -> None:
    """幂等补齐表中缺失的列，兼容老库与单测直接建表的场景。"""
    try:
        existing = {str(r[1]) for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    except sqlite3.Error:
        log.debug("读取表结构失败 table=%s", table, exc_info=True)
        return
    if not existing:
        return
    for name, ddl in cols:
        if name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")


def _ensure_schema(conn, *, force: bool = False) -> None:
    """在给定连接上创建基线表（按 DB 路径缓存，避免每次读写重复执行 DDL）。"""
    key = _conn_cache_key(conn)
    if not force and key and key in _SCHEMA_READY_KEYS:
        return
    with _SCHEMA_LOCK:
        if not force and key and key in _SCHEMA_READY_KEYS:
            return
        for stmt in SCHEMA.split(";"):
            s = stmt.strip()
            if s:
                conn.execute(s)
        _ensure_missing_columns(
            conn,
            "open_orders",
            [("unit_cost", "REAL DEFAULT 0"), ("escrow", "REAL DEFAULT 0")],
        )
        _ensure_missing_columns(
            conn,
            "order_events",
            [
                ("type_id", "INTEGER DEFAULT 0"),
                ("char_id", "INTEGER DEFAULT 0"),
                ("unit_cost", "REAL DEFAULT 0"),
                ("source", "TEXT DEFAULT 'esi'"),
                ("realized_profit", "REAL DEFAULT 0"),
            ],
        )
        if key:
            _SCHEMA_READY_KEYS.add(key)


def ensure_schema() -> None:
    """确保基线表存在（给外部调用方/新库兜底）。"""
    with _default_db().connect("user") as conn:
        _ensure_schema(conn, force=True)


def _include_corp_assets() -> bool:
    """统一读取 `esi_include_corp_wallet` 设置作为个人/军团总资产开关（默认 False 与用户设置一致）。"""
    try:
        return bool(user_settings.get_include_corp_wallet())
    except Exception:
        log.debug("读取 esi_include_corp_wallet 设置失败，默认按 False 处理", exc_info=True)
        return False


def _inventory_value(*, include_corp: bool | None = None) -> tuple[float, float]:
    """inventory 线：遍历机库按卖单价估值求和（`include_corp=False` 时跳过军团绑定机库）。

    Returns:
        ``(可信合计, 未计入合计)`` —— 卖单价立不住的行不进「库存材料金额」，只作为告警依据返回。
    """
    eff_corp = _include_corp_assets() if include_corp is None else bool(include_corp)
    bindings: dict[str, dict] = {}
    if not eff_corp:
        try:
            from services.storage import hangar_service

            bindings = hangar_service.get_all_hangar_esi_bindings()
        except Exception:
            log.debug("读取机库 ESI 绑定映射失败，跳过军团机库过滤", exc_info=True)
            bindings = {}
    total = 0.0
    unreliable = 0.0
    for hangar in inventory_manager.get_hangars():
        hid = int(hangar["id"])
        if not eff_corp and str(bindings.get(str(hid), {}).get("mode") or "") == "corp":
            continue
        value = inventory_manager.get_total_value(hid, price_type="sell")
        total += float(value.get("market_total", 0) or 0)
        unreliable += float(value.get("unreliable_total", 0) or 0)
    return round(total, 2), round(unreliable, 2)


def _orders_value(*, include_corp: bool | None = None) -> float:
    """orders 线：买单优先取 escrow 冻结额，卖单取 price * volume_remain 求和（跟随 `include_corp` 开关）。"""
    eff_corp = _include_corp_assets() if include_corp is None else bool(include_corp)
    expr = (
        "COALESCE(SUM(CASE WHEN COALESCE(is_buy, 0) = 1 "
        "THEN COALESCE(NULLIF(escrow, 0), price * volume_remain) "
        "ELSE price * volume_remain END), 0)"
    )
    with _default_db().connect("user") as conn:
        _ensure_schema(conn)
        if eff_corp:
            row = conn.execute(f"SELECT {expr} FROM open_orders").fetchone()
        else:
            row = conn.execute(f"SELECT {expr} FROM open_orders WHERE COALESCE(is_corp, 0) = 0").fetchone()
    return round(float(row[0] or 0), 2)


def _sell_prices(type_ids: set[int]) -> dict[int, float]:
    """market.db 里这批 type_id 的 Jita 可信卖单价（缺失/<=0/不可信不进结果）。"""
    if not type_ids:
        return {}
    prices: dict[int, float] = {}
    with _default_db().connect("mkt") as conn:
        for chunk in chunked(sorted(type_ids)):
            marks = in_placeholders(len(chunk))
            rows = conn.execute(
                f"SELECT type_id, sell_price, buy_price, buy_volume, sell_volume "
                f"FROM market_prices WHERE region_id = ? AND type_id IN ({marks})",
                (_REGION_ID, *chunk),
            ).fetchall()
            for tid, sell, buy, bv, sv in rows:
                if sell is not None and float(sell) > 0:
                    ok = sell_price_reliable(
                        {"sell_price": sell, "buy_price": buy, "buy_volume": bv, "sell_volume": sv}
                    )
                    if ok is True:
                        prices[int(tid)] = float(sell)
    return prices


def _load_esi_job_state(include_corp: bool) -> tuple[dict[int, list[str]], list[dict]]:
    """读取 `esi_industry_jobs` 与 `plan_esi_job_bindings` 用于归属过滤与精确去重防双计。"""
    plan_job_statuses: dict[int, list[str]] = {}
    unbound_active_jobs: list[dict] = []
    try:
        from services.industry import esi_job_dedup

        cfg = esi_job_dedup.get_ownership_config()
        local_names, local_ids = esi_job_dedup.load_local_char_names_and_ids()
        with _default_db().connect("user") as conn:
            has_jobs = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='esi_industry_jobs'"
            ).fetchone()
            has_binds = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='plan_esi_job_bindings'"
            ).fetchone()
            if not has_jobs:
                return plan_job_statuses, unbound_active_jobs
            bound_job_ids: set[int] = set()
            if has_binds:
                for pid, jid, st in conn.execute(
                    """SELECT b.plan_id, b.job_id, j.status
                       FROM plan_esi_job_bindings b
                       LEFT JOIN esi_industry_jobs j ON j.job_id = b.job_id"""
                ).fetchall():
                    bound_job_ids.add(int(jid))
                    plan_job_statuses.setdefault(int(pid), []).append(str(st or "delivered").lower())
            src_sql = "" if include_corp else "AND source = 'personal'"
            for row in conn.execute(
                f"SELECT job_id, blueprint_type_id, product_type_id, activity_id, runs, source, "
                f"installer_id, installer_name FROM esi_industry_jobs "
                f"WHERE status IN ('active', 'ready') {src_sql}"
            ).fetchall():
                jid = int(row[0])
                if jid in bound_job_ids:
                    continue
                job_dict = {
                    "job_id": jid,
                    "blueprint_type_id": int(row[1] or 0),
                    "product_type_id": int(row[2] or 0),
                    "activity_id": int(row[3] or 1),
                    "runs": max(1, int(row[4] or 1)),
                    "source": str(row[5] or "personal"),
                    "installer_id": int(row[6] or 0) if row[6] is not None else 0,
                    "installer_name": str(row[7] or ""),
                }
                is_mine, _matched = esi_job_dedup.resolve_job_ownership(job_dict, local_names, local_ids, cfg)
                if not is_mine:
                    continue
                unbound_active_jobs.append(job_dict)
    except Exception:
        log.debug("读取 ESI 产线去重状态跳过", exc_info=True)
    return plan_job_statuses, unbound_active_jobs


def _line_value(*, include_corp: bool | None = None) -> float:
    """line_value 线：防双计计算制造/反应在制产线占用价值（按在跑比例折算 + 未绑定同品不叠加）。"""
    from services.industry.plan_execution import material_requirements
    from services.industry.plan_service import load_plans_for_wizard

    eff_corp = _include_corp_assets() if include_corp is None else bool(include_corp)
    plan_job_statuses, unbound_esi_jobs = _load_esi_job_state(eff_corp)

    try:
        raw_plans = [
            p
            for p in (load_plans_for_wizard() or [])
            if str(p.get("category") or "") == _LINE_CATEGORY and str(p.get("status") or "").lower() in _ACTIVE_STATUSES
        ]
    except Exception:
        log.exception("运行中产线价值：计划加载失败")
        raw_plans = []

    active_product_ids = {
        int(p.get("product_type_id") or 0) for p in raw_plans if int(p.get("product_type_id") or 0) > 0
    }
    local_slots_by_key: dict[tuple[int, int], int] = {}
    plans: list[tuple[dict, float]] = []
    for p in raw_plans:
        pid = int(p.get("id") or 0)
        par = max(1, int(p.get("parallels") or 1))
        # 1) 绑定了 ESI 实盘时按「仍在跑/待交付线数 ÷ 总线数」折算（交付 1 条退 1 条）
        bound_sts = plan_job_statuses.get(pid)
        ratio = 1.0
        if bound_sts:
            live_n = sum(1 for st in bound_sts if st in ("active", "ready"))
            if live_n <= 0:
                continue
            ratio = min(1.0, live_n / float(par))
        # 2) 母子嵌套子项去重：父成品亦在活动中时不重复计子项原料
        parent_tid = int(p.get("component_parent_type_id") or 0)
        if parent_tid > 0 and parent_tid in active_product_ids:
            continue
        p_tid = int(p.get("product_type_id") or 0)
        p_act = 9 if str(p.get("category") or "").lower() == "reaction" else 1
        if p_tid > 0 and not bound_sts:
            local_slots_by_key[(p_tid, p_act)] = local_slots_by_key.get((p_tid, p_act), 0) + par
        plans.append((p, ratio))

    needs: dict[int, float] = {}
    for plan, ratio in plans:
        try:
            for req in material_requirements(plan):
                type_id = int(req.get("type_id") or 0)
                if type_id:
                    needs[type_id] = needs.get(type_id, 0.0) + float(req.get("need") or 0) * ratio
        except Exception:
            log.exception("运行中产线价值：计划 %s 的材料需求计算失败", plan.get("id"))

    # 3) 游戏内直接开启的未绑定本人 ESI 制造产线：同品同活动先扣减未绑定本地线数，避免双算
    unbound_mfg: list[dict] = []
    for j in unbound_esi_jobs:
        if j["activity_id"] != 1 or j["blueprint_type_id"] <= 0:
            continue
        j_key = (int(j.get("product_type_id") or j["blueprint_type_id"]), 1)
        if local_slots_by_key.get(j_key, 0) > 0:
            local_slots_by_key[j_key] -= 1
            continue
        unbound_mfg.append(j)
    if unbound_mfg:
        try:
            bp_ids = sorted({j["blueprint_type_id"] for j in unbound_mfg})
            ph = ",".join("?" for _ in bp_ids)
            with _default_db().connect("bp") as bp_conn:
                mats_by_bp: dict[int, list[tuple[int, int]]] = {}
                for b_tid, m_tid, qty in bp_conn.execute(
                    f"SELECT blueprint_type_id, material_type_id, quantity FROM blueprint_materials "
                    f"WHERE blueprint_type_id IN ({ph}) AND activity IN ('manufacturing', 'reaction')",
                    tuple(bp_ids),
                ).fetchall():
                    mats_by_bp.setdefault(int(b_tid), []).append((int(m_tid), int(qty)))
            for j in unbound_mfg:
                runs = j["runs"]
                for m_tid, base_qty in mats_by_bp.get(j["blueprint_type_id"], ()):
                    needs[m_tid] = needs.get(m_tid, 0.0) + float(base_qty) * runs
        except Exception:
            log.debug("补计未绑定 ESI 在制产线材料价值跳过", exc_info=True)

    if not needs:
        if not plans and not unbound_mfg:
            log.info("运行中产线价值：没有制造中（%s）的活跃计划或未绑定 ESI 作业，记为 0", _LINE_CATEGORY)
        else:
            log.warning(
                "运行中产线价值：%d 条制造中计划没解出任何材料需求，记为 0（计划 %s）",
                len(plans),
                [p.get("id") for p, _ratio in plans],
            )
        return 0.0

    try:
        prices = _sell_prices(set(needs))
    except sqlite3.Error:
        log.exception("运行中产线价值：market.db 卖单价读取失败")
        return 0.0
    missing = sorted(tid for tid in needs if tid not in prices)
    if missing:
        log.warning("运行中产线价值：%s 种物料没有卖单价，按 0 计（示例 %s）", len(missing), missing[:5])
    return round(sum(qty * prices.get(tid, 0.0) for tid, qty in needs.items()), 2)


def record_snapshot(wallet: float | None = None) -> dict:
    """采集当日资产快照并 upsert（同日重复覆盖，不累积）。

    Args:
        wallet: 钱包余额；None 时读 ``get_wallet_balance()``。

    Returns:
        该行 dict：``{"date", "total", "orders", "inventory", "line_value", "wallet"}``。
    """
    if wallet is None:
        wallet = get_wallet_balance()
    wallet = float(wallet)

    include_corp = _include_corp_assets()
    inventory, unreliable = _inventory_value(include_corp=include_corp)
    if unreliable > 0:
        log.warning(
            "库存估值：卖单价离群的行未计入，合计 %s ISK（判据见 domain/market_depth.sell_price_reliable）",
            f"{unreliable:,.2f}",
        )
    orders = _orders_value(include_corp=include_corp)
    line_value = _line_value(include_corp=include_corp)
    total = round(inventory + orders + line_value + wallet, 2)

    with _default_db().connect("user") as conn:
        _ensure_schema(conn)
        conn.execute(_INSERT_SQL, (total, orders, inventory, line_value, wallet))
        row = conn.execute("SELECT snap_date FROM asset_snapshots WHERE snap_date = date('now','localtime')").fetchone()
    snap_date = row[0] if row else ""

    return {
        "date": snap_date,
        "total": total,
        "orders": orders,
        "inventory": inventory,
        "line_value": line_value,
        "wallet": wallet,
    }


def load_series(days: int = 90) -> list[dict]:
    """按日期升序返回最近 ``days`` 天内的快照序列。

    每项 ``{"date", "total", "orders", "inventory", "line_value", "wallet"}``；
    库为空时返回 ``[]``，不抛异常。
    """
    offset = f"-{max(int(days), 0)} days"
    with _default_db().connect("user") as conn:
        _ensure_schema(conn)
        rows = conn.execute(
            "SELECT snap_date, total, orders, inventory, line_value, wallet FROM asset_snapshots "
            "WHERE snap_date >= date('now','localtime', ?) ORDER BY snap_date ASC",
            (offset,),
        ).fetchall()
    return [
        {"date": r[0], "total": r[1], "orders": r[2], "inventory": r[3], "line_value": r[4], "wallet": r[5]}
        for r in rows
    ]


def adjust_wallet_balance(delta: float) -> float:
    """按订单变动增减钱包余额（加锁防并发丢更新，返回调整后的值）。

    订单成交对钱包的影响是**一次性**的：卖单成交 +价格×剩余量、买单成交 −价格×剩余量。
    与 ``set_wallet_balance`` 分开命名，是为了让调用点的意图（增减 vs 覆盖）一眼可辨。
    """
    d = float(delta)
    if not math.isfinite(d):
        raise ValueError(f"invalid wallet delta: {delta!r}")
    with _WALLET_LOCK:
        value = round(get_wallet_balance() + d, 2)
        user_settings.save_settings({_WALLET_KEY: value})
        return value


def get_wallet_balance() -> float:
    """wallet 线：读 settings.json 里的钱包余额；缺失/非数值/非有限值一律 0.0。"""
    raw = user_settings.load_settings().get(_WALLET_KEY)
    if isinstance(raw, bool):
        return 0.0
    try:
        val = float(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.0
    return val if math.isfinite(val) else 0.0


def _parse_optional_wallet(raw: object) -> float | None:
    if raw is None or isinstance(raw, bool):
        return None
    try:
        val = float(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return val if math.isfinite(val) else None


def get_wallet_breakdown() -> dict[str, float | None]:
    """读取最近一次 ESI 同步记录的个人/军团钱包余额分项；未记录时返回 None。"""
    settings = user_settings.load_settings()
    return {
        "personal": _parse_optional_wallet(settings.get(_WALLET_PERSONAL_KEY)),
        "corp": _parse_optional_wallet(settings.get(_WALLET_CORP_KEY)),
    }


def set_wallet_breakdown(*, personal: float | None, corp: float | None) -> None:
    """写回最近一次同步的个人/军团钱包余额分项（加锁 read-modify-write）。"""
    updates: dict[str, float | None] = {}
    if personal is None:
        updates[_WALLET_PERSONAL_KEY] = None
    else:
        p = float(personal)
        if not math.isfinite(p):
            raise ValueError(f"invalid personal wallet balance: {personal!r}")
        updates[_WALLET_PERSONAL_KEY] = round(p, 2)

    if corp is None:
        updates[_WALLET_CORP_KEY] = None
    else:
        c = float(corp)
        if not math.isfinite(c):
            raise ValueError(f"invalid corp wallet balance: {corp!r}")
        updates[_WALLET_CORP_KEY] = round(c, 2)

    with _WALLET_LOCK:
        user_settings.save_settings(updates)


def set_wallet_balance(value: float) -> None:
    """写回钱包余额（加锁 read-modify-write，保留 settings.json 其余键）。"""
    v = float(value)
    if not math.isfinite(v):
        raise ValueError(f"invalid wallet balance: {value!r}")
    with _WALLET_LOCK:
        user_settings.save_settings({_WALLET_KEY: v})
