"""AI 后台线程工作者（对话 / 面板刷新 / 市场研判简报 / 页内策略追问）。"""

from __future__ import annotations

import inspect
import json
import re
import sys
import threading
import time
import weakref
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QObject, QRunnable, Signal

from core.logger import log
from domain.ai_metrics import appraise
from services import ai_chat_store, ai_settings, inventory_manager
from services.ai_brief_service import (
    _build_fallback_market_brief,
    _collect_market_brief_snapshot,
    _compute_ai_brief_history_stats,
    _format_profile_for_prompt,
    _is_ai_brief_ready,
    _load_ai_brief_history,
    _parse_llm_brief_json,
    _record_ai_brief_history,
    _save_persisted_ai_brief,
)
from services.ai_client import AiClient, AiClientError
from services.ai_tools import SYSTEM_PROMPT, build_system_prompt, tool_schemas
from services.ai_tools import call as call_tool
from ui_qml.workers.managed_worker import ManagedWorker

if TYPE_CHECKING:
    from ui_qml.bridge.ai_bridge import AiBridge

MAX_TOOL_ROUNDS = 16
MAX_TOTAL_TOOL_CALLS = 24
MAX_ROUND_TOOL_CALLS = 8
MAX_REPEAT_TOOL_CALLS = 2
#: 默认/小上下文模型工具结果字符上限（大上下文模型按 context_window 动态放大）
MAX_TOOL_RESULT_CHARS = 12000
MAX_PAGE_CONTEXT_CHARS = 240
#: 对齐 OpenCode / Cline：保留 20%（至少 16K）输出与安全缓冲，剩余 80% 均可用于上下文
COMPACT_BUFFER_RATIO = 0.20
COMPACT_MIN_BUFFER_TOKENS = 16_384
#: 当历史占用达到可用上下文预算的 80% 时触发自动压缩
COMPACT_TRIGGER_RATIO = 0.80
#: 兜底默认上下文窗口（仅当完全无法探测模型规格时使用）
DEFAULT_HISTORY_TOKEN_BUDGET = 102_400
#: 兼容旧导出名（不再人为压死 1M/128K 模型上下文）
MAX_HISTORY_TOKEN_BUDGET = 1_000_000
#: 兼容旧导出名
COMPACT_TRIGGER_TOKENS = 81_920
#: 自动压缩时保留在原文里的最近消息条数（至少 3 轮完整问答）
COMPACT_KEEP_RECENT_MESSAGES = 6
#: 压缩摘要最大字符数
COMPACT_SUMMARY_MAX_CHARS = 2400
#: 同轮多步工具调用中，较早 tool 输出在接近上下文预算时折叠的阈值
IN_TURN_TOOL_COMPACT_CHARS = 2000
HISTORY_CONTEXT_RATIO = 0.80


def effective_context_window(config: Any) -> int:
    """解析模型真实上下文窗口（用户设置 > `/models` 实测 > LiteLLM 规格表 > 128K）。"""
    eff = getattr(config, "effective_context_window", None)
    if isinstance(eff, int) and eff > 0:
        return eff
    from services import ai_providers

    return ai_providers.resolve_context_window(
        str(getattr(config, "provider", "") or ""),
        str(getattr(config, "model", "") or ""),
        configured=int(getattr(config, "context_window", 0) or 0),
        detected_map=getattr(config, "model_context_windows", None),
    )


def history_token_budget(context_window: int = 0) -> int:
    """OpenCode 风格百分比缓冲：为系统提示与输出预留 max(16K, 20%)，其余全部可用。"""
    ctx = int(context_window or 0)
    if ctx <= 0:
        return DEFAULT_HISTORY_TOKEN_BUDGET
    buffer_tokens = max(COMPACT_MIN_BUFFER_TOKENS, int(ctx * COMPACT_BUFFER_RATIO))
    if ctx <= buffer_tokens:
        return max(4096, int(ctx * 0.70))
    return max(8192, ctx - buffer_tokens)


def compact_trigger_tokens(context_window: int = 0) -> int:
    """达到可用上下文预算的 80% 才触发自动压缩（128K≈82K，200K≈128K，1M≈640K）。"""
    return max(6000, int(history_token_budget(context_window) * COMPACT_TRIGGER_RATIO))


def tool_result_max_chars(context_window: int = 0) -> int:
    """按模型真实上下文窗口动态放宽单次工具返回字符上限，避免 1M/128K 模型被截断到 19 条。"""
    ctx = int(context_window or 0)
    if ctx >= 200_000:
        return 64_000
    if ctx >= 64_000:
        return 32_000
    return MAX_TOOL_RESULT_CHARS


_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SINGLE_LINE_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


def _sanitize_text(text: str, max_len: int, *, single_line: bool = False) -> str:
    cleaned = (_SINGLE_LINE_CONTROL_RE if single_line else _CONTROL_CHARS_RE).sub("", str(text or ""))
    return cleaned.strip()[:max_len]


def _get_ai_client_cls() -> Any:
    """优先使用 ai_bridge.AiClient（兼容单测 patch），回落至 services.ai_client.AiClient。"""
    mod = sys.modules.get("ui_qml.bridge.ai_bridge")
    cls = getattr(mod, "AiClient", None) if mod is not None else None
    return cls or AiClient


def _call_tool_compat(name: str, args: dict[str, Any]) -> dict[str, Any]:
    """优先走 ai_bridge.call_tool（兼容单测 patch），回落至 services.ai_tools.call。"""
    mod = sys.modules.get("ui_qml.bridge.ai_bridge")
    fn = getattr(mod, "call_tool", None) if mod is not None else None
    return (fn or call_tool)(name, args)


def _history_payload(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """把内部消息列表转成 API 的 messages。"""
    out: list[dict[str, Any]] = []
    for message in messages:
        if message.get("pending"):
            continue
        role = str(message.get("role") or "user")
        text = str(message.get("text") or "")
        image = message.get("image")
        if image:
            out.append(
                {
                    "role": role,
                    "content": [
                        {"type": "text", "text": text},
                        {"type": "image_url", "image_url": {"url": str(image)}},
                    ],
                }
            )
        else:
            out.append({"role": role, "content": text})
    return out


def _estimate_text_tokens(text: str) -> int:
    """按中英文字符粗估文本 token 数。"""
    if not text:
        return 0
    total = 0.0
    for ch in text:
        total += 1.5 if ord(ch) > 127 else 0.35
    return max(1, int(total))


def _estimate_message_tokens(message: dict[str, Any]) -> int:
    """估算单条 API 消息的 token 数，图片块按固定开销计价而非 base64 长度。"""
    content = message.get("content")
    tokens = 4
    if isinstance(content, str):
        tokens += _estimate_text_tokens(content)
    elif isinstance(content, list):
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text":
                tokens += _estimate_text_tokens(str(block.get("text") or ""))
            elif block.get("type") == "image_url":
                tokens += 512
    return tokens


def _trim_history(messages: list[dict[str, Any]], context_window: int = 0) -> list[dict[str, Any]]:
    """按模型真实上下文窗口（预留 20% 缓冲）动态裁剪历史，从最新消息向前保留至少 1 条。"""
    if not messages:
        return []
    budget = history_token_budget(context_window)
    kept: list[dict[str, Any]] = []
    used_tokens = 0
    for msg in reversed(messages):
        cost = _estimate_message_tokens(msg)
        if kept and used_tokens + cost > budget:
            break
        kept.append(msg)
        used_tokens += cost
    kept.reverse()
    return kept


def _message_plain_text(message: dict[str, Any]) -> str:
    content = message.get("content")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = [str(b.get("text") or "").strip() for b in content if isinstance(b, dict) and b.get("type") == "text"]
        return " ".join(p for p in parts if p)
    return ""


def _history_signature(messages: list[dict[str, Any]]) -> tuple[int, str]:
    if not messages:
        return (0, "")
    last = messages[-1]
    tail = _message_plain_text(last)[-120:]
    return (len(messages), f"{last.get('role', '')}:{len(tail)}:{tail}")


def _extractive_compact_summary(
    messages: list[dict[str, Any]],
    max_chars: int = COMPACT_SUMMARY_MAX_CHARS,
) -> str:
    """零额外 token 的确定性摘要压缩：提炼早期问答要点，保留物品/数字/决策。"""
    if not messages:
        return ""
    lines: list[str] = []
    per_msg = max(60, min(120, max_chars // max(1, len(messages))))
    for msg in messages:
        role = "用户" if msg.get("role") == "user" else "助手"
        text = " ".join(_message_plain_text(msg).split())
        if not text:
            continue
        snippet = text if len(text) <= per_msg else (text[: per_msg - 1].rstrip() + "…")
        lines.append(f"- {role}：{snippet}")
    joined = "\n".join(lines)
    if len(joined) > max_chars:
        joined = joined[-max_chars:]
        nl = joined.find("\n")
        if 0 <= nl < 120:
            joined = joined[nl + 1 :]
    return joined.strip()


def _compact_stale_tool_messages(messages: list[dict[str, Any]], keep_tail_count: int = 4) -> int:
    """折叠同轮较早的冗长 tool 返回，避免多轮工具调用重复回传大段 JSON。"""
    cutoff = max(1, len(messages) - keep_tail_count)
    compacted = 0
    for idx in range(1, cutoff):
        msg = messages[idx]
        if msg.get("role") != "tool":
            continue
        content = str(msg.get("content") or "")
        if len(content) <= IN_TURN_TOOL_COMPACT_CHARS or '"_compacted": true' in content:
            continue
        preview = content[:360].rstrip()
        msg["content"] = json.dumps(
            {"_compacted": True, "original_chars": len(content), "preview": preview + "…"},
            ensure_ascii=False,
        )
        compacted += 1
    return compacted


def _truncate_tool_result(result: Any, max_chars: int = MAX_TOOL_RESULT_CHARS) -> str:
    """结构化截断工具返回为合法 JSON 字符串；优先调用 `services.ai_tools.truncate_tool_result`。"""
    from services import ai_tools

    external = getattr(ai_tools, "truncate_tool_result", None)
    if callable(external):
        try:
            res = external(result, max_chars=max_chars)
        except TypeError:
            res = external(result, max_chars)
        return res if isinstance(res, str) else json.dumps(res, ensure_ascii=False)

    raw = json.dumps(result, ensure_ascii=False)
    if len(raw) <= max_chars:
        return raw
    return json.dumps({"_truncated": True, "preview": raw[: max(0, max_chars - 60)]}, ensure_ascii=False)


def _has_chat_stream(client: Any) -> bool:
    """判断客户端是否显式提供 `chat_stream`（兼容未配置流式桩的 MagicMock）。"""
    cls_stream = getattr(type(client), "chat_stream", None)
    if callable(cls_stream):
        return True
    mock_children = getattr(client, "_mock_children", None)
    if isinstance(mock_children, dict):
        return "chat_stream" in mock_children
    return callable(getattr(client, "chat_stream", None))


class _ChatWorker(ManagedWorker):
    """在子线程里跑「模型 → 工具 → 模型」的循环，支持流式输出与协作式取消。"""

    finished_ok = Signal(dict)
    failed = Signal(str)
    cancelled = Signal(dict)
    #: 流式增量输出：(reasoning_delta, content_delta)
    stream_chunk = Signal(str, str)
    #: 进行中提示（"正在查 market.advice（第 3 个工具）…"）
    progress = Signal(str)
    #: 工具执行步骤实时回报（{name, status, duration_ms, summary}）
    tool_step = Signal(dict)

    def __init__(
        self,
        config: ai_settings.AiConfig,
        history: list[dict[str, Any]],
        parent: QObject | None = None,
        *,
        page_context: str = "",
        context_pills: list[dict[str, Any]] | None = None,
        cached_summary: str = "",
        cached_summary_sig: tuple[int, str] | None = None,
    ) -> None:
        super().__init__(parent)
        self._config = config
        self._history = history
        self._page_context = page_context
        self._context_pills = list(context_pills or [])
        self._cached_summary = str(cached_summary or "")
        self._cached_summary_sig = cached_summary_sig
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        """请求中止当前对话循环与流式读取。"""
        self._cancel_event.set()

    def _call_model(
        self,
        client: AiClient,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
    ) -> tuple[Any, bool]:
        """调用模型（优先流式 `chat_stream`，不可用时回退 `chat`）；返回 `(response, was_cancelled)`。"""
        if not _has_chat_stream(client):
            kwargs: dict[str, Any] = {}
            if tools is not None:
                kwargs["tools"] = tools
            return client.chat(messages, **kwargs), self._cancel_event.is_set()

        from services.ai_client import AiResponse, AiUsage

        stream_fn = client.chat_stream  # type: ignore[attr-defined]
        kwargs = {}
        if tools is not None:
            kwargs["tools"] = tools

        cb_content: list[str] = []
        cb_reasoning: list[str] = []

        def _on_delta(kind: str, piece: str) -> None:
            if not piece:
                return
            if kind == "reasoning":
                cb_reasoning.append(piece)
                self.stream_chunk.emit(piece, "")
            elif kind == "content":
                cb_content.append(piece)
                self.stream_chunk.emit("", piece)

        try:
            sig = inspect.signature(stream_fn)
            params = sig.parameters
            has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
            if "cancel_event" in params or has_var_kw:
                kwargs["cancel_event"] = self._cancel_event
            if "on_delta" in params or has_var_kw:
                kwargs["on_delta"] = _on_delta
        except (TypeError, ValueError):
            pass

        try:
            stream = stream_fn(messages, **kwargs)
        except AiClientError as exc:
            if self._cancel_event.is_set():
                partial = getattr(exc, "partial_response", None) or AiResponse(
                    content="".join(cb_content),
                    reasoning="".join(cb_reasoning),
                )
                return partial, True
            raise

        if not hasattr(stream, "__iter__"):
            return stream, self._cancel_event.is_set()

        acc_content: list[str] = []
        acc_reasoning: list[str] = []
        final_response: Any = None
        tool_calls: list[dict[str, Any]] = []
        usage = AiUsage()

        for chunk in stream:
            if self._cancel_event.is_set():
                partial = AiResponse(
                    content="".join(acc_content),
                    reasoning="".join(acc_reasoning),
                    tool_calls=tool_calls,
                    usage=usage,
                )
                return partial, True

            r_delta = ""
            c_delta = ""
            if isinstance(chunk, dict):
                ctype = chunk.get("type")
                if ctype == "done" and "response" in chunk:
                    final_response = chunk["response"]
                    break
                if ctype == "reasoning":
                    r_delta = str(chunk.get("delta") or chunk.get("reasoning") or "")
                elif ctype == "content":
                    c_delta = str(chunk.get("delta") or chunk.get("content") or "")
                else:
                    r_delta = str(chunk.get("reasoning_delta") or chunk.get("reasoning") or "")
                    c_delta = str(chunk.get("content_delta") or chunk.get("delta") or chunk.get("content") or "")
                if chunk.get("tool_calls"):
                    tool_calls = list(chunk["tool_calls"])
                if isinstance(chunk.get("usage"), AiUsage):
                    usage = chunk["usage"]
            else:
                if isinstance(chunk, AiResponse) and (
                    chunk.tool_calls
                    or chunk.finish_reason
                    or (not acc_content and not acc_reasoning and (chunk.content or chunk.reasoning))
                ):
                    if getattr(chunk, "done", True):
                        final_response = chunk
                        if chunk.reasoning and not acc_reasoning:
                            r_delta = chunk.reasoning
                        if chunk.content and not acc_content:
                            c_delta = chunk.content
                        if r_delta or c_delta:
                            self.stream_chunk.emit(r_delta, c_delta)
                        break
                r_delta = str(getattr(chunk, "reasoning_delta", None) or getattr(chunk, "reasoning", None) or "")
                c_delta = str(getattr(chunk, "content_delta", None) or getattr(chunk, "content", None) or "")
                if getattr(chunk, "tool_calls", None):
                    tool_calls = list(chunk.tool_calls)
                if isinstance(getattr(chunk, "usage", None), AiUsage):
                    usage = chunk.usage

            if r_delta:
                acc_reasoning.append(r_delta)
            if c_delta:
                acc_content.append(c_delta)
            if r_delta or c_delta:
                self.stream_chunk.emit(r_delta, c_delta)

        if self._cancel_event.is_set():
            partial = final_response or AiResponse(
                content="".join(acc_content),
                reasoning="".join(acc_reasoning),
                tool_calls=tool_calls,
                usage=usage,
            )
            return partial, True

        if final_response is not None:
            return final_response, False

        return (
            AiResponse(
                content="".join(acc_content),
                reasoning="".join(acc_reasoning),
                tool_calls=tool_calls,
                usage=usage,
            ),
            False,
        )

    def run(self) -> None:
        try:
            self._run_chat()
        finally:
            try:
                from services.database_manager import get_db

                get_db().close_thread_connections()
            except Exception:
                log.debug("关闭 AI 对话线程数据库连接失败", exc_info=True)

    def _run_chat(self) -> None:
        client = _get_ai_client_cls()(self._config)
        system_prompt = SYSTEM_PROMPT
        safe_context = _sanitize_text(self._page_context, MAX_PAGE_CONTEXT_CHARS, single_line=True)
        if safe_context:
            system_prompt += (
                "\n\n## 用户当前所在页面\n"
                f"{safe_context}\n"
                "优先结合这一页的数据回答；需要具体数字时照常用工具查，不要凭空猜。"
            )
        if self._context_pills:
            pill_lines = []
            for pill in self._context_pills[:8]:
                kind = _sanitize_text(str(pill.get("kind") or "entity"), 32, single_line=True)
                label = _sanitize_text(str(pill.get("label") or ""), 80, single_line=True)
                data_json = json.dumps(pill.get("data") or {}, ensure_ascii=False)[:240]
                pill_lines.append(f"- [{kind}] {label}: {data_json}")
            system_prompt += (
                "\n\n## 用户附加的实体上下文（@引用）\n"
                + "\n".join(pill_lines)
                + "\n请优先围绕上述实体调用工具查证并回答。"
            )

        ctx_win = effective_context_window(self._config)
        trigger_tokens = compact_trigger_tokens(ctx_win)
        eff_tool_max_chars = tool_result_max_chars(ctx_win)
        raw_tokens = sum(_estimate_message_tokens(m) for m in self._history)
        active_summary = self._cached_summary
        active_summary_sig = self._cached_summary_sig
        context_compacted = False
        history_for_model = self._history

        if len(self._history) > COMPACT_KEEP_RECENT_MESSAGES and raw_tokens > trigger_tokens:
            older = self._history[:-COMPACT_KEEP_RECENT_MESSAGES]
            recent = self._history[-COMPACT_KEEP_RECENT_MESSAGES:]
            sig = _history_signature(older)
            if active_summary and active_summary_sig == sig:
                context_compacted = True
            else:
                self.progress.emit("正在自动压缩早期上下文以节省 Token…")
                llm_summary = ""
                try:
                    # 仅当客户端具备真实文本回复能力且未被取消时尝试轻量增量摘要
                    compact_prompt = (
                        "请将以下早期对话压缩成不超过 8 条精简中文要点（总字数<=500字），"
                        "保留所有具体物品名、type_id、价格数字、机库/星域设定和已确认结论，去掉寒暄与重复过程。"
                    )
                    base_text = _extractive_compact_summary(older, max_chars=2400)
                    if active_summary and active_summary_sig and active_summary_sig[0] < len(older):
                        delta_older = older[active_summary_sig[0] :]
                        delta_text = _extractive_compact_summary(delta_older, max_chars=1600)
                        user_compact = f"已有摘要：\n{active_summary}\n\n新增早期对话：\n{delta_text}"
                    else:
                        user_compact = f"早期对话：\n{base_text}"
                    sum_resp = _stream_or_chat(
                        client,
                        [
                            {"role": "system", "content": compact_prompt},
                            {"role": "user", "content": user_compact},
                        ],
                        max_tokens=512,
                        cancel_event=self._cancel_event,
                        timeout=30.0,
                    )
                    cand = str(getattr(sum_resp, "content", "") or "").strip()
                    if cand and len(cand) >= 12 and not self._cancel_event.is_set():
                        llm_summary = cand[:COMPACT_SUMMARY_MAX_CHARS]
                except Exception:
                    log.debug("LLM 增量上下文压缩失败，退回本地摘要压缩", exc_info=True)
                active_summary = llm_summary or _extractive_compact_summary(older, max_chars=COMPACT_SUMMARY_MAX_CHARS)
                active_summary_sig = sig
                context_compacted = bool(active_summary)
            if active_summary:
                system_prompt += (
                    "\n\n## 早期对话摘要（已自动压缩，用于节省 Token）\n"
                    f"{active_summary}\n"
                    "若需精确最新数据仍请调用工具，无需重复询问已确认的背景。"
                )
            history_for_model = recent

        trimmed_history = _trim_history(history_for_model, ctx_win)
        messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}, *trimmed_history]
        used: list[str] = []
        call_counts: dict[tuple[str, str], int] = {}
        prompt_tokens = 0
        completion_tokens = 0
        cached_tokens = 0
        reasoning_tokens = 0
        proposal: dict[str, Any] | None = None
        reasoning_parts: list[str] = []
        last_partial_content = ""
        schemas = tool_schemas(include_mcp=True)

        def _emit_cancelled(partial_content: str = "", partial_reasoning: str = "") -> None:
            if partial_reasoning.strip():
                reasoning_parts.append(partial_reasoning)
            self.cancelled.emit(
                {
                    "content": partial_content or last_partial_content,
                    "used_tools": used,
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "cached_tokens": cached_tokens,
                    "reasoning_tokens": reasoning_tokens,
                    "proposal": proposal,
                    "reasoning": "\n\n".join(reasoning_parts),
                    "cancelled": True,
                }
            )

        try:
            for round_num in range(MAX_TOOL_ROUNDS):
                if self._cancel_event.is_set():
                    _emit_cancelled()
                    return
                if round_num >= 2:
                    cur_tokens = sum(_estimate_message_tokens(m) for m in messages)
                    if cur_tokens > int(history_token_budget(ctx_win) * 0.50):
                        _compact_stale_tool_messages(messages, keep_tail_count=4)
                response, was_cancelled = self._call_model(client, messages, tools=schemas)
                prompt_tokens += int(getattr(response.usage, "prompt_tokens", 0) or 0)
                completion_tokens += int(getattr(response.usage, "completion_tokens", 0) or 0)
                cached_tokens += int(getattr(response.usage, "cached_tokens", 0) or 0)
                reasoning_tokens += int(getattr(response.usage, "reasoning_tokens", 0) or 0)
                if response.content:
                    last_partial_content = response.content
                if was_cancelled or self._cancel_event.is_set():
                    _emit_cancelled(response.content or "", response.reasoning or "")
                    return
                if response.reasoning:
                    reasoning_parts.append(response.reasoning)
                if not response.tool_calls:
                    content = response.content.strip()
                    if not content and used and reasoning_parts and not self._cancel_event.is_set():
                        self.progress.emit("思考过程占满输出上限，正在收束正文…")
                        wrap_messages = list(messages)
                        wrap_messages.append(
                            {
                                "role": "user",
                                "content": (
                                    "你刚才在思考阶段耗尽了单次输出上限，未输出正文。"
                                    "请不再调用工具、尽量精简思考过程，直接基于上方工具结果给出简洁明了的最终结论。"
                                ),
                            }
                        )
                        wrap_resp, wrap_cancelled = self._call_model(client, wrap_messages, tools=None)
                        prompt_tokens += int(getattr(wrap_resp.usage, "prompt_tokens", 0) or 0)
                        completion_tokens += int(getattr(wrap_resp.usage, "completion_tokens", 0) or 0)
                        cached_tokens += int(getattr(wrap_resp.usage, "cached_tokens", 0) or 0)
                        reasoning_tokens += int(getattr(wrap_resp.usage, "reasoning_tokens", 0) or 0)
                        if wrap_resp.content:
                            last_partial_content = wrap_resp.content
                        if wrap_cancelled or self._cancel_event.is_set():
                            _emit_cancelled(wrap_resp.content or "", wrap_resp.reasoning or "")
                            return
                        if wrap_resp.reasoning:
                            reasoning_parts.append(wrap_resp.reasoning)
                        content = wrap_resp.content.strip()
                    if not content and used:
                        if reasoning_parts:
                            reasoning_chars = sum(len(part) for part in reasoning_parts)
                            content = (
                                f"（本轮调了 {len(used)} 个工具，思考过程已输出 {reasoning_chars} 字，"
                                f"占满了当前 max_tokens（{self._config.max_tokens}）上限，导致正文未输出。"
                                "建议在「设置 → AI 助手」中调大「最大输出 Token」（如 8192 或 16384），或换更具体的问题重试。）"
                            )
                        else:
                            content = (
                                f"（本轮调了 {len(used)} 个工具，但模型没有给出正文。"
                                "常见原因是单次输出预算被工具调用占满，或问题太宽。"
                                "可以换个更具体的问题，或把模型换成输出上限更大的。）"
                            )
                    self.finished_ok.emit(
                        {
                            "content": content,
                            "used_tools": used,
                            "prompt_tokens": prompt_tokens,
                            "completion_tokens": completion_tokens,
                            "cached_tokens": cached_tokens,
                            "reasoning_tokens": reasoning_tokens,
                            "proposal": proposal,
                            "reasoning": "\n\n".join(reasoning_parts),
                            "context_summary": active_summary,
                            "context_summary_sig": active_summary_sig,
                            "context_compacted": context_compacted,
                        }
                    )
                    return

                assistant_msg: dict[str, Any] = {
                    "role": "assistant",
                    "content": response.content or "",
                    "tool_calls": response.tool_calls,
                }
                # DeepSeek 等推理模型在多轮工具调用中要求回传 reasoning_content
                if response.reasoning:
                    assistant_msg["reasoning_content"] = response.reasoning
                messages.append(assistant_msg)

                force_converge = False
                for round_idx, tool_call in enumerate(response.tool_calls):
                    if self._cancel_event.is_set():
                        _emit_cancelled()
                        return
                    name, args = _parse_tool_call(tool_call)
                    call_id = str((tool_call or {}).get("id") or "")
                    if round_idx >= MAX_ROUND_TOOL_CALLS:
                        result: dict[str, Any] = {
                            "ok": False,
                            "error": f"单轮工具调用超过上限（{MAX_ROUND_TOOL_CALLS} 个），已跳过",
                        }
                    elif len(used) >= MAX_TOTAL_TOOL_CALLS:
                        result = {
                            "ok": False,
                            "error": f"单次对话工具调用已达上限（{MAX_TOTAL_TOOL_CALLS} 个），请直接总结回答",
                        }
                        force_converge = True
                    else:
                        canonical_args = json.dumps(args, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
                        call_key = (name, canonical_args)
                        call_counts[call_key] = call_counts.get(call_key, 0) + 1
                        if call_counts[call_key] >= MAX_REPEAT_TOOL_CALLS:
                            result = {
                                "ok": False,
                                "error": f"工具 {name} 相同参数重复调用已熔断，请直接使用已有结果回答",
                            }
                            force_converge = True
                        else:
                            used.append(name)
                            self.progress.emit(f"正在查 {name}（第 {len(used)} 个工具）…")
                            self.tool_step.emit({"name": name, "status": "running", "duration_ms": 0, "summary": ""})
                            t0 = time.monotonic()
                            result = _call_tool_compat(name, args)
                            elapsed_ms = int((time.monotonic() - t0) * 1000)
                            ok_flag = bool(isinstance(result, dict) and result.get("ok"))
                            meta_rows = (result.get("meta") or {}).get("rows") if isinstance(result, dict) else None
                            summary = f"{meta_rows} 条" if meta_rows is not None else ("完成" if ok_flag else "失败")
                            self.tool_step.emit(
                                {
                                    "name": name,
                                    "status": "ok" if ok_flag else "error",
                                    "duration_ms": elapsed_ms,
                                    "summary": summary,
                                }
                            )
                            if name in (
                                "analytics.startable",
                                "plan.propose_build",
                                "purchase.propose",
                                "watchlist.propose",
                            ) and isinstance(result, dict):
                                data = result.get("data")
                                if isinstance(data, dict) and data.get("kind") in ("build", "purchase", "watchlist"):
                                    proposal = data
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call_id,
                            "content": _truncate_tool_result(result, eff_tool_max_chars),
                        }
                    )
                if force_converge:
                    if self._cancel_event.is_set():
                        _emit_cancelled()
                        return
                    final, was_cancelled = self._call_model(client, messages)
                    prompt_tokens += int(getattr(final.usage, "prompt_tokens", 0) or 0)
                    completion_tokens += int(getattr(final.usage, "completion_tokens", 0) or 0)
                    cached_tokens += int(getattr(final.usage, "cached_tokens", 0) or 0)
                    reasoning_tokens += int(getattr(final.usage, "reasoning_tokens", 0) or 0)
                    if was_cancelled or self._cancel_event.is_set():
                        _emit_cancelled(final.content or "", final.reasoning or "")
                        return
                    if final.reasoning:
                        reasoning_parts.append(final.reasoning)
                    content = final.content.strip() or (
                        f"（已触发工具调用收敛保护，共执行 {len(used)} 次查询，请结合已有信息继续。）"
                    )
                    self.finished_ok.emit(
                        {
                            "content": content,
                            "used_tools": used,
                            "prompt_tokens": prompt_tokens,
                            "completion_tokens": completion_tokens,
                            "cached_tokens": cached_tokens,
                            "reasoning_tokens": reasoning_tokens,
                            "proposal": proposal,
                            "reasoning": "\n\n".join(reasoning_parts),
                            "context_summary": active_summary,
                            "context_summary_sig": active_summary_sig,
                            "context_compacted": context_compacted,
                        }
                    )
                    return
            self.failed.emit(f"工具调用超过 {MAX_TOOL_ROUNDS} 轮，已中断")
        except AiClientError as exc:
            if self._cancel_event.is_set():
                _emit_cancelled()
                return
            self.failed.emit(str(exc))
        except Exception as exc:
            if self._cancel_event.is_set():
                _emit_cancelled()
                return
            log.exception("AI 对话线程异常")
            self.failed.emit(f"内部错误（{type(exc).__name__}）")
        finally:
            try:
                from services.database_manager import get_db

                get_db().close_thread_connections()
            except Exception:
                log.debug("AI worker cleanup failed", exc_info=True)


def _parse_tool_call(tool_call: Any) -> tuple[str, dict[str, Any]]:
    """容错解析 `tool_calls[i]`：字段缺失时回空，不让一条脏数据打断整轮。"""
    if not isinstance(tool_call, dict):
        return "", {}
    function = tool_call.get("function") or {}
    name = str(function.get("name") or "")
    raw_args = function.get("arguments")
    if isinstance(raw_args, dict):
        return name, dict(raw_args)
    try:
        parsed = json.loads(raw_args) if raw_args else {}
    except (TypeError, ValueError):
        log.warning("工具参数不是合法 JSON：%s", raw_args)
        return name, {}
    return name, dict(parsed) if isinstance(parsed, dict) else {}


def _build_appraisal_data(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """根据库存行计算盘点摘要与分类占比列表，无副作用。"""
    from domain.ai_metrics import AppraisalRow

    result = appraise(
        [
            AppraisalRow(
                type_id=int(row["type_id"]),
                name=str(row.get("name") or ""),
                quantity=int(row.get("quantity") or 0),
                unit_price=row.get("unit_price"),
                reliable=row.get("reliable"),
                category=str(row.get("category") or "其他"),
                cost_price=row.get("cost_price"),
                day_volume=row.get("day_volume"),
                sell_volume=row.get("sell_volume"),
            )
            for row in rows
        ]
    )
    summary = [{**item, "value": str(item.get("value") or "")} for item in result.summary_pairs()]
    by_category = [
        {
            "category": share.category,
            "count": share.count,
            "total": share.total,
            "share": round(share.share, 4),
        }
        for share in result.by_category
    ]
    return summary, by_category


def _build_startable_data(hangar_id: int) -> list[dict[str, Any]]:
    """根据机库库存反查可开工配方列表，在当前线程使用独立只读 DB 连接。"""
    from services.bom_expander import reverse_lookup

    stock = inventory_manager.get_hangar_stock(hangar_id)
    rows = reverse_lookup(stock, limit=30)
    return [
        {
            "product_type_id": int(row["product_type_id"]),
            "name": str(row["product_name"]),
            "runs": int(row["runs"]),
            "missing_count": len(row["missing"]),
            "material_count": int(row["material_count"]),
        }
        for row in rows
    ]


def _build_blueprint_data(hangar_id: int) -> dict[str, Any]:
    """统计机库蓝图总数、BPO/BPC 与未使用数量，在当前线程使用独立只读 DB 连接。"""
    from services import plan_service

    rows = inventory_manager.get_blueprints(hangar_id)
    used = {int(row.get("blueprint_type_id") or 0) for row in plan_service.load_plans_for_wizard()}
    bpo = sum(1 for row in rows if row.get("is_bpo"))
    return {
        "total": len(rows),
        "bpo": bpo,
        "bpc": len(rows) - bpo,
        "unused": sum(1 for row in rows if int(row.get("blueprint_type_id") or 0) not in used),
    }


def _build_investment_data(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """根据库存行计算前 10 高价值物料的投资评分，在副本上排序且无副作用。"""
    from domain.ai_metrics import competitiveness, score_investment

    sorted_rows = sorted(rows, key=lambda row: -((row.get("unit_price") or 0.0) * int(row.get("quantity") or 0)))
    out: list[dict[str, Any]] = []
    for row in sorted_rows[:10]:
        price = row.get("unit_price")
        cost = row.get("cost_price")
        margin = ((float(price) - float(cost)) / float(cost)) if (price and cost) else None
        score = score_investment(
            margin_pct=margin, day_volume=row.get("day_volume"), order_volume=row.get("sell_volume")
        )
        out.append(
            {
                "type_id": int(row["type_id"]),
                "name": str(row.get("name") or ""),
                "verdict": score.verdict,
                "label": score.label,
                "reason": "；".join(score.reasons[:1]),
                "margin": round(margin, 4) if margin is not None else None,
                "order_ratio": competitiveness(row.get("sell_volume"), row.get("day_volume")),
            }
        )
    return out


def _compute_panel_snapshot(hangar_id: int) -> dict[str, Any]:
    """在工作线程使用独立只读 DB 连接计算四个面板数据。"""
    rows = inventory_manager.get_inventory_rows(hangar_id)
    appraisal_summary, appraisal_rows = _build_appraisal_data(rows)
    return {
        "appraisal_summary": appraisal_summary,
        "appraisal_rows": appraisal_rows,
        "startable_rows": _build_startable_data(hangar_id),
        "blueprint_summary": _build_blueprint_data(hangar_id),
        "investment_rows": _build_investment_data(rows),
    }


class _RefreshTask(QRunnable):
    """在 QThreadPool 工作线程执行面板只读计算并通过信号回主线程。"""

    def __init__(self, bridge: AiBridge, seq: int, hangar_id: int) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self._bridge_ref = weakref.ref(bridge)
        self._seq = seq
        self._hangar_id = hangar_id

    def run(self) -> None:
        try:
            mod = sys.modules.get("ui_qml.bridge.ai_bridge")
            fn = getattr(mod, "_compute_panel_snapshot", None) if mod is not None else None
            payload = (fn or _compute_panel_snapshot)(self._hangar_id)
        except Exception as exc:
            log.exception("AI 面板后台刷新失败")
            bridge = self._bridge_ref()
            if bridge is not None:
                bridge._refreshFailed.emit(self._seq, f"刷新失败（{type(exc).__name__}），看日志")
            return
        finally:
            try:
                from core.container import get_container

                get_container().db.close_thread_connections()
            except Exception:
                log.debug("关闭刷新线程数据库连接失败", exc_info=True)
        bridge = self._bridge_ref()
        if bridge is not None:
            bridge._refreshSucceeded.emit(self._seq, payload)


def _record_response_usage(
    config: Any,
    prompt_tokens: int,
    completion_tokens: int,
    cached_tokens: int = 0,
    reasoning_tokens: int = 0,
) -> None:
    """把子线程 LLM 调用产生的 token 用量写入 ai_chat_store（best-effort）。"""
    pt = max(0, int(prompt_tokens or 0))
    ct = max(0, int(completion_tokens or 0))
    cached = max(0, int(cached_tokens or 0))
    rtok = max(0, int(reasoning_tokens or 0))
    if pt <= 0 and ct <= 0:
        return
    try:
        price_in = float(getattr(config, "price_in", 0.0) or 0.0)
        price_out = float(getattr(config, "price_out", 0.0) or 0.0)
        ai_chat_store.record_usage(
            prompt_tokens=pt,
            completion_tokens=ct,
            cost_cny=(pt / 1e6) * price_in + (ct / 1e6) * price_out,
            cached_tokens=cached,
            reasoning_tokens=rtok,
        )
    except Exception:
        log.debug("记录 AI 研判/追问 token 用量失败", exc_info=True)


_NON_CHAT_MAX_TOKENS_CAP = 8192
_NON_CHAT_REASONING_MAX_TOKENS_CAP = 16384


def _non_chat_max_tokens(config: Any) -> int:
    """非主对话场景输出上限：推理/思考模型给足 16384 预算，避免思考过程吃光配额截断 JSON。"""
    from services.ai_client import is_reasoning_model
    from services.ai_providers import infer_model_capabilities

    model_name = str(getattr(config, "model", "") or "")
    provider_id = str(getattr(config, "provider", "") or "")
    is_thinking = is_reasoning_model(model_name) or infer_model_capabilities(provider_id, model_name).supports_reasoning
    cap = _NON_CHAT_REASONING_MAX_TOKENS_CAP if is_thinking else _NON_CHAT_MAX_TOKENS_CAP
    raw = int(getattr(config, "max_tokens", 0) or cap)
    if is_thinking:
        return max(min(raw, cap), 8192) if raw > 0 else cap
    return min(raw, cap) if raw > 0 else cap


def _stream_or_chat(
    client: Any,
    messages: list[dict[str, Any]],
    *,
    max_tokens: int,
    cancel_event: threading.Event | None = None,
    tools: list[dict[str, Any]] | None = None,
    response_format: dict[str, Any] | None = None,
    timeout: float = 180.0,
) -> Any:
    """非主对话场景优先走流式 `chat_stream`（避免网关长响应超时），不支持时回退 `chat`。"""
    from services.ai_client import AiResponse, AiUsage

    if _has_chat_stream(client):
        stream_fn = client.chat_stream
        kwargs: dict[str, Any] = {}
        if tools is not None:
            kwargs["tools"] = tools
        try:
            params = inspect.signature(stream_fn).parameters
            has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
            if "max_tokens" in params or has_var_kw:
                kwargs["max_tokens"] = max_tokens
            if cancel_event is not None and ("cancel_event" in params or has_var_kw):
                kwargs["cancel_event"] = cancel_event
            if "timeout" in params or has_var_kw:
                kwargs["timeout"] = timeout
            if response_format is not None and ("response_format" in params or has_var_kw):
                kwargs["response_format"] = response_format
        except (TypeError, ValueError):
            pass

        stream = stream_fn(messages, **kwargs)
        if not hasattr(stream, "__iter__"):
            return stream

        acc_content: list[str] = []
        acc_reasoning: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        usage = AiUsage()
        final_response: Any = None
        for chunk in stream:
            if cancel_event is not None and cancel_event.is_set():
                return AiResponse(
                    content="".join(acc_content),
                    reasoning="".join(acc_reasoning),
                    tool_calls=tool_calls,
                    usage=usage,
                )
            if isinstance(chunk, dict):
                if chunk.get("type") == "done" and "response" in chunk:
                    final_response = chunk["response"]
                    break
                c_type = chunk.get("type")
                r_delta = str(chunk.get("reasoning_delta") or chunk.get("reasoning") or "")
                c_delta = str(
                    chunk.get("content_delta")
                    or (chunk.get("delta") if c_type in (None, "", "content", "delta") else "")
                    or chunk.get("content")
                    or ""
                )
                if r_delta:
                    acc_reasoning.append(r_delta)
                if c_delta:
                    acc_content.append(c_delta)
                if chunk.get("tool_calls"):
                    tool_calls = list(chunk["tool_calls"])
                elif isinstance(chunk.get("tool_call"), dict):
                    tool_calls.append(chunk["tool_call"])
                raw_usage = chunk.get("usage")
                if isinstance(raw_usage, AiUsage):
                    usage = raw_usage
                elif isinstance(raw_usage, dict):
                    usage = AiUsage(
                        prompt_tokens=int(raw_usage.get("prompt_tokens") or 0),
                        completion_tokens=int(raw_usage.get("completion_tokens") or 0),
                        cached_tokens=int(raw_usage.get("cached_tokens") or 0),
                        reasoning_tokens=int(raw_usage.get("reasoning_tokens") or 0),
                    )
            else:
                if isinstance(chunk, AiResponse) and (
                    chunk.tool_calls
                    or chunk.finish_reason
                    or (not acc_content and not acc_reasoning and (chunk.content or chunk.reasoning))
                ):
                    if getattr(chunk, "done", True):
                        final_response = chunk
                        break
                r_delta = str(getattr(chunk, "reasoning_delta", None) or getattr(chunk, "reasoning", None) or "")
                c_delta = str(getattr(chunk, "content_delta", None) or getattr(chunk, "content", None) or "")
                if r_delta:
                    acc_reasoning.append(r_delta)
                if c_delta:
                    acc_content.append(c_delta)
                if getattr(chunk, "tool_calls", None):
                    tool_calls = list(chunk.tool_calls)
                if isinstance(getattr(chunk, "usage", None), AiUsage):
                    usage = chunk.usage
        if final_response is not None:
            return final_response
        return AiResponse(
            content="".join(acc_content),
            reasoning="".join(acc_reasoning),
            tool_calls=tool_calls,
            usage=usage,
        )

    chat_fn = client.chat
    chat_kwargs: dict[str, Any] = {}
    if tools is not None:
        chat_kwargs["tools"] = tools
    try:
        params = inspect.signature(chat_fn).parameters
        has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
        if "timeout" in params or has_var_kw:
            chat_kwargs["timeout"] = timeout
        if "max_tokens" in params or has_var_kw:
            chat_kwargs["max_tokens"] = max_tokens
        if response_format is not None and ("response_format" in params or has_var_kw):
            chat_kwargs["response_format"] = response_format
    except (TypeError, ValueError):
        log.debug("检查 _stream_or_chat 签名失败", exc_info=True)
    return chat_fn(messages, **chat_kwargs)


class _AiBriefWorker(ManagedWorker):
    """后台生成 AI 市场简报 / 投资研判（有 LLM 密钥走流式 JSON 调用，否则退回本地规则研判）。"""

    finished_ok = Signal(dict)
    progress_stage = Signal(str)
    cancelled = Signal()

    def __init__(
        self,
        scope: str,
        parent: QObject | None = None,
        *,
        profile: dict[str, str] | None = None,
        prev_cards: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(parent)
        self._scope = str(scope or "all")
        self._profile = dict(profile or {})
        self._prev_cards = list(prev_cards) if isinstance(prev_cards, list) else []
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        """请求协作取消当前 AI 研判任务。"""
        self._cancel_event.set()

    def run(self) -> None:
        try:
            self._run_impl()
        finally:
            try:
                from services.database_manager import get_db

                get_db().close_thread_connections()
            except Exception:
                log.debug("关闭 AI 线程数据库连接失败", exc_info=True)

    def _run_impl(self) -> None:
        self.progress_stage.emit("正在采集市场快照…")
        snap = _collect_market_brief_snapshot(self._scope)
        if self._cancel_event.is_set():
            self.cancelled.emit()
            return

        updated_at = time.strftime("%Y-%m-%d %H:%M", time.localtime())
        mode_label = "本地数据研判（未配置 AI 密钥）"
        err_msg = ""
        summary: list[str] = []
        cards: list[dict[str, Any]] = []
        usage_pt = 0
        usage_ct = 0
        usage_cached = 0
        usage_reasoning = 0
        try:
            config = ai_settings.load_ai_config()
            if _is_ai_brief_ready(config):
                self.progress_stage.emit("正在调用 AI 研判…")
                client = _get_ai_client_cls()(config)
                profile_line = _format_profile_for_prompt(self._profile) if self._profile else ""
                sys_prompt = build_system_prompt("brief", profile_line)
                user_msg = f"研判范围：{self._scope}\n本地市场快照：\n{json.dumps(snap, ensure_ascii=False)}"
                eff_max_tokens = _non_chat_max_tokens(config)
                eff_timeout = max(180.0, float(getattr(config, "timeout", 60.0) or 60.0))
                proto = str(getattr(config, "effective_protocol", "openai_chat") or "openai_chat")
                rf = {"type": "json_object"} if proto == "openai_chat" else None
                resp = _stream_or_chat(
                    client,
                    [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_msg}],
                    max_tokens=eff_max_tokens,
                    cancel_event=self._cancel_event,
                    response_format=rf,
                    timeout=eff_timeout,
                )
                usage = getattr(resp, "usage", None)
                if usage is not None:
                    usage_pt = int(getattr(usage, "prompt_tokens", 0) or 0)
                    usage_ct = int(getattr(usage, "completion_tokens", 0) or 0)
                    usage_cached = int(getattr(usage, "cached_tokens", 0) or 0)
                    usage_reasoning = int(getattr(usage, "reasoning_tokens", 0) or 0)
                    _record_response_usage(config, usage_pt, usage_ct, usage_cached, usage_reasoning)
                if self._cancel_event.is_set():
                    self.cancelled.emit()
                    return
                content = str(getattr(resp, "content", "") or "")
                reasoning_txt = str(getattr(resp, "reasoning", "") or "")
                finish_reason = str(getattr(resp, "finish_reason", "") or "")
                parsed = _parse_llm_brief_json(content, snapshot=snap, prev_cards=self._prev_cards)
                if parsed is None and reasoning_txt:
                    parsed = _parse_llm_brief_json(reasoning_txt, snapshot=snap, prev_cards=self._prev_cards)
                if parsed is not None:
                    summary, cards = parsed
                    label = str(getattr(config, "model", "") or getattr(config, "provider", "") or "").strip()
                    mode_label = f"AI 深度研判（{label}）" if label else "AI 深度研判"
                else:
                    log.warning(
                        "AI 研判降级：finish_reason=%s content_len=%d reasoning_len=%d max_tokens=%d",
                        finish_reason,
                        len(content),
                        len(reasoning_txt),
                        eff_max_tokens,
                    )
                    if not content.strip() and reasoning_txt and finish_reason == "length":
                        err_msg = (
                            f"模型思考过程耗尽输出上限（{eff_max_tokens} tokens）未输出 JSON，已自动切换为本地数据研判"
                        )
                    else:
                        err_msg = "AI 返回格式非标准 JSON，已自动切换为本地数据研判"
                    summary, cards = _build_fallback_market_brief(snap, prev_cards=self._prev_cards)
            else:
                summary, cards = _build_fallback_market_brief(snap, prev_cards=self._prev_cards)
        except Exception as exc:
            if self._cancel_event.is_set():
                self.cancelled.emit()
                return
            log.warning("AI 投资研判调用失败，退回本地数据研判: %s", exc)
            err_msg = f"AI 调用失败（{type(exc).__name__}），已切换为本地数据研判"
            summary, cards = _build_fallback_market_brief(snap, prev_cards=self._prev_cards)

        if self._cancel_event.is_set():
            self.cancelled.emit()
            return

        self.progress_stage.emit("正在校验标的与归档…")
        entry = {
            "scope": self._scope,
            "updated_at": updated_at,
            "summary": summary,
            "cards": cards,
            "mode_label": mode_label,
            "error": err_msg,
        }
        _save_persisted_ai_brief(self._scope, entry)
        _record_ai_brief_history(self._scope, cards)
        history = _load_ai_brief_history()
        history_stats = _compute_ai_brief_history_stats(history)
        if self._cancel_event.is_set():
            self.cancelled.emit()
            return

        self.finished_ok.emit(
            {
                **entry,
                "history": history,
                "history_stats": history_stats,
                "prompt_tokens": usage_pt,
                "completion_tokens": usage_ct,
            }
        )


_IN_TAB_QA_MAX_ROUNDS = 3
_IN_TAB_QA_BLOCKED_TOOL_SUBSTRINGS = (
    "propose",
    "create",
    "delete",
    "remove",
    "update",
    "insert",
    "add_",
    "write",
    "apply",
    "undo",
)


def _readonly_tool_schemas() -> list[dict[str, Any]]:
    """返回严格只读的 AI 工具 schema（剔除所有提案与写操作工具）。"""
    out: list[dict[str, Any]] = []
    for schema in list(tool_schemas(include_mcp=False) or []):
        if not isinstance(schema, dict):
            continue
        fn = schema.get("function") or {}
        name = str(fn.get("name") or "").strip().lower()
        if not name:
            continue
        if any(tok in name for tok in _IN_TAB_QA_BLOCKED_TOOL_SUBSTRINGS):
            continue
        out.append(schema)
    return out


class _AiInTabQaWorker(ManagedWorker):
    """在「AI 投资建议」标签页内直接回答策略追问（支持只读工具查证、耗时统计与取消）。"""

    finished_ok = Signal(dict)
    cancelled = Signal()

    def __init__(
        self,
        question: str,
        scope: str,
        parent: QObject | None = None,
        *,
        profile: dict[str, str] | None = None,
    ) -> None:
        super().__init__(parent)
        self._question = str(question or "").strip()
        self._scope = str(scope or "market").strip() or "market"
        self._profile = dict(profile or {})
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        """请求取消当前页内追问。"""
        self._cancel_event.set()

    def run(self) -> None:
        try:
            self._run_impl()
        finally:
            try:
                from services.database_manager import get_db

                get_db().close_thread_connections()
            except Exception:
                log.debug("关闭 AI 线程数据库连接失败", exc_info=True)

    def _run_impl(self) -> None:
        t0 = time.monotonic()
        snap = _collect_market_brief_snapshot(self._scope)
        created_at = time.strftime("%H:%M", time.localtime())
        answer = ""
        mode = "本地数据推演"
        used_tools: list[str] = []
        usage_pt = 0
        usage_ct = 0
        usage_cached = 0
        usage_reasoning = 0
        if self._cancel_event.is_set():
            self.cancelled.emit()
            return
        try:
            config = ai_settings.load_ai_config()
            if _is_ai_brief_ready(config):
                client = _get_ai_client_cls()(config)
                eff_max_tokens = _non_chat_max_tokens(config)
                eff_timeout = max(180.0, float(getattr(config, "timeout", 60.0) or 60.0))
                profile_line = _format_profile_for_prompt(self._profile) if self._profile else ""
                sys_prompt = build_system_prompt("qa", profile_line)
                user_msg = (
                    f"分析范围：{self._scope}\n"
                    f"用户问题：{self._question}\n"
                    f"本地市场快照 JSON：\n{json.dumps(snap, ensure_ascii=False)}"
                )
                messages: list[dict[str, Any]] = [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": user_msg},
                ]
                ro_schemas = _readonly_tool_schemas()
                ro_names = {str((s.get("function") or {}).get("name") or "") for s in ro_schemas}
                tools_supported = bool(ro_schemas)

                def _acc_usage(r: Any) -> None:
                    nonlocal usage_pt, usage_ct, usage_cached, usage_reasoning
                    u = getattr(r, "usage", None)
                    if u is not None:
                        usage_pt += int(getattr(u, "prompt_tokens", 0) or 0)
                        usage_ct += int(getattr(u, "completion_tokens", 0) or 0)
                        usage_cached += int(getattr(u, "cached_tokens", 0) or 0)
                        usage_reasoning += int(getattr(u, "reasoning_tokens", 0) or 0)

                for _round in range(_IN_TAB_QA_MAX_ROUNDS):
                    if self._cancel_event.is_set():
                        self.cancelled.emit()
                        return
                    if tools_supported:
                        try:
                            resp = _stream_or_chat(
                                client,
                                messages,
                                max_tokens=eff_max_tokens,
                                cancel_event=self._cancel_event,
                                tools=ro_schemas,
                                timeout=eff_timeout,
                            )
                        except (TypeError, AiClientError):
                            # 模型或网关不支持 tool calling 时平滑降级为纯文本问答
                            tools_supported = False
                            resp = _stream_or_chat(
                                client,
                                messages,
                                max_tokens=eff_max_tokens,
                                cancel_event=self._cancel_event,
                                timeout=eff_timeout,
                            )
                    else:
                        resp = _stream_or_chat(
                            client,
                            messages,
                            max_tokens=eff_max_tokens,
                            cancel_event=self._cancel_event,
                            timeout=eff_timeout,
                        )
                    _acc_usage(resp)
                    if self._cancel_event.is_set():
                        self.cancelled.emit()
                        return
                    tcalls = list(getattr(resp, "tool_calls", None) or [])
                    if not tcalls or not tools_supported:
                        answer = str(getattr(resp, "content", "") or "").strip()
                        break
                    tcalls_exec = tcalls[:MAX_ROUND_TOOL_CALLS]
                    assistant_msg: dict[str, Any] = {
                        "role": "assistant",
                        "content": str(getattr(resp, "content", "") or ""),
                        "tool_calls": tcalls_exec,
                    }
                    reasoning = str(getattr(resp, "reasoning", "") or "")
                    if reasoning:
                        assistant_msg["reasoning_content"] = reasoning
                    messages.append(assistant_msg)
                    for tc in tcalls_exec:
                        if self._cancel_event.is_set():
                            self.cancelled.emit()
                            return
                        name, args = _parse_tool_call(tc)
                        call_id = str((tc or {}).get("id") or "")
                        if name not in ro_names or any(
                            tok in name.lower() for tok in _IN_TAB_QA_BLOCKED_TOOL_SUBSTRINGS
                        ):
                            result: dict[str, Any] = {
                                "ok": False,
                                "error": f"页内追问仅允许只读工具，已拦截 {name}",
                            }
                        else:
                            used_tools.append(name)
                            result = call_tool(name, args)
                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": call_id,
                                "content": _truncate_tool_result(result, MAX_TOOL_RESULT_CHARS),
                            }
                        )
                else:
                    if not self._cancel_event.is_set():
                        final_resp = _stream_or_chat(
                            client,
                            messages,
                            max_tokens=eff_max_tokens,
                            cancel_event=self._cancel_event,
                            timeout=eff_timeout,
                        )
                        _acc_usage(final_resp)
                        answer = str(getattr(final_resp, "content", "") or "").strip()
                _record_response_usage(config, usage_pt, usage_ct, usage_cached, usage_reasoning)
                label = str(getattr(config, "model", "") or getattr(config, "provider", "") or "").strip()
                mode = f"AI 深度分析（{label}）" if label else "AI 深度分析"
            if not answer:
                fb_summary, fb_cards = _build_fallback_market_brief(snap)
                lines = [f"【{mode}】针对「{self._question}」的本地快照要点："]
                for s in fb_summary[:4]:
                    lines.append(f"• {s}")
                for c in fb_cards[:3]:
                    lines.append(f"• [{c.get('category', '线索')}] {c.get('title', '')}：{c.get('reason', '')}")
                answer = "\n".join(lines)
        except Exception as exc:
            if self._cancel_event.is_set():
                self.cancelled.emit()
                return
            log.warning("页内 AI 策略追问失败: %s", exc)
            answer = f"调用 AI 分析失败（{type(exc).__name__}: {exc}），请稍后重试或检查系统设置中的 AI 配置。"

        if self._cancel_event.is_set():
            self.cancelled.emit()
            return
        elapsed_ms = int((time.monotonic() - t0) * 1000)
        self.finished_ok.emit(
            {
                "question": self._question,
                "answer": answer,
                "scope": self._scope,
                "time": created_at,
                "mode": mode,
                "elapsed_ms": elapsed_ms,
                "used_tools": used_tools,
                "prompt_tokens": usage_pt,
                "completion_tokens": usage_ct,
            }
        )
