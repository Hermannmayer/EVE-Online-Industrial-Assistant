"""AI 提案分类型落盘处理器映射表（替代超长 if/elif 分发链）。"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from core.logger import log
from services.infra import user_settings
from services.infra.database_manager import get_db
from services.infra.event_bus import EVENT_PLANS_CHANGED, EVENT_WATCHLIST_CHANGED, get_event_bus

from ._common import _HIGH_RISK_PROPOSAL_KINDS
from .proposals_validation import (
    _rollback_undo_record,
    _validate_plan_update_changes,
)


def _handle_watchlist(proposal: dict[str, Any], int_indices: list[int], _raw_overrides: Any) -> dict[str, Any]:
    from services.ai.ai_proposals import watchlist_rows
    from services.market import watchlist_manager

    rows = watchlist_rows(proposal, int_indices)
    if not rows:
        return {"ok": False, "note": "没有选中任何条目", "kind": "watchlist", "error_code": "no_selection"}
    inserted_ids: list[int] = []
    for row in rows:
        wid = watchlist_manager.add_to_watchlist(
            type_id=int(row["type_id"]),
            region_id=int(row["region_id"]),
            note=str(row.get("note") or ""),
            buy_threshold=row.get("buy_threshold"),
            sell_threshold=row.get("sell_threshold"),
        )
        if wid:
            inserted_ids.append(int(wid))
    if inserted_ids:
        get_event_bus().publish(EVENT_WATCHLIST_CHANGED, {"source": "ai_proposal", "count": len(inserted_ids)})
    return {
        "ok": True,
        "kind": "watchlist",
        "ids": inserted_ids,
        "note": f"已加入 {len(inserted_ids)} 项到市场关注",
        "target_nav": "watchlist",
        "undo_record": {"kind": "watchlist", "ids": list(inserted_ids)},
    }


def _handle_watchlist_update(proposal: dict[str, Any], int_indices: list[int], _raw_overrides: Any) -> dict[str, Any]:
    from services.market import watchlist_manager

    items = proposal.get("items") or []
    updated_ids: list[int] = []
    snapshots: list[dict[str, Any]] = []
    with get_db().connect("user") as conn:
        for idx in int_indices:
            if not 0 <= idx < len(items) or not isinstance(items[idx], dict):
                continue
            it = items[idx]
            wid = int(it.get("id") or 0)
            if wid <= 0 and it.get("type_id"):
                r = conn.execute(
                    "SELECT id FROM watchlist_items WHERE type_id = ? LIMIT 1",
                    (int(it["type_id"]),),
                ).fetchone()
                if r:
                    wid = int(r[0])
            if wid <= 0:
                continue
            prev = conn.execute(
                "SELECT note, price_threshold_buy, price_threshold_sell, volume_ratio_threshold, min_net_spread_pct "
                "FROM watchlist_items WHERE id = ?",
                (wid,),
            ).fetchone()
            if prev is None:
                continue
            snapshots.append(
                {
                    "id": wid,
                    "note": prev[0],
                    "buy_threshold": prev[1],
                    "sell_threshold": prev[2],
                    "volume_ratio_threshold": prev[3],
                    "min_net_spread_pct": prev[4],
                }
            )
            note_arg = it["note"] if "note" in it else watchlist_manager._UNSET
            watchlist_manager.update_watchlist_item(
                wid,
                note=note_arg,
                buy_threshold=it.get("buy_threshold"),
                sell_threshold=it.get("sell_threshold"),
                conn=conn,
            )
            updated_ids.append(wid)
    if not updated_ids:
        return {
            "ok": False,
            "note": "没有匹配到可更新的关注条目",
            "kind": "watchlist_update",
            "error_code": "no_selection",
        }
    get_event_bus().publish(EVENT_WATCHLIST_CHANGED, {"source": "ai_proposal_update", "count": len(updated_ids)})
    return {
        "ok": True,
        "kind": "watchlist_update",
        "ids": updated_ids,
        "note": f"已更新 {len(updated_ids)} 项市场关注",
        "target_nav": "watchlist",
        "undo_record": {"kind": "watchlist_update", "ids": updated_ids, "snapshots": snapshots},
    }


def _handle_plan_update(proposal: dict[str, Any], int_indices: list[int], _raw_overrides: Any) -> dict[str, Any]:
    items = proposal.get("items") or []
    updated_ids: list[int] = []
    snapshots: list[dict[str, Any]] = []
    with get_db().connect("user") as conn:
        for idx in int_indices:
            if not 0 <= idx < len(items) or not isinstance(items[idx], dict):
                continue
            it = items[idx]
            plan_id = int(it.get("plan_id") or 0)
            raw_changes = it.get("changes") if isinstance(it.get("changes"), dict) else {}
            changes, err_msg = _validate_plan_update_changes(raw_changes)
            if err_msg:
                return {"ok": False, "note": err_msg, "kind": "plan_update", "error_code": "invalid_value"}
            if plan_id <= 0 or not changes:
                continue
            cols = list(changes.keys())
            prev = conn.execute(f"SELECT {', '.join(cols)} FROM production_plans WHERE id = ?", (plan_id,)).fetchone()
            if prev is None:
                continue
            snapshots.append({"plan_id": plan_id, "fields": dict(zip(cols, prev, strict=False))})
            set_sql = ", ".join(f"{c} = ?" for c in cols)
            conn.execute(f"UPDATE production_plans SET {set_sql} WHERE id = ?", [*changes.values(), plan_id])
            updated_ids.append(plan_id)
    if not updated_ids:
        return {"ok": False, "note": "没有匹配到可更新的生产计划", "kind": "plan_update", "error_code": "no_selection"}
    get_event_bus().publish(EVENT_PLANS_CHANGED, {"source": "ai_proposal_update", "count": len(updated_ids)})
    return {
        "ok": True,
        "kind": "plan_update",
        "ids": updated_ids,
        "note": f"已更新 {len(updated_ids)} 条生产计划",
        "target_nav": "industry",
        "undo_record": {"kind": "plan_update", "ids": updated_ids, "snapshots": snapshots},
    }


def _handle_plan_delete(proposal: dict[str, Any], int_indices: list[int], _raw_overrides: Any) -> dict[str, Any]:
    items = proposal.get("items") or []
    target_ids = [
        int(items[idx].get("plan_id") or 0)
        for idx in int_indices
        if 0 <= idx < len(items) and isinstance(items[idx], dict) and int(items[idx].get("plan_id") or 0) > 0
    ]
    if not target_ids:
        return {"ok": False, "note": "没有选中要删除的生产计划", "kind": "plan_delete", "error_code": "no_selection"}
    placeholders = ",".join("?" * len(target_ids))
    deleted_rows: list[dict[str, Any]] = []
    with get_db().connect("user") as conn:
        cur = conn.execute(f"SELECT * FROM production_plans WHERE id IN ({placeholders})", tuple(target_ids))
        col_names = [d[0] for d in (cur.description or [])]
        for r in cur.fetchall():
            deleted_rows.append(dict(zip(col_names, r, strict=False)))
        if not deleted_rows:
            return {"ok": False, "note": "未找到对应的生产计划", "kind": "plan_delete", "error_code": "not_found"}
        conn.execute(f"DELETE FROM production_plans WHERE id IN ({placeholders})", tuple(target_ids))
    deleted_ids = [int(r["id"]) for r in deleted_rows if r.get("id") is not None]
    get_event_bus().publish(EVENT_PLANS_CHANGED, {"source": "ai_proposal_delete", "count": len(deleted_ids)})
    return {
        "ok": True,
        "kind": "plan_delete",
        "ids": deleted_ids,
        "note": f"已删除 {len(deleted_ids)} 条生产计划",
        "target_nav": "industry",
        "undo_record": {"kind": "plan_delete", "ids": deleted_ids, "snapshots": deleted_rows},
    }


def _handle_watchlist_delete(proposal: dict[str, Any], int_indices: list[int], _raw_overrides: Any) -> dict[str, Any]:
    items = proposal.get("items") or []
    deleted_rows: list[dict[str, Any]] = []
    with get_db().connect("user") as conn:
        for idx in int_indices:
            if not 0 <= idx < len(items) or not isinstance(items[idx], dict):
                continue
            it = items[idx]
            wid = int(it.get("id") or 0)
            if wid <= 0 and it.get("type_id"):
                r = conn.execute(
                    "SELECT id FROM watchlist_items WHERE type_id = ? LIMIT 1",
                    (int(it["type_id"]),),
                ).fetchone()
                if r:
                    wid = int(r[0])
            if wid <= 0:
                continue
            cur = conn.execute("SELECT * FROM watchlist_items WHERE id = ?", (wid,))
            col_names = [d[0] for d in (cur.description or [])]
            row = cur.fetchone()
            if row is None:
                continue
            deleted_rows.append(dict(zip(col_names, row, strict=False)))
            conn.execute("DELETE FROM watchlist_items WHERE id = ?", (wid,))
    if not deleted_rows:
        return {
            "ok": False,
            "note": "没有匹配到可移除的市场关注条目",
            "kind": "watchlist_delete",
            "error_code": "no_selection",
        }
    deleted_ids = [int(r["id"]) for r in deleted_rows if r.get("id") is not None]
    get_event_bus().publish(EVENT_WATCHLIST_CHANGED, {"source": "ai_proposal_delete", "count": len(deleted_ids)})
    return {
        "ok": True,
        "kind": "watchlist_delete",
        "ids": deleted_ids,
        "note": f"已移除 {len(deleted_ids)} 项市场关注",
        "target_nav": "watchlist",
        "undo_record": {"kind": "watchlist_delete", "ids": deleted_ids, "snapshots": deleted_rows},
    }


def _handle_courier_systems_update(
    proposal: dict[str, Any], int_indices: list[int], _raw_overrides: Any
) -> dict[str, Any]:
    items = proposal.get("items") or []
    settings = user_settings.load_settings()
    list_type = "whitelist" if str(proposal.get("list_type") or "").lower() == "whitelist" else "blacklist"
    key_name = "courier_safe_whitelist" if list_type == "whitelist" else "courier_avoid_systems"
    prev_list = [int(x) for x in (settings.get(key_name) or []) if str(x).isdigit()]
    cur_set = set(prev_list)
    changed_ids: list[int] = []
    for idx in int_indices:
        if not 0 <= idx < len(items) or not isinstance(items[idx], dict):
            continue
        it = items[idx]
        sid = int(it.get("solar_system_id") or 0)
        if sid <= 0:
            continue
        action = str(it.get("action") or proposal.get("action") or "add").lower()
        if action == "remove":
            if sid in cur_set:
                cur_set.discard(sid)
                changed_ids.append(sid)
        elif sid not in cur_set:
            cur_set.add(sid)
            changed_ids.append(sid)
    if not changed_ids:
        return {
            "ok": False,
            "note": "没有可变更的快递星系条目",
            "kind": "courier_systems_update",
            "error_code": "no_change",
        }
    settings[key_name] = sorted(cur_set)
    user_settings.save_settings(settings)
    list_label = "安全白名单" if list_type == "whitelist" else "避险黑名单"
    return {
        "ok": True,
        "kind": "courier_systems_update",
        "ids": changed_ids,
        "note": f"已更新快递{list_label}（变更 {len(changed_ids)} 个星系）",
        "target_nav": "contract",
        "undo_record": {
            "kind": "courier_systems_update",
            "ids": changed_ids,
            "key_name": key_name,
            "prev_list": prev_list,
        },
    }


def _handle_trade_cart_apply(proposal: dict[str, Any], int_indices: list[int], _raw_overrides: Any) -> dict[str, Any]:
    from services.market.trade_cart_service import TradeCartService

    items = proposal.get("items") or []
    cart = TradeCartService()
    cart.load()
    prev_items = json.loads(json.dumps(cart._items, ensure_ascii=False))
    added_ids: list[int] = []
    for idx in int_indices:
        if not 0 <= idx < len(items) or not isinstance(items[idx], dict):
            continue
        it = items[idx]
        tid = int(it.get("type_id") or it.get("id") or 0)
        qty = max(1, int(it.get("qty") or it.get("runs") or 1))
        row = {
            "id": tid,
            "z": str(it.get("zh") or it.get("name") or ""),
            "e": str(it.get("en") or ""),
            "from_hub": str(it.get("from_hub") or "Jita"),
            "to_hub": str(it.get("to_hub") or "Amarr"),
            "from_mode": str(it.get("from_mode") or "sell"),
            "to_mode": str(it.get("to_mode") or "buy"),
            "pa": float(it.get("price_a") or it.get("pa") or 0.0),
            "pb": float(it.get("price_b") or it.get("pb") or 0.0),
            "spread": float(it.get("spread") or 0.0),
            "v": float(it.get("volume") or it.get("v") or 0.0),
        }
        ok_add, _msg = cart.add(row)
        if ok_add:
            if qty > 1:
                cart.set_qty_for_row(row, qty)
            added_ids.append(tid)
    if not added_ids:
        return {
            "ok": False,
            "note": "没有可加入购物车的搬砖条目",
            "kind": "trade_cart_apply",
            "error_code": "no_selection",
        }
    return {
        "ok": True,
        "kind": "trade_cart_apply",
        "ids": added_ids,
        "note": f"已加入 {len(added_ids)} 项搬砖物品到购物车",
        "target_nav": "trade",
        "undo_record": {"kind": "trade_cart_apply", "ids": added_ids, "prev_items": prev_items},
    }


def _handle_composite(proposal: dict[str, Any], int_indices: list[int], _raw_overrides: Any) -> dict[str, Any]:
    items = proposal.get("items") or []
    for idx in int_indices:
        if not 0 <= idx < len(items) or not isinstance(items[idx], dict):
            continue
        sub_prop = items[idx].get("proposal")
        if isinstance(sub_prop, dict) and str(sub_prop.get("kind") or "") in _HIGH_RISK_PROPOSAL_KINDS:
            return {
                "ok": False,
                "note": "组合提案包含高危删除操作，请单独确认执行",
                "kind": "composite",
                "error_code": "high_risk_blocked",
            }
    sub_undo: list[dict[str, Any]] = []
    all_ids: list[int] = []
    notes: list[str] = []
    target_nav = "industry"
    for idx in int_indices:
        if not 0 <= idx < len(items) or not isinstance(items[idx], dict):
            continue
        sub_prop = items[idx].get("proposal")
        if not isinstance(sub_prop, dict):
            continue
        sub_res = dispatch_proposal(sub_prop, list(range(len(sub_prop.get("items") or []))), None)
        if sub_res.get("ok"):
            all_ids.extend(int(i) for i in (sub_res.get("ids") or []))
            notes.append(str(sub_res.get("note") or ""))
            if sub_res.get("undo_record"):
                sub_undo.append(sub_res["undo_record"])
            target_nav = str(sub_res.get("target_nav") or target_nav)
        else:
            for prev_undo in reversed(sub_undo):
                try:
                    _rollback_undo_record(prev_undo)
                except Exception:
                    log.exception("回滚组合提案子项失败")
            return {
                "ok": False,
                "note": f"组合提案子项执行失败并已回滚：{sub_res.get('note') or '未知错误'}",
                "kind": "composite",
                "error_code": str(sub_res.get("error_code") or "composite_partial_failed"),
            }
    if not sub_undo:
        return {"ok": False, "note": "组合提案中没有可执行的子项", "kind": "composite", "error_code": "no_selection"}
    return {
        "ok": True,
        "kind": "composite",
        "ids": all_ids,
        "note": "；".join(n for n in notes if n) or f"已执行 {len(sub_undo)} 个子提案",
        "target_nav": target_nav,
        "undo_record": {"kind": "composite", "ids": all_ids, "children": sub_undo},
    }


def _handle_build_or_custom(proposal: dict[str, Any], int_indices: list[int], raw_overrides: Any) -> dict[str, Any]:
    from services.ai.ai_proposals import plan_rows
    from services.industry import plan_service

    kind = str(proposal.get("kind") or "")
    items = proposal.get("items") or []
    parsed_overrides: dict[int, dict[str, Any]] = {}
    if isinstance(raw_overrides, dict):
        for k, v in raw_overrides.items():
            try:
                if isinstance(v, dict):
                    parsed_overrides[int(k)] = v
            except (TypeError, ValueError):
                continue

    if kind == "plan_create_custom":
        hangar_id = int(proposal.get("hangar_id") or 0)
        rows = []
        for idx in int_indices:
            if not 0 <= idx < len(items) or not isinstance(items[idx], dict):
                continue
            it = items[idx]
            ov = parsed_overrides.get(idx) or {}
            tid = int(it.get("type_id") or 0)
            if tid <= 0:
                continue
            rows.append(
                {
                    "type_id": tid,
                    "product_name": str(it.get("name") or str(tid)),
                    "data": {
                        "runs": max(1, int(ov.get("runs") or it.get("runs") or 1)),
                        "parallels": max(1, min(50, int(ov.get("parallels") or it.get("parallels") or 1))),
                        "me": max(0, min(10, int(it.get("me") or 0))),
                        "te": max(0, min(20, int(it.get("te") or 0))),
                    },
                    "mat_hub": str(it.get("mat_hub") or "Jita"),
                    "sell_hub": str(it.get("sell_hub") or "Jita"),
                    "mat_hangar_id": it.get("mat_hangar_id") or hangar_id or None,
                    "deposit_hangar_id": it.get("deposit_hangar_id") or hangar_id or None,
                }
            )
    else:
        rows = plan_rows(proposal, int_indices, overrides=parsed_overrides)

    if not rows:
        return {"ok": False, "note": "没有选中任何条目", "kind": kind, "error_code": "no_selection"}
    ids = [int(i) for i in plan_service.insert_plans_batch(rows, auto_bind=True)]
    if ids:
        get_event_bus().publish(EVENT_PLANS_CHANGED, {"source": "ai_proposal", "count": len(ids)})
    return {
        "ok": True,
        "kind": kind,
        "ids": ids,
        "note": f"已新增 {len(ids)} 条计划：" + " ".join(f"#{i}" for i in ids),
        "target_nav": "industry",
        "undo_record": {"kind": "build", "ids": list(ids)},
    }


ProposalHandler = Callable[[dict[str, Any], list[int], Any], dict[str, Any]]

_PROPOSAL_HANDLERS: dict[str, ProposalHandler] = {
    "watchlist": _handle_watchlist,
    "watchlist_update": _handle_watchlist_update,
    "plan_update": _handle_plan_update,
    "plan_delete": _handle_plan_delete,
    "watchlist_delete": _handle_watchlist_delete,
    "courier_systems_update": _handle_courier_systems_update,
    "trade_cart_apply": _handle_trade_cart_apply,
    "composite": _handle_composite,
}


def dispatch_proposal(proposal: dict[str, Any], int_indices: list[int], raw_overrides: Any = None) -> dict[str, Any]:
    """按 proposal.kind 通过映射表分发执行对应处理器。"""
    kind = str(proposal.get("kind") or "")
    handler = _PROPOSAL_HANDLERS.get(kind, _handle_build_or_custom)
    return handler(proposal, int_indices, raw_overrides)
