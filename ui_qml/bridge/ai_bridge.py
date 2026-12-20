"""AI 桥：QML 与 AI 服务层之间的唯一通道，在 shell_window.py 注册为全局 context property `ai`。

四个页面共用同一实例，以共享「当前机库」上下文。
LLM 调用在子线程（`_ChatWorker`）跑函数调用循环，结果用信号回主线程更新属性。
本桥只在用户显式点击「应用提案」时写库（生产计划或关注列表），并支持一键撤销。
"""

from __future__ import annotations

import hashlib
import inspect
import json
import re
import threading
import time
import weakref
from typing import Any

from PySide6.QtCore import Property, QObject, QRunnable, QThread, QThreadPool, QTimer, Signal, Slot

from core.logger import log
from domain.ai_metrics import appraise
from services import ai_chat_store, ai_settings, inventory_manager
from services.ai_client import AiClient, AiClientError
from services.ai_tools import SYSTEM_PROMPT, tool_schemas
from services.ai_tools import call as call_tool
from services.event_bus import (
    EVENT_HANGAR_CONFIG_CHANGED,
    EVENT_INVENTORY_CHANGED,
    EVENT_PLANS_CHANGED,
    EVENT_PRICES_UPDATED,
    EVENT_WATCHLIST_CHANGED,
    get_event_bus,
)
from ui_qml.constants import NAV_TREE
from ui_qml.models.chat_message_model import ChatMessageModel

__all__ = ["AiBridge"]

MAX_TOOL_ROUNDS = 16
MAX_TOTAL_TOOL_CALLS = 24
MAX_ROUND_TOOL_CALLS = 8
MAX_REPEAT_TOOL_CALLS = 2
MAX_TOOL_RESULT_CHARS = 8000
MAX_USER_INPUT_CHARS = 4000
MAX_PAGE_CONTEXT_CHARS = 240
DEFAULT_HISTORY_TOKEN_BUDGET = 24000
MAX_HISTORY_TOKEN_BUDGET = 24000
HISTORY_CONTEXT_RATIO = 0.65
STREAM_COALESCE_MS = 16

_PAGE_CONTEXT_WHITELIST: dict[str, str] = {key: label for key, label, _icon, _color in NAV_TREE}
_AI_PANEL_PAGE_KEYS: frozenset[str] = frozenset({"storage", "industry", "watchlist"})
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SINGLE_LINE_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")

_QUICK_PROMPTS_BY_PAGE: dict[str, list[str]] = {
    "storage": ["当前机库总价值多少？", "哪些物料值得保留或出售？", "当前库存能造什么？"],
    "industry": ["检查所有计划的开工就绪状态", "汇总当前计划的待采购清单", "当前机库能造什么？"],
    "watchlist": [
        "现在哪条热门船产业链毛利剪刀差在扩大？",
        "当前脑浆利差和主流 LP 汇率怎么样？",
        "我待开工产线里哪些原料近期涨太猛？",
    ],
    "market": [
        "现在哪条热门船产业链毛利剪刀差在扩大？",
        "当前脑浆利差和主流 LP 汇率怎么样？",
        "我待开工产线里哪些原料近期涨太猛？",
    ],
    "refining": ["帮我对比常见矿石直卖和化矿的收益", "当前机库有哪些适合化矿的物料？", "当前机库总价值多少？"],
    "contracts": ["查看吉他近期公开交换合同", "检查快递合同有没有高收益路线", "对比当前挂单与市场行情"],
    "research": ["哪些蓝图还没投入生产？", "分析我的 BPO/BPC 分布和 ME 情况", "当前角色产线槽位占用情况"],
    "query": ["分析当前活跃挂单状态", "当前角色产线槽位还剩多少？", "盘点当前机库资产"],
}
_DEFAULT_QUICK_PROMPTS: list[str] = [
    "当前机库能造什么？",
    "盘点当前机库资产",
    "检查生产计划开工状态",
]

#: 证据标签（工具名）→ 点击后跳转的页面 key
_TOOL_PAGE_MAP: dict[str, str] = {
    "inventory.": "storage",
    "blueprint.": "industry",
    "bom.": "industry",
    "plan.": "industry",
    "procurement.": "industry",
    "purchase.": "industry",
    "research.": "research",
    "refining.": "refining",
    "contract.": "contracts",
    "watchlist.": "watchlist",
    "orders.": "query",
    "character.": "industry",
    "market.": "watchlist",
    "trade.": "market",
    "analytics.appraise": "storage",
    "analytics.investment": "storage",
    "analytics.startable": "industry",
    "analytics.blueprints": "industry",
}


def _route_for_tool(tool_name: str) -> str:
    name = str(tool_name or "").strip()
    if name in _TOOL_PAGE_MAP:
        return _TOOL_PAGE_MAP[name]
    for prefix, page in _TOOL_PAGE_MAP.items():
        if prefix.endswith(".") and name.startswith(prefix):
            return page
    return ""


def _sanitize_text(text: str, max_len: int, *, single_line: bool = False) -> str:
    """清洗控制字符并按长度截断不可信自由文本。"""
    pattern = _SINGLE_LINE_CONTROL_RE if single_line else _CONTROL_CHARS_RE
    cleaned = pattern.sub("", text or "").strip()
    if len(cleaned) > max_len:
        return cleaned[:max_len]
    return cleaned


def _restore_history_messages() -> list[dict[str, Any]]:
    """启动时从本地存储恢复历史消息，剔除未完成占位与残留 base64 图片。"""
    restored: list[dict[str, Any]] = []
    for raw in ai_chat_store.load_messages():
        if not isinstance(raw, dict) or raw.get("pending"):
            continue
        entry = dict(raw)
        image = entry.get("image")
        if isinstance(image, str) and image.startswith("data:"):
            entry.pop("image", None)
        restored.append(entry)
    return restored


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
    """按 `min(context_window * 0.65, 24000)` 动态裁剪历史，从最新消息向前保留至少 1 条。"""
    if not messages:
        return []
    budget = (
        min(int(context_window * HISTORY_CONTEXT_RATIO), MAX_HISTORY_TOKEN_BUDGET)
        if context_window and context_window > 0
        else DEFAULT_HISTORY_TOKEN_BUDGET
    )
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


class _ChatWorker(QThread):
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
    ) -> None:
        super().__init__(parent)
        self._config = config
        self._history = history
        self._page_context = page_context
        self._context_pills = list(context_pills or [])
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
        client = AiClient(self._config)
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

        trimmed_history = _trim_history(self._history, int(getattr(self._config, "context_window", 0) or 0))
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
            for _ in range(MAX_TOOL_ROUNDS):
                if self._cancel_event.is_set():
                    _emit_cancelled()
                    return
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
                            result = call_tool(name, args)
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
                            if name in ("plan.propose_build", "purchase.propose", "watchlist.propose") and isinstance(
                                result, dict
                            ):
                                data = result.get("data")
                                if isinstance(data, dict) and data.get("kind") in ("build", "purchase", "watchlist"):
                                    proposal = data
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call_id,
                            "content": _truncate_tool_result(result, MAX_TOOL_RESULT_CHARS),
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
                pass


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
            payload = _compute_panel_snapshot(self._hangar_id)
        except Exception as exc:
            log.exception("AI 面板后台刷新失败")
            bridge = self._bridge_ref()
            if bridge is not None:
                bridge._refreshFailed.emit(self._seq, f"刷新失败（{type(exc).__name__}），看日志")
            return
        bridge = self._bridge_ref()
        if bridge is not None:
            bridge._refreshSucceeded.emit(self._seq, payload)


_BRIEF_SNAPSHOT_CACHE: dict[tuple[str, int, int], tuple[float, dict[str, Any]]] = {}
_BRIEF_SNAPSHOT_LOCK = threading.Lock()
_BRIEF_SNAPSHOT_TTL_SEC = 60.0


def _collect_market_brief_snapshot(scope: str = "all") -> dict[str, Any]:
    """收集用于 AI 投资研判的有界只读本地快照（按 scope 差异化注入，绝不联网，60s TTL 缓存）。"""
    import copy
    import math

    from core.constants import TRADE_HUB_IDS

    sc = str(scope or "market").strip().lower() or "market"
    region_id = int(TRADE_HUB_IDS.get("Jita", 10000002))
    cache_gen = 0
    try:
        from services import data_sync_service

        if hasattr(data_sync_service, "get_cache_generation"):
            cache_gen = int(data_sync_service.get_cache_generation() or 0)
    except Exception:
        cache_gen = 0

    cache_key = (sc, region_id, cache_gen)
    now_mono = time.monotonic()
    with _BRIEF_SNAPSHOT_LOCK:
        cached_entry = _BRIEF_SNAPSHOT_CACHE.get(cache_key)
        if cached_entry is not None and (now_mono - cached_entry[0]) < _BRIEF_SNAPSHOT_TTL_SEC:
            return copy.deepcopy(cached_entry[1])

    snap: dict[str, Any] = {
        "scope": sc,
        "region_id": region_id,
    }
    include_market = sc in ("market", "all")
    include_watchlist = sc in ("watchlist", "all")
    include_inventory = sc in ("inventory", "all")

    if include_market:
        snap["chains"] = []
        snap["barometer"] = {}
        snap["lp_top"] = []
        try:
            from services import market_chain_service

            if hasattr(market_chain_service, "get_dynamic_chains"):
                raw_chains = list(market_chain_service.get_dynamic_chains(region_id=region_id) or [])
                snap["chains"] = [
                    {
                        "key": str(c.get("key") or ""),
                        "name": str(c.get("name") or c.get("label") or ""),
                        "spread_7d": c.get("spread_7d") if "spread_7d" in c else c.get("spread7d"),
                        "spread_30d": c.get("spread_30d") if "spread_30d" in c else c.get("spread30d"),
                        "daily_isk_turnover": c.get("daily_isk_turnover")
                        if "daily_isk_turnover" in c
                        else c.get("turnover"),
                        "product_chg_7d": c.get("product_chg_7d") if "product_chg_7d" in c else c.get("output_chg7"),
                        "cost_chg_7d": c.get("cost_chg_7d") if "cost_chg_7d" in c else c.get("input_chg7"),
                        "top_movers": [
                            {
                                "typeId": int(m.get("typeId") or m.get("type_id") or 0),
                                "name": str(m.get("name") or ""),
                                "role": str(m.get("role") or "product"),
                                "chg_7d": m.get("chg_7d") if "chg_7d" in m else m.get("chg"),
                                "daily_isk": m.get("daily_isk")
                                if "daily_isk" in m
                                else (m.get("dailyIsk") if "dailyIsk" in m else m.get("turnover")),
                            }
                            for m in list(c.get("top_movers") or [])[:3]
                            if isinstance(m, dict)
                        ],
                    }
                    for c in raw_chains[:6]
                    if isinstance(c, dict)
                ]
            if hasattr(market_chain_service, "get_economic_barometer"):
                raw_baro = dict(market_chain_service.get_economic_barometer(region_id=region_id, days=180) or {})
                sp_table_raw = list(raw_baro.get("sp_cost_table") or raw_baro.get("spCostTable") or [])
                snap["barometer"] = {
                    "plex_price": raw_baro.get("plex_price") or raw_baro.get("plexPrice"),
                    "plex_chg_7d": raw_baro.get("plex_chg_7d")
                    if "plex_chg_7d" in raw_baro
                    else raw_baro.get("plex_chg7"),
                    "extractor_price": raw_baro.get("extractor_price")
                    if "extractor_price" in raw_baro
                    else raw_baro.get("extractorPrice"),
                    "injector_price": raw_baro.get("injector_price")
                    if "injector_price" in raw_baro
                    else raw_baro.get("injectorPrice"),
                    "breakeven_plex_isk": raw_baro.get("breakeven_plex_isk")
                    if "breakeven_plex_isk" in raw_baro
                    else raw_baro.get("breakevenPlexIsk"),
                    "brain_net_profit": raw_baro.get("brain_net_profit")
                    if "brain_net_profit" in raw_baro
                    else raw_baro.get("net_yield"),
                    "omega_monthly_isk": raw_baro.get("omega_monthly_isk")
                    if "omega_monthly_isk" in raw_baro
                    else raw_baro.get("omega_monthly_cost"),
                    "skill_farm_monthly_net": raw_baro.get("skill_farm_monthly_net")
                    if "skill_farm_monthly_net" in raw_baro
                    else raw_baro.get("skill_farm_net"),
                    "sp_cost_table": [
                        {
                            "method": str(r.get("method") or r.get("name") or ""),
                            "sp_gain": r.get("sp_gain") or r.get("spGain"),
                            "unit_price": r.get("unit_price") or r.get("unitPrice"),
                            "isk_per_100k_sp": r.get("isk_per_100k_sp"),
                            "cost_1m_sp": r.get("cost_1m_sp") if "cost_1m_sp" in r else r.get("cost1mSp"),
                        }
                        for r in sp_table_raw[:5]
                        if isinstance(r, dict)
                    ],
                }
        except Exception:
            log.debug("收集产业链/晴雨表快照失败", exc_info=True)

        try:
            from services.importers import getlpstore

            if hasattr(getlpstore, "get_lp_exchange_rates"):
                try:
                    raw_lp = dict(getlpstore.get_lp_exchange_rates(region_id=region_id, limit=0) or {})
                except TypeError:
                    raw_lp = dict(getlpstore.get_lp_exchange_rates(region_id=region_id) or {})
                lp_rows = [r for r in list(raw_lp.get("rows") or []) if isinstance(r, dict)]
                # 仅保留可靠报价（若字段存在）并按流动性加权排序
                reliable_rows = [r for r in lp_rows if r.get("reliable", True) is not False]
                if not reliable_rows:
                    reliable_rows = lp_rows

                def _lp_liq_score(row: dict[str, Any]) -> float:
                    rate = row.get("isk_per_lp") if "isk_per_lp" in row else row.get("iskPerLp")
                    daily = row.get("daily_isk_30d") if "daily_isk_30d" in row else row.get("daily_isk")
                    try:
                        rate_f = float(rate or 0.0)
                    except (TypeError, ValueError):
                        rate_f = 0.0
                    try:
                        daily_f = max(0.0, float(daily or 0.0))
                    except (TypeError, ValueError):
                        daily_f = 0.0
                    if rate_f <= 0:
                        return -1.0
                    return rate_f * math.log1p(daily_f / 1e6 + 1.0)

                reliable_rows.sort(key=_lp_liq_score, reverse=True)
                snap["lp_top"] = [
                    {
                        "corp_name": str(r.get("corp_name") or r.get("corpName") or ""),
                        "typeId": int(r.get("type_id") or r.get("typeId") or 0),
                        "name": str(r.get("name") or r.get("item_name") or r.get("itemName") or ""),
                        "isk_per_lp": r.get("isk_per_lp") if "isk_per_lp" in r else r.get("iskPerLp"),
                        "daily_isk_30d": r.get("daily_isk_30d")
                        if "daily_isk_30d" in r
                        else (r.get("daily_isk") if "daily_isk" in r else r.get("dailyIsk")),
                        "offer_type": str(r.get("offer_type") or ("bpc" if r.get("is_bpc") else "item")),
                    }
                    for r in reliable_rows[:8]
                ]
        except Exception:
            log.debug("收集 LP 快照失败", exc_info=True)

    if include_watchlist:
        snap["watchlist"] = []
        try:
            from services import watchlist_manager

            if hasattr(watchlist_manager, "get_watchlist"):
                raw_wl = list(watchlist_manager.get_watchlist() or [])
                wl_items: list[dict[str, Any]] = []
                for w in raw_wl[:20]:
                    if not isinstance(w, dict):
                        continue
                    buy_p = w.get("buy_price")
                    sell_p = w.get("sell_price")
                    buy_t = w.get("buy_threshold")
                    sell_t = w.get("sell_threshold")
                    dist_buy_pct: float | None = None
                    dist_sell_pct: float | None = None
                    try:
                        if buy_p and buy_t and float(buy_p) > 0 and float(buy_t) > 0:
                            dist_buy_pct = round((float(buy_t) - float(buy_p)) / float(buy_p) * 100.0, 2)
                    except (TypeError, ValueError):
                        pass
                    try:
                        if sell_p and sell_t and float(sell_p) > 0 and float(sell_t) > 0:
                            dist_sell_pct = round((float(sell_t) - float(sell_p)) / float(sell_p) * 100.0, 2)
                    except (TypeError, ValueError):
                        pass
                    wl_items.append(
                        {
                            "typeId": int(w.get("type_id") or w.get("typeId") or 0),
                            "name": str(
                                w.get("zh_name") or w.get("name") or w.get("item_name") or w.get("en_name") or ""
                            ),
                            "buy_price": buy_p,
                            "sell_price": sell_p,
                            "added_price": w.get("added_price"),
                            "buy_threshold": buy_t,
                            "sell_threshold": sell_t,
                            "dist_to_buy_pct": dist_buy_pct,
                            "dist_to_sell_pct": dist_sell_pct,
                            "note": str(w.get("note") or ""),
                        }
                    )
                snap["watchlist"] = wl_items
        except Exception:
            log.debug("收集关注列表快照失败", exc_info=True)

    if include_inventory:
        snap["holdings_top"] = []
        snap["blueprint_summary"] = {}
        snap["plan_cost_impacts"] = []
        try:
            hangars = list(inventory_manager.get_hangars() or [])
            aggregated: list[dict[str, Any]] = []
            for hg in hangars:
                if not isinstance(hg, dict):
                    continue
                hid = int(hg.get("id") or 0)
                if hid <= 0:
                    continue
                hname = str(hg.get("name") or f"机库#{hid}")
                for row in list(inventory_manager.get_inventory_rows(hid, region_id=region_id) or []):
                    if not isinstance(row, dict):
                        continue
                    qty = int(row.get("quantity") or 0)
                    unit_p = float(row.get("unit_price") or 0.0)
                    total_v = unit_p * qty
                    if qty <= 0:
                        continue
                    raw_cost = row.get("cost_price")
                    cost_f: float | None = None
                    pnl_pct: float | None = None
                    try:
                        if raw_cost not in (None, "") and float(raw_cost) > 0:
                            cost_f = float(raw_cost)
                            if unit_p > 0:
                                pnl_pct = round((unit_p - cost_f) / cost_f * 100.0, 2)
                    except (TypeError, ValueError):
                        cost_f = None
                    aggregated.append(
                        {
                            "typeId": int(row.get("type_id") or 0),
                            "name": str(row.get("name") or ""),
                            "quantity": qty,
                            "unit_price": unit_p if unit_p > 0 else None,
                            "total_value": round(total_v, 2) if total_v > 0 else 0.0,
                            "cost_price": cost_f,
                            "floating_pnl_pct": pnl_pct,
                            "hangar_name": hname,
                        }
                    )
            aggregated.sort(key=lambda x: float(x.get("total_value") or 0.0), reverse=True)
            snap["holdings_top"] = aggregated[:15]
        except Exception:
            log.debug("收集机库持仓快照失败", exc_info=True)

        try:
            bps = list(inventory_manager.get_blueprints() or [])
            bpo_cnt = sum(1 for b in bps if isinstance(b, dict) and b.get("is_bpo"))
            snap["blueprint_summary"] = {
                "total": len(bps),
                "bpo": bpo_cnt,
                "bpc": max(0, len(bps) - bpo_cnt),
            }
        except Exception:
            log.debug("收集蓝图摘要快照失败", exc_info=True)

        try:
            from services import market_chain_service

            if hasattr(market_chain_service, "get_plan_cost_impacts"):
                raw_impacts = list(market_chain_service.get_plan_cost_impacts(region_id=region_id) or [])
                snap["plan_cost_impacts"] = [
                    {
                        "plan_name": str(p.get("plan_name") or p.get("product_name") or p.get("name") or ""),
                        "product_type_id": int(p.get("product_type_id") or p.get("productTypeId") or 0),
                        "runs": p.get("runs"),
                        "bom_delta_isk": p.get("bom_delta_isk"),
                        "bom_delta_pct": p.get("bom_delta_pct"),
                        "net_impact_isk": p.get("net_impact_isk"),
                        "top_driver_name": str(p.get("top_driver_name") or ""),
                        "top_driver_chg": p.get("top_driver_chg_7d")
                        if "top_driver_chg_7d" in p
                        else p.get("top_driver_chg_pct"),
                    }
                    for p in raw_impacts[:10]
                    if isinstance(p, dict)
                ]
        except Exception:
            log.debug("收集活跃制造计划成本变动失败", exc_info=True)

    # 预警在 inventory / watchlist / all 中均有用；market 仅做宏观/LP/脑浆，不塞干扰
    if include_inventory or include_watchlist:
        snap["alerts"] = []
        try:
            from services import market_chain_service

            if hasattr(market_chain_service, "get_affected_plan_alerts"):
                raw_alerts = list(market_chain_service.get_affected_plan_alerts(region_id=region_id) or [])
                snap["alerts"] = [
                    {
                        "typeId": int(a.get("typeId") or a.get("type_id") or 0),
                        "name": str(a.get("name") or ""),
                        "source": str(a.get("source") or a.get("plan_name") or ""),
                        "chg_pct": a.get("chg_pct") if "chg_pct" in a else a.get("chg"),
                        "impact_isk": a.get("impact_isk") if "impact_isk" in a else a.get("impact"),
                    }
                    for a in raw_alerts[:8]
                    if isinstance(a, dict)
                ]
        except Exception:
            log.debug("收集预警快照失败", exc_info=True)

    # 构建确定性候选标的池（最多 18 个，供 LLM 严格引用 & 后置校验）
    candidates_map: dict[int, dict[str, Any]] = {}

    def _register_candidate(
        tid: int,
        name: str,
        *,
        sell_price: float | None = None,
        buy_price: float | None = None,
        chg_7d: float | None = None,
        daily_isk_30d: float | None = None,
        margin_pct: float | None = None,
        buy_threshold: float | None = None,
        sell_threshold: float | None = None,
    ) -> None:
        if tid <= 0:
            return
        if tid not in candidates_map:
            if len(candidates_map) >= 18:
                return
            candidates_map[tid] = {
                "typeId": tid,
                "name": str(name or tid),
                "sell_price": None,
                "buy_price": None,
                "spread_pct": None,
                "chg_7d": None,
                "daily_isk_30d": None,
                "margin_pct": None,
                "has_blueprint": False,
            }
        entry = candidates_map[tid]
        if name and not entry["name"]:
            entry["name"] = str(name)
        if sell_price is not None and float(sell_price) > 0 and entry["sell_price"] is None:
            entry["sell_price"] = round(float(sell_price), 2)
        if buy_price is not None and float(buy_price) > 0 and entry["buy_price"] is None:
            entry["buy_price"] = round(float(buy_price), 2)
        if chg_7d is not None and entry["chg_7d"] is None:
            try:
                entry["chg_7d"] = round(float(chg_7d), 2)
            except (TypeError, ValueError):
                pass
        if daily_isk_30d is not None and entry["daily_isk_30d"] is None:
            try:
                entry["daily_isk_30d"] = round(float(daily_isk_30d), 2)
            except (TypeError, ValueError):
                pass
        if margin_pct is not None and entry["margin_pct"] is None:
            try:
                entry["margin_pct"] = round(float(margin_pct), 2)
            except (TypeError, ValueError):
                pass
        if buy_threshold is not None and float(buy_threshold) > 0:
            entry["_buy_threshold"] = float(buy_threshold)
        if sell_threshold is not None and float(sell_threshold) > 0:
            entry["_sell_threshold"] = float(sell_threshold)

    for c in snap.get("chains") or []:
        if not isinstance(c, dict):
            continue
        sp7 = c.get("spread_7d")
        for m in c.get("top_movers") or []:
            if isinstance(m, dict):
                _register_candidate(
                    int(m.get("typeId") or 0),
                    str(m.get("name") or ""),
                    chg_7d=m.get("chg_7d"),
                    daily_isk_30d=m.get("daily_isk"),
                    margin_pct=sp7 if isinstance(sp7, (int, float)) else None,
                )

    for w in snap.get("watchlist") or []:
        if isinstance(w, dict):
            _register_candidate(
                int(w.get("typeId") or 0),
                str(w.get("name") or ""),
                sell_price=w.get("sell_price"),
                buy_price=w.get("buy_price"),
                buy_threshold=w.get("buy_threshold"),
                sell_threshold=w.get("sell_threshold"),
            )

    for h in snap.get("holdings_top") or []:
        if isinstance(h, dict):
            _register_candidate(
                int(h.get("typeId") or 0),
                str(h.get("name") or ""),
                sell_price=h.get("unit_price"),
                margin_pct=h.get("floating_pnl_pct"),
            )

    for lp in snap.get("lp_top") or []:
        if isinstance(lp, dict):
            _register_candidate(
                int(lp.get("typeId") or 0),
                str(lp.get("name") or ""),
                daily_isk_30d=lp.get("daily_isk_30d"),
            )

    cand_tids = list(candidates_map.keys())
    if cand_tids:
        # 补齐最新 sell_price / buy_price
        missing_price_tids = [t for t, e in candidates_map.items() if e["sell_price"] is None or e["buy_price"] is None]
        if missing_price_tids:
            try:
                from services.database_manager import get_db

                placeholders = ",".join("?" for _ in missing_price_tids)
                with get_db().connect("mkt") as conn:
                    rows = conn.execute(
                        f"SELECT mp.type_id, mp.sell_price, mp.buy_price FROM market_prices mp "
                        f"WHERE mp.region_id = ? AND mp.type_id IN ({placeholders}) "
                        f"AND mp.fetch_time = ("
                        f"  SELECT MAX(fetch_time) FROM market_prices "
                        f"  WHERE type_id = mp.type_id AND region_id = mp.region_id"
                        f")",
                        [region_id, *missing_price_tids],
                    ).fetchall()
                    for tid_r, sell_r, buy_r in rows:
                        e = candidates_map.get(int(tid_r))
                        if not e:
                            continue
                        if e["sell_price"] is None and sell_r is not None and float(sell_r) > 0:
                            e["sell_price"] = round(float(sell_r), 2)
                        if e["buy_price"] is None and buy_r is not None and float(buy_r) > 0:
                            e["buy_price"] = round(float(buy_r), 2)
            except Exception:
                log.debug("补齐候选标的现价失败", exc_info=True)

        # 批量检查是否有制造蓝图
        try:
            from services import bom_cost_engine
            from services.database_manager import get_db

            with get_db().connect("bp", "ref") as conn:
                bp_map = bom_cost_engine.batch_load_blueprint_products(conn, cand_tids)
                for tid_k, entry in candidates_map.items():
                    if tid_k in bp_map:
                        entry["has_blueprint"] = True
        except Exception:
            log.debug("批量检查候选标的蓝图失败", exc_info=True)

        for entry in candidates_map.values():
            sp = entry.get("sell_price")
            bp = entry.get("buy_price")
            if isinstance(sp, (int, float)) and isinstance(bp, (int, float)) and sp > 0 and bp > 0:
                entry["spread_pct"] = round((sp - bp) / sp * 100.0, 2)

    snap["candidates"] = list(candidates_map.values())
    with _BRIEF_SNAPSHOT_LOCK:
        expired = [k for k, (ts, _) in _BRIEF_SNAPSHOT_CACHE.items() if (now_mono - ts) >= _BRIEF_SNAPSHOT_TTL_SEC]
        for k in expired:
            _BRIEF_SNAPSHOT_CACHE.pop(k, None)
        _BRIEF_SNAPSHOT_CACHE[cache_key] = (now_mono, copy.deepcopy(snap))
    return snap


_VALID_BRIEF_DIRECTIONS = frozenset({"long", "short", "neutral", "arb"})
_VALID_BRIEF_HORIZONS = frozenset({"1d", "7d", "30d"})
_VALID_BRIEF_RISK_LEVELS = frozenset({"low", "med", "high"})


def _safe_pos_float(val: Any) -> float:
    import math

    try:
        f = float(val or 0.0)
    except (TypeError, ValueError):
        return 0.0
    return f if (math.isfinite(f) and f > 0.0) else 0.0


def _build_cand_lookup(snapshot: dict[str, Any] | None) -> dict[int, dict[str, Any]]:
    """从快照构建 typeId -> 元数据字典（候选池 + 关注 + 持仓 + 产业链 + LP）。"""
    out: dict[int, dict[str, Any]] = {}
    if not isinstance(snapshot, dict):
        return out

    def _merge(tid_raw: Any, src: dict[str, Any], name_keys: tuple[str, ...] = ("name", "itemName")) -> None:
        try:
            tid = int(tid_raw or 0)
        except (TypeError, ValueError):
            return
        if tid <= 0:
            return
        rec = out.setdefault(
            tid,
            {
                "typeId": tid,
                "name": "",
                "sell_price": 0.0,
                "buy_price": 0.0,
                "has_blueprint": False,
                "buy_threshold": 0.0,
                "sell_threshold": 0.0,
            },
        )
        if not rec["name"]:
            for nk in name_keys:
                nv = str(src.get(nk) or "").strip()
                if nv:
                    rec["name"] = nv
                    break
        sp = _safe_pos_float(src.get("sell_price") or src.get("unit_price"))
        if sp > 0 and rec["sell_price"] <= 0:
            rec["sell_price"] = sp
        bp = _safe_pos_float(src.get("buy_price"))
        if bp > 0 and rec["buy_price"] <= 0:
            rec["buy_price"] = bp
        if src.get("has_blueprint"):
            rec["has_blueprint"] = True
        bt = _safe_pos_float(src.get("buy_threshold") or src.get("_buy_threshold"))
        if bt > 0 and rec["buy_threshold"] <= 0:
            rec["buy_threshold"] = bt
        st = _safe_pos_float(src.get("sell_threshold") or src.get("_sell_threshold"))
        if st > 0 and rec["sell_threshold"] <= 0:
            rec["sell_threshold"] = st

    for item in snapshot.get("candidates") or []:
        if isinstance(item, dict):
            _merge(item.get("typeId") or item.get("type_id"), item)
    for item in snapshot.get("watchlist") or []:
        if isinstance(item, dict):
            _merge(item.get("typeId") or item.get("type_id"), item)
    for item in snapshot.get("holdings_top") or []:
        if isinstance(item, dict):
            _merge(item.get("typeId") or item.get("type_id"), item)
    for ch in snapshot.get("chains") or []:
        if isinstance(ch, dict):
            for mv in ch.get("top_movers") or []:
                if isinstance(mv, dict):
                    _merge(mv.get("typeId") or mv.get("type_id"), mv)
    for lp in snapshot.get("lp_top") or []:
        if isinstance(lp, dict):
            _merge(lp.get("typeId") or lp.get("type_id"), lp)
    return out


def _normalize_brief_direction(raw_dir: Any, category: str = "") -> str:
    d = str(raw_dir or "").strip().lower()
    if d in _VALID_BRIEF_DIRECTIONS:
        return d
    if "套利" in category or "arb" in d:
        return "arb"
    if _is_bearish_brief_category(category):
        return "short"
    if any(k in category for k in ("建仓", "囤货", "机会", "调仓", "做多", "买入")):
        return "long"
    return "neutral"


def _ground_brief_cards(
    cards: list[dict[str, Any]],
    snapshot: dict[str, Any] | None = None,
    prev_cards: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """对研判卡片执行严格后置校验、默认预警线填充与 diffBadge 计算。"""
    import math

    cand_by_id = _build_cand_lookup(snapshot)
    has_snap_cands = bool(cand_by_id)
    prev_by_tid: dict[int, str] = {}
    if isinstance(prev_cards, list):
        for pc in prev_cards:
            if not isinstance(pc, dict):
                continue
            try:
                ptid = int(pc.get("typeId") or 0)
            except (TypeError, ValueError):
                ptid = 0
            if ptid > 0 and ptid not in prev_by_tid:
                prev_by_tid[ptid] = _normalize_brief_direction(pc.get("direction"), str(pc.get("category") or ""))

    grounded: list[dict[str, Any]] = []
    for raw in cards:
        if not isinstance(raw, dict):
            continue
        card = dict(raw)
        category = str(card.get("category") or "研判")
        direction = _normalize_brief_direction(card.get("direction"), category)
        try:
            tid = int(card.get("typeId") or 0)
        except (TypeError, ValueError):
            tid = 0

        item_name = str(card.get("itemName") or "")
        has_bp = False
        cur_price = 0.0
        wl_buy_th = 0.0
        wl_sell_th = 0.0

        if tid > 0:
            if has_snap_cands and tid not in cand_by_id:
                tid = 0
            elif tid in cand_by_id:
                meta = cand_by_id[tid]
                if meta["name"]:
                    item_name = meta["name"]
                has_bp = bool(meta["has_blueprint"])
                cur_price = _safe_pos_float(meta["sell_price"]) or _safe_pos_float(meta["buy_price"])
                wl_buy_th = _safe_pos_float(meta["buy_threshold"])
                wl_sell_th = _safe_pos_float(meta["sell_threshold"])

        buy_line = _safe_pos_float(card.get("buyLine"))
        sell_line = _safe_pos_float(card.get("sellLine"))
        stop_loss = _safe_pos_float(card.get("stopLoss"))

        if buy_line > 0 and sell_line > 0 and buy_line >= sell_line:
            buy_line, sell_line = sell_line, buy_line

        if tid > 0 and cur_price > 0 and (buy_line <= 0 or sell_line <= 0):
            if buy_line <= 0:
                if wl_buy_th > 0:
                    buy_line = round(wl_buy_th, 2)
                elif direction == "short":
                    buy_line = round(cur_price * 0.90, 2)
                else:
                    buy_line = round(cur_price * 0.94, 2)
            if sell_line <= 0:
                if wl_sell_th > 0:
                    sell_line = round(wl_sell_th, 2)
                elif direction == "short":
                    sell_line = round(cur_price * 1.02, 2)
                else:
                    sell_line = round(cur_price * 1.09, 2)
            if buy_line >= sell_line:
                buy_line, sell_line = sell_line, buy_line

        try:
            roi = float(card.get("expectedRoiPct") or 0.0)
            if not math.isfinite(roi):
                roi = 0.0
        except (TypeError, ValueError):
            roi = 0.0

        horizon = str(card.get("horizon") or "7d").strip().lower()
        if horizon not in _VALID_BRIEF_HORIZONS:
            horizon = "7d"

        try:
            conf = int(float(card.get("confidence") if card.get("confidence") not in (None, "") else 50))
        except (TypeError, ValueError):
            conf = 50
        conf = max(0, min(100, conf))

        risk = str(card.get("riskLevel") or "med").strip().lower()
        if risk not in _VALID_BRIEF_RISK_LEVELS:
            risk = "med"

        diff_badge = ""
        if prev_cards is not None and tid > 0:
            prev_dir = prev_by_tid.get(tid)
            if prev_dir is None:
                diff_badge = "新增"
            elif prev_dir == direction:
                diff_badge = "维持"
            else:
                diff_badge = "方向反转"

        grounded.append(
            {
                "category": category,
                "categoryToken": str(card.get("categoryToken") or "ACCENT_CYAN"),
                "direction": direction,
                "typeId": tid,
                "itemName": item_name,
                "title": str(card.get("title") or ""),
                "reason": str(card.get("reason") or ""),
                "evidence": str(card.get("evidence") or ""),
                "actionHint": str(card.get("actionHint") or ""),
                "buyLine": round(buy_line, 2) if buy_line > 0 else 0.0,
                "sellLine": round(sell_line, 2) if sell_line > 0 else 0.0,
                "stopLoss": round(stop_loss, 2) if stop_loss > 0 else 0.0,
                "expectedRoiPct": round(roi, 2),
                "horizon": horizon,
                "confidence": conf,
                "riskLevel": risk,
                "hasBlueprint": has_bp,
                "currentPrice": round(cur_price, 2) if cur_price > 0 else 0.0,
                "currentPriceText": _fmt_brief_price(cur_price if cur_price > 0 else None),
                "diffBadge": diff_badge,
            }
        )
    return grounded


def _build_fallback_market_brief(
    snap: dict[str, Any],
    prev_cards: list[dict[str, Any]] | None = None,
) -> tuple[list[str], list[dict[str, Any]]]:
    """未配置 AI 密钥或调用失败时的确定性本地研判（只使用快照里的真实数据）。"""
    summary: list[str] = []
    cards: list[dict[str, Any]] = []

    chains = [c for c in (snap.get("chains") or []) if isinstance(c, dict)]
    scored_chains = []
    for c in chains:
        sp = c.get("spread_7d")
        if isinstance(sp, (int, float)):
            scored_chains.append((float(sp), c))
    scored_chains.sort(key=lambda x: x[0], reverse=True)

    if scored_chains:
        best_sp, best_c = scored_chains[0]
        summary.append(f"近 7 日毛利剪刀差最强产业链：{best_c.get('name') or best_c.get('key')}（{best_sp:+.1f}pp）")
        if best_sp >= 0.5:
            mv = (best_c.get("top_movers") or [{}])[0]
            cards.append(
                {
                    "category": "制造机会",
                    "categoryToken": "ACCENT_GREEN",
                    "direction": "long",
                    "title": f"{best_c.get('name') or best_c.get('key')} 毛利扩张",
                    "reason": f"7日剪刀差 {best_sp:+.1f}pp，成品端相对原料走强。",
                    "evidence": f"成品 {best_c.get('product_chg_7d', '—')} / 原料 {best_c.get('cost_chg_7d', '—')}",
                    "typeId": int(mv.get("typeId") or 0),
                    "itemName": str(mv.get("name") or ""),
                    "actionHint": "查看产业链与代表物品",
                    "expectedRoiPct": round(max(0.0, best_sp), 2),
                    "horizon": "7d",
                    "confidence": 65,
                    "riskLevel": "med",
                }
            )
        worst_sp, worst_c = scored_chains[-1]
        if worst_sp <= -0.5:
            mv = (worst_c.get("top_movers") or [{}])[0]
            cards.append(
                {
                    "category": "成本风险",
                    "categoryToken": "ACCENT_RED",
                    "direction": "short",
                    "title": f"{worst_c.get('name') or worst_c.get('key')} 成本承压",
                    "reason": f"7日剪刀差 {worst_sp:+.1f}pp，原料涨速快于成品或成品走弱。",
                    "evidence": f"成品 {worst_c.get('product_chg_7d', '—')} / 原料 {worst_c.get('cost_chg_7d', '—')}",
                    "typeId": int(mv.get("typeId") or 0),
                    "itemName": str(mv.get("name") or ""),
                    "actionHint": "复核排产利润",
                    "expectedRoiPct": round(abs(worst_sp), 2),
                    "horizon": "7d",
                    "confidence": 60,
                    "riskLevel": "high" if worst_sp <= -3.0 else "med",
                }
            )

    alerts = [a for a in (snap.get("alerts") or []) if isinstance(a, dict)]
    if alerts:
        top_alert = alerts[0]
        chg_v = top_alert.get("chg_pct")
        chg_txt = f"{float(chg_v):+.1f}%" if isinstance(chg_v, (int, float)) else "—"
        summary.append(f"受影响制造计划/机库物料共 {len(alerts)} 项，首位：{top_alert.get('name') or '—'}（{chg_txt}）")
        cards.append(
            {
                "category": "库存/计划预警",
                "categoryToken": "ACCENT_YELLOW",
                "direction": "short" if isinstance(chg_v, (int, float)) and chg_v >= 5.0 else "neutral",
                "title": f"{top_alert.get('name') or '物料异动'} 波动提醒",
                "reason": f"近期价格变化 {chg_txt}，涉及来源：{top_alert.get('source') or '产线/机库'}。",
                "evidence": f"估算影响 {top_alert.get('impact_isk') or '—'}",
                "typeId": int(top_alert.get("typeId") or 0),
                "itemName": str(top_alert.get("name") or ""),
                "actionHint": "打开物品详情核对挂单",
                "horizon": "7d",
                "confidence": 60,
                "riskLevel": "med",
            }
        )

    baro = snap.get("barometer") or {}
    farm_net = baro.get("skill_farm_monthly_net")
    if isinstance(farm_net, (int, float)):
        summary.append(f"技能农场月净盈亏约 {farm_net / 1e6:+.1f}M ISK（参考 500 PLEX 月卡口径）")
        cards.append(
            {
                "category": "PLEX / 脑浆",
                "categoryToken": "ACCENT_CYAN" if farm_net >= 0 else "ACCENT_ORANGE",
                "direction": "arb" if farm_net >= 0 else "neutral",
                "title": "技能农场收益监控",
                "reason": "按当前 PLEX 与注入器/提取器价格估算。",
                "evidence": f"月净盈亏 {farm_net / 1e6:+.1f}M ISK",
                "typeId": 0,
                "itemName": "",
                "actionHint": "前往 PLEX / 脑浆页查看明细",
                "horizon": "30d",
                "confidence": 70,
                "riskLevel": "low" if farm_net >= 0 else "med",
            }
        )

    lp_top = [r for r in (snap.get("lp_top") or []) if isinstance(r, dict)]
    if lp_top:
        best_lp = lp_top[0]
        rate_v = best_lp.get("isk_per_lp")
        rate_txt = f"{float(rate_v):,.0f} ISK/LP" if isinstance(rate_v, (int, float)) else "—"
        summary.append(f"LP 兑换榜首：{best_lp.get('corp_name') or '—'} · {best_lp.get('name') or '—'}（{rate_txt}）")
        cards.append(
            {
                "category": "LP 兑换",
                "categoryToken": "ACCENT_PURPLE",
                "direction": "arb",
                "title": f"{best_lp.get('name') or '高汇率物品'} 兑换机会",
                "reason": f"{best_lp.get('corp_name') or ''} 汇率领先。",
                "evidence": rate_txt,
                "typeId": int(best_lp.get("typeId") or 0),
                "itemName": str(best_lp.get("name") or ""),
                "actionHint": "前往 LP 商店核实流动性",
                "horizon": "7d",
                "confidence": 65,
                "riskLevel": "low",
            }
        )

    if not summary:
        summary.append("当前本地市场快照数据较少，请先同步价格与产业链后再生成研判。")
    return summary[:5], _ground_brief_cards(cards[:6], snapshot=snap, prev_cards=prev_cards)


def _parse_llm_brief_json(
    raw_text: str,
    snapshot: dict[str, Any] | None = None,
    prev_cards: list[dict[str, Any]] | None = None,
) -> tuple[list[str], list[dict[str, Any]]] | None:
    """从 LLM 回复中提取严格 JSON `{summary: [...], cards: [...]}` 并执行后置校验。"""
    text = str(raw_text or "").strip()
    if not text:
        return None
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        parsed = json.loads(text[start : end + 1])
    except Exception:
        return None
    if not isinstance(parsed, dict):
        return None
    raw_summary = parsed.get("summary")
    raw_cards = parsed.get("cards")
    summary = [str(s).strip() for s in raw_summary if str(s).strip()] if isinstance(raw_summary, list) else []
    raw_card_list = [c for c in raw_cards[:8] if isinstance(c, dict)] if isinstance(raw_cards, list) else []
    cards = _ground_brief_cards(raw_card_list, snapshot=snapshot, prev_cards=prev_cards)
    if not summary and not cards:
        return None
    return summary[:6], cards


def _is_ai_brief_ready(config: Any) -> bool:
    """判断 AI 研判配置是否就绪（本地免密服务有 base_url，或云端服务有 api_key）。"""
    requires_key = bool(getattr(config, "requires_api_key", True))
    base_url = str(getattr(config, "base_url", "") or "").strip()
    api_key = str(getattr(config, "api_key", "") or "").strip()
    return (not requires_key and bool(base_url)) or (requires_key and bool(api_key))


def _detect_ai_brief_mode_label() -> str:
    """实时检测当前 AI 研判模式标签。"""
    try:
        config = ai_settings.load_ai_config()
        if _is_ai_brief_ready(config):
            label = str(getattr(config, "model", "") or getattr(config, "provider", "") or "").strip()
            return f"AI 深度研判就绪（{label}）" if label else "AI 深度研判就绪"
    except Exception:
        log.debug("检测 AI 研判配置失败", exc_info=True)
    return "本地数据研判（未配置 AI 密钥）"


_DEFAULT_PROFILE_CAPITAL = "10-50b"
_DEFAULT_PROFILE_FOCUS = "manufacturing"
_DEFAULT_PROFILE_RISK = "balanced"

_PROFILE_CAPITAL_LABELS: dict[str, str] = {
    "lt10b": "小资金（<10B ISK）",
    "10-50b": "中型资金（10B–50B ISK）",
    "50-200b": "大资金（50B–200B ISK）",
    "gt200b": "巨量资金（>200B ISK）",
}
_PROFILE_FOCUS_LABELS: dict[str, str] = {
    "manufacturing": "T1/T2 制造",
    "faction_lp": "势力 LP 兑换",
    "materials": "矿产与原料套利",
    "hauling": "跨星域运输倒卖",
}
_PROFILE_RISK_LABELS: dict[str, str] = {
    "conservative": "保守（稳健高流动性优先）",
    "balanced": "均衡（兼顾收益与周转）",
    "aggressive": "进取（允许波段囤货与高赔率）",
}

_LEGACY_CAPITAL_MAP: dict[str, str] = {
    "lt10b": "lt10b",
    "lt_10b": "lt10b",
    "<10b": "lt10b",
    "小资金": "lt10b",
    "10-50b": "10-50b",
    "10b_50b": "10-50b",
    "10b-50b": "10-50b",
    "中型": "10-50b",
    "50-200b": "50-200b",
    "50b_200b": "50-200b",
    "50b-200b": "50-200b",
    "大资金": "50-200b",
    "gt200b": "gt200b",
    "gt_200b": "gt200b",
    ">200b": "gt200b",
    "巨量": "gt200b",
}
_LEGACY_FOCUS_MAP: dict[str, str] = {
    "manufacturing": "manufacturing",
    "t1/t2 制造": "manufacturing",
    "t1/t2制造": "manufacturing",
    "制造": "manufacturing",
    "faction_lp": "faction_lp",
    "lp": "faction_lp",
    "势力lp": "faction_lp",
    "势力 lp": "faction_lp",
    "lp 兑换": "faction_lp",
    "materials": "materials",
    "原料": "materials",
    "矿物": "materials",
    "矿产": "materials",
    "hauling": "hauling",
    "运输": "hauling",
    "倒卖": "hauling",
    "搬砖": "hauling",
}
_LEGACY_RISK_MAP: dict[str, str] = {
    "conservative": "conservative",
    "保守": "conservative",
    "稳健": "conservative",
    "balanced": "balanced",
    "均衡": "balanced",
    "中性": "balanced",
    "aggressive": "aggressive",
    "进取": "aggressive",
    "激进": "aggressive",
}


def _normalize_profile_capital(val: str) -> str:
    raw = str(val or "").strip().lower()
    if raw in _PROFILE_CAPITAL_LABELS:
        return raw
    return _LEGACY_CAPITAL_MAP.get(raw, _DEFAULT_PROFILE_CAPITAL)


def _normalize_profile_focus(val: str) -> str:
    raw = str(val or "").strip().lower()
    if raw in _PROFILE_FOCUS_LABELS:
        return raw
    return _LEGACY_FOCUS_MAP.get(raw, _DEFAULT_PROFILE_FOCUS)


def _normalize_profile_risk(val: str) -> str:
    raw = str(val or "").strip().lower()
    if raw in _PROFILE_RISK_LABELS:
        return raw
    return _LEGACY_RISK_MAP.get(raw, _DEFAULT_PROFILE_RISK)


def _format_profile_for_prompt(profile: dict[str, str]) -> str:
    cap = _normalize_profile_capital(profile.get("capital", _DEFAULT_PROFILE_CAPITAL))
    foc = _normalize_profile_focus(profile.get("focus", _DEFAULT_PROFILE_FOCUS))
    rsk = _normalize_profile_risk(profile.get("risk", _DEFAULT_PROFILE_RISK))
    return (
        f"用户交易画像：资金规模={_PROFILE_CAPITAL_LABELS[cap]}，"
        f"关注方向={_PROFILE_FOCUS_LABELS[foc]}，"
        f"风险偏好={_PROFILE_RISK_LABELS[rsk]}。"
    )


def _load_ai_trading_profile() -> dict[str, str]:
    """从 user.db 读取用户交易画像（失败退回默认值，兼容旧枚举自动映射）。"""
    defaults = {
        "capital": _DEFAULT_PROFILE_CAPITAL,
        "focus": _DEFAULT_PROFILE_FOCUS,
        "risk": _DEFAULT_PROFILE_RISK,
    }
    try:
        from services.database_manager import get_db

        with get_db().connect("user") as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS ai_trading_profile ("
                "id INTEGER PRIMARY KEY CHECK (id = 1), "
                "capital TEXT, focus TEXT, risk TEXT, updated_at TEXT)"
            )
            row = conn.execute("SELECT capital, focus, risk FROM ai_trading_profile WHERE id = 1").fetchone()
            if row:
                return {
                    "capital": _normalize_profile_capital(str(row[0] or _DEFAULT_PROFILE_CAPITAL)),
                    "focus": _normalize_profile_focus(str(row[1] or _DEFAULT_PROFILE_FOCUS)),
                    "risk": _normalize_profile_risk(str(row[2] or _DEFAULT_PROFILE_RISK)),
                }
    except Exception:
        log.debug("读取 AI 交易画像失败，使用默认值", exc_info=True)
    return defaults


def _save_ai_trading_profile(capital: str, focus: str, risk: str) -> None:
    """持久化用户交易画像到 user.db（best-effort）。"""
    try:
        from services.database_manager import get_db

        now = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
        with get_db().connect("user") as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS ai_trading_profile ("
                "id INTEGER PRIMARY KEY CHECK (id = 1), "
                "capital TEXT, focus TEXT, risk TEXT, updated_at TEXT)"
            )
            conn.execute(
                "INSERT INTO ai_trading_profile(id, capital, focus, risk, updated_at) "
                "VALUES (1, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET capital=excluded.capital, focus=excluded.focus, "
                "risk=excluded.risk, updated_at=excluded.updated_at",
                (capital, focus, risk, now),
            )
            conn.commit()
    except Exception:
        log.debug("保存 AI 交易画像失败", exc_info=True)


def _lookup_current_sell_prices(type_ids: list[int]) -> dict[int, float]:
    """从 mkt.market_prices 查询最新 Jita 卖价（用于历史研判回测，0 LLM token）。"""
    clean_ids = sorted({int(t) for t in type_ids if int(t) > 0})
    if not clean_ids:
        return {}
    prices: dict[int, float] = {}
    try:
        from core.constants import TRADE_HUB_IDS
        from services.database_manager import get_db

        region_id = int(TRADE_HUB_IDS.get("Jita", 10000002))
        placeholders = ",".join("?" for _ in clean_ids)
        with get_db().connect("mkt") as conn:
            rows = conn.execute(
                f"SELECT mp.type_id, mp.sell_price FROM market_prices mp "
                f"WHERE mp.region_id = ? AND mp.type_id IN ({placeholders}) "
                f"AND mp.fetch_time = ("
                f"  SELECT MAX(fetch_time) FROM market_prices "
                f"  WHERE type_id = mp.type_id AND region_id = mp.region_id"
                f")",
                [region_id, *clean_ids],
            ).fetchall()
            for tid, sell_p in rows:
                if sell_p is not None and float(sell_p) > 0:
                    prices[int(tid)] = float(sell_p)
    except Exception:
        log.debug("查询市场现价失败（用于 AI 研判回测）", exc_info=True)
    return prices


def _ensure_ai_brief_history_schema(conn: Any) -> None:
    """确保 ai_brief_history 表及 direction/scope 列存在（幂等迁移）。"""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS ai_brief_history ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "created_at TEXT, scope TEXT, category TEXT, direction TEXT, title TEXT, "
        "type_id INTEGER, item_name TEXT, base_price REAL)"
    )
    cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(ai_brief_history)").fetchall()}
    if "direction" not in cols:
        conn.execute("ALTER TABLE ai_brief_history ADD COLUMN direction TEXT")
    if "scope" not in cols:
        conn.execute("ALTER TABLE ai_brief_history ADD COLUMN scope TEXT")


def _record_ai_brief_history(scope: str, cards: list[dict[str, Any]]) -> None:
    """把本次研判卡片归档到 user.db ai_brief_history（best-effort）。"""
    if not cards:
        return
    try:
        from services.database_manager import get_db

        now = time.strftime("%Y-%m-%d %H:%M", time.localtime())
        tids = [int(c.get("typeId") or 0) for c in cards if isinstance(c, dict)]
        current_prices = _lookup_current_sell_prices(tids)
        with get_db().connect("user") as conn:
            _ensure_ai_brief_history_schema(conn)
            for c in cards[:8]:
                if not isinstance(c, dict):
                    continue
                tid = int(c.get("typeId") or 0)
                base_p = current_prices.get(tid) if tid > 0 else None
                cat_str = str(c.get("category") or "研判")
                direction = _normalize_brief_direction(c.get("direction"), cat_str)
                conn.execute(
                    "INSERT INTO ai_brief_history"
                    "(created_at, scope, category, direction, title, type_id, item_name, base_price) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        now,
                        str(scope or "all"),
                        cat_str,
                        direction,
                        str(c.get("title") or ""),
                        tid,
                        str(c.get("itemName") or ""),
                        base_p,
                    ),
                )
            conn.commit()
    except Exception:
        log.debug("归档 AI 研判历史失败", exc_info=True)


def _fmt_brief_price(val: float | None) -> str:
    if val is None or val <= 0:
        return "—"
    abs_v = abs(val)
    if abs_v >= 1e9:
        return f"{val / 1e9:.2f}B"
    if abs_v >= 1e6:
        return f"{val / 1e6:.2f}M"
    if abs_v >= 1e3:
        return f"{val / 1e3:.1f}K"
    return f"{val:,.2f}"


def _parse_created_at_epoch(raw: str) -> float | None:
    """解析研判历史时间戳（支持 YYYY-MM-DD HH:MM / HH:MM:SS / ISO）。"""
    text = str(raw or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M"):
        try:
            return time.mktime(time.strptime(text[:19], fmt))
        except ValueError:
            continue
    return None


def _is_bearish_brief_category(category: str) -> bool:
    cat = str(category or "")
    return any(k in cat for k in ("止盈", "清仓", "风险", "减仓", "做空", "卖出"))


def _compute_ai_brief_history_stats(history: list[dict[str, Any]]) -> dict[str, Any]:
    """统计历史研判回测胜率与平均涨跌幅。"""
    total = len(history)
    hits = 0
    misses = 0
    observing = 0
    chg_values: list[float] = []
    for row in history:
        if not isinstance(row, dict):
            continue
        outcome = str(row.get("outcomeText") or row.get("verdictText") or "")
        if outcome == "命中":
            hits += 1
        elif outcome == "未命中":
            misses += 1
        elif outcome == "观察中":
            observing += 1
        chg_raw = row.get("chgValue")
        if isinstance(chg_raw, (int, float)):
            chg_values.append(float(chg_raw))
    judged = hits + misses
    win_rate_text = f"{(hits / judged * 100.0):.1f}%" if judged > 0 else "—"
    avg_chg_text = f"{(sum(chg_values) / len(chg_values)):+.2f}%" if chg_values else "—"
    return {
        "total": total,
        "judged": judged,
        "hits": hits,
        "misses": misses,
        "observing": observing,
        "winRateText": win_rate_text,
        "avgChgText": avg_chg_text,
    }


def _load_ai_brief_history(limit: int = 30) -> list[dict[str, Any]]:
    """读取最近研判卡片并与当前 market_prices.sell_price 对比回测（0 LLM token）。"""
    rows: list[Any] = []
    try:
        from services.database_manager import get_db

        with get_db().connect("user") as conn:
            _ensure_ai_brief_history_schema(conn)
            rows = conn.execute(
                "SELECT created_at, scope, category, direction, title, type_id, item_name, base_price "
                "FROM ai_brief_history ORDER BY id DESC LIMIT ?",
                (max(1, int(limit)),),
            ).fetchall()
    except Exception:
        log.debug("读取 AI 研判历史失败", exc_info=True)
        return []
    tids = [int(r[5] or 0) for r in rows]
    now_prices = _lookup_current_sell_prices(tids)
    now_ts = time.time()
    out: list[dict[str, Any]] = []
    for created_at, scope_raw, category, direction_raw, title, type_id, item_name, base_price in rows:
        tid = int(type_id or 0)
        created_str = str(created_at or "")
        scope_str = str(scope_raw or "")
        cat_str = str(category or "")
        dir_str = str(direction_raw or "").strip().lower()
        base_f = float(base_price) if (base_price is not None and float(base_price) > 0) else None
        now_f = now_prices.get(tid) if tid > 0 else None
        created_epoch = _parse_created_at_epoch(created_str)
        age_hours = (now_ts - created_epoch) / 3600.0 if created_epoch is not None else None
        chg_value: float | None = None

        if dir_str not in _VALID_BRIEF_DIRECTIONS:
            dir_str = "short" if _is_bearish_brief_category(cat_str) else "long"

        if base_f is not None and now_f is not None and base_f > 0:
            chg = (now_f - base_f) / base_f * 100.0
            chg_value = round(chg, 2)
            chg_text = f"{chg:+.2f}%"
            if age_hours is not None and age_hours < 24.0:
                outcome = "观察中"
                outcome_token = "TEXT_SECONDARY"
            elif dir_str in ("neutral", "arb"):
                outcome = "参考"
                outcome_token = "TEXT_SECONDARY"
            elif dir_str == "short":
                if chg < 0:
                    outcome = "命中"
                    outcome_token = "ACCENT_GREEN"
                elif chg > 0:
                    outcome = "未命中"
                    outcome_token = "ACCENT_RED"
                else:
                    outcome = "持平"
                    outcome_token = "TEXT_SECONDARY"
            else:
                if chg > 0:
                    outcome = "命中"
                    outcome_token = "ACCENT_GREEN"
                elif chg < 0:
                    outcome = "未命中"
                    outcome_token = "ACCENT_RED"
                else:
                    outcome = "持平"
                    outcome_token = "TEXT_SECONDARY"
            chg_token = outcome_token
        else:
            chg_text = "—"
            chg_token = "TEXT_SECONDARY"
            outcome = "观察中" if (age_hours is not None and age_hours < 24.0) else "待对比"
            outcome_token = "TEXT_SECONDARY"

        base_txt = _fmt_brief_price(base_f)
        now_txt = _fmt_brief_price(now_f)
        out.append(
            {
                "createdAt": created_str,
                "createdAtText": created_str,
                "scope": scope_str,
                "category": cat_str,
                "direction": dir_str,
                "directionText": cat_str,
                "title": str(title or ""),
                "itemName": str(item_name or ""),
                "typeId": tid,
                "basePriceText": base_txt,
                "recPriceText": base_txt,
                "nowPriceText": now_txt,
                "curPriceText": now_txt,
                "chgText": chg_text,
                "chgValue": chg_value,
                "actualChangeText": chg_text,
                "chgToken": chg_token,
                "outcomeToken": outcome_token,
                "verdictText": outcome,
                "outcomeText": outcome,
            }
        )
    return out


def _load_persisted_ai_briefs() -> dict[str, dict[str, Any]]:
    """从 market.db 的 ai_brief_cache 读取各范围最近一次 AI 投资研判（应用重启不空白）。"""
    out: dict[str, dict[str, Any]] = {}
    try:
        from services.database_manager import get_db

        db = get_db()
        if hasattr(db, "connect"):
            with db.connect("mkt") as conn:
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS ai_brief_cache ("
                    "scope TEXT PRIMARY KEY, payload_json TEXT NOT NULL, updated_at TEXT NOT NULL)"
                )
                rows = conn.execute("SELECT scope, payload_json FROM ai_brief_cache").fetchall()
        else:
            conn = db.get_connection("market")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS ai_brief_cache ("
                "scope TEXT PRIMARY KEY, payload_json TEXT NOT NULL, updated_at TEXT NOT NULL)"
            )
            rows = conn.execute("SELECT scope, payload_json FROM ai_brief_cache").fetchall()
        for row in rows:
            sc = str(row[0] or "").strip()
            raw = str(row[1] or "").strip()
            if not sc or not raw:
                continue
            try:
                data = json.loads(raw)
                if isinstance(data, dict):
                    out[sc] = data
            except Exception:
                log.warning("解析持久化 AI 研判 JSON 失败: scope=%s", sc, exc_info=True)
                continue
    except Exception:
        log.warning("读取持久化 AI 研判缓存失败", exc_info=True)
    return out


def _save_persisted_ai_brief(scope: str, entry: dict[str, Any]) -> None:
    """将最新一次 AI 投资研判按 scope 持久化到 market.db（可重建缓存表）。"""
    sc = str(scope or "market").strip() or "market"
    try:
        from services.database_manager import get_db

        db = get_db()
        if hasattr(db, "connect"):
            with db.connect("mkt") as conn:
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS ai_brief_cache ("
                    "scope TEXT PRIMARY KEY, payload_json TEXT NOT NULL, updated_at TEXT NOT NULL)"
                )
                conn.execute(
                    "INSERT OR REPLACE INTO ai_brief_cache (scope, payload_json, updated_at) VALUES (?, ?, ?)",
                    (sc, json.dumps(entry, ensure_ascii=False), str(entry.get("updated_at") or "")),
                )
                conn.commit()
        else:
            conn = db.get_connection("market")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS ai_brief_cache ("
                "scope TEXT PRIMARY KEY, payload_json TEXT NOT NULL, updated_at TEXT NOT NULL)"
            )
            conn.execute(
                "INSERT OR REPLACE INTO ai_brief_cache (scope, payload_json, updated_at) VALUES (?, ?, ?)",
                (sc, json.dumps(entry, ensure_ascii=False), str(entry.get("updated_at") or "")),
            )
            conn.commit()
    except Exception:
        log.warning("保存持久化 AI 研判缓存失败: scope=%s", sc, exc_info=True)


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


_NON_CHAT_MAX_TOKENS_CAP = 4096


def _non_chat_max_tokens(config: Any) -> int:
    raw = int(getattr(config, "max_tokens", 0) or _NON_CHAT_MAX_TOKENS_CAP)
    return min(raw, _NON_CHAT_MAX_TOKENS_CAP) if raw > 0 else _NON_CHAT_MAX_TOKENS_CAP


def _stream_or_chat(
    client: Any,
    messages: list[dict[str, Any]],
    *,
    max_tokens: int,
    cancel_event: threading.Event | None = None,
    tools: list[dict[str, Any]] | None = None,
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
    except (TypeError, ValueError):
        pass
    return chat_fn(messages, **chat_kwargs)


class _AiBriefWorker(QThread):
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
                pass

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
                client = AiClient(config)
                profile_line = _format_profile_for_prompt(self._profile) if self._profile else ""
                sys_prompt = (
                    "你是 EVE Online 工业与市场研判助手。只能基于用户提供的 JSON 本地快照进行分析，"
                    "严禁编造任何未出现在快照中的价格或数字。"
                    "单位口径：所有价差变动用 pp（百分点），涨跌幅用 %，货币统一用 ISK（未注明星域时默认 Jita 吉他市场）。"
                    + (f"\n{profile_line}\n" if profile_line else "\n")
                    + "请围绕 4 类可落地 EVE 工业动作输出：产线调仓(ACCENT_CYAN)、机库止盈/清仓(ACCENT_ORANGE)、低位建仓/囤货(ACCENT_GREEN)、周期套利窗口(ACCENT_PURPLE)。"
                    + "严禁空泛宏观废话，每条卡片必须给出明确的动作与快照数字依据。"
                    + "每条卡片的 typeId 必须从快照 candidates 列表中挑选（无具体标的则填 0）。"
                    + "请严格返回 JSON 对象，不要附加解释："
                    '{"summary":["一句话动作结论1",...],'
                    '"cards":[{"category":"产线调仓|机库止盈/清仓|低位建仓/囤货|周期套利窗口",'
                    '"categoryToken":"ACCENT_CYAN|ACCENT_ORANGE|ACCENT_GREEN|ACCENT_PURPLE",'
                    '"direction":"long|short|neutral|arb",'
                    '"typeId":0,"itemName":"","title":"动作标题",'
                    '"reason":"可操作理由与风险控制","evidence":"引用快照具体数字",'
                    '"actionHint":"具体执行动作",'
                    '"buyLine":0.0,"sellLine":0.0,"stopLoss":0.0,'
                    '"expectedRoiPct":0.0,"horizon":"1d|7d|30d","confidence":60,"riskLevel":"low|med|high"}]}'
                )
                user_msg = f"研判范围：{self._scope}\n本地市场快照：\n{json.dumps(snap, ensure_ascii=False)}"
                eff_max_tokens = _non_chat_max_tokens(config)
                eff_timeout = max(180.0, float(getattr(config, "timeout", 60.0) or 60.0))
                resp = _stream_or_chat(
                    client,
                    [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_msg}],
                    max_tokens=eff_max_tokens,
                    cancel_event=self._cancel_event,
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
                parsed = _parse_llm_brief_json(content, snapshot=snap, prev_cards=self._prev_cards)
                if parsed is not None:
                    summary, cards = parsed
                    label = str(getattr(config, "model", "") or getattr(config, "provider", "") or "").strip()
                    mode_label = f"AI 深度研判（{label}）" if label else "AI 深度研判"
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


class _AiInTabQaWorker(QThread):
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
                pass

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
                client = AiClient(config)
                eff_max_tokens = _non_chat_max_tokens(config)
                eff_timeout = max(180.0, float(getattr(config, "timeout", 60.0) or 60.0))
                profile_line = _format_profile_for_prompt(self._profile) if self._profile else ""
                sys_prompt = (
                    "你是 EVE Online 工业与市场策略分析助手。请仅基于下方提供的本地实时市场/机库快照与只读工具查询结果回答用户的策略问题，"
                    "严禁编造快照或工具结果中不存在的价格或数字。"
                    "单位口径：所有价差变动用 pp（百分点），涨跌幅用 %，货币统一用 ISK（未注明星域时默认 Jita 吉他市场）。"
                    "输出结构清晰的中文分析（分点结论 + 关键数据依据 + 风险提示）。"
                    + (("\n" + profile_line) if profile_line else "")
                )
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


class AiBridge(QObject):
    """AI 面板 + 对话的全局桥。"""

    chatOpenedChanged = Signal()
    openChatRequested = Signal()
    pendingImageChanged = Signal()
    proposalChanged = Signal()
    configuredChanged = Signal()
    busyChanged = Signal()
    refreshingChanged = Signal()
    statusTextChanged = Signal()
    usageTextChanged = Signal()
    messagesChanged = Signal()
    sessionsChanged = Signal()
    toolStepsChanged = Signal()
    contextPillsChanged = Signal()
    hangarChanged = Signal()
    appraisalChanged = Signal()
    startableChanged = Signal()
    blueprintsChanged = Signal()
    investmentChanged = Signal()
    aiBriefChanged = Signal()
    aiBriefHistoryChanged = Signal()
    inTabQaChanged = Signal()
    aiProfileChanged = Signal()
    drawerChanged = Signal()
    quickPromptsChanged = Signal()
    navigateRequested = Signal(str, "QVariantMap")  # type: ignore[arg-type]
    _domainEventTriggered = Signal(str)
    _refreshSucceeded = Signal(int, object)
    _refreshFailed = Signal(int, str)

    def __init__(self, shell: object | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._shell = shell
        self._chat_opened = False
        self._busy = False
        self._refreshing = False
        self._dirty = False
        self._refresh_seq = 0
        self._refresh_pool = QThreadPool.globalInstance()
        self._status_text = ""
        self._messages: list[dict[str, Any]] = _restore_history_messages()
        self._message_model = ChatMessageModel(self._messages, self)
        self._hangars: list[dict[str, Any]] = []
        self._hangar_index = 0
        self._drawer_expanded = False
        self._appraisal_summary: list[dict[str, Any]] = []
        self._appraisal_rows: list[dict[str, Any]] = []
        self._startable_rows: list[dict[str, Any]] = []
        self._blueprint_summary: dict[str, Any] = {}
        self._investment_rows: list[dict[str, Any]] = []
        self._ai_brief_busy = False
        self._ai_brief_stage = ""
        self._ai_brief_updated_at = ""
        self._ai_brief_scope = "market"
        self._ai_briefs_by_scope: dict[str, dict[str, Any]] = _load_persisted_ai_briefs()
        self._in_tab_qa_busy: bool = False
        self._in_tab_qa_cancelled: bool = False
        self._in_tab_qa_question: str = ""
        self._in_tab_qa_items: list[dict[str, Any]] = []
        self._in_tab_qa_worker: _AiInTabQaWorker | None = None
        self._retiring_workers: list[QThread] = []
        _init_brief = self._ai_briefs_by_scope.get("market") or {}
        self._ai_brief_updated_at = str(_init_brief.get("updated_at") or "")
        self._ai_brief_summary: list[str] = list(_init_brief.get("summary") or [])
        self._ai_brief_cards: list[dict[str, Any]] = list(_init_brief.get("cards") or [])
        self._ai_brief_history: list[dict[str, Any]] = []
        self._ai_brief_history_stats: dict[str, Any] = _compute_ai_brief_history_stats([])
        self._ai_brief_mode_label = str(_init_brief.get("mode_label") or _detect_ai_brief_mode_label())
        self._ai_brief_error = str(_init_brief.get("error") or "")
        self._ai_profile: dict[str, str] | None = None
        self._ai_brief_worker: _AiBriefWorker | None = None
        self._worker: _ChatWorker | None = None
        self._loaded = False
        self._pending_image = ""
        self._pending_image_path = ""
        self._last_proposal: dict[str, Any] = {}
        self._last_applied_action: dict[str, Any] = {}
        self._current_page_key = ""
        self._page_context = ""
        self._context_pills: list[dict[str, Any]] = []
        self._tool_steps: list[dict[str, Any]] = []
        self._applied_note = ""
        self._applied_proposal_ids: set[str] = set()
        # 35ms 流式帧合并缓冲
        self._stream_r_buf: list[str] = []
        self._stream_c_buf: list[str] = []
        self._stream_timer = QTimer(self)
        self._stream_timer.setSingleShot(True)
        self._stream_timer.setInterval(STREAM_COALESCE_MS)
        self._stream_timer.timeout.connect(self._flush_stream_buffer)

        self._event_unsubs: list[Any] = []
        self._domainEventTriggered.connect(self._on_domain_event)
        self._refreshSucceeded.connect(self._on_refresh_succeeded)
        self._refreshFailed.connect(self._on_refresh_failed)
        self._subscribe_domain_events()
        unsubs = self._event_unsubs
        self.destroyed.connect(lambda: [u() for u in unsubs])

    def _subscribe_domain_events(self) -> None:
        bus = get_event_bus()
        for event_name in (
            EVENT_HANGAR_CONFIG_CHANGED,
            EVENT_INVENTORY_CHANGED,
            EVENT_PLANS_CHANGED,
            EVENT_PRICES_UPDATED,
        ):
            self._event_unsubs.append(
                bus.subscribe(event_name, lambda _payload, ev=event_name: self._domainEventTriggered.emit(ev))  # type: ignore[misc]
            )

    @Slot(str)
    def _on_domain_event(self, event_name: str) -> None:
        if event_name == EVENT_HANGAR_CONFIG_CHANGED:
            self._reload_hangars()
        self.mark_dirty()
        self.refresh()

    def _retire_worker(self, worker: QThread) -> None:
        """保留已取消但仍在退出的 QThread 引用，直到 finished 再释放。"""
        if worker in self._retiring_workers:
            return
        self._retiring_workers.append(worker)

        def _cleanup(w: QThread = worker) -> None:
            if w in self._retiring_workers:
                self._retiring_workers.remove(w)
            w.deleteLater()

        worker.finished.connect(_cleanup)

    def shutdown(self) -> None:
        """取消领域事件订阅、停止流式定时器、中止在途对话线程并使后台刷新失效。"""
        self._refresh_seq += 1
        self._stream_timer.stop()
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.cancel()
            if worker.isRunning():
                worker.wait(1500)
            if not worker.isRunning():
                worker.deleteLater()
            else:
                worker.finished.connect(worker.deleteLater)
        brief_worker, self._ai_brief_worker = self._ai_brief_worker, None
        if brief_worker is not None:
            brief_worker.cancel()
            if brief_worker.isRunning():
                brief_worker.wait(1500)
            if not brief_worker.isRunning():
                brief_worker.deleteLater()
            else:
                brief_worker.finished.connect(brief_worker.deleteLater)
        self._ai_brief_busy = False
        self._ai_brief_stage = ""
        qa_worker, self._in_tab_qa_worker = self._in_tab_qa_worker, None
        if qa_worker is not None:
            qa_worker.cancel()
            if qa_worker.isRunning():
                qa_worker.wait(1500)
            if not qa_worker.isRunning():
                qa_worker.deleteLater()
            else:
                qa_worker.finished.connect(qa_worker.deleteLater)
        retiring, self._retiring_workers = self._retiring_workers, []
        for rw in retiring:
            if hasattr(rw, "cancel"):
                rw.cancel()
            if rw.isRunning():
                rw.wait(500)
            if not rw.isRunning():
                rw.deleteLater()
            else:
                rw.finished.connect(rw.deleteLater)
        self._in_tab_qa_busy = False
        self._in_tab_qa_question = ""
        while self._event_unsubs:
            unsub = self._event_unsubs.pop()
            unsub()

    # ── 提案与撤销 ──

    @Property("QVariantMap", notify=proposalChanged)  # type: ignore[arg-type]
    def lastProposal(self) -> dict[str, Any]:
        return self._last_proposal

    @Property(str, notify=proposalChanged)
    def proposalNote(self) -> str:
        return self._applied_note

    @Property(bool, notify=proposalChanged)
    def canUndoProposal(self) -> bool:
        return bool(self._last_applied_action.get("ids"))

    @staticmethod
    def _proposal_key(proposal: dict[str, Any]) -> str:
        if not proposal:
            return ""
        pid = str(proposal.get("proposal_id") or "").strip()
        if pid:
            return pid
        raw = json.dumps(
            {
                "kind": proposal.get("kind"),
                "hangar_id": proposal.get("hangar_id"),
                "title": proposal.get("title"),
                "items": proposal.get("items"),
            },
            sort_keys=True,
            ensure_ascii=False,
            default=str,
        )
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]

    def _is_applied(self, pid: str) -> bool:
        if not pid:
            return False
        if pid in self._applied_proposal_ids:
            return True
        try:
            if ai_chat_store.is_proposal_applied(pid):
                self._applied_proposal_ids.add(pid)
                return True
        except Exception:
            pass
        return False

    @Slot("QVariantList", result=str)
    def applyProposal(self, indices: list[Any]) -> str:
        """兼容 1 参数签名：将勾选的提案项落库（生产计划或关注列表）。"""
        return self.applyProposalWithOverrides(indices, {})

    @Slot("QVariantList", "QVariantMap", result=str)
    def applyProposalWithOverrides(self, indices: list[Any], overrides: dict[str, Any]) -> str:
        """把勾选的提案项落库，支持卡片内微调的 runs/parallels 覆盖值与持久化幂等。"""
        from services import plan_service, watchlist_manager
        from services.ai_proposals import plan_rows, watchlist_rows

        if not self._last_proposal or not self._last_proposal.get("items"):
            self._applied_note = "没有可应用的提案"
            self.proposalChanged.emit()
            return self._applied_note

        kind = str(self._last_proposal.get("kind") or "")
        if kind not in ("build", "watchlist"):
            self._applied_note = "该提案仅支持复制，不能直接落库"
            self.proposalChanged.emit()
            return self._applied_note

        pid = self._proposal_key(self._last_proposal)
        if self._is_applied(pid):
            self._applied_note = "该提案已应用，勿重复提交"
            self.proposalChanged.emit()
            return self._applied_note

        int_indices = [int(i) for i in indices]
        if kind == "watchlist":
            rows = watchlist_rows(self._last_proposal, int_indices)
            if not rows:
                self._applied_note = "没有选中任何条目"
                self.proposalChanged.emit()
                return self._applied_note
            inserted_ids: list[int] = []
            try:
                for row in rows:
                    wid = watchlist_manager.add_to_watchlist(
                        type_id=int(row["type_id"]),
                        region_id=int(row["region_id"]),
                        note=str(row.get("note") or ""),
                        buy_threshold=row.get("buy_threshold"),
                        sell_threshold=row.get("sell_threshold"),
                    )
                    if wid:
                        inserted_ids.append(int(wid))
            except Exception as exc:
                log.exception("应用 AI 关注提案失败")
                self._applied_note = f"写入失败（{type(exc).__name__}），看日志"
                self.proposalChanged.emit()
                return self._applied_note
            if pid:
                self._applied_proposal_ids.add(pid)
                ai_chat_store.mark_proposal_applied(pid)
            self._last_applied_action = {"pid": pid, "kind": "watchlist", "ids": inserted_ids}
            self._applied_note = f"已加入 {len(inserted_ids)} 项到市场关注"
            self.proposalChanged.emit()
            self._status_text = self._applied_note
            self.statusTextChanged.emit()
            if inserted_ids:
                get_event_bus().publish(EVENT_WATCHLIST_CHANGED, {"source": "ai_proposal", "count": len(inserted_ids)})
            return self._applied_note

        # kind == "build"
        parsed_overrides: dict[int, dict[str, Any]] = {}
        if isinstance(overrides, dict):
            for k, v in overrides.items():
                try:
                    if isinstance(v, dict):
                        parsed_overrides[int(k)] = v
                except (TypeError, ValueError):
                    continue

        rows = plan_rows(self._last_proposal, int_indices, overrides=parsed_overrides)
        if not rows:
            self._applied_note = "没有选中任何条目"
            self.proposalChanged.emit()
            return self._applied_note
        try:
            ids = plan_service.insert_plans_batch(rows, auto_bind=True)
        except Exception as exc:
            log.exception("应用 AI 提案失败")
            self._applied_note = f"写入失败（{type(exc).__name__}），看日志"
            self.proposalChanged.emit()
            return self._applied_note
        if pid:
            self._applied_proposal_ids.add(pid)
            ai_chat_store.mark_proposal_applied(pid)
        self._last_applied_action = {"pid": pid, "kind": "build", "ids": list(ids)}
        self._applied_note = f"已新增 {len(ids)} 条计划：" + " ".join(f"#{i}" for i in ids)
        self.proposalChanged.emit()
        self._status_text = self._applied_note
        self.statusTextChanged.emit()
        if ids:
            get_event_bus().publish(EVENT_PLANS_CHANGED, {"source": "ai_proposal", "count": len(ids)})
        return self._applied_note

    @Slot(result=str)
    def undoLastProposal(self) -> str:
        """撤销最近一次已应用的提案（删除刚插入的计划或关注项）。"""
        from core.container import get_container
        from services import watchlist_manager

        action = self._last_applied_action
        ids = list(action.get("ids") or [])
        kind = str(action.get("kind") or "")
        pid = str(action.get("pid") or "")
        if not ids:
            return "没有可撤销的提案操作"
        removed = 0
        try:
            if kind == "build":
                removed = int(get_container().plan_repo.delete_many([int(plan_id) for plan_id in ids]))
                get_event_bus().publish(EVENT_PLANS_CHANGED, {"source": "ai_proposal_undo", "count": removed})
            elif kind == "watchlist":
                for wid in ids:
                    if watchlist_manager.remove_from_watchlist(int(wid)):
                        removed += 1
                get_event_bus().publish(EVENT_WATCHLIST_CHANGED, {"source": "ai_proposal_undo", "count": removed})
        except Exception as exc:
            log.exception("撤销 AI 提案失败")
            self._applied_note = f"撤销失败（{type(exc).__name__}）"
            self.proposalChanged.emit()
            return self._applied_note

        if pid:
            self._applied_proposal_ids.discard(pid)
            ai_chat_store.unmark_proposal_applied(pid)
        self._last_applied_action = {}
        self._applied_note = f"已撤销刚刚写入的 {removed} 条记录"
        self.proposalChanged.emit()
        self._status_text = self._applied_note
        self.statusTextChanged.emit()
        return self._applied_note

    @Slot()
    def dismissProposal(self) -> None:
        if not self._last_proposal and not self._applied_note:
            return
        self._last_proposal = {}
        self._applied_note = ""
        self._last_applied_action = {}
        self.proposalChanged.emit()

    @Slot(result=str)
    def copyProposalMultibuy(self) -> str:
        from PySide6.QtGui import QGuiApplication

        from services import ai_proposals

        formatter = getattr(ai_proposals, "format_purchase_multibuy", None)
        if callable(formatter):
            text = str(formatter(self._last_proposal.get("items") or []) or "")
        else:
            items = self._last_proposal.get("items") or []
            text = "\n".join(
                f"{item.get('name', '')} {int(item.get('runs') or 0)}"
                for item in items
                if item.get("name") and int(item.get("runs") or 0) > 0
            )
        if not text:
            self._status_text = "没有可复制的采购条目"
            self.statusTextChanged.emit()
            return ""
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text)
        self._status_text = "已复制 Multibuy 清单到剪贴板"
        self.statusTextChanged.emit()
        return text

    # ── 图片附件 ──

    @Property(bool, notify=pendingImageChanged)
    def hasPendingImage(self) -> bool:
        return bool(self._pending_image)

    @Property(str, notify=pendingImageChanged)
    def pendingImagePath(self) -> str:
        return self._pending_image_path

    @Property(bool, notify=configuredChanged)
    def imageSupported(self) -> bool:
        return ai_settings.load_ai_config().supports_image

    @Slot(str, result=str)
    def attachImage(self, path: str) -> str:
        from services import ai_image

        if not ai_settings.load_ai_config().supports_image:
            return "当前模型未开启图片输入：系统设置 → AI → 勾选「支持图片」，或换一个多模态模型"
        url = ai_image.from_file(path or "")
        if not url:
            return "这张图片读不了（格式不支持，或超过 10 MB / 1600 万像素）"
        self._pending_image = url
        self._pending_image_path = path
        self.pendingImageChanged.emit()
        return ""

    @Slot(result=bool)
    def hasClipboardImage(self) -> bool:
        from PySide6.QtGui import QGuiApplication

        clipboard = QGuiApplication.clipboard()
        if clipboard is None:
            return False
        image = clipboard.image()
        return bool(image is not None and not image.isNull())

    @Slot(result=str)
    def pasteImage(self) -> str:
        from PySide6.QtCore import QBuffer, QIODevice
        from PySide6.QtGui import QGuiApplication

        from services import ai_image

        if not ai_settings.load_ai_config().supports_image:
            message = "当前模型未开启图片输入：系统设置 → AI → 勾选「支持图片」"
            self._status_text = message
            self.statusTextChanged.emit()
            return message
        clipboard = QGuiApplication.clipboard()
        image = clipboard.image() if clipboard is not None else None
        if image is None or image.isNull():
            message = "剪贴板里没有图片"
            self._status_text = message
            self.statusTextChanged.emit()
            return message
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, b"PNG")
        url = ai_image.from_bytes(bytes(buffer.data().data()))
        if not url:
            message = "这张图片读不了（超过 10 MB / 1600 万像素）"
            self._status_text = message
            self.statusTextChanged.emit()
            return message
        self._pending_image = url
        self._pending_image_path = ""
        self.pendingImageChanged.emit()
        self._status_text = "已从剪贴板附图"
        self.statusTextChanged.emit()
        return ""

    @Slot(str, result=str)
    def pickImage(self, parent_hint: str = "") -> str:
        from PySide6.QtWidgets import QApplication

        from ui_qml.file_dialogs import get_open_filename

        parent = QApplication.activeWindow()
        path = get_open_filename(parent, "选择要发给 AI 的图片", "图片 (*.png *.jpg *.jpeg *.webp *.gif)")
        if not path:
            return ""
        error = self.attachImage(path)
        if error:
            self._status_text = error
            self.statusTextChanged.emit()
            return error
        self._status_text = ""
        self.statusTextChanged.emit()
        return ""

    @Slot()
    def clearImage(self) -> None:
        self._pending_image = ""
        self._pending_image_path = ""
        self.pendingImageChanged.emit()

    # ── 跨页 @ 上下文胶囊 & 证据跳转 ──

    @Property(list, notify=contextPillsChanged)
    def contextPills(self) -> list[dict[str, Any]]:
        return list(self._context_pills)

    @Slot(str, str, "QVariantMap")
    def addContextPill(self, kind: str, label: str, data: dict[str, Any]) -> None:
        clean_label = _sanitize_text(label, 80, single_line=True)
        if not clean_label:
            return
        pill = {
            "kind": _sanitize_text(kind or "item", 32, single_line=True),
            "label": clean_label,
            "data": dict(data or {}),
        }
        # 去重
        for existing in self._context_pills:
            if existing["kind"] == pill["kind"] and existing["label"] == pill["label"]:
                return
        self._context_pills = [*self._context_pills[-7:], pill]
        self.contextPillsChanged.emit()

    @Slot(int)
    def removeContextPill(self, index: int) -> None:
        if 0 <= index < len(self._context_pills):
            self._context_pills = [p for i, p in enumerate(self._context_pills) if i != index]
            self.contextPillsChanged.emit()

    @Slot()
    def clearContextPills(self) -> None:
        if self._context_pills:
            self._context_pills = []
            self.contextPillsChanged.emit()

    @Slot(str, str, "QVariantMap", str)
    def askAboutEntity(self, kind: str, label: str, data: dict[str, Any], prompt: str = "") -> None:
        """从业务页面（库存/计划/市场行）一键呼出 AI 侧栏并携带实体上下文提问。"""
        self.addContextPill(kind, label, data)
        self.openChat()
        if prompt and prompt.strip() and not self._busy and self.configured:
            self.send(prompt.strip())

    @Slot(str)
    @Slot(str, str)
    def askWithContext(self, prompt: str, context_summary: str = "") -> None:
        """从大盘等业务面板一键唤起右下角 AI 对话并携带紧凑上下文。"""
        clean_prompt = _sanitize_text(prompt, MAX_USER_INPUT_CHARS)
        clean_context = _sanitize_text(context_summary, MAX_PAGE_CONTEXT_CHARS, single_line=True)
        if clean_context:
            base = self._page_context.split(" | ")[0] if self._page_context else ""
            if base and base not in clean_context:
                combined = f"{base} | {clean_context}"
            else:
                combined = clean_context
            self._page_context = _sanitize_text(combined, MAX_PAGE_CONTEXT_CHARS, single_line=True)
        self.openChat()
        self.openChatRequested.emit()
        if clean_prompt:
            if clean_context:
                message = _sanitize_text(f"[当前大盘上下文] {clean_context}\n{clean_prompt}", MAX_USER_INPUT_CHARS)
            else:
                message = clean_prompt
            self.send(message)

    @Slot(str)
    def openEvidence(self, tool_name: str) -> None:
        """点击证据芯片跳转到对应业务页面。"""
        page = _route_for_tool(tool_name)
        if page:
            self.navigateRequested.emit(page, {"source": "ai_evidence", "tool": str(tool_name)})

    @Slot(str)
    def navigateTo(self, page_key: str) -> None:
        key = _sanitize_text(page_key, 40, single_line=True)
        if key in _PAGE_CONTEXT_WHITELIST:
            self.navigateRequested.emit(key, {"source": "ai_action"})

    # ── 多会话管理 ──

    @Property(list, notify=sessionsChanged)
    def sessions(self) -> list[dict[str, Any]]:
        try:
            return ai_chat_store.list_sessions()
        except Exception:
            return []

    @Property(str, notify=sessionsChanged)
    def activeSessionId(self) -> str:
        for s in ai_chat_store.list_sessions():
            if s.get("active"):
                return str(s.get("id") or "")
        return ""

    @Property(str, notify=sessionsChanged)
    def activeSessionTitle(self) -> str:
        for s in ai_chat_store.list_sessions():
            if s.get("active"):
                return str(s.get("title") or "新对话")
        return "新对话"

    @Slot(result=str)
    def newSession(self) -> str:
        if self._busy or self._worker is not None:
            self._detach_active_worker()
        session = ai_chat_store.create_session()
        self._reload_active_session_messages()
        self.sessionsChanged.emit()
        return str(session.get("id") or "")

    @Slot(str)
    def switchSession(self, session_id: str) -> None:
        if self._busy or self._worker is not None:
            self._detach_active_worker()
        if ai_chat_store.switch_session(str(session_id or "")):
            self._reload_active_session_messages()
            self.sessionsChanged.emit()

    @Slot(str, str)
    def renameSession(self, session_id: str, title: str) -> None:
        if ai_chat_store.rename_session(str(session_id or ""), str(title or "")):
            self.sessionsChanged.emit()

    @Slot(str)
    def deleteSession(self, session_id: str) -> None:
        if self._busy or self._worker is not None:
            self._detach_active_worker()
        if ai_chat_store.delete_session(str(session_id or "")):
            self._reload_active_session_messages()
            self.sessionsChanged.emit()

    @Slot(str, result=list)
    def searchSessions(self, keyword: str) -> list[dict[str, Any]]:
        return ai_chat_store.search_sessions(str(keyword or ""))

    @Slot(result=str)
    def exportMarkdown(self) -> str:
        from PySide6.QtGui import QGuiApplication

        md = ai_chat_store.export_session_markdown()
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None and md:
            clipboard.setText(md)
            self._status_text = "已复制当前对话 Markdown 到剪贴板"
            self.statusTextChanged.emit()
        return md

    def _reload_active_session_messages(self) -> None:
        self._messages = _restore_history_messages()
        self._message_model.reset_messages(self._messages)
        self._last_proposal = {}
        self._applied_note = ""
        self._last_applied_action = {}
        self._tool_steps = []
        self.messagesChanged.emit()
        self.proposalChanged.emit()
        self.toolStepsChanged.emit()

    # ── 基础属性 ──

    @Property(QObject, constant=True)
    def messageModel(self) -> ChatMessageModel:
        """增量式消息模型，供 QML ListView O(1) 刷新。"""
        return self._message_model

    @Property(list, notify=toolStepsChanged)
    def toolSteps(self) -> list[dict[str, Any]]:
        return list(self._tool_steps)

    @Property(bool, notify=chatOpenedChanged)
    def chatOpened(self) -> bool:
        return self._chat_opened

    @chatOpened.setter  # type: ignore[no-redef]
    def chatOpened(self, value: bool) -> None:
        self._set_chat_opened(value)

    def _set_chat_opened(self, value: bool) -> None:
        if bool(value) != self._chat_opened:
            self._chat_opened = bool(value)
            self.chatOpenedChanged.emit()

    @Property(bool, notify=configuredChanged)
    def configured(self) -> bool:
        return ai_settings.is_configured()

    @Property(bool, notify=busyChanged)
    def busy(self) -> bool:
        return self._busy

    @Property(bool, notify=refreshingChanged)
    def refreshing(self) -> bool:
        return self._refreshing

    def _set_refreshing(self, value: bool) -> None:
        if bool(value) != self._refreshing:
            self._refreshing = bool(value)
            self.refreshingChanged.emit()

    @Property(str, notify=statusTextChanged)
    def statusText(self) -> str:
        return self._status_text

    @Property(str, notify=usageTextChanged)
    def usageText(self) -> str:
        return ai_chat_store.usage_text()

    @Property(list, notify=messagesChanged)
    def messages(self) -> list[dict[str, Any]]:
        return self._messages

    @Property(list, notify=hangarChanged)
    def hangarNames(self) -> list[str]:
        self._ensure_hangars()
        return [str(h.get("name") or "") for h in self._hangars]

    @Property(int, notify=hangarChanged)
    def hangarIndex(self) -> int:
        return self._hangar_index

    @Property(bool, notify=drawerChanged)
    def drawerExpanded(self) -> bool:
        return self._drawer_expanded

    @drawerExpanded.setter  # type: ignore[no-redef]
    def drawerExpanded(self, value: bool) -> None:
        self._set_drawer_expanded(value)

    def _set_drawer_expanded(self, value: bool) -> None:
        if bool(value) != self._drawer_expanded:
            self._drawer_expanded = bool(value)
            self.drawerChanged.emit()

    @Property(list, notify=appraisalChanged)
    def appraisalSummary(self) -> list[dict[str, Any]]:
        return self._appraisal_summary

    @Property(list, notify=appraisalChanged)
    def appraisalRows(self) -> list[dict[str, Any]]:
        return self._appraisal_rows

    @Property(list, notify=startableChanged)
    def startableRows(self) -> list[dict[str, Any]]:
        return self._startable_rows

    @Property("QVariantMap", notify=blueprintsChanged)  # type: ignore[arg-type]
    def blueprintSummary(self) -> dict[str, Any]:
        return self._blueprint_summary

    @Property(list, notify=investmentChanged)
    def investmentRows(self) -> list[dict[str, Any]]:
        return self._investment_rows

    @Property(bool, notify=aiBriefChanged)
    def aiBriefBusy(self) -> bool:
        return self._ai_brief_busy

    @Property(str, notify=aiBriefChanged)
    def aiBriefUpdatedAt(self) -> str:
        return self._ai_brief_updated_at

    @Property(str, notify=aiBriefChanged)
    def aiBriefScope(self) -> str:
        return self._ai_brief_scope

    @Property("QVariantList", notify=aiBriefChanged)  # type: ignore[arg-type]
    def aiBriefSummary(self) -> list[str]:
        return list(self._ai_brief_summary)

    @Property("QVariantList", notify=aiBriefChanged)  # type: ignore[arg-type]
    def aiBriefCards(self) -> list[dict[str, Any]]:
        return list(self._ai_brief_cards)

    @Property(str, notify=aiBriefChanged)
    def aiBriefModeLabel(self) -> str:
        if not self._ai_brief_updated_at:
            return _detect_ai_brief_mode_label()
        return self._ai_brief_mode_label

    @Property(str, notify=aiBriefChanged)
    def aiBriefError(self) -> str:
        return self._ai_brief_error

    @Property(str, notify=aiBriefChanged)
    def aiBriefStage(self) -> str:
        return self._ai_brief_stage

    @Property("QVariantList", notify=aiBriefHistoryChanged)  # type: ignore[arg-type]
    def aiBriefHistory(self) -> list[dict[str, Any]]:
        return list(self._ai_brief_history)

    @Property("QVariantMap", notify=aiBriefHistoryChanged)  # type: ignore[arg-type]
    def aiBriefHistoryStats(self) -> dict[str, Any]:
        return dict(self._ai_brief_history_stats)

    @Slot()
    def refreshAiBriefHistory(self) -> None:
        """读取历史研判卡片并与当前 market_prices.sell_price 对比回测（0 LLM token）。"""
        self._ai_brief_history = _load_ai_brief_history()
        self._ai_brief_history_stats = _compute_ai_brief_history_stats(self._ai_brief_history)
        self.aiBriefHistoryChanged.emit()
        self.aiBriefChanged.emit()

    @Slot()
    def dismissAiBriefError(self) -> None:
        """清除当前 AI 研判错误提示。"""
        cached = self._ai_briefs_by_scope.get(self._ai_brief_scope)
        had_cached_err = isinstance(cached, dict) and bool(cached.get("error"))
        if not self._ai_brief_error and not had_cached_err:
            return
        self._ai_brief_error = ""
        if isinstance(cached, dict):
            cached["error"] = ""
        self.aiBriefChanged.emit()

    def _get_ai_profile(self) -> dict[str, str]:
        if self._ai_profile is None:
            self._ai_profile = _load_ai_trading_profile()
        return self._ai_profile

    @Property(str, notify=aiProfileChanged)
    def aiProfileCapital(self) -> str:
        return str(self._get_ai_profile().get("capital") or _DEFAULT_PROFILE_CAPITAL)

    @Property(str, notify=aiProfileChanged)
    def aiProfileFocus(self) -> str:
        return str(self._get_ai_profile().get("focus") or _DEFAULT_PROFILE_FOCUS)

    @Property(str, notify=aiProfileChanged)
    def aiProfileRisk(self) -> str:
        return str(self._get_ai_profile().get("risk") or _DEFAULT_PROFILE_RISK)

    @Slot(str, str, str)
    def saveAiTradingProfile(self, capital: str, focus: str, risk: str) -> None:
        """保存用户交易画像（资金规模 / 关注方向 / 风险偏好）到 user.db（自动映射旧枚举）。"""
        cap = _normalize_profile_capital(capital)
        foc = _normalize_profile_focus(focus)
        rsk = _normalize_profile_risk(risk)
        self._ai_profile = {"capital": cap, "focus": foc, "risk": rsk}
        _save_ai_trading_profile(cap, foc, rsk)
        self.aiProfileChanged.emit()

    @Slot(str)
    def generateAiMarketBrief(self, scope: str = "all") -> None:
        """在后台线程生成 AI 市场简报/投资研判并缓存（切页不会重复调用 LLM）。"""
        if self._ai_brief_busy:
            return
        sc = str(scope or "all").strip() or "all"
        self._ai_brief_scope = sc
        self._ai_brief_busy = True
        self._ai_brief_stage = "正在采集市场快照…"
        self._ai_brief_error = ""
        self.aiBriefChanged.emit()

        prev_entry = self._ai_briefs_by_scope.get(sc) or {}
        prev_cards = list(prev_entry.get("cards") or [])
        worker = _AiBriefWorker(sc, self, profile=self._get_ai_profile(), prev_cards=prev_cards)
        self._ai_brief_worker = worker
        worker.progress_stage.connect(self._on_ai_brief_stage)
        worker.cancelled.connect(self._on_ai_brief_cancelled)
        worker.finished_ok.connect(self._on_ai_brief_ready)
        worker.start()

    @Slot()
    def cancelMarketBrief(self) -> None:
        """协作取消当前正在运行的 AI 市场研判任务。"""
        worker, self._ai_brief_worker = self._ai_brief_worker, None
        if worker is not None:
            worker.cancel()
            if worker.isRunning():
                self._retire_worker(worker)
            else:
                worker.deleteLater()
        if self._ai_brief_busy or self._ai_brief_stage:
            self._ai_brief_busy = False
            self._ai_brief_stage = ""
            self.aiBriefChanged.emit()

    @Slot(str)
    def _on_ai_brief_stage(self, stage_text: str) -> None:
        sender = self.sender()
        if sender is not None and sender is not self._ai_brief_worker:
            return
        self._ai_brief_stage = str(stage_text or "")
        self.aiBriefChanged.emit()

    @Slot()
    def _on_ai_brief_cancelled(self) -> None:
        worker = self.sender()
        if worker is not None and worker is not self._ai_brief_worker:
            return
        if worker is self._ai_brief_worker:
            self._ai_brief_worker = None
            if worker is not None:
                worker.deleteLater()
        if self._ai_brief_busy or self._ai_brief_stage:
            self._ai_brief_busy = False
            self._ai_brief_stage = ""
            self.aiBriefChanged.emit()

    @Slot(str)
    def selectAiBriefScope(self, scope: str) -> None:
        """切换 AI 投资研判范围（综合大盘 / 我的关注 / 我的机库与产线），即时恢复对应范围缓存。"""
        sc = str(scope or "market").strip() or "market"
        self._ai_brief_scope = sc
        cached = self._ai_briefs_by_scope.get(sc)
        if isinstance(cached, dict):
            self._ai_brief_updated_at = str(cached.get("updated_at") or "")
            self._ai_brief_summary = list(cached.get("summary") or [])
            self._ai_brief_cards = list(cached.get("cards") or [])
            self._ai_brief_mode_label = str(cached.get("mode_label") or _detect_ai_brief_mode_label())
            self._ai_brief_error = str(cached.get("error") or "")
        else:
            self._ai_brief_updated_at = ""
            self._ai_brief_summary = []
            self._ai_brief_cards = []
            self._ai_brief_mode_label = _detect_ai_brief_mode_label()
            self._ai_brief_error = ""
        self.aiBriefChanged.emit()

    @Slot(dict)
    def _on_ai_brief_ready(self, payload: dict[str, Any]) -> None:
        sender = self.sender()
        if sender is not None and sender is not self._ai_brief_worker:
            return
        worker, self._ai_brief_worker = self._ai_brief_worker, None
        if worker is not None:
            worker.deleteLater()
        self._ai_brief_busy = False
        self._ai_brief_stage = ""
        sc = str(payload.get("scope") or self._ai_brief_scope)
        entry = {
            "scope": sc,
            "updated_at": str(payload.get("updated_at") or ""),
            "summary": list(payload.get("summary") or []),
            "cards": list(payload.get("cards") or []),
            "mode_label": str(payload.get("mode_label") or _detect_ai_brief_mode_label()),
            "error": str(payload.get("error") or ""),
        }
        # 始终按 scope 写入缓存，但仅当仍在当前展示 scope 时更新展示字段（防止切页竞态串台）
        self._ai_briefs_by_scope[sc] = entry
        if sc == self._ai_brief_scope:
            self._ai_brief_updated_at = entry["updated_at"]
            self._ai_brief_summary = list(entry["summary"])
            self._ai_brief_cards = list(entry["cards"])
            self._ai_brief_mode_label = entry["mode_label"]
            self._ai_brief_error = entry["error"]
        if "history" in payload and isinstance(payload["history"], list):
            self._ai_brief_history = list(payload["history"])
            stats = payload.get("history_stats")
            self._ai_brief_history_stats = (
                dict(stats) if isinstance(stats, dict) else _compute_ai_brief_history_stats(self._ai_brief_history)
            )
            self.aiBriefHistoryChanged.emit()
        if int(payload.get("prompt_tokens") or 0) > 0 or int(payload.get("completion_tokens") or 0) > 0:
            self.usageTextChanged.emit()
        self.aiBriefChanged.emit()

    @Property(bool, notify=inTabQaChanged)
    def inTabQaBusy(self) -> bool:
        return bool(self._in_tab_qa_busy)

    @Property(str, notify=inTabQaChanged)
    def inTabQaQuestion(self) -> str:
        return str(self._in_tab_qa_question)

    @Property("QVariantList", notify=inTabQaChanged)
    def inTabQaItems(self) -> list[dict[str, Any]]:
        return list(self._in_tab_qa_items)

    @Slot(str, str)
    def askStrategyInTab(self, prompt_text: str, scope: str = "market") -> None:
        """在当前「AI 投资建议」标签页内直接生成策略追问结果（不强开右侧 AI 抽屉）。"""
        clean = _sanitize_text(prompt_text, MAX_USER_INPUT_CHARS)
        if not clean or self._in_tab_qa_busy:
            return
        self._in_tab_qa_busy = True
        self._in_tab_qa_question = clean
        self.inTabQaChanged.emit()
        self._in_tab_qa_cancelled = False
        worker = _AiInTabQaWorker(clean, scope or self._ai_brief_scope, self, profile=self._get_ai_profile())
        self._in_tab_qa_worker = worker
        worker.finished_ok.connect(self._on_in_tab_qa_ready)
        worker.cancelled.connect(self._on_in_tab_qa_cancelled)
        worker.start()

    @Slot()
    def cancelInTabQa(self) -> None:
        """协作取消当前进行中的页内 AI 策略追问。"""
        self._in_tab_qa_cancelled = True
        worker, self._in_tab_qa_worker = self._in_tab_qa_worker, None
        if worker is not None:
            worker.cancel()
            if worker.isRunning():
                self._retire_worker(worker)
            else:
                worker.deleteLater()
        if self._in_tab_qa_busy:
            self._in_tab_qa_busy = False
            self._in_tab_qa_question = ""
            self.inTabQaChanged.emit()

    @Slot()
    def _on_in_tab_qa_cancelled(self) -> None:
        sender = self.sender()
        if sender is not None and sender is not self._in_tab_qa_worker:
            return
        worker, self._in_tab_qa_worker = self._in_tab_qa_worker, None
        if worker is not None:
            worker.deleteLater()
        self._in_tab_qa_busy = False
        self._in_tab_qa_question = ""
        self.inTabQaChanged.emit()

    @Slot(dict)
    def _on_in_tab_qa_ready(self, payload: dict[str, Any]) -> None:
        sender = self.sender()
        if sender is not None and sender is not self._in_tab_qa_worker:
            return
        worker, self._in_tab_qa_worker = self._in_tab_qa_worker, None
        if worker is not None:
            worker.deleteLater()
        if self._in_tab_qa_cancelled:
            self._in_tab_qa_busy = False
            self._in_tab_qa_question = ""
            self.inTabQaChanged.emit()
            return
        self._in_tab_qa_busy = False
        self._in_tab_qa_question = ""
        elapsed_ms = int(payload.get("elapsed_ms") or 0)
        item = {
            "question": str(payload.get("question") or ""),
            "answer": str(payload.get("answer") or ""),
            "scope": str(payload.get("scope") or "market"),
            "time": str(payload.get("time") or ""),
            "mode": str(payload.get("mode") or ""),
            "elapsedMs": elapsed_ms,
            "elapsedText": f"{elapsed_ms / 1000.0:.1f}s" if elapsed_ms > 0 else "",
            "usedTools": list(payload.get("used_tools") or []),
        }
        self._in_tab_qa_items = [item] + self._in_tab_qa_items[:9]
        if int(payload.get("prompt_tokens") or 0) > 0 or int(payload.get("completion_tokens") or 0) > 0:
            self.usageTextChanged.emit()
        self.inTabQaChanged.emit()

    @Slot(int, str, float, float)
    def proposeWatchlistFromCard(
        self, type_id: int, item_name: str, buy_line: float = 0.0, sell_line: float = 0.0
    ) -> None:
        """从 AI 研判卡片一键生成关注预警提案并打开右侧抽屉待用户确认（AI 严格只读）。"""
        import math

        from services.ai_proposals import build_watchlist_proposal

        tid = int(type_id or 0)
        if tid <= 0:
            return
        name = str(item_name or tid).strip() or str(tid)
        buy_v = (
            float(buy_line)
            if (buy_line is not None and math.isfinite(float(buy_line)) and float(buy_line) > 0)
            else None
        )
        sell_v = (
            float(sell_line)
            if (sell_line is not None and math.isfinite(float(sell_line)) and float(sell_line) > 0)
            else None
        )
        proposal = build_watchlist_proposal(
            [
                {
                    "type_id": tid,
                    "name": name,
                    "buy_threshold": buy_v,
                    "sell_threshold": sell_v,
                    "note": "来自 AI 投研卡片建议",
                }
            ],
            title=f"AI 投研预警提案：{name}",
        )
        self._last_proposal = proposal
        self._applied_note = ""
        self.proposalChanged.emit()
        if not self._chat_opened:
            self.openChat()
        else:
            self.openChatRequested.emit()

    @Slot(int, str, int)
    def proposeBuildFromCard(self, type_id: int, item_name: str, runs: int = 1) -> None:
        """从 AI 研判卡片一键生成制造计划提案并打开右侧抽屉待用户确认（AI 严格只读）。"""
        from services.ai_proposals import build_proposal

        tid = int(type_id or 0)
        if tid <= 0:
            return
        name = str(item_name or tid).strip() or str(tid)
        safe_runs = max(1, int(runs or 1))
        hangar_id = int(self._current_hangar_id() or 0)
        bp_id = 0
        try:
            from services import bom_cost_engine
            from services.database_manager import get_db

            with get_db().connect("bp", "ref") as conn:
                bp_map = bom_cost_engine.batch_load_blueprint_products(conn, [tid])
                if tid in bp_map:
                    bp_id = int(bp_map[tid][0])
        except Exception:
            log.debug("proposeBuildFromCard 查询蓝图失败: type_id=%s", tid, exc_info=True)
            bp_id = 0
        proposal = build_proposal(
            [
                {
                    "product_type_id": tid,
                    "product_name": name,
                    "blueprint_type_id": bp_id,
                    "runs": safe_runs,
                    "material_count": 0,
                    "missing": [],
                }
            ],
            hangar_id=hangar_id,
            limit=1,
        )
        proposal["title"] = f"AI 投研制造草案：{name} × {safe_runs}"
        self._last_proposal = proposal
        self._applied_note = ""
        self.proposalChanged.emit()
        if not self._chat_opened:
            self.openChat()
        else:
            self.openChatRequested.emit()

    @Slot()
    def clearInTabQa(self) -> None:
        self._in_tab_qa_items = []
        self.inTabQaChanged.emit()

    @Slot(str, str)
    def continueInDrawer(self, question: str, answer: str) -> None:
        """将页内已生成的问答带上下文无缝转入右侧 AI 助手抽屉（避免重发浪费 Token）。"""
        if self._busy:
            self.openChat()
            return
        clean_q = _sanitize_text(question, MAX_USER_INPUT_CHARS)
        clean_a = str(answer or "").strip()
        if not clean_q and not clean_a:
            return
        if clean_q:
            self._append(
                {
                    "role": "user",
                    "text": clean_q,
                    "reasoning": "",
                    "pending": False,
                    "image": "",
                }
            )
        if clean_a:
            self._append(
                {
                    "role": "assistant",
                    "text": clean_a,
                    "reasoning": "",
                    "pending": False,
                    "image": "",
                }
            )
        if not self._chat_opened:
            self.openChat()
        else:
            self.openChatRequested.emit()

    @Slot(str)
    def askStrategyPrompt(self, prompt_text: str) -> None:
        """打开/聚焦 AI 抽屉并通过现有聊天发送路径提交策略提问。"""
        clean = _sanitize_text(prompt_text, MAX_USER_INPUT_CHARS)
        if not clean:
            return
        if not self._chat_opened:
            self.openChat()
        self.send(clean)

    @Property(list, notify=quickPromptsChanged)
    def quickPrompts(self) -> list[str]:
        return list(_QUICK_PROMPTS_BY_PAGE.get(self._current_page_key, _DEFAULT_QUICK_PROMPTS))

    # ── 机库 ──

    def _ensure_hangars(self) -> None:
        if self._hangars:
            return
        try:
            self._hangars = inventory_manager.get_hangars()
        except Exception:
            log.debug("读取机库列表失败", exc_info=True)
            self._hangars = []

    def _reload_hangars(self) -> None:
        self._hangars = []
        self._ensure_hangars()
        self._hangar_index = max(0, min(len(self._hangars) - 1, self._hangar_index)) if self._hangars else 0
        self.hangarChanged.emit()

    @Slot(int)
    def setHangarIndex(self, index: int) -> None:
        self._ensure_hangars()
        total = len(self._hangars)
        if total == 0:
            return
        clamped = max(0, min(total - 1, int(index)))
        if clamped == self._hangar_index:
            return
        self._hangar_index = clamped
        self.hangarChanged.emit()
        self.refresh()

    def _current_hangar_id(self) -> int | None:
        if not hasattr(self, "_hangars"):
            return int(getattr(self, "_hangar_id", 0) or 0) or None
        self._ensure_hangars()
        if not self._hangars:
            return None
        index = max(0, min(len(self._hangars) - 1, self._hangar_index))
        return int(self._hangars[index].get("id") or 0) or None

    # ── 刷新 ──

    @Slot()
    def ensureLoaded(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        self.refresh()

    @Slot()
    def mark_dirty(self) -> None:
        self._dirty = True

    @Slot()
    @Slot(bool)
    @Slot(bool, bool)
    def refresh(self, force: bool = True, sync: bool = False) -> None:
        if not force and not self._dirty:
            return
        hangar_id = self._current_hangar_id()
        if hangar_id is None:
            self._status_text = "还没有机库，先去「仓库管理」建一个"
            self.statusTextChanged.emit()
            return
        self._refresh_seq += 1
        seq = self._refresh_seq
        self._set_refreshing(True)
        if sync:
            try:
                payload = _compute_panel_snapshot(hangar_id)
            except Exception as exc:
                log.exception("AI 面板刷新失败")
                if seq == self._refresh_seq:
                    self._status_text = f"刷新失败（{type(exc).__name__}），看日志"
                    self._set_refreshing(False)
                    self.statusTextChanged.emit()
                return
            self._on_refresh_succeeded(seq, payload)
            return
        self._refresh_pool.start(_RefreshTask(self, seq, hangar_id))

    @Slot(int, object)
    def _on_refresh_succeeded(self, seq: int, payload: object) -> None:
        if seq != self._refresh_seq or not isinstance(payload, dict):
            return
        self._apply_snapshot(payload)
        self._dirty = False
        self._status_text = ""
        self._set_refreshing(False)
        self.statusTextChanged.emit()

    @Slot(int, str)
    def _on_refresh_failed(self, seq: int, error_text: str) -> None:
        if seq != self._refresh_seq:
            return
        self._status_text = error_text
        self._set_refreshing(False)
        self.statusTextChanged.emit()

    def _apply_snapshot(self, payload: dict[str, Any]) -> None:
        self._appraisal_summary = payload["appraisal_summary"]
        self._appraisal_rows = payload["appraisal_rows"]
        self.appraisalChanged.emit()
        self._startable_rows = payload["startable_rows"]
        self.startableChanged.emit()
        self._blueprint_summary = payload["blueprint_summary"]
        self.blueprintsChanged.emit()
        self._investment_rows = payload["investment_rows"]
        self.investmentChanged.emit()

    # ── 抽屉 ──

    @Slot()
    def toggleDrawer(self) -> None:
        self._set_drawer_expanded(not self._drawer_expanded)

    # ── 对话 ──

    @Slot(str, str)
    def setPageContext(self, page_key: str, page_title: str) -> None:
        key = _sanitize_text(page_key, 40, single_line=True)
        label = _PAGE_CONTEXT_WHITELIST.get(key)
        prev_key = self._current_page_key
        if not label:
            self._current_page_key = ""
            self._page_context = ""
            if prev_key != "":
                self.quickPromptsChanged.emit()
            return
        self._current_page_key = key
        self._page_context = f"{label}（key={key}）"
        if prev_key != key:
            self.quickPromptsChanged.emit()
        if key in _AI_PANEL_PAGE_KEYS and self._dirty:
            self.refresh(force=False)

    @Slot()
    def notifyConfigChanged(self) -> None:
        self._status_text = "" if ai_settings.is_configured() else "还没配置 API Key"
        if not self._ai_brief_updated_at:
            self._ai_brief_mode_label = _detect_ai_brief_mode_label()
        self.configuredChanged.emit()
        self.aiBriefChanged.emit()
        self.statusTextChanged.emit()

    @Slot()
    def openChat(self) -> None:
        self._set_chat_opened(True)
        self._status_text = "" if ai_settings.is_configured() else "还没配置 API Key"
        self.statusTextChanged.emit()

    @Slot()
    def closeChat(self) -> None:
        self._set_chat_opened(False)

    @Slot(str)
    def send(self, text: str) -> None:
        """发一条消息（子线程跑模型，主线程回填）。"""
        content = _sanitize_text(text, MAX_USER_INPUT_CHARS)
        if not content or self._busy:
            return
        config = ai_settings.load_ai_config()
        if not config.configured:
            self._status_text = (
                "还没配置 API Key，点右上角齿轮" if config.requires_api_key else "还没配置本地服务地址，点右上角齿轮"
            )
            self.statusTextChanged.emit()
            return

        image = self._pending_image
        self._append({"role": "user", "text": content, "image": image} if image else {"role": "user", "text": content})
        if image:
            self.clearImage()
        self._tool_steps = []
        self.toolStepsChanged.emit()
        pending = {"role": "assistant", "text": "", "meta": "正在思考…", "pending": True}
        self._messages.append(pending)
        self._message_model.append_message(pending)
        self.messagesChanged.emit()

        self._busy = True
        self.busyChanged.emit()
        history = _history_payload(self._messages)
        self._worker = _ChatWorker(
            config,
            history,
            self,
            page_context=self._page_context,
            context_pills=self._context_pills,
        )
        self._worker.finished_ok.connect(self._on_chat_ok)
        self._worker.failed.connect(self._on_chat_failed)
        self._worker.cancelled.connect(self._on_chat_cancelled)
        self._worker.stream_chunk.connect(self._on_stream_chunk)
        self._worker.progress.connect(self._on_progress)
        self._worker.tool_step.connect(self._on_tool_step)
        self._worker.start()

    @Slot(int)
    def copyMessage(self, index: int) -> None:
        from PySide6.QtGui import QGuiApplication

        if 0 <= index < len(self._messages):
            raw = str(self._messages[index].get("text") or "")
            cb = QGuiApplication.clipboard()
            if cb is not None and raw:
                cb.setText(raw)
                self._status_text = "已复制回答正文"
                self.statusTextChanged.emit()

    @Slot()
    def regenerateLast(self) -> None:
        """重新生成上一条助手回复。"""
        if self._busy or not self._messages:
            return
        last_user_idx = -1
        for i in range(len(self._messages) - 1, -1, -1):
            if self._messages[i].get("role") == "user":
                last_user_idx = i
                break
        if last_user_idx < 0:
            return
        prompt = str(self._messages[last_user_idx].get("text") or "")
        self.editAndResend(last_user_idx, prompt)

    @Slot(int, str)
    def editAndResend(self, index: int, new_text: str) -> None:
        """从指定消息下标截断历史并重新发送。"""
        if self._busy:
            return
        clean = _sanitize_text(new_text, MAX_USER_INPUT_CHARS)
        if not clean or index < 0 or index >= len(self._messages):
            return
        self._messages = self._messages[:index]
        self._message_model.reset_messages(self._messages)
        self.messagesChanged.emit()
        ai_chat_store.truncate_from(index)
        self.send(clean)

    @Slot()
    def cancel(self) -> None:
        if not self._busy or self._worker is None:
            return
        self._worker.cancel()
        self._status_text = "正在中止…"
        self.statusTextChanged.emit()

    def _append(self, message: dict[str, Any]) -> None:
        self._messages.append(message)
        self._message_model.append_message(message)
        overflow = len(self._messages) - ai_chat_store.MAX_MESSAGES
        if overflow > 0:
            del self._messages[:overflow]
            self._message_model.trim_head(overflow)
        self.messagesChanged.emit()
        try:
            ai_chat_store.append_message(message)
            self.sessionsChanged.emit()
        except OSError:
            log.debug("写对话历史失败", exc_info=True)

    @Slot(str, str)
    def _on_stream_chunk(self, reasoning_delta: str, content_delta: str) -> None:
        if self._is_stale_worker():
            return
        """首块零延迟刷出（leading-edge），35ms 窗口内后续突发块合并刷盘（trailing-edge）。"""
        if not self._messages or not self._messages[-1].get("pending"):
            return
        if reasoning_delta:
            self._stream_r_buf.append(reasoning_delta)
        if content_delta:
            self._stream_c_buf.append(content_delta)
        first_content = bool(content_delta) and not str(self._messages[-1].get("text") or "")
        if not self._stream_timer.isActive() or first_content:
            self._flush_stream_buffer()
            self._stream_timer.start()

    @Slot()
    def _flush_stream_buffer(self) -> None:
        if not self._stream_r_buf and not self._stream_c_buf:
            return
        r_piece = "".join(self._stream_r_buf)
        c_piece = "".join(self._stream_c_buf)
        self._stream_r_buf.clear()
        self._stream_c_buf.clear()
        if not self._messages or not self._messages[-1].get("pending"):
            return
        last = dict(self._messages[-1])
        if r_piece:
            last["reasoning"] = str(last.get("reasoning") or "") + r_piece
        if c_piece:
            last["text"] = str(last.get("text") or "") + c_piece
        self._messages[-1] = last
        self._message_model.update_last_pending(reasoning_delta=r_piece, content_delta=c_piece)
        self.messagesChanged.emit()

    @Slot(dict)
    def _on_tool_step(self, step: dict[str, Any]) -> None:
        if self._is_stale_worker():
            return
        name = str(step.get("name") or "")
        status = str(step.get("status") or "")
        updated = list(self._tool_steps)
        if status in ("ok", "error"):
            for i in range(len(updated) - 1, -1, -1):
                if updated[i].get("name") == name and updated[i].get("status") == "running":
                    updated[i] = dict(step)
                    break
            else:
                updated.append(dict(step))
        else:
            updated.append(dict(step))
        self._tool_steps = updated
        self._message_model.update_last_pending(tool_steps=updated)
        self.toolStepsChanged.emit()

    @Slot(str)
    def _on_progress(self, text: str) -> None:
        if self._is_stale_worker():
            return
        self._status_text = text
        self.statusTextChanged.emit()

    @Slot(dict)
    def _on_chat_ok(self, payload: dict[str, Any]) -> None:
        if self._is_stale_worker():
            return
        self._stream_timer.stop()
        self._flush_stream_buffer()
        used = payload.get("used_tools") or []
        dedup_evidence = list(dict.fromkeys(str(t) for t in used if t))
        total_tok = int(payload.get("prompt_tokens") or 0) + int(payload.get("completion_tokens") or 0)
        meta = f"调了 {len(used)} 个工具 · {total_tok} tokens"
        message: dict[str, Any] = {
            "role": "assistant",
            "text": str(payload.get("content") or "（模型没有返回内容）"),
            "meta": meta,
            "evidence": dedup_evidence,
        }
        if self._tool_steps:
            message["tool_steps"] = list(self._tool_steps)
        reasoning = str(payload.get("reasoning") or "").strip()
        if reasoning:
            message["reasoning"] = reasoning
        self._messages = [m for m in self._messages if not m.get("pending")]
        self._message_model.remove_pending()
        self.messagesChanged.emit()
        self._append(message)
        if payload.get("proposal"):
            self._last_proposal = payload["proposal"]
            pid = self._proposal_key(self._last_proposal)
            self._applied_note = "该提案已应用" if self._is_applied(pid) else ""
            self._last_applied_action = {}
            self.proposalChanged.emit()
        self._finish_chat(payload)

    @Slot(dict)
    def _on_chat_cancelled(self, payload: dict[str, Any]) -> None:
        if self._is_stale_worker():
            return
        self._stream_timer.stop()
        self._flush_stream_buffer()
        pending_text = ""
        pending_reasoning = ""
        for msg in reversed(self._messages):
            if msg.get("pending"):
                pending_text = str(msg.get("text") or "")
                pending_reasoning = str(msg.get("reasoning") or "")
                break
        used = payload.get("used_tools") or []
        dedup_evidence = list(dict.fromkeys(str(t) for t in used if t))
        content = str(payload.get("content") or "").strip() or pending_text.strip() or "（已中止生成）"
        meta = f"已中止 · 调了 {len(used)} 个工具" if used else "已中止"
        message: dict[str, Any] = {
            "role": "assistant",
            "text": content,
            "meta": meta,
            "evidence": dedup_evidence,
        }
        reasoning = str(payload.get("reasoning") or "").strip() or pending_reasoning.strip()
        if reasoning:
            message["reasoning"] = reasoning
        self._messages = [m for m in self._messages if not m.get("pending")]
        self._message_model.remove_pending()
        self.messagesChanged.emit()
        self._append(message)
        if payload.get("proposal"):
            self._last_proposal = payload["proposal"]
            pid = self._proposal_key(self._last_proposal)
            self._applied_note = "该提案已应用" if self._is_applied(pid) else ""
            self.proposalChanged.emit()
        self._finish_chat(payload)

    @Slot(str)
    def _on_chat_failed(self, message: str) -> None:
        if self._is_stale_worker():
            return
        self._stream_timer.stop()
        self._flush_stream_buffer()
        self._messages = [m for m in self._messages if not m.get("pending")]
        self._message_model.remove_pending()
        self.messagesChanged.emit()
        self._append({"role": "assistant", "text": message, "meta": "调用失败", "failed": True})
        self._finish_chat(None)

    def _finish_chat(self, payload: dict[str, Any] | None) -> None:
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.deleteLater()
        for message in self._messages:
            message.pop("image", None)
        self._busy = False
        self.busyChanged.emit()
        self._status_text = ""
        self.statusTextChanged.emit()
        if payload is not None:
            config = ai_settings.load_ai_config()
            pt = int(payload.get("prompt_tokens") or 0)
            ct = int(payload.get("completion_tokens") or 0)
            cached = int(payload.get("cached_tokens") or 0)
            rtok = int(payload.get("reasoning_tokens") or 0)
            try:
                ai_chat_store.record_usage(
                    prompt_tokens=pt,
                    completion_tokens=ct,
                    cost_cny=(pt / 1e6) * config.price_in + (ct / 1e6) * config.price_out,
                    cached_tokens=cached,
                    reasoning_tokens=rtok,
                )
            except OSError:
                log.debug("写用量失败", exc_info=True)
            self.usageTextChanged.emit()

    def _detach_active_worker(self) -> None:
        """中止并解绑当前在途 worker，避免旧会话迟到信号污染新状态。"""
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.cancel()
            worker.finished.connect(worker.deleteLater)
        if self._busy:
            self._busy = False
            self.busyChanged.emit()

    def _is_stale_worker(self) -> bool:
        sender = self.sender()
        return sender is not None and sender is not self._worker

    @Slot()
    def clearHistory(self) -> None:
        """清空当前会话历史：先中止在途生成，并清理提案与状态。"""
        self._detach_active_worker()
        self._stream_timer.stop()
        self._stream_r_buf.clear()
        self._stream_c_buf.clear()
        self._messages = []
        self._message_model.reset_messages([])
        self._last_proposal = {}
        self._applied_note = ""
        self._last_applied_action = {}
        self._tool_steps = []
        self._status_text = ""
        self.messagesChanged.emit()
        self.proposalChanged.emit()
        self.toolStepsChanged.emit()
        self.statusTextChanged.emit()
        ai_chat_store.clear()
        self.sessionsChanged.emit()
