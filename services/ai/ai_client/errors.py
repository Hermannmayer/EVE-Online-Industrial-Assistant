"""AI 客户端错误文案构造与敏感信息脱敏。"""

from __future__ import annotations

import re

from .models import AiClientError


def _cancelled_error() -> AiClientError:
    err = AiClientError("已取消生成")
    err.retryable = False  # type: ignore[attr-defined]
    return err


def _sanitize_error_detail(detail: str) -> str:
    clean = re.sub(r"<[^>]+>", " ", detail or "")
    clean = re.sub(
        r"(?i)(bearer\s+|x-api-key[:=]\s*|api[_-]?key[:=]\s*|sk-(?:ant-)?[a-z0-9_-]{8,}|AIza[0-9A-Za-z_-]{16,})\S*",
        "[REDACTED]",
        clean,
    )
    clean = re.sub(r"(?i)([?&](?:api_?)?key=)[^&\s]+", r"\1[REDACTED]", clean)
    clean = " ".join(clean.split())
    return clean[:200]


def _http_message(code: int, detail: str) -> str:
    """把 HTTP 状态码翻成人话（用户看不懂 401）。"""
    table = {
        400: "请求格式不对（可能是模型名写错了）",
        401: "API Key 无效或已过期",
        402: "账户余额不足",
        403: "没有权限访问该模型",
        404: "Base URL 或模型名不存在",
        429: "请求太频繁，稍后再试",
    }
    base = table.get(code, f"模型服务返回 {code}")
    safe_detail = _sanitize_error_detail(detail)
    return f"{base}：{safe_detail}" if safe_detail else base
