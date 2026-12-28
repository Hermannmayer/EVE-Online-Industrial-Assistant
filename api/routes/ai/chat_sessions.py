"""AI 对话会话管理、历史压缩、Markdown 导出与流式取消路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from services.ai import ai_chat_store
from services.ai.ai_settings import is_configured, load_ai_config

from ._common import (
    _ACTIVE_CANCELS,
    _BASE_PROMPT_OVERHEAD_TOKENS,
    _CANCEL_LOCK,
    _COMPACT_KEEP_RECENT,
    _COMPACT_SUMMARY_MAX_CHARS,
    _estimate_message_tokens,
    _extractive_compact_summary,
    _fast_model_compact_summary,
)

router = APIRouter()


@router.get("/sessions")
def list_chat_sessions(q: str | None = None) -> dict[str, Any]:
    """列出或按关键词搜索本地保存的 AI 对话会话。"""
    kw = (q or "").strip()
    items = ai_chat_store.search_sessions(kw) if kw else ai_chat_store.list_sessions()
    return {
        "items": items,
        "active_session_id": ai_chat_store.active_session_id(),
    }


@router.patch("/sessions/{session_id}")
def update_chat_session(session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """更新指定会话的标题或置顶状态。"""
    updated = False
    if "title" in payload and payload.get("title") is not None:
        if ai_chat_store.rename_session(session_id, str(payload.get("title") or "")):
            updated = True
    if "pinned" in payload and payload.get("pinned") is not None:
        if ai_chat_store.pin_session(session_id, bool(payload.get("pinned"))):
            updated = True
    return {
        "ok": updated,
        "session_id": session_id,
        "items": ai_chat_store.list_sessions(),
    }


@router.post("/sessions")
def create_chat_session(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """新建 AI 对话会话并设为当前活跃会话。"""
    title = str((payload or {}).get("title") or "新对话")
    session = ai_chat_store.create_session(title)
    return {
        "session": session,
        "items": ai_chat_store.list_sessions(),
    }


@router.get("/sessions/{session_id}/messages")
def get_session_messages(session_id: str) -> dict[str, Any]:
    """切换并读取指定会话的历史消息。"""
    messages = ai_chat_store.switch_session(session_id)
    return {
        "session_id": ai_chat_store.active_session_id(),
        "messages": messages,
    }


def _compact_session_messages(
    session_id: str,
    *,
    mode: str = "extractive",
    cfg: Any = None,
) -> dict[str, Any]:
    """归档被压缩的早期原文，并按 `extractive` / `fast_model` 模式生成摘要写回会话。"""
    messages = ai_chat_store.load_messages(session_id)
    before_tokens = _BASE_PROMPT_OVERHEAD_TOKENS + sum(_estimate_message_tokens(m) for m in messages)
    if len(messages) <= _COMPACT_KEEP_RECENT:
        return {
            "ok": True,
            "before_tokens": before_tokens,
            "after_tokens": before_tokens,
            "mode": mode,
            "summary": "",
            "messages": messages,
        }
    older = messages[:-_COMPACT_KEEP_RECENT]
    recent = messages[-_COMPACT_KEEP_RECENT:]
    ai_chat_store.archive_messages(session_id, older)
    if str(mode or "extractive").strip().lower() == "fast_model":
        summary, used_mode = _fast_model_compact_summary(older, cfg, max_chars=_COMPACT_SUMMARY_MAX_CHARS)
    else:
        summary = _extractive_compact_summary(older, max_chars=_COMPACT_SUMMARY_MAX_CHARS)
        used_mode = "extractive"
    new_messages: list[dict[str, Any]] = []
    if summary:
        summary_text = f"【早期对话摘要（已压缩 {len(older)} 条消息，模式：{used_mode}）】\n{summary}"
        summary_msg = {
            "role": "assistant",
            "text": summary_text,
            "content": summary_text,
            "meta": "已压缩",
        }
        est_after = _BASE_PROMPT_OVERHEAD_TOKENS + sum(_estimate_message_tokens(m) for m in (summary_msg, *recent))
        if est_after < before_tokens:
            new_messages.append(summary_msg)
        else:
            summary = ""
    new_messages.extend(recent)
    ai_chat_store.truncate_from(0, session_id=session_id)
    for msg in new_messages:
        ai_chat_store.append_message(msg, session_id=session_id)
    persisted = ai_chat_store.load_messages(session_id)
    after_tokens = _BASE_PROMPT_OVERHEAD_TOKENS + sum(_estimate_message_tokens(m) for m in persisted)
    return {
        "ok": True,
        "before_tokens": before_tokens,
        "after_tokens": after_tokens,
        "mode": used_mode,
        "summary": summary,
        "messages": persisted,
    }


@router.post("/sessions/{session_id}/compact")
def compact_chat_session(session_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """对指定会话执行双模式（提取式 / 快模型）历史压缩并归档原文。"""
    ai_chat_store.switch_session(session_id)
    cfg = load_ai_config() if is_configured() else None
    req_mode = str((payload or {}).get("mode") or getattr(cfg, "compact_mode", "extractive") or "extractive")
    return _compact_session_messages(session_id, mode=req_mode, cfg=cfg)


@router.get("/sessions/{session_id}/export")
def export_chat_session(session_id: str) -> dict[str, Any]:
    """将指定会话导出为 Markdown 文本与建议文件名。"""
    markdown = ai_chat_store.export_session_markdown(session_id)
    safe_sid = "".join(ch for ch in session_id if ch.isalnum() or ch in ("-", "_")) or "session"
    return {
        "ok": True,
        "markdown": markdown,
        "filename": f"ai-session-{safe_sid}.md",
    }


@router.post("/sessions/{session_id}/clear")
def clear_chat_session(session_id: str) -> dict[str, Any]:
    """清空指定会话的消息历史。"""
    ai_chat_store.switch_session(session_id)
    ai_chat_store.clear()
    return {"ok": True, "session_id": ai_chat_store.active_session_id(), "messages": []}


@router.delete("/sessions/{session_id}")
def delete_chat_session(session_id: str) -> dict[str, Any]:
    """删除指定 AI 对话会话并返回更新后的会话列表。"""
    messages = ai_chat_store.delete_session(session_id)
    return {
        "ok": True,
        "active_session_id": ai_chat_store.active_session_id(),
        "items": ai_chat_store.list_sessions(),
        "messages": messages,
    }


@router.post("/chat/cancel")
def cancel_chat_stream(payload: dict[str, Any]) -> dict[str, Any]:
    """中止指定 request_id 对应的流式对话任务。"""
    request_id = str(payload.get("request_id") or "").strip()
    if not request_id:
        raise HTTPException(status_code=400, detail="request_id 不能为空")
    with _CANCEL_LOCK:
        ev = _ACTIVE_CANCELS.get(request_id)
    if ev is None:
        return {"ok": True, "found": False, "request_id": request_id}
    ev.set()
    return {"ok": True, "found": True, "request_id": request_id}
