"""选品持仓与挂单感知索引服务：聚合库存、在售挂单、在买挂单与在产数量（带短时缓存与事件失效）。"""

from __future__ import annotations

import threading
import time
from typing import Any

from core.cache_generation import register_cache_invalidator
from core.container import get_container
from core.logger import log
from services.infra import user_settings
from services.infra.event_bus import EVENT_INVENTORY_CHANGED, EVENT_PLANS_CHANGED, get_event_bus

_CACHE_TTL_S = 30.0
_CACHE_LOCK = threading.Lock()
_CACHE_DATA: dict[int, dict[str, int]] | None = None
_CACHE_AT: float = 0.0
_ACTIVE_PLAN_STATUSES = ("in_progress", "running", "ready")


def _table_exists(conn: Any, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def _ensure_entry(bucket: dict[int, dict[str, int]], type_id: int) -> dict[str, int]:
    entry = bucket.get(type_id)
    if entry is None:
        entry = {
            "on_hand_qty": 0,
            "active_sell_qty": 0,
            "active_buy_qty": 0,
            "in_production_qty": 0,
        }
        bucket[type_id] = entry
    return entry


def invalidate_inventory_awareness_cache(*_args: Any, **_kwargs: Any) -> None:
    """清空选品持仓与挂单感知缓存（接入库存/计划变更事件与全局缓存失效中心）。"""
    global _CACHE_DATA, _CACHE_AT
    with _CACHE_LOCK:
        _CACHE_DATA = None
        _CACHE_AT = 0.0


def _compute_inventory_awareness() -> dict[int, dict[str, int]]:
    """从 `user.db` 实时聚合各物品库存、挂单余量与在产数量，避免计划与 ESI 产线双计。"""
    result: dict[int, dict[str, int]] = {}
    include_corp = bool(user_settings.get_include_corp_wallet())
    corp_hangar_ids: set[int] = set()
    if not include_corp:
        try:
            from services.storage import hangar_service

            for hid_str, binding in hangar_service.get_all_hangar_esi_bindings().items():
                if str((binding or {}).get("mode") or "") == "corp" and str(hid_str).isdigit():
                    corp_hangar_ids.add(int(hid_str))
        except Exception:
            log.debug("读取机库 ESI 绑定失败，跳过军团机库过滤", exc_info=True)

    db = get_container().db
    with db.connect("user") as conn:
        if _table_exists(conn, "inventory_items"):
            for row in conn.execute("SELECT hangar_id, type_id, quantity FROM inventory_items").fetchall():
                hid = int(row[0] or 0)
                tid = int(row[1] or 0)
                qty = int(row[2] or 0)
                if tid <= 0 or qty <= 0:
                    continue
                if not include_corp and hid in corp_hangar_ids:
                    continue
                _ensure_entry(result, tid)["on_hand_qty"] += qty

        if _table_exists(conn, "open_orders"):
            order_sql = (
                "SELECT type_id, COALESCE(is_buy, 0), COALESCE(volume_remain, 0) FROM open_orders"
                if include_corp
                else "SELECT type_id, COALESCE(is_buy, 0), COALESCE(volume_remain, 0) "
                "FROM open_orders WHERE COALESCE(is_corp, 0) = 0"
            )
            for row in conn.execute(order_sql).fetchall():
                tid = int(row[0] or 0)
                is_buy = int(row[1] or 0)
                remain = int(row[2] or 0)
                if tid <= 0 or remain <= 0:
                    continue
                field = "active_buy_qty" if is_buy else "active_sell_qty"
                _ensure_entry(result, tid)[field] += remain

        bound_job_ids: set[int] = set()
        if _table_exists(conn, "plan_esi_job_bindings"):
            for row in conn.execute("SELECT job_id FROM plan_esi_job_bindings").fetchall():
                if row[0] is not None:
                    bound_job_ids.add(int(row[0]))

        if _table_exists(conn, "production_plans"):
            from domain.research import SCIENCE_ACTIVITIES

            plan_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(production_plans)").fetchall()}
            ph = ",".join("?" for _ in _ACTIVE_PLAN_STATUSES)
            if "activity" in plan_cols:
                sci_ph = ",".join("?" for _ in SCIENCE_ACTIVITIES)
                plan_rows = conn.execute(
                    f"SELECT product_type_id, runs, parallels, COALESCE(NULLIF(activity, ''), 'manufacturing') "
                    f"FROM production_plans "
                    f"WHERE lower(COALESCE(status, '')) IN ({ph}) "
                    f"AND lower(COALESCE(NULLIF(activity, ''), 'manufacturing')) NOT IN ({sci_ph})",
                    (*_ACTIVE_PLAN_STATUSES, *sorted(SCIENCE_ACTIVITIES)),
                ).fetchall()
            else:
                plan_rows = conn.execute(
                    f"SELECT product_type_id, runs, parallels, 'manufacturing' "
                    f"FROM production_plans "
                    f"WHERE lower(COALESCE(status, '')) IN ({ph})",
                    _ACTIVE_PLAN_STATUSES,
                ).fetchall()
            out_qty_map: dict[tuple[int, str], int] = {}
            plan_pairs = {
                (int(r[0] or 0), str(r[3] or "manufacturing").lower()) for r in plan_rows if int(r[0] or 0) > 0
            }
            if plan_pairs:
                try:
                    from services.storage.blueprint_reader import get_blueprint_products

                    with db.connect("bp", "ref") as bp_conn:
                        for ptid, act in plan_pairs:
                            bp_info = get_blueprint_products(bp_conn, ptid, act)
                            if bp_info and int(bp_info[1] or 0) > 0:
                                out_qty_map[(ptid, act)] = int(bp_info[1])
                except Exception:
                    log.debug("批量读取蓝图单轮产出失败，回退 1", exc_info=True)
            for row in plan_rows:
                tid = int(row[0] or 0)
                runs = max(1, int(row[1] or 1))
                parallels = max(1, int(row[2] or 1))
                act = str(row[3] or "manufacturing").lower()
                if tid > 0:
                    per_run = out_qty_map.get((tid, act), 1)
                    _ensure_entry(result, tid)["in_production_qty"] += runs * parallels * per_run

        if _table_exists(conn, "esi_industry_jobs"):
            job_sql = (
                "SELECT job_id, product_type_id, blueprint_type_id, runs, activity_id "
                "FROM esi_industry_jobs WHERE lower(COALESCE(status, '')) IN ('active', 'ready')"
                if include_corp
                else "SELECT job_id, product_type_id, blueprint_type_id, runs, activity_id "
                "FROM esi_industry_jobs WHERE lower(COALESCE(status, '')) IN ('active', 'ready') "
                "AND COALESCE(source, 'personal') = 'personal'"
            )
            for row in conn.execute(job_sql).fetchall():
                jid = int(row[0] or 0)
                if jid in bound_job_ids:
                    continue
                act_id = int(row[4] or 1)
                if act_id not in (1, 9, 11):
                    continue
                tid = int(row[1] or row[2] or 0)
                runs = max(1, int(row[3] or 1))
                if tid > 0:
                    _ensure_entry(result, tid)["in_production_qty"] += runs

    return result


def get_inventory_awareness(*, force: bool = False) -> dict[int, dict[str, int]]:
    """返回 `{type_id: {on_hand_qty, active_sell_qty, active_buy_qty, in_production_qty}}` 映射。"""
    global _CACHE_DATA, _CACHE_AT
    now = time.monotonic()
    with _CACHE_LOCK:
        if not force and _CACHE_DATA is not None and (now - _CACHE_AT) < _CACHE_TTL_S:
            return {tid: dict(vals) for tid, vals in _CACHE_DATA.items()}
    fresh = _compute_inventory_awareness()
    with _CACHE_LOCK:
        _CACHE_DATA = fresh
        _CACHE_AT = now
    return {tid: dict(vals) for tid, vals in fresh.items()}


register_cache_invalidator(invalidate_inventory_awareness_cache)
get_event_bus().subscribe(EVENT_INVENTORY_CHANGED, invalidate_inventory_awareness_cache)
get_event_bus().subscribe(EVENT_PLANS_CHANGED, invalidate_inventory_awareness_cache)
