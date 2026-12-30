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
from types import SimpleNamespace
from typing import Any

from core.cache_generation import (
    bump_cache_generation as _bump_core_gen,
)
from core.cache_generation import (
    get_cache_generation as _get_core_gen,
)
from services.esi.data_sync_config import (
    _clamp_ttl,
    _legacy_sync_patch,
    _sanitize_domain_options,
)
from services.esi.data_sync_runner import (
    _CONTRACT_ESI_FILL_LIMIT,
    _invalidate_contract_route_cache,
    _sync_contracts_via_esi,
)
from services.esi.data_sync_runner import (
    run_data_sync as _run_data_sync_impl,
)
from services.infra import user_settings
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
    """返回当前进程内市场数据缓存版本号（委托 core.cache_generation）。"""
    return _get_core_gen()


def bump_cache_generation(*, _emit: bool = True) -> int:
    """递增并返回进程内市场数据缓存版本号，默认自动触发同步事件广播与空闲内存回收。"""
    gen = _bump_core_gen()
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
    "_CONTRACT_ESI_FILL_LIMIT",
    "_emit_sync_event",
    "_invalidate_contract_route_cache",
    "_sync_contracts_via_esi",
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
        d_saved = saved_entry if isinstance(saved_entry, dict) else {}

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
    """统一执行指定领域的数据同步（显式注入当前模块依赖给 data_sync_runner）。"""
    deps = SimpleNamespace(
        SYNC_DOMAINS=SYNC_DOMAINS,
        _DOMAIN_MAP=_DOMAIN_MAP,
        get_sync_config=get_sync_config,
        get_sync_status=get_sync_status,
        _record_sync_meta=_record_sync_meta,
        _run_coro=_run_coro,
        _table_exists=_table_exists,
        get_db=get_db,
        bump_cache_generation=bump_cache_generation,
        get_cache_generation=get_cache_generation,
        _emit_sync_event=_emit_sync_event,
    )
    return _run_data_sync_impl(
        domains,
        force=force,
        only_enabled=only_enabled,
        region_id=region_id,
        progress_cb=progress_cb,
        price_trigger=price_trigger,
        should_stop=should_stop,
        _db=_db,
        deps=deps,
    )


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
