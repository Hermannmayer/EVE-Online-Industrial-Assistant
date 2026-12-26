"""待采购清单的纯 Python 计算、排序与文本格式化服务（零 Qt 依赖）。"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from core.constants import TRADE_HUB_IDS
from core.container import get_container
from core.logger import log
from services.infra.ui_text import is_english
from services.infra.ui_text import text as t

__all__ = [
    "SORT_FIELDS",
    "compute_procurement_state",
    "format_buy_clipboard_lines",
    "format_summary_text",
    "load_procurement_context",
    "sort_procurement_rows",
]

SORT_FIELDS = ("name", "needed", "in_stock", "to_buy", "price", "make_cost", "total", "volume")


def load_procurement_context() -> tuple[list[dict], int | None, str]:
    """加载活跃计划、默认材料机库 ID 及窗口标题。"""
    from services.industry.plan_service import load_active_plans_for_procurement
    from services.storage import inventory_manager

    active_plans = load_active_plans_for_procurement()
    default_hid = inventory_manager.get_default_mat_hangar_and_system()[0]

    mat_hids = {p.get("mat_hangar_id") for p in active_plans if p.get("mat_hangar_id")}
    if not mat_hids and default_hid is not None:
        mat_hids = {default_hid}
    if not mat_hids:
        label = t("未配置材料机库", "No material hangar configured")
    elif len(mat_hids) == 1:
        hid = next(iter(mat_hids))
        label = inventory_manager.get_hangar_name(hid) or t(f"机库 #{hid}", f"Hangar #{hid}")
    else:
        label = t(f"{len(mat_hids)} 个材料机库", f"{len(mat_hids)} material hangars")
    return (
        active_plans,
        default_hid,
        t(f"待采购 - 材料需求 ({label})", f"Procurement - Material requirements ({label})"),
    )


def apply_deleted_filter(rows: list[dict], deleted_ids: set[int]) -> list[dict]:
    """过滤当前会话中已删除的物品行。"""
    if not deleted_ids:
        return rows
    return [r for r in rows if int(r.get("type_id") or 0) not in deleted_ids]


def apply_manual_overrides(rows: list[dict], manual_overrides: dict[int, float]) -> None:
    """将手工修改的采购量就地回放到行列表上。"""
    if not manual_overrides:
        return
    for row in rows:
        tid = row.get("type_id")
        if tid is not None and int(tid) in manual_overrides:
            qty = manual_overrides[int(tid)]
            row["to_buy"] = qty
            row["total"] = qty * row.get("price", 0)


def apply_make_costs(
    rows: list[dict],
    *,
    hub_text: str,
    price_type: str,
    default_mat_hangar_id: int | None,
    container: Any = None,
) -> None:
    """为每行就地补充 `make_cost`（单位自制成本）；异常时退化为 None。"""
    ids = [int(r["type_id"]) for r in rows if r.get("type_id")]
    if not ids:
        return
    c = container if container is not None else get_container()
    eff_price_type = "sell" if price_type == "tiered" else price_type
    try:
        costs = c.scoring_service().manufacturing_unit_costs(
            ids,
            mat_hub=hub_text,
            price_type_mat=eff_price_type,
            mat_mult=1.0,
            hangar_id=default_mat_hangar_id,
        )
        resolved = {int(k): float(v) for k, v in dict(costs).items()}
    except Exception:
        log.exception("计算自制成本失败，该列退化为「—」")
        resolved = {}
    for row in rows:
        row["make_cost"] = resolved.get(int(row.get("type_id") or 0))


def compute_procurement_state(
    active_plans: list[dict],
    *,
    default_mat_hangar_id: int | None,
    hub_text: str,
    price_type: str,
    deleted_ids: set[int],
    manual_overrides: dict[int, float],
    container: Any = None,
) -> tuple[list[dict], str]:
    """聚合待采购材料并应用过滤、手改覆盖与自制成本，返回 `(rows, complete_all_text)`。"""
    from services.industry.plan_aggregator import aggregate_procurement, self_made_type_ids

    c = container if container is not None else get_container()
    proc_plans = [
        p for p in active_plans if p.get("materials_ready", 0) and (p.get("status") or "pending") == "pending"
    ]
    with c.db.connect("user", "ref", "bp", "mkt") as conn:
        rows, _cost, _vol = aggregate_procurement(
            conn,
            proc_plans,
            hangar_id=None,
            default_hangar_id=default_mat_hangar_id,
            region_id=TRADE_HUB_IDS.get(hub_text, 10000002),
            price_type=price_type,
            self_made=self_made_type_ids(active_plans),
        )
    rows = apply_deleted_filter(rows, deleted_ids)
    apply_manual_overrides(rows, manual_overrides)
    apply_make_costs(
        rows,
        hub_text=hub_text,
        price_type=price_type,
        default_mat_hangar_id=default_mat_hangar_id,
        container=c,
    )
    ready_plans = [p for p in active_plans if p.get("status") == "ready"]
    complete_all_text = (
        t(f"完成所有 ({len(ready_plans)} 项)", f"Complete all ({len(ready_plans)} items)") if ready_plans else ""
    )
    return rows, complete_all_text


def sort_procurement_rows(
    rows: list[dict],
    column: int,
    ascending: bool,
    *,
    display_name_fn,
    sort_fields: Sequence[str] = SORT_FIELDS,
) -> None:
    """按指定列下标就地排序采购分区行列表。"""
    if not 0 <= column < len(sort_fields):
        return
    field = sort_fields[column]
    if field == "name":
        rows.sort(key=lambda r: display_name_fn(r).casefold(), reverse=not ascending)
    else:
        rows.sort(key=lambda r: r.get(field) or 0.0, reverse=not ascending)


def format_summary_text(all_rows: list[dict], *, hub_text: str, price_type: str) -> str:
    """格式化待采购窗口底部统计文案。"""
    total_cost = sum(r.get("total", 0) for r in all_rows)
    total_volume = sum(r.get("volume", 0) for r in all_rows)
    price_type_text = (
        {"sell": "Sell", "buy": "Buy", "tiered": "Tiered"}.get(price_type, price_type) if is_english() else price_type
    )
    return t(
        f"共 {len(all_rows)} 种材料 | 需采购总金额: {total_cost:,.0f} ISK | 总体积: {total_volume:,.2f} m³"
        f" | 来源: {hub_text} ({price_type})",
        f"{len(all_rows)} materials | Total purchase cost: {total_cost:,.0f} ISK | Total volume: "
        f"{total_volume:,.2f} m³ | Source: {hub_text} ({price_type_text})",
    )


def format_buy_clipboard_lines(rows: list[dict], *, display_name_fn) -> tuple[str, float]:
    """将需采购行格式化为剪贴板文本，返回 `(文本, 总数量)`。"""
    lines = [f"{display_name_fn(r)}* {r.get('to_buy', 0):.0f}" for r in rows]
    total_qty = float(sum(r.get("to_buy", 0) for r in rows))
    return "\n".join(lines), total_qty
