"""对话历史与用量统计（JSON 文件，**不建表**）。

为什么不建表：`CLAUDE.md` 克制条款第 3 条 —— 只有 `user.db` 需要版本化迁移，
对话历史是一次性数据，为它加一版 schema 迁移不划算（`docs/dev/ai-plan.md` 5.3 节）。

存储位置 `data/ai_chat_history.json`（与 `settings.json` 同目录，跟着应用根走）。

损坏处理：JSON 解析失败 → 把原文件改名备份（`.corrupt-<时间戳>`）后从空历史开始，
**不静默丢数据**（用户还能找回）。
"""

from __future__ import annotations

import json
import os
from datetime import date
from typing import Any

from core.logger import log
from core.paths import data_dir

__all__ = [
    "MAX_MESSAGES",
    "append_message",
    "clear",
    "history_path",
    "load_messages",
    "record_usage",
    "usage_today",
]

#: 历史保留条数（超出丢弃最旧的）
MAX_MESSAGES = 200

_FILE_NAME = "ai_chat_history.json"


def history_path() -> str:
    """历史文件绝对路径（测试用 `EVE_ASSISTANT_APP_ROOT` 隔离）。"""
    return os.path.join(data_dir(), _FILE_NAME)


def _empty() -> dict[str, Any]:
    return {"messages": [], "usage": {"date": "", "count": 0, "prompt_tokens": 0, "completion_tokens": 0, "cost_cny": 0.0}}


def _read() -> dict[str, Any]:
    path = history_path()
    if not os.path.exists(path):
        return _empty()
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (json.JSONDecodeError, OSError, UnicodeDecodeError):
        # 吞的是「文件损坏 / 读不到」：备份后从空开始，不让 AI 面板打不开
        log.warning("对话历史损坏，已备份并从空历史开始：%s", path, exc_info=True)
        _backup_corrupt(path)
        return _empty()
    if not isinstance(data, dict):
        return _empty()
    messages = data.get("messages")
    data["messages"] = messages if isinstance(messages, list) else []
    usage = data.get("usage")
    data["usage"] = usage if isinstance(usage, dict) else _empty()["usage"]
    return data


def _backup_corrupt(path: str) -> None:
    try:
        os.replace(path, f"{path}.corrupt")
    except OSError:
        log.debug("备份损坏的对话历史失败", exc_info=True)


def _write(data: dict[str, Any]) -> None:
    path = history_path()
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
    except OSError:
        # 吞的是写盘异常：历史不是关键数据，写不进去只记日志，不能把对话打挂
        log.warning("写入对话历史失败：%s", path, exc_info=True)


def load_messages() -> list[dict[str, Any]]:
    """读全部历史消息（每条 `{role, text, ...}`）。"""
    return list(_read().get("messages") or [])


def append_message(message: dict[str, Any]) -> None:
    """追加一条消息，超出 `MAX_MESSAGES` 时丢最旧的。"""
    data = _read()
    messages = list(data.get("messages") or [])
    messages.append(message)
    data["messages"] = messages[-MAX_MESSAGES:]
    _write(data)


def clear() -> None:
    """清空历史（**保留**当日用量，用量是要报给用户看的）。"""
    data = _read()
    data["messages"] = []
    _write(data)


def _rollover(usage: dict[str, Any]) -> dict[str, Any]:
    today = date.today().isoformat()
    if usage.get("date") != today:
        return {"date": today, "count": 0, "prompt_tokens": 0, "completion_tokens": 0, "cost_cny": 0.0}
    return usage


def record_usage(*, prompt_tokens: int, completion_tokens: int, cost_cny: float) -> None:
    """记一次调用的用量（按自然日归零）。"""
    data = _read()
    usage = _rollover(dict(data.get("usage") or {}))
    usage["count"] = int(usage.get("count") or 0) + 1
    usage["prompt_tokens"] = int(usage.get("prompt_tokens") or 0) + int(prompt_tokens)
    usage["completion_tokens"] = int(usage.get("completion_tokens") or 0) + int(completion_tokens)
    usage["cost_cny"] = round(float(usage.get("cost_cny") or 0.0) + float(cost_cny), 6)
    data["usage"] = usage
    _write(data)


def usage_today() -> dict[str, Any]:
    """今日用量（**只读**，不归零写盘 —— 读一次不该产生副作用）。"""
    return _rollover(dict(_read().get("usage") or {}))


def usage_text() -> str:
    """底栏那一行：「今日 37 次 · 62k tokens · ¥0.42」。"""
    usage = usage_today()
    total = int(usage.get("prompt_tokens") or 0) + int(usage.get("completion_tokens") or 0)
    tokens = f"{total / 1000:,.1f}k" if total >= 1000 else str(total)
    return f"今日 {int(usage.get('count') or 0)} 次 · {tokens} tokens · ¥{float(usage.get('cost_cny') or 0):.2f}"
