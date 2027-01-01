"""ESI 工业产线与本地计划绑定只读查询及表保障叶模块（零循环依赖）。"""

from __future__ import annotations

import json
from typing import Any

from core.constants import PLAN_RUNNING_STATUSES
from core.container import get_container
from core.logger import log
from services.infra.schema_migrations_user_late import ESI_INDUSTRY_JOBS_SQL, PLAN_ESI_JOB_BINDINGS_SQL

_ACTIVITY_KEY_TO_ID: dict[str, int] = {
    "manufacturing": 1,
    "research_time": 3,
    "researching_time_efficiency": 3,
    "research_material": 4,
    "researching_material_efficiency": 4,
    "copying": 5,
    "invention": 8,
    "reaction": 9,
}


def ensure_tables(conn: Any = None) -> None:
    """幂等确保 `esi_industry_jobs` 与 `plan_esi_job_bindings` 表存在。"""
    if conn is not None:
        conn.execute(ESI_INDUSTRY_JOBS_SQL)
        conn.execute(PLAN_ESI_JOB_BINDINGS_SQL)
        return
    with get_container().db.connect("user") as owned:
        owned.execute(ESI_INDUSTRY_JOBS_SQL)
        owned.execute(PLAN_ESI_JOB_BINDINGS_SQL)
        owned.commit()


def _plan_activity_id(plan: dict[str, Any]) -> int:
    """将本地计划 activity/category 映射为 ESI activity_id。"""
    act = str(plan.get("activity") or "").strip().lower()
    if act in _ACTIVITY_KEY_TO_ID:
        return _ACTIVITY_KEY_TO_ID[act]
    cat = str(plan.get("category") or "").strip().lower()
    if cat == "reaction":
        return 9
    return 1


def _norm_activity_bucket(activity_id: int) -> int:
    """将反应类 activity_id (9/11) 统一归并到 9。"""
    return 9 if activity_id in (9, 11) else activity_id


def load_local_plans_for_reconcile(*, include_pending: bool = True) -> list[dict[str, Any]]:
    """读取本地 `production_plans`（含 `in_progress`/`running`/`ready` 及可选 `pending`）。"""
    statuses = (*PLAN_RUNNING_STATUSES, "ready") + (("pending",) if include_pending else ())
    ph = ",".join("?" for _ in statuses)
    try:
        rows = get_container().db.query_all(
            "user",
            f"SELECT id, product_type_id, product_name, runs, parallels, char_name, status, activity, "
            f"started_at, calculated_time, mat_hangar_id, deposit_hangar_id "
            f"FROM production_plans WHERE LOWER(COALESCE(status, '')) IN ({ph})",
            statuses,
        )
        return [dict(r) for r in rows]
    except Exception:
        try:
            rows = get_container().db.query_all(
                "user",
                f"SELECT id, product_type_id, product_name, runs, parallels, char_name, status, activity, started_at, calculated_time "
                f"FROM production_plans WHERE LOWER(COALESCE(status, '')) IN ({ph})",
                statuses,
            )
            return [dict(r) for r in rows]
        except Exception:
            log.debug("读取本地工业计划失败", exc_info=True)
            return []


def load_plan_match_hints(plans: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    """为本地计划推导 ESI 匹配提示（来源偏好、建筑 ID 与已绑定蓝图实体 ID）。"""
    plan_ids = [int(p["id"]) for p in plans if p.get("id") and int(p["id"]) > 0]
    if not plan_ids:
        return {}
    hints: dict[int, dict[str, Any]] = {
        pid: {"preferred_source": None, "preferred_location_id": None, "bound_bp_ids": set()} for pid in plan_ids
    }
    hangar_ids = {
        int(hid) for p in plans for hid in (p.get("mat_hangar_id"), p.get("deposit_hangar_id")) if hid and int(hid) > 0
    }
    try:
        with get_container().db.connect("user") as conn:
            tables = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            hangar_meta: dict[int, tuple[str | None, int | None]] = {}
            if hangar_ids and "hangars" in tables:
                cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(hangars)").fetchall()}
                if "esi_binding" in cols:
                    hph = ",".join("?" for _ in hangar_ids)
                    for hid_raw, raw_bind in conn.execute(
                        f"SELECT id, esi_binding FROM hangars WHERE id IN ({hph})",
                        tuple(sorted(hangar_ids)),
                    ).fetchall():
                        if not raw_bind:
                            continue
                        try:
                            b = json.loads(str(raw_bind)) if isinstance(raw_bind, str) else dict(raw_bind)
                        except (TypeError, ValueError):
                            continue
                        mode = str(b.get("mode") or "").strip().lower()
                        pref_src = mode if mode in ("corp", "personal") else None
                        loc_raw = b.get("location_id")
                        pref_loc = int(loc_raw) if loc_raw and str(loc_raw).isdigit() and int(loc_raw) > 0 else None
                        hangar_meta[int(hid_raw)] = (pref_src, pref_loc)
            for p in plans:
                pid = int(p.get("id") or 0)
                if pid not in hints:
                    continue
                for hid_raw in (p.get("mat_hangar_id"), p.get("deposit_hangar_id")):
                    if not hid_raw or int(hid_raw) <= 0:
                        continue
                    meta = hangar_meta.get(int(hid_raw))
                    if not meta:
                        continue
                    if hints[pid]["preferred_source"] is None and meta[0] is not None:
                        hints[pid]["preferred_source"] = meta[0]
                    if hints[pid]["preferred_location_id"] is None and meta[1] is not None:
                        hints[pid]["preferred_location_id"] = meta[1]

            if "plan_blueprint_bindings" in tables:
                pph = ",".join("?" for _ in plan_ids)
                if "user_blueprints" in tables:
                    ub_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(user_blueprints)").fetchall()}
                    if "esi_item_id" in ub_cols:
                        for pid_raw, bp_id, esi_item_id in conn.execute(
                            f"SELECT b.plan_id, b.blueprint_id, ub.esi_item_id "
                            f"FROM plan_blueprint_bindings b "
                            f"LEFT JOIN user_blueprints ub ON ub.id = b.blueprint_id "
                            f"WHERE b.plan_id IN ({pph})",
                            tuple(plan_ids),
                        ).fetchall():
                            h = hints.get(int(pid_raw))
                            if h is None:
                                continue
                            if esi_item_id and int(esi_item_id) > 0:
                                h["bound_bp_ids"].add(int(esi_item_id))
                            elif bp_id and int(bp_id) > 0:
                                h["bound_bp_ids"].add(int(bp_id))
                    else:
                        for pid_raw, bp_id in conn.execute(
                            f"SELECT plan_id, blueprint_id FROM plan_blueprint_bindings WHERE plan_id IN ({pph})",
                            tuple(plan_ids),
                        ).fetchall():
                            h = hints.get(int(pid_raw))
                            if h is not None and bp_id and int(bp_id) > 0:
                                h["bound_bp_ids"].add(int(bp_id))
    except Exception:
        log.debug("读取计划 ESI 匹配提示失败，降级为空提示", exc_info=True)
    return hints


def load_bindings_map(*, active_only: bool = True) -> dict[int, dict[str, Any]]:
    """返回 `{job_id: {plan_id, bind_mode}}`；`active_only=True` 时过滤已 `delivered` 的历史绑定。"""
    try:
        ensure_tables()
        if active_only:
            rows = get_container().db.query_all(
                "user",
                """SELECT b.plan_id, b.job_id, b.bind_mode
                   FROM plan_esi_job_bindings b
                   LEFT JOIN esi_industry_jobs j ON j.job_id = b.job_id
                   WHERE j.job_id IS NULL OR LOWER(COALESCE(j.status, '')) IN ('active', 'ready')""",
            )
        else:
            rows = get_container().db.query_all("user", "SELECT plan_id, job_id, bind_mode FROM plan_esi_job_bindings")
        return {
            int(r["job_id"]): {"plan_id": int(r["plan_id"]), "bind_mode": str(r["bind_mode"] or "auto")} for r in rows
        }
    except Exception:
        log.debug("读取 plan_esi_job_bindings 失败", exc_info=True)
        return {}


def load_cached_esi_jobs_for_occupancy(*, include_corp: bool = True) -> list[dict[str, Any]]:
    """只读读取本地 `esi_industry_jobs` 快照中的 active/ready 记录。"""
    try:
        ensure_tables()
        if include_corp:
            rows = get_container().db.query_all(
                "user",
                "SELECT * FROM esi_industry_jobs WHERE status IN ('active', 'ready')",
            )
        else:
            rows = get_container().db.query_all(
                "user",
                "SELECT * FROM esi_industry_jobs WHERE status IN ('active', 'ready') AND source = 'personal'",
            )
        return [dict(r) for r in rows]
    except Exception:
        log.debug("读取本地 esi_industry_jobs 快照失败", exc_info=True)
        return []


__all__ = [
    "_ACTIVITY_KEY_TO_ID",
    "_norm_activity_bucket",
    "_plan_activity_id",
    "ensure_tables",
    "load_bindings_map",
    "load_cached_esi_jobs_for_occupancy",
    "load_local_plans_for_reconcile",
    "load_plan_match_hints",
]
