"""下线确认与发明结果回填的纯 Python 业务编排（零 Qt 依赖）。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from core.container import get_container
from core.logger import log
from services.industry import plan_execution
from services.industry.industry_dialog_queries import set_plan_deposit_hangar

OutcomeProvider = Callable[[list[dict]], dict[int, tuple[int, int]] | None]


def bp_attempt_short(plan_id: int | None, *, container: Any = None) -> int:
    """读取计划完成时落库的 `bp_attempt_short` 审计值；无缺口或无 ID 时返回 0。"""
    if not plan_id:
        return 0
    c = container if container is not None else get_container()
    repo = getattr(c, "plan_repo", None)
    if repo is not None:
        return int(repo.get_bp_attempt_short(int(plan_id)))
    db = getattr(c, "db", None)
    if db is None:
        return 0
    from services.repositories.plan_repository import PlanRepository

    return PlanRepository(db).get_bp_attempt_short(int(plan_id))


def is_pending_invention(plan: dict) -> bool:
    """判断是否为尚未回填实际产出的发明计划。"""
    from services.industry.plan_job_kinds import normalize

    return normalize(plan.get("activity")) == "invention" and plan.get("actual_output_runs") is None


def invention_defaults_from_sde(plan: dict, *, container: Any = None) -> tuple[int, float]:
    """从 SDE 读取发明计划的 `(基础流程数, 基础成功率)`；查不到返回 `(0, 0.0)`。"""
    from services.industry.research_plans import invention_base_runs, resolve_invention_source

    t2_bp = int(plan.get("blueprint_type_id") or plan.get("product_type_id") or 0)
    if not t2_bp:
        return 0, 0.0
    c = container if container is not None else get_container()
    try:
        with c.db.connect("bp", "ref") as conn:
            src = resolve_invention_source(conn, t2_bp)
            if not src:
                return 0, 0.0
            base_runs = invention_base_runs(conn, t2_bp, int(src["t1_blueprint_type_id"]))
            probability = next(
                (
                    float(o.get("base_probability") or 0.0)
                    for o in (src.get("outcomes") or [])
                    if int(o.get("blueprint_type_id") or 0) == t2_bp
                ),
                0.0,
            )
    except Exception:
        log.exception("读取发明基础数据失败 plan=%s", plan.get("id"))
        return 0, 0.0
    return base_runs, probability


def invention_attempts(plan: dict) -> int:
    """返回发明计划总尝试次数（优先 breakdown 权威值，否则 `runs * parallels`）。"""
    scored = int((plan.get("breakdown") or {}).get("attempts") or 0)
    if scored > 0:
        return scored
    return max(int(plan.get("runs") or 1), 1) * max(int(plan.get("parallels") or 1), 1)


def invention_expected(plan: dict, *, container: Any = None) -> tuple[int, int, int, int]:
    """返回 `(每次成功流程数, 期望成功产线数, 期望总流程数, 总尝试次数)`。"""
    from domain.research import get_decryptor, invention_output_runs

    bd = plan.get("breakdown") or {}
    attempts = invention_attempts(plan)
    expected_runs = int(bd.get("expected_runs") or bd.get("output_runs") or 0)
    runs_per = int(bd.get("runs_per_bpc") or 0)
    expected_bpc = int(bd.get("expected_bpc") or 0)
    decryptor = get_decryptor(plan.get("decryptor_type_id"))

    if runs_per <= 0 or expected_bpc <= 0:
        base_runs, base_probability = invention_defaults_from_sde(plan, container=container)
        if runs_per <= 0:
            runs_per = invention_output_runs(base_runs, decryptor)
        if expected_bpc <= 0:
            rate = bd.get("success_rate")
            expected_bpc = round(attempts * (float(rate) if rate is not None else base_probability))
    if expected_bpc <= 0:
        expected_bpc = attempts
    if runs_per <= 0 and expected_bpc > 0 and expected_runs > 0:
        runs_per = max(1, expected_runs // expected_bpc)
    if expected_runs <= 0 and runs_per > 0:
        expected_runs = expected_bpc * runs_per
    return runs_per, expected_bpc, expected_runs, attempts


def invention_row(plan: dict, *, container: Any = None) -> dict:
    """构造发明回填批量对话框的单行只读视图数据。"""
    from domain.research import get_decryptor

    runs_per, expected_bpc, _expected_runs, attempts = invention_expected(plan, container=container)
    decryptor = get_decryptor(plan.get("decryptor_type_id"))
    return {
        "plan_id": plan.get("id"),
        "name": plan.get("product_name") or str(plan.get("id")),
        "attempts": attempts,
        "decryptor": decryptor.name if decryptor else "不使用",
        "runs_per_bpc": runs_per,
        "expected_bpc": expected_bpc,
    }


def complete_plans(
    plans: list[dict],
    hangar_id: int,
    *,
    ask_outcome: bool = True,
    allow_bp_short: bool = False,
    update_hangar: bool = True,
    hangar_ids: list[int] | None = None,
    outcome_provider: OutcomeProvider | None = None,
    container: Any = None,
) -> dict:
    """批量下线 ready 计划并执行入库，返回统计与告警明细字典。"""
    c = container if container is not None else get_container()
    completed = 0
    deposited = 0
    removed = 0
    failed: list[str] = []
    failed_reasons: list[str] = []
    skipped: list[str] = []
    shortfalls: list[dict] = []
    notices: list[str] = []
    scalar_deposit = hangar_id if hangar_id and hangar_id > 0 else None

    pending_indexes: set[int] = set()
    outcomes: dict[int, tuple[int, int]] = {}
    if ask_outcome and outcome_provider is not None:
        pending_indexes = {i for i, plan in enumerate(plans) if is_pending_invention(plan)}
        if pending_indexes:
            batch = outcome_provider([plans[i] for i in sorted(pending_indexes)])
            if batch is not None:
                outcomes = batch

    for i, plan in enumerate(plans):
        if update_hangar:
            if hangar_ids is not None:
                one = hangar_ids[i] if i < len(hangar_ids) else hangar_id
                deposit = one if one and one > 0 else None
            else:
                deposit = scalar_deposit
            set_plan_deposit_hangar(c.db, plan["id"], deposit)
        actual = None
        actual_bpc = None
        if i in pending_indexes:
            outcome = outcomes.get(int(plan.get("id") or 0))
            if outcome is None:
                skipped.append(plan.get("product_name") or str(plan.get("id")))
                continue
            actual, actual_bpc = outcome
        res = plan_execution.complete_plan(
            plan,
            actual_output_runs=actual,
            actual_bpc_count=actual_bpc,
            allow_bp_short=allow_bp_short,
        )
        if res.get("ok"):
            completed += 1
            if res.get("deposited"):
                deposited += 1
            removed += int(res.get("removed") or 0)
            name = plan.get("product_name") or str(plan.get("id"))
            gap = bp_attempt_short(plan.get("id"), container=c)
            if gap > 0:
                shortfalls.append({"name": name, "gap": gap})
                notices.append(
                    f"{name}：发明声明尝试数超过绑定 BPC 可用流程，缺口 {gap} 已记入审计列"
                    "（材料按声明扣、输入流程按实际扣）"
                )
            elif res.get("message"):
                notices.append(f"{name}：{res['message']}")
        else:
            name = plan.get("product_name") or str(plan.get("id"))
            failed.append(name)
            failed_reasons.append(f"{name}：{res.get('message') or '未知原因'}")
    return {
        "completed": completed,
        "deposited": deposited,
        "removed": removed,
        "failed": failed,
        "skipped": skipped,
        "failed_reasons": failed_reasons,
        "shortfalls": shortfalls,
        "notices": notices,
    }
