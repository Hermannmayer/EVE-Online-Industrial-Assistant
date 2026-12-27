"""公共合同检索、后台任务与批量关注 API。"""

from __future__ import annotations

import sqlite3
import threading
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from api.jobs import CancelToken, JobRecord, ProgressReporter, get_job_manager
from core.constants import TRADE_HUB_IDS
from core.logger import log
from domain import contract_analysis as ca
from services.esi import character_trade_profile, data_sync_service, esi_oauth_service
from services.importers import getcontracts
from services.infra import name_resolver
from services.infra.database_manager import get_db
from services.infra.event_bus import EVENT_WATCHLIST_CHANGED, get_event_bus
from services.market import contract_service, trade_math, watchlist_manager

from .._i18n_text import is_english
from .._i18n_text import text as t
from ._events import publish_event
from .contract_queries import (
    _abyssal_type_ids,
    _attach_icon_fields,
    _blueprint_type_ids,
    _build_contract_where,
    _count_contracts_sql,
    _enrich_arbitrage_fields,
    _enrich_contract_rows_multi_region,
    _history_stats_for,
    _latest_bids_for,
    _query_contract_rows_sql,
    _recipes_for,
    get_item_taxonomy_cache,
)
from .schemas import _icon_url, _resolve_hub_region_id, _table_exists, _validate_side

router = APIRouter()


_VALID_JUMP_MODES = frozenset(contract_service.JUMP_MODES)


_CONTRACT_TYPE_ALIASES = {
    "auction": "auction",
    "exchange": "item_exchange",
    "item_exchange": "item_exchange",
    "courier": "courier",
}


def _normalize_contract_type(contract_type: str) -> str:
    key = contract_type.strip().lower()
    if key in _CONTRACT_TYPE_ALIASES:
        return _CONTRACT_TYPE_ALIASES[key]
    raise HTTPException(
        status_code=400,
        detail=t(f"不支持的合同类型: {contract_type}", f"Unsupported contract type: {contract_type}"),
    )


def _region_label(region_id: int | None) -> str:
    """星域标签：未指定 → 全部星域；en-US 用英文星域名，查不到保留中文名。"""
    if region_id is None:
        return t("全部星域", "All regions")
    name = contract_service.region_name(region_id)
    if not is_english():
        return name
    try:
        row = get_db().query_one("ref", "SELECT region_name FROM region WHERE region_id = ?", (region_id,))
    except sqlite3.OperationalError:
        row = None
    if row is not None and row["region_name"]:
        return str(row["region_name"])
    return name


class _ContractTaskTracker:
    """跟踪合同抓取与物品补齐任务，保证对 market.db 的写任务互斥且可取消。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._active_job_id: str | None = None
        self._active_token: CancelToken | None = None
        self._state: dict[str, Any] = {
            "busy": False,
            "task_id": "",
            "kind": "idle",
            "status": "idle",
            "region_id": None,
            "contract_type": "",
            "current": 0,
            "total": 0,
            "message": "",
            "error": "",
            "written": 0,
            "fetched_count": 0,
            "started_at": None,
            "finished_at": None,
            "cancelled": False,
        }

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._state)

    def _update(self, **kwargs: Any) -> dict[str, Any]:
        with self._lock:
            self._state.update(kwargs)
            snap = dict(self._state)
        publish_event("contracts_task_progress", snap)
        return snap

    def start(
        self,
        *,
        kind: str,
        title: str,
        region_id: int | None,
        contract_type: str,
        fn: Any,
    ) -> dict[str, Any]:
        with self._lock:
            if self._state.get("busy"):
                raise HTTPException(
                    status_code=409,
                    detail=t(
                        "已有合同后台任务正在运行，请先等待完成或取消",
                        "A contract background task is already running; wait for it to finish or cancel it first",
                    ),
                )
            started = time.time()
            self._state = {
                "busy": True,
                "task_id": "",
                "kind": kind,
                "status": "running",
                "region_id": region_id,
                "contract_type": contract_type,
                "current": 0,
                "total": 0,
                "message": title,
                "error": "",
                "written": 0,
                "fetched_count": 0,
                "started_at": started,
                "finished_at": None,
                "cancelled": False,
            }

        def _wrapped(token: CancelToken, report: ProgressReporter) -> Any:
            with self._lock:
                self._active_token = token
            try:
                res = fn(token, report, self._update)
                with self._lock:
                    cancelled = token.cancelled
                    self._state.update(
                        {
                            "busy": False,
                            "status": "cancelled" if cancelled else "completed",
                            "cancelled": cancelled,
                            "finished_at": time.time(),
                        }
                    )
                    if isinstance(res, dict):
                        self._state.update(res)
                    snap = dict(self._state)
                    self._active_job_id = None
                    self._active_token = None
                publish_event("contracts_task_progress", snap)
                publish_event("contracts_updated", {"kind": kind, "region_id": region_id, "status": snap["status"]})
                return res
            except Exception as exc:
                log.warning("合同后台任务失败: kind=%s error=%s", kind, exc, exc_info=True)
                with self._lock:
                    cancelled = token.cancelled
                    self._state.update(
                        {
                            "busy": False,
                            "status": "cancelled" if cancelled else "failed",
                            "error": str(exc),
                            "message": (
                                t(f"任务失败: {exc}", f"Task failed: {exc}")
                                if not cancelled
                                else t("任务已取消", "Task cancelled")
                            ),
                            "cancelled": cancelled,
                            "finished_at": time.time(),
                        }
                    )
                    snap = dict(self._state)
                    self._active_job_id = None
                    self._active_token = None
                publish_event("contracts_task_progress", snap)
                return {"error": str(exc)}

        try:
            rec: JobRecord = get_job_manager().submit(f"contracts_{kind}", title, _wrapped)
        except Exception as exc:
            with self._lock:
                self._state.update(
                    {
                        "busy": False,
                        "status": "failed",
                        "error": str(exc),
                        "message": t(f"提交任务失败: {exc}", f"Failed to submit task: {exc}"),
                        "finished_at": time.time(),
                    }
                )
            log.warning("提交合同后台任务失败: kind=%s", kind, exc_info=True)
            raise HTTPException(
                status_code=500,
                detail=t(f"提交任务失败: {exc}", f"Failed to submit task: {exc}"),
            ) from exc

        with self._lock:
            self._active_job_id = rec.id
            self._state["task_id"] = rec.id
            snap = dict(self._state)
        publish_event("contracts_task_progress", snap)
        return snap

    def cancel(self) -> tuple[bool, str, dict[str, Any]]:
        with self._lock:
            if not self._state.get("busy"):
                return False, t("当前没有运行中的合同任务", "No running contract task"), dict(self._state)
            token = self._active_token
            job_id = self._active_job_id
            self._state["cancelled"] = True
            self._state["message"] = t("正在取消合同任务...", "Cancelling contract task...")
            snap = dict(self._state)
        if token is not None:
            token.cancel()
        if job_id:
            get_job_manager().cancel(job_id)
        publish_event("contracts_task_progress", snap)
        return True, t("已发送取消请求", "Cancellation request sent"), snap


_task_tracker = _ContractTaskTracker()

_LIST_CACHE_TTL_S = 120.0
_LIST_CACHE_MAX = 64
_LIST_CACHE_LOCK = threading.RLock()
_LIST_CACHE: dict[tuple[Any, ...], tuple[float, dict[str, Any]]] = {}
_LIST_CACHE_GEN = 0

_BIDS_CACHE_TTL_S = 30.0
_BIDS_CACHE_MAX = 256
_BIDS_CACHE_LOCK = threading.RLock()
_BIDS_CACHE: dict[int, tuple[float, dict[str, Any]]] = {}


def _put_bounded_cache(cache: dict[Any, tuple[float, Any]], key: Any, val: Any, max_size: int) -> None:
    if len(cache) >= max_size:
        oldest_key = min(cache.items(), key=lambda kv: kv[1][0])[0]
        cache.pop(oldest_key, None)
    cache[key] = (time.monotonic(), val)


def _invalidate_contract_cache() -> None:
    """清理合同列表内存缓存并递增代际计数。"""
    global _LIST_CACHE_GEN
    with _LIST_CACHE_LOCK:
        _LIST_CACHE.clear()
        _LIST_CACHE_GEN += 1


def _items_fill_progress(
    region_id: int | None,
    contract_type: str,
    region_ids: list[int] | None = None,
) -> tuple[int, int]:
    """统计指定星域（或星域集合）与合同类型下已补齐物品的合同数与总合同数。"""
    if contract_type not in ("item_exchange", "auction") or not _table_exists("mkt", "public_contracts"):
        return 0, 0
    where = ["type = ?"]
    params: list[Any] = [contract_type]
    clean_rids = sorted({int(r) for r in (region_ids or []) if r is not None and int(r) > 0})
    if len(clean_rids) > 1:
        ph = ",".join("?" for _ in clean_rids)
        where.append(f"region_id IN ({ph})")
        params.extend(clean_rids)
    elif len(clean_rids) == 1:
        where.append("region_id = ?")
        params.append(clean_rids[0])
    elif region_id is not None and region_id > 0:
        where.append("region_id = ?")
        params.append(int(region_id))
    clause = " AND ".join(where)
    row = get_db().query_one(
        "mkt",
        f"SELECT SUM(CASE WHEN items_fetched_at IS NOT NULL THEN 1 ELSE 0 END), COUNT(*) "
        f"FROM public_contracts WHERE {clause}",
        tuple(params),
    )
    if not row:
        return 0, 0
    return int(row[0] or 0), int(row[1] or 0)


def _resolve_tax_profile(region_id: int | None, char_name: str) -> dict[str, Any]:
    """解析角色真实交易税率与中介费率（直接读取 char_config.json）；未绑定时返回 7.5% / 3.0%。"""
    rid = int(region_id) if region_id is not None and region_id > 0 else contract_service.FALLBACK_REGION_ID
    name = char_name.strip()
    if not name:
        return {
            "char_name": "",
            "sales_tax_rate": 0.075,
            "broker_fee_rate": 0.03,
            "source": "default",
        }
    try:
        cfg_name, cfg_entry = character_trade_profile._resolve_char_config_entry(char_name=name)
        if not cfg_entry:
            return {
                "char_name": name,
                "sales_tax_rate": 0.075,
                "broker_fee_rate": 0.03,
                "source": "default",
            }
        acc, br, _abr = character_trade_profile._skills_from_char_config(cfg_entry)
        fac, corp, has_st = character_trade_profile._standings_from_char_config(cfg_entry, rid)
        return {
            "char_name": cfg_name or name,
            "sales_tax_rate": trade_math.sales_tax_rate(acc),
            "broker_fee_rate": trade_math.npc_broker_rate(br, fac, corp),
            "standings_source": "char_config" if has_st else "default",
            "source": "char_config",
        }
    except Exception:
        log.warning("读取角色交易税率失败: char=%s", name, exc_info=True)
        return {
            "char_name": name,
            "sales_tax_rate": 0.075,
            "broker_fee_rate": 0.03,
            "source": "default",
        }


def _sort_contract_rows(rows: list[dict[str, Any]], sort_by: str, sort_dir: str) -> list[dict[str, Any]]:
    """对合同行按指定字段安全排序，None 值始终排在末尾。"""
    key = sort_by.strip().lower()
    reverse = sort_dir.strip().lower() != "asc"
    field_map = {
        "instant_profit": "instant_profit",
        "retail_profit": "retail_profit",
        "mfg_profit": "mfg_profit",
        "bp_verdict_profit_retail": "bp_verdict_profit_retail",
        "bp_verdict_profit_instant": "bp_verdict_profit_instant",
        "instant_roi_pct": "instant_roi_pct",
        "retail_roi_pct": "retail_roi_pct",
        "effective_cost": "effective_cost",
        "price_diff": "price_diff",
        "diff_pct": "diff_pct",
        "remaining_seconds": "remaining_seconds",
        "bpc_mfg_value": "bpc_mfg_value",
        "bpo_market_value": "bpo_market_value",
        "market_value": "market_value",
        "entry_cost": "entry_cost",
        "buyout": "buyout",
        "current_bid": "current_bid",
    }
    col = field_map.get(key)
    if not col:
        return rows
    valid: list[tuple[float, dict[str, Any]]] = []
    missing: list[dict[str, Any]] = []
    for r in rows:
        v = r.get(col)
        if v is None or v == "":
            missing.append(r)
            continue
        try:
            valid.append((float(v), r))
        except (TypeError, ValueError):
            missing.append(r)
    valid.sort(key=lambda pair: pair[0], reverse=reverse)
    return [pair[1] for pair in valid] + missing


@router.post("/contracts/smart-sync")
def start_contracts_smart_sync(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """一键智能同步：优先走 EVE Ref 全服快照（支持 `force`），失败或指定 `esi` 时回退 ESI 并同时补齐交换与拍卖。"""
    body = payload or {}
    raw_ids = body.get("region_ids")
    target_region_ids: list[int] = []
    if isinstance(raw_ids, list):
        target_region_ids = sorted({int(r) for r in raw_ids if r is not None and int(r) > 0})
    raw_rid = body.get("region_id")
    if not target_region_ids:
        rid_single = int(raw_rid) if raw_rid is not None and int(raw_rid) > 0 else int(TRADE_HUB_IDS["Jita"])
        target_region_ids = [rid_single]
    region_id = target_region_ids[0]
    contract_type = _normalize_contract_type(str(body.get("contract_type") or "item_exchange"))
    max_fill = max(1, min(int(body.get("max_fill") or 600), 5000))
    source = str(body.get("source") or "auto").strip().lower()
    if source not in ("auto", "everef", "esi"):
        source = "auto"
    force = bool(body.get("force", False))

    def _run(token: CancelToken, report: ProgressReporter, update_state: Any) -> dict[str, Any]:
        stopped = lambda: token.cancelled  # noqa: E731
        everef_err: Exception | None = None

        if source in ("auto", "everef"):
            try:
                from services.importers import everef_contracts  # type: ignore[attr-defined]

                sync_fn = getattr(everef_contracts, "sync_everef_contracts", None)
                if sync_fn is None:
                    raise ImportError("everef_contracts.sync_everef_contracts unavailable")
                msg_ev = t(
                    "正在通过 EVE Ref 同步全服公开合同快照...",
                    "Syncing full-universe public contracts via EVE Ref...",
                )
                update_state(current=0, total=1, message=msg_ev)
                report(0, 1, msg_ev)
                ev_res = sync_fn(force=force, should_stop=stopped)
                _invalidate_contract_cache()
                skipped = bool(ev_res.get("skipped")) if isinstance(ev_res, dict) else False
                fetched_cnt = (
                    int(ev_res.get("contracts_count") or ev_res.get("contracts") or ev_res.get("fetched_count") or 0)
                    if isinstance(ev_res, dict)
                    else 0
                )
                written_cnt = (
                    int(ev_res.get("items_count") or ev_res.get("items") or ev_res.get("written") or 0)
                    if isinstance(ev_res, dict)
                    else 0
                )
                msg_done = (
                    t(
                        "EVE Ref 快照未更新，已秒级跳过（如需强制重下请勾选强制同步）",
                        "EVE Ref snapshot unchanged; skipped (use force to redownload)",
                    )
                    if skipped
                    else t(
                        f"EVE Ref 全服同步完成：合同 {fetched_cnt:,} 条，物品 {written_cnt:,} 行",
                        f"EVE Ref sync complete: {fetched_cnt:,} contracts, {written_cnt:,} items",
                    )
                )
                data_sync_service._record_sync_meta("contracts", "ok", msg_done)
                publish_event("contracts_updated", {"kind": "smart_sync_everef", "region_id": region_id})
                return {
                    "source": "everef",
                    "skipped": skipped,
                    "fetched_count": fetched_cnt,
                    "written": written_cnt,
                    "current": 1,
                    "total": 1,
                    "message": msg_done,
                }
            except Exception as exc:  # 捕获未安装或网络故障，auto 模式下回退 ESI
                everef_err = exc
                if source == "everef":
                    raise
                log.warning("EVE Ref 合同同步失败，自动回退 ESI: %s", exc, exc_info=True)

        fallback_prefix = (
            t("EVE Ref 暂不可用，已自动回退 ESI；", "EVE Ref unavailable, falling back to ESI; ")
            if everef_err is not None
            else ""
        )
        msg_list = fallback_prefix + t(
            f"阶段 1/2：正在拉取 {len(target_region_ids)} 个星域公开合同列表...",
            f"Phase 1/2: fetching public contract lists for {len(target_region_ids)} region(s)...",
        )
        update_state(current=0, total=2, message=msg_list)
        report(0, 2, msg_list)
        counts = getcontracts.run_contract_update(target_region_ids)
        fetched_total = int(sum(counts.values()))
        _invalidate_contract_cache()
        publish_event("contracts_updated", {"kind": "smart_sync_list", "region_id": region_id})

        if token.cancelled:
            return {
                "source": "esi",
                "fetched_count": fetched_total,
                "written": 0,
                "message": t(
                    f"已取消（已落库 {fetched_total:,} 条列表）", f"Cancelled ({fetched_total:,} contracts stored)"
                ),
            }

        ids_seen: set[int] = set()
        ids: list[int] = []
        fill_types = ("item_exchange", "auction")
        for rid in target_region_ids:
            for ft in fill_types:
                for cid in getcontracts.list_contracts_needing_items_prioritized(rid, ft, limit=max_fill):
                    if cid not in ids_seen:
                        ids_seen.add(cid)
                        ids.append(cid)

        if not ids:
            summary_empty = fallback_prefix + t(
                f"已同步 {fetched_total:,} 条列表，交换/拍卖物品已全部补齐",
                f"Synced {fetched_total:,} contracts; exchange & auction items already filled",
            )
            data_sync_service._record_sync_meta("contracts", "ok", summary_empty)
            return {
                "source": "esi",
                "fetched_count": fetched_total,
                "written": 0,
                "current": 1,
                "total": 1,
                "message": summary_empty,
            }

        total_ids = len(ids)
        written_total = 0
        chunk_size = 30
        update_state(
            current=0,
            total=total_ids,
            fetched_count=fetched_total,
            message=fallback_prefix
            + t(
                f"阶段 2/2：优先流式补齐 {total_ids:,} 份交换/拍卖合同物品...",
                f"Phase 2/2: streaming items for {total_ids:,} exchange/auction contracts...",
            ),
        )
        for start in range(0, total_ids, chunk_size):
            if stopped():
                break
            batch = ids[start : start + chunk_size]

            def _on_sub(done_sub: int, _tot_sub: int, base: int = start) -> None:
                done = min(total_ids, base + done_sub)
                msg = fallback_prefix + t(
                    f"阶段 2/2：流式补齐中 {done:,}/{total_ids:,}（列表 {fetched_total:,}）",
                    f"Phase 2/2: filling {done:,}/{total_ids:,} (list {fetched_total:,})",
                )
                update_state(current=done, total=total_ids, message=msg)
                report(done, total_ids, msg)

            written_total += int(getcontracts.run_items_fill(batch, progress_cb=_on_sub, should_stop=stopped))
            _invalidate_contract_cache()
            publish_event("contracts_updated", {"kind": "smart_sync_batch", "region_id": region_id})

        final_msg = fallback_prefix + (
            t(
                f"已取消（列表 {fetched_total:,} 条，已写入物品 {written_total:,} 行）",
                f"Cancelled ({fetched_total:,} list, {written_total:,} items written)",
            )
            if token.cancelled
            else t(
                f"智能同步完成：列表 {fetched_total:,} 条，优先补齐写入 {written_total:,} 行物品",
                f"Smart sync complete: {fetched_total:,} contracts, {written_total:,} items filled",
            )
        )
        if not token.cancelled:
            data_sync_service._record_sync_meta("contracts", "ok", final_msg)
        return {
            "source": "esi",
            "fetched_count": fetched_total,
            "written": written_total,
            "total": total_ids,
            "message": final_msg,
        }

    state = _task_tracker.start(
        kind="smart_sync",
        title=t(
            f"一键智能同步星域 {region_id} ({source})",
            f"Smart sync region {region_id} ({source})",
        ),
        region_id=region_id,
        contract_type=contract_type,
        fn=_run,
    )
    return {"ok": True, **state}


def _resolve_token_char_id_by_name(char_name: str) -> int | None:
    """按显示名或角色配置映射解析 ESI character_id。"""
    name = char_name.strip()
    if not name:
        return None
    tokens = esi_oauth_service.list_token_rows()
    hit = next((r for r in tokens if str(r.get("character_name") or "").strip() == name), None)
    if hit and hit.get("character_id"):
        return int(hit["character_id"])
    try:
        _cfg_name, cfg_entry = character_trade_profile._resolve_char_config_entry(char_name=name)
        if cfg_entry:
            esi_cid = int(cfg_entry.get("esi_character_id") or 0)
            if esi_cid > 0:
                return esi_cid
            esi_ename = str(cfg_entry.get("esi_name") or "").strip()
            if esi_ename:
                hit2 = next((r for r in tokens if str(r.get("character_name") or "").strip() == esi_ename), None)
                if hit2 and hit2.get("character_id"):
                    return int(hit2["character_id"])
    except Exception:
        log.debug("通过 char_name 解析角色 ID 失败: %s", name, exc_info=True)
    return None


@router.get("/contracts/personal")
def get_personal_contracts(
    character_id: int | None = Query(default=None),
    char_name: str | None = Query(default=None),
) -> dict[str, Any]:
    """拉取角色个人合同列表并补齐地点名称、剩余时间、金额摘要与收发方向字段。"""
    from datetime import UTC, datetime

    target_cid = character_id
    if target_cid is None and char_name:
        target_cid = _resolve_token_char_id_by_name(char_name)

    res = esi_oauth_service.fetch_character_contracts(target_cid)
    if not res.get("ok"):
        return {
            "ok": False,
            "items": [],
            "character_id": res.get("character_id") or target_cid,
            "error": str(res.get("error") or "拉取个人合同失败"),
            "error_code": res.get("error_code"),
        }

    resolved_cid = int(res.get("character_id") or target_cid or 0)

    raw_items: list[dict[str, Any]] = list(res.get("items") or [])
    loc_ids: set[int] = set()
    for it in raw_items:
        for k in ("start_location_id", "end_location_id"):
            lid = int(it.get(k) or 0)
            if 0 < lid < 1_000_000_000_000:
                loc_ids.add(lid)
    station_map: dict[int, tuple[str, str]] = {}
    if loc_ids:
        try:
            station_map = name_resolver.resolve_stations_by_ids(loc_ids)
        except Exception:
            log.debug("个人合同补齐空间站名失败", exc_info=True)

    now_dt = datetime.now(UTC)
    items: list[dict[str, Any]] = []
    for it in raw_items:
        s_lid = int(it.get("start_location_id") or 0)
        e_lid = int(it.get("end_location_id") or 0)
        s_name = station_map[s_lid][0] if s_lid in station_map else (f"建筑 #{s_lid}" if s_lid > 0 else "")
        e_name = station_map[e_lid][0] if e_lid in station_map else (f"建筑 #{e_lid}" if e_lid > 0 else "")

        exp_raw = str(it.get("date_expired") or "").strip()
        remaining_text = ""
        remaining_seconds = 0
        if exp_raw:
            try:
                exp_iso = exp_raw[:-1] + "+00:00" if exp_raw.endswith("Z") else exp_raw
                exp_dt = datetime.fromisoformat(exp_iso)
                if exp_dt.tzinfo is None:
                    exp_dt = exp_dt.replace(tzinfo=UTC)
                rem_s = int((exp_dt - now_dt).total_seconds())
                remaining_seconds = max(0, rem_s)
                if rem_s <= 0:
                    remaining_text = "已过期"
                else:
                    days, rem = divmod(rem_s, 86400)
                    hours = rem // 3600
                    remaining_text = f"{days}天{hours}小时" if days > 0 else f"{max(1, hours)}小时"
            except ValueError:
                remaining_text = ""

        c_type = str(it.get("type") or "")
        price = float(it.get("price") or 0.0)
        reward = float(it.get("reward") or 0.0)
        collateral = float(it.get("collateral") or 0.0)
        amount = reward if c_type == "courier" and reward > 0 else price

        issuer_id = int(it.get("issuer_id") or 0)
        is_issuer = (issuer_id == resolved_cid) if resolved_cid > 0 else False
        items.append(
            {
                "contract_id": int(it.get("contract_id") or 0),
                "type": c_type,
                "status": str(it.get("status") or ""),
                "availability": str(it.get("availability") or ""),
                "title": str(it.get("title") or "").strip() or f"合同 #{it.get('contract_id')}",
                "issuer_id": issuer_id,
                "assignee_id": int(it.get("assignee_id") or 0),
                "is_issuer": is_issuer,
                "direction": "outgoing" if is_issuer else "incoming",
                "start_location_id": s_lid,
                "start_location_name": s_name,
                "end_location_id": e_lid,
                "end_location_name": e_name,
                "location_name": s_name or e_name,
                "volume": float(it.get("volume") or 0.0),
                "price": price,
                "reward": reward,
                "collateral": collateral,
                "amount": amount,
                "date_issued": it.get("date_issued"),
                "date_expired": exp_raw or None,
                "remaining_seconds": remaining_seconds,
                "remaining_text": remaining_text,
            }
        )

    return {
        "ok": True,
        "character_id": res.get("character_id"),
        "character_name": res.get("character_name"),
        "items": items,
    }


@router.get("/contracts/{contract_id}/bids")
def get_contract_bids(contract_id: int) -> dict[str, Any]:
    """实时核验拍卖合同最新实盘出价（带 30 秒内存缓存）。"""
    cid = int(contract_id)
    now = time.monotonic()
    with _BIDS_CACHE_LOCK:
        hit = _BIDS_CACHE.get(cid)
        if hit and now - hit[0] < _BIDS_CACHE_TTL_S:
            return {**hit[1], "cached": True}
    res = getcontracts.fetch_auction_bids(cid)
    if res.get("ok"):
        with _BIDS_CACHE_LOCK:
            _put_bounded_cache(_BIDS_CACHE, cid, res, _BIDS_CACHE_MAX)
    return {**res, "cached": False}


@router.post("/contracts/{contract_id}/open-in-game")
def open_contract_in_game_route(contract_id: int, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """通过 ESI `POST /ui/openwindow/contract/` 在游戏客户端打开指定合同窗口。"""
    body = payload or {}
    char_name = str(body.get("char_name") or "").strip()
    tokens = esi_oauth_service.list_token_rows()
    if not tokens:
        return {
            "ok": False,
            "code": "not_authorized",
            "message": t("尚未绑定任何 ESI 角色，请先在人物设置中完成授权", "No ESI character authorized yet"),
        }

    target_row: dict[str, Any] | None = None
    if char_name:
        target_row = next((r for r in tokens if str(r.get("character_name") or "") == char_name), None)
        if target_row is None:
            # 允许软件重命名后的显示名通过 char_config.json 的 esi_character_id/esi_name 映射
            try:
                _cfg_name, cfg_entry = character_trade_profile._resolve_char_config_entry(char_name=char_name)
                if cfg_entry:
                    esi_cid = int(cfg_entry.get("esi_character_id") or 0)
                    esi_ename = str(cfg_entry.get("esi_name") or "").strip()
                    if esi_cid > 0:
                        target_row = next((r for r in tokens if int(r.get("character_id") or 0) == esi_cid), None)
                    if target_row is None and esi_ename:
                        target_row = next(
                            (r for r in tokens if str(r.get("character_name") or "").strip() == esi_ename),
                            None,
                        )
            except Exception:
                target_row = None
    if target_row is None:
        target_row = tokens[0]

    char_id = int(target_row.get("character_id") or 0)
    return esi_oauth_service.open_contract_in_game(char_id, int(contract_id))


@router.get("/contracts/regions")
def search_contract_regions(
    q: str = "",
    limit: int = Query(default=30, ge=1, le=200),
) -> dict[str, Any]:
    """全宇宙星域模糊搜索（中英文名称均可匹配）。"""
    rows = contract_service.list_regions(query=q, limit=limit)
    return {"items": rows}


@router.get("/contracts/categories")
def get_contract_categories() -> dict[str, Any]:
    """返回合同筛选所需的物品大类/二级分类树与科技等级定义。"""
    taxonomy = get_item_taxonomy_cache()
    return {
        "categories": taxonomy["categories"],
        "tech_levels": taxonomy["tech_levels"],
    }


@router.get("/contracts/task-status")
def get_contracts_task_status() -> dict[str, Any]:
    """查询合同抓取或物品补齐后台任务状态。"""
    return _task_tracker.snapshot()


@router.post("/contracts/fetch")
def start_contracts_fetch(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """启动 ESI 公共合同列表抓取后台任务（按星域逐一落库，可取消）。"""
    body = payload or {}
    raw_ids = body.get("region_ids")
    if isinstance(raw_ids, list) and raw_ids:
        region_ids = [int(r) for r in raw_ids if r is not None and int(r) > 0]
    elif body.get("region_id"):
        region_ids = [int(body["region_id"])]
    else:
        region_ids = [int(rid) for rid in TRADE_HUB_IDS.values()]

    if not region_ids:
        raise HTTPException(
            status_code=400,
            detail=t("请至少提供一个有效的 region_id", "Provide at least one valid region_id"),
        )

    single_rid = region_ids[0] if len(region_ids) == 1 else None

    def _run(token: CancelToken, report: ProgressReporter, update_state: Any) -> dict[str, Any]:
        total_regions = len(region_ids)
        total_fetched = 0
        per_region: dict[str, int] = {}
        for idx, rid in enumerate(region_ids):
            if token.cancelled:
                update_state(
                    current=idx,
                    total=total_regions,
                    message=t(
                        f"已取消（已完成 {idx}/{total_regions} 个星域）",
                        f"Cancelled (completed {idx}/{total_regions} regions)",
                    ),
                )
                break
            msg = t(
                f"正在拉取星域 {rid} 的合同列表 ({idx + 1}/{total_regions})...",
                f"Fetching contract list for region {rid} ({idx + 1}/{total_regions})...",
            )
            update_state(current=idx, total=total_regions, message=msg)
            report(idx, total_regions, msg)
            counts = getcontracts.run_contract_update([rid])
            cnt = int(sum(counts.values()))
            per_region[str(rid)] = cnt
            total_fetched += cnt
            done_msg = t(
                f"星域 {rid} 落库 {cnt:,} 条合同 ({idx + 1}/{total_regions})",
                f"Region {rid}: stored {cnt:,} contracts ({idx + 1}/{total_regions})",
            )
            _invalidate_contract_cache()
            update_state(current=idx + 1, total=total_regions, fetched_count=total_fetched, message=done_msg)
            report(idx + 1, total_regions, done_msg)

        final_msg = (
            t(
                f"已取消，共落库 {total_fetched:,} 条合同",
                f"Cancelled; stored {total_fetched:,} contracts in total",
            )
            if token.cancelled
            else t(
                f"已拉取并落库 {total_fetched:,} 条合同",
                f"Fetched and stored {total_fetched:,} contracts",
            )
        )
        return {
            "current": len(per_region),
            "total": total_regions,
            "fetched_count": total_fetched,
            "regions": per_region,
            "message": final_msg,
        }

    state = _task_tracker.start(
        kind="fetch",
        title=t(
            f"拉取 {len(region_ids)} 个星域公开合同",
            f"Fetching public contracts for {len(region_ids)} regions",
        ),
        region_id=single_rid,
        contract_type="",
        fn=_run,
    )
    return {"ok": True, **state}


@router.post("/contracts/fill-items")
def start_contracts_fill_items(payload: dict[str, Any]) -> dict[str, Any]:
    """启动合同发布者名字与物品明细后台补齐任务（协作式可取消）。"""
    raw_rid = payload.get("region_id")
    region_id = int(raw_rid) if raw_rid is not None and int(raw_rid) > 0 else int(TRADE_HUB_IDS["Jita"])
    contract_type = _normalize_contract_type(str(payload.get("contract_type") or "item_exchange"))

    raw_cids = payload.get("contract_ids")
    contract_ids: list[int] | None = None
    if isinstance(raw_cids, list):
        contract_ids = [int(c) for c in raw_cids if c is not None and int(c) > 0]

    raw_iids = payload.get("issuer_ids")
    issuer_ids: list[int] = (
        sorted({int(i) for i in raw_iids if i is not None and int(i) > 0}) if isinstance(raw_iids, list) else []
    )
    limit = max(1, min(int(payload.get("limit") or 50000), 50000))

    if contract_type == "courier" and not issuer_ids:
        return {
            "ok": False,
            "message": t(
                "运输合同没有物品详情，不需要补齐",
                "Courier contracts have no item details; nothing to fill",
            ),
            **_task_tracker.snapshot(),
        }

    def _run(token: CancelToken, report: ProgressReporter, update_state: Any) -> dict[str, Any]:
        stopped = lambda: token.cancelled  # noqa: E731
        names_written = 0
        if issuer_ids:
            resolving_msg = t(
                f"正在解析 {len(issuer_ids):,} 个发布者名字...",
                f"Resolving {len(issuer_ids):,} issuer names...",
            )
            update_state(message=resolving_msg)
            report(0, 1, resolving_msg)
            names_written = int(getcontracts.run_issuer_name_fill(issuer_ids, should_stop=stopped))

        if token.cancelled:
            return {
                "written": 0,
                "names_written": names_written,
                "message": t(
                    f"已取消（已解析 {names_written} 个发布者名字）",
                    f"Cancelled ({names_written} issuer names resolved)",
                ),
            }

        if contract_type == "courier":
            return {
                "written": 0,
                "names_written": names_written,
                "current": 1,
                "total": 1,
                "message": t(
                    f"已解析 {names_written} 个发布者名字",
                    f"Resolved {names_written} issuer names",
                ),
            }

        ids = (
            contract_ids
            if contract_ids is not None
            else getcontracts.list_contracts_needing_items(region_id, contract_type, limit=limit)
        )
        if not ids:
            msg = (
                t(f"已解析 {names_written} 个发布者名字", f"Resolved {names_written} issuer names")
                if names_written
                else t("没有待补齐的合同", "No contracts need filling")
            )
            return {"written": 0, "names_written": names_written, "current": 0, "total": 0, "message": msg}

        total = len(ids)
        filling_msg = t(
            f"正在补齐 {total:,} 份合同物品...",
            f"Filling items for {total:,} contracts...",
        )
        update_state(current=0, total=total, message=filling_msg)
        report(0, total, filling_msg)

        def _on_progress(done: int, tot: int) -> None:
            msg = t(f"物品补齐中... {done:,} / {tot:,}", f"Filling items... {done:,} / {tot:,}")
            update_state(current=done, total=tot, message=msg)
            report(done, tot, msg)

        written = int(getcontracts.run_items_fill(ids, progress_cb=_on_progress, should_stop=stopped))
        _invalidate_contract_cache()
        parts = [
            t("已取消", "Cancelled") if token.cancelled else t("补齐完成", "Fill complete"),
            t(f"写入 {written:,} 条物品", f"wrote {written:,} items"),
        ]
        if names_written:
            parts.append(t(f"解析 {names_written:,} 个发布者名字", f"resolved {names_written:,} issuer names"))
        return {
            "written": written,
            "names_written": names_written,
            "total": total,
            "message": t("，", ", ").join(parts),
        }

    state = _task_tracker.start(
        kind="fill_items",
        title=t(
            f"补齐星域 {region_id} 合同物品 ({contract_type})",
            f"Fill contract items for region {region_id} ({contract_type})",
        ),
        region_id=region_id,
        contract_type=contract_type,
        fn=_run,
    )
    return {"ok": True, **state}


@router.post("/contracts/cancel")
def cancel_contracts_task() -> dict[str, Any]:
    """取消当前运行中的合同抓取或物品补齐任务。"""
    ok, msg, state = _task_tracker.cancel()
    return {"ok": ok, "message": msg, **state}


@router.post("/contracts/watchlist-batch")
def batch_add_contract_items_to_watchlist(payload: dict[str, Any]) -> dict[str, Any]:
    """将合同中的多个物品批量加入关注列表并发布 `EVENT_WATCHLIST_CHANGED`。"""
    raw_region = payload.get("region_id")
    region_id = int(raw_region) if raw_region is not None and int(raw_region) > 0 else int(TRADE_HUB_IDS["Jita"])
    contract_id = payload.get("contract_id")
    default_note = str(
        payload.get("note") or (t(f"来自合同 #{contract_id}", f"From contract #{contract_id}") if contract_id else "")
    )

    raw_ids = payload.get("type_ids")
    type_ids: list[int] = []
    if isinstance(raw_ids, list):
        type_ids.extend(int(t) for t in raw_ids if t is not None and int(t) > 0)
    raw_items = payload.get("items")
    if isinstance(raw_items, list):
        for it in raw_items:
            if isinstance(it, dict) and it.get("type_id"):
                tid = int(it["type_id"])
                if tid > 0:
                    type_ids.append(tid)

    unique_ids = list(dict.fromkeys(type_ids))
    if not unique_ids:
        raise HTTPException(
            status_code=400,
            detail=t("请至少提供一个有效的 type_id", "Provide at least one valid type_id"),
        )

    watchlist_ids: list[int] = []
    for tid in unique_ids:
        wid = watchlist_manager.add_to_watchlist(tid, region_id=region_id, note=default_note)
        if wid:
            watchlist_ids.append(int(wid))

    if watchlist_ids:
        get_event_bus().publish(
            EVENT_WATCHLIST_CHANGED,
            {"source": "contract", "count": len(watchlist_ids), "contract_id": contract_id},
        )
    return {
        "ok": True,
        "added": len(watchlist_ids),
        "region_id": region_id,
        "watchlist_ids": watchlist_ids,
    }


@router.get("/contracts")
def list_contracts(
    contract_type: str = "item_exchange",
    region_id: int | None = None,
    region_ids: str = "",
    q: str = "",
    issuer: str = "",
    min_price: float | None = None,
    max_price: float | None = None,
    min_hours_left: float | None = None,
    blueprint_only: bool = False,
    hide_expired: bool = True,
    price_type: str = "sell",
    jump_mode: str = "none",
    min_security: float = 0.45,
    char_name: str = "",
    arbitrage_only: bool = False,
    profit_mode: str = "all",
    composition: str = "all",
    category_id: int | None = None,
    group_id: int | None = None,
    tech_levels: str = "",
    bp_mode: str = "all",
    filter_scam: bool = True,
    min_profit: float | None = None,
    min_roi_pct: float | None = None,
    min_daily_isk: float = 5_000_000.0,
    max_deviation_pct: float = 50.0,
    sort_by: str = "instant_profit",
    sort_dir: str = "desc",
    limit: int = Query(default=contract_service.DEFAULT_LIMIT, ge=1, le=contract_service.DEFAULT_LIMIT),
) -> dict[str, Any]:
    """查询本地缓存的公共合同列表（双口径套利估值、防骗筛选、分类/构成/科技等级与内存缓存）。"""
    t0 = time.perf_counter()
    norm_type = _normalize_contract_type(contract_type)
    norm_price_type = _validate_side(price_type, "price_type")
    norm_bp_mode = bp_mode.strip().lower()
    if norm_bp_mode not in ("all", "any", "bpo", "bpc"):
        norm_bp_mode = "all"
    norm_profit_mode = profit_mode.strip().lower()
    if norm_profit_mode not in ("all", "any", "instant", "retail", "mfg"):
        norm_profit_mode = "all"
    if arbitrage_only and norm_profit_mode == "all":
        norm_profit_mode = "any"
    norm_composition = composition.strip().lower()
    if norm_composition not in ("all", "items_only", "blueprints_only", "mixed"):
        norm_composition = "all"
    norm_jump_mode = jump_mode.strip().lower()
    if norm_jump_mode not in _VALID_JUMP_MODES:
        raise HTTPException(
            status_code=400,
            detail=t(f"不支持的 jump_mode: {jump_mode}", f"Unsupported jump_mode: {jump_mode}"),
        )

    parsed_rids: list[int] = []
    if region_ids.strip():
        for part in region_ids.split(","):
            s = part.strip()
            if s.isdigit() and int(s) > 0:
                parsed_rids.append(int(s))
        parsed_rids = sorted(set(parsed_rids))
    if not parsed_rids and region_id is not None and region_id > 0:
        parsed_rids = [int(region_id)]
    single_rid: int | None = parsed_rids[0] if len(parsed_rids) == 1 else None

    tl_filter = tuple(sorted({p.strip().lower() for p in tech_levels.split(",") if p.strip()}))

    if not _table_exists("mkt", "public_contracts"):
        return {
            "items": [],
            "counts": {"auction": 0, "item_exchange": 0, "courier": 0},
            "contract_type": norm_type,
            "region_id": single_rid,
            "region_ids": parsed_rids,
            "region_label": "",
            "elapsed_ms": 0.0,
            "cached": False,
            "items_filled_count": 0,
            "items_total_count": 0,
        }

    kw = q.strip()
    effective_bp_only = bool(blueprint_only or norm_bp_mode in ("any", "bpo", "bpc"))
    cache_key = (
        _LIST_CACHE_GEN,
        norm_type,
        tuple(parsed_rids),
        kw,
        issuer.strip(),
        min_price,
        max_price,
        min_hours_left,
        effective_bp_only,
        norm_bp_mode,
        norm_profit_mode,
        norm_composition,
        category_id,
        group_id,
        tl_filter,
        hide_expired,
        norm_price_type,
        norm_jump_mode,
        round(float(min_security), 3),
        char_name.strip(),
        arbitrage_only,
        filter_scam,
        min_profit,
        min_roi_pct,
        float(min_daily_isk),
        float(max_deviation_pct),
        sort_by.strip().lower(),
        sort_dir.strip().lower(),
        int(limit),
    )
    now_m = time.monotonic()
    with _LIST_CACHE_LOCK:
        hit = _LIST_CACHE.get(cache_key)
        if hit and now_m - hit[0] < _LIST_CACHE_TTL_S:
            return {
                **hit[1],
                "cached": True,
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }

    tax_profile = _resolve_tax_profile(single_rid, char_name)
    base_filters: dict[str, Any] = {
        "price_min": min_price if min_price is not None and min_price > 0 else None,
        "price_max": max_price if max_price is not None and max_price > 0 else None,
        "blueprint_only": False,
        "min_hours_left": min_hours_left if min_hours_left is not None and min_hours_left > 0 else None,
        "issuer": issuer.strip() or None,
        "hide_expired": hide_expired,
    }

    query_limit = (
        max(int(limit), contract_service.DEFAULT_LIMIT) if norm_type in ("item_exchange", "auction") else int(limit)
    )
    if single_rid is not None and not kw:
        rid = single_rid
        if norm_type == "courier":
            rows = contract_service.load_courier_contracts(
                rid, norm_jump_mode, min_security, base_filters, limit=query_limit
            )
        elif norm_type == "auction":
            rows = contract_service.load_auction_contracts(rid, norm_price_type, base_filters, limit=query_limit)
        else:
            rows = contract_service.load_exchange_contracts(rid, norm_price_type, base_filters, limit=query_limit)
        _attach_icon_fields(rows)

        counts: dict[str, int] = {}
        count_filters = {**base_filters, "blueprint_only": bool(blueprint_only)}
        for tab_type in ("auction", "item_exchange", "courier"):
            counts[tab_type] = contract_service.count_tab(rid, tab_type, count_filters)
        region_label = _region_label(rid)
    else:
        clause, params = _build_contract_where(
            region_id=single_rid,
            region_ids=parsed_rids if len(parsed_rids) > 1 else None,
            contract_type=norm_type,
            q=kw,
            issuer=issuer,
            min_price=min_price,
            max_price=max_price,
            min_hours_left=min_hours_left,
            blueprint_only=False,
            hide_expired=hide_expired,
        )
        raw_rows = _query_contract_rows_sql(clause, params, query_limit)
        rows = _enrich_contract_rows_multi_region(
            rows=raw_rows,
            contract_type=norm_type,
            price_type=norm_price_type,
            jump_mode=norm_jump_mode,
            min_security=min_security,
        )
        counts = {}
        for tab_type in ("auction", "item_exchange", "courier"):
            c_clause, c_params = _build_contract_where(
                region_id=single_rid,
                region_ids=parsed_rids if len(parsed_rids) > 1 else None,
                contract_type=tab_type,
                q=kw,
                issuer=issuer,
                min_price=min_price,
                max_price=max_price,
                min_hours_left=min_hours_left,
                blueprint_only=bool(blueprint_only),
                hide_expired=hide_expired,
            )
            counts[tab_type] = _count_contracts_sql(c_clause, c_params)
        region_label = (
            t(f"{len(parsed_rids)} 个星域", f"{len(parsed_rids)} regions")
            if len(parsed_rids) > 1
            else _region_label(single_rid)
        )

    if norm_type in ("item_exchange", "auction") and rows:
        _enrich_arbitrage_fields(
            rows=rows,
            contract_type=norm_type,
            region_id=single_rid,
            sales_tax_rate=float(tax_profile["sales_tax_rate"]),
            broker_fee_rate=float(tax_profile["broker_fee_rate"]),
            min_daily_isk=float(min_daily_isk),
            max_price_deviation_pct=float(max_deviation_pct),
        )
        filtered: list[dict[str, Any]] = []
        blocking = {"buyer_gives_items", "low_liquidity_inflated", "has_abyssal"}
        tl_set = set(tl_filter)
        for r in rows:
            if norm_bp_mode == "any" and not r.get("has_blueprint"):
                continue
            if norm_bp_mode == "bpo" and not r.get("has_bpo"):
                continue
            if norm_bp_mode == "bpc" and not r.get("has_bpc"):
                continue
            if (
                blueprint_only
                and norm_bp_mode == "all"
                and not r.get("has_blueprint")
                and not (
                    not r.get("items_loaded")
                    and 0.0 < float(r.get("volume") or 0.0) <= contract_service.BLUEPRINT_VOLUME_MAX
                )
            ):
                continue
            if norm_composition != "all" and str(r.get("composition") or "") != norm_composition:
                continue
            if category_id is not None and category_id > 0:
                cat_match = (int(category_id) in (r.get("top_cat_ids") or ())) or (
                    int(category_id) in (r.get("product_cat_ids") or ())
                )
                if not cat_match:
                    continue
            if group_id is not None and group_id > 0:
                if int(group_id) not in (r.get("sub_cat_ids") or ()):
                    continue
            if tl_set and not (tl_set & set(r.get("tech_levels") or ())):
                continue

            flags = set(r.get("risk_flags") or ())
            if filter_scam and (flags & blocking):
                continue
            if norm_profit_mode != "all":
                if r.get("status") != "ok":
                    continue
                if flags & {"buyer_gives_items", "has_abyssal"}:
                    continue
                ip = float(r["instant_profit"]) if r.get("instant_profit") is not None else -1.0
                rp = float(r["retail_profit"]) if r.get("retail_profit") is not None else -1.0
                mp = float(r["mfg_profit"]) if r.get("mfg_profit") is not None else -1.0
                if norm_profit_mode == "any" and not (ip > 0 or rp > 0 or mp > 0):
                    continue
                if norm_profit_mode == "instant" and not (ip > 0):
                    continue
                if norm_profit_mode == "retail" and not (rp > 0):
                    continue
                if norm_profit_mode == "mfg" and not (mp > 0):
                    continue
            if min_profit is not None:
                best_p = max(
                    float(r["instant_profit"]) if r.get("instant_profit") is not None else float("-inf"),
                    float(r["retail_profit"]) if r.get("retail_profit") is not None else float("-inf"),
                )
                if best_p < float(min_profit):
                    continue
            if min_roi_pct is not None:
                best_roi = max(
                    float(r["instant_roi_pct"]) if r.get("instant_roi_pct") is not None else float("-inf"),
                    float(r["retail_roi_pct"]) if r.get("retail_roi_pct") is not None else float("-inf"),
                )
                if best_roi < float(min_roi_pct):
                    continue
            filtered.append(r)
        rows = _sort_contract_rows(filtered, sort_by, sort_dir)[: int(limit)]

    filled_cnt, total_cnt = _items_fill_progress(single_rid, norm_type, parsed_rids)
    payload_out: dict[str, Any] = {
        "items": rows,
        "counts": counts,
        "contract_type": norm_type,
        "region_id": single_rid,
        "region_ids": parsed_rids,
        "region_label": region_label,
        "price_type": norm_price_type,
        "jump_mode": norm_jump_mode,
        "hide_expired": hide_expired,
        "limit": limit,
        "tax_profile": tax_profile,
        "items_filled_count": filled_cnt,
        "items_total_count": total_cnt,
    }
    with _LIST_CACHE_LOCK:
        _put_bounded_cache(_LIST_CACHE, cache_key, payload_out, _LIST_CACHE_MAX)
    return {
        **payload_out,
        "cached": False,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


@router.get("/contracts/{contract_id}/items")
def get_contract_items(
    contract_id: int,
    region_id: int | None = None,
    region: str = "",
    price_type: str = "sell",
    char_name: str = "",
) -> dict[str, Any]:
    """查询单份公共合同物品明细（含双口径估值、蓝图套利拆解与风险高亮）。"""
    norm_price_type = _validate_side(price_type, "price_type")
    if not _table_exists("mkt", "contract_items"):
        return {
            "contract_id": contract_id,
            "region_id": region_id,
            "price_type": norm_price_type,
            "contract": None,
            "items": [],
        }

    contract_row: dict[str, Any] | None = None
    if _table_exists("mkt", "public_contracts"):
        found = get_db().query_one("mkt", "SELECT * FROM public_contracts WHERE contract_id = ?", (contract_id,))
        if found is not None:
            contract_row = dict(found)

    if region_id is not None and region_id > 0:
        target_region_id = int(region_id)
    elif contract_row and contract_row.get("region_id"):
        target_region_id = int(contract_row["region_id"])
    elif region.strip():
        target_region_id = _resolve_hub_region_id(region)
    else:
        target_region_id = contract_service.FALLBACK_REGION_ID

    rows = contract_service.load_contract_items(contract_id)
    if (
        not rows
        and contract_row is not None
        and str(contract_row.get("type") or "") in ("item_exchange", "auction")
        and hasattr(getcontracts, "fetch_single_contract_items")
    ):
        try:
            getcontracts.fetch_single_contract_items(int(contract_id))
            rows = contract_service.load_contract_items(contract_id)
        except Exception:
            log.warning("实时补拉单份合同物品失败: contract_id=%s", contract_id, exc_info=True)
    if not rows:
        return {
            "contract_id": contract_id,
            "region_id": target_region_id,
            "price_type": norm_price_type,
            "contract": contract_row,
            "items": [],
        }

    item_type_ids = {int(r["type_id"]) for r in rows if r.get("type_id")}
    blueprint_ids = _blueprint_type_ids(item_type_ids)
    recipes = _recipes_for(blueprint_ids) if blueprint_ids else {}
    abyssal_ids = _abyssal_type_ids(item_type_ids)
    needed_price_ids = set(item_type_ids)
    product_type_ids: set[int] = set()
    for recipe in recipes.values():
        pid = int(recipe["product_type_id"])
        needed_price_ids.add(pid)
        product_type_ids.add(pid)
        needed_price_ids.update(int(mid) for mid, _ in recipe["materials"])

    price_map = contract_service.price_map_for(needed_price_ids, target_region_id, norm_price_type)
    buy_price_map = contract_service.price_map_for(needed_price_ids, target_region_id, "buy")
    sell_price_map = contract_service.price_map_for(needed_price_ids, target_region_id, "sell")
    history_stats = _history_stats_for(item_type_ids, target_region_id)
    tax_profile = _resolve_tax_profile(target_region_id, char_name)

    meta: dict[int, dict[str, Any]] = {}
    meta_ids = sorted(item_type_ids | product_type_ids)
    if meta_ids:
        meta_rows = get_db().query_by_ids(
            "ref",
            "SELECT type_id, zh_name, en_name, volume FROM item WHERE type_id IN ({placeholders})",
            meta_ids,
        )
        meta = {int(m["type_id"]): dict(m) for m in meta_rows}

    bid_info: tuple[float, int] | None = None
    if contract_row is not None and str(contract_row.get("type") or "") == "auction":
        bid_info = _latest_bids_for([int(contract_row["contract_id"])]).get(int(contract_row["contract_id"]))
    current_bid_override = bid_info[0] if bid_info else None

    contract_summary: dict[str, Any] = {}
    if contract_row is not None:
        ctype = str(contract_row.get("type") or "")
        if ctype == "auction":
            contract_summary = ca.auction_metrics(contract_row, rows, price_map)
        else:
            has_bp = any(int(it.get("type_id") or 0) in blueprint_ids for it in rows)
            contract_summary = (
                ca.blueprint_exchange_metrics(
                    contract_row,
                    rows,
                    price_map,
                    recipes,
                    blueprint_ids,
                    sales_tax_rate=float(tax_profile["sales_tax_rate"]),
                    broker_fee_rate=float(tax_profile["broker_fee_rate"]),
                )
                if has_bp
                else ca.exchange_metrics(contract_row, rows, price_map)
            )
            contract_summary["has_blueprint"] = has_bp
        arb = ca.evaluate_contract_arbitrage(
            contract_row,
            rows,
            buy_price_map,
            sell_price_map,
            recipes=recipes,
            blueprint_type_ids=blueprint_ids,
            history_stats_map=history_stats,
            abyssal_type_ids=abyssal_ids,
            sales_tax_rate=float(tax_profile["sales_tax_rate"]),
            broker_fee_rate=float(tax_profile["broker_fee_rate"]),
            current_bid_override=current_bid_override,
        )
        contract_summary.update(arb)
        if ctype == "auction":
            contract_summary["bid_count"] = bid_info[1] if bid_info else 0
        contract_summary["contract_id"] = int(contract_row["contract_id"])
        contract_summary["region_id"] = target_region_id
        contract_summary["type"] = ctype
        contract_summary["title"] = contract_row.get("title") or ""
    else:
        mv, priced, missing = ca.market_value(rows, price_map)
        status = ca.STATUS_NO_PRICE if priced == 0 else (ca.STATUS_PARTIAL_PRICE if missing else ca.STATUS_OK)
        contract_summary = {
            "contract_id": contract_id,
            "region_id": target_region_id,
            "entry_cost": None,
            "market_value": mv,
            "price_diff": None,
            "status": status,
            "inflated_type_ids": [],
        }

    inflated_set = {int(x) for x in (contract_summary.get("inflated_type_ids") or ())}
    entry_cost = contract_summary.get("entry_cost")
    market_value = contract_summary.get("market_value")
    price_diff = contract_summary.get("price_diff")
    item_status = str(contract_summary.get("status") or "")

    lang = name_resolver.current_item_language()
    for r in rows:
        tid = int(r.get("type_id") or 0)
        info = meta.get(tid, {})
        zh = str(r.get("zh_name") or info.get("zh_name") or "")
        en = str(r.get("en_name") or info.get("en_name") or "")
        qty = int(r.get("quantity") or 0)
        raw_unit_price = price_map.get(tid)
        is_bp = tid in blueprint_ids or tid in recipes
        is_bpc = bool(r.get("is_blueprint_copy")) and is_bp
        is_included = r.get("is_included", True) not in (0, False)
        unit_price = float(raw_unit_price) if raw_unit_price is not None and raw_unit_price > 0 and not is_bpc else None
        subtotal = unit_price * qty if unit_price is not None and is_included else None
        b_price = float(buy_price_map.get(tid) or 0.0) if not is_bpc else 0.0
        s_price = float(sell_price_map.get(tid) or 0.0) if not is_bpc else 0.0
        st = history_stats.get(tid) or {}
        bpc_mfg_p: float | None = None
        bp_breakdown: dict[str, Any] | None = None
        if is_bp and tid in recipes:
            bp_breakdown = ca.blueprint_item_mfg_breakdown(
                r,
                recipes[tid],
                buy_price_map,
                sell_price_map,
                sales_tax_rate=float(tax_profile["sales_tax_rate"]),
                broker_fee_rate=float(tax_profile["broker_fee_rate"]),
            )
        if is_bpc and tid in recipes:
            bpc_mfg_p = round(
                ca.manufacturing_profit(
                    r,
                    recipes[tid],
                    sell_price_map,
                    market_tax_rate=float(tax_profile["sales_tax_rate"]),
                )
                * qty,
                2,
            )

        display = name_resolver.pick_item_name(zh, en, lang) or str(tid)
        r["name"] = display
        r["zh_name"] = display if lang == "en-US" else zh
        r["en_name"] = en
        r["icon_url"] = _icon_url(tid)
        r["volume"] = float(info.get("volume") or 0.0)
        r["is_blueprint"] = 1 if is_bp else 0
        r["is_blueprint_copy"] = 1 if is_bpc else 0
        r["is_included"] = 1 if is_included else 0
        r["is_buyer_ask"] = 0 if is_included else 1
        r["is_inflated"] = 1 if tid in inflated_set else 0
        r["is_abyssal"] = 1 if tid in abyssal_ids else 0
        r["material_efficiency"] = int(r.get("material_efficiency") or 0)
        r["time_efficiency"] = int(r.get("time_efficiency") or 0)
        r["runs"] = int(r.get("runs") or 1) if is_bpc else None
        r["unit_price"] = unit_price
        r["buy_unit_price"] = b_price if b_price > 0 else None
        r["sell_unit_price"] = s_price if s_price > 0 else None
        r["daily_isk"] = float(st.get("daily_isk") or 0.0) if st else None
        r["bpc_mfg_profit"] = bpc_mfg_p
        if bp_breakdown is not None:
            pid = int(bp_breakdown["product_type_id"])
            pmeta = meta.get(pid, {})
            pname = name_resolver.pick_item_name(pmeta.get("zh_name"), pmeta.get("en_name"), lang) or str(pid)
            mfg_p_sell = float(bp_breakdown["mfg_profit_sell"]) * qty
            mfg_p_buy = float(bp_breakdown["mfg_profit_buy"]) * qty
            r["product_type_id"] = pid
            r["product_name"] = pname
            r["product_total_qty"] = int(bp_breakdown["total_output_qty"]) * qty
            r["product_sell_total"] = round(float(bp_breakdown["product_sell_total"]) * qty, 2)
            r["product_buy_total"] = round(float(bp_breakdown["product_buy_total"]) * qty, 2)
            r["mfg_material_cost"] = round(float(bp_breakdown["material_cost"]) * qty, 2)
            r["mfg_profit_sell"] = round(mfg_p_sell, 2)
            r["mfg_profit_buy"] = round(mfg_p_buy, 2)
            r["bp_mfg_loss"] = bool(bp_breakdown["has_complete_price"] and mfg_p_sell < 0)
        else:
            r["product_type_id"] = None
            r["product_name"] = ""
            r["product_total_qty"] = None
            r["product_sell_total"] = None
            r["product_buy_total"] = None
            r["mfg_material_cost"] = None
            r["mfg_profit_sell"] = None
            r["mfg_profit_buy"] = None
            r["bp_mfg_loss"] = False
        r["total_value"] = round(subtotal, 2) if subtotal is not None else None
        r["subtotal"] = round(subtotal, 2) if subtotal is not None else None
        r["entry_cost"] = entry_cost
        r["market_value"] = market_value
        r["price_diff"] = price_diff
        r["status"] = item_status

    return {
        "contract_id": contract_id,
        "region_id": target_region_id,
        "price_type": norm_price_type,
        "contract": contract_summary,
        "items": rows,
        "tax_profile": tax_profile,
    }
