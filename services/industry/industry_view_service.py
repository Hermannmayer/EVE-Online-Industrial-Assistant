"""工业计划页面筛选、库存指纹与缺料标注业务服务（零 Qt 依赖）。"""

from __future__ import annotations

from collections.abc import Mapping

from core.logger import log
from services.infra.ui_text import text as t


def status_match(
    row: dict,
    filter_key: str,
    status_filters: Mapping[str, set[str] | frozenset[str] | None],
) -> bool:
    """判断计划行是否命中状态筛选键。"""
    allowed = status_filters.get(filter_key)
    return allowed is None or str(row.get("status") or "").lower() in allowed


def category_match(row: dict, line: str) -> bool:
    """判断计划行是否命中产线类别筛选（空串表示全部）。"""
    if not line:
        return True
    from services.esi.char_capacity import capacity_line_for_category

    return capacity_line_for_category(str(row.get("category") or "")) == line


def filter_visible_plans(
    rows: list[dict],
    status_filter: str,
    category_filter: str,
    status_filters: Mapping[str, set[str] | frozenset[str] | None],
) -> list[dict]:
    """按状态与产线类别筛出可见计划行。"""
    return [r for r in rows if status_match(r, status_filter, status_filters) and category_match(r, category_filter)]


def fetch_material_stock(hangar_ids: set[int]) -> dict[int, dict[int, int]]:
    """按机库批量读取库存快照；单机库失败时退化为空字典。"""
    from services.storage import inventory_manager

    out: dict[int, dict[int, int]] = {}
    for hid in hangar_ids:
        try:
            out[hid] = inventory_manager.get_hangar_stock(hid)
        except Exception:
            log.exception("读取机库库存失败: %s", hid)
            out[hid] = {}
    return out


def compute_material_fingerprint(rows: list[dict]) -> tuple:
    """计算待生产行及其材料机库库存的内容指纹。"""
    from services.storage import inventory_manager

    pending = [r for r in rows if (r.get("status") or "") == "pending"]
    hids = sorted({int(r["mat_hangar_id"]) for r in pending if r.get("mat_hangar_id")})
    stock_fp: list[frozenset | None] = []
    for hid in hids:
        try:
            stock_fp.append(frozenset(inventory_manager.get_hangar_stock(hid).items()))
        except Exception:
            stock_fp.append(None)
    plans_fp = tuple(
        (r.get("id"), r.get("runs"), r.get("parallels"), r.get("me_level"), r.get("mat_hangar_id")) for r in pending
    )
    return (tuple(hids), tuple(stock_fp), plans_fp)


def annotate_material_status(
    rows: list[dict],
    *,
    stock_by_hangar: dict[int, dict[int, int]] | None = None,
) -> None:
    """为待生产计划就地标注 `material_status` / `material_waiting` 等派生字段。"""
    from services.industry.plan_execution import _pending_children_output_by_type, check_materials
    from services.industry.plan_start_check import pending_children_count

    pending = [r for r in rows if (r.get("status") or "") == "pending"]
    if not pending:
        return
    hids = {int(r["mat_hangar_id"]) for r in pending if r.get("mat_hangar_id")}
    stock = stock_by_hangar if stock_by_hangar is not None else fetch_material_stock(hids)
    from_children = _pending_children_output_by_type(rows)
    for r in pending:
        r["material_status"] = None
        r["material_short_tip"] = ""
        waiting = pending_children_count(r, rows)
        r["material_waiting"] = waiting
        r["material_waiting_tip"] = (
            t(
                f"等待 {waiting} 条子项完成",
                f"Waiting for {waiting} child plan{'s' if waiting != 1 else ''} to finish",
            )
            if waiting
            else ""
        )
        hid = r.get("mat_hangar_id")
        if not hid:
            continue
        try:
            res = check_materials(r, int(hid), stock=stock.get(int(hid)), all_plans=from_children)
        except Exception:
            log.exception("材料判定失败: %s", r.get("id"))
            continue
        short = [x for x in res if (x.get("missing") or 0) > 0]
        if not short:
            continue
        r["material_status"] = "short"
        tip = "\n".join(
            t(
                f"{x.get('name') or x['type_id']}: 缺 {x['missing']:,.0f}",
                f"{x.get('name') or x['type_id']}: short {x['missing']:,.0f}",
            )
            for x in short[:8]
        )
        if len(short) > 8:
            tip += t(f"\n… 等 {len(short)} 种", f"\n… {len(short)} types in total")
        if waiting:
            tip = t(
                f"{r['material_waiting_tip']}\n子线补不上、仍需采购的部分：\n{tip}",
                f"{r['material_waiting_tip']}\nStill needed after child lines and must be purchased:\n{tip}",
            )
        r["material_short_tip"] = tip
