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
from services.importers import getcontracts
from services.infra import name_resolver
from services.infra.database_manager import get_db
from services.infra.event_bus import EVENT_WATCHLIST_CHANGED, get_event_bus
from services.market import contract_service, watchlist_manager

from .._i18n_text import is_english
from .._i18n_text import text as t
from ._events import publish_event
from .contract_queries import (
    _attach_icon_fields,
    _blueprint_type_ids,
    _build_contract_where,
    _count_contracts_sql,
    _enrich_contract_rows_multi_region,
    _query_contract_rows_sql,
    _recipes_for,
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


@router.get("/contracts/regions")
def search_contract_regions(
    q: str = "",
    limit: int = Query(default=30, ge=1, le=200),
) -> dict[str, Any]:
    """全宇宙星域模糊搜索（中英文名称均可匹配）。"""
    rows = contract_service.list_regions(query=q, limit=limit)
    return {"items": rows}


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
    limit: int = Query(default=contract_service.DEFAULT_LIMIT, ge=1, le=contract_service.DEFAULT_LIMIT),
) -> dict[str, Any]:
    """查询本地缓存的公共合同列表（完整复用 contract_service / domain.contract_analysis）。"""
    norm_type = _normalize_contract_type(contract_type)
    norm_price_type = _validate_side(price_type, "price_type")
    norm_jump_mode = jump_mode.strip().lower()
    if norm_jump_mode not in _VALID_JUMP_MODES:
        raise HTTPException(
            status_code=400,
            detail=t(f"不支持的 jump_mode: {jump_mode}", f"Unsupported jump_mode: {jump_mode}"),
        )

    if not _table_exists("mkt", "public_contracts"):
        return {
            "items": [],
            "counts": {"auction": 0, "item_exchange": 0, "courier": 0},
            "contract_type": norm_type,
            "region_id": region_id,
            "region_label": "",
        }

    base_filters: dict[str, Any] = {
        "price_min": min_price if min_price is not None and min_price > 0 else None,
        "price_max": max_price if max_price is not None and max_price > 0 else None,
        "blueprint_only": blueprint_only if norm_type == "item_exchange" else False,
        "min_hours_left": min_hours_left if min_hours_left is not None and min_hours_left > 0 else None,
        "issuer": issuer.strip() or None,
        "hide_expired": hide_expired,
    }
    kw = q.strip()
    single_rid: int | None = int(region_id) if region_id is not None and region_id > 0 else None

    if single_rid is not None and not kw:
        rid = single_rid
        if norm_type == "courier":
            rows = contract_service.load_courier_contracts(rid, norm_jump_mode, min_security, base_filters, limit=limit)
        elif norm_type == "auction":
            rows = contract_service.load_auction_contracts(rid, norm_price_type, base_filters, limit=limit)
        else:
            rows = contract_service.load_exchange_contracts(rid, norm_price_type, base_filters, limit=limit)
        _attach_icon_fields(rows)

        counts: dict[str, int] = {}
        for tab_type in ("auction", "item_exchange", "courier"):
            tab_filters = {
                **base_filters,
                "blueprint_only": blueprint_only if tab_type == "item_exchange" else False,
            }
            counts[tab_type] = contract_service.count_tab(rid, tab_type, tab_filters)
        region_label = _region_label(rid)
    else:
        clause, params = _build_contract_where(
            region_id=single_rid,
            contract_type=norm_type,
            q=kw,
            issuer=issuer,
            min_price=min_price,
            max_price=max_price,
            min_hours_left=min_hours_left,
            blueprint_only=blueprint_only,
            hide_expired=hide_expired,
        )
        raw_rows = _query_contract_rows_sql(clause, params, limit)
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
                contract_type=tab_type,
                q=kw,
                issuer=issuer,
                min_price=min_price,
                max_price=max_price,
                min_hours_left=min_hours_left,
                blueprint_only=blueprint_only if tab_type == "item_exchange" else False,
                hide_expired=hide_expired,
            )
            counts[tab_type] = _count_contracts_sql(c_clause, c_params)
        region_label = _region_label(single_rid)

    return {
        "items": rows,
        "counts": counts,
        "contract_type": norm_type,
        "region_id": single_rid,
        "region_label": region_label,
        "price_type": norm_price_type,
        "jump_mode": norm_jump_mode,
        "hide_expired": hide_expired,
        "limit": limit,
    }


@router.get("/contracts/{contract_id}/items")
def get_contract_items(
    contract_id: int,
    region_id: int | None = None,
    region: str = "",
    price_type: str = "sell",
) -> dict[str, Any]:
    """查询单份公共合同物品明细（13 列，按合同所在星域计价，缺价回落 Jita）。"""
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
    needed_price_ids = set(item_type_ids)
    for recipe in recipes.values():
        needed_price_ids.add(int(recipe["product_type_id"]))
        needed_price_ids.update(int(mid) for mid, _ in recipe["materials"])

    price_map = contract_service.price_map_for(needed_price_ids, target_region_id, norm_price_type)

    meta: dict[int, dict[str, Any]] = {}
    if item_type_ids:
        meta_rows = get_db().query_by_ids(
            "ref",
            "SELECT type_id, zh_name, en_name, volume FROM item WHERE type_id IN ({placeholders})",
            sorted(item_type_ids),
        )
        meta = {int(m["type_id"]): dict(m) for m in meta_rows}

    contract_summary: dict[str, Any] = {}
    if contract_row is not None:
        ctype = str(contract_row.get("type") or "")
        if ctype == "auction":
            contract_summary = ca.auction_metrics(contract_row, rows, price_map)
        else:
            has_bp = any(int(it.get("type_id") or 0) in blueprint_ids for it in rows)
            contract_summary = (
                ca.blueprint_exchange_metrics(contract_row, rows, price_map, recipes, blueprint_ids)
                if has_bp
                else ca.exchange_metrics(contract_row, rows, price_map)
            )
            contract_summary["has_blueprint"] = has_bp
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
        }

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
        is_bpc = bool(r.get("is_blueprint_copy"))
        is_included = r.get("is_included", True) not in (0, False)
        # BPC 与 BPO 共用 type_id 市价：BPO 全价不能当 BPC 单价；
        # is_included=0 是买方需交付项，不计入到手价值，小计留空。
        unit_price = float(raw_unit_price) if raw_unit_price is not None and raw_unit_price > 0 and not is_bpc else None
        subtotal = unit_price * qty if unit_price is not None and is_included else None

        display = name_resolver.pick_item_name(zh, en, lang) or str(tid)
        r["name"] = display
        r["zh_name"] = display if lang == "en-US" else zh
        r["en_name"] = en
        r["icon_url"] = _icon_url(tid)
        r["volume"] = float(info.get("volume") or 0.0)
        r["is_blueprint_copy"] = 1 if is_bpc else 0
        r["is_included"] = 1 if is_included else 0
        r["material_efficiency"] = int(r.get("material_efficiency") or 0)
        r["time_efficiency"] = int(r.get("time_efficiency") or 0)
        r["runs"] = int(r.get("runs") or 1) if is_bpc else None
        r["unit_price"] = unit_price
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
    }
