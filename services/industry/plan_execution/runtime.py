"""生产计划执行的计时、成本快照解析与运行期容器转发。"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from core.constants import PLAN_RUNNING_STATUSES
from core.logger import log
from services.industry.plan_bp_binding import _placeholders

_TIME_FMT = "%Y-%m-%d %H:%M:%S"


def _container():
    """转发到包级 `_container`，使子模块随 `plan_execution._container` 的替换而变。"""
    from services.industry import plan_execution

    return plan_execution._container()


def parse_cost_snapshot(raw: str | None) -> dict:
    """解析 `material_cost_snapshot` JSON → ``{"total": float | None, "unit": {type_id: 单价}}``。

    启动时写入的格式：
    ``{"total": <启动时材料总成本>, "unit": {"<type_id>": <扣减时加权平均单价>}}``。

    空串 / 非 JSON / 结构异常 → 返回 ``{}``，调用方据此回退旧口径 ——
    快照损坏不应阻断完成或撤销。
    """
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        log.warning("成本快照 JSON 解析失败，本次回退旧口径")
        return {}
    if not isinstance(data, dict):
        return {}
    unit: dict[int, float] = {}
    for k, v in (data.get("unit") or {}).items():
        try:
            unit[int(k)] = float(v)
        except (TypeError, ValueError):
            continue
    total = data.get("total")
    return {"total": float(total) if isinstance(total, int | float) else None, "unit": unit}


def _snapshot_total(raw: str | None) -> float | None:
    """快照里的材料总成本；无快照返回 None（调用方回退 material_cost）。"""
    return parse_cost_snapshot(raw).get("total")


def _now_str() -> str:
    return datetime.now(UTC).strftime(_TIME_FMT)


def remaining_seconds(plan: dict, *, now: datetime | None = None) -> int | None:
    """倒计时剩余秒数。非进行中 / 无 started_at / 无时长 → None；已超时返回负值。

    now 可注入便于测试；started_at 以 naive UTC 解析（存储格式 "%Y-%m-%d %H:%M:%S"）。
    """
    if plan.get("status") not in PLAN_RUNNING_STATUSES:
        return None
    started = plan.get("started_at")
    duration = float(plan.get("calculated_time") or 0)
    if not started or duration <= 0:
        return None
    try:
        started_dt = datetime.strptime(started, _TIME_FMT)
    except (ValueError, TypeError):
        return None
    now_dt = now or datetime.now(UTC)
    if now_dt.tzinfo is not None:
        now_dt = now_dt.replace(tzinfo=None)
    return int((started_dt + timedelta(seconds=duration) - now_dt).total_seconds())


def expire_overdue_plans(db=None) -> int:
    """把已超时的进行中计划置为 ready（重启补算）。返回受影响行数。

    db: 可选注入的 DatabaseManager（便于测试）；None 时用 get_container().db。
    """
    db_mgr = db or _container().db
    now = datetime.now(UTC).replace(tzinfo=None)
    overdue: list[int] = []
    with db_mgr.connect("user") as conn:
        rows = conn.execute(
            "SELECT id, started_at, calculated_time FROM production_plans "
            f"WHERE status IN ({_placeholders(PLAN_RUNNING_STATUSES)}) AND started_at IS NOT NULL",
            PLAN_RUNNING_STATUSES,
        ).fetchall()
        for pid, started, dur in rows:
            try:
                started_dt = datetime.strptime(started, _TIME_FMT)
            except (ValueError, TypeError):
                continue
            if not dur or float(dur) <= 0:
                continue
            if (started_dt + timedelta(seconds=float(dur))) <= now:
                overdue.append(pid)
        updated = 0
        if overdue:
            ph = ",".join("?" for _ in overdue)
            cur = conn.execute(
                f"UPDATE production_plans SET status='ready' WHERE id IN ({ph}) "
                f"AND status IN ({_placeholders(PLAN_RUNNING_STATUSES)})",
                [*overdue, *PLAN_RUNNING_STATUSES],
            )
            updated = cur.rowcount
    return updated
