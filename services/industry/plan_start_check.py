"""产线启动条件判定 — 纯逻辑，无 DB/Qt。

供产线启动小助手判断"该行是否可启动 / 为何不可启动"：
  缺料、无材料机库、无可用蓝图、母项有子项未完成 → 按钮留白 + 状态栏原因。
母项（child_level==0）依赖子项产物，子项未完成则母项不可启动。
"""

from __future__ import annotations

from core.constants import PLAN_RUNNING_STATUSES, PLAN_STATUS_PENDING, PLAN_UNFINISHED_STATUSES
from services.infra.ui_text import is_english
from services.infra.ui_text import text as t

# 非待生产状态 → (类别码, 原因文案)。码供 UI 选短标签，文案供 tooltip，
# 同一处定义保证两者永不漂移。
_STATUS_BLOCK = {
    "in_progress": ("status_running", "生产中"),
    "running": ("status_running", "生产中"),
    "ready": ("status_ready", "待下线"),
    "completed": ("status_done", "已完成"),
    "done": ("status_done", "已完成"),
}

_STATUS_BLOCK_EN = {
    "in_progress": ("status_running", "In production"),
    "running": ("status_running", "In production"),
    "ready": ("status_ready", "Ready to deliver"),
    "completed": ("status_done", "Completed"),
    "done": ("status_done", "Completed"),
}


def _plan_group_id(plan: dict) -> int:
    return int(plan.get("group_id") or plan.get("group_number") or 0)


def _plan_level(plan: dict) -> int:
    return int(plan.get("child_level") or plan.get("sub_level") or 0)


def is_parent(plan: dict) -> bool:
    """母项：child_level==0 且有组（有子项才可能构成组）。"""
    return _plan_level(plan) == 0 and bool(_plan_group_id(plan))


def _source_mother_tokens(plan: dict) -> set[str]:
    raw = str(plan.get("source_mother_ids") or "")
    return {t.strip() for t in raw.split(",") if t.strip()}


def _child_belongs_to_parent(child: dict, parent: dict) -> bool:
    """判断 `child` 是否为 `parent` 的下级依赖（母项看组内/共享子项，子项看更深层级孙项）。"""
    parent_lvl = _plan_level(parent)
    if parent_lvl == 0:
        if not is_parent(parent):
            return False
        return _child_belongs_to_mother(child, _plan_group_id(parent), str(parent.get("id") or ""))
    if _plan_level(child) <= parent_lvl:
        return False
    parent_tid = int(parent.get("product_type_id") or 0)
    if parent_tid <= 0 or int(child.get("component_parent_type_id") or 0) != parent_tid:
        return False
    parent_gid = _plan_group_id(parent)
    child_gid = _plan_group_id(child)
    if parent_gid and child_gid == parent_gid:
        return True
    if child_gid == -1:
        return True
    parent_sources = _source_mother_tokens(parent)
    child_sources = _source_mother_tokens(child)
    return bool(parent_sources and child_sources and (parent_sources & child_sources))


def children_running(plan: dict, all_plans: list[dict]) -> bool:
    """计划存在 in_progress/running 的直接下级子项或孙项 → True。"""
    return any(
        _child_belongs_to_parent(p, plan) and (p.get("status") or "").lower() in PLAN_RUNNING_STATUSES
        for p in all_plans
    )


def _child_belongs_to_mother(child: dict, mother_gid: int, mother_pid: str) -> bool:
    if _plan_level(child) <= 0:
        return False
    if mother_gid and _plan_group_id(child) == mother_gid:
        return True
    if mother_pid:
        raw = str(child.get("source_mother_ids") or "")
        if raw and mother_pid in {t.strip() for t in raw.split(",") if t.strip()}:
            return True
    return False


def pending_children_count(plan: dict, all_plans: list[dict]) -> int:
    """计划未完成（pending/in_progress/ready）的下级子项/孙项数，供「等待 N 条子项」展示。"""
    return sum(
        1
        for p in all_plans
        if _child_belongs_to_parent(p, plan) and (p.get("status") or "").lower() in PLAN_UNFINISHED_STATUSES
    )


def plan_start_block(
    plan: dict,
    mat_hangar_id: int | None,
    all_plans: list[dict],
    *,
    shortfall_count: int = 0,
    bp_short: str | None = None,
    allow_short: bool = False,
    blueprint_ready: bool | None = None,
) -> tuple[str, str] | None:
    """启动阻塞的**唯一真源**：返回 `(类别码, 原因文案)`；None = 可启动。

    判定顺序：status 非待生产 → 材料机库未设置 → 缺料 → 输入蓝图不可用 →
    蓝图流程不足 → 母项子项未完成。`plan_start_block_reason` 是本函数的文案投影，
    UI 用类别码选动作槽短标签、用文案做 tooltip —— 两者同源，不会漂移。

    类别码：status_running / status_ready / status_done / status_other /
    no_mat_hangar / material_short / blueprint_missing / blueprint_short /
    children_running / waiting_children。

    入参含义同 `plan_start_block_reason` 的 docstring。
    """
    status = (plan.get("status") or "").lower()
    if status != PLAN_STATUS_PENDING:
        block_map = _STATUS_BLOCK_EN if is_english() else _STATUS_BLOCK
        if status in block_map:
            return block_map[status]
        return "status_other", t(f"状态「{status}」不可启动", f'Status "{status}" cannot start')
    if not mat_hangar_id:
        return "no_mat_hangar", t("材料机库未设置", "No material hangar set")
    if shortfall_count > 0 and not allow_short:
        return "material_short", t(
            f"材料不足 {shortfall_count} 种",
            f"Insufficient materials ({shortfall_count} types)",
        )
    ready = blueprint_ready
    if ready is None:
        ready = bool(plan.get("has_image") or plan.get("assigned_blueprint_id"))
    if not ready:
        from services.industry.plan_job_kinds import input_blueprint_hint

        return "blueprint_missing", input_blueprint_hint(plan.get("activity"))
    if bp_short and not allow_short:
        return "blueprint_short", bp_short
    if children_running(plan, all_plans):
        return "children_running", t("子项产线运行中", "Child plan lines are running")
    pending = pending_children_count(plan, all_plans)
    if pending:
        return "waiting_children", t(
            f"等待 {pending} 条子项完成",
            f"Waiting for {pending} child plan{'s' if pending != 1 else ''} to finish",
        )
    return None


def plan_start_block_reason(
    plan: dict,
    mat_hangar_id: int | None,
    all_plans: list[dict],
    *,
    shortfall_count: int = 0,
    bp_short: str | None = None,
    allow_short: bool = False,
    blueprint_ready: bool | None = None,
) -> str | None:
    """返回阻止启动的原因文本；None = 可启动（`plan_start_block` 的文案投影）。

    `bp_short`: 蓝图流程不足的原因文本（由调用方用
    `services.industry.plan_execution.binding_shortfall(plan_id)` 预检后注入 ——
    本函数是纯逻辑、不碰 DB）。
    `allow_short`: 打开后跳过**可强制**的两个软阻塞（缺料、蓝图流程不足）；
    其余阻塞（机库未设置 / 无蓝图 / 等子项）不受影响。
    blueprint_ready: 是否已绑定可用输入蓝图。None（默认）= 按旧口径
        用 plan 的 has_image / assigned_blueprint_id 推断；
        调用方拿到更准的信息（plan_execution.plan_blueprint_ready）时应显式传入。
    """
    block = plan_start_block(
        plan,
        mat_hangar_id,
        all_plans,
        shortfall_count=shortfall_count,
        bp_short=bp_short,
        allow_short=allow_short,
        blueprint_ready=blueprint_ready,
    )
    return block[1] if block else None


def can_force_start(
    plan: dict,
    mat_hangar_id: int | None,
    all_plans: list[dict],
    *,
    shortfall_count: int,
    bp_short: str | None = None,
    blueprint_ready: bool | None = None,
) -> bool:
    """缺料 / 蓝图流程不足 是否为**唯一**阻塞 → 允许「仍要启动」（与计划表格同口径）。

    复用 `plan_start_block_reason`：把 allow_short 打开后再看还有没有别的阻塞
    （材料机库未设置 / 无可用蓝图 / 母项子项未完成），有则不可强制。
    """
    if shortfall_count <= 0 and not bp_short:
        return False
    return (
        plan_start_block_reason(
            plan,
            mat_hangar_id,
            all_plans,
            shortfall_count=shortfall_count,
            bp_short=bp_short,
            allow_short=True,
            blueprint_ready=blueprint_ready,
        )
        is None
    )
