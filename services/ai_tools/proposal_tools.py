"""AI 只读工具：采购建议、生产排产建议与自选清单提案（仅生成待确认草案）。"""

from __future__ import annotations

from typing import Any

from services.ai_tools.common import JITA_RID, _names


def _h_purchase_propose(args: dict[str, Any]) -> dict[str, Any]:
    """按 BOM 缺口生成采购清单提案（**不可应用**：采购由计划派生，见 ai_proposals 说明）。"""
    from services import inventory_manager
    from services.ai_proposals import build_purchase_proposal
    from services.bom_expander import expand_bom

    type_id = int(args["type_id"])
    runs = max(1, int(args.get("runs") or 1))
    hangar_id = int(args["hangar_id"])
    result = expand_bom(type_id=type_id, quantity=runs)
    stock = inventory_manager.get_hangar_stock(hangar_id)
    materials = []
    for item in result.get("raw_materials") or []:
        material_id = int(item.get("type_id") or 0)
        raw_qty = item.get("total_qty") if item.get("total_qty") is not None else item.get("quantity")
        need = int(round(float(raw_qty or 0)))
        have = int(stock.get(material_id) or 0) if isinstance(stock, dict) else 0
        short = max(0, need - have)
        subtotal = float(item.get("subtotal") or 0.0)
        materials.append(
            {
                "type_id": material_id,
                "name": str(item.get("name") or ""),
                "short": short,
                # 缺多少就买多少：按缺口占比折算金额
                "subtotal": subtotal * (short / need) if need > 0 else 0.0,
            }
        )
    tree = result.get("tree")
    root_name = str(result.get("name") or (getattr(tree, "name", "") if tree is not None else "") or "")
    return build_purchase_proposal(root_name, materials, hangar_id=hangar_id)


def _h_plan_propose_build(args: dict[str, Any]) -> dict[str, Any]:
    """把「能造什么」包装成可应用的计划提案（**不写库**，写库只由用户点应用触发）。"""
    from services import inventory_manager
    from services.ai_proposals import build_proposal
    from services.bom_expander import reverse_lookup

    hangar_id = int(args["hangar_id"])
    limit = max(1, min(20, int(args.get("limit") or 5)))
    stock = inventory_manager.get_hangar_stock(hangar_id)
    rows = reverse_lookup(stock, limit=limit)
    return build_proposal(rows, hangar_id=hangar_id, limit=limit)


def _h_watchlist_propose(args: dict[str, Any]) -> dict[str, Any]:
    """把推荐关注的物品包装成可勾选的关注提案（不写库，用户点应用才调用 watchlist_manager）。"""
    from services.ai_proposals import build_watchlist_proposal

    region_id = int(args.get("region_id") or JITA_RID)
    raw_ids = [int(tid) for tid in (args.get("type_ids") or [])][:20]
    names = _names(raw_ids)
    note = str(args.get("note") or "").strip()
    entries = [
        {"type_id": tid, "name": names.get(tid, str(tid)), "region_id": region_id, "note": note} for tid in raw_ids
    ]
    return build_watchlist_proposal(entries, region_id=region_id)
