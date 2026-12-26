"""AI 市场研判服务：快照采集、标的校验、兜底规则、JSON 解析、交易画像与历史回测。"""

from __future__ import annotations

import json as json
import re as re
import threading as threading
import time as time
from typing import Any as Any

from core.logger import log as log
from services.ai import ai_brief_repo as ai_brief_repo
from services.ai import ai_settings as ai_settings
from services.storage import inventory_manager as inventory_manager

from .fallback import _build_fallback_market_brief as _build_fallback_market_brief
from .grounding import _VALID_BRIEF_DIRECTIONS as _VALID_BRIEF_DIRECTIONS
from .grounding import _VALID_BRIEF_HORIZONS as _VALID_BRIEF_HORIZONS
from .grounding import _VALID_BRIEF_RISK_LEVELS as _VALID_BRIEF_RISK_LEVELS
from .grounding import _build_cand_lookup as _build_cand_lookup
from .grounding import _fmt_brief_price as _fmt_brief_price
from .grounding import _ground_brief_cards as _ground_brief_cards
from .grounding import _is_bearish_brief_category as _is_bearish_brief_category
from .grounding import _normalize_brief_direction as _normalize_brief_direction
from .grounding import _safe_pos_float as _safe_pos_float
from .history import _compute_ai_brief_history_stats as _compute_ai_brief_history_stats
from .history import _load_ai_brief_history as _load_ai_brief_history
from .history import _load_persisted_ai_briefs as _load_persisted_ai_briefs
from .history import _lookup_current_sell_prices as _lookup_current_sell_prices
from .history import _parse_created_at_epoch as _parse_created_at_epoch
from .history import _record_ai_brief_history as _record_ai_brief_history
from .history import _save_persisted_ai_brief as _save_persisted_ai_brief
from .json_parsing import _extract_brief_dict as _extract_brief_dict
from .json_parsing import _parse_llm_brief_json as _parse_llm_brief_json
from .json_parsing import _repair_truncated_json as _repair_truncated_json
from .json_parsing import _try_decode_json_dict as _try_decode_json_dict
from .profile import _DEFAULT_PROFILE_CAPITAL as _DEFAULT_PROFILE_CAPITAL
from .profile import _DEFAULT_PROFILE_FOCUS as _DEFAULT_PROFILE_FOCUS
from .profile import _DEFAULT_PROFILE_RISK as _DEFAULT_PROFILE_RISK
from .profile import _LEGACY_CAPITAL_MAP as _LEGACY_CAPITAL_MAP
from .profile import _LEGACY_FOCUS_MAP as _LEGACY_FOCUS_MAP
from .profile import _LEGACY_RISK_MAP as _LEGACY_RISK_MAP
from .profile import _PROFILE_CAPITAL_LABELS as _PROFILE_CAPITAL_LABELS
from .profile import _PROFILE_FOCUS_LABELS as _PROFILE_FOCUS_LABELS
from .profile import _PROFILE_RISK_LABELS as _PROFILE_RISK_LABELS
from .profile import _format_profile_for_prompt as _format_profile_for_prompt
from .profile import _load_ai_trading_profile as _load_ai_trading_profile
from .profile import _normalize_profile_capital as _normalize_profile_capital
from .profile import _normalize_profile_focus as _normalize_profile_focus
from .profile import _normalize_profile_risk as _normalize_profile_risk
from .profile import _save_ai_trading_profile as _save_ai_trading_profile
from .readiness import _detect_ai_brief_mode_label as _detect_ai_brief_mode_label
from .readiness import _is_ai_brief_ready as _is_ai_brief_ready
from .snapshot import _BRIEF_SNAPSHOT_CACHE as _BRIEF_SNAPSHOT_CACHE
from .snapshot import _BRIEF_SNAPSHOT_LOCK as _BRIEF_SNAPSHOT_LOCK
from .snapshot import _BRIEF_SNAPSHOT_TTL_SEC as _BRIEF_SNAPSHOT_TTL_SEC
from .snapshot import _collect_market_brief_snapshot as _collect_market_brief_snapshot

__all__ = [
    "Any",
    "ai_brief_repo",
    "ai_settings",
    "inventory_manager",
    "json",
    "log",
    "re",
    "threading",
    "time",
]
