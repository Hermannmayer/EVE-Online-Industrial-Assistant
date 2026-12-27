"""工业产线 ESI 双轨对账路由：汇总个人与军团在制作业并与本地计划只读比对。"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Query

from core.container import get_container
from core.logger import log
from services.esi import esi_oauth_service
from services.infra import name_resolver

router = APIRouter()

_ACTIVITY_LABELS: dict[int, str] = {
    1: "制造",
    3: "时间效率研究",
    4: "材料效率研究",
    5: "拷贝",
    8: "发明",
    9: "反应",
    11: "反应",
}


def _parse_iso_utc(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
    except ValueError:
        return None


def _format_remaining(seconds: int) -> str:
    sec = max(0, int(seconds))
    if sec <= 0:
        return "可交付"
    days, rem = divmod(sec, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    parts: list[str] = []
    if days > 0:
        parts.append(f"{days}天")
    if hours > 0:
        parts.append(f"{hours}小时")
    if days == 0 and minutes > 0:
        parts.append(f"{minutes}分钟")
    return "".join(parts) if parts else "不足1分钟"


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
        log.debug("ESI 工业作业补齐物品名失败", exc_info=True)
        return {}


def _load_local_active_plans() -> list[dict[str, Any]]:
    """读取本地 `production_plans` 中处于 `running` 或 `ready` 状态的计划（只读）。"""
    try:
        rows = get_container().db.query_all(
            "user",
            "SELECT id, product_type_id, product_name, runs, parallels, char_name, status "
            "FROM production_plans WHERE status IN ('running', 'ready')",
        )
        return [dict(r) for r in rows]
    except Exception:
        log.debug("读取本地在制工业计划失败", exc_info=True)
        return []


def _reconcile_with_local(jobs: list[dict[str, Any]], local_plans: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """比对游戏内作业与本地 `production_plans`，生成只读差异提示，绝不修改本地数据。"""
    diffs: list[dict[str, Any]] = []
    jobs_by_product: dict[int, list[dict[str, Any]]] = {}
    for job in jobs:
        pid = int(job.get("product_type_id") or 0)
        if pid > 0:
            jobs_by_product.setdefault(pid, []).append(job)

    plans_by_product: dict[int, list[dict[str, Any]]] = {}
    for plan in local_plans:
        pid = int(plan.get("product_type_id") or 0)
        if pid > 0:
            plans_by_product.setdefault(pid, []).append(plan)

    for pid, matched_plans in plans_by_product.items():
        matched_jobs = jobs_by_product.get(pid) or []
        plan_name = str(matched_plans[0].get("product_name") or pid)
        if not matched_jobs:
            diffs.append(
                {
                    "kind": "local_only",
                    "severity": "warning",
                    "product_type_id": pid,
                    "product_name": plan_name,
                    "plan_ids": [int(p["id"]) for p in matched_plans],
                    "message": f"本地有 {len(matched_plans)} 条在制/待交付计划「{plan_name}」，但游戏内未查到对应作业。",
                }
            )
            continue

        ready_jobs = [j for j in matched_jobs if j.get("status") == "ready"]
        running_plans = [p for p in matched_plans if str(p.get("status") or "").lower() == "running"]
        if ready_jobs and running_plans:
            diffs.append(
                {
                    "kind": "ready_mismatch",
                    "severity": "info",
                    "product_type_id": pid,
                    "product_name": plan_name,
                    "plan_ids": [int(p["id"]) for p in running_plans],
                    "job_ids": [int(j["job_id"]) for j in ready_jobs],
                    "message": f"游戏内已有 {len(ready_jobs)} 条「{plan_name}」作业可交付，但本地仍为 running。",
                }
            )

    for pid, matched_jobs in jobs_by_product.items():
        if pid not in plans_by_product:
            j_name = str(matched_jobs[0].get("product_name") or matched_jobs[0].get("blueprint_name") or pid)
            diffs.append(
                {
                    "kind": "esi_only",
                    "severity": "info",
                    "product_type_id": pid,
                    "product_name": j_name,
                    "job_ids": [int(j["job_id"]) for j in matched_jobs],
                    "message": f"游戏内有 {len(matched_jobs)} 条「{j_name}」在制作业，尚未建立本地对应计划。",
                }
            )

    return diffs


@router.get("/esi-jobs")
def get_esi_industry_jobs(
    scope: str = Query(default="all", pattern="^(all|personal|corp)$"),
) -> dict[str, Any]:
    """汇总所有已授权角色的个人/军团在制工业作业（按 `job_id` 去重），并与本地计划只读对账。"""
    tokens = esi_oauth_service.list_token_rows()
    if not tokens:
        return {
            "ok": False,
            "jobs": [],
            "summary": {"total": 0, "personal": 0, "corp": 0, "ready": 0, "active": 0},
            "reconcile_diffs": [],
            "errors": ["尚未绑定任何 ESI 角色，请先在人物设置中完成授权。"],
        }

    now_dt = datetime.now(UTC)
    seen_job_ids: set[int] = set()
    seen_corps: set[int] = set()
    raw_jobs: list[dict[str, Any]] = []
    errors: list[str] = []

    for row in tokens:
        cid = int(row.get("character_id") or 0)
        cname = str(row.get("character_name") or cid)
        if cid <= 0:
            continue

        if scope in ("all", "personal"):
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

        if scope in ("all", "corp"):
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
                errors.append(f"{cname}（军团）：{res.get('error') or '拉取失败'}")

    type_ids: set[int] = set()
    for j in raw_jobs:
        bp_tid = int(j.get("blueprint_type_id") or 0)
        prod_tid = int(j.get("product_type_id") or 0)
        if bp_tid > 0:
            type_ids.add(bp_tid)
        if prod_tid > 0:
            type_ids.add(prod_tid)
    type_names = _resolve_type_names(type_ids)

    jobs: list[dict[str, Any]] = []
    personal_count = 0
    corp_count = 0
    ready_count = 0
    active_count = 0

    for j in raw_jobs:
        jid = int(j.get("job_id") or 0)
        bp_tid = int(j.get("blueprint_type_id") or 0)
        prod_tid = int(j.get("product_type_id") or 0)
        activity_id = int(j.get("activity_id") or 0)
        start_dt = _parse_iso_utc(j.get("start_date"))
        end_dt = _parse_iso_utc(j.get("end_date"))
        raw_status = str(j.get("status") or "active").lower()

        remaining_seconds = 0
        progress_pct = 0.0
        if start_dt is not None and end_dt is not None and end_dt > start_dt:
            total_s = (end_dt - start_dt).total_seconds()
            elapsed_s = max(0.0, (now_dt - start_dt).total_seconds())
            progress_pct = round(min(100.0, (elapsed_s / total_s) * 100.0), 1)
        if end_dt is not None:
            remaining_seconds = max(0, int((end_dt - now_dt).total_seconds()))

        effective_status = (
            "ready"
            if (raw_status == "ready" or (raw_status == "active" and end_dt is not None and end_dt <= now_dt))
            else raw_status
        )
        if effective_status == "ready":
            progress_pct = 100.0
            ready_count += 1
        elif effective_status == "active":
            active_count += 1

        src = str(j["_source"])
        if src == "corp":
            corp_count += 1
        else:
            personal_count += 1

        jobs.append(
            {
                "job_id": jid,
                "source": src,
                "source_label": str(j["_source_label"]),
                "character_id": j["_char_id"],
                "character_name": j["_char_name"],
                "corporation_id": j["_corp_id"],
                "activity_id": activity_id,
                "activity_label": _ACTIVITY_LABELS.get(activity_id, f"作业 {activity_id}"),
                "blueprint_type_id": bp_tid,
                "blueprint_name": type_names.get(bp_tid) or str(bp_tid),
                "product_type_id": prod_tid,
                "product_name": type_names.get(prod_tid) or type_names.get(bp_tid) or str(prod_tid or bp_tid),
                "runs": int(j.get("runs") or 0),
                "status": effective_status,
                "progress_pct": progress_pct,
                "start_date": j.get("start_date"),
                "end_date": j.get("end_date"),
                "remaining_seconds": remaining_seconds,
                "remaining_text": _format_remaining(remaining_seconds),
            }
        )

    jobs.sort(key=lambda x: (0 if x["status"] == "ready" else 1, int(x["remaining_seconds"])))
    local_plans = _load_local_active_plans()
    reconcile_diffs = _reconcile_with_local(jobs, local_plans)

    return {
        "ok": True,
        "jobs": jobs,
        "summary": {
            "total": len(jobs),
            "personal": personal_count,
            "corp": corp_count,
            "ready": ready_count,
            "active": active_count,
        },
        "reconcile_diffs": reconcile_diffs,
        "errors": errors,
    }
