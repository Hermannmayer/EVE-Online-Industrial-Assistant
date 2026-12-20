"""AI 多会话管理与模型同步子域。

从 `ai_bridge.py` 拆出，并提供显式 `SessionActionResult` 契约，避免把空列表 `[]` 误判为操作失败。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.logger import log
from services import ai_chat_store
from ui_qml.models.dict_list_model import DictListModel

__all__ = [
    "SessionActionResult",
    "create_session_action",
    "delete_session_action",
    "list_sessions_safe",
    "rename_session_action",
    "switch_session_action",
    "sync_sessions_model",
]


@dataclass(frozen=True)
class SessionActionResult:
    """多会话变更操作的结构化返回值。"""

    ok: bool
    session_id: str
    sessions: list[dict[str, Any]]
    error: str = ""


def list_sessions_safe() -> list[dict[str, Any]]:
    """读取当前会话列表，异常时记录日志并返回空列表。"""
    try:
        return list(ai_chat_store.list_sessions())
    except Exception:
        log.warning("读取 AI 会话列表失败", exc_info=True)
        return []


def sync_sessions_model(model: DictListModel) -> list[dict[str, Any]]:
    """将最新会话列表增量同步到 `DictListModel` 并返回副本。"""
    items = list_sessions_safe()
    model.set_items(items, key_field="id")
    return items


def create_session_action(bridge: Any) -> SessionActionResult:
    if bridge._busy or bridge._worker is not None:
        bridge._detach_active_worker()
    try:
        session = ai_chat_store.create_session()
    except Exception as exc:
        log.exception("新建 AI 会话失败")
        return SessionActionResult(ok=False, session_id="", sessions=list_sessions_safe(), error=str(exc))
    sid = str(session.get("id") or "")
    bridge._reload_active_session_messages()
    sessions = sync_sessions_model(bridge._sessions_model)
    bridge.sessionsChanged.emit()
    return SessionActionResult(ok=True, session_id=sid, sessions=sessions)


def switch_session_action(bridge: Any, session_id: str) -> SessionActionResult:
    sid = str(session_id or "").strip()
    if not sid:
        return SessionActionResult(ok=False, session_id="", sessions=list_sessions_safe(), error="empty_session_id")
    if bridge._busy or bridge._worker is not None:
        bridge._detach_active_worker()
    try:
        ai_chat_store.switch_session(sid)
    except Exception as exc:
        log.exception("切换 AI 会话失败: sid=%s", sid)
        return SessionActionResult(ok=False, session_id=sid, sessions=list_sessions_safe(), error=str(exc))
    bridge._reload_active_session_messages()
    sessions = sync_sessions_model(bridge._sessions_model)
    bridge.sessionsChanged.emit()
    return SessionActionResult(ok=True, session_id=sid, sessions=sessions)


def rename_session_action(bridge: Any, session_id: str, title: str) -> SessionActionResult:
    sid = str(session_id or "").strip()
    try:
        ok = bool(ai_chat_store.rename_session(sid, str(title or "")))
    except Exception as exc:
        log.exception("重命名 AI 会话失败: sid=%s", sid)
        return SessionActionResult(ok=False, session_id=sid, sessions=list_sessions_safe(), error=str(exc))
    sessions = sync_sessions_model(bridge._sessions_model)
    if ok:
        bridge.sessionsChanged.emit()
    return SessionActionResult(ok=ok, session_id=sid, sessions=sessions)


def delete_session_action(bridge: Any, session_id: str) -> SessionActionResult:
    sid = str(session_id or "").strip()
    if not sid:
        return SessionActionResult(ok=False, session_id="", sessions=list_sessions_safe(), error="empty_session_id")
    if bridge._busy or bridge._worker is not None:
        bridge._detach_active_worker()
    try:
        ai_chat_store.delete_session(sid)
    except Exception as exc:
        log.exception("删除 AI 会话失败: sid=%s", sid)
        return SessionActionResult(ok=False, session_id=sid, sessions=list_sessions_safe(), error=str(exc))
    bridge._reload_active_session_messages()
    sessions = sync_sessions_model(bridge._sessions_model)
    bridge.sessionsChanged.emit()
    return SessionActionResult(ok=True, session_id=sid, sessions=sessions)
