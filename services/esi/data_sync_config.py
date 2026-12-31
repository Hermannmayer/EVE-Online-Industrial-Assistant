"""数据同步策略配置规范化辅助函数（自 data_sync_service 拆分以严守单文件行数门禁）。"""

from __future__ import annotations

from typing import Any

from core.constants import TRADE_HUBS

_MIN_TTL_SECONDS = 300
_MAX_TTL_SECONDS = 30 * 86400
_VALID_CONTRACT_SOURCES = ("everef", "esi")
_VALID_HISTORY_DAYS = (14, 30, 60, 90)


def _clamp_ttl(raw: Any, fallback: int) -> int:
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return fallback
    return max(_MIN_TTL_SECONDS, min(_MAX_TTL_SECONDS, val))


def _sanitize_domain_options(key: str, raw: Any) -> dict[str, Any]:
    src = raw if isinstance(raw, dict) else {}
    if key == "prices":
        raw_regions = src.get("regions")
        regions = [str(r) for r in raw_regions if str(r) in TRADE_HUBS] if isinstance(raw_regions, list) else []
        dedup: list[str] = []
        for r in regions:
            if r not in dedup:
                dedup.append(r)
        return {"regions": dedup or ["Jita"]}
    if key == "contracts":
        val = str(src.get("source") or "everef").strip().lower()
        return {"source": val if val in _VALID_CONTRACT_SOURCES else "everef"}
    if key == "history":
        try:
            days = int(src.get("days", 30))
        except (TypeError, ValueError):
            days = 30
        return {"days": days if days in _VALID_HISTORY_DAYS else 30}
    return {}
