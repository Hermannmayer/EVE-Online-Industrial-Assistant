"""合同市场、跨区套利与贸易购物车 API。

优先复用 `services/market_browser_service.py`、`services/price_history.py`、
`services/contract_service.py`、`domain/contract_analysis.py`、
`services/trade_cart_service.py`、`services/importers/getcontracts.py` 与
`services/watchlist_manager.py`，与 QML 贸易页、贸易购物车及合同检索页 1:1 对齐。
"""

from __future__ import annotations

import sqlite3
import threading
import time
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query

from api.events import publish_event
from api.jobs import CancelToken, JobRecord, ProgressReporter, get_job_manager
from core.constants import TRADE_HUB_IDS
from core.logger import log
from core.sql_utils import chunked, in_placeholders
from domain import contract_analysis as ca
from services.importers import getcontracts
from services.infra import item_kind
from services.infra.database_manager import get_db
from services.infra.event_bus import EVENT_WATCHLIST_CHANGED, get_event_bus
from services.market import contract_service, market_browser_service, watchlist_manager
from services.market.logistics import compute_jumps
from services.market.price_history import get_history_summary
from services.market.trade_cart_service import TradeCartService

router = APIRouter()
_cart = TradeCartService()

_HUB_BY_RID = {int(v): k for k, v in TRADE_HUB_IDS.items()}
_VALID_SIDES = frozenset({"sell", "buy"})
_VALID_JUMP_MODES = frozenset(contract_service.JUMP_MODES)
_CONTRACT_TYPE_ALIASES = {
    "auction": "auction",
    "exchange": "item_exchange",
    "item_exchange": "item_exchange",
    "courier": "courier",
}
_TRADE_SORT_STR_KEYS = frozenset({"z", "e", "name", "en_name"})
_TRADE_SORT_KEYS = frozenset(
    {
        "pm3",
        "spread",
        "pa",
        "pb",
        "src_price",
        "dst_price",
        "v",
        "volume",
        "chg",
        "vola",
        "volb",
        "va",
        "vb",
        "margin_pct",
        "z",
        "e",
    }
)
_SORT_NONE = float("-inf")


def _icon_url(type_id: Any) -> str:
    tid = int(type_id or 0)
    return f"/api/icons/{tid}.png" if tid > 0 else ""


def _resolve_hub_region_id(region: str | int | None) -> int:
    if isinstance(region, int):
        return region if region > 0 else int(TRADE_HUB_IDS["Jita"])
    text = str(region or "").strip()
    if text in TRADE_HUB_IDS:
        return int(TRADE_HUB_IDS[text])
    if text.isdigit():
        return int(text)
    return int(TRADE_HUB_IDS["Jita"])


def _normalize_contract_type(contract_type: str) -> str:
    key = contract_type.strip().lower()
    if key in _CONTRACT_TYPE_ALIASES:
        return _CONTRACT_TYPE_ALIASES[key]
    raise HTTPException(status_code=400, detail=f"不支持的合同类型: {contract_type}")


def _validate_side(side: str, param_name: str) -> str:
    val = side.strip().lower()
    if val not in _VALID_SIDES:
        raise HTTPException(status_code=400, detail=f"{param_name} 仅支持 sell 或 buy")
    return val


def _table_exists(alias: Literal["ref", "mkt", "user", "bp"], table_name: str) -> bool:
    return (
        get_db().query_one(
            alias,
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table_name,),
        )
        is not None
    )


def _serialize_cart() -> dict[str, Any]:
    """序列化贸易购物车，输出 `/api/icons/{type_id}.png` 与 QML 购物车 6 列字段。"""
    groups = _cart.groups(icon_resolver=_icon_url)
    flat: list[dict[str, Any]] = []
    out_groups: list[dict[str, Any]] = []
    for gi, grp in enumerate(groups):
        rows = grp.get("rows") or []
        norm_rows: list[dict[str, Any]] = []
        for ri, row in enumerate(rows):
            raw = row.get("item") or {}
            tid = int(row.get("typeId") or raw.get("type_id") or 0)
            price_a = float(raw.get("price_a") or 0.0)
            price_b = float(raw.get("price_b") or 0.0)
            spread = float(raw.get("spread") or 0.0)
            qty = int(row.get("qty") or raw.get("qty") or 1)
            amount = price_a * qty
            icon = _icon_url(tid)
            entry = {
                "group_index": gi,
                "row_index": ri,
                "type_id": tid,
                "icon_url": icon,
                "name": str(row.get("name") or raw.get("zh") or raw.get("en") or ""),
                "en_name": str(row.get("en") or raw.get("en") or ""),
                "from_hub": str(raw.get("from_hub") or ""),
                "from_mode": str(raw.get("from_mode") or "sell"),
                "to_hub": str(raw.get("to_hub") or ""),
                "to_mode": str(raw.get("to_mode") or "buy"),
                "price_a": price_a,
                "price_b": price_b,
                "spread": spread,
                "spread_text": str(row.get("spreadText") or f"{spread:,.2f}"),
                "volume": float(raw.get("volume") or 0.0),
                "qty": qty,
                "amount": amount,
                "amount_text": str(row.get("amountText") or f"{amount:,.2f}"),
                "purchased": bool(row.get("purchased") or raw.get("purchased")),
            }
            norm_rows.append(entry)
            flat.append(entry)
        out_groups.append(
            {
                "key": grp.get("key") or "",
                "label": grp.get("label") or "",
                "summary": grp.get("summary") or "",
                "rows": norm_rows,
            }
        )
    return {"items": flat, "groups": out_groups, "summary": _cart.totals()}


# ═══════════════════════════════════════════════════════════
#  合同后台任务管理（单写者互斥 + 协作取消）
# ═══════════════════════════════════════════════════════════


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
                raise HTTPException(status_code=409, detail="已有合同后台任务正在运行，请先等待完成或取消")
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
                            "message": f"任务失败: {exc}" if not cancelled else "任务已取消",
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
                        "message": f"提交任务失败: {exc}",
                        "finished_at": time.time(),
                    }
                )
            log.warning("提交合同后台任务失败: kind=%s", kind, exc_info=True)
            raise HTTPException(status_code=500, detail=f"提交任务失败: {exc}") from exc

        with self._lock:
            self._active_job_id = rec.id
            self._state["task_id"] = rec.id
            snap = dict(self._state)
        publish_event("contracts_task_progress", snap)
        return snap

    def cancel(self) -> tuple[bool, str, dict[str, Any]]:
        with self._lock:
            if not self._state.get("busy"):
                return False, "当前没有运行中的合同任务", dict(self._state)
            token = self._active_token
            job_id = self._active_job_id
            self._state["cancelled"] = True
            self._state["message"] = "正在取消合同任务..."
            snap = dict(self._state)
        if token is not None:
            token.cancel()
        if job_id:
            get_job_manager().cancel(job_id)
        publish_event("contracts_task_progress", snap)
        return True, "已发送取消请求", snap


_task_tracker = _ContractTaskTracker()


# ═══════════════════════════════════════════════════════════
#  合同查询辅助（与 services/contract_service.py 严格同口径）
# ═══════════════════════════════════════════════════════════


def _build_contract_where(
    *,
    region_id: int | None,
    contract_type: str,
    q: str = "",
    issuer: str = "",
    min_price: float | None = None,
    max_price: float | None = None,
    min_hours_left: float | None = None,
    blueprint_only: bool = False,
    hide_expired: bool = True,
) -> tuple[str, list[Any]]:
    """构造与 `contract_service._build_where` 同口径的 SQL WHERE 子句（先筛再 LIMIT）。"""
    where = ["type = ?"]
    params: list[Any] = [contract_type]

    if region_id is not None and region_id > 0:
        where.append("region_id = ?")
        params.append(int(region_id))
    if q.strip():
        like = f"%{q.strip()}%"
        where.append("(title LIKE ? OR CAST(contract_id AS TEXT) LIKE ?)")
        params.extend([like, like])
    if min_price is not None and min_price > 0:
        where.append("COALESCE(NULLIF(buyout, 0), price) >= ?")
        params.append(float(min_price))
    if max_price is not None and max_price > 0:
        where.append("COALESCE(NULLIF(buyout, 0), price) <= ?")
        params.append(float(max_price))
    if blueprint_only and contract_type == "item_exchange":
        where.append("volume <= ?")
        params.append(contract_service.BLUEPRINT_VOLUME_MAX)
    if issuer.strip():
        where.append("issuer_id IN (SELECT issuer_id FROM contract_issuers WHERE name LIKE ?)")
        params.append(f"%{issuer.strip()}%")
    if hide_expired:
        where.append("date_expired > ?")
        params.append(datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"))
    if min_hours_left is not None and min_hours_left > 0:
        floor = datetime.now(UTC) + timedelta(hours=float(min_hours_left))
        where.append("date_expired >= ?")
        params.append(floor.strftime("%Y-%m-%dT%H:%M:%SZ"))

    return " AND ".join(where), params


def _count_contracts_sql(clause: str, params: Sequence[Any]) -> int:
    db = get_db()
    with db.connect("mkt") as conn:
        try:
            row = conn.execute(f"SELECT COUNT(*) FROM public_contracts WHERE {clause}", tuple(params)).fetchone()
        except sqlite3.OperationalError as ex:
            if "contract_issuers" not in str(ex):
                raise
            log.warning("发布者表尚不存在（还没拉过合同），计数返回 0", exc_info=True)
            return 0
    return int(row[0]) if row else 0


def _query_contract_rows_sql(clause: str, params: Sequence[Any], limit: int) -> list[dict[str, Any]]:
    db = get_db()
    with db.connect("mkt") as conn:
        try:
            rows = conn.execute(
                f"SELECT * FROM public_contracts WHERE {clause} "
                f"ORDER BY COALESCE(NULLIF(buyout, 0), price) DESC LIMIT ?",
                (*params, int(limit)),
            ).fetchall()
        except sqlite3.OperationalError as ex:
            if "contract_issuers" not in str(ex):
                raise
            log.warning("发布者表尚不存在（还没拉过合同），查询返回空", exc_info=True)
            return []
    return [dict(r) for r in rows]


def _items_by_contract(contract_ids: Sequence[int]) -> dict[int, list[dict[str, Any]]]:
    ids = list(dict.fromkeys(int(cid) for cid in contract_ids if cid))
    if not ids or not _table_exists("mkt", "contract_items"):
        return {}
    out: dict[int, list[dict[str, Any]]] = {}
    with get_db().connect("mkt", "ref") as conn:
        for chunk in chunked(ids):
            ph = in_placeholders(len(chunk))
            rows = conn.execute(
                f"SELECT ci.*, r.zh_name, r.en_name FROM contract_items ci "
                f"LEFT JOIN ref.item r ON ci.type_id = r.type_id "
                f"WHERE ci.contract_id IN ({ph}) ORDER BY ci.record_id",
                tuple(chunk),
            ).fetchall()
            for r in rows:
                out.setdefault(int(r["contract_id"]), []).append(dict(r))
    return out


def _blueprint_type_ids(type_ids: Iterable[int]) -> set[int]:
    ids = sorted({int(t) for t in type_ids if t})
    if not ids:
        return set()
    found: set[int] = set()
    with get_db().connect("ref") as conn:
        for chunk in chunked(ids):
            found |= item_kind.blueprint_type_ids(conn, chunk)
    return found


def _recipes_for(blueprint_ids: Iterable[int]) -> dict[int, dict[str, Any]]:
    ids = sorted({int(b) for b in blueprint_ids if b})
    if not ids:
        return {}
    recipes: dict[int, dict[str, Any]] = {b: {"materials": []} for b in ids}
    with get_db().connect("bp") as conn:
        for chunk in chunked(ids):
            ph = in_placeholders(len(chunk))
            for bp_id, product_id, qty in conn.execute(
                f"SELECT blueprint_type_id, product_type_id, quantity FROM blueprint_products "
                f"WHERE activity = 'manufacturing' AND blueprint_type_id IN ({ph})",
                tuple(chunk),
            ):
                recipes[int(bp_id)]["product_type_id"] = int(product_id)
                recipes[int(bp_id)]["output_qty"] = int(qty or 1)
            for bp_id, mat_id, qty in conn.execute(
                f"SELECT blueprint_type_id, material_type_id, quantity FROM blueprint_materials "
                f"WHERE activity = 'manufacturing' AND blueprint_type_id IN ({ph})",
                tuple(chunk),
            ):
                recipes[int(bp_id)]["materials"].append((int(mat_id), int(qty)))
    return {b: r for b, r in recipes.items() if r.get("product_type_id")}


def _station_lookup(location_ids: Iterable[int]) -> dict[int, dict[str, Any]]:
    ids = sorted({int(x) for x in location_ids if x})
    if not ids:
        return {}
    out: dict[int, dict[str, Any]] = {}
    with get_db().connect("ref") as conn:
        for chunk in chunked(ids):
            ph = in_placeholders(len(chunk))
            rows = conn.execute(
                f"SELECT s.station_id, s.station_name, ss.solar_system_id, ss.solar_system_name, ss.security "
                f"FROM station s LEFT JOIN solar_system ss ON ss.solar_system_id = s.solar_system_id "
                f"WHERE s.station_id IN ({ph})",
                tuple(chunk),
            ).fetchall()
            for r in rows:
                out[int(r[0])] = {
                    "station": r[1] or "",
                    "system_id": int(r[2]) if r[2] else None,
                    "system": r[3] or "",
                    "security": r[4],
                }
    return out


def _attach_places_and_issuers(rows: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    places = _station_lookup(lid for r in rows for lid in (r.get("start_location_id"), r.get("end_location_id")) if lid)
    issuer_ids = sorted({int(r["issuer_id"]) for r in rows if r.get("issuer_id")})
    names: dict[int, str] = {}
    if issuer_ids:
        with get_db().connect("mkt") as conn:
            for chunk in chunked(issuer_ids):
                ph = in_placeholders(len(chunk))
                try:
                    found = conn.execute(
                        f"SELECT issuer_id, name FROM contract_issuers WHERE issuer_id IN ({ph})",
                        tuple(chunk),
                    ).fetchall()
                except sqlite3.OperationalError as ex:
                    if "contract_issuers" in str(ex):
                        log.debug("发布者表尚不存在，跳过名字回填", exc_info=True)
                        break
                    raise
                names.update({int(r[0]): str(r[1]) for r in found})

    for row in rows:
        for prefix, key in (("start", "start_location_id"), ("end", "end_location_id")):
            info = places.get(int(row.get(key) or 0))
            row[f"{prefix}_station"] = info["station"] if info else ""
            row[f"{prefix}_system"] = info["system"] if info else ""
            row[f"{prefix}_security"] = info["security"] if info else None
        row["issuer_name"] = names.get(int(row.get("issuer_id") or 0), "")
    return places


def _attach_icon_fields(rows: list[dict[str, Any]]) -> None:
    """为合同列表行补充 `icon_urls` 字段（供 Web 直接渲染物品图标）。"""
    for row in rows:
        ids = row.get("icon_type_ids") or []
        row["icon_urls"] = [_icon_url(tid) for tid in ids if tid]


def _enrich_contract_rows_multi_region(
    *,
    rows: list[dict[str, Any]],
    contract_type: str,
    price_type: str,
    jump_mode: str,
    min_security: float,
) -> list[dict[str, Any]]:
    """按每份合同各自所属星域计价或计算跳数（用于全星域查询或含关键词下推查询）。"""
    if not rows:
        return []

    if contract_type == "courier":
        places = _attach_places_and_issuers(rows)
        compute = jump_mode in ("shortest", "highsec", "custom")
        for row in rows:
            jumps: int | None = None
            status = contract_service.JUMP_NOT_COMPUTED
            if compute:
                start_info = places.get(int(row.get("start_location_id") or 0))
                end_info = places.get(int(row.get("end_location_id") or 0))
                origin = start_info["system_id"] if start_info else None
                dest = end_info["system_id"] if end_info else None
                if not origin or not dest:
                    status = contract_service.JUMP_UNKNOWN_ENDPOINT
                else:
                    jumps = compute_jumps(origin, dest, jump_mode, min_security)
                    status = contract_service.JUMP_OK if jumps is not None else contract_service.JUMP_UNROUTABLE
            row.update(ca.courier_metrics(row, jumps))
            row["jumps_status"] = status
        return rows

    items_map = _items_by_contract([int(r["contract_id"]) for r in rows])
    all_type_ids = {int(it["type_id"]) for its in items_map.values() for it in its if it.get("type_id")}

    blueprint_ids: set[int] = set()
    recipes: dict[int, dict[str, Any]] = {}
    if contract_type == "item_exchange":
        blueprint_ids = _blueprint_type_ids(all_type_ids)
        recipes = _recipes_for(blueprint_ids)

    by_region_needed: dict[int, set[int]] = {}
    for row in rows:
        rid = int(row.get("region_id") or contract_service.FALLBACK_REGION_ID)
        bucket = by_region_needed.setdefault(rid, set())
        for it in items_map.get(int(row["contract_id"]), []):
            tid = int(it.get("type_id") or 0)
            if tid:
                bucket.add(tid)
                recipe = recipes.get(tid)
                if recipe:
                    bucket.add(int(recipe["product_type_id"]))
                    bucket.update(int(mid) for mid, _ in recipe["materials"])

    price_maps: dict[int, dict[int, float]] = {
        rid: contract_service.price_map_for(tids, rid, price_type) for rid, tids in by_region_needed.items() if tids
    }

    for row in rows:
        cid = int(row["contract_id"])
        rid = int(row.get("region_id") or contract_service.FALLBACK_REGION_ID)
        c_items = items_map.get(cid, [])
        pmap = price_maps.get(rid, {})
        if contract_type == "auction":
            row.update(ca.auction_metrics(row, c_items, pmap))
        else:
            has_bp = any(int(it.get("type_id") or 0) in blueprint_ids for it in c_items)
            metrics = (
                ca.blueprint_exchange_metrics(row, c_items, pmap, recipes, blueprint_ids)
                if has_bp
                else ca.exchange_metrics(row, c_items, pmap)
            )
            row.update(metrics)
            row["has_blueprint"] = has_bp
        ranked = ca.icon_type_ids(c_items, pmap)
        names = {
            int(it.get("type_id") or 0): (it.get("zh_name") or it.get("en_name") or f"ID:{it.get('type_id')}")
            for it in c_items
        }
        row["icon_type_ids"] = ranked
        row["top_item_name"] = names.get(ranked[0], "") if ranked else ""
        row["item_count"] = len(c_items)

    _attach_places_and_issuers(rows)
    _attach_icon_fields(rows)
    return rows


# ═══════════════════════════════════════════════════════════
#  合同检索 / 星域搜索 / 物品明细 / 任务 / 批量关注
# ═══════════════════════════════════════════════════════════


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
        raise HTTPException(status_code=400, detail="请至少提供一个有效的 region_id")

    single_rid = region_ids[0] if len(region_ids) == 1 else None

    def _run(token: CancelToken, report: ProgressReporter, update_state: Any) -> dict[str, Any]:
        total_regions = len(region_ids)
        total_fetched = 0
        per_region: dict[str, int] = {}
        for idx, rid in enumerate(region_ids):
            if token.cancelled:
                update_state(current=idx, total=total_regions, message=f"已取消（已完成 {idx}/{total_regions} 个星域）")
                break
            msg = f"正在拉取星域 {rid} 的合同列表 ({idx + 1}/{total_regions})..."
            update_state(current=idx, total=total_regions, message=msg)
            report(idx, total_regions, msg)
            counts = getcontracts.run_contract_update([rid])
            cnt = int(sum(counts.values()))
            per_region[str(rid)] = cnt
            total_fetched += cnt
            done_msg = f"星域 {rid} 落库 {cnt:,} 条合同 ({idx + 1}/{total_regions})"
            update_state(current=idx + 1, total=total_regions, fetched_count=total_fetched, message=done_msg)
            report(idx + 1, total_regions, done_msg)

        final_msg = (
            f"已取消，共落库 {total_fetched:,} 条合同" if token.cancelled else f"已拉取并落库 {total_fetched:,} 条合同"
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
        title=f"拉取 {len(region_ids)} 个星域公开合同",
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
            "message": "运输合同没有物品详情，不需要补齐",
            **_task_tracker.snapshot(),
        }

    def _run(token: CancelToken, report: ProgressReporter, update_state: Any) -> dict[str, Any]:
        stopped = lambda: token.cancelled  # noqa: E731
        names_written = 0
        if issuer_ids:
            update_state(message=f"正在解析 {len(issuer_ids):,} 个发布者名字...")
            report(0, 1, f"正在解析 {len(issuer_ids):,} 个发布者名字...")
            names_written = int(getcontracts.run_issuer_name_fill(issuer_ids, should_stop=stopped))

        if token.cancelled:
            return {
                "written": 0,
                "names_written": names_written,
                "message": f"已取消（已解析 {names_written} 个发布者名字）",
            }

        if contract_type == "courier":
            return {
                "written": 0,
                "names_written": names_written,
                "current": 1,
                "total": 1,
                "message": f"已解析 {names_written} 个发布者名字",
            }

        ids = (
            contract_ids
            if contract_ids is not None
            else getcontracts.list_contracts_needing_items(region_id, contract_type, limit=limit)
        )
        if not ids:
            msg = f"已解析 {names_written} 个发布者名字" if names_written else "没有待补齐的合同"
            return {"written": 0, "names_written": names_written, "current": 0, "total": 0, "message": msg}

        total = len(ids)
        update_state(current=0, total=total, message=f"正在补齐 {total:,} 份合同物品...")
        report(0, total, f"正在补齐 {total:,} 份合同物品...")

        def _on_progress(done: int, tot: int) -> None:
            msg = f"物品补齐中... {done:,} / {tot:,}"
            update_state(current=done, total=tot, message=msg)
            report(done, tot, msg)

        written = int(getcontracts.run_items_fill(ids, progress_cb=_on_progress, should_stop=stopped))
        parts = ["已取消" if token.cancelled else "补齐完成", f"写入 {written:,} 条物品"]
        if names_written:
            parts.append(f"解析 {names_written:,} 个发布者名字")
        return {
            "written": written,
            "names_written": names_written,
            "total": total,
            "message": "，".join(parts),
        }

    state = _task_tracker.start(
        kind="fill_items",
        title=f"补齐星域 {region_id} 合同物品 ({contract_type})",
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
    default_note = str(payload.get("note") or (f"来自合同 #{contract_id}" if contract_id else ""))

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
        raise HTTPException(status_code=400, detail="请至少提供一个有效的 type_id")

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
        raise HTTPException(status_code=400, detail=f"不支持的 jump_mode: {jump_mode}")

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
        region_label = contract_service.region_name(rid)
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
        region_label = contract_service.region_name(single_rid) if single_rid is not None else "全部星域"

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

    for r in rows:
        tid = int(r.get("type_id") or 0)
        info = meta.get(tid, {})
        zh = str(r.get("zh_name") or info.get("zh_name") or "")
        en = str(r.get("en_name") or info.get("en_name") or "")
        qty = int(r.get("quantity") or 0)
        unit_price = price_map.get(tid)
        is_bpc = bool(r.get("is_blueprint_copy"))
        subtotal = (float(unit_price) * qty) if unit_price is not None and unit_price > 0 else None

        r["name"] = zh or en or str(tid)
        r["zh_name"] = zh
        r["en_name"] = en
        r["icon_url"] = _icon_url(tid)
        r["volume"] = float(info.get("volume") or 0.0)
        r["is_blueprint_copy"] = 1 if is_bpc else 0
        r["is_included"] = 1 if r.get("is_included", True) else 0
        r["material_efficiency"] = int(r.get("material_efficiency") or 0)
        r["time_efficiency"] = int(r.get("time_efficiency") or 0)
        r["runs"] = int(r.get("runs") or 1) if is_bpc else None
        r["unit_price"] = float(unit_price) if unit_price is not None and unit_price > 0 else None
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


# ═══════════════════════════════════════════════════════════
#  贸易市场树 & 跨区套利排行（对齐 QML TradePage 12 列）
# ═══════════════════════════════════════════════════════════


@router.get("/trade/market-tree")
def get_trade_market_tree() -> dict[str, Any]:
    """返回完整市场分类树节点与顶层分类下拉选项（同源于 `reference.db.market_tree`）。"""
    nodes = market_browser_service.fetch_market_tree()
    items = [
        {
            "id": int(n["id"]),
            "parent_id": int(n["p"]) if n.get("p") is not None else None,
            "name": str(n.get("n") or n["id"]),
        }
        for n in nodes
    ]
    categories = [{"id": 0, "name": "全部品类"}] + [
        {"id": it["id"], "name": it["name"]} for it in items if it["parent_id"] is None
    ]
    return {"items": items, "categories": categories}


def _parse_group_ids(group_id: int | None, group_ids: str) -> list[int] | None:
    parsed: list[int] = []
    if group_id is not None and group_id > 0:
        parsed.append(int(group_id))
    for part in group_ids.split(","):
        text = part.strip()
        if text.isdigit() and int(text) > 0:
            parsed.append(int(text))
    return sorted(set(parsed)) if parsed else None


@router.get("/trade/rank")
def trade_rank(
    src_region: str = "Jita",
    dst_region: str = "Amarr",
    from_side: str = "sell",
    to_side: str = "buy",
    group_id: int | None = None,
    group_ids: str = "",
    min_profit: float = 0.0,
    min_margin: float = 0.0,
    hide_unprofitable: bool = True,
    min_liquidity: int = Query(default=1, ge=0),
    change_days: int = Query(default=7, ge=1, le=90),
    category: str = "",
    q: str = "",
    sort_by: str = "pm3",
    sort_desc: bool = True,
    limit: int = Query(default=500, ge=1, le=20000),
) -> dict[str, Any]:
    """跨贸易中心全品类套利价差排行（复用 `fetch_cross_region_spread` + 挂单变化 + 7 日成交量）。"""
    side_a = _validate_side(from_side, "from_side")
    side_b = _validate_side(to_side, "to_side")
    src_id = _resolve_hub_region_id(src_region)
    dst_id = _resolve_hub_region_id(dst_region)
    resolved_group_ids = _parse_group_ids(group_id, group_ids)

    raw_rows = market_browser_service.fetch_cross_region_spread(
        src_id,
        dst_id,
        side_a=side_a,
        side_b=side_b,
        group_ids=resolved_group_ids,
    )
    total_raw = len(raw_rows)

    kw = q.strip().lower()
    cat = category.strip()
    filtered_rows: list[dict[str, Any]] = []
    for r in raw_rows:
        spread = float(r.get("spread") or 0.0)
        pa = float(r.get("pa") or 0.0)
        va = int(r.get("va") or 0)
        vb = int(r.get("vb") or 0)
        if hide_unprofitable and spread <= 0:
            continue
        if min_profit and spread < min_profit:
            continue
        if min_liquidity > 0 and min(va, vb) < min_liquidity:
            continue
        margin_pct = (spread / pa * 100.0) if pa > 0 else 0.0
        if min_margin > 0 and margin_pct < min_margin:
            continue
        if kw:
            zh = str(r.get("z") or "").lower()
            en = str(r.get("e") or "").lower()
            if kw not in zh and kw not in en and kw != str(r["id"]):
                continue
        r["margin_pct"] = margin_pct
        filtered_rows.append(r)

    categories_set: set[str] = set()
    if cat and filtered_rows:
        fids = [int(r["id"]) for r in filtered_rows]
        info_rows = get_db().query_by_ids(
            "ref",
            "SELECT type_id, zh_group_name FROM item WHERE type_id IN ({placeholders})",
            fids,
        )
        cat_map = {int(i["type_id"]): str(i["zh_group_name"] or "") for i in info_rows}
        next_rows: list[dict[str, Any]] = []
        for r in filtered_rows:
            grp_name = cat_map.get(int(r["id"]), "")
            if grp_name:
                categories_set.add(grp_name)
            r["category"] = grp_name
            if grp_name == cat:
                next_rows.append(r)
        filtered_rows = next_rows

    if filtered_rows:
        order_change = market_browser_service.fetch_hub_order_change(dst_id, days=change_days)
        row_ids = [int(r["id"]) for r in filtered_rows]
        vol_a_map = get_history_summary(row_ids, region_id=src_id, days=change_days)
        vol_b_map = get_history_summary(row_ids, region_id=dst_id, days=change_days)
        for r in filtered_rows:
            tid = int(r["id"])
            chg_info = order_change.get(tid)
            r["chg"] = chg_info["per_day"] if chg_info else None
            r["chg_days"] = int(chg_info["days"]) if chg_info else 0
            va_info = vol_a_map.get(tid)
            vb_info = vol_b_map.get(tid)
            r["vola"] = va_info["vol"] if va_info else None
            r["volb"] = vb_info["vol"] if vb_info else None

    sort_key = sort_by if sort_by in _TRADE_SORT_KEYS else "pm3"
    sort_alias = {
        "src_price": "pa",
        "dst_price": "pb",
        "volume": "v",
        "name": "z",
        "en_name": "e",
    }.get(sort_key, sort_key)

    if sort_alias in _TRADE_SORT_STR_KEYS:
        filtered_rows.sort(key=lambda r: str(r.get(sort_alias) or ""), reverse=sort_desc)
    else:
        filtered_rows.sort(
            key=lambda r: float(v) if isinstance((v := r.get(sort_alias)), int | float) else _SORT_NONE,
            reverse=sort_desc,
        )

    total_filtered = len(filtered_rows)
    selected_rows = filtered_rows[:limit]

    if not cat and selected_rows:
        sids = [int(r["id"]) for r in selected_rows]
        info_rows = get_db().query_by_ids(
            "ref",
            "SELECT type_id, zh_group_name FROM item WHERE type_id IN ({placeholders})",
            sids,
        )
        cat_map = {int(i["type_id"]): str(i["zh_group_name"] or "") for i in info_rows}
        for r in selected_rows:
            grp_name = cat_map.get(int(r["id"]), "")
            if grp_name:
                categories_set.add(grp_name)
            r["category"] = grp_name

    out: list[dict[str, Any]] = []
    for r in selected_rows:
        tid = int(r["id"])
        zh = str(r.get("z") or "")
        en = str(r.get("e") or "")
        pa = float(r.get("pa") or 0.0)
        pb = float(r.get("pb") or 0.0)
        spread = float(r.get("spread") or 0.0)
        vol = float(r.get("v") or 0.0)
        pm3 = r.get("pm3")
        out.append(
            {
                "id": tid,
                "type_id": tid,
                "icon_url": _icon_url(tid),
                "z": zh,
                "e": en,
                "name": zh or en or str(tid),
                "en_name": en,
                "category": str(r.get("category") or ""),
                "pa": pa,
                "pb": pb,
                "src_price": pa,
                "dst_price": pb,
                "spread": spread,
                "margin_pct": round(float(r.get("margin_pct") or 0.0), 2),
                "v": vol,
                "volume": vol,
                "pm3": float(pm3) if isinstance(pm3, int | float) else None,
                "chg": float(r["chg"]) if isinstance(r.get("chg"), int | float) else None,
                "chg_days": int(r.get("chg_days") or 0),
                "vola": float(r["vola"]) if isinstance(r.get("vola"), int | float) else None,
                "volb": float(r["volb"]) if isinstance(r.get("volb"), int | float) else None,
                "va": int(r.get("va") or 0),
                "vb": int(r.get("vb") or 0),
            }
        )

    raw_fetch_times = market_browser_service.fetch_hub_fetch_time([src_id, dst_id])
    fetch_times = {_HUB_BY_RID.get(rid, str(rid)): ts for rid, ts in raw_fetch_times.items()}

    return {
        "src_region": src_region,
        "dst_region": dst_region,
        "src_region_id": src_id,
        "dst_region_id": dst_id,
        "from_side": side_a,
        "to_side": side_b,
        "hide_unprofitable": hide_unprofitable,
        "min_liquidity": min_liquidity,
        "change_days": change_days,
        "sort_by": sort_alias,
        "sort_desc": sort_desc,
        "total_raw": total_raw,
        "total_filtered": total_filtered,
        "items": out,
        "categories": sorted(categories_set),
        "fetch_times": fetch_times,
    }


# ═══════════════════════════════════════════════════════════
#  贸易购物车（增删改清空均发布 SSE trade_cart_changed）
# ═══════════════════════════════════════════════════════════


@router.get("/trade/cart")
def get_trade_cart() -> dict[str, Any]:
    """读取贸易购物车全部条目与汇总统计。"""
    _cart.load()
    return _serialize_cart()


@router.post("/trade/cart/items")
def add_trade_cart_item(payload: dict[str, Any]) -> dict[str, Any]:
    """向贸易购物车新增条目并落盘（兼容简洁字段与 v1 排行字段）。"""
    _cart.load()
    if "id" in payload and "from_hub" in payload:
        row = payload
    else:
        src_price = float(payload.get("buy_price", payload.get("price_a", payload.get("pa", 0.0))) or 0.0)
        dst_price = float(payload.get("sell_price", payload.get("price_b", payload.get("pb", 0.0))) or 0.0)
        spread = float(payload.get("spread", dst_price - src_price) or 0.0)
        row = {
            "id": int(payload.get("type_id") or payload.get("id") or 0),
            "z": str(payload.get("name") or payload.get("zh") or payload.get("z") or ""),
            "e": str(payload.get("en_name") or payload.get("en") or payload.get("e") or ""),
            "from_hub": str(payload.get("src_region") or payload.get("from_hub") or "Jita"),
            "from_mode": str(payload.get("from_mode") or "sell"),
            "to_hub": str(payload.get("dst_region") or payload.get("to_hub") or "Amarr"),
            "to_mode": str(payload.get("to_mode") or "buy"),
            "pa": src_price,
            "pb": dst_price,
            "spread": spread,
            "v": float(payload.get("volume") or payload.get("v") or 0.0),
        }
    ok, msg = _cart.add(row)
    if ok and "qty" in payload:
        req_qty = max(1, int(payload.get("qty") or 1))
        if req_qty > 1:
            target_tid = int(row["id"])
            target_from_hub = str(row.get("from_hub") or "")
            target_to_hub = str(row.get("to_hub") or "")
            target_from_mode = str(row.get("from_mode") or "sell")
            target_to_mode = str(row.get("to_mode") or "buy")
            groups = _cart.groups()
            matched = False
            for gi, grp in enumerate(groups):
                for ri, r in enumerate(grp.get("rows") or []):
                    raw = r.get("item") or {}
                    if (
                        int(raw.get("type_id") or 0) == target_tid
                        and str(raw.get("from_hub") or "") == target_from_hub
                        and str(raw.get("to_hub") or "") == target_to_hub
                        and str(raw.get("from_mode") or "sell") == target_from_mode
                        and str(raw.get("to_mode") or "buy") == target_to_mode
                    ):
                        _cart.set_qty(gi, ri, max(int(raw.get("qty") or 1), req_qty))
                        matched = True
                        break
                if matched:
                    break
    if ok:
        publish_event("trade_cart_changed", {"action": "add", "type_id": int(row.get("id") or 0)})
    return {"ok": ok, "message": msg, **_serialize_cart()}


@router.patch("/trade/cart/items")
def patch_trade_cart_item(payload: dict[str, Any]) -> dict[str, Any]:
    """修改贸易购物车条目数量或切换/设置 purchased 状态。"""
    _cart.load()
    gi = payload.get("group_index")
    ri = payload.get("row_index")
    if gi is None or ri is None:
        raise HTTPException(status_code=400, detail="请提供 group_index 与 row_index")
    gi_int, ri_int = int(gi), int(ri)
    changed = False
    if "qty" in payload and payload["qty"] is not None:
        changed = _cart.set_qty(gi_int, ri_int, int(payload["qty"])) or changed
    if payload.get("toggle_purchased"):
        changed = _cart.toggle_purchased(gi_int, ri_int) or changed
    elif "purchased" in payload:
        item = _cart.locate(gi_int, ri_int)
        if item is not None and bool(item.get("purchased")) != bool(payload["purchased"]):
            changed = _cart.toggle_purchased(gi_int, ri_int) or changed
    if not changed and _cart.locate(gi_int, ri_int) is None:
        raise HTTPException(status_code=404, detail="购物车条目不存在")
    if changed:
        publish_event("trade_cart_changed", {"action": "patch", "group_index": gi_int, "row_index": ri_int})
    return {"ok": True, "changed": changed, **_serialize_cart()}


@router.delete("/trade/cart/items")
def delete_trade_cart_item(
    group_index: int = Query(..., ge=0),
    row_index: int = Query(..., ge=0),
) -> dict[str, Any]:
    """删除贸易购物车中的单条记录。"""
    _cart.load()
    removed_name = _cart.remove(group_index, row_index)
    if removed_name is None:
        raise HTTPException(status_code=404, detail="购物车条目不存在")
    publish_event("trade_cart_changed", {"action": "delete", "removed": removed_name})
    return {"ok": True, "removed": removed_name, **_serialize_cart()}


@router.delete("/trade/cart/purchased")
def clear_purchased_cart_items() -> dict[str, Any]:
    """清理贸易购物车中已标记购买的条目。"""
    _cart.load()
    removed = _cart.clear_purchased()
    if removed > 0:
        publish_event("trade_cart_changed", {"action": "clear_purchased", "removed_count": removed})
    return {"ok": True, "removed_count": removed, **_serialize_cart()}
