"""通用 UTC 时间解析纯函数（零 IO / 零服务层依赖）。"""

from __future__ import annotations

from datetime import UTC, datetime


def parse_iso_utc(raw: str | None) -> datetime | None:
    """将 ISO-8601 时间串解析为带 UTC 时区的 datetime；无法解析返回 None。"""
    if not raw:
        return None
    text = str(raw).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


__all__ = ["parse_iso_utc"]
