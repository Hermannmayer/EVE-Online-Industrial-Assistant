"""AI 提案应用、撤销、Multibuy 格式化路由。"""

from __future__ import annotations

import json
import uuid
from typing import Any

from fastapi import APIRouter

from core.container import get_container
from core.logger import log
from services.ai import ai_chat_store
from services.infra import user_settings
from services.infra.database_manager import get_db
from services.infra.event_bus import (
    EVENT_PLANS_CHANGED,
    EVENT_WATCHLIST_CHANGED,
    get_event_bus,
)
from services.repositories.plan_repository import PlanRepository

from ._common import (
    _APPLIABLE_PROPOSAL_KINDS,
    _AUDIT_LOG,
    _HIGH_RISK_PROPOSAL_KINDS,
    _LAST_APPLIED_ACTION,
    _PLAN_UPDATE_ALLOWED_FIELDS,
    _PLAN_VALID_STATUSES,
    _PROPOSAL_LOCK,
    _UNDO_MAX_ITEMS,
    _UNDO_STACK,
    _append_audit_entry,
    _load_audit_undo_state,
)

_PLAN_ALLOWED_COLUMNS = PlanRepository.ALLOWED_FIELDS | {"id"}

_WATCHLIST_ALLOWED_COLUMNS = frozenset(
    {
        "id",
        "type_id",
        "region_id",
        "note",
        "price_threshold_buy",
        "price_threshold_sell",
        "volume_ratio_threshold",
        "min_net_spread_pct",
        "last_alert_at",
        "last_buy_price",
        "last_sell_price",
        "added_price",
        "created_at",
        "updated_at",
    }
)

router = APIRouter()
_load_audit_undo_state()


def _validate_plan_update_changes(raw_changes: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """严格校验 `plan_update` 的修改字段值域，非法值返回 `(None, 中文错误)`。"""
    cleaned: dict[str, Any] = {}
    for key, val in raw_changes.items():
        if key not in _PLAN_UPDATE_ALLOWED_FIELDS:
            continue
        if key == "me":
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not float(val).is_integer():
                return None, "材料研究等级 me 必须是 0 到 10 的整数"
            ival = int(val)
            if not (0 <= ival <= 10):
                return None, f"材料研究等级 me 超出范围（应为 0~10，收到 {ival}）"
            cleaned[key] = ival
        elif key == "te":
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not float(val).is_integer():
                return None, "时间研究等级 te 必须是 0 到 20 的整数"
            ival = int(val)
            if not (0 <= ival <= 20):
                return None, f"时间研究等级 te 超出范围（应为 0~20，收到 {ival}）"
            cleaned[key] = ival
        elif key == "runs":
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not float(val).is_integer():
                return None, "轮数 runs 必须是大于等于 1 的整数"
            ival = int(val)
            if ival < 1:
                return None, f"轮数 runs 必须 ≥ 1（收到 {ival}）"
            cleaned[key] = ival
        elif key == "parallels":
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not float(val).is_integer():
                return None, "并行线数 parallels 必须是 1 到 50 的整数"
            ival = int(val)
            if not (1 <= ival <= 50):
                return None, f"并行线数 parallels 超出范围（应为 1~50，收到 {ival}）"
            cleaned[key] = ival
        elif key == "status":
            sval = str(val or "").strip().lower()
            if sval not in _PLAN_VALID_STATUSES:
                return None, f"计划状态 status 非法：{sval}（允许：{', '.join(sorted(_PLAN_VALID_STATUSES))}）"
            cleaned[key] = sval
        elif key == "char_name":
            sval = str(val or "").strip()
            if not sval:
                return None, "角色名 char_name 不能为空字符串"
            cleaned[key] = sval
        else:
            cleaned[key] = val
    return cleaned, None


def _push_undo_entry(entry: dict[str, Any]) -> str:
    token = uuid.uuid4().hex[:12]
    record = {"undo_token": token, **entry}
    with _PROPOSAL_LOCK:
        _UNDO_STACK.append(record)
        if len(_UNDO_STACK) > _UNDO_MAX_ITEMS:
            del _UNDO_STACK[:-_UNDO_MAX_ITEMS]
        _LAST_APPLIED_ACTION.clear()
        _LAST_APPLIED_ACTION.update(record)
    _append_audit_entry(
        {
            "action": "apply",
            "kind": str(entry.get("kind") or ""),
            "ids": list(entry.get("ids") or []),
            "note": str(entry.get("note") or ""),
            "undo_token": token,
        }
    )
    return token


def _apply_proposal_core(
    proposal: dict[str, Any],
    int_indices: list[int],
    raw_overrides: Any = None,
) -> dict[str, Any]:
    """执行单条提案落盘，返回 `{ok, kind, ids, note, target_nav, undo_record}`（不操作撤销栈与幂等表）。"""
    from services.ai.ai_proposals import plan_rows, watchlist_rows
    from services.industry import plan_service
    from services.market import watchlist_manager
    from services.market.trade_cart_service import TradeCartService

    kind = str(proposal.get("kind") or "")
    items = proposal.get("items") or []

    if kind == "watchlist":
        rows = watchlist_rows(proposal, int_indices)
        if not rows:
            return {"ok": False, "note": "没有选中任何条目", "kind": kind, "error_code": "no_selection"}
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

    if kind == "watchlist_update":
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
            return {"ok": False, "note": "没有匹配到可更新的关注条目", "kind": kind, "error_code": "no_selection"}
        get_event_bus().publish(EVENT_WATCHLIST_CHANGED, {"source": "ai_proposal_update", "count": len(updated_ids)})
        return {
            "ok": True,
            "kind": "watchlist_update",
            "ids": updated_ids,
            "note": f"已更新 {len(updated_ids)} 项市场关注",
            "target_nav": "watchlist",
            "undo_record": {"kind": "watchlist_update", "ids": updated_ids, "snapshots": snapshots},
        }

    if kind == "plan_update":
        updated_ids = []
        snapshots = []
        with get_db().connect("user") as conn:
            for idx in int_indices:
                if not 0 <= idx < len(items) or not isinstance(items[idx], dict):
                    continue
                it = items[idx]
                plan_id = int(it.get("plan_id") or 0)
                raw_changes = it.get("changes") if isinstance(it.get("changes"), dict) else {}
                changes, err_msg = _validate_plan_update_changes(raw_changes)
                if err_msg:
                    return {"ok": False, "note": err_msg, "kind": kind, "error_code": "invalid_value"}
                if plan_id <= 0 or not changes:
                    continue
                cols = list(changes.keys())
                sel_sql = ", ".join(cols)
                prev = conn.execute(f"SELECT {sel_sql} FROM production_plans WHERE id = ?", (plan_id,)).fetchone()
                if prev is None:
                    continue
                snapshots.append({"plan_id": plan_id, "fields": dict(zip(cols, prev, strict=False))})
                set_sql = ", ".join(f"{c} = ?" for c in cols)
                conn.execute(f"UPDATE production_plans SET {set_sql} WHERE id = ?", [*changes.values(), plan_id])
                updated_ids.append(plan_id)
        if not updated_ids:
            return {"ok": False, "note": "没有匹配到可更新的生产计划", "kind": kind, "error_code": "no_selection"}
        get_event_bus().publish(EVENT_PLANS_CHANGED, {"source": "ai_proposal_update", "count": len(updated_ids)})
        return {
            "ok": True,
            "kind": "plan_update",
            "ids": updated_ids,
            "note": f"已更新 {len(updated_ids)} 条生产计划",
            "target_nav": "industry",
            "undo_record": {"kind": "plan_update", "ids": updated_ids, "snapshots": snapshots},
        }

    if kind == "plan_delete":
        target_ids = [
            int(items[idx].get("plan_id") or 0)
            for idx in int_indices
            if 0 <= idx < len(items) and isinstance(items[idx], dict) and int(items[idx].get("plan_id") or 0) > 0
        ]
        if not target_ids:
            return {"ok": False, "note": "没有选中要删除的生产计划", "kind": kind, "error_code": "no_selection"}
        placeholders = ",".join("?" * len(target_ids))
        deleted_rows: list[dict[str, Any]] = []
        with get_db().connect("user") as conn:
            cur = conn.execute(f"SELECT * FROM production_plans WHERE id IN ({placeholders})", tuple(target_ids))
            col_names = [d[0] for d in (cur.description or [])]
            for r in cur.fetchall():
                deleted_rows.append(dict(zip(col_names, r, strict=False)))
            if not deleted_rows:
                return {"ok": False, "note": "未找到对应的生产计划", "kind": kind, "error_code": "not_found"}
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

    if kind == "watchlist_delete":
        deleted_rows = []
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
            return {"ok": False, "note": "没有匹配到可移除的市场关注条目", "kind": kind, "error_code": "no_selection"}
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

    if kind == "courier_systems_update":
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
            else:
                if sid not in cur_set:
                    cur_set.add(sid)
                    changed_ids.append(sid)
        if not changed_ids:
            return {"ok": False, "note": "没有可变更的快递星系条目", "kind": kind, "error_code": "no_change"}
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

    if kind == "trade_cart_apply":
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
                if qty > 1 and cart._items:
                    cart._items[-1]["qty"] = qty
                    cart.rebuild()
                    cart.save()
                added_ids.append(tid)
        if not added_ids:
            return {"ok": False, "note": "没有可加入购物车的搬砖条目", "kind": kind, "error_code": "no_selection"}
        return {
            "ok": True,
            "kind": "trade_cart_apply",
            "ids": added_ids,
            "note": f"已加入 {len(added_ids)} 项搬砖物品到购物车",
            "target_nav": "trade",
            "undo_record": {"kind": "trade_cart_apply", "ids": added_ids, "prev_items": prev_items},
        }

    if kind == "composite":
        for idx in int_indices:
            if not 0 <= idx < len(items) or not isinstance(items[idx], dict):
                continue
            sub_prop = items[idx].get("proposal")
            if not isinstance(sub_prop, dict):
                continue
            sub_kind = str(sub_prop.get("kind") or "")
            if sub_kind in _HIGH_RISK_PROPOSAL_KINDS:
                return {
                    "ok": False,
                    "note": "组合提案包含高危删除操作，请单独确认执行",
                    "kind": kind,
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
            sub_indices = list(range(len(sub_prop.get("items") or [])))
            sub_res = _apply_proposal_core(sub_prop, sub_indices)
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
                    "kind": kind,
                    "error_code": str(sub_res.get("error_code") or "composite_partial_failed"),
                }
        if not sub_undo:
            return {"ok": False, "note": "组合提案中没有可执行的子项", "kind": kind, "error_code": "no_selection"}
        return {
            "ok": True,
            "kind": "composite",
            "ids": all_ids,
            "note": "；".join(n for n in notes if n) or f"已执行 {len(sub_undo)} 个子提案",
            "target_nav": target_nav,
            "undo_record": {"kind": "composite", "ids": all_ids, "children": sub_undo},
        }

    # kind in ("build", "plan_create_custom")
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
    note = f"已新增 {len(ids)} 条计划：" + " ".join(f"#{i}" for i in ids)
    return {
        "ok": True,
        "kind": kind,
        "ids": ids,
        "note": note,
        "target_nav": "industry",
        "undo_record": {"kind": "build", "ids": list(ids)},
    }


def _rollback_undo_record(record: dict[str, Any]) -> int:
    from services.market import watchlist_manager
    from services.market.trade_cart_service import TradeCartService

    kind = str(record.get("kind") or "")
    if kind in ("build", "plan_create_custom"):
        ids = [int(i) for i in (record.get("ids") or [])]
        removed = int(get_container().plan_repo.delete_many(ids)) if ids else 0
        get_event_bus().publish(EVENT_PLANS_CHANGED, {"source": "ai_proposal_undo", "count": removed})
        return removed
    if kind == "watchlist":
        ids = [int(i) for i in (record.get("ids") or [])]
        removed = sum(1 for wid in ids if watchlist_manager.remove_from_watchlist(wid))
        get_event_bus().publish(EVENT_WATCHLIST_CHANGED, {"source": "ai_proposal_undo", "count": removed})
        return removed
    if kind == "watchlist_update":
        restored = 0
        with get_db().connect("user") as conn:
            for snap in record.get("snapshots") or []:
                wid = int(snap.get("id") or 0)
                if wid <= 0:
                    continue
                watchlist_manager.update_thresholds(
                    wid,
                    snap.get("buy_threshold"),
                    snap.get("sell_threshold"),
                    volume_ratio_threshold=snap.get("volume_ratio_threshold"),
                    min_net_spread_pct=snap.get("min_net_spread_pct"),
                )
                if "note" in snap:
                    watchlist_manager.update_watchlist_item(wid, note=snap.get("note"), conn=conn)
                restored += 1
        get_event_bus().publish(EVENT_WATCHLIST_CHANGED, {"source": "ai_proposal_undo", "count": restored})
        return restored
    if kind == "plan_update":
        restored = 0
        with get_db().connect("user") as conn:
            for snap in record.get("snapshots") or []:
                plan_id = int(snap.get("plan_id") or 0)
                fields = snap.get("fields") or {}
                if plan_id <= 0 or not isinstance(fields, dict) or not fields:
                    continue
                cols = [c for c in fields if c in _PLAN_UPDATE_ALLOWED_FIELDS]
                if not cols:
                    continue
                set_sql = ", ".join(f"{c} = ?" for c in cols)
                conn.execute(
                    f"UPDATE production_plans SET {set_sql} WHERE id = ?", [*[fields[c] for c in cols], plan_id]
                )
                restored += 1
        get_event_bus().publish(EVENT_PLANS_CHANGED, {"source": "ai_proposal_undo", "count": restored})
        return restored
    if kind == "plan_delete":
        restored = 0
        snaps = [s for s in (record.get("snapshots") or []) if isinstance(s, dict) and s]
        with get_db().connect("user") as conn:
            for snap in snaps:
                cols = [c for c in snap.keys() if c in _PLAN_ALLOWED_COLUMNS]
                if not cols:
                    continue
                placeholders = ", ".join("?" * len(cols))
                col_sql = ", ".join(cols)
                conn.execute(
                    f"INSERT OR REPLACE INTO production_plans ({col_sql}) VALUES ({placeholders})",
                    [snap[c] for c in cols],
                )
                restored += 1
        get_event_bus().publish(EVENT_PLANS_CHANGED, {"source": "ai_proposal_undo", "count": restored})
        return restored
    if kind == "watchlist_delete":
        restored = 0
        snaps = [s for s in (record.get("snapshots") or []) if isinstance(s, dict) and s]
        with get_db().connect("user") as conn:
            for snap in snaps:
                cols = [c for c in snap.keys() if c in _WATCHLIST_ALLOWED_COLUMNS]
                if not cols:
                    continue
                placeholders = ", ".join("?" * len(cols))
                col_sql = ", ".join(cols)
                conn.execute(
                    f"INSERT OR REPLACE INTO watchlist_items ({col_sql}) VALUES ({placeholders})",
                    [snap[c] for c in cols],
                )
                restored += 1
        get_event_bus().publish(EVENT_WATCHLIST_CHANGED, {"source": "ai_proposal_undo", "count": restored})
        return restored
    if kind == "courier_systems_update":
        key_name = str(record.get("key_name") or "courier_avoid_systems")
        prev_list = [int(x) for x in (record.get("prev_list") or []) if str(x).isdigit()]
        settings = user_settings.load_settings()
        settings[key_name] = prev_list
        user_settings.save_settings(settings)
        return len(record.get("ids") or [])
    if kind == "trade_cart_apply":
        cart = TradeCartService()
        cart.load()
        prev_items = record.get("prev_items")
        if isinstance(prev_items, list):
            cart._items = prev_items
            cart.rebuild()
            cart.save()
        return len(record.get("ids") or [])
    if kind == "composite":
        total = 0
        for child in reversed(list(record.get("children") or [])):
            total += _rollback_undo_record(child)
        return total
    return 0


def _execute_and_record_proposal(
    proposal: dict[str, Any],
    int_indices: list[int],
    *,
    raw_overrides: Any = None,
) -> dict[str, Any]:
    """在 `_PROPOSAL_LOCK` 内执行幂等检查、落库、标记已应用并压入撤销栈（手动与自动执行共用）。"""
    kind = str(proposal.get("kind") or "")
    pid = str(proposal.get("proposal_id") or "").strip()
    with _PROPOSAL_LOCK:
        if pid and ai_chat_store.is_proposal_applied(pid):
            return {
                "ok": False,
                "note": "该提案已应用，勿重复提交",
                "kind": kind,
                "pid": pid,
                "error_code": "already_applied",
            }
        try:
            res = _apply_proposal_core(proposal, int_indices, raw_overrides=raw_overrides)
        except Exception as exc:
            log.exception("应用 AI 提案失败 kind=%s", kind)
            return {
                "ok": False,
                "note": f"写入失败（{type(exc).__name__}）",
                "kind": kind,
                "pid": pid,
                "error_code": type(exc).__name__,
            }
        if not res.get("ok"):
            return {**res, "pid": pid}
        if pid:
            ai_chat_store.mark_proposal_applied(pid)
        undo_record = dict(res.pop("undo_record", None) or {"kind": kind, "ids": list(res.get("ids") or [])})
        undo_record["pid"] = pid
        undo_record["note"] = res.get("note") or ""
        undo_token = _push_undo_entry(undo_record)
    return {
        "ok": True,
        "kind": res["kind"],
        "ids": res["ids"],
        "pid": pid,
        "note": res["note"],
        "can_undo": True,
        "undo_token": undo_token,
        "target_nav": res.get("target_nav") or "industry",
    }


@router.post("/proposals/apply")
def apply_ai_proposal(payload: dict[str, Any]) -> dict[str, Any]:
    """将提案卡片中选中的条目落库，压入撤销栈（最多 30 条）并记录幂等 ID。"""
    proposal = payload.get("proposal")
    if not isinstance(proposal, dict) or not proposal.get("items"):
        return {"ok": False, "note": "没有可应用的提案", "error_code": "empty_proposal"}

    kind = str(proposal.get("kind") or "")
    if kind not in _APPLIABLE_PROPOSAL_KINDS:
        return {"ok": False, "note": "该提案仅支持复制，不能直接落库", "kind": kind, "error_code": "unsupported_kind"}

    raw_indices = payload.get("indices")
    if isinstance(raw_indices, list):
        int_indices = list(dict.fromkeys(int(i) for i in raw_indices if isinstance(i, (int, str)) and str(i).isdigit()))
    else:
        int_indices = list(range(len(proposal.get("items") or [])))

    return _execute_and_record_proposal(proposal, int_indices, raw_overrides=payload.get("overrides"))


@router.post("/proposals/undo")
def undo_ai_proposal(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """按 undo_token（省略则撤销最近一条）精确回滚已应用的 AI 提案并解除幂等标记。"""
    req_token = str((payload or {}).get("undo_token") or "").strip()
    with _PROPOSAL_LOCK:
        action: dict[str, Any] | None = None
        stack_idx: int | None = None
        from_last_fallback = False
        if req_token:
            for i in range(len(_UNDO_STACK) - 1, -1, -1):
                if _UNDO_STACK[i].get("undo_token") == req_token:
                    action = _UNDO_STACK[i]
                    stack_idx = i
                    break
        elif _UNDO_STACK:
            stack_idx = len(_UNDO_STACK) - 1
            action = _UNDO_STACK[stack_idx]
        if action is None and not req_token and _LAST_APPLIED_ACTION:
            action = dict(_LAST_APPLIED_ACTION)
            from_last_fallback = True

        if not action:
            return {
                "ok": False,
                "note": "没有可撤销的提案操作",
                "message": "没有可撤销的提案操作",
                "error_code": "nothing_to_undo",
            }

        kind = str(action.get("kind") or "")
        pid = str(action.get("pid") or "")
        ids = [int(i) for i in (action.get("ids") or [])]
        token = str(action.get("undo_token") or req_token)
        try:
            removed = _rollback_undo_record(action)
        except Exception as exc:
            log.exception("撤销 AI 提案失败 kind=%s", kind)
            return {
                "ok": False,
                "note": f"撤销失败（{type(exc).__name__}）",
                "message": f"撤销失败（{type(exc).__name__}）",
                "kind": kind,
                "pid": pid,
                "error_code": type(exc).__name__,
            }

        if pid:
            ai_chat_store.unmark_proposal_applied(pid)
        if stack_idx is not None:
            _UNDO_STACK.pop(stack_idx)
        elif from_last_fallback:
            _LAST_APPLIED_ACTION.clear()
        if _UNDO_STACK:
            _LAST_APPLIED_ACTION.clear()
            _LAST_APPLIED_ACTION.update(_UNDO_STACK[-1])
        else:
            _LAST_APPLIED_ACTION.clear()
    _append_audit_entry(
        {
            "action": "undo",
            "kind": kind,
            "ids": ids,
            "removed": removed,
            "undo_token": token,
        }
    )
    msg = f"已撤销刚刚写入的 {removed} 条记录"
    return {
        "ok": True,
        "kind": kind,
        "ids": ids,
        "removed": removed,
        "pid": pid,
        "undo_token": token,
        "note": msg,
        "message": msg,
    }


@router.post("/proposals/multibuy")
def proposal_multibuy(payload: dict[str, Any]) -> dict[str, Any]:
    """将采购提案条目格式化为 EVE Multibuy 剪贴板文本。"""
    from services.ai.ai_proposals import format_purchase_multibuy

    source = payload.get("proposal") or payload.get("items") or payload
    text = format_purchase_multibuy(source)
    return {"ok": True, "text": text}


@router.get("/audit")
def list_ai_audit() -> dict[str, Any]:
    """返回最近 30 条 AI 提案操作与撤销审计记录。"""
    with _PROPOSAL_LOCK:
        items = list(reversed(_AUDIT_LOG))
    return {"items": items}
