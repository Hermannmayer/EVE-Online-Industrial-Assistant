"""AI 研判回复的 JSON 提取、截断修复与结构化校验。"""

from __future__ import annotations

import json
import re
from typing import Any

from core.logger import log

from .grounding import _ground_brief_cards


def _try_decode_json_dict(candidate: str) -> dict[str, Any] | None:
    """尝试将候选文本解析为 JSON dict（兼容尾逗号等常见 LLM 轻微格式偏差）。"""
    s = candidate.strip()
    if not s:
        return None
    for attempt in (s, re.sub(r",\s*([}\]])", r"\1", s)):
        try:
            obj = json.loads(attempt)
            if isinstance(obj, dict):
                return obj
        except Exception:
            log.debug("services/ai_brief_service.py:842 suppressed exception", exc_info=True)
            continue
    return None


def _extract_brief_dict(text: str) -> dict[str, Any] | None:
    """从可能包含思考标签、Markdown 代码块或前后说明的回复中提取目标 JSON 对象。"""
    # 1. 剥离推理模型的 <think> / <reasoning> / <thought> 思考过程
    cleaned = re.sub(
        r"<(?:think|thinking|reasoning|thought)>[\s\S]*?</(?:think|thinking|reasoning|thought)>",
        "",
        text,
        flags=re.IGNORECASE,
    ).strip()
    if not cleaned:
        cleaned = text

    def _unwrap(obj: dict[str, Any]) -> dict[str, Any] | None:
        if "summary" in obj or "cards" in obj:
            return obj
        for wrap_key in ("data", "brief", "result", "output"):
            inner = obj.get(wrap_key)
            if isinstance(inner, dict) and ("summary" in inner or "cards" in inner):
                return inner
        return None

    # 2. 优先解析 Markdown 代码块（从后往前，防止前面的示例块干扰）
    fenced = re.findall(r"```(?:json|JSON)?\s*([\s\S]*?)```", cleaned)
    for block in reversed(fenced):
        obj = _try_decode_json_dict(block)
        if obj is not None:
            unwrapped = _unwrap(obj)
            if unwrapped is not None:
                return unwrapped

    # 3. 整体直接解析
    direct = _try_decode_json_dict(cleaned)
    if direct is not None:
        unwrapped = _unwrap(direct)
        if unwrapped is not None:
            return unwrapped

    # 4. 使用 JSONDecoder.raw_decode 扫描所有 `{` 起点，避免前后说明文本里的花括号干扰
    decoder = json.JSONDecoder()
    fallback_dict: dict[str, Any] | None = None
    pos = 0
    while True:
        idx = cleaned.find("{", pos)
        if idx < 0:
            break
        try:
            obj, end_idx = decoder.raw_decode(cleaned, idx)
            if isinstance(obj, dict):
                unwrapped = _unwrap(obj)
                if unwrapped is not None:
                    return unwrapped
                if fallback_dict is None:
                    fallback_dict = obj
            pos = max(idx + 1, end_idx)
            continue
        except Exception:
            log.debug("services/ai_brief_service.py:902 suppressed exception", exc_info=True)
        pos = idx + 1

    # 5. 兜底：截取首 `{` 到尾 `}` 并清理尾逗号再试
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start >= 0 and end > start:
        obj = _try_decode_json_dict(cleaned[start : end + 1])
        if obj is not None:
            unwrapped = _unwrap(obj)
            if unwrapped is not None:
                return unwrapped
            if fallback_dict is None:
                fallback_dict = obj

    # 6. 截断 JSON 自动补全修复（应对推理模型触及 max_tokens 导致尾部未闭合）
    if start >= 0:
        repaired = _repair_truncated_json(cleaned[start:])
        if repaired is not None:
            unwrapped = _unwrap(repaired)
            if unwrapped is not None:
                return unwrapped
            if fallback_dict is None:
                fallback_dict = repaired

    return fallback_dict


def _repair_truncated_json(raw: str) -> dict[str, Any] | None:
    """尝试修复因 max_tokens 截断而未闭合的 JSON 对象，保留已完整生成的 summary / cards。"""
    s = str(raw or "").strip()
    if not s.startswith("{"):
        return None

    # 逐步回退到最后一个可能合法的分隔点（`,` / `}` / `]` / `"`），补齐未闭合的引号和括号栈
    def _close_prefix(prefix: str) -> dict[str, Any] | None:
        in_str = False
        escaped = False
        stack: list[str] = []
        for ch in prefix:
            if in_str:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_str = False
            else:
                if ch == '"':
                    in_str = True
                elif ch == "{":
                    stack.append("}")
                elif ch == "[":
                    stack.append("]")
                elif ch in ("}", "]") and stack and stack[-1] == ch:
                    stack.pop()
        candidate = prefix
        if in_str:
            if escaped:
                candidate = candidate[:-1]
            candidate += '"'
        # 去掉末尾悬挂逗号或冒号
        candidate = re.sub(r"[,:\s]+$", "", candidate)
        candidate += "".join(reversed(stack))
        return _try_decode_json_dict(candidate)

    direct = _close_prefix(s)
    if direct is not None:
        return direct
    # 若末尾停在半个 key/value 上，向前退到上一个完整元素边界（`}` 或 `]` 或 `,`）
    for cut_char in ("}", "]", ","):
        idx = s.rfind(cut_char)
        while idx > 1:
            part = s[: idx + (0 if cut_char == "," else 1)]
            repaired = _close_prefix(part)
            if repaired is not None:
                return repaired
            idx = s.rfind(cut_char, 0, idx)
    return None


def _parse_llm_brief_json(
    raw_text: str,
    snapshot: dict[str, Any] | None = None,
    prev_cards: list[dict[str, Any]] | None = None,
) -> tuple[list[str], list[dict[str, Any]]] | None:
    """从 LLM 回复中提取严格 JSON `{summary: [...], cards: [...]}` 并执行后置校验。"""
    text = str(raw_text or "").strip()
    if not text:
        return None
    parsed = _extract_brief_dict(text)
    if not isinstance(parsed, dict):
        log.warning("AI 研判 JSON 解析失败（长度=%d），片段=%r", len(text), text[:240])
        return None
    raw_summary = parsed.get("summary")
    raw_cards = parsed.get("cards")
    if isinstance(raw_summary, str):
        summary = [line.strip(" -•*\t") for line in raw_summary.splitlines() if line.strip(" -•*\t")]
    elif isinstance(raw_summary, list):
        summary = [str(s).strip() for s in raw_summary if str(s).strip()]
    else:
        summary = []
    raw_card_list = [c for c in raw_cards[:8] if isinstance(c, dict)] if isinstance(raw_cards, list) else []
    cards = _ground_brief_cards(raw_card_list, snapshot=snapshot, prev_cards=prev_cards)
    if not summary and not cards:
        log.warning("AI 研判 JSON 缺少有效 summary/cards，keys=%s", list(parsed.keys()))
        return None
    return summary[:6], cards
