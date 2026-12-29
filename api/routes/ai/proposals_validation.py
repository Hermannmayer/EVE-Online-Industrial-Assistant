"""AI 提案应用的参数校验、撤销栈登记与回滚执行辅助模块。"""

from __future__ import annotations

import uuid
from typing import Any

from core.container import get_container
from services.infra import user_settings
from services.infra.database_manager import get_db
from services.infra.event_bus import (
    EVENT_PLANS_CHANGED,
    EVENT_WATCHLIST_CHANGED,
    get_event_bus,
)
from services.repositories.plan_repository import PlanRepository

from ._common import (
    _LAST_APPLIED_ACTION,
    _PLAN_UPDATE_ALLOWED_FIELDS,
    _PLAN_VALID_STATUSES,
    _PROPOSAL_LOCK,
    _UNDO_MAX_ITEMS,
    _UNDO_STACK,
    _append_audit_entry,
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
        "last_alerts_json",
        "last_buy_price",
        "last_sell_price",
        "added_price",
        "created_at",
        "updated_at",
    }
)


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
    """将可撤销动作压入撤销栈并记录审计日志。"""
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


def _rollback_undo_record(record: dict[str, Any]) -> int:
    """按记录类型回滚一次 AI 提案写入动作并返回受影响条数。"""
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
                    conn=conn,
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
