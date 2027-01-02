"""多会话对话历史、按日用量归档与提案幂等记录（存 `data/ai_chat_history.json`）。

线程安全：全部读写经模块级可重入锁序列化；原子写盘 + 带时间戳损坏备份。
向后兼容：顶层 `messages` 与 `usage` 始终与当前活跃会话/当日用量保持同步。
"""

from __future__ import annotations

import os
import threading
import uuid
from datetime import date, datetime
from typing import Any

from core.logger import log
from core.paths import data_dir
from services.infra.json_store import read_json_strict, write_json

__all__ = [
    "MAX_MESSAGES",
    "MAX_SESSIONS",
    "active_session_id",
    "append_message",
    "archive_messages",
    "clear",
    "clear_session",
    "create_session",
    "delete_session",
    "export_session_markdown",
    "history_path",
    "is_proposal_applied",
    "list_sessions",
    "load_messages",
    "mark_proposal_applied",
    "pin_session",
    "record_usage",
    "rename_session",
    "replace_session_messages",
    "search_sessions",
    "switch_session",
    "truncate_from",
    "unmark_proposal_applied",
    "usage_recent_days",
    "usage_text",
    "usage_text_fast",
    "usage_today",
]

MAX_MESSAGES = 200
MAX_ARCHIVED_MESSAGES = 500
MAX_SESSIONS = 50
_MAX_USAGE_DAYS = 30
_MAX_APPLIED_PROPOSALS = 200
_FILE_NAME = "ai_chat_history.json"
_LOCK = threading.RLock()


def history_path() -> str:
    """历史文件绝对路径（测试用 `EVE_ASSISTANT_APP_ROOT` 隔离）。"""
    return os.path.join(data_dir(), _FILE_NAME)


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _new_session(title: str = "新对话", messages: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    now = _now_iso()
    return {
        "id": uuid.uuid4().hex[:12],
        "title": (title or "新对话").strip()[:40] or "新对话",
        "created_at": now,
        "updated_at": now,
        "pinned": False,
        "messages": list(messages or []),
        "archived_messages": [],
    }


def _empty_usage(day: str = "") -> dict[str, Any]:
    return {
        "date": day,
        "count": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "cached_tokens": 0,
        "reasoning_tokens": 0,
        "cost_cny": 0.0,
    }


def _empty() -> dict[str, Any]:
    sess = _new_session("默认对话")
    return {
        "active_session_id": sess["id"],
        "sessions": [sess],
        "messages": [],
        "usage": _empty_usage(),
        "usage_history": {},
        "applied_proposals": [],
    }


def _backup_corrupt(path: str) -> None:
    try:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        os.replace(path, f"{path}.corrupt.{ts}")
    except OSError:
        log.debug("备份损坏的对话历史失败", exc_info=True)


def _normalize_data(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        return _empty()
    raw_sessions = data.get("sessions")
    legacy_msgs = data.get("messages") if isinstance(data.get("messages"), list) else []
    sessions: list[dict[str, Any]] = []
    if isinstance(raw_sessions, list) and raw_sessions:
        for item in raw_sessions:
            if not isinstance(item, dict):
                continue
            sid = str(item.get("id") or uuid.uuid4().hex[:12])
            raw_msgs = item.get("messages")
            msgs: list[Any] = raw_msgs if isinstance(raw_msgs, list) else []
            raw_archived = item.get("archived_messages")
            archived: list[Any] = raw_archived if isinstance(raw_archived, list) else []
            sessions.append(
                {
                    "id": sid,
                    "title": str(item.get("title") or "新对话")[:40],
                    "created_at": str(item.get("created_at") or _now_iso()),
                    "updated_at": str(item.get("updated_at") or _now_iso()),
                    "pinned": bool(item.get("pinned", False)),
                    "messages": msgs[-MAX_MESSAGES:],
                    "archived_messages": archived[-MAX_ARCHIVED_MESSAGES:],
                }
            )
    if not sessions:
        sessions = [_new_session("默认对话", (legacy_msgs or [])[-MAX_MESSAGES:])]

    active_id = str(data.get("active_session_id") or "")
    if not any(s["id"] == active_id for s in sessions):
        active_id = sessions[0]["id"]

    active_sess = next(s for s in sessions if s["id"] == active_id)
    usage = data.get("usage") if isinstance(data.get("usage"), dict) else _empty_usage()
    usage_history = data.get("usage_history") if isinstance(data.get("usage_history"), dict) else {}
    raw_applied = data.get("applied_proposals")
    applied: list[Any] = raw_applied if isinstance(raw_applied, list) else []

    return {
        "active_session_id": active_id,
        "sessions": sessions[:MAX_SESSIONS],
        "messages": active_sess["messages"],
        "usage": usage,
        "usage_history": usage_history,
        "applied_proposals": [str(x) for x in applied[-_MAX_APPLIED_PROPOSALS:]],
    }


def _read() -> dict[str, Any]:
    """读取历史；文件缺失或损坏备份后落盘默认会话，保证活跃会话 ID 跨调用稳定。"""
    path = history_path()
    raw, failed = read_json_strict(path)
    if failed:
        log.warning("对话历史损坏，已带时间戳备份并从空历史开始：%s", path)
        _backup_corrupt(path)
        data = _empty()
        _write(data)
        return data
    if raw is None:
        data = _empty()
        _write(data)
        return data
    return _normalize_data(raw)


def _write(data: dict[str, Any]) -> None:
    path = history_path()
    try:
        write_json(path, data, indent=2, fsync=True)
    except OSError:
        log.warning("写入对话历史失败：%s", path, exc_info=True)


def _active_session(data: dict[str, Any]) -> dict[str, Any]:
    aid = data["active_session_id"]
    for s in data["sessions"]:
        if s["id"] == aid:
            if isinstance(s, dict):
                return s
            return dict(s)
    first: dict[str, Any] = data["sessions"][0]
    return first


def _session_by_id(data: dict[str, Any], session_id: str) -> dict[str, Any] | None:
    sessions: list[dict[str, Any]] = data["sessions"]
    for s in sessions:
        if s["id"] == session_id:
            return s
    return None


def _sanitize_for_disk(message: dict[str, Any]) -> dict[str, Any]:
    """落盘前剔除 base64 图片字段，避免历史文件膨胀。"""
    cleaned = dict(message)
    image = cleaned.get("image")
    if isinstance(image, str) and image.startswith("data:"):
        cleaned.pop("image", None)
    return cleaned


def _auto_title_from_text(text: str) -> str:
    clean = " ".join((text or "").split())
    if not clean:
        return "新对话"
    return clean[:20] + ("…" if len(clean) > 20 else "")


# ── 会话管理 ──


def active_session_id() -> str:
    with _LOCK:
        return str(_read()["active_session_id"])


def list_sessions() -> list[dict[str, Any]]:
    """返回全部会话摘要（置顶优先，同组按最近更新时间降序，不强行置顶当前活跃会话）。"""
    with _LOCK:
        data = _read()
        aid = data["active_session_id"]
        items = [
            {
                "id": s["id"],
                "title": s["title"],
                "count": len(s["messages"]),
                "updated_at": s["updated_at"],
                "active": s["id"] == aid,
                "pinned": bool(s.get("pinned", False)),
            }
            for s in data["sessions"]
        ]
        pinned_items = sorted((x for x in items if x["pinned"]), key=lambda x: x["updated_at"], reverse=True)
        normal_items = sorted((x for x in items if not x["pinned"]), key=lambda x: x["updated_at"], reverse=True)
        return pinned_items + normal_items


def create_session(title: str = "新对话") -> dict[str, Any]:
    with _LOCK:
        data = _read()
        sess = _new_session(title)
        data["sessions"].insert(0, sess)
        data["sessions"] = data["sessions"][:MAX_SESSIONS]
        data["active_session_id"] = sess["id"]
        data["messages"] = sess["messages"]
        _write(data)
        return {
            "id": sess["id"],
            "title": sess["title"],
            "count": 0,
            "updated_at": sess["updated_at"],
            "active": True,
            "pinned": False,
        }


def switch_session(session_id: str) -> list[dict[str, Any]]:
    with _LOCK:
        data = _read()
        for s in data["sessions"]:
            if s["id"] == session_id:
                data["active_session_id"] = s["id"]
                data["messages"] = s["messages"]
                _write(data)
                return list(s["messages"])
        return list(_active_session(data)["messages"])


def rename_session(session_id: str, title: str) -> bool:
    clean = (title or "").strip()[:40]
    if not clean:
        return False
    with _LOCK:
        data = _read()
        for s in data["sessions"]:
            if s["id"] == session_id:
                s["title"] = clean
                s["updated_at"] = _now_iso()
                _write(data)
                return True
        return False


def pin_session(session_id: str, pinned: bool) -> bool:
    """设置或取消会话置顶状态。"""
    with _LOCK:
        data = _read()
        for s in data["sessions"]:
            if s["id"] == session_id:
                s["pinned"] = bool(pinned)
                _write(data)
                return True
        return False


def archive_messages(session_id: str, messages: list[dict[str, Any]]) -> None:
    """压缩前将原文消息追加归档到会话的 `archived_messages`，避免永久销毁。"""
    if not messages:
        return
    with _LOCK:
        data = _read()
        sess = _session_by_id(data, session_id)
        if sess is None:
            return
        archived = list(sess.get("archived_messages") or [])
        for msg in messages:
            archived.append(_sanitize_for_disk(msg))
        sess["archived_messages"] = archived[-MAX_ARCHIVED_MESSAGES:]
        _write(data)


def delete_session(session_id: str) -> list[dict[str, Any]]:
    with _LOCK:
        data = _read()
        remaining = [s for s in data["sessions"] if s["id"] != session_id]
        if not remaining:
            remaining = [_new_session("默认对话")]
        data["sessions"] = remaining
        if data["active_session_id"] == session_id:
            data["active_session_id"] = remaining[0]["id"]
        active = _active_session(data)
        data["messages"] = active["messages"]
        _write(data)
        return list(active["messages"])


def search_sessions(query: str) -> list[dict[str, Any]]:
    kw = (query or "").strip().lower()
    if not kw:
        return list_sessions()
    with _LOCK:
        data = _read()
        aid = data["active_session_id"]
        hits: list[dict[str, Any]] = []
        for s in data["sessions"]:
            in_title = kw in s["title"].lower()
            in_body = any(kw in str(m.get("text") or "").lower() for m in s["messages"])
            if in_title or in_body:
                hits.append(
                    {
                        "id": s["id"],
                        "title": s["title"],
                        "count": len(s["messages"]),
                        "updated_at": s["updated_at"],
                        "active": s["id"] == aid,
                        "pinned": bool(s.get("pinned", False)),
                    }
                )
        pinned_hits = sorted((x for x in hits if x["pinned"]), key=lambda x: x["updated_at"], reverse=True)
        normal_hits = sorted((x for x in hits if not x["pinned"]), key=lambda x: x["updated_at"], reverse=True)
        return pinned_hits + normal_hits


def export_session_markdown(session_id: str = "") -> str:
    """将指定（或当前活跃）会话导出为可分享的 Markdown 文本。"""
    with _LOCK:
        data = _read()
        sess = (
            next((s for s in data["sessions"] if s["id"] == session_id), None) if session_id else _active_session(data)
        )
        if sess is None:
            sess = _active_session(data)
        lines = [f"# {sess['title']}", "", f"> 导出时间：{_now_iso()}", ""]
        for m in sess["messages"]:
            role = "用户" if m.get("role") == "user" else "AI 助手"
            lines.append(f"## {role}")
            if m.get("reasoning"):
                lines.append("<details><summary>思考过程</summary>\n")
                lines.append(str(m["reasoning"]))
                lines.append("\n</details>\n")
            lines.append(str(m.get("text") or ""))
            if m.get("meta"):
                lines.append(f"\n*{m['meta']}*")
            lines.append("")
        return "\n".join(lines).strip() + "\n"


# ── 消息读写（兼容原有单会话 API）──


def load_messages(session_id: str | None = None) -> list[dict[str, Any]]:
    """读取指定会话（缺省为当前活跃会话）的消息；显式会话不存在时返回空列表。"""
    with _LOCK:
        data = _read()
        if session_id:
            sess = _session_by_id(data, session_id)
            return list(sess["messages"]) if sess is not None else []
        return list(_active_session(data)["messages"])


def append_message(message: dict[str, Any], session_id: str | None = None) -> None:
    """向指定会话（缺省为当前活跃会话）追加一条消息；显式会话不存在时丢弃，避免串写到其它会话。"""
    with _LOCK:
        data = _read()
        if session_id:
            sess = _session_by_id(data, session_id)
            if sess is None:
                return
        else:
            sess = _active_session(data)
        msgs = list(sess["messages"])
        cleaned = _sanitize_for_disk(message)
        if not msgs and cleaned.get("role") == "user" and sess["title"] in ("新对话", "默认对话"):
            sess["title"] = _auto_title_from_text(str(cleaned.get("text") or ""))
        msgs.append(cleaned)
        sess["messages"] = msgs[-MAX_MESSAGES:]
        sess["updated_at"] = _now_iso()
        if sess["id"] == data["active_session_id"]:
            data["messages"] = sess["messages"]
        _write(data)


def truncate_from(index: int, session_id: str | None = None) -> list[dict[str, Any]]:
    """截断指定会话（缺省为当前活跃会话）从 `index`（含）往后的消息，用于重新生成或编辑分叉。"""
    with _LOCK:
        data = _read()
        if session_id:
            sess = _session_by_id(data, session_id)
            if sess is None:
                return []
        else:
            sess = _active_session(data)
        idx = max(0, int(index))
        sess["messages"] = list(sess["messages"])[:idx]
        sess["updated_at"] = _now_iso()
        if sess["id"] == data["active_session_id"]:
            data["messages"] = sess["messages"]
        _write(data)
        return list(sess["messages"])


def clear() -> None:
    """清空当前活跃会话的历史（保留用量统计与其它会话）。"""
    with _LOCK:
        data = _read()
        sess = _active_session(data)
        sess["messages"] = []
        sess["updated_at"] = _now_iso()
        data["messages"] = []
        _write(data)


def replace_session_messages(session_id: str, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """在单一锁内原子替换指定会话的消息列表，不切换或污染全局活跃会话。"""
    with _LOCK:
        data = _read()
        sess = _session_by_id(data, session_id)
        if sess is None:
            return []
        cleaned = [_sanitize_for_disk(m) for m in messages if isinstance(m, dict)][-MAX_MESSAGES:]
        sess["messages"] = cleaned
        sess["updated_at"] = _now_iso()
        if sess["id"] == data["active_session_id"]:
            data["messages"] = sess["messages"]
        _write(data)
        return list(sess["messages"])


def clear_session(session_id: str) -> bool:
    """在单一锁内原子清空指定会话的消息历史，不切换或污染全局活跃会话。"""
    with _LOCK:
        data = _read()
        sess = _session_by_id(data, session_id)
        if sess is None:
            return False
        sess["messages"] = []
        sess["updated_at"] = _now_iso()
        if sess["id"] == data["active_session_id"]:
            data["messages"] = []
        _write(data)
        return True


# ── 提案幂等持久化 ──


def is_proposal_applied(proposal_id: str) -> bool:
    pid = (proposal_id or "").strip()
    if not pid:
        return False
    with _LOCK:
        return pid in _read()["applied_proposals"]


def mark_proposal_applied(proposal_id: str) -> None:
    pid = (proposal_id or "").strip()
    if not pid:
        return
    with _LOCK:
        data = _read()
        if pid not in data["applied_proposals"]:
            data["applied_proposals"].append(pid)
            data["applied_proposals"] = data["applied_proposals"][-_MAX_APPLIED_PROPOSALS:]
            _write(data)


def unmark_proposal_applied(proposal_id: str) -> None:
    pid = (proposal_id or "").strip()
    if not pid:
        return
    with _LOCK:
        data = _read()
        if pid in data["applied_proposals"]:
            data["applied_proposals"] = [x for x in data["applied_proposals"] if x != pid]
            _write(data)


# ── 用量统计与按日归档 ──


def _rollover(usage: dict[str, Any]) -> dict[str, Any]:
    today = date.today().isoformat()
    if usage.get("date") != today:
        return _empty_usage(today)
    out = _empty_usage(today)
    out.update(usage)
    return out


def record_usage(
    *,
    prompt_tokens: int,
    completion_tokens: int,
    cost_cny: float,
    cached_tokens: int = 0,
    reasoning_tokens: int = 0,
) -> None:
    """记一次调用的用量并按自然日归档到 `usage_history`。"""
    with _LOCK:
        data = _read()
        usage = _rollover(dict(data.get("usage") or {}))
        usage["count"] = int(usage.get("count") or 0) + 1
        usage["prompt_tokens"] = int(usage.get("prompt_tokens") or 0) + int(prompt_tokens)
        usage["completion_tokens"] = int(usage.get("completion_tokens") or 0) + int(completion_tokens)
        usage["cached_tokens"] = int(usage.get("cached_tokens") or 0) + int(cached_tokens)
        usage["reasoning_tokens"] = int(usage.get("reasoning_tokens") or 0) + int(reasoning_tokens)
        usage["cost_cny"] = round(float(usage.get("cost_cny") or 0.0) + float(cost_cny), 6)
        data["usage"] = usage

        hist = dict(data.get("usage_history") or {})
        hist[usage["date"]] = dict(usage)
        # 仅保留最近 30 天
        for old_day in sorted(hist.keys())[:-_MAX_USAGE_DAYS]:
            hist.pop(old_day, None)
        data["usage_history"] = hist
        _write(data)


def usage_today() -> dict[str, Any]:
    with _LOCK:
        return _rollover(dict(_read().get("usage") or {}))


def usage_recent_days(days: int = 7) -> list[dict[str, Any]]:
    with _LOCK:
        data = _read()
        hist = dict(data.get("usage_history") or {})
        today_entry = _rollover(dict(data.get("usage") or {}))
        if today_entry["count"] > 0:
            hist[today_entry["date"]] = today_entry
        keys = sorted(hist.keys(), reverse=True)[: max(1, int(days))]
        return [dict(hist[k]) for k in keys]


_USAGE_CACHE: tuple[str, int, int, str, str, str] | None = None


def _format_usage_text(usage: dict[str, Any]) -> str:
    from services.infra.ui_text import is_english

    count = int(usage.get("count") or 0)
    total = int(usage.get("prompt_tokens") or 0) + int(usage.get("completion_tokens") or 0)
    tokens = f"{total / 1000:,.1f}k" if total >= 1000 else str(total)
    cached = int(usage.get("cached_tokens") or 0)
    cost = float(usage.get("cost_cny") or 0.0)
    if is_english():
        cache_hint = f" (cached {cached / 1000:,.1f}k)" if cached >= 1000 else ""
        return f"Today {count} calls · {tokens} tok{cache_hint} · ¥{cost:.2f}"
    cache_hint = f"（缓存 {cached / 1000:,.1f}k）" if cached >= 1000 else ""
    return f"今日 {count} 次 · {tokens} tokens{cache_hint} · ¥{cost:.2f}"


def usage_text() -> str:
    usage = usage_today()
    return _format_usage_text(usage)


def usage_text_fast() -> str:
    """带 (path, mtime_ns, size, date, lang) 缓存的今日用量文本，避免打开设置时重复反序列化全部会话。"""
    global _USAGE_CACHE
    from services.infra.ui_text import language

    today = date.today().isoformat()
    lang = language()
    path = history_path()
    try:
        st = os.stat(path)
        key_mtime = st.st_mtime_ns
        key_size = st.st_size
    except OSError:
        return _format_usage_text(_empty_usage(today))

    with _LOCK:
        cached = _USAGE_CACHE
        if cached is not None and cached[:5] == (path, key_mtime, key_size, today, lang):
            return cached[5]
        usage = _rollover(dict(_read().get("usage") or {}))
        text = _format_usage_text(usage)
        _USAGE_CACHE = (path, key_mtime, key_size, today, lang, text)
        return text
