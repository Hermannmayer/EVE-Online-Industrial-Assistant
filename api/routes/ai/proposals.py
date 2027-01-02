"""AI 提案应用、撤销、Multibuy 格式化路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from core.logger import log
from services.ai import ai_chat_store

from ._common import (
    _APPLIABLE_PROPOSAL_KINDS,
    _AUDIT_LOG,
    _LAST_APPLIED_ACTION,
    _PROPOSAL_LOCK,
    _UNDO_STACK,
    _append_audit_entry,
    _load_audit_undo_state,
)
from .proposals_validation import (
    _PLAN_ALLOWED_COLUMNS,
    _WATCHLIST_ALLOWED_COLUMNS,
    _push_undo_entry,
    _rollback_undo_record,
    _validate_plan_update_changes,
)

router = APIRouter()
_load_audit_undo_state()


def _apply_proposal_core(
    proposal: dict[str, Any],
    int_indices: list[int],
    raw_overrides: Any = None,
) -> dict[str, Any]:
    """执行单条提案落盘，返回 `{ok, kind, ids, note, target_nav, undo_record}`（不操作撤销栈与幂等表）。"""
    from .proposal_handlers import dispatch_proposal

    return dispatch_proposal(proposal, int_indices, raw_overrides)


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
        can_undo = res.get("can_undo", True) is not False
        if can_undo:
            undo_record = dict(res.pop("undo_record", None) or {"kind": kind, "ids": list(res.get("ids") or [])})
            undo_record["pid"] = pid
            undo_record["note"] = res.get("note") or ""
            undo_token = _push_undo_entry(undo_record)
        else:
            res.pop("undo_record", None)
            undo_token = ""
            _append_audit_entry(
                {
                    "action": "apply",
                    "kind": str(res.get("kind") or kind),
                    "ids": list(res.get("ids") or []),
                    "note": str(res.get("note") or ""),
                    "undo_token": "",
                }
            )
    return {
        "ok": True,
        "kind": res["kind"],
        "ids": res["ids"],
        "pid": pid,
        "note": res["note"],
        "can_undo": can_undo,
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


__all__ = [
    "_PLAN_ALLOWED_COLUMNS",
    "_WATCHLIST_ALLOWED_COLUMNS",
    "_push_undo_entry",
    "_rollback_undo_record",
    "_validate_plan_update_changes",
    "apply_ai_proposal",
    "list_ai_audit",
    "proposal_multibuy",
    "router",
    "undo_ai_proposal",
]
