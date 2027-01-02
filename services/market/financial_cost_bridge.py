"""本地工业/库存成本与长期财务账本之间的双向桥接服务。"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any

from core.container import get_container
from core.logger import log
from core.sql_utils import chunked, in_placeholders
from services.infra.schema_migrations_financial_ledger import FINANCIAL_LEDGER_DDL_STATEMENTS
from services.storage import hangar_service

LOCAL_PLAN_SOURCE_KIND = "local_plan_output"
LOCAL_OPENING_SOURCE_KIND = "local_inventory_opening"


def _ensure_ledger_tables(conn: sqlite3.Connection) -> None:
    """幂等确保财务账本表存在（零 ESI 模块依赖，避免循环导入）。"""
    for stmt in FINANCIAL_LEDGER_DDL_STATEMENTS:
        conn.execute(stmt)


def is_esi_bound_hangar(hangar_id: int | None) -> bool:
    """判断指定机库是否绑定了 ESI 实盘（personal/corp）；读取异常时保守返回 False。"""
    if not hangar_id or int(hangar_id) <= 0:
        return False
    try:
        binding = hangar_service.get_hangar_esi_binding(int(hangar_id))
        mode = str((binding or {}).get("mode") or "manual").strip().lower()
        return mode in ("personal", "corp")
    except Exception:
        log.debug("读取机库 ESI 绑定状态失败 hangar_id=%s", hangar_id, exc_info=True)
        return False


def _invalidate_ledger_cache_safe() -> None:
    try:
        from core.cache_generation import run_cache_invalidators

        run_cache_invalidators()
    except Exception:
        log.debug("失效财务账本缓存跳过", exc_info=True)


def record_local_plan_cost_lot(
    conn: sqlite3.Connection,
    *,
    plan_id: int,
    product_type_id: int,
    quantity: float,
    unit_cost: float,
    installation_fee: float = 0.0,
    occurred_at: str | None = None,
    owner_type: str = "local",
    owner_id: int = 0,
    invalidate_cache: bool = True,
) -> bool:
    """将本地生产计划完工成品成本幂等写入 `cost_lot_entries`（与调用方同事务）。"""
    pid = int(plan_id or 0)
    tid = int(product_type_id or 0)
    qty = float(quantity or 0.0)
    cost = float(unit_cost or 0.0)
    if pid <= 0 or tid <= 0 or qty <= 0 or cost <= 0:
        return False
    iso = str(occurred_at or "").strip() or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    fee = max(0.0, float(installation_fee or 0.0))
    eff_owner_type = str(owner_type or "local").strip() or "local"
    eff_owner_id = int(owner_id or 0)
    try:
        _ensure_ledger_tables(conn)
        conn.execute(
            """
            INSERT INTO cost_lot_entries (
                owner_type, owner_id, type_id, quantity, unit_cost,
                manual_unit_cost, source_kind, source_ref_id,
                included_job_tax, cost_basis, is_ignored, occurred_at
            ) VALUES (?, ?, ?, ?, ?, NULL, ?, ?, ?, 'actual', 0, ?)
            ON CONFLICT(source_kind, owner_type, owner_id, source_ref_id, type_id) DO UPDATE SET
                quantity = excluded.quantity,
                unit_cost = excluded.unit_cost,
                included_job_tax = excluded.included_job_tax,
                cost_basis = excluded.cost_basis,
                is_ignored = 0,
                occurred_at = excluded.occurred_at
            """,
            (eff_owner_type, eff_owner_id, tid, qty, round(cost, 4), LOCAL_PLAN_SOURCE_KIND, pid, round(fee, 2), iso),
        )
    except Exception:
        log.warning("写入本地计划成本批次失败 plan_id=%s type_id=%s", pid, tid, exc_info=True)
        return False
    if invalidate_cache:
        _invalidate_ledger_cache_safe()
    return True


def lookup_ledger_unit_costs(type_ids: set[int]) -> dict[int, float]:
    """批量查询财务账本成本池与买单归档的加权均价，返回 `{type_id: avg_unit_cost}`（仅正数）。"""
    clean_ids = sorted({int(tid) for tid in type_ids if int(tid or 0) > 0})
    if not clean_ids:
        return {}
    result: dict[int, float] = {}
    try:
        with get_container().db.connect("user") as conn:
            has_lots = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cost_lot_entries'"
            ).fetchone()
            if has_lots:
                for batch in chunked(clean_ids, 400):
                    marks = in_placeholders(len(batch))
                    rows = conn.execute(
                        f"""
                        SELECT type_id,
                               SUM(quantity * COALESCE(manual_unit_cost, unit_cost)),
                               SUM(quantity)
                        FROM cost_lot_entries
                        WHERE type_id IN ({marks})
                          AND quantity > 0
                          AND is_ignored = 0
                          AND COALESCE(manual_unit_cost, unit_cost) > 0
                        GROUP BY type_id
                        """,
                        tuple(batch),
                    ).fetchall()
                    for tid, total_cost, total_qty in rows:
                        q = float(total_qty or 0.0)
                        c = float(total_cost or 0.0)
                        if q > 0 and c > 0:
                            result[int(tid)] = round(c / q, 4)

            missing = [tid for tid in clean_ids if tid not in result]
            if not missing:
                return result
            has_tx = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='wallet_transactions_archive'"
            ).fetchone()
            if has_tx:
                for batch in chunked(missing, 400):
                    marks = in_placeholders(len(batch))
                    rows = conn.execute(
                        f"""
                        SELECT type_id,
                               SUM(quantity * unit_price),
                               SUM(quantity)
                        FROM wallet_transactions_archive
                        WHERE type_id IN ({marks})
                          AND is_buy = 1
                          AND is_ignored = 0
                          AND quantity > 0
                          AND unit_price > 0
                        GROUP BY type_id
                        """,
                        tuple(batch),
                    ).fetchall()
                    for tid, total_cost, total_qty in rows:
                        q = float(total_qty or 0.0)
                        c = float(total_cost or 0.0)
                        if q > 0 and c > 0:
                            result[int(tid)] = round(c / q, 4)
    except Exception:
        log.debug("批量查询财务账本单位成本失败，返回已命中部分", exc_info=True)
    return result


def _opening_occurred_at(conn: sqlite3.Connection) -> str:
    """计算期初成本批次时间戳：取最早卖出交易前 1 秒，无卖出记录则取当前 UTC ISO。"""
    try:
        row = conn.execute(
            "SELECT MIN(date_iso) FROM wallet_transactions_archive WHERE is_buy = 0 AND date_iso != ''"
        ).fetchone()
        raw = str(row[0] or "").strip() if row and row[0] else ""
        if raw:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return (dt - timedelta(seconds=1)).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        log.debug("解析最早卖出日期失败，期初时间戳回退当前 UTC", exc_info=True)
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def import_local_inventory_opening_lots(
    hangar_ids: list[int] | None = None,
    *,
    owner_type: str = "local",
    owner_id: int = 0,
) -> dict[str, Any]:
    """将本地机库中存量且带正成本的物品按跨机库加权均价幂等导入账本期初成本池。"""
    clean_hids = [int(h) for h in (hangar_ids or []) if int(h or 0) > 0]
    eff_owner_type = str(owner_type or "local").strip() or "local"
    eff_owner_id = int(owner_id or 0)
    with get_container().db.connect("user") as conn:
        _ensure_ledger_tables(conn)
        has_inv = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='inventory_items'").fetchone()
        if not has_inv:
            return {"ok": True, "imported": 0, "occurred_at": ""}

        if clean_hids:
            marks = in_placeholders(len(clean_hids))
            rows = conn.execute(
                f"""
                SELECT type_id, SUM(quantity * cost_price), SUM(quantity)
                FROM inventory_items
                WHERE hangar_id IN ({marks}) AND quantity > 0 AND cost_price > 0
                GROUP BY type_id
                """,
                tuple(clean_hids),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT type_id, SUM(quantity * cost_price), SUM(quantity)
                FROM inventory_items
                WHERE quantity > 0 AND cost_price > 0
                GROUP BY type_id
                """
            ).fetchall()

        occurred_at = _opening_occurred_at(conn)
        params: list[tuple[Any, ...]] = []
        for tid, total_cost, total_qty in rows:
            t_id = int(tid or 0)
            q = float(total_qty or 0.0)
            c = float(total_cost or 0.0)
            if t_id <= 0 or q <= 0 or c <= 0:
                continue
            avg_cost = round(c / q, 4)
            params.append((eff_owner_type, eff_owner_id, t_id, q, avg_cost, LOCAL_OPENING_SOURCE_KIND, occurred_at))

        if params:
            conn.executemany(
                """
                INSERT INTO cost_lot_entries (
                    owner_type, owner_id, type_id, quantity, unit_cost,
                    manual_unit_cost, source_kind, source_ref_id,
                    included_job_tax, cost_basis, is_ignored, occurred_at
                ) VALUES (?, ?, ?, ?, ?, NULL, ?, 0, 0, 'actual', 0, ?)
                ON CONFLICT(source_kind, owner_type, owner_id, source_ref_id, type_id) DO UPDATE SET
                    quantity = excluded.quantity,
                    unit_cost = excluded.unit_cost,
                    is_ignored = 0,
                    occurred_at = excluded.occurred_at
                """,
                params,
            )
            conn.commit()

    if params:
        _invalidate_ledger_cache_safe()
    return {"ok": True, "imported": len(params), "occurred_at": occurred_at}


def clear_local_inventory_opening_lots() -> dict[str, Any]:
    """一键撤回由 `import_local_inventory_opening_lots` 导入的全部期初成本批次。"""
    with get_container().db.connect("user") as conn:
        _ensure_ledger_tables(conn)
        cur = conn.execute(
            "DELETE FROM cost_lot_entries WHERE source_kind = ?",
            (LOCAL_OPENING_SOURCE_KIND,),
        )
        removed = int(cur.rowcount or 0)
        conn.commit()
    if removed > 0:
        _invalidate_ledger_cache_safe()
    return {"ok": True, "removed": removed}
