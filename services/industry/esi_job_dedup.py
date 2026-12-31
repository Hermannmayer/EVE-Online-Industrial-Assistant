"""ESI 军团/个人产线归属判定、角色绑定配置与本地计划精确去重统计。"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Mapping, Sequence
from typing import Any

from core.constants import PLAN_RUNNING_STATUSES
from core.container import get_container
from core.logger import log

KV_OWNERSHIP_KEY = "esi_job_ownership_config"
VALID_OWNERSHIP_MODES = ("self_only", "solo_corp")

_CHAR_NAME_CACHE_LOCK = threading.Lock()
_CHAR_NAME_CACHE: dict[int, tuple[float, str]] = {}
_CHAR_NAME_TTL_S = 3600.0


def invalidate_installer_name_cache() -> None:
    """清空 ESI installer_id 角色名缓存。"""
    with _CHAR_NAME_CACHE_LOCK:
        _CHAR_NAME_CACHE.clear()


def resolve_installer_names(installer_ids: set[int], known_map: dict[int, str] | None = None) -> dict[int, str]:
    """解析 `installer_id` 为角色名（优先本地授权表与 1h 缓存，再批量调 ESI `/universe/names/`）。"""
    from services.esi import esi_oauth_scopes

    out: dict[int, str] = {}
    now = time.monotonic()
    missing: list[int] = []
    for raw_id in sorted(installer_ids):
        iid = int(raw_id or 0)
        if iid <= 0:
            continue
        if known_map and iid in known_map:
            out[iid] = known_map[iid]
            continue
        with _CHAR_NAME_CACHE_LOCK:
            cached = _CHAR_NAME_CACHE.get(iid)
            if cached and now - cached[0] < _CHAR_NAME_TTL_S:
                out[iid] = cached[1]
                continue
        missing.append(iid)
    if not missing:
        return out
    try:
        import urllib.request

        from core.outbound_http import OutboundPolicy, open_url

        req = urllib.request.Request(
            f"{esi_oauth_scopes.ESI_BASE.rstrip('/')}/universe/names/",
            data=json.dumps(missing[:500]).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "EVE-Industrial-Assistant"},
            method="POST",
        )
        with open_url(req, policy=OutboundPolicy.TRUSTED_API, timeout=8.0, max_retries=0) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        if isinstance(payload, list):
            with _CHAR_NAME_CACHE_LOCK:
                for entry in payload:
                    if isinstance(entry, dict) and entry.get("id") and entry.get("name"):
                        eid = int(entry["id"])
                        enm = str(entry["name"])
                        out[eid] = enm
                        _CHAR_NAME_CACHE[eid] = (now, enm)
    except Exception:
        log.debug("ESI 批量解析 installer_id 名称失败，回退 ID 展示", exc_info=True)
    return out


def _default_config() -> dict[str, Any]:
    return {"mode": "self_only", "installer_bindings": {}}


def get_ownership_config() -> dict[str, Any]:
    """从 `kv_settings` 读取军团产线归属配置 `{mode, installer_bindings}`。"""
    try:
        with get_container().db.connect("user") as conn:
            has_kv = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='kv_settings'").fetchone()
            if not has_kv:
                return _default_config()
            row = conn.execute(
                "SELECT value FROM kv_settings WHERE key = ?",
                (KV_OWNERSHIP_KEY,),
            ).fetchone()
            if not row or not row[0]:
                return _default_config()
            raw = json.loads(str(row[0]))
            if not isinstance(raw, dict):
                return _default_config()
            mode = str(raw.get("mode") or "self_only").strip().lower()
            if mode not in VALID_OWNERSHIP_MODES:
                mode = "self_only"
            binds_raw = raw.get("installer_bindings")
            binds: dict[str, str] = {}
            if isinstance(binds_raw, dict):
                for k, v in binds_raw.items():
                    ks = str(k or "").strip()
                    vs = str(v or "").strip()
                    if ks and vs:
                        binds[ks] = vs
            return {"mode": mode, "installer_bindings": binds}
    except Exception:
        log.debug("读取 ESI 产线归属配置失败，回退默认配置", exc_info=True)
        return _default_config()


def save_ownership_config(
    *,
    mode: str | None = None,
    installer_bindings: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """更新并持久化军团产线归属配置到 `kv_settings`。"""
    cur = get_ownership_config()
    eff_mode = str(mode if mode is not None else cur["mode"]).strip().lower()
    if eff_mode not in VALID_OWNERSHIP_MODES:
        eff_mode = "self_only"
    if installer_bindings is not None:
        eff_binds = {
            str(k).strip(): str(v).strip() for k, v in installer_bindings.items() if str(k).strip() and str(v).strip()
        }
    else:
        eff_binds = dict(cur["installer_bindings"])
    payload = {"mode": eff_mode, "installer_bindings": eff_binds}
    try:
        now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        with get_container().db.connect("user") as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS kv_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT '')"
            )
            cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(kv_settings)").fetchall()}
            val_json = json.dumps(payload, ensure_ascii=False)
            if "updated_at" in cols:
                conn.execute(
                    "INSERT INTO kv_settings (key, value, updated_at) VALUES (?, ?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                    (KV_OWNERSHIP_KEY, val_json, now_iso),
                )
            else:
                conn.execute(
                    "INSERT INTO kv_settings (key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (KV_OWNERSHIP_KEY, val_json),
                )
            conn.commit()
    except Exception:
        log.warning("保存 ESI 产线归属配置失败", exc_info=True)
        raise
    return payload


def load_local_char_names_and_ids() -> tuple[set[str], set[int]]:
    """读取已授权 ESI 角色与本地配置角色名称/ID 集合（用于归属判定）。"""
    names: set[str] = set()
    ids: set[int] = set()
    try:
        from services.esi import esi_oauth_tokens

        for row in esi_oauth_tokens.list_token_rows():
            cid = int(row.get("character_id") or 0)
            cname = str(row.get("character_name") or "").strip().lower()
            if cid > 0:
                ids.add(cid)
            if cname:
                names.add(cname)
    except Exception:
        log.debug("读取 ESI 授权角色列表失败", exc_info=True)
    try:
        from services.esi import char_config_resolver

        for c in char_config_resolver.get_character_list() or []:
            nm = str(c).strip().lower()
            if nm:
                names.add(nm)
    except Exception:
        log.debug("读取本地配置角色列表失败", exc_info=True)
    return names, ids


def resolve_job_ownership(
    job: Mapping[str, Any],
    local_char_names: set[str],
    local_char_ids: set[int],
    config: Mapping[str, Any] | None = None,
) -> tuple[bool, str]:
    """判定一条 ESI 作业是否归属本人/计入本人总量，返回 ``(is_mine, matched_local_char)``。"""
    cfg = config if config is not None else _default_config()
    mode = str(cfg.get("mode") or "self_only").strip().lower()
    binds = cfg.get("installer_bindings") or {}

    inst_id = int(job.get("installer_id") or 0)
    inst_name = str(job.get("installer_name") or "").strip()
    source = str(job.get("source") or "personal").strip().lower()

    bound_char = str(binds.get(str(inst_id)) or "").strip() if inst_id > 0 else ""
    if bound_char:
        return True, bound_char

    if source == "personal":
        return True, inst_name or str(job.get("character_name") or "")

    if inst_id > 0 and inst_id in local_char_ids:
        return True, inst_name

    if inst_name and inst_name.lower() in local_char_names:
        return True, inst_name

    if mode == "solo_corp":
        return True, inst_name or str(job.get("character_name") or "")

    return False, ""


def compute_deduped_line_counts(
    local_plans: Sequence[Mapping[str, Any]],
    esi_jobs: Sequence[Mapping[str, Any]],
    bindings: Mapping[int, Mapping[str, Any]],
    ownership_config: Mapping[str, Any] | None = None,
) -> dict[str, int]:
    """计算去重后的在线产线数，返回 ``{local_active, bound_active, unbound_esi_mine, other_corp, merged_active}``。"""
    cfg = ownership_config if ownership_config is not None else get_ownership_config()
    local_names, local_ids = load_local_char_names_and_ids()

    bound_job_ids = {int(jid) for jid in bindings}
    local_active = 0
    for p in local_plans:
        st = str(p.get("status") or "").lower()
        if st in (*PLAN_RUNNING_STATUSES, "ready"):
            local_active += max(1, int(p.get("parallels") or 1))

    bound_active = 0
    unbound_esi_mine = 0
    other_corp = 0
    for j in esi_jobs:
        jid = int(j.get("job_id") or 0)
        st = str(j.get("status") or "active").lower()
        if st not in ("active", "ready"):
            continue
        is_mine, _matched = resolve_job_ownership(j, local_names, local_ids, cfg)
        if not is_mine:
            other_corp += 1
            continue
        if jid in bound_job_ids:
            bound_active += 1
        else:
            unbound_esi_mine += 1

    return {
        "local_active": local_active,
        "bound_active": bound_active,
        "unbound_esi_mine": unbound_esi_mine,
        "other_corp": other_corp,
        "merged_active": local_active + unbound_esi_mine,
    }


def esi_activity_to_capacity_line(activity_id: int) -> str:
    """将 ESI 作业 `activity_id` 映射到容量线型（manufacturing / research / reaction）。"""
    from services.esi.char_capacity import (
        CAPACITY_LINE_MANUFACTURING,
        CAPACITY_LINE_REACTION,
        CAPACITY_LINE_RESEARCH,
    )

    aid = int(activity_id or 1)
    from domain.industry_reconcile import esi_activity_to_capacity_line as _domain_line

    bucket = _domain_line(aid)
    if bucket == "rxn":
        return CAPACITY_LINE_REACTION
    if bucket == "sci":
        return CAPACITY_LINE_RESEARCH
    return CAPACITY_LINE_MANUFACTURING


def resolve_local_char_for_job(
    job: Mapping[str, Any],
    ownership_config: Mapping[str, Any] | None = None,
    chars_data: Mapping[str, Any] | None = None,
) -> str:
    """将 ESI job 按优先级映射到 `char_config.json` 中的本地角色名，未命中返回空串。"""
    from services.esi.char_config_resolver import load_all_data

    cfg = ownership_config if ownership_config is not None else get_ownership_config()
    data = chars_data if chars_data is not None else ((load_all_data() or {}).get("characters", {}) or {})
    binds = cfg.get("installer_bindings") or {}

    inst_id = int(job.get("installer_id") or 0)
    char_id = int(job.get("character_id") or 0)
    source = str(job.get("source") or "personal").strip().lower()
    inst_name = str(job.get("installer_name") or "").strip().lower()
    char_name = str(job.get("character_name") or "").strip().lower()

    if inst_id > 0:
        bound = str(binds.get(str(inst_id)) or "").strip()
        if bound:
            return bound

    probe_ids = [x for x in (inst_id, char_id if source == "personal" else 0) if x > 0]
    if probe_ids:
        for local_key, entry in data.items():
            if not isinstance(entry, Mapping):
                continue
            try:
                ecid = int(entry.get("esi_character_id") or 0)
            except (TypeError, ValueError):
                ecid = 0
            if ecid > 0 and ecid in probe_ids:
                return str(local_key)

    probe_names = [x for x in (inst_name, char_name if source == "personal" else "") if x]
    if probe_names:
        for local_key, entry in data.items():
            if not isinstance(entry, Mapping):
                continue
            ename = str(entry.get("esi_name") or "").strip().lower()
            if ename and ename in probe_names:
                return str(local_key)
        for local_key in data:
            if str(local_key).strip().lower() in probe_names:
                return str(local_key)

    return ""


def compute_esi_corrected_char_line_usage(
    plans: Sequence[Mapping[str, Any]],
    *,
    include_pending: bool = False,
    cached_jobs: Sequence[Mapping[str, Any]] | None = None,
    bindings: Mapping[int, Mapping[str, Any]] | None = None,
    ownership_config: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """计算按 ESI 实盘角色修正后的三类产线占用与分拆汇总。

    - 若无任何缓存 ESI job，计算口径与旧版 `char_line_usage` 完全一致；
    - 归属本人的 active/ready ESI job 按 `resolve_local_char_for_job` 计入真实角色与线型（未命中落入未分配桶）；
    - 运行中/待交付本地计划扣除已绑定 ESI job 数后仅计剩余未绑定槽位；`include_pending=True` 时累加 `pending`。
    """
    from services.esi.char_capacity import (
        LINE_TYPES,
        capacity_line_for_category,
        max_lines_for_category,
    )
    from services.esi.char_config_resolver import get_character_list, load_all_data
    from services.industry import esi_job_queries as esi_job_sync_service

    cfg = ownership_config if ownership_config is not None else get_ownership_config()
    eff_jobs = (
        list(cached_jobs)
        if cached_jobs is not None
        else esi_job_sync_service.load_cached_esi_jobs_for_occupancy(include_corp=True)
    )
    eff_bindings = bindings if bindings is not None else esi_job_sync_service.load_bindings_map(active_only=True)
    chars_data = (load_all_data() or {}).get("characters", {}) or {}
    chars = list(get_character_list())
    local_names, local_ids = load_local_char_names_and_ids()

    usage: dict[str, dict[str, int]] = {}
    ready_counts: dict[tuple[str, str], int] = {}
    bound_count_by_plan: dict[int, int] = {}
    for b in eff_bindings.values():
        pid_b = int(b.get("plan_id") or 0)
        if pid_b > 0:
            bound_count_by_plan[pid_b] = bound_count_by_plan.get(pid_b, 0) + 1

    esi_corrected = False
    for j in eff_jobs:
        st = str(j.get("status") or "active").lower()
        if st not in ("active", "ready"):
            continue
        is_mine, _matched = resolve_job_ownership(j, local_names, local_ids, cfg)
        if not is_mine:
            continue
        esi_corrected = True
        mapped_char = resolve_local_char_for_job(j, cfg, chars_data)
        line = esi_activity_to_capacity_line(int(j.get("activity_id") or 1))
        bucket = usage.setdefault(mapped_char, {})
        bucket[line] = bucket.get(line, 0) + 1
        if st == "ready":
            ready_counts[(mapped_char, line)] = ready_counts.get((mapped_char, line), 0) + 1
        if mapped_char and mapped_char not in chars:
            chars.append(mapped_char)

    for p in plans:
        st = str(p.get("status") or "").lower()
        par = max(0, int(p.get("parallels") or 0))
        if par <= 0:
            continue
        char = str(p.get("char_name") or "").strip()
        line = capacity_line_for_category(str(p.get("category") or ""))
        if st in (*PLAN_RUNNING_STATUSES, "ready"):
            pid_row = int(p.get("id") or 0)
            bound_n = bound_count_by_plan.get(pid_row, 0) if pid_row > 0 else 0
            rem = max(0, par - bound_n) if eff_jobs else par
            if rem <= 0:
                continue
            bucket = usage.setdefault(char, {})
            bucket[line] = bucket.get(line, 0) + rem
            if st == "ready":
                ready_counts[(char, line)] = ready_counts.get((char, line), 0) + rem
        elif include_pending and st == "pending":
            bucket = usage.setdefault(char, {})
            bucket[line] = bucket.get(line, 0) + par
        else:
            continue
        if char and char not in chars:
            chars.append(char)

    per_char: list[tuple[str, dict[str, tuple[int, int]]]] = []
    line_caps: dict[str, int] = dict.fromkeys(LINE_TYPES, 0)
    by_line: dict[str, dict[str, int]] = {line: {"active": 0, "max": 0, "ready": 0, "free": 0} for line in LINE_TYPES}
    for char in chars:
        skills = (chars_data.get(char, {}) or {}).get("skills", {}) or {}
        char_usage = usage.get(char or "", {})
        per_line: dict[str, tuple[int, int]] = {}
        for line in LINE_TYPES:
            active = int(char_usage.get(line, 0))
            maximum = max_lines_for_category(char, line, skills=skills)
            r_cnt = int(ready_counts.get((char or "", line), 0))
            per_line[line] = (active, maximum)
            line_caps[line] = max(line_caps[line], maximum)
            by_line[line]["active"] += active
            by_line[line]["max"] += maximum
            by_line[line]["ready"] += r_cnt
            by_line[line]["free"] += max(maximum - active, 0)
        per_char.append((char, per_line))

    return {
        "per_char": per_char,
        "line_caps": line_caps,
        "ready_counts": ready_counts,
        "by_line": by_line,
        "esi_corrected": esi_corrected,
    }


def pick_least_loaded_character(
    plans: Sequence[Mapping[str, Any]],
    line_type: str,
) -> str:
    """在已配置角色中选择指定线型空闲槽位最多的角色（无配置角色时返回空串）。"""
    from services.esi.char_config_resolver import get_character_list

    configured = list(get_character_list())
    if not configured:
        return ""
    snap = compute_esi_corrected_char_line_usage(plans, include_pending=True)
    best_char = configured[0]
    best_free = -(10**9)
    for char, per_line in snap["per_char"]:
        if char not in configured:
            continue
        active, maximum = per_line.get(line_type, (0, 0))
        free = int(maximum) - int(active)
        if free > best_free:
            best_free = free
            best_char = char
    return best_char


def sync_bound_plan_chars(
    jobs: Sequence[Mapping[str, Any]],
    local_plans: Sequence[Mapping[str, Any]],
    bindings: Mapping[int, Mapping[str, Any]],
    ownership_config: Mapping[str, Any] | None = None,
) -> int:
    """将已绑定本地计划的 `char_name` 修正为对应 ESI 作业映射的真实本地角色，返回更新条数。"""
    from services.esi.char_config_resolver import load_all_data

    cfg = ownership_config if ownership_config is not None else get_ownership_config()
    chars_data = (load_all_data() or {}).get("characters", {}) or {}
    jobs_by_id = {int(j["job_id"]): j for j in jobs if int(j.get("job_id") or 0) > 0}
    chars_by_plan: dict[int, set[str]] = {}
    for jid, b in bindings.items():
        job = jobs_by_id.get(int(jid))
        if not job:
            continue
        target_char = resolve_local_char_for_job(job, cfg, chars_data)
        if not target_char:
            continue
        pid = int(b.get("plan_id") or 0)
        if pid > 0:
            chars_by_plan.setdefault(pid, set()).add(target_char)

    updates: list[tuple[str, int]] = []
    for p in local_plans:
        pid = int(p.get("id") or 0)
        targets = chars_by_plan.get(pid)
        if not targets or len(targets) != 1:
            continue
        target_char = next(iter(targets))
        if str(p.get("char_name") or "").strip() != target_char:
            updates.append((target_char, pid))
    if not updates:
        return 0
    with get_container().db.connect("user") as conn:
        conn.executemany("UPDATE production_plans SET char_name = ? WHERE id = ?", updates)
        conn.commit()
    return len(updates)


def reconcile_dedup_plans() -> dict[str, Any]:
    """一键去重对齐：绑定待开工/匹配计划、清理被 ESI 覆盖的多余重复本地占位计划并修正角色。"""
    from services.industry import esi_job_queries as esi_job_sync_service

    local_plans = esi_job_sync_service.load_local_plans_for_reconcile(include_pending=True)
    jobs = esi_job_sync_service.load_cached_esi_jobs_for_occupancy(include_corp=True)
    cfg = get_ownership_config()
    local_names, local_ids = load_local_char_names_and_ids()
    mine_jobs: list[dict[str, Any]] = []
    for j in jobs:
        is_mine, matched = resolve_job_ownership(j, local_names, local_ids, cfg)
        if is_mine:
            mine_jobs.append({**j, "is_mine": True, "matched_local_char": matched})

    bindings = esi_job_sync_service.load_bindings_map(active_only=True)
    used_by_plan: dict[int, int] = {}
    for b in bindings.values():
        pid_b = int(b.get("plan_id") or 0)
        if pid_b > 0:
            used_by_plan[pid_b] = used_by_plan.get(pid_b, 0) + 1

    unbound_by_key: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for j in mine_jobs:
        jid = int(j.get("job_id") or 0)
        if jid <= 0 or jid in bindings:
            continue
        key = (
            int(j.get("product_type_id") or j.get("blueprint_type_id") or 0),
            esi_job_sync_service._norm_activity_bucket(int(j.get("activity_id") or 1)),
        )
        unbound_by_key.setdefault(key, []).append(j)

    now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    new_binds: list[tuple[int, int, str]] = []
    promoted_ids: list[int] = []
    deduped_ids: list[int] = []

    for p in local_plans:
        pid = int(p.get("id") or 0)
        st = str(p.get("status") or "").lower()
        key = (
            int(p.get("product_type_id") or 0),
            esi_job_sync_service._norm_activity_bucket(esi_job_sync_service._plan_activity_id(p)),
        )
        pool = unbound_by_key.get(key) or []
        if st == "pending" and pool:
            quota = max(1, int(p.get("parallels") or 1))
            take = pool[:quota]
            del pool[:quota]
            for j in take:
                jid = int(j["job_id"])
                new_binds.append((pid, jid, now_iso))
                bindings[jid] = {"plan_id": pid, "bind_mode": "auto"}
                used_by_plan[pid] = used_by_plan.get(pid, 0) + 1
            promoted_ids.append(pid)
        elif st in (*PLAN_RUNNING_STATUSES, "ready") and used_by_plan.get(pid, 0) == 0:
            if pool:
                quota = max(1, int(p.get("parallels") or 1))
                take = pool[:quota]
                del pool[:quota]
                for j in take:
                    jid = int(j["job_id"])
                    new_binds.append((pid, jid, now_iso))
                    bindings[jid] = {"plan_id": pid, "bind_mode": "auto"}
                    used_by_plan[pid] = used_by_plan.get(pid, 0) + 1
            elif any(
                int(j.get("product_type_id") or j.get("blueprint_type_id") or 0) == key[0]
                and esi_job_sync_service._norm_activity_bucket(int(j.get("activity_id") or 1)) == key[1]
                for j in mine_jobs
            ):
                deduped_ids.append(pid)

    if new_binds or promoted_ids or deduped_ids:
        with get_container().db.connect("user") as conn:
            esi_job_sync_service.ensure_tables(conn)
            if new_binds:
                conn.executemany(
                    "INSERT OR IGNORE INTO plan_esi_job_bindings (plan_id, job_id, bind_mode, created_at) "
                    "VALUES (?, ?, 'auto', ?)",
                    new_binds,
                )
            if promoted_ids:
                ph = ",".join("?" for _ in promoted_ids)
                conn.execute(
                    f"UPDATE production_plans SET status = 'in_progress' WHERE id IN ({ph})",
                    tuple(promoted_ids),
                )
            if deduped_ids:
                ph = ",".join("?" for _ in deduped_ids)
                conn.execute(
                    f"UPDATE production_plans SET status = 'completed' WHERE id IN ({ph})",
                    tuple(deduped_ids),
                )
            conn.commit()

    refreshed_plans = esi_job_sync_service.load_local_plans_for_reconcile(include_pending=True)
    reassigned = sync_bound_plan_chars(mine_jobs, refreshed_plans, bindings, cfg)
    return {
        "ok": True,
        "bound_count": len(new_binds),
        "deduped_plans": len(deduped_ids),
        "reassigned_chars": reassigned,
    }


def sync_char_assignments_from_esi() -> dict[str, Any]:
    """一键按 ESI 修正角色分配：先修正已绑定运行中计划，再将超员 pending 均衡分配到空闲角色。"""
    from services.esi.char_capacity import capacity_line_for_category
    from services.esi.char_config_resolver import get_character_list
    from services.industry import esi_job_queries as esi_job_sync_service

    local_plans = esi_job_sync_service.load_local_plans_for_reconcile(include_pending=True)
    jobs = esi_job_sync_service.load_cached_esi_jobs_for_occupancy(include_corp=True)
    bindings = esi_job_sync_service.load_bindings_map(active_only=True)
    cfg = get_ownership_config()
    updated_running = sync_bound_plan_chars(jobs, local_plans, bindings, cfg)

    configured = list(get_character_list())
    rebalanced_pending = 0
    if configured:
        refreshed = esi_job_sync_service.load_local_plans_for_reconcile(include_pending=True)
        snap = compute_esi_corrected_char_line_usage(
            refreshed, include_pending=True, cached_jobs=jobs, bindings=bindings, ownership_config=cfg
        )
        loads: dict[str, dict[str, list[int]]] = {
            ch: {ln: [int(a), int(m)] for ln, (a, m) in pl.items()} for ch, pl in snap["per_char"] if ch in configured
        }
        pending_updates: list[tuple[str, int]] = []
        for p in refreshed:
            if str(p.get("status") or "").lower() != "pending":
                continue
            cur_char = str(p.get("char_name") or "").strip()
            line = capacity_line_for_category(str(p.get("category") or p.get("activity") or ""))
            par = max(1, int(p.get("parallels") or 1))
            cur_pair = loads.get(cur_char, {}).get(line) if cur_char in loads else None
            overloaded = cur_pair is None or cur_pair[0] > cur_pair[1]
            if not overloaded:
                continue
            best_char = max(
                loads.keys(),
                key=lambda ch: loads[ch][line][1] - loads[ch][line][0],
            )
            cur_free = (cur_pair[1] - cur_pair[0]) if cur_pair is not None else -(10**9)
            best_free = loads[best_char][line][1] - loads[best_char][line][0]
            if best_char != cur_char and (best_free >= 0 or best_free > cur_free):
                if cur_pair is not None:
                    cur_pair[0] = max(0, cur_pair[0] - par)
                loads[best_char][line][0] += par
                pending_updates.append((best_char, int(p["id"])))
        if pending_updates:
            with get_container().db.connect("user") as conn:
                conn.executemany("UPDATE production_plans SET char_name = ? WHERE id = ?", pending_updates)
                conn.commit()
            rebalanced_pending = len(pending_updates)

    return {
        "ok": True,
        "updated_running": updated_running,
        "rebalanced_pending": rebalanced_pending,
    }


def apply_group_dedup(g: dict[str, Any], esi_mine: list[dict[str, Any]]) -> None:
    """对同产品组内本人 ESI 实盘与未绑定本地运行/就绪行执行去重防翻倍，并标注 `duplicate_local_count`。"""
    local_active_unbound = sum(1 for it in g["items"] if it["kind"] == "local_plan" and it.get("status") != "planned")
    if not (esi_mine and local_active_unbound > 0):
        return
    raw_local_lines = max(0, int(g["line_count"]) - len(esi_mine) - int(g["planned_count"]))
    if raw_local_lines <= 0:
        return
    g["duplicate_local_count"] = min(len(esi_mine), raw_local_lines)
    g["line_count"] = max(len(esi_mine), raw_local_lines) + int(g["planned_count"])
    esi_ready = sum(1 for it in esi_mine if it.get("status") == "ready")
    esi_active = len(esi_mine) - esi_ready
    g["ready_count"] = max(esi_ready, int(g["ready_count"]) - esi_ready)
    g["active_count"] = max(esi_active, int(g["active_count"]) - esi_active)
    g["total_runs"] = sum(int(it.get("runs") or 0) for it in esi_mine) + sum(
        int(it.get("runs") or 0) for it in g["items"] if it["kind"] == "local_plan" and it.get("status") == "planned"
    )
