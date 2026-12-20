"""下线确认弹窗适配层（纯业务编排已下沉至 `services.plan_completion_service`）。"""

from __future__ import annotations

from core.container import get_container
from services import plan_completion_service
from ui_qml.bridge.message_dialog import FMessageDialog


def _bp_attempt_short(plan_id: int | None) -> int:
    return plan_completion_service.bp_attempt_short(plan_id, container=get_container())


def complete_plans(
    plans: list[dict],
    hangar_id: int,
    *,
    parent=None,
    ask_outcome: bool = True,
    allow_bp_short: bool = False,
    update_hangar: bool = True,
    hangar_ids: list[int] | None = None,
) -> dict:
    """将一批 ready 计划下线到指定机库（按需弹窗回填发明结果）。"""
    return plan_completion_service.complete_plans(
        plans,
        hangar_id,
        ask_outcome=ask_outcome,
        allow_bp_short=allow_bp_short,
        update_hangar=update_hangar,
        hangar_ids=hangar_ids,
        outcome_provider=(lambda pending: _ask_invention_outcomes(pending, parent)) if ask_outcome else None,
        container=get_container(),
    )


def complete_one_plan(parent, plan: dict) -> dict | None:
    """单行下线端到端：选产出机库 → 蓝图流程预检 → complete_plans → 失败告警。"""
    from services.inventory_manager import get_hangars
    from services.user_settings import get_default_hangar_id
    from ui_qml.bridge.complete_guard import confirm_bp_shortfall
    from ui_qml.bridge.complete_plans_bridge import CompletePlansQmlDialog as CompletePlansDialog

    dlg = CompletePlansDialog(
        [plan],
        get_hangars(),
        get_default_hangar_id("default_deposit_hangar_id"),
        parent,
    )
    if not dlg.exec():
        return None
    allow_bp_short = confirm_bp_shortfall(parent, [plan])
    if allow_bp_short is None:
        return None
    result = complete_plans([plan], dlg.selected_hangar_id(), parent=parent, allow_bp_short=allow_bp_short)
    if not result["completed"]:
        detail = "\n".join(result.get("failed_reasons") or []) or "、".join(result["failed"]) or "未知错误"
        FMessageDialog.warning(parent, "下线失败", detail)
        return None
    if result.get("shortfalls"):
        detail = "\n".join(note for note in (result.get("notices") or []) if "缺口" in note) or "流程缺口已记入审计列"
        FMessageDialog.information(parent, "下线完成（有流程缺口）", detail)
    return result


def _is_pending_invention(plan: dict) -> bool:
    return plan_completion_service.is_pending_invention(plan)


def _invention_defaults_from_sde(plan: dict) -> tuple[int, float]:
    return plan_completion_service.invention_defaults_from_sde(plan, container=get_container())


def _invention_attempts(plan: dict) -> int:
    return plan_completion_service.invention_attempts(plan)


def _invention_expected(plan: dict) -> tuple[int, int, int, int]:
    return plan_completion_service.invention_expected(plan, container=get_container())


def _invention_row(plan: dict) -> dict:
    return plan_completion_service.invention_row(plan, container=get_container())


def _ask_invention_outcomes(plans: list[dict], parent) -> dict[int, tuple[int, int]] | None:
    """回填本批待回填的发明行：多条一次列表，单条走单条对话框。"""
    if len(plans) == 1:
        one = _ask_invention_outcome(plans[0], parent)
        return None if one is None else {int(plans[0].get("id") or 0): one}

    from PySide6.QtWidgets import QDialog

    from ui_qml.bridge.invention_batch_bridge import InventionOutcomeListQmlDialog

    dlg = InventionOutcomeListQmlDialog([_invention_row(plan) for plan in plans], parent)
    if dlg.exec() != QDialog.DialogCode.Accepted:
        return None
    return dlg.outcome()


def _ask_invention_outcome(plan: dict, parent) -> tuple[int, int] | None:
    """弹出单条发明结果回填对话框；取消返回 None。"""
    from PySide6.QtWidgets import QDialog

    from domain.research import get_decryptor
    from ui_qml.bridge.invention_outcome_bridge import InventionOutcomeQmlDialog as InventionOutcomeDialog

    runs_per, expected_bpc, expected_runs, attempts = _invention_expected(plan)
    decryptor = get_decryptor(plan.get("decryptor_type_id"))

    dlg = InventionOutcomeDialog(
        plan_name=plan.get("product_name") or str(plan.get("id")),
        expected_runs=expected_runs,
        expected_bpc=expected_bpc,
        attempts=attempts,
        decryptor_name=decryptor.name if decryptor else "",
        runs_per_bpc=runs_per,
        parent=parent,
    )
    if dlg.exec() != QDialog.DialogCode.Accepted:
        return None
    return dlg.outcome()
