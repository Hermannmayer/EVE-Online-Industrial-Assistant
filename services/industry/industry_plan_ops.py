"""工业计划表格的删行级联与子项重放业务编排（零 Qt 依赖）。"""

from __future__ import annotations

from typing import Any

from core.constants import PLAN_RUNNING_STATUSES
from core.container import get_container
from core.logger import log

RUNNING_STATUSES = PLAN_RUNNING_STATUSES


def plan_level(plan: dict) -> int:
    """返回计划层级：0 为母项，>0 为子项。"""
    return int(plan.get("child_level") or plan.get("sub_level") or 0)


def rebuild_subitems_safe() -> None:
    """幂等联动重放子项；异常时记录日志不抛出。"""
    from services.industry.plan_rebuild import rebuild_children

    try:
        rebuild_children()
    except Exception:
        log.exception("自动重放子项失败")


def cascade_children(
    deleted_rows: list[dict],
    *,
    exclude: set[int],
    container: Any = None,
) -> tuple[list[dict], list[dict]]:
    """计算被删子项的连带子孙，返回 `(要删除的子项行, 因在产而保留的子项行)`。"""
    removed_types = {int(p["product_type_id"]) for p in deleted_rows if plan_level(p) > 0 and p.get("product_type_id")}
    if not removed_types:
        return [], []
    from services.industry.plan_decompose import collect_removed_child_ids

    c = container if container is not None else get_container()
    all_children = c.plan_repo.get_all_sub_plans()
    doomed = collect_removed_child_ids(all_children, removed_types) - exclude
    if not doomed:
        return [], []
    rows = [r for r in all_children if int(r["id"]) in doomed]
    kept = [r for r in rows if (r.get("status") or "").lower() in RUNNING_STATUSES]
    kept_ids = {int(r["id"]) for r in kept}
    return [r for r in rows if int(r["id"]) not in kept_ids], kept


def build_delete_confirmation_text(
    deleted_rows: list[dict],
    selected_ids: set[int],
    target_ids: set[int],
    kept_running: list[dict],
) -> str:
    """构造删除产线确认弹窗文案。"""
    running = [p for p in deleted_rows if (p.get("status") or "").lower() in RUNNING_STATUSES]
    if running:
        names = "、".join(str(p.get("product_name") or p.get("id")) for p in running[:3])
        if len(running) > 3:
            names += f" 等 {len(running)} 条"
        text = (
            f"要删除的 {len(target_ids)} 条产线里有 {len(running)} 条正在生产：{names}。\n\n"
            "「删除产线」将解除蓝图绑定，并删除这些计划行及其连带的子项。\n"
            "已扣减的材料不会返还，库存不动（与游戏「取消产线只退蓝图」一致）。\n\n"
            "若只是软件误点、游戏尚未开造，请改用「撤销启动（返还材料）」。\n\n"
            "确定继续？"
        )
    else:
        extra = (
            f"，其中连带子项 {len(target_ids) - len(selected_ids)} 条" if len(target_ids) > len(selected_ids) else ""
        )
        text = f"确定删除 {len(selected_ids)} 条产线{extra}？\n\n蓝图绑定会解除，库存材料不动。"
    if kept_running:
        text += f"\n\n另有 {len(kept_running)} 条在产子项不会删除（在产产线不砍）。"
    return text


def delete_plans_with_cascade(
    deleted_rows: list[dict],
    target_ids: set[int],
    *,
    container: Any = None,
) -> None:
    """释放蓝图绑定、删除计划行并按母项/子项规则重放子项。"""
    from services.industry import plan_execution
    from services.industry.plan_rebuild import rebuild_children

    c = container if container is not None else get_container()
    for pid in target_ids:
        plan_execution.release_blueprint(pid)

    c.plan_repo.delete_many(sorted(target_ids))

    mothers = [p for p in deleted_rows if plan_level(p) == 0]
    if mothers:
        rebuild_children(create=False, prune=True)
        for gid in {int(p.get("group_number") or 0) for p in mothers} - {0}:
            plan_execution.remove_completed_children(gid)
    else:
        rebuild_children()
