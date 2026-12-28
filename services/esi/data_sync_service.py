"""统一数据同步中心（ESI & 第三方行情/合同/击杀/角色/工业/历史/LP 合一调度）。

将各处外部数据拉取收口到单一服务，按 7 个数据域维护新鲜度（TTL）与用户策略配置，
支持智能增量同步、按项强制刷新与后台自动调度，并在同步完成后统一递增缓存版本号。
"""

from __future__ import annotations

import asyncio
import copy
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from core.constants import TRADE_HUBS
from services.infra import user_settings
from services.infra.database_manager import get_db

log = logging.getLogger(__name__)

_CACHE_GENERATION: int = 0
_SYNC_EVENT_LOCK = threading.Lock()
_SYNC_SUBSCRIBERS: list[Callable[[list[str], int], Any]] = []

_MIN_TTL_SECONDS = 300
_MAX_TTL_SECONDS = 30 * 86400
_VALID_CONTRACT_SOURCES = ("everef", "esi")
_VALID_HISTORY_DAYS = (14, 30, 60, 90)
_CONTRACT_ESI_FILL_LIMIT = 150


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
    with _SYNC_EVENT_LOCK:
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
    "default_sync_config",
    "get_cache_generation",
    "get_sync_config",
    "get_sync_status",
    "reset_sync_config",
    "run_data_sync",
    "save_sync_config",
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
    default_enabled: bool = True


SYNC_DOMAINS: tuple[SyncDomainMeta, ...] = (
    SyncDomainMeta(
        key="prices",
        label="实时市场行情",
        source="ESI /markets/",
        ttl_seconds=1800,
        description="拉取选定星域买卖盘实时价与全域 PLEX 价格",
        default_enabled=True,
    ),
    SyncDomainMeta(
        key="contracts",
        label="全服公开合同",
        source="EVE Ref / ESI",
        ttl_seconds=1800,
        description="同步全服公开合同快照（支持 EVE Ref 优先与 ESI 回退）",
        default_enabled=True,
    ),
    SyncDomainMeta(
        key="system_kills",
        label="星系击杀热度",
        source="ESI /universe/",
        ttl_seconds=3600,
        description="更新各星系近期舰船与太空舱击杀热度缓存",
        default_enabled=True,
    ),
    SyncDomainMeta(
        key="character_esi",
        label="角色钱包与挂单",
        source="ESI /characters/",
        ttl_seconds=900,
        description="同步已授权角色的钱包余额与未结市场挂单",
        default_enabled=True,
    ),
    SyncDomainMeta(
        key="industry",
        label="星系工业成本指数",
        source="ESI /industry/",
        ttl_seconds=21600,
        description="更新星系制造/反应/研究成本指数",
        default_enabled=True,
    ),
    SyncDomainMeta(
        key="history",
        label="市场日线历史",
        source="EVE Ref + ESI",
        ttl_seconds=43200,
        description="增量补齐贸易枢纽与全域 PLEX 日线 K 线历史",
        default_enabled=True,
    ),
    SyncDomainMeta(
        key="lp_store",
        label="NPC 军团 LP 目录",
        source="ESI /loyalty/",
        ttl_seconds=604800,
        description="同步主流势力 NPC 军团 LP 商店兑换表",
        default_enabled=False,
    ),
)

_DEFAULT_DOMAIN_OPTIONS: dict[str, dict[str, Any]] = {
    "prices": {"regions": ["Jita"]},
    "contracts": {"source": "everef"},
    "system_kills": {},
    "character_esi": {},
    "industry": {},
    "history": {"days": 30},
    "lp_store": {},
}

_DOMAIN_MAP: dict[str, SyncDomainMeta] = {d.key: d for d in SYNC_DOMAINS}


def _clamp_ttl(raw: Any, fallback: int) -> int:
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return fallback
    return max(_MIN_TTL_SECONDS, min(_MAX_TTL_SECONDS, val))


def _sanitize_domain_options(key: str, raw: Any) -> dict[str, Any]:
    src = raw if isinstance(raw, dict) else {}
    if key == "prices":
        raw_regions = src.get("regions")
        regions = [str(r) for r in raw_regions if str(r) in TRADE_HUBS] if isinstance(raw_regions, list) else []
        dedup: list[str] = []
        for r in regions:
            if r not in dedup:
                dedup.append(r)
        return {"regions": dedup or ["Jita"]}
    if key == "contracts":
        val = str(src.get("source") or "everef").strip().lower()
        return {"source": val if val in _VALID_CONTRACT_SOURCES else "everef"}
    if key == "history":
        try:
            days = int(src.get("days", 30))
        except (TypeError, ValueError):
            days = 30
        return {"days": days if days in _VALID_HISTORY_DAYS else 30}
    return {}


def default_sync_config() -> dict[str, Any]:
    """返回统一数据同步引擎的默认策略配置（深拷贝）。"""
    return {
        "auto_sync_enabled": True,
        "domains": {
            meta.key: {
                "enabled": meta.default_enabled,
                "ttl_seconds": meta.ttl_seconds,
                "options": copy.deepcopy(_DEFAULT_DOMAIN_OPTIONS.get(meta.key, {})),
            }
            for meta in SYNC_DOMAINS
        },
    }


def _legacy_sync_patch(settings: dict[str, Any]) -> tuple[bool | None, dict[str, Any]]:
    """从旧版顶层设置字段提取兼容的同步配置补丁。"""
    auto_global: bool | None = None
    if "auto_update_enabled" in settings:
        auto_global = bool(settings.get("auto_update_enabled"))
    prices_patch: dict[str, Any] = {}
    if "auto_update_enabled" in settings:
        prices_patch["enabled"] = bool(settings.get("auto_update_enabled"))
    if isinstance(settings.get("update_regions"), list):
        regions = [str(r) for r in settings["update_regions"] if str(r) in TRADE_HUBS]
        if regions:
            prices_patch["options"] = {"regions": regions}
    raw_interval = settings.get("update_interval")
    if raw_interval is not None:
        try:
            interval_min = int(raw_interval)
            if interval_min > 0:
                prices_patch["ttl_seconds"] = _clamp_ttl(interval_min * 60, 1800)
        except (TypeError, ValueError):
            pass
    return auto_global, prices_patch


def get_sync_config() -> dict[str, Any]:
    """读取并合并持久化同步策略配置，同时与旧版价格更新字段平滑联动。"""
    settings = user_settings.load_settings()
    cfg = default_sync_config()
    raw_saved = settings.get("sync_config")
    saved = raw_saved if isinstance(raw_saved, dict) else {}
    saved_domains = saved.get("domains") if isinstance(saved.get("domains"), dict) else {}

    legacy_auto, legacy_prices = _legacy_sync_patch(settings)
    if "auto_sync_enabled" in saved:
        cfg["auto_sync_enabled"] = bool(saved.get("auto_sync_enabled"))
    elif legacy_auto is not None:
        cfg["auto_sync_enabled"] = legacy_auto

    for meta in SYNC_DOMAINS:
        entry = cfg["domains"][meta.key]
        saved_entry = saved_domains.get(meta.key) if isinstance(saved_domains, dict) else None
        raw_entry = saved_entry
        d_saved = raw_entry if isinstance(raw_entry, dict) else {}

        if "enabled" in d_saved:
            entry["enabled"] = bool(d_saved.get("enabled"))
        elif meta.key == "prices" and "enabled" in legacy_prices:
            entry["enabled"] = bool(legacy_prices["enabled"])

        if "ttl_seconds" in d_saved:
            entry["ttl_seconds"] = _clamp_ttl(d_saved.get("ttl_seconds"), meta.ttl_seconds)
        elif meta.key == "prices" and "ttl_seconds" in legacy_prices:
            entry["ttl_seconds"] = _clamp_ttl(legacy_prices["ttl_seconds"], meta.ttl_seconds)

        raw_opts = d_saved.get("options") if "options" in d_saved else None
        if raw_opts is None and meta.key == "prices" and "options" in legacy_prices:
            raw_opts = legacy_prices["options"]
        entry["options"] = _sanitize_domain_options(meta.key, raw_opts if raw_opts is not None else entry["options"])

    return cfg


def _persist_sync_config(cfg: dict[str, Any]) -> dict[str, Any]:
    prices_cfg = cfg["domains"]["prices"]
    prices_regions = list(prices_cfg["options"].get("regions") or ["Jita"])
    prices_ttl = int(prices_cfg["ttl_seconds"])
    user_settings.save_settings(
        {
            "sync_config": cfg,
            "auto_update_enabled": bool(cfg["auto_sync_enabled"] and prices_cfg["enabled"]),
            "update_regions": prices_regions,
            "update_interval": max(5, round(prices_ttl / 60)),
        }
    )
    return cfg


def save_sync_config(patch: dict[str, Any]) -> dict[str, Any]:
    """校验并合并保存同步策略配置，同时回写旧版价格更新兼容字段。"""
    cfg = get_sync_config()
    src = patch if isinstance(patch, dict) else {}
    if "auto_sync_enabled" in src:
        cfg["auto_sync_enabled"] = bool(src.get("auto_sync_enabled"))

    patch_domains_raw = src.get("domains")
    patch_domains: dict[str, Any] = patch_domains_raw if isinstance(patch_domains_raw, dict) else {}
    for key, raw_entry in patch_domains.items():
        if key not in _DOMAIN_MAP or not isinstance(raw_entry, dict):
            continue
        meta = _DOMAIN_MAP[key]
        entry = cfg["domains"][key]
        if "enabled" in raw_entry:
            entry["enabled"] = bool(raw_entry.get("enabled"))
        if "ttl_seconds" in raw_entry:
            entry["ttl_seconds"] = _clamp_ttl(raw_entry.get("ttl_seconds"), meta.ttl_seconds)
        if "options" in raw_entry:
            merged_opts = dict(entry.get("options") or {})
            if isinstance(raw_entry.get("options"), dict):
                merged_opts.update(raw_entry["options"])
            entry["options"] = _sanitize_domain_options(key, merged_opts)

    return _persist_sync_config(cfg)


def reset_sync_config() -> dict[str, Any]:
    """将同步策略配置重置为默认值并持久化返回。"""
    return _persist_sync_config(default_sync_config())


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
        if _table_exists(conn, "public_contracts"):
            row = conn.execute("SELECT MAX(fetch_time) FROM public_contracts").fetchone()
            if row and row[0]:
                out["contracts"] = _parse_ts(row[0])
    except Exception:
        log.debug("探测 public_contracts 更新时间失败", exc_info=True)
    try:
        if _table_exists(conn, "system_kills_cache"):
            cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(system_kills_cache)").fetchall()}
            time_col = "updated_at" if "updated_at" in cols else ("fetched_at" if "fetched_at" in cols else "")
            if time_col:
                row = conn.execute(f"SELECT MAX({time_col}) FROM system_kills_cache").fetchone()
                if row and row[0]:
                    out["system_kills"] = _parse_ts(row[0])
    except Exception:
        log.debug("探测 system_kills_cache 更新时间失败", exc_info=True)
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
            return datetime.strptime(s[: len(fmt) + 2].rstrip("Z"), fmt).replace(tzinfo=UTC).timestamp()
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.timestamp()
    except Exception:
        log.debug("解析时间戳失败 val=%r", val, exc_info=True)
        return 0.0


def get_sync_status(_db=None) -> list[dict[str, Any]]:
    """返回所有同步领域的新鲜度状态与策略配置（用于数据同步中心 UI 展示与调度）。"""
    now_ts = time.time()
    cfg = get_sync_config()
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
        d_cfg = cfg["domains"].get(meta.key, {})
        ttl_seconds = int(d_cfg.get("ttl_seconds", meta.ttl_seconds))
        auto_enabled = bool(d_cfg.get("enabled", meta.default_enabled))
        options = copy.deepcopy(d_cfg.get("options") or {})

        m_ts, m_status, m_summary = meta_rows.get(meta.key, (0.0, "", ""))
        p_ts = probed.get(meta.key, 0.0)
        eff_ts = max(m_ts, p_ts)
        is_fresh = eff_ts > 0 and m_status not in ("skipped", "error", "partial") and (now_ts - eff_ts) < ttl_seconds
        next_due = max(0, int(ttl_seconds - (now_ts - eff_ts))) if is_fresh else 0
        result.append(
            {
                "key": meta.key,
                "label": meta.label,
                "source": meta.source,
                "description": meta.description,
                "ttlSeconds": ttl_seconds,
                "autoEnabled": auto_enabled,
                "nextDueSeconds": next_due,
                "options": options,
                "lastSyncTs": eff_ts,
                "ageText": _format_age(eff_ts, now_ts),
                "isFresh": is_fresh,
                "stale": not is_fresh,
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


def _sync_contracts_via_esi(
    *,
    emit: Callable[[str], None],
    should_stop: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """通过 ESI 公开合同列表 + 优先补齐交换/拍卖物品明细。"""
    from services.importers import getcontracts

    def _stopped() -> bool:
        return bool(should_stop and should_stop())

    region_ids = [rid for _, rid in getcontracts.TRADE_REGIONS]

    def _list_cb(done: int, msg: str) -> None:
        if msg:
            emit(f"合同列表 ({done}/{len(region_ids)}): {msg}")

    counts = getcontracts.run_contract_update(region_ids, progress_cb=_list_cb)
    fetched_total = int(sum(counts.values()))
    if _stopped():
        return {"status": "cancelled", "summary": f"已取消（已拉取列表 {fetched_total} 条）"}

    ids_seen: set[int] = set()
    ids: list[int] = []
    for rid in region_ids:
        for ft in ("item_exchange", "auction"):
            for cid in getcontracts.list_contracts_needing_items_prioritized(rid, ft, limit=_CONTRACT_ESI_FILL_LIMIT):
                if cid not in ids_seen:
                    ids_seen.add(cid)
                    ids.append(cid)

    written_total = 0
    if ids:
        chunk_size = 30
        for start in range(0, len(ids), chunk_size):
            if _stopped():
                return {
                    "status": "cancelled",
                    "summary": f"已取消（列表 {fetched_total} 条，已补齐物品 {written_total} 行）",
                }
            batch = ids[start : start + chunk_size]

            def _fill_cb(done_sub: int, _tot_sub: int, base: int = start) -> None:
                done = min(len(ids), base + done_sub)
                emit(f"补齐合同物品明细：{done}/{len(ids)}")

            written_total += int(getcontracts.run_items_fill(batch, progress_cb=_fill_cb, should_stop=_stopped))

    return {
        "status": "ok",
        "summary": f"ESI 已同步 {fetched_total} 条合同 / 补齐 {written_total} 行物品",
    }


def _invalidate_contract_route_cache() -> None:
    try:
        from api.routes.contract_trade.contracts import _invalidate_contract_cache

        _invalidate_contract_cache()
    except Exception:
        log.debug("清理合同路由缓存失败", exc_info=True)


def run_data_sync(
    domains: list[str] | tuple[str, ...] | None = None,
    *,
    force: bool = False,
    only_enabled: bool = False,
    region_id: int = 10000002,
    progress_cb: Callable[[str], None] | None = None,
    price_trigger: Callable[[], Any] | None = None,
    should_stop: Callable[[], bool] | None = None,
    _db=None,
) -> dict[str, Any]:
    """统一执行指定领域的数据同步。

    - `domains=None` 时遍历全部 7 个领域（若 `only_enabled=True`，仅遍历已启用自动同步的域）；
    - `force=False`（智能增量模式）自动跳过仍在 TTL 内的新鲜领域；
    - `should_stop` 返回 True 时停止后续领域同步；
    - 完成后统一递增缓存版本号并清空 `services.market.market_chain_service` 进程级只读缓存。
    """
    cfg = get_sync_config()
    if domains is None:
        selected = [
            m.key
            for m in SYNC_DOMAINS
            if not only_enabled or bool(cfg["domains"].get(m.key, {}).get("enabled", m.default_enabled))
        ]
    else:
        selected = [str(d) for d in domains if str(d) in _DOMAIN_MAP]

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
        d_cfg = cfg["domains"].get(key, {})
        d_opts = d_cfg.get("options") if isinstance(d_cfg.get("options"), dict) else {}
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
                    from services.importers import getprices

                    raw_regions = d_opts.get("regions")
                    target_regions = (
                        [str(r) for r in raw_regions if str(r) in TRADE_HUBS]
                        if isinstance(raw_regions, list)
                        else ["Jita"]
                    )
                    res_price = getprices.run_price_update(
                        regions=target_regions or ["Jita"],
                        progress_cb=_pct_cb if callable(progress_cb) else None,
                        should_stop=should_stop,
                    )
                    if isinstance(res_price, dict) and res_price.get("cancelled"):
                        outcomes[key] = {"status": "cancelled", "summary": "实时市场价格同步已取消"}
                    else:
                        failed_r = (res_price.get("failed_regions") or []) if isinstance(res_price, dict) else []
                        p_st = "partial" if failed_r else "ok"
                        summary = (
                            f"实时市场价格部分失败（失败星域 {len(failed_r)}）"
                            if failed_r
                            else f"实时市场价格已更新（{', '.join(target_regions or ['Jita'])}）"
                        )
                        _record_sync_meta(key, p_st, summary, _db=_db)
                        outcomes[key], any_updated = {"status": p_st, "summary": summary}, True

            elif key == "contracts":
                source_pref = str(d_opts.get("source") or "everef").strip().lower()
                if source_pref == "everef":
                    try:
                        from services.importers.everef_contracts import sync_everef_contracts

                        def _everef_cb(_done: int, _total: int, msg: str) -> None:
                            if msg:
                                _emit(str(msg))

                        res = sync_everef_contracts(
                            force=force,
                            progress_cb=_everef_cb if callable(progress_cb) else None,
                            should_stop=should_stop,
                        )
                        if res.get("ok"):
                            cnt = int(res.get("contracts_count") or 0)
                            items_n = int(res.get("items_count") or 0)
                            if res.get("skipped"):
                                summary = "EVE Ref 合同快照无更新（已跳过）"
                            else:
                                summary = f"EVE Ref 已同步 {cnt} 条合同 / {items_n} 行物品"
                            _invalidate_contract_route_cache()
                            _record_sync_meta(key, "ok", summary, _db=_db)
                            outcomes[key] = {"status": "ok", "summary": summary}
                            any_updated = True
                        elif _stopped():
                            summary = "公开合同同步已取消"
                            outcomes[key] = {"status": "cancelled", "summary": summary}
                        else:
                            raise RuntimeError("EVE Ref 返回未成功状态")
                    except Exception as exc:
                        log.warning("EVE Ref 合同同步失败，自动回退 ESI: %s", exc, exc_info=True)
                        _emit("EVE Ref 合同快照不可用，正在自动回退 ESI…")
                        esi_res = _sync_contracts_via_esi(emit=_emit, should_stop=should_stop)
                        summary = f"已回退 {esi_res['summary']}"
                        if esi_res["status"] == "ok":
                            _invalidate_contract_route_cache()
                            _record_sync_meta(key, "ok", summary, _db=_db)
                            outcomes[key] = {"status": "ok", "summary": summary}
                            any_updated = True
                        else:
                            outcomes[key] = {"status": esi_res["status"], "summary": summary}
                else:
                    esi_res = _sync_contracts_via_esi(emit=_emit, should_stop=should_stop)
                    if esi_res["status"] == "ok":
                        _invalidate_contract_route_cache()
                        _record_sync_meta(key, "ok", esi_res["summary"], _db=_db)
                        outcomes[key] = {"status": "ok", "summary": esi_res["summary"]}
                        any_updated = True
                    else:
                        outcomes[key] = esi_res

            elif key == "system_kills":
                from services.market.system_kills_service import refresh_system_kills

                res = _run_coro(refresh_system_kills(force=force))
                cnt = len(res) if isinstance(res, dict) else 0
                summary = f"已更新 {cnt} 个星系击杀热度"
                _record_sync_meta(key, "ok", summary, _db=_db)
                outcomes[key] = {"status": "ok", "summary": summary}
                any_updated = True

            elif key == "character_esi":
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
                    from services.esi import esi_oauth_service

                    def _char_cb(_done: int, _total: int, msg: str) -> None:
                        if msg:
                            _emit(str(msg))

                    res = esi_oauth_service.sync_all_characters_wallet_and_orders(
                        progress_cb=_char_cb if callable(progress_cb) else None,
                        should_stop=should_stop,
                    )
                    if isinstance(res, dict) and res.get("cancelled"):
                        outcomes[key] = {"status": "cancelled", "summary": "角色钱包与挂单同步已取消"}
                    else:
                        chars_n = int(res.get("chars") or char_count) if isinstance(res, dict) else char_count
                        orders_n = int(res.get("orders_count") or 0) if isinstance(res, dict) else 0
                        char_errs = list(res.get("errors") or []) if isinstance(res, dict) else []
                        if char_errs:
                            summary = f"部分成功：{chars_n} 个角色 / {orders_n} 条挂单（{len(char_errs)} 项错误）"
                            _record_sync_meta(key, "partial", summary, _db=_db)
                            outcomes[key] = {"status": "partial", "summary": summary, "errors": char_errs}
                        else:
                            summary = f"已同步 {chars_n} 个角色 / {orders_n} 条挂单"
                            _record_sync_meta(key, "ok", summary, _db=_db)
                            outcomes[key] = {"status": "ok", "summary": summary}
                            any_updated = True

            elif key == "history":
                from services.importers.everef_history import DEFAULT_TRADE_HUB_REGION_IDS, sync_everef_history

                raw_days = d_opts.get("days", 30)
                days = int(raw_days) if int(raw_days) in _VALID_HISTORY_DAYS else 30
                res = sync_everef_history(region_ids=list(DEFAULT_TRADE_HUB_REGION_IDS), days=days)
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
                if isinstance(res, dict) and res.get("ok") is False:
                    lp_st, summary = (
                        "error",
                        str(res.get("error") or f"LP 商店同步失败（失败军团 {int(res.get('failed_corps') or 0)}）"),
                    )
                elif isinstance(res, dict):
                    cnt = int(res.get("offers_count") or res.get("total_offers") or 0)
                    corps = int(res.get("synced_corps") or res.get("corps_synced") or res.get("corps_count") or 0)
                    lp_st, summary = (
                        ("partial" if int(res.get("failed_corps") or 0) > 0 else "ok"),
                        f"已同步 {corps} 家军团 / {cnt} 条 LP 兑换",
                    )
                else:
                    lp_st, summary = "ok", "LP 商店目录已更新"
                _record_sync_meta(key, lp_st, summary, _db=_db)
                outcomes[key], any_updated = {"status": lp_st, "summary": summary}, any_updated or lp_st != "error"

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
