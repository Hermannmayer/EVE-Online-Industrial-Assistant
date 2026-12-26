"""统一数据同步中心（ESI & 第三方行情/历史/工业/LP/资产 合一调度）。

将原先散落在顶栏「更新价格」、PLEX 页「补齐历史 (EVE Ref)」、LP 页「刷新 LP 表」等各处的
外部数据拉取收口到单一服务，按 5 个领域维护新鲜度（TTL）、支持智能增量同步与按项强制刷新，
并在同步完成后统一递增缓存版本号并清理市场监控只读缓存。
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from services.infra.database_manager import get_db

log = logging.getLogger(__name__)

_CACHE_GENERATION: int = 0
_SYNC_EVENT_LOCK = threading.Lock()
_SYNC_SUBSCRIBERS: list[Callable[[list[str], int], Any]] = []


def subscribe_sync_event(callback: Callable[[list[str], int], Any]) -> None:
    """注册同步完成事件回调：`callback(domains: list[str], generation: int)`。"""
    if not callable(callback):
        return
    with _SYNC_EVENT_LOCK:
        if callback not in _SYNC_SUBSCRIBERS:
            _SYNC_SUBSCRIBERS.append(callback)


def unsubscribe_sync_event(callback: Callable[[list[str], int], Any]) -> None:
    """取消注册同步完成事件回调。"""
    with _SYNC_EVENT_LOCK:
        try:
            _SYNC_SUBSCRIBERS.remove(callback)
        except ValueError:
            pass


def _emit_sync_event(domains: list[str], generation: int) -> None:
    """线程安全地广播同步完成事件；单个订阅者异常会被捕获记录，不影响同步流程。"""
    with _SYNC_EVENT_LOCK:
        listeners = list(_SYNC_SUBSCRIBERS)
    dom_list = list(domains)
    for cb in listeners:
        try:
            cb(dom_list, generation)
        except Exception:
            log.warning("同步事件回调执行失败 cb=%r", cb, exc_info=True)


def get_cache_generation() -> int:
    """返回当前进程内市场数据缓存版本号（每次成功同步后自增）。"""
    return _CACHE_GENERATION


def bump_cache_generation(*, _emit: bool = True) -> int:
    """递增并返回进程内市场数据缓存版本号，默认自动触发同步事件广播与空闲内存回收。"""
    global _CACHE_GENERATION
    _CACHE_GENERATION += 1
    gen = _CACHE_GENERATION
    try:
        from services.storage.history_parquet_store import release_idle_duckdb

        release_idle_duckdb(force=True)
    except Exception:
        log.debug("同步后释放 DuckDB 空闲连接失败", exc_info=True)
    try:
        from core.container import get_container

        db = get_container().db
        if hasattr(db, "shrink_memory"):
            db.shrink_memory()
    except Exception:
        log.debug("同步后回收 SQLite 缓存失败", exc_info=True)
    if _emit:
        _emit_sync_event([], gen)
    return gen


__all__ = [
    "SYNC_DOMAINS",
    "SyncDomainMeta",
    "_emit_sync_event",
    "bump_cache_generation",
    "get_cache_generation",
    "get_sync_status",
    "run_data_sync",
    "subscribe_sync_event",
    "unsubscribe_sync_event",
]


@dataclass(frozen=True)
class SyncDomainMeta:
    key: str
    label: str
    source: str
    ttl_seconds: int
    description: str


SYNC_DOMAINS: tuple[SyncDomainMeta, ...] = (
    SyncDomainMeta(
        key="prices",
        label="实时行情与全域 PLEX",
        source="ESI /markets/",
        ttl_seconds=30 * 60,
        description="拉取选定星域买卖盘实时价与全域 PLEX 价格",
    ),
    SyncDomainMeta(
        key="history",
        label="日线历史补齐",
        source="EVE Ref + ESI",
        ttl_seconds=12 * 3600,
        description="增量补齐吉他与全域 PLEX 日线 K 线与成交额历史",
    ),
    SyncDomainMeta(
        key="industry",
        label="星系工业成本指数",
        source="ESI /industry/",
        ttl_seconds=6 * 3600,
        description="更新星系制造/反应/研究成本指数",
    ),
    SyncDomainMeta(
        key="lp_store",
        label="NPC 军团 LP 目录",
        source="ESI /loyalty/",
        ttl_seconds=7 * 24 * 3600,
        description="同步 25 个主流势力 NPC 军团 LP 商店兑换表",
    ),
    SyncDomainMeta(
        key="assets",
        label="角色机库与蓝图资产",
        source="ESI /characters/",
        ttl_seconds=2 * 3600,
        description="同步已授权角色的机库库存、PLEX/脑浆持仓与蓝图",
    ),
)

_DOMAIN_MAP: dict[str, SyncDomainMeta] = {d.key: d for d in SYNC_DOMAINS}


def _run_coro(coro: Any) -> Any:
    """在同步上下文中安全执行协程（兼容已有事件循环场景）。"""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


def _table_exists(conn, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    ).fetchone()
    return row is not None


_META_TABLE_LOCK = threading.Lock()
_META_TABLE_READY: set[str] = set()


def _meta_db_key(conn_mgr: Any, conn: Any) -> str:
    """Resolve a stable cache key for the market DB file (empty string if unknown/in-memory)."""
    for attr in ("mkt_db", "mkt_path"):
        val = getattr(conn_mgr, attr, None)
        if val:
            return str(val)
    try:
        row = conn.execute("PRAGMA database_list").fetchone()
        if row and len(row) >= 3 and row[2]:
            return str(row[2])
    except Exception:
        log.debug("读取 PRAGMA database_list 失败", exc_info=True)
    return ""


def _ensure_sync_meta_table(conn, *, conn_mgr: Any = None, force: bool = False) -> str:
    key = _meta_db_key(conn_mgr, conn)
    if not force and key and key in _META_TABLE_READY:
        return key
    conn.execute(
        """CREATE TABLE IF NOT EXISTS data_sync_meta (
               domain TEXT PRIMARY KEY,
               last_sync_ts REAL NOT NULL DEFAULT 0,
               last_status TEXT NOT NULL DEFAULT '',
               last_summary TEXT NOT NULL DEFAULT ''
           )"""
    )
    if key:
        with _META_TABLE_LOCK:
            _META_TABLE_READY.add(key)
    return key


def _format_age(ts: float | None, now_ts: float) -> str:
    if not ts or ts <= 0:
        return "从未同步"
    delta = max(0, int(now_ts - ts))
    if delta < 60:
        return "刚刚"
    if delta < 3600:
        return f"{delta // 60} 分钟前"
    if delta < 86400:
        return f"{delta // 3600} 小时前"
    return f"{delta // 86400} 天前"


def _probe_db_timestamps(conn, conn_mgr=None) -> dict[str, float]:
    """从各业务表反推真实数据更新时间（首次运行无 meta 记录时依然准确）。"""
    out: dict[str, float] = {}
    try:
        if _table_exists(conn, "market_prices"):
            row = conn.execute("SELECT MAX(fetch_time) FROM market_prices").fetchone()
            if row and row[0]:
                out["prices"] = _parse_ts(row[0])
    except Exception:
        log.debug("探测 market_prices 更新时间失败", exc_info=True)
    try:
        if _table_exists(conn, "price_history"):
            row = conn.execute("SELECT MAX(date) FROM price_history").fetchone()
            if row and row[0]:
                out["history"] = _parse_ts(row[0])
    except Exception:
        log.debug("探测 price_history 更新时间失败", exc_info=True)
    try:
        if _table_exists(conn, "lp_store_offers"):
            row = conn.execute("SELECT MAX(updated_at) FROM lp_store_offers").fetchone()
            if row and row[0]:
                out["lp_store"] = _parse_ts(row[0])
    except Exception:
        log.debug("探测 lp_store_offers 更新时间失败", exc_info=True)
    if conn_mgr is not None:
        try:
            with conn_mgr.connect("ref") as rconn:
                if _table_exists(rconn, "industry_system_costs"):
                    cols = {str(r[1]) for r in rconn.execute("PRAGMA table_info(industry_system_costs)").fetchall()}
                    time_col = "fetch_time" if "fetch_time" in cols else ("updated_at" if "updated_at" in cols else "")
                    if time_col:
                        row = rconn.execute(f"SELECT MAX({time_col}) FROM industry_system_costs").fetchone()
                        if row and row[0]:
                            out["industry"] = _parse_ts(row[0])
        except Exception:
            log.debug("探测 reference.db industry_system_costs 更新时间失败", exc_info=True)
    if conn_mgr is not None:
        try:
            with conn_mgr.connect("user") as uconn:
                for tbl, col in (
                    ("inventory_items", "created_at"),
                    ("inventory", "updated_at"),
                    ("hangars", "updated_at"),
                ):
                    if _table_exists(uconn, tbl):
                        cols = {str(r[1]) for r in uconn.execute(f"PRAGMA table_info({tbl})").fetchall()}
                        if col in cols:
                            row = uconn.execute(f"SELECT MAX({col}) FROM {tbl}").fetchone()
                            if row and row[0]:
                                ts = _parse_ts(row[0])
                                if ts > out.get("assets", 0.0):
                                    out["assets"] = ts
        except Exception:
            log.debug("探测 user 库资产更新时间失败", exc_info=True)
    return out


def _parse_ts(val: Any) -> float:
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val or "").strip()
    if not s:
        return 0.0
    try:
        return float(s)
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(s[: len(fmt) + 2].rstrip("Z"), fmt).timestamp()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except Exception:
        log.debug("services/data_sync_service.py:276 suppressed exception", exc_info=True)
        return 0.0


def get_sync_status(_db=None) -> list[dict[str, Any]]:
    """返回所有同步领域的新鲜度状态（用于数据同步中心 UI 展示）。"""
    now_ts = time.time()
    conn_mgr = _db or get_db()
    meta_rows: dict[str, tuple[float, str, str]] = {}
    probed: dict[str, float] = {}
    try:
        with conn_mgr.connect("mkt") as conn:
            key = _ensure_sync_meta_table(conn, conn_mgr=conn_mgr)
            try:
                rows = conn.execute(
                    "SELECT domain, last_sync_ts, last_status, last_summary FROM data_sync_meta"
                ).fetchall()
            except Exception:
                # 若底层 DB 文件在进程内被替换，清理缓存并重试一次建表
                if key:
                    with _META_TABLE_LOCK:
                        _META_TABLE_READY.discard(key)
                _ensure_sync_meta_table(conn, conn_mgr=conn_mgr, force=True)
                rows = conn.execute(
                    "SELECT domain, last_sync_ts, last_status, last_summary FROM data_sync_meta"
                ).fetchall()
            for dom, ts, st, sm in rows:
                meta_rows[str(dom)] = (float(ts or 0.0), str(st or ""), str(sm or ""))
            probed = _probe_db_timestamps(conn, conn_mgr=conn_mgr)
    except Exception:
        log.debug("读取同步状态失败", exc_info=True)

    result: list[dict[str, Any]] = []
    for meta in SYNC_DOMAINS:
        m_ts, m_status, m_summary = meta_rows.get(meta.key, (0.0, "", ""))
        p_ts = probed.get(meta.key, 0.0)
        eff_ts = max(m_ts, p_ts)
        is_fresh = eff_ts > 0 and m_status not in ("skipped", "error") and (now_ts - eff_ts) < meta.ttl_seconds
        result.append(
            {
                "key": meta.key,
                "label": meta.label,
                "source": meta.source,
                "description": meta.description,
                "ttlSeconds": meta.ttl_seconds,
                "lastSyncTs": eff_ts,
                "ageText": _format_age(eff_ts, now_ts),
                "isFresh": is_fresh,
                "status": m_status or ("fresh" if is_fresh else ("stale" if eff_ts > 0 else "never")),
                "summary": m_summary,
            }
        )
    return result


def _record_sync_meta(domain: str, status: str, summary: str, *, _db=None) -> None:
    conn_mgr = _db or get_db()
    try:
        with conn_mgr.connect("mkt") as conn:
            _ensure_sync_meta_table(conn, conn_mgr=conn_mgr)
            conn.execute(
                """INSERT INTO data_sync_meta (domain, last_sync_ts, last_status, last_summary)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT(domain) DO UPDATE SET
                       last_sync_ts = excluded.last_sync_ts,
                       last_status = excluded.last_status,
                       last_summary = excluded.last_summary""",
                (domain, time.time(), status, summary[:200]),
            )
            conn.commit()
    except Exception:
        log.debug("写入同步元数据失败 domain=%s", domain, exc_info=True)


def run_data_sync(
    domains: list[str] | tuple[str, ...] | None = None,
    *,
    force: bool = False,
    region_id: int = 10000002,
    progress_cb: Callable[[str], None] | None = None,
    price_trigger: Callable[[], Any] | None = None,
    should_stop: Callable[[], bool] | None = None,
    _db=None,
) -> dict[str, Any]:
    """统一执行指定领域的数据同步。

    - `domains=None` 时遍历全部 5 个领域（prices / history / industry / lp_store / assets）；
    - `force=False`（智能增量模式）自动跳过仍在 TTL 内的新鲜领域；
    - `should_stop` 返回 True 时停止后续领域同步；
    - 完成后统一递增缓存版本号并清空 `services.market.market_chain_service` 进程级只读缓存。
    """
    selected = [str(d) for d in (domains or [m.key for m in SYNC_DOMAINS]) if str(d) in _DOMAIN_MAP]
    status_map = {row["key"]: row for row in get_sync_status(_db=_db)}

    outcomes: dict[str, dict[str, Any]] = {}
    any_updated = False

    def _stopped() -> bool:
        return bool(should_stop and should_stop())

    def _emit(msg: str) -> None:
        if callable(progress_cb):
            try:
                progress_cb(msg)
            except Exception:
                log.debug("同步进度回调执行失败 msg=%s", msg, exc_info=True)

    def _pct_cb(_pct: int, msg: str) -> None:
        if msg:
            _emit(str(msg))

    for key in selected:
        if _stopped():
            outcomes[key] = {"status": "cancelled", "summary": "任务已取消"}
            continue
        meta = _DOMAIN_MAP[key]
        st = status_map.get(key, {})
        if not force and st.get("isFresh"):
            outcomes[key] = {"status": "skipped", "summary": f"仍在有效期内（{st.get('ageText', '')}）"}
            continue

        _emit(f"正在同步：{meta.label} ({meta.source})…")
        try:
            if key == "prices":
                if callable(price_trigger):
                    price_trigger()
                    summary = "已异步触发实时市场价格更新（完成后生效）"
                    _record_sync_meta(key, "triggered", summary, _db=_db)
                    outcomes[key] = {"status": "triggered", "summary": summary, "async": True}
                else:
                    from core.constants import TRADE_HUBS
                    from services.importers import getprices
                    from services.infra import user_settings

                    raw_regions = user_settings.load_settings().get("update_regions")
                    target_regions = (
                        [str(r) for r in raw_regions if str(r) in TRADE_HUBS] if isinstance(raw_regions, list) else []
                    )
                    res_price = getprices.run_price_update(
                        regions=target_regions or None,
                        progress_cb=_pct_cb if callable(progress_cb) else None,
                        should_stop=should_stop,
                    )
                    if isinstance(res_price, dict) and res_price.get("cancelled"):
                        summary = "实时市场价格同步已取消"
                        outcomes[key] = {"status": "cancelled", "summary": summary}
                    else:
                        label_regions = f"（{', '.join(target_regions)}）" if target_regions else ""
                        summary = f"实时市场价格已更新{label_regions}"
                        _record_sync_meta(key, "ok", summary, _db=_db)
                        outcomes[key] = {"status": "ok", "summary": summary}
                        any_updated = True

            elif key == "history":
                from services.importers.everef_history import sync_everef_history

                res = sync_everef_history(days=30)
                if isinstance(res, dict):
                    days_n = int(res.get("days_synced") or res.get("days_imported") or 0)
                    rows_n = int(res.get("rows_written") or res.get("rows_imported") or 0)
                    summary = f"补齐 {days_n} 天历史（{rows_n} 条）"
                else:
                    summary = "历史日线补齐完成"
                try:
                    from services.market.market_index_service import rebuild_market_index_daily

                    rebuild_market_index_daily(region_id=region_id)
                except Exception:
                    log.warning("历史同步后刷新 market_index_daily 失败（已忽略，读路径会自动兜底）", exc_info=True)
                _record_sync_meta(key, "ok", summary, _db=_db)
                outcomes[key] = {"status": "ok", "summary": summary}
                any_updated = True

            elif key == "industry":
                from services.importers import getindustry

                res = _run_coro(getindustry.run_industry_update(progress_cb=_pct_cb if callable(progress_cb) else None))
                summary = "星系工业成本指数已更新"
                if isinstance(res, dict) and res.get("systems"):
                    summary = f"已更新 {int(res['systems'])} 个星系工业成本指数"
                _record_sync_meta(key, "ok", summary, _db=_db)
                outcomes[key] = {"status": "ok", "summary": summary}
                any_updated = True

            elif key == "lp_store":
                from services.importers.getlpstore import sync_lp_store_offers

                res = sync_lp_store_offers()
                if isinstance(res, dict):
                    cnt = int(res.get("offers_count") or res.get("total_offers") or 0)
                    corps = int(res.get("corps_synced") or res.get("corps_count") or 0)
                    summary = f"已同步 {corps} 家军团 / {cnt} 条 LP 兑换"
                else:
                    summary = "LP 商店目录已更新"
                _record_sync_meta(key, "ok", summary, _db=_db)
                outcomes[key] = {"status": "ok", "summary": summary}
                any_updated = True

            elif key == "assets":
                conn_mgr = _db or get_db()
                char_count = 0
                with conn_mgr.connect("user") as uconn:
                    if _table_exists(uconn, "esi_tokens"):
                        row = uconn.execute("SELECT COUNT(*) FROM esi_tokens").fetchone()
                        char_count = int(row[0] or 0) if row else 0
                if char_count <= 0:
                    summary = "未检测到已授权 ESI 角色，已跳过"
                    _record_sync_meta(key, "skipped", summary, _db=_db)
                    outcomes[key] = {"status": "skipped", "summary": summary}
                else:
                    summary = f"已检测到 {char_count} 个授权角色，但后端尚未接入角色机库/蓝图 ESI 同步入口"
                    _record_sync_meta(key, "skipped", summary, _db=_db)
                    outcomes[key] = {"status": "skipped", "summary": summary}

        except Exception as exc:
            log.warning("数据同步失败 domain=%s: %s", key, exc, exc_info=True)
            err_msg = f"失败：{exc}"
            _record_sync_meta(key, "error", err_msg, _db=_db)
            outcomes[key] = {"status": "error", "summary": err_msg, "error": str(exc)}

    if any_updated:
        gen = bump_cache_generation(_emit=False)
        try:
            from services.market.market_chain_service import clear_market_chain_caches

            clear_market_chain_caches()
        except Exception:
            log.debug("清理 market_chain 缓存失败", exc_info=True)
        updated_domains = [k for k, v in outcomes.items() if v.get("status") == "ok"]
        _emit_sync_event(updated_domains, gen)

    return {
        "updated": any_updated,
        "cache_generation": get_cache_generation(),
        "outcomes": outcomes,
        "statuses": get_sync_status(_db=_db),
    }
