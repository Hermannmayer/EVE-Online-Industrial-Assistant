"""AI 提案：把只读查询的结果包装成「可应用的计划提案」，并转成落库用的行。

**提案不落库、不落盘** —— 它只在当前会话里存在，用户点「应用」才由 QML 桥调用
`insert_plans_batch` 真正写库。提案里的每个数字都来自本地工具（库存 / 蓝图 / 行情），
模型只负责挑选与解说，不参与计算 —— 这样 AI 不可能凭空说「利润 30%」。

「采购计划」不单独建表：它由 `plan_aggregator.aggregate_procurement` 从计划派生，
所以应用提案 = 新增计划行，采购清单随后自动出现。
"""

from __future__ import annotations

from typing import Any

__all__ = ["build_proposal", "build_purchase_proposal", "plan_rows", "summarize"]


def _item(row: dict[str, Any]) -> dict[str, Any]:
    """一条可造项 → 提案里的一行（字段与 PlanProposalCard 对齐）。"""
    missing = [{"type_id": int(tid), "short": int(short)} for tid, short in row.get("missing") or []]
    return {
        "type_id": int(row["product_type_id"]),
        "name": str(row["product_name"]),
        "blueprint_type_id": int(row.get("blueprint_type_id") or 0),
        "runs": int(row.get("runs") or 1),
        "material_count": int(row.get("material_count") or 0),
        "missing": missing[:12],
        "missing_count": len(missing),
    }


def summarize(items: list[dict[str, Any]]) -> str:
    """一句话摘要（进对话正文，让用户不用展开卡片也知道大概）。"""
    if not items:
        return "按当前库存没有能立刻开工的蓝图"
    ready = sum(1 for item in items if item["missing_count"] == 0)
    return f"能造 {len(items)} 种，其中 {ready} 种材料齐全可直接开工"


def build_proposal(rows: list[dict[str, Any]], *, hangar_id: int, limit: int = 5) -> dict[str, Any]:
    """可开工榜单 → 提案。`rows` 来自 `bom_expander.reverse_lookup`。"""
    items = [_item(row) for row in rows[: max(1, int(limit))]]
    return {
        "kind": "build",
        "hangar_id": int(hangar_id),
        "title": f"能造什么（机库 #{int(hangar_id)}）",
        "summary": summarize(items),
        "items": items,
    }


def plan_rows(proposal: dict[str, Any], indices: list[int], *, mat_hub: str = "Jita", sell_hub: str = "Jita") -> list[dict[str, Any]]:
    """按勾选的下标把提案转成 `insert_plans_batch` 的行。

    越界下标直接忽略（QML 那边数量可能已经变了，宁可少加也不要插错）。
    """
    items = proposal.get("items") or []
    rows: list[dict[str, Any]] = []
    for index in indices:
        if not isinstance(index, int) or index < 0 or index >= len(items):
            continue
        item = items[index]
        rows.append(
            {
                "type_id": int(item["type_id"]),
                "product_name": str(item.get("name") or ""),
                "data": {
                    "runs": int(item.get("runs") or 1),
                    "parallels": 1,
                    "me": 0,
                    "te": 0,
                },
                "mat_hub": mat_hub,
                "sell_hub": sell_hub,
                "mat_hangar_id": int(proposal.get("hangar_id") or 0) or None,
                "deposit_hangar_id": int(proposal.get("hangar_id") or 0) or None,
            }
        )
    return rows


def build_purchase_proposal(
    product_name: str,
    materials: list[dict[str, Any]],
    *,
    hangar_id: int,
    budget_isk: float = 0.0,
) -> dict[str, Any]:
    r"""按材料缺口生成采购提案。

    注意：**采购没有独立的表** —— 它由 \`aggregate_procurement\` 从生产计划派生。
    所以这张清单是「照着买」的参考，它本身不可应用；要让它变成正式的待采购，
    得先在工业页加计划（或用 plan.propose_build 提案）。
    """
    items: list[dict[str, Any]] = []
    total = 0.0
    for material in materials:
        short = int(material.get("short") or 0)
        if short <= 0:
            continue
        items.append(
            {
                "type_id": int(material.get("type_id") or 0),
                "name": str(material.get("name") or ""),
                "runs": short,
                "material_count": 0,
                "missing": [],
                "missing_count": 0,
                "note": f"缺 {short}",
            }
        )
        total += float(material.get("subtotal") or 0.0)
    return {
        "kind": "purchase",
        "hangar_id": int(hangar_id),
        "title": f"采购清单（{product_name}）",
        "summary": f"{len(items)} 种材料需采购，约 {total:,.0f} ISK",
        "budget_isk": round(budget_isk or total, 2),
        "items": items,
    }

