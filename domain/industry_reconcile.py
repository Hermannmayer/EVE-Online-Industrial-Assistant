"""产线对账与 ESI 作业去重纯领域决策模块（零 IO / 零服务层依赖）。"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

_PLAN_ACTIVITY_TO_ESI_ID: dict[str, int] = {
    "manufacturing": 1,
    "research_time": 3,
    "research_material": 4,
    "copying": 5,
    "invention": 8,
    "reaction": 9,
}
_ESI_ID_TO_CAPACITY_LINE: dict[int, str] = {
    1: "mfg",
    3: "sci",
    4: "sci",
    5: "sci",
    8: "sci",
    9: "rxn",
}


def parse_iso_utc(raw: str | None) -> datetime | None:
    """将 ISO-8601 时间串解析为带 UTC 时区的 datetime；无法解析返回 None。"""
    if not raw:
        return None
    text = str(raw).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def format_remaining(end_date: str | None, *, now: datetime | None = None) -> tuple[int | None, str]:
    """计算距离作业完成的剩余秒数与人类可读中文文案。"""
    dt = parse_iso_utc(end_date)
    if dt is None:
        return None, "—"
    cur = now or datetime.now(UTC)
    sec = int((dt - cur).total_seconds())
    if sec <= 0:
        return 0, "已完成"
    days, rem = divmod(sec, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    if days > 0:
        return sec, f"{days}天 {hours}时"
    if hours > 0:
        return sec, f"{hours}时 {minutes}分"
    return sec, f"{max(1, minutes)}分"


def plan_activity_id(activity: str | None) -> int:
    """将本地计划 activity 字符串映射为 ESI activity_id。"""
    key = (activity or "manufacturing").strip().lower()
    return _PLAN_ACTIVITY_TO_ESI_ID.get(key, 1)


def norm_activity_bucket(activity_id: int) -> str:
    """将 ESI activity_id 归类为 manufacturing / science / reaction 桶。"""
    if activity_id == 1:
        return "manufacturing"
    if activity_id in (9, 11):
        return "reaction"
    return "science"


def esi_activity_to_capacity_line(activity_id: int | None) -> str:
    """将 ESI 作业 activity_id 映射为人物产线容量键（mfg / sci / rxn）。"""
    aid = int(activity_id or 1)
    if aid == 11:
        return "rxn"
    return _ESI_ID_TO_CAPACITY_LINE.get(aid, "sci")


def compute_deduped_line_counts(
    local_plans: list[dict[str, Any]],
    active_esi_jobs: list[dict[str, Any]],
    bound_job_ids: set[int],
    bound_plan_ids: set[int],
) -> dict[str, int]:
    """按「已绑定合并 + 未绑定去重」口径计算活跃产线占用数。"""
    active_jobs = [j for j in active_esi_jobs if str(j.get("status") or "active") == "active"]
    unbound_jobs = [j for j in active_jobs if int(j.get("job_id") or 0) not in bound_job_ids]
    unbound_plans = [p for p in local_plans if int(p.get("id") or 0) not in bound_plan_ids]
    counts = {"mfg": 0, "sci": 0, "rxn": 0}
    for job in active_jobs:
        counts[esi_activity_to_capacity_line(job.get("activity_id"))] += 1
    for plan in unbound_plans:
        counts[esi_activity_to_capacity_line(plan_activity_id(plan.get("activity")))] += 1
    counts["bound_jobs"] = len(active_jobs) - len(unbound_jobs)
    counts["unbound_jobs"] = len(unbound_jobs)
    counts["unbound_plans"] = len(unbound_plans)
    return counts


__all__ = [
    "compute_deduped_line_counts",
    "esi_activity_to_capacity_line",
    "format_remaining",
    "norm_activity_bucket",
    "parse_iso_utc",
    "plan_activity_id",
]
