"""产线启动小助手的纯 Python 计算与筛选服务（零 Qt 依赖）。"""

from __future__ import annotations

from core.logger import log
from services.esi.char_capacity import active_lines_by_category, line_label, max_lines_for_category
from services.esi.char_config_resolver import load_all_data
from services.industry import plan_execution
from services.industry.plan_category import CATEGORY_MANUFACTURING
from services.industry.plan_service import group_and_sort_plans
from services.infra.ui_text import text as t


def fmt_hms(seconds) -> str:
    """将秒数格式化为 `HH:MM:SS`。"""
    seconds = max(int(seconds or 0), 0)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def fmt_remaining(plan: dict) -> str:
    """返回运行中计划的剩余时长文案。"""
    rem = plan_execution.remaining_seconds(plan)
    if rem is None:
        return ""
    if rem <= 0:
        return t("已超时", "Overdue")
    return fmt_hms(rem)


def char_status(per_line: dict[str, tuple[int, int]], line_types: tuple[str, ...]) -> tuple[str, str]:
    """根据每类产线 `(占用, 上限)` 返回 `(状态文案, 语义色 token)`。"""
    active_total = sum(per_line.get(line, (0, 0))[0] for line in line_types)
    max_total = sum(per_line.get(line, (0, 0))[1] for line in line_types)
    if active_total > max_total:
        return t(f"超员 +{active_total - max_total}", f"Over capacity +{active_total - max_total}"), "ACCENT_RED"
    if active_total == 0:
        return t("空闲", "Idle"), "ACCENT_GREEN"
    return t("生产中", "Producing"), "PRIMARY"


def compute_occupancy_snapshot(
    all_plans: list[dict],
    char_list: list[str],
    line_types: tuple[str, ...],
) -> tuple[dict, list[dict], str, int]:
    """计算产线占用面板快照，返回 `(usage, raw_rows, summary, slot_total)`。"""
    usage_map = active_lines_by_category(all_plans)
    chars_data = load_all_data().get("characters", {}) or {}
    chars = list(char_list)
    for c in usage_map:
        if c and c not in chars:
            chars.append(c)
    if not chars:
        return (
            usage_map,
            [],
            t("（无人物配置，请在人物设置中添加）", "(No characters configured; add them in character settings)"),
            1,
        )

    per_char: list[tuple[str, dict[str, tuple[int, int]]]] = []
    line_caps: dict[str, int] = dict.fromkeys(line_types, 0)
    active_total = 0
    max_total = 0
    for char in chars:
        skills = (chars_data.get(char, {}) or {}).get("skills", {}) or {}
        usage = usage_map.get(char or "", {})
        per_line: dict[str, tuple[int, int]] = {}
        for line in line_types:
            mx = max_lines_for_category(char, line, skills=skills)
            active = usage.get(line, 0)
            per_line[line] = (active, mx)
            line_caps[line] = max(line_caps[line], mx)
            active_total += active
            max_total += mx
        per_char.append((char, per_line))

    slot_total = max(sum(line_caps.values()), 1)
    raw_rows: list[dict] = []
    for char, per_line in per_char:
        status_text, status_token = char_status(per_line, line_types)
        lines_data = [
            {
                "line": line,
                "label": line_label(line),
                "active": int(per_line[line][0]),
                "max": int(per_line[line][1]),
                "cap": int(line_caps[line]),
            }
            for line in line_types
        ]
        raw_rows.append(
            {
                "name": char or t("(未分配)", "(Unassigned)"),
                "lines": lines_data,
                "statusText": status_text,
                "statusToken": status_token,
                "slotTotal": slot_total,
            }
        )
    summary = t(
        f"{len(chars)} 人物 · 占用 {active_total}/{max_total}",
        f"{len(chars)} characters · {active_total}/{max_total} lines in use",
    )
    return usage_map, raw_rows, summary, slot_total


def filter_launcher_plans(
    all_plans: list[dict],
    *,
    cats: frozenset[str] | None,
    char_filter: str | None,
    collapsed: set[int],
) -> tuple[list[dict], list[dict]]:
    """按组排序、自动展开已完成组并应用类别/角色/折叠筛选，返回 `(full, visible)`。"""
    full = group_and_sort_plans(all_plans)
    for p in full:
        gid = int(p.get("group_id") or 0)
        if gid and int(p.get("child_level") or 0) == 0 and not p.get("_pending_children"):
            collapsed.discard(gid)

    def _match(plan: dict) -> bool:
        if cats is not None and str(plan.get("category") or CATEGORY_MANUFACTURING) not in cats:
            return False
        if char_filter is None:
            return True
        return bool((plan.get("char_name") or "").strip() == char_filter)

    def _is_collapsed_child(plan: dict) -> bool:
        gid = int(plan.get("group_id") or plan.get("group_number") or 0)
        return bool(gid and int(plan.get("child_level") or plan.get("sub_level") or 0) > 0 and gid in collapsed)

    visible = [p for p in full if _match(p) and not _is_collapsed_child(p)]
    return full, visible


def compute_shortfall_count(
    plan: dict,
    *,
    mat_hangar_id: int | None,
    stock: dict[int, int] | None,
    all_plans: list[dict],
) -> int:
    """计算待生产计划的材料缺口种数；异常时记录日志并返回 0。"""
    if not mat_hangar_id:
        return 0
    try:
        missing = [
            r
            for r in plan_execution.check_materials(plan, mat_hangar_id, stock=stock, all_plans=all_plans)
            if (r.get("missing") or 0) > 0
        ]
        return len(missing)
    except Exception:
        log.exception("材料缺口计算失败 plan_id=%s", plan.get("id"))
        return 0
