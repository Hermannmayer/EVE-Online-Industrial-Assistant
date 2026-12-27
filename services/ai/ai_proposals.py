"""AI 提案：把只读查询的结果包装成「可应用的计划/关注提案」，并转成落库用的行。

**提案不落库、不落盘** —— 它只在当前会话里存在，用户点「应用」才由 QML 桥调用
`insert_plans_batch` / `watchlist_manager.add_to_watchlist` 真正写库。提案里的每个数字都来自本地工具
（库存 / 蓝图 / 行情），模型只负责挑选与解说，不参与计算 —— 这样 AI 不可能凭空说「利润 30%」。

「采购计划」不单独建表：它由 `plan_aggregator.aggregate_procurement` 从计划派生，
所以应用提案 = 新增计划行，采购清单随后自动出现。
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from typing import Any

from core.logger import log

__all__ = [
    "build_composite_proposal",
    "build_courier_systems_update_proposal",
    "build_custom_plan_proposal",
    "build_plan_delete_proposal",
    "build_plan_update_proposal",
    "build_proposal",
    "build_purchase_proposal",
    "build_trade_cart_proposal",
    "build_watchlist_delete_proposal",
    "build_watchlist_proposal",
    "build_watchlist_update_proposal",
    "format_purchase_multibuy",
    "plan_rows",
    "summarize",
    "watchlist_rows",
]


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
        "proposal_id": str(uuid.uuid4()),
        "kind": "build",
        "hangar_id": int(hangar_id),
        "title": f"能造什么（机库 #{int(hangar_id)}）",
        "summary": summarize(items),
        "items": items,
    }


def _resolve_hubs(mat_hub: str | None, sell_hub: str | None) -> tuple[str, str]:
    if mat_hub is not None and sell_hub is not None:
        return mat_hub, sell_hub
    from services.infra import user_settings

    try:
        ps = user_settings.get_price_settings()
    except Exception:
        # 吞的是设置文件读取/解析异常：回落默认 Jita，不阻断提案转计划
        log.debug("读取默认枢纽配置失败，回落 Jita", exc_info=True)
        ps = {}
    return (
        mat_hub if mat_hub is not None else str(ps.get("mat_hub") or "Jita"),
        sell_hub if sell_hub is not None else str(ps.get("prod_hub") or "Jita"),
    )


def _owned_blueprint_index() -> dict[int, list[dict[str, Any]]]:
    from services.storage import inventory_manager

    try:
        rows = inventory_manager.get_blueprints(None)
    except Exception:
        # 吞的是蓝图库读取异常：未初始化测试库或缺表时按无蓝图处理（回落 me=0, te=0）
        log.debug("读取已拥有蓝图失败，回落 ME=0/TE=0", exc_info=True)
        return {}
    by_bp_id: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        bp_id = int(row.get("blueprint_type_id") or 0)
        if bp_id > 0:
            by_bp_id.setdefault(bp_id, []).append(row)
    return by_bp_id


def _best_me_te(
    bp_id: int,
    hangar_id: int,
    by_bp_id: dict[int, list[dict[str, Any]]],
) -> tuple[int, int]:
    candidates = by_bp_id.get(bp_id)
    if not candidates:
        return 0, 0
    best = max(
        candidates,
        key=lambda r: (
            int(r.get("hangar_id") or 0) == hangar_id,
            bool(r.get("is_bpo")),
            int(r.get("me_level") or 0),
            int(r.get("te_level") or 0),
        ),
    )
    return int(best.get("me_level") or 0), int(best.get("te_level") or 0)


def plan_rows(
    proposal: dict[str, Any],
    indices: list[int],
    *,
    mat_hub: str | None = None,
    sell_hub: str | None = None,
    overrides: Mapping[int, Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """按勾选的下标把提案转成 `insert_plans_batch` 的行，并自动关联已有蓝图 ME/TE 与默认枢纽。

    `overrides` 可按条目下标覆盖用户在卡片内微调的 `runs` / `parallels`。
    越界下标直接忽略（QML 那边数量可能已经变了，宁可少加也不要插错）。
    """
    items = proposal.get("items") or []
    hangar_id = int(proposal.get("hangar_id") or 0)
    resolved_mat_hub, resolved_sell_hub = _resolve_hubs(mat_hub, sell_hub)
    by_bp_id = _owned_blueprint_index() if any(isinstance(i, int) and 0 <= i < len(items) for i in indices) else {}
    ov_map = overrides or {}

    rows: list[dict[str, Any]] = []
    for index in indices:
        if not isinstance(index, int) or index < 0 or index >= len(items):
            continue
        item = items[index]
        ov = ov_map.get(index) or {}
        bp_id = int(item.get("blueprint_type_id") or 0)
        me, te = _best_me_te(bp_id, hangar_id, by_bp_id) if bp_id > 0 else (0, 0)
        runs = max(1, int(ov.get("runs") or item.get("runs") or 1))
        parallels = max(1, min(50, int(ov.get("parallels") or 1)))
        rows.append(
            {
                "type_id": int(item["type_id"]),
                "product_name": str(item.get("name") or ""),
                "data": {
                    "runs": runs,
                    "parallels": parallels,
                    "me": me,
                    "te": te,
                },
                "mat_hub": resolved_mat_hub,
                "sell_hub": resolved_sell_hub,
                "mat_hangar_id": hangar_id or None,
                "deposit_hangar_id": hangar_id or None,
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
        "proposal_id": str(uuid.uuid4()),
        "kind": "purchase",
        "hangar_id": int(hangar_id),
        "title": f"采购清单（{product_name}）",
        "summary": f"{len(items)} 种材料需采购，约 {total:,.0f} ISK",
        "budget_isk": round(budget_isk or total, 2),
        "items": items,
    }


def build_watchlist_proposal(
    entries: list[dict[str, Any]],
    *,
    region_id: int = 10000002,
    title: str = "加入市场关注列表",
) -> dict[str, Any]:
    """将推荐监控的物品列表包装为可勾选的「关注提案」（`kind = "watchlist"`）。"""
    items: list[dict[str, Any]] = []
    for entry in entries[:20]:
        tid = int(entry.get("type_id") or 0)
        if tid <= 0:
            continue
        buy_th = entry.get("buy_threshold")
        sell_th = entry.get("sell_threshold")
        note = str(entry.get("note") or "").strip()
        items.append(
            {
                "type_id": tid,
                "name": str(entry.get("name") or str(tid)),
                "runs": 1,
                "material_count": 0,
                "missing": [],
                "missing_count": 0,
                "region_id": int(entry.get("region_id") or region_id),
                "buy_threshold": float(buy_th) if buy_th is not None else None,
                "sell_threshold": float(sell_th) if sell_th is not None else None,
                "note": note,
            }
        )
    return {
        "proposal_id": str(uuid.uuid4()),
        "kind": "watchlist",
        "region_id": int(region_id),
        "title": title,
        "summary": f"建议关注 {len(items)} 种物品（勾选后一键加入市场监控）",
        "items": items,
    }


def watchlist_rows(
    proposal: dict[str, Any],
    indices: list[int],
) -> list[dict[str, Any]]:
    """按勾选下标把关注提案转成 `watchlist_manager.add_to_watchlist` 参数列表。"""
    items = proposal.get("items") or []
    default_region = int(proposal.get("region_id") or 10000002)
    rows: list[dict[str, Any]] = []
    for index in indices:
        if not isinstance(index, int) or index < 0 or index >= len(items):
            continue
        item = items[index]
        tid = int(item.get("type_id") or 0)
        if tid <= 0:
            continue
        rows.append(
            {
                "type_id": tid,
                "name": str(item.get("name") or str(tid)),
                "region_id": int(item.get("region_id") or default_region),
                "note": str(item.get("note") or ""),
                "buy_threshold": item.get("buy_threshold"),
                "sell_threshold": item.get("sell_threshold"),
            }
        )
    return rows


def format_purchase_multibuy(items: Iterable[Mapping[str, Any]] | Mapping[str, Any]) -> str:
    """将采购提案条目格式化为 EVE 客户端可粘贴的 Multibuy 文本（`物品名 数量`）。"""
    from services.market.multibuy_helper import format_multibuy

    if isinstance(items, Mapping):
        items = items.get("items") or []
    normalized = []
    for item in items:
        qty = item.get("quantity")
        if qty is None:
            qty = item.get("short")
        if qty is None:
            qty = item.get("runs", 0)
        normalized.append({"name": item.get("name") or "", "quantity": qty})
    return format_multibuy(normalized)


def build_custom_plan_proposal(
    entries: list[dict[str, Any]],
    *,
    hangar_id: int = 0,
    title: str = "新建自定义生产计划",
    summary: str = "",
) -> dict[str, Any]:
    """将 AI 指定的自定义制造条目包装为 `kind = "plan_create_custom"` 提案。"""
    items: list[dict[str, Any]] = []
    for entry in entries[:20]:
        tid = int(entry.get("type_id") or 0)
        if tid <= 0:
            continue
        runs = max(1, int(entry.get("runs") or 1))
        parallels = max(1, min(50, int(entry.get("parallels") or 1)))
        me = max(0, min(10, int(entry.get("me") or 0)))
        te = max(0, min(20, int(entry.get("te") or 0)))
        items.append(
            {
                "type_id": tid,
                "name": str(entry.get("name") or str(tid)),
                "runs": runs,
                "parallels": parallels,
                "me": me,
                "te": te,
                "mat_hub": str(entry.get("mat_hub") or ""),
                "sell_hub": str(entry.get("sell_hub") or ""),
                "mat_hangar_id": int(entry.get("mat_hangar_id") or hangar_id or 0) or None,
                "deposit_hangar_id": int(entry.get("deposit_hangar_id") or hangar_id or 0) or None,
                "material_count": 0,
                "missing": [],
                "missing_count": 0,
                "note": str(entry.get("note") or f"{runs} 轮 × {parallels} 线 ME{me}/TE{te}"),
            }
        )
    return {
        "proposal_id": str(uuid.uuid4()),
        "kind": "plan_create_custom",
        "hangar_id": int(hangar_id or 0),
        "title": title,
        "summary": summary or f"准备新建 {len(items)} 条自定义生产计划",
        "items": items,
    }


def build_plan_update_proposal(
    updates: list[dict[str, Any]],
    *,
    title: str = "修改生产计划",
    summary: str = "",
) -> dict[str, Any]:
    """将计划字段修改建议包装为 `kind = "plan_update"` 提案。"""
    items: list[dict[str, Any]] = []
    for u in updates[:20]:
        plan_id = int(u.get("plan_id") or 0)
        if plan_id <= 0:
            continue
        raw_changes = u.get("changes")
        changes: dict[str, Any] = dict(raw_changes) if isinstance(raw_changes, dict) else {}
        items.append(
            {
                "plan_id": plan_id,
                "type_id": int(u.get("type_id") or 0),
                "name": str(u.get("name") or f"计划 #{plan_id}"),
                "changes": changes,
                "runs": int(changes.get("runs") or u.get("runs") or 1),
                "material_count": 0,
                "missing": [],
                "missing_count": 0,
                "note": str(u.get("note") or f"更新字段：{', '.join(sorted(changes.keys()))}"),
            }
        )
    return {
        "proposal_id": str(uuid.uuid4()),
        "kind": "plan_update",
        "title": title,
        "summary": summary or f"准备修改 {len(items)} 条生产计划",
        "items": items,
    }


def build_watchlist_update_proposal(
    updates: list[dict[str, Any]],
    *,
    title: str = "更新市场关注阈值",
    summary: str = "",
) -> dict[str, Any]:
    """将关注列表阈值/备注修改建议包装为 `kind = "watchlist_update"` 提案。"""
    items: list[dict[str, Any]] = []
    for u in updates[:20]:
        wid = int(u.get("id") or u.get("item_id") or 0)
        tid = int(u.get("type_id") or 0)
        if wid <= 0 and tid <= 0:
            continue
        buy_th = u.get("buy_threshold")
        sell_th = u.get("sell_threshold")
        note = u.get("note")
        items.append(
            {
                "id": wid,
                "type_id": tid,
                "name": str(u.get("name") or (str(tid) if tid else f"关注 #{wid}")),
                "region_id": int(u.get("region_id") or 10000002),
                "buy_threshold": float(buy_th) if buy_th is not None else None,
                "sell_threshold": float(sell_th) if sell_th is not None else None,
                "note": str(note) if note is not None else None,
                "runs": 1,
                "material_count": 0,
                "missing": [],
                "missing_count": 0,
            }
        )
    return {
        "proposal_id": str(uuid.uuid4()),
        "kind": "watchlist_update",
        "title": title,
        "summary": summary or f"准备更新 {len(items)} 项关注配置",
        "items": items,
    }


def build_trade_cart_proposal(
    entries: list[dict[str, Any]],
    *,
    title: str = "加入跨区搬砖购物车",
    summary: str = "",
) -> dict[str, Any]:
    """将跨区搬砖建议包装为 `kind = "trade_cart_apply"` 提案。"""
    items: list[dict[str, Any]] = []
    for e in entries[:20]:
        tid = int(e.get("type_id") or e.get("id") or 0)
        if tid <= 0:
            continue
        from_hub = str(e.get("from_hub") or "Jita")
        to_hub = str(e.get("to_hub") or "Amarr")
        from_mode = str(e.get("from_mode") or "sell")
        to_mode = str(e.get("to_mode") or "buy")
        qty = max(1, int(e.get("qty") or e.get("quantity") or 1))
        pa = float(e.get("price_a") or e.get("pa") or 0.0)
        pb = float(e.get("price_b") or e.get("pb") or 0.0)
        raw_spread = e.get("spread")
        spread = float(raw_spread) if raw_spread is not None else float(pb - pa)
        items.append(
            {
                "type_id": tid,
                "id": tid,
                "name": str(e.get("name") or e.get("zh") or e.get("en") or str(tid)),
                "zh": str(e.get("zh") or e.get("name") or ""),
                "en": str(e.get("en") or ""),
                "from_hub": from_hub,
                "to_hub": to_hub,
                "from_mode": from_mode,
                "to_mode": to_mode,
                "pa": pa,
                "pb": pb,
                "price_a": pa,
                "price_b": pb,
                "spread": spread,
                "v": float(e.get("volume") or e.get("v") or 0.0),
                "volume": float(e.get("volume") or e.get("v") or 0.0),
                "qty": qty,
                "runs": qty,
                "material_count": 0,
                "missing": [],
                "missing_count": 0,
                "note": str(e.get("note") or f"{from_hub}({from_mode}) → {to_hub}({to_mode}) × {qty}"),
            }
        )
    return {
        "proposal_id": str(uuid.uuid4()),
        "kind": "trade_cart_apply",
        "title": title,
        "summary": summary or f"建议加入 {len(items)} 项搬砖条目到购物车",
        "items": items,
    }


def build_plan_delete_proposal(
    plan_ids: list[int],
    *,
    names_map: Mapping[int, str] | None = None,
    title: str = "删除生产计划（高危操作）",
    summary: str = "",
) -> dict[str, Any]:
    """将删除生产计划建议包装为高危 `kind = "plan_delete"` 提案。"""
    cmap = names_map or {}
    items: list[dict[str, Any]] = []
    for raw_id in plan_ids[:20]:
        try:
            pid = int(raw_id)
        except (TypeError, ValueError):
            continue
        if pid <= 0:
            continue
        items.append(
            {
                "plan_id": pid,
                "name": str(cmap.get(pid) or f"计划 #{pid}"),
                "runs": 1,
                "material_count": 0,
                "missing": [],
                "missing_count": 0,
                "note": f"将永久删除生产计划 #{pid}（确认前不写库）",
            }
        )
    return {
        "proposal_id": str(uuid.uuid4()),
        "kind": "plan_delete",
        "risk": "high",
        "title": title,
        "summary": summary or f"将删除 {len(items)} 条生产计划，请仔细核对后确认",
        "items": items,
    }


def build_watchlist_delete_proposal(
    entries: list[dict[str, Any]],
    *,
    title: str = "移除市场关注（高危操作）",
    summary: str = "",
) -> dict[str, Any]:
    """将移除市场关注条目建议包装为高危 `kind = "watchlist_delete"` 提案。"""
    items: list[dict[str, Any]] = []
    for e in entries[:20]:
        wid = int(e.get("id") or e.get("item_id") or 0)
        tid = int(e.get("type_id") or 0)
        if wid <= 0 and tid <= 0:
            continue
        items.append(
            {
                "id": wid,
                "type_id": tid,
                "name": str(e.get("name") or (f"关注 #{wid}" if wid > 0 else str(tid))),
                "runs": 1,
                "material_count": 0,
                "missing": [],
                "missing_count": 0,
                "note": str(e.get("note") or "移除该关注监控条目"),
            }
        )
    return {
        "proposal_id": str(uuid.uuid4()),
        "kind": "watchlist_delete",
        "risk": "high",
        "title": title,
        "summary": summary or f"将移除 {len(items)} 项市场关注，请仔细核对后确认",
        "items": items,
    }


def build_courier_systems_update_proposal(
    *,
    list_type: str,
    action: str,
    systems: list[dict[str, Any]],
    title: str = "更新快递星系避险/白名单",
    summary: str = "",
) -> dict[str, Any]:
    """将增删快递星系黑/白名单建议包装为 `kind = "courier_systems_update"` 提案。"""
    norm_list = "whitelist" if str(list_type).strip().lower() == "whitelist" else "blacklist"
    norm_action = "remove" if str(action).strip().lower() == "remove" else "add"
    list_label = "安全白名单" if norm_list == "whitelist" else "避险黑名单"
    action_label = "移除" if norm_action == "remove" else "添加"
    items: list[dict[str, Any]] = []
    for s in systems[:30]:
        sid = int(s.get("solar_system_id") or 0)
        if sid <= 0:
            continue
        name = str(s.get("name") or sid)
        items.append(
            {
                "solar_system_id": sid,
                "name": name,
                "list_type": norm_list,
                "action": norm_action,
                "runs": 1,
                "material_count": 0,
                "missing": [],
                "missing_count": 0,
                "note": f"从{list_label}{action_label}：{name} ({sid})",
            }
        )
    return {
        "proposal_id": str(uuid.uuid4()),
        "kind": "courier_systems_update",
        "list_type": norm_list,
        "action": norm_action,
        "title": title,
        "summary": summary or f"拟向快递{list_label}{action_label} {len(items)} 个星系",
        "items": items,
    }


def build_composite_proposal(
    proposals: list[dict[str, Any]],
    *,
    title: str = "组合操作提案",
    summary: str = "",
) -> dict[str, Any]:
    """将多个子提案组合为一个 `kind = "composite"` 提案。"""
    sub_list = [p for p in proposals if isinstance(p, dict) and p.get("kind")]
    items = [
        {
            "sub_index": idx,
            "kind": str(p.get("kind") or ""),
            "name": str(p.get("title") or p.get("kind") or f"子提案 #{idx + 1}"),
            "summary": str(p.get("summary") or ""),
            "proposal": p,
            "runs": 1,
            "material_count": 0,
            "missing": [],
            "missing_count": 0,
        }
        for idx, p in enumerate(sub_list)
    ]
    return {
        "proposal_id": str(uuid.uuid4()),
        "kind": "composite",
        "title": title,
        "summary": summary or f"包含 {len(items)} 个可勾选子提案",
        "items": items,
    }
