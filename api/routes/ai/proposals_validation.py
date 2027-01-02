"""AI 提案应用的参数校验、撤销栈登记与回滚执行辅助模块。"""

from __future__ import annotations

import uuid
from typing import Any

from core.container import get_container
from repositories.plan_repository import PlanRepository
from services.infra import user_settings
from services.infra.database_manager import get_db
from services.infra.event_bus import (
    EVENT_PLANS_CHANGED,
    EVENT_WATCHLIST_CHANGED,
    get_event_bus,
)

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
        elif key in ("mat_hub", "sell_hub"):
            from core.constants import TRADE_HUB_IDS
            from services.market import market_source_registry as ms_reg

            sval = str(val or "").strip()
            if not sval:
                return None, f"{key} 不能为空字符串"
            low = sval.lower()
            is_valid = sval in TRADE_HUB_IDS or low in {h.lower() for h in TRADE_HUB_IDS}
            if not is_valid and ":" in sval:
                prefix, _, rest = sval.partition(":")
                prefix_l = prefix.strip().lower()
                rest_s = rest.strip()
                if prefix_l in ("region", "station", "structure") and rest_s.isdigit():
                    norm_sid = f"{prefix_l}:{int(rest_s)}"
                    is_valid = (prefix_l == "region" and int(rest_s) in ms_reg.BUILTIN_REGION_IDS) or (
                        ms_reg.get_source(norm_sid) is not None
                    )
            if not is_valid:
                return None, f"无效的市场中心/数据源 {key}：{sval}"
            cleaned[key] = sval
        elif key in ("mat_hangar_id", "deposit_hangar_id"):
            if val is None:
                cleaned[key] = None
            elif isinstance(val, bool) or not isinstance(val, (int, float)) or not float(val).is_integer():
                return None, f"机库 ID {key} 必须是正整数或 null"
            else:
                ival = int(val)
                if ival <= 0:
                    return None, f"机库 ID {key} 必须大于 0（收到 {ival}）"
                cleaned[key] = ival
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

        def _restore(current: dict[str, Any]) -> dict[str, Any]:
            current[key_name] = prev_list
            return current

        user_settings.update_settings(_restore)
        return len(record.get("ids") or [])
    if kind == "trade_cart_apply":
        from services.market.trade_cart_service import _read_list_type

        cart = TradeCartService()
        cart.load()
        delta_entries = record.get("delta_entries")
        if isinstance(delta_entries, list):
            changed = 0
            for entry in reversed(delta_entries):
                if not isinstance(entry, dict):
                    continue
                target_key = tuple(entry.get("key") or ())
                if len(target_key) != 6:
                    continue
                old_qty = entry.get("old_qty")
                delta_qty = int(entry.get("delta_qty") or 0)
                for idx in range(len(cart._items) - 1, -1, -1):
                    it = cart._items[idx]
                    it_key = (
                        int(it.get("type_id") or 0),
                        str(it.get("from_hub") or ""),
                        str(it.get("to_hub") or ""),
                        str(it.get("from_mode") or ""),
                        str(it.get("to_mode") or ""),
                        _read_list_type(it.get("list_type")),
                    )
                    if it_key != target_key:
                        continue
                    if old_qty is None:
                        rem_qty = int(it.get("qty") or 0) - delta_qty
                        if rem_qty <= 0:
                            cart._items.pop(idx)
                        else:
                            it["qty"] = rem_qty
                    else:
                        cur_qty = int(it.get("qty") or 0)
                        restored_qty = max(1, cur_qty - delta_qty)
                        it["qty"] = restored_qty
                    changed += 1
                    break
            cart.rebuild()
            cart.save()
            return changed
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
