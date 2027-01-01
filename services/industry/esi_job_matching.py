"""ESI 产线按总轮数弹性配额匹配、多维软优先打分、轮数校准与即时吸纳服务。"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from core.constants import PLAN_RUNNING_STATUSES
from core.container import get_container
from core.logger import log
from services.industry.esi_job_queries import (
    _norm_activity_bucket,
    _plan_activity_id,
    ensure_tables,
    load_bindings_map,
    load_cached_esi_jobs_for_occupancy,
    load_local_plans_for_reconcile,
    load_plan_match_hints,
)


def plan_target_runs(plan: Mapping[str, Any]) -> int:
    """计算本地计划的目标总轮数（`runs * parallels`）。"""
    runs = max(1, int(plan.get("runs") or 1))
    parallels = max(1, int(plan.get("parallels") or 1))
    return runs * parallels


def score_plan_candidate(
    job: Mapping[str, Any],
    plan: Mapping[str, Any],
    hint: Mapping[str, Any] | None = None,
) -> tuple[int, int, int, int, int]:
    """为 ESI 作业与候选计划生成优先级元组（越小越优先：蓝图实体 → 来源偏好 → 同建筑 → 同角色 → 计划 ID）。"""
    h = hint or {}
    bound_bp_ids = h.get("bound_bp_ids") or set()
    job_bp_id = int(job.get("blueprint_id") or 0)
    bp_rank = 0 if job_bp_id > 0 and job_bp_id in bound_bp_ids else 1

    pref_src = str(h.get("preferred_source") or "").strip().lower() or None
    job_src = str(job.get("source") or "").strip().lower() or "personal"
    if pref_src is None:
        src_rank = 1
    elif pref_src == job_src:
        src_rank = 0
    else:
        src_rank = 2

    pref_loc = int(h.get("preferred_location_id") or 0)
    job_fac = int(job.get("facility_id") or 0)
    loc_rank = 0 if pref_loc > 0 and job_fac > 0 and pref_loc == job_fac else 1

    owner_hint = str(job.get("matched_local_char") or job.get("installer_name") or "").strip().lower()
    plan_char = str(plan.get("char_name") or "").strip().lower()
    char_rank = 0 if owner_hint and plan_char and owner_hint == plan_char else 1

    return (bp_rank, src_rank, loc_rank, char_rank, int(plan["id"]))


def allocate_jobs_to_plans(
    jobs: Sequence[Mapping[str, Any]],
    active_plans: Sequence[Mapping[str, Any]],
    existing_bindings: Mapping[int, Mapping[str, Any]],
    hints: Mapping[int, Mapping[str, Any]] | None = None,
) -> list[tuple[int, int]]:
    """按「总轮数弹性配额 + 多维软优先打分」将本人未绑定 ESI 作业分配到本地计划，返回 `[(plan_id, job_id)]`。"""
    job_runs_by_id = {int(j.get("job_id") or 0): max(1, int(j.get("runs") or 1)) for j in jobs if j.get("job_id")}
    used_runs_by_plan: dict[int, int] = {}
    for jid, b in existing_bindings.items():
        pid_b = int(b["plan_id"])
        used_runs_by_plan[pid_b] = used_runs_by_plan.get(pid_b, 0) + job_runs_by_id.get(int(jid), 1)

    plan_by_key: dict[tuple[int, int], list[Mapping[str, Any]]] = {}
    for p in active_plans:
        pid = int(p.get("product_type_id") or 0)
        if pid > 0:
            plan_by_key.setdefault((pid, _norm_activity_bucket(_plan_activity_id(dict(p)))), []).append(p)

    ordered_jobs = sorted(
        (j for j in jobs if j.get("is_mine") is not False and int(j.get("job_id") or 0) > 0),
        key=lambda j: (-max(1, int(j.get("runs") or 1)), int(j["job_id"])),
    )
    hint_map = hints or {}
    new_pairs: list[tuple[int, int]] = []
    for j in ordered_jobs:
        jid = int(j["job_id"])
        if jid in existing_bindings:
            continue
        prod_tid = int(j.get("product_type_id") or j.get("blueprint_type_id") or 0)
        key = (prod_tid, _norm_activity_bucket(int(j.get("activity_id") or 1)))
        candidates = plan_by_key.get(key) or []
        if not candidates:
            continue
        ordered_candidates = sorted(
            candidates,
            key=lambda p: score_plan_candidate(j, p, hint_map.get(int(p["id"]))),
        )
        chosen: Mapping[str, Any] | None = None
        for p in ordered_candidates:
            p_id = int(p["id"])
            if used_runs_by_plan.get(p_id, 0) < plan_target_runs(p):
                chosen = p
                break
        if chosen is None:
            continue
        target_pid = int(chosen["id"])
        used_runs_by_plan[target_pid] = used_runs_by_plan.get(target_pid, 0) + max(1, int(j.get("runs") or 1))
        new_pairs.append((target_pid, jid))
    return new_pairs


def calibrate_plan_to_esi_runs(plan_id: int) -> dict[str, Any]:
    """将指定本地计划的 `(runs, parallels)` 按当前已绑定的在制/可交付 ESI 作业精确校准。"""
    pid = int(plan_id)
    with get_container().db.connect("user") as conn:
        ensure_tables(conn)
        plan_row = conn.execute("SELECT id FROM production_plans WHERE id = ?", (pid,)).fetchone()
        if not plan_row:
            return {"ok": False, "error": "未找到对应的本地计划"}
        rows = conn.execute(
            """SELECT j.job_id, j.runs
               FROM plan_esi_job_bindings b
               JOIN esi_industry_jobs j ON j.job_id = b.job_id
               WHERE b.plan_id = ? AND LOWER(COALESCE(j.status, '')) IN ('active', 'ready')""",
            (pid,),
        ).fetchall()
        esi_lines = len(rows)
        esi_total_runs = sum(max(1, int(r[1] or 1)) for r in rows)
        if esi_lines <= 0 or esi_total_runs <= 0:
            return {"ok": False, "error": "该计划暂无已绑定的在制 ESI 产线"}
        if esi_total_runs % esi_lines == 0:
            new_parallels = esi_lines
            new_runs = esi_total_runs // esi_lines
        else:
            new_parallels = 1
            new_runs = esi_total_runs
        conn.execute(
            "UPDATE production_plans SET runs = ?, parallels = ? WHERE id = ?",
            (new_runs, new_parallels, pid),
        )
        conn.commit()
    return {
        "ok": True,
        "plan_id": pid,
        "runs": new_runs,
        "parallels": new_parallels,
        "total_runs": esi_total_runs,
        "esi_lines": esi_lines,
    }


def _is_cached_job_mine_sql(
    job: Mapping[str, Any], local_names: set[str], local_ids: set[int], own_cfg: Mapping[str, Any]
) -> bool:
    """无跨层依赖的轻量本人产线判定（与 `esi_job_dedup.resolve_job_ownership` 规则一致）。"""
    inst_id = int(job.get("installer_id") or 0)
    inst_name = str(job.get("installer_name") or "").strip()
    source = str(job.get("source") or "personal").strip().lower()
    binds = own_cfg.get("installer_bindings") or {}
    if inst_id > 0 and str(binds.get(str(inst_id)) or "").strip():
        return True
    if source == "personal":
        return True
    if inst_id > 0 and inst_id in local_ids:
        return True
    if inst_name and inst_name.lower() in local_names:
        return True
    return str(own_cfg.get("mode") or "self_only").strip().lower() == "solo_corp"


def _load_ownership_inputs_sql(plan_char_name: str) -> tuple[set[str], set[int], dict[str, Any]]:
    """直接从 `user.db` 读取归属配置与已授权角色集合，避免引入 `esi_job_dedup` 循环依赖。"""
    names: set[str] = {plan_char_name.strip().lower()} if plan_char_name.strip() else set()
    ids: set[int] = set()
    cfg: dict[str, Any] = {"mode": "self_only", "installer_bindings": {}}
    try:
        with get_container().db.connect("user") as conn:
            tables = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "kv_settings" in tables:
                row = conn.execute("SELECT value FROM kv_settings WHERE key = 'esi_job_ownership_config'").fetchone()
                if row and row[0]:
                    raw = json.loads(str(row[0]))
                    if isinstance(raw, dict):
                        cfg = {
                            "mode": str(raw.get("mode") or "self_only").strip().lower(),
                            "installer_bindings": raw.get("installer_bindings")
                            if isinstance(raw.get("installer_bindings"), dict)
                            else {},
                        }
            if "esi_oauth_tokens" in tables:
                for cid, cname in conn.execute("SELECT character_id, character_name FROM esi_oauth_tokens").fetchall():
                    if cid and int(cid) > 0:
                        ids.add(int(cid))
                    if cname and str(cname).strip():
                        names.add(str(cname).strip().lower())
    except Exception:
        log.debug("直读归属配置失败，回退默认仅本人模式", exc_info=True)
    return names, ids, cfg


def try_absorb_cached_esi_jobs_for_plan(plan_id: int) -> list[int]:
    """计划启动后立即尝试吸纳本地 ESI 缓存中未绑定的同成品本人作业（按总轮数配额）。"""
    pid = int(plan_id)
    local_plans = [p for p in load_local_plans_for_reconcile(include_pending=False) if int(p["id"]) == pid]
    if not local_plans:
        return []
    plan = local_plans[0]
    if str(plan.get("status") or "").lower() not in (*PLAN_RUNNING_STATUSES, "ready"):
        return []

    cached_jobs = load_cached_esi_jobs_for_occupancy(include_corp=True)
    if not cached_jobs:
        return []

    local_char_names, local_char_ids, ownership_cfg = _load_ownership_inputs_sql(str(plan.get("char_name") or ""))
    enriched_jobs: list[dict[str, Any]] = []
    for raw in cached_jobs:
        j = dict(raw)
        if _is_cached_job_mine_sql(j, local_char_names, local_char_ids, ownership_cfg):
            j["is_mine"] = True
            j["matched_local_char"] = str(j.get("installer_name") or "")
            enriched_jobs.append(j)
    if not enriched_jobs:
        return []

    bindings = load_bindings_map(active_only=True)
    hints = load_plan_match_hints([plan])
    pairs = allocate_jobs_to_plans(enriched_jobs, [plan], bindings, hints)
    if not pairs:
        return []

    now_iso = datetime.now(UTC).isoformat()
    with get_container().db.connect("user") as conn:
        ensure_tables(conn)
        conn.executemany(
            "INSERT OR IGNORE INTO plan_esi_job_bindings (plan_id, job_id, bind_mode, created_at) VALUES (?, ?, 'auto', ?)",
            [(p_id, j_id, now_iso) for p_id, j_id in pairs],
        )
        conn.commit()
    absorbed = [j_id for _, j_id in pairs]
    log.debug("计划 %s 启动后即时吸纳 %d 条缓存 ESI 作业：%s", pid, len(absorbed), absorbed)
    return absorbed
