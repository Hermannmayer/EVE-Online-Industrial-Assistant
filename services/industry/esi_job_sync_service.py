"""ESI 工业产线落库同步、1:N 计划绑定、对账与同类折叠聚合服务。"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from core.constants import PLAN_RUNNING_STATUSES
from core.container import get_container
from core.logger import log
from services.esi import esi_oauth_service
from services.industry.esi_job_dedup import invalidate_installer_name_cache, resolve_installer_names
from services.infra import name_resolver
from services.infra.schema_migrations_user_late import ESI_INDUSTRY_JOBS_SQL, PLAN_ESI_JOB_BINDINGS_SQL

ACTIVITY_LABELS: dict[int, str] = {
    1: "制造",
    3: "TE研究",
    4: "ME研究",
    5: "拷贝",
    8: "发明",
    9: "反应",
    11: "反应",
}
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
_ACTIVITY_ID_TO_KEY: dict[int, str] = {
    1: "manufacturing",
    3: "research_time",
    4: "research_material",
    5: "copying",
    8: "invention",
    9: "reaction",
    11: "reaction",
}

__all__ = ["invalidate_installer_name_cache", "resolve_installer_names"]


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


def _parse_iso_utc(value: Any) -> datetime | None:
    s = str(value or "").strip()
    if not s:
        return None
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
    except ValueError:
        return None


def _format_remaining(seconds: int) -> str:
    sec = max(0, int(seconds))
    if sec <= 0:
        return "即将完成"
    days, rem = divmod(sec, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    parts: list[str] = []
    if days > 0:
        parts.append(f"{days}d")
    if hours > 0:
        parts.append(f"{hours}h")
    if days == 0 and minutes > 0:
        parts.append(f"{minutes}m")
    return " ".join(parts) if parts else "<1m"


def _resolve_type_names(type_ids: set[int]) -> dict[int, str]:
    clean = sorted(tid for tid in type_ids if tid > 0)
    if not clean:
        return {}
    try:
        conn = get_container().db.direct_connect("ref")
        try:
            return name_resolver.resolve_item_names_batch(conn, clean)
        finally:
            conn.close()
    except Exception:
        log.debug("解析工业产线物品名称失败", exc_info=True)
        return {}


def _plan_activity_id(plan: dict[str, Any]) -> int:
    act = str(plan.get("activity") or "").strip().lower()
    if act in _ACTIVITY_KEY_TO_ID:
        return _ACTIVITY_KEY_TO_ID[act]
    cat = str(plan.get("category") or "").strip().lower()
    if cat == "reaction":
        return 9
    return 1


def _norm_activity_bucket(activity_id: int) -> int:
    return 9 if activity_id in (9, 11) else activity_id


def load_local_plans_for_reconcile(*, include_pending: bool = True) -> list[dict[str, Any]]:
    """读取本地 `production_plans`（含 `in_progress`/`running`/`ready` 及可选 `pending`）。"""
    statuses = (*PLAN_RUNNING_STATUSES, "ready") + (("pending",) if include_pending else ())
    ph = ",".join("?" for _ in statuses)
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
            rows = get_container().db.query_all(
                "user", "SELECT plan_id, job_id, bind_mode FROM plan_esi_job_bindings"
            )
        return {
            int(r["job_id"]): {"plan_id": int(r["plan_id"]), "bind_mode": str(r["bind_mode"] or "auto")}
            for r in rows
        }
    except Exception:
        log.debug("读取 plan_esi_job_bindings 失败", exc_info=True)
        return {}


def bind_job_to_plan(plan_id: int, job_id: int, *, bind_mode: str = "manual") -> dict[str, Any]:
    """将指定 ESI job 绑定到本地计划（1:N，同一 job 仅归属一个计划）。"""
    now_iso = datetime.now(UTC).isoformat()
    with get_container().db.connect("user") as conn:
        ensure_tables(conn)
        conn.execute(
            """INSERT INTO plan_esi_job_bindings (plan_id, job_id, bind_mode, created_at)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(job_id) DO UPDATE SET plan_id = excluded.plan_id, bind_mode = excluded.bind_mode""",
            (int(plan_id), int(job_id), bind_mode, now_iso),
        )
        conn.commit()
    return {"ok": True, "plan_id": int(plan_id), "job_id": int(job_id), "bind_mode": bind_mode}


def unbind_job(job_id: int) -> dict[str, Any]:
    """解除指定 ESI job 与本地计划的绑定。"""
    with get_container().db.connect("user") as conn:
        ensure_tables(conn)
        cur = conn.execute("DELETE FROM plan_esi_job_bindings WHERE job_id = ?", (int(job_id),))
        conn.commit()
    return {"ok": True, "removed": int(cur.rowcount or 0), "job_id": int(job_id)}


def upsert_jobs_and_mark_delivered(jobs: list[dict[str, Any]], *, scope: str) -> None:
    """持久化本次抓取到的活跃产线，并将此前 active/ready 但未再出现的同范围记录标为 `delivered`。"""
    now_iso = datetime.now(UTC).isoformat()
    live_ids = {int(j["job_id"]) for j in jobs if int(j.get("job_id") or 0) > 0}
    with get_container().db.connect("user") as conn:
        ensure_tables(conn)
        for j in jobs:
            conn.execute(
                """INSERT INTO esi_industry_jobs
                   (job_id, source, character_id, installer_id, installer_name, corporation_id,
                    activity_id, blueprint_id, blueprint_type_id, product_type_id, runs, status,
                    start_date, end_date, facility_id, cost, synced_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(job_id) DO UPDATE SET
                     source=excluded.source,
                     installer_id=excluded.installer_id,
                     installer_name=excluded.installer_name,
                     corporation_id=excluded.corporation_id,
                     activity_id=excluded.activity_id,
                     blueprint_id=excluded.blueprint_id,
                     blueprint_type_id=excluded.blueprint_type_id,
                     product_type_id=excluded.product_type_id,
                     runs=excluded.runs,
                     status=excluded.status,
                     start_date=excluded.start_date,
                     end_date=excluded.end_date,
                     facility_id=excluded.facility_id,
                     cost=excluded.cost,
                     synced_at=excluded.synced_at""",
                (
                    int(j["job_id"]),
                    str(j.get("source") or "personal"),
                    j.get("character_id"),
                    j.get("installer_id"),
                    str(j.get("installer_name") or ""),
                    j.get("corporation_id"),
                    int(j.get("activity_id") or 0),
                    j.get("blueprint_id"),
                    int(j.get("blueprint_type_id") or 0),
                    int(j.get("product_type_id") or 0),
                    int(j.get("runs") or 1),
                    str(j.get("status") or "active"),
                    j.get("start_date"),
                    j.get("end_date"),
                    j.get("facility_id"),
                    j.get("cost"),
                    now_iso,
                ),
            )
        src_filter = "" if scope == "all" else "AND source = ?"
        params: tuple[Any, ...] = (now_iso,) if scope == "all" else (now_iso, scope)
        if live_ids:
            ph = ",".join("?" for _ in live_ids)
            conn.execute(
                f"UPDATE esi_industry_jobs SET status = 'delivered', synced_at = ? "
                f"WHERE status IN ('active', 'ready') {src_filter} AND job_id NOT IN ({ph})",
                (*params, *sorted(live_ids)),
            )
        else:
            conn.execute(
                f"UPDATE esi_industry_jobs SET status = 'delivered', synced_at = ? "
                f"WHERE status IN ('active', 'ready') {src_filter}",
                params,
            )
        conn.commit()


def auto_bind_matching_jobs(jobs: list[dict[str, Any]], local_plans: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    """按「角色优先 + `parallels` 配额」自动将属于本人的未绑定 ESI job 关联到运行中/待交付本地计划。"""
    bindings = load_bindings_map(active_only=True)
    active_plans = [p for p in local_plans if str(p.get("status") or "").lower() in (*PLAN_RUNNING_STATUSES, "ready")]
    used_by_plan: dict[int, int] = {}
    for b in bindings.values():
        pid_b = int(b["plan_id"])
        used_by_plan[pid_b] = used_by_plan.get(pid_b, 0) + 1

    plan_by_key: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for p in active_plans:
        pid = int(p.get("product_type_id") or 0)
        if pid > 0:
            plan_by_key.setdefault((pid, _norm_activity_bucket(_plan_activity_id(p))), []).append(p)
    new_pairs: list[tuple[int, int]] = []
    for j in jobs:
        if j.get("is_mine") is False:
            continue
        jid = int(j.get("job_id") or 0)
        if jid <= 0 or jid in bindings:
            continue
        pid = int(j.get("product_type_id") or j.get("blueprint_type_id") or 0)
        key = (pid, _norm_activity_bucket(int(j.get("activity_id") or 1)))
        candidates = plan_by_key.get(key) or []
        if not candidates:
            continue
        owner_hint = str(j.get("matched_local_char") or j.get("installer_name") or "").strip().lower()
        ordered = sorted(
            candidates,
            key=lambda p: (
                0 if owner_hint and str(p.get("char_name") or "").strip().lower() == owner_hint else 1,
                int(p["id"]),
            ),
        )
        chosen: dict[str, Any] | None = None
        for p in ordered:
            p_id = int(p["id"])
            quota = max(1, int(p.get("parallels") or 1))
            if used_by_plan.get(p_id, 0) < quota:
                chosen = p
                break
        if chosen is None:
            continue
        target_pid = int(chosen["id"])
        used_by_plan[target_pid] = used_by_plan.get(target_pid, 0) + 1
        new_pairs.append((target_pid, jid))
        bindings[jid] = {"plan_id": target_pid, "bind_mode": "auto"}
    if new_pairs:
        now_iso = datetime.now(UTC).isoformat()
        with get_container().db.connect("user") as conn:
            ensure_tables(conn)
            conn.executemany(
                "INSERT OR IGNORE INTO plan_esi_job_bindings (plan_id, job_id, bind_mode, created_at) VALUES (?, ?, 'auto', ?)",
                [(pid, jid, now_iso) for pid, jid in new_pairs],
            )
            conn.commit()
    try:
        from services.industry import esi_job_dedup

        esi_job_dedup.sync_bound_plan_chars(jobs, local_plans, bindings)
    except Exception:
        log.debug("自动绑定后同步本地计划角色跳过", exc_info=True)
    return bindings


def reconcile_with_local(
    jobs: list[dict[str, Any]],
    local_plans: list[dict[str, Any]],
    bindings: dict[int, dict[str, Any]],
) -> list[dict[str, Any]]:
    """按绑定关系与 `(product_type_id, activity)` 精确对账，包含 `in_progress`/`running`/`ready`。"""
    diffs: list[dict[str, Any]] = []
    active_plans = [p for p in local_plans if str(p.get("status") or "").lower() in (*PLAN_RUNNING_STATUSES, "ready")]
    jobs_by_plan: dict[int, list[dict[str, Any]]] = {}
    unbound_by_key: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for j in jobs:
        jid = int(j["job_id"])
        b = bindings.get(jid)
        if b:
            jobs_by_plan.setdefault(int(b["plan_id"]), []).append(j)
        else:
            key = (int(j.get("product_type_id") or j.get("blueprint_type_id") or 0), _norm_activity_bucket(int(j.get("activity_id") or 1)))
            unbound_by_key.setdefault(key, []).append(j)

    for p in active_plans:
        pid_row = int(p["id"])
        p_name = str(p.get("product_name") or p.get("product_type_id") or pid_row)
        matched = jobs_by_plan.get(pid_row) or []
        p_status = str(p.get("status") or "").lower()
        if not matched:
            diffs.append(
                {
                    "kind": "local_only",
                    "severity": "warning",
                    "product_type_id": int(p.get("product_type_id") or 0),
                    "product_name": p_name,
                    "plan_ids": [pid_row],
                    "message": f"本地计划「{p_name}」(#{pid_row}) 未匹配到游戏内运行中作业",
                }
            )
            continue
        ready_jobs = [j for j in matched if j.get("status") == "ready"]
        if ready_jobs and p_status in PLAN_RUNNING_STATUSES:
            diffs.append(
                {
                    "kind": "ready_mismatch",
                    "severity": "info",
                    "product_type_id": int(p.get("product_type_id") or 0),
                    "product_name": p_name,
                    "plan_ids": [pid_row],
                    "job_ids": [int(j["job_id"]) for j in ready_jobs],
                    "message": f"游戏内已有 {len(ready_jobs)} 条「{p_name}」可交付，可一键确认更新本地计划",
                }
            )

    for (prod_tid, _act), u_jobs in unbound_by_key.items():
        if not u_jobs:
            continue
        j_name = str(u_jobs[0].get("product_name") or u_jobs[0].get("blueprint_name") or prod_tid)
        diffs.append(
            {
                "kind": "esi_only",
                "severity": "info",
                "product_type_id": prod_tid,
                "product_name": j_name,
                "job_ids": [int(j["job_id"]) for j in u_jobs],
                "message": f"游戏内有 {len(u_jobs)} 条「{j_name}」作业未绑定本地计划",
            }
        )
    return diffs


def build_unified_groups(
    jobs: list[dict[str, Any]],
    local_plans: list[dict[str, Any]],
    bindings: dict[int, dict[str, Any]],
) -> list[dict[str, Any]]:
    """按 `(product_type_id || blueprint_type_id, activity_bucket)` 聚合本地规划与 ESI 实盘。"""
    groups: dict[tuple[int, int], dict[str, Any]] = {}

    def _bucket(prod_tid: int, act_id: int, name: str) -> dict[str, Any]:
        ab = _norm_activity_bucket(act_id)
        key = (prod_tid, ab)
        g = groups.get(key)
        if g is None:
            g = {
                "group_key": f"{prod_tid}:{ab}",
                "product_type_id": prod_tid,
                "product_name": name or str(prod_tid),
                "activity_id": ab,
                "activity_label": ACTIVITY_LABELS.get(ab, f"作业 {ab}"),
                "line_count": 0,
                "total_runs": 0,
                "ready_count": 0,
                "active_count": 0,
                "planned_count": 0,
                "personal_count": 0,
                "corp_count": 0,
                "other_member_count": 0,
                "is_other_member": False,
                "earliest_remaining_seconds": None,
                "latest_remaining_seconds": None,
                "earliest_remaining_text": "",
                "latest_remaining_text": "",
                "progress_pct": 0.0,
                "binding_status": "unlinked",
                "action_needed": None,
                "plan_ids": [],
                "items": [],
            }
            groups[key] = g
        return g

    bound_count_by_plan: dict[int, int] = {}
    for b in bindings.values():
        p_id = int(b["plan_id"])
        bound_count_by_plan[p_id] = bound_count_by_plan.get(p_id, 0) + 1
    for j in jobs:
        prod_tid = int(j.get("product_type_id") or j.get("blueprint_type_id") or 0)
        act_id = int(j.get("activity_id") or 1)
        g = _bucket(prod_tid, act_id, str(j.get("product_name") or j.get("blueprint_name") or prod_tid))
        jid = int(j["job_id"])
        bind_info = bindings.get(jid)
        rem = int(j.get("remaining_seconds") or 0)
        st = str(j.get("status") or "active")
        is_other = j.get("is_mine") is False
        if is_other:
            g["other_member_count"] += 1
        else:
            g["line_count"] += 1
            g["total_runs"] += int(j.get("runs") or 1)
            if st == "ready":
                g["ready_count"] += 1
            else:
                g["active_count"] += 1
            if str(j.get("source")) == "corp":
                g["corp_count"] += 1
            else:
                g["personal_count"] += 1
            if g["earliest_remaining_seconds"] is None or rem < g["earliest_remaining_seconds"]:
                g["earliest_remaining_seconds"] = rem
            if g["latest_remaining_seconds"] is None or rem > g["latest_remaining_seconds"]:
                g["latest_remaining_seconds"] = rem
        if bind_info and int(bind_info["plan_id"]) not in g["plan_ids"]:
            g["plan_ids"].append(int(bind_info["plan_id"]))
        g["items"].append(
            {
                "kind": "esi_job",
                "job_id": jid,
                "plan_id": int(bind_info["plan_id"]) if bind_info else None,
                "source": j.get("source"),
                "source_label": j.get("source_label"),
                "owner": j.get("installer_name") or j.get("character_name") or "",
                "runs": int(j.get("runs") or 1),
                "status": st,
                "is_other_member": is_other,
                "progress_pct": float(j.get("progress_pct") or 0.0),
                "remaining_seconds": rem,
                "remaining_text": j.get("remaining_text") or _format_remaining(rem),
                "end_date": j.get("end_date"),
            }
        )

    for p in local_plans:
        pid_row = int(p["id"])
        p_status = str(p.get("status") or "").lower()
        par = max(1, int(p.get("parallels") or 1))
        bound_n = bound_count_by_plan.get(pid_row, 0)
        rem_par = max(0, par - bound_n) if p_status in (*PLAN_RUNNING_STATUSES, "ready") else par
        if p_status in (*PLAN_RUNNING_STATUSES, "ready") and bound_n > 0 and rem_par <= 0:
            continue
        prod_tid = int(p.get("product_type_id") or 0)
        act_id = _plan_activity_id(p)
        g = _bucket(prod_tid, act_id, str(p.get("product_name") or prod_tid))
        if pid_row not in g["plan_ids"]:
            g["plan_ids"].append(pid_row)
        runs = max(1, int(p.get("runs") or 1))
        if p_status == "pending":
            g["planned_count"] += rem_par
        elif p_status == "ready":
            g["ready_count"] += rem_par
        else:
            g["active_count"] += rem_par
        g["line_count"] += rem_par
        g["total_runs"] += runs * rem_par
        g["items"].append(
            {
                "kind": "local_plan",
                "job_id": None,
                "plan_id": pid_row,
                "source": "local",
                "source_label": "本地",
                "owner": str(p.get("char_name") or ""),
                "runs": runs * rem_par,
                "status": "planned" if p_status == "pending" else p_status,
                "progress_pct": 100.0 if p_status == "ready" else 0.0,
                "remaining_seconds": None,
                "remaining_text": "待开工" if p_status == "pending" else ("可交付" if p_status == "ready" else "本地运行"),
                "end_date": None,
            }
        )

    out = list(groups.values())
    for g in out:
        e_rem = g["earliest_remaining_seconds"]
        l_rem = g["latest_remaining_seconds"]
        g["earliest_remaining_text"] = _format_remaining(e_rem) if e_rem is not None else ""
        g["latest_remaining_text"] = _format_remaining(l_rem) if l_rem is not None else ""
        esi_mine = [it for it in g["items"] if it["kind"] == "esi_job" and not it.get("is_other_member")]
        esi_all = [it for it in g["items"] if it["kind"] == "esi_job"]
        if esi_mine:
            g["progress_pct"] = round(max(float(it["progress_pct"]) for it in esi_mine), 1)
        elif g["ready_count"] > 0:
            g["progress_pct"] = 100.0
        has_active_local = any(
            it["kind"] == "local_plan" and it.get("status") != "planned" for it in g["items"]
        )
        has_bound_job = any(it.get("plan_id") for it in esi_mine)
        local_active_unbound = sum(1 for it in g["items"] if it["kind"] == "local_plan" and it.get("status") != "planned")
        if esi_mine and local_active_unbound > 0:
            raw_local_lines = max(0, int(g["line_count"]) - len(esi_mine) - int(g["planned_count"]))
            if raw_local_lines > 0:
                g["duplicate_local_count"] = min(len(esi_mine), raw_local_lines)
                g["line_count"] = max(len(esi_mine), raw_local_lines) + int(g["planned_count"])
                esi_ready = sum(1 for it in esi_mine if it.get("status") == "ready")
                esi_active = len(esi_mine) - esi_ready
                g["ready_count"] = max(esi_ready, int(g["ready_count"]) - esi_ready)
                g["active_count"] = max(esi_active, int(g["active_count"]) - esi_active)
                g["total_runs"] = sum(int(it.get("runs") or 0) for it in esi_mine) + sum(
                    int(it.get("runs") or 0) for it in g["items"] if it["kind"] == "local_plan" and it.get("status") == "planned"
                )
        if esi_mine and (has_bound_job or has_active_local):
            g["binding_status"] = "bound"
            if g["ready_count"] > 0:
                g["action_needed"] = "confirm_complete"
        elif esi_mine and not has_bound_job:
            g["binding_status"] = "esi_only"
            g["action_needed"] = "claim_plan"
        elif esi_all and not esi_mine and g["line_count"] == 0:
            g["is_other_member"] = True
            g["binding_status"] = "other_member"
            g["action_needed"] = None
        else:
            g["binding_status"] = "local_only"

    out.sort(
        key=lambda x: (
            0 if x["ready_count"] > 0 else (1 if x["active_count"] > 0 else 2),
            x["earliest_remaining_seconds"] if x["earliest_remaining_seconds"] is not None else 10**9,
            x["product_name"],
        )
    )
    return out


def fetch_sync_and_reconcile(*, scope: str = "all") -> dict[str, Any]:
    """拉取个人/军团 ESI 工业产线（军团优先防误吞）、落库、自动关联并输出统一融合视图。"""
    tokens = esi_oauth_service.list_token_rows()
    local_plans = load_local_plans_for_reconcile(include_pending=True)
    if not tokens:
        bindings = load_bindings_map()
        unified = build_unified_groups([], local_plans, bindings)
        return {
            "ok": False,
            "jobs": [],
            "bindings": list(bindings.values()),
            "unified_groups": unified,
            "summary": {"total": 0, "personal": 0, "corp": 0, "ready": 0, "active": 0},
            "reconcile_diffs": [],
            "errors": ["尚未绑定任何 ESI 角色，请先在人物设置中完成授权。"],
        }

    now_dt = datetime.now(UTC)
    seen_job_ids: set[int] = set()
    seen_corps: set[int] = set()
    corp_errors: dict[int, str] = {}
    raw_jobs: list[dict[str, Any]] = []
    errors: list[str] = []
    known_char_names: dict[int, str] = {
        int(r["character_id"]): str(r.get("character_name") or r["character_id"])
        for r in tokens
        if int(r.get("character_id") or 0) > 0
    }

    if scope in ("all", "corp"):
        for row in tokens:
            cid = int(row.get("character_id") or 0)
            cname = str(row.get("character_name") or cid)
            if cid <= 0:
                continue
            pre_corp_id = esi_oauth_service.get_character_corporation_id(cid)
            if pre_corp_id and pre_corp_id in seen_corps:
                continue
            res = esi_oauth_service.fetch_corp_industry_jobs(cid)
            if res.get("ok"):
                corp_id = int(res.get("corporation_id") or pre_corp_id or 0)
                if corp_id and corp_id in seen_corps:
                    continue
                if corp_id:
                    seen_corps.add(corp_id)
                    corp_errors.pop(corp_id, None)
                for item in res.get("items") or []:
                    jid = int(item.get("job_id") or 0)
                    if jid <= 0 or jid in seen_job_ids:
                        continue
                    seen_job_ids.add(jid)
                    raw_jobs.append(
                        {
                            **item,
                            "_source": "corp",
                            "_source_label": "军团",
                            "_char_name": str(res.get("character_name") or cname),
                            "_char_id": cid,
                            "_corp_id": corp_id or None,
                        }
                    )
            else:
                if pre_corp_id:
                    if pre_corp_id not in seen_corps:
                        corp_errors[pre_corp_id] = f"{cname}（军团）：{res.get('error') or '拉取失败'}"
                else:
                    errors.append(f"{cname}（军团）：{res.get('error') or '拉取失败'}")
        errors.extend(corp_errors.values())

    if scope in ("all", "personal"):
        for row in tokens:
            cid = int(row.get("character_id") or 0)
            cname = str(row.get("character_name") or cid)
            if cid <= 0:
                continue
            res = esi_oauth_service.fetch_personal_industry_jobs(cid)
            if res.get("ok"):
                for item in res.get("items") or []:
                    jid = int(item.get("job_id") or 0)
                    if jid <= 0 or jid in seen_job_ids:
                        continue
                    seen_job_ids.add(jid)
                    raw_jobs.append(
                        {
                            **item,
                            "_source": "personal",
                            "_source_label": "个人",
                            "_char_name": str(res.get("character_name") or cname),
                            "_char_id": cid,
                            "_corp_id": None,
                        }
                    )
            else:
                errors.append(f"{cname}（个人）：{res.get('error') or '拉取失败'}")

    type_ids = {
        int(j.get(k) or 0) for j in raw_jobs for k in ("blueprint_type_id", "product_type_id") if int(j.get(k) or 0) > 0
    }
    type_names = _resolve_type_names(type_ids)
    installer_ids = {int(j.get("installer_id") or 0) for j in raw_jobs if int(j.get("installer_id") or 0) > 0}
    installer_names = resolve_installer_names(installer_ids, known_map=known_char_names)

    jobs: list[dict[str, Any]] = []
    personal_count = corp_count = ready_count = active_count = 0
    for j in raw_jobs:
        jid = int(j["job_id"])
        bp_tid = int(j.get("blueprint_type_id") or 0)
        prod_tid = int(j.get("product_type_id") or 0)
        act_id = int(j.get("activity_id") or 0)
        inst_id = int(j.get("installer_id") or 0) or None
        inst_name = installer_names.get(inst_id, str(inst_id)) if inst_id else str(j["_char_name"])
        start_dt = _parse_iso_utc(j.get("start_date"))
        end_dt = _parse_iso_utc(j.get("end_date"))
        raw_status = str(j.get("status") or "active").lower()
        remaining_seconds = max(0, int((end_dt - now_dt).total_seconds())) if end_dt else 0
        progress_pct = 0.0
        if start_dt and end_dt and end_dt > start_dt:
            progress_pct = round(min(100.0, max(0.0, (now_dt - start_dt).total_seconds()) / (end_dt - start_dt).total_seconds() * 100.0), 1)
        eff_status = "ready" if (raw_status == "ready" or (raw_status == "active" and end_dt is not None and end_dt <= now_dt)) else raw_status
        if eff_status == "ready":
            progress_pct = 100.0
            ready_count += 1
        elif eff_status == "active":
            active_count += 1
        if j["_source"] == "corp":
            corp_count += 1
        else:
            personal_count += 1
        jobs.append(
            {
                "job_id": jid,
                "source": str(j["_source"]),
                "source_label": str(j["_source_label"]),
                "character_id": j["_char_id"],
                "character_name": j["_char_name"],
                "installer_id": inst_id,
                "installer_name": inst_name,
                "corporation_id": j["_corp_id"],
                "activity_id": act_id,
                "activity_label": ACTIVITY_LABELS.get(act_id, f"作业 {act_id}"),
                "blueprint_id": int(j.get("blueprint_id") or 0) or None,
                "blueprint_type_id": bp_tid,
                "blueprint_name": type_names.get(bp_tid) or str(bp_tid),
                "product_type_id": prod_tid,
                "product_name": type_names.get(prod_tid) or type_names.get(bp_tid) or str(prod_tid or bp_tid),
                "runs": int(j.get("runs") or 1),
                "status": eff_status,
                "progress_pct": progress_pct,
                "start_date": j.get("start_date"),
                "end_date": j.get("end_date"),
                "facility_id": int(j.get("facility_id") or 0) or None,
                "cost": float(j["cost"]) if j.get("cost") is not None else None,
                "remaining_seconds": remaining_seconds,
                "remaining_text": _format_remaining(remaining_seconds),
            }
        )

    jobs.sort(key=lambda x: (0 if x["status"] == "ready" else 1, int(x["remaining_seconds"])))
    from services.industry import esi_job_dedup

    ownership_cfg = esi_job_dedup.get_ownership_config()
    local_char_names, local_char_ids = esi_job_dedup.load_local_char_names_and_ids()
    installers_map: dict[int, dict[str, Any]] = {}
    for j in jobs:
        is_mine, matched_char = esi_job_dedup.resolve_job_ownership(
            j, local_char_names, local_char_ids, ownership_cfg
        )
        j["is_mine"] = is_mine
        j["matched_local_char"] = matched_char
        if str(j.get("source")) == "corp" and j.get("installer_id"):
            iid = int(j["installer_id"])
            entry = installers_map.get(iid)
            if entry is None:
                installers_map[iid] = {
                    "installer_id": iid,
                    "installer_name": str(j.get("installer_name") or iid),
                    "is_mine": is_mine,
                    "matched_local_char": matched_char,
                    "job_count": 1,
                }
            else:
                entry["job_count"] += 1
    try:
        upsert_jobs_and_mark_delivered(jobs, scope=scope)
    except Exception:
        log.debug("持久化 esi_industry_jobs 失败", exc_info=True)
    bindings = auto_bind_matching_jobs(jobs, local_plans)
    mine_jobs = [j for j in jobs if j.get("is_mine", True)]
    reconcile_diffs = reconcile_with_local(mine_jobs, local_plans, bindings)
    unified_groups = build_unified_groups(jobs, local_plans, bindings)
    return {
        "ok": True,
        "jobs": jobs,
        "bindings": [{"job_id": jid, **b} for jid, b in bindings.items()],
        "unified_groups": unified_groups,
        "ownership_config": ownership_cfg,
        "installers": sorted(installers_map.values(), key=lambda x: str(x["installer_name"])),
        "summary": {
            "total": len(mine_jobs),
            "personal": sum(1 for j in mine_jobs if j.get("source") == "personal"),
            "corp": sum(1 for j in mine_jobs if j.get("source") == "corp"),
            "other_corp": sum(1 for j in jobs if not j.get("is_mine", True)),
            "ready": sum(1 for j in mine_jobs if j.get("status") == "ready"),
            "active": sum(1 for j in mine_jobs if j.get("status") == "active"),
        },
        "reconcile_diffs": reconcile_diffs,
        "errors": errors,
    }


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
