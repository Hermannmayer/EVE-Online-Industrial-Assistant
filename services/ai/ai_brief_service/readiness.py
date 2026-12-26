"""AI 研判配置就绪判断与模式标签检测。"""

from __future__ import annotations

from typing import Any

from core.logger import log
from services.ai import ai_settings


def _is_ai_brief_ready(config: Any) -> bool:
    """判断 AI 研判配置是否就绪（本地免密服务有 base_url，或云端服务有 api_key）。"""
    requires_key = bool(getattr(config, "requires_api_key", True))
    base_url = str(getattr(config, "base_url", "") or "").strip()
    api_key = str(getattr(config, "api_key", "") or "").strip()
    return (not requires_key and bool(base_url)) or (requires_key and bool(api_key))


def _detect_ai_brief_mode_label() -> str:
    """实时检测当前 AI 研判模式标签。"""
    from services.infra.ui_text import text as t

    try:
        config = ai_settings.load_ai_config()
        if _is_ai_brief_ready(config):
            label = str(getattr(config, "model", "") or getattr(config, "provider", "") or "").strip()
            return (
                t(f"AI 深度研判就绪（{label}）", f"AI deep analysis ready ({label})")
                if label
                else t("AI 深度研判就绪", "AI deep analysis ready")
            )
    except Exception:
        log.debug("检测 AI 研判配置失败", exc_info=True)
    return t("本地数据研判（未配置 AI 密钥）", "Local data analysis (no AI key configured)")
