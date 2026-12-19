"""AI 桥：QML 与 AI 服务层之间的唯一通道，在 shell_window.py 注册为全局 context property `ai`。

四个页面共用同一实例，以共享「当前机库」上下文。
LLM 调用在子线程（`_ChatWorker`）跑函数调用循环，结果用信号回主线程更新属性。本桥不提供写操作。
"""

from __future__ import annotations

import hashlib
import inspect
import json
import re
import threading
import weakref
from typing import Any

from PySide6.QtCore import Property, QObject, QRunnable, QThread, QThreadPool, Signal, Slot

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
    get_event_bus,
)
from ui_qml.constants import NAV_TREE

__all__ = ["AiBridge"]

MAX_TOOL_ROUNDS = 16
MAX_TOTAL_TOOL_CALLS = 24
MAX_ROUND_TOOL_CALLS = 8
MAX_REPEAT_TOOL_CALLS = 2
MAX_TOOL_RESULT_CHARS = 8000
MAX_USER_INPUT_CHARS = 4000
MAX_PAGE_CONTEXT_CHARS = 120
DEFAULT_HISTORY_TOKEN_BUDGET = 24000
MAX_HISTORY_TOKEN_BUDGET = 24000
HISTORY_CONTEXT_RATIO = 0.65

_PAGE_CONTEXT_WHITELIST: dict[str, str] = {key: label for key, label, _icon, _color in NAV_TREE}
_AI_PANEL_PAGE_KEYS: frozenset[str] = frozenset({"storage", "industry", "watchlist"})
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SINGLE_LINE_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
_QUICK_PROMPTS_BY_PAGE: dict[str, list[str]] = {
    "storage": ["当前机库总价值多少？", "哪些物料值得保留或出售？", "当前库存能造什么？"],
    "industry": ["当前机库能造什么？", "分析当前计划的材料缺口", "哪些蓝图还没投入生产？"],
    "watchlist": ["对比观察列表近期行情", "哪些关注物品利润率最高？", "生成采购预算建议"],
}
_DEFAULT_QUICK_PROMPTS: list[str] = [
    "当前机库能造什么？",
    "盘点当前机库资产",
    "哪些蓝图可以直接开工？",
]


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
    """把内部消息列表转成 API 的 messages。

    带 `image`（data URL）的消息用**多模态 content 数组**：文本 + image_url 两块。
    没有图片的保持纯字符串 content —— 这是 OpenAI 兼容端点的两种合法形态。
    """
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

    if isinstance(result, dict):
        trimmed = dict(result)
        trimmed["_truncated"] = True
        for key in ("data", "items", "rows", "materials"):
            val = trimmed.get(key)
            if isinstance(val, list) and val:
                trimmed[f"_{key}_total"] = len(val)
                lo, hi = 0, len(val)
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    trimmed[key] = val[:mid]
                    if len(json.dumps(trimmed, ensure_ascii=False)) <= max_chars:
                        lo = mid
                    else:
                        hi = mid - 1
                trimmed[key] = val[:lo]
                candidate = json.dumps(trimmed, ensure_ascii=False)
                if len(candidate) <= max_chars:
                    return candidate
        fallback = {
            "ok": bool(result.get("ok", True)),
            "_truncated": True,
            "preview": raw[: max(0, max_chars - 80)],
        }
        return json.dumps(fallback, ensure_ascii=False)[:max_chars]

    if isinstance(result, list):
        lo, hi = 0, len(result)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            candidate = json.dumps(
                {"_truncated": True, "total": len(result), "items": result[:mid]}, ensure_ascii=False
            )
            if len(candidate) <= max_chars:
                lo = mid
            else:
                hi = mid - 1
        return json.dumps({"_truncated": True, "total": len(result), "items": result[:lo]}, ensure_ascii=False)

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
    #: 进行中提示（"正在查 market.advice（3/16）"）—— 长任务时让用户知道在干什么
    progress = Signal(str)

    def __init__(
        self,
        config: ai_settings.AiConfig,
        history: list[dict[str, Any]],
        parent: QObject | None = None,
        *,
        page_context: str = "",
    ) -> None:
        super().__init__(parent)
        self._config = config
        self._history = history
        self._page_context = page_context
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
                self.reasoning_delta.emit(piece)
            elif kind == "content":
                cb_content.append(piece)
                self.content_delta.emit(piece)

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
        trimmed_history = _trim_history(self._history, int(getattr(self._config, "context_window", 0) or 0))
        messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}, *trimmed_history]
        used: list[str] = []
        call_counts: dict[tuple[str, str], int] = {}
        prompt_tokens = 0
        completion_tokens = 0
        proposal: dict[str, Any] | None = None
        reasoning_parts: list[str] = []
        last_partial_content = ""

        def _emit_cancelled(partial_content: str = "", partial_reasoning: str = "") -> None:
            if partial_reasoning.strip():
                reasoning_parts.append(partial_reasoning)
            self.cancelled.emit(
                {
                    "content": partial_content or last_partial_content,
                    "used_tools": used,
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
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
                response, was_cancelled = self._call_model(client, messages, tools=tool_schemas())
                prompt_tokens += response.usage.prompt_tokens
                completion_tokens += response.usage.completion_tokens
                if response.content:
                    last_partial_content = response.content
                if was_cancelled or self._cancel_event.is_set():
                    _emit_cancelled(response.content or "", response.reasoning or "")
                    return
                if response.reasoning:
                    reasoning_parts.append(response.reasoning)
                if not response.tool_calls:
                    content = response.content.strip()
                    if not content and used:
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
                            "proposal": proposal,
                            "reasoning": "\n\n".join(reasoning_parts),
                        }
                    )
                    return
                messages.append(
                    {
                        "role": "assistant",
                        "content": response.content or "",
                        "tool_calls": response.tool_calls,
                    }
                )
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
                            result = call_tool(name, args)
                            if name in ("plan.propose_build", "purchase.propose") and isinstance(result, dict):
                                data = result.get("data")
                                if isinstance(data, dict) and data.get("kind") in ("build", "purchase"):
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
                    prompt_tokens += final.usage.prompt_tokens
                    completion_tokens += final.usage.completion_tokens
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
        """执行后台只读计算并将结果或错误发回主线程。"""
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


class AiBridge(QObject):
    """AI 面板 + 对话的全局面。"""

    chatOpenedChanged = Signal()
    pendingImageChanged = Signal()
    proposalChanged = Signal()
    configuredChanged = Signal()
    busyChanged = Signal()
    refreshingChanged = Signal()
    statusTextChanged = Signal()
    usageTextChanged = Signal()
    messagesChanged = Signal()
    hangarChanged = Signal()
    appraisalChanged = Signal()
    startableChanged = Signal()
    blueprintsChanged = Signal()
    investmentChanged = Signal()
    drawerChanged = Signal()
    quickPromptsChanged = Signal()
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
        self._hangars: list[dict[str, Any]] = []
        self._hangar_index = 0
        self._drawer_expanded = False
        self._appraisal_summary: list[dict[str, Any]] = []
        self._appraisal_rows: list[dict[str, Any]] = []
        self._startable_rows: list[dict[str, Any]] = []
        self._blueprint_summary: dict[str, Any] = {}
        self._investment_rows: list[dict[str, Any]] = []
        self._worker: _ChatWorker | None = None
        self._loaded = False
        #: 待发送的图片（data URL）与它的本地路径（QML 预览用）
        self._pending_image = ""
        self._pending_image_path = ""
        #: 最近一次提案（只在本次会话里活着；应用后由 QML 置灰，不落盘）
        self._last_proposal: dict[str, Any] = {}
        #: 用户当前所在页面（由外壳在导航时推过来），发消息时拼进 system prompt
        self._current_page_key = ""
        self._page_context = ""
        self._applied_note = ""
        self._applied_proposal_ids: set[str] = set()
        self._event_unsubs: list[Any] = []
        self._domainEventTriggered.connect(self._on_domain_event)
        self._refreshSucceeded.connect(self._on_refresh_succeeded)
        self._refreshFailed.connect(self._on_refresh_failed)
        self._subscribe_domain_events()
        unsubs = self._event_unsubs
        self.destroyed.connect(lambda: [u() for u in unsubs])

    def _subscribe_domain_events(self) -> None:
        """订阅机库/库存/计划/价格领域事件，跨线程时经 Qt 信号切回主线程。"""
        bus = get_event_bus()
        for event_name in (
            EVENT_HANGAR_CONFIG_CHANGED,
            EVENT_INVENTORY_CHANGED,
            EVENT_PLANS_CHANGED,
            EVENT_PRICES_UPDATED,
        ):
            self._event_unsubs.append(
                bus.subscribe(event_name, lambda _payload, ev=event_name: self._domainEventTriggered.emit(ev))
            )

    @Slot(str)
    def _on_domain_event(self, event_name: str) -> None:
        """在主线程处理领域事件：机库变更先重载机库列表，再置脏标记并触发刷新。"""
        if event_name == EVENT_HANGAR_CONFIG_CHANGED:
            self._reload_hangars()
        self.mark_dirty()
        self.refresh()

    def shutdown(self) -> None:
        """取消领域事件订阅并使在途后台刷新结果失效。"""
        self._refresh_seq += 1
        while self._event_unsubs:
            unsub = self._event_unsubs.pop()
            unsub()

    # ── 属性 ──

    @Property("QVariantMap", notify=proposalChanged)
    def lastProposal(self) -> dict[str, Any]:
        """最近一次「计划提案」（空 dict = 没有）。数字全部来自本地工具，模型不参与计算。"""
        return self._last_proposal

    @Property(str, notify=proposalChanged)
    def proposalNote(self) -> str:
        """应用结果回显（如「已新增 3 条计划：#12 #13 #14」）。"""
        return self._applied_note

    @staticmethod
    def _proposal_key(proposal: dict[str, Any]) -> str:
        """提取提案幂等键：优先用服务端 `proposal_id`，缺失时对内容做确定性摘要。"""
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

    @Slot("QVariantList", result=str)
    def applyProposal(self, indices: list[Any]) -> str:
        """把勾选的提案项落成 pending 计划 —— **本桥唯一的写库点**。

        按 `proposal_id` 做幂等防重放；只在用户点「应用」时调用，提案本身从不自动落库。
        """
        from services import plan_service
        from services.ai_proposals import plan_rows

        if not self._last_proposal or not self._last_proposal.get("items"):
            self._applied_note = "没有可应用的提案"
            self.proposalChanged.emit()
            return self._applied_note
        if self._last_proposal.get("kind") != "build":
            self._applied_note = "该提案仅支持复制，不能直接生成计划"
            self.proposalChanged.emit()
            return self._applied_note
        pid = self._proposal_key(self._last_proposal)
        if pid and pid in self._applied_proposal_ids:
            self._applied_note = "该提案已应用，勿重复提交"
            self.proposalChanged.emit()
            return self._applied_note

        rows = plan_rows(self._last_proposal, [int(i) for i in indices])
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
        self._applied_note = f"已新增 {len(ids)} 条计划：" + " ".join(f"#{i}" for i in ids)
        self.proposalChanged.emit()
        self._status_text = self._applied_note
        self.statusTextChanged.emit()
        if ids:
            get_event_bus().publish(EVENT_PLANS_CHANGED, {"source": "ai_proposal", "count": len(ids)})
        return self._applied_note

    @Slot()
    def dismissProposal(self) -> None:
        """关闭当前提案卡片并清空回显提示。"""
        if not self._last_proposal and not self._applied_note:
            return
        self._last_proposal = {}
        self._applied_note = ""
        self.proposalChanged.emit()

    @Slot(result=str)
    def copyProposalMultibuy(self) -> str:
        """把当前提案格式化为 EVE Multibuy 文本并复制到系统剪贴板。"""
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

    @Property(bool, notify=pendingImageChanged)
    def hasPendingImage(self) -> bool:
        """当前是否有待发送图片（含剪贴板贴图，无本地路径时也为 True）。"""
        return bool(self._pending_image)

    @Property(str, notify=pendingImageChanged)
    def pendingImagePath(self) -> str:
        """待发送图片的本地路径（空串 = 没有）。QML 用它做缩略图预览。"""
        return self._pending_image_path

    @Property(bool, notify=configuredChanged)
    def imageSupported(self) -> bool:
        """当前模型是否勾了「支持图片」。没勾时界面禁用附图按钮并给引导。"""
        return ai_settings.load_ai_config().supports_image

    @Slot(str, result=str)
    def attachImage(self, path: str) -> str:
        """把本地图片压成 data URL 备发。成功返回空串，失败返回中文原因。"""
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
        """检查系统剪贴板当前是否包含可用图片。"""
        from PySide6.QtGui import QGuiApplication

        clipboard = QGuiApplication.clipboard()
        if clipboard is None:
            return False
        image = clipboard.image()
        return bool(image is not None and not image.isNull())

    @Slot(result=str)
    def pasteImage(self) -> str:
        """把剪贴板里的图片直接作为附图（Ctrl+V）。返回空串表示成功。"""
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
        image.save(buffer, "PNG")
        url = ai_image.from_bytes(bytes(buffer.data()))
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
        """弹原生打开框选一张图并压好备发。返回空串表示成功（或用户取消）。"""
        from PySide6.QtWidgets import QApplication

        from ui_qml.file_dialogs import get_open_filename

        parent = QApplication.activeWindow()
        path = get_open_filename(parent, "选择要发给 AI 的图片", "图片 (*.png *.jpg *.jpeg *.webp *.gif)")
        if not path:
            return ""
        error = self.attachImage(path)
        if error:
            # 失败要说话，否则用户以为按钮没反应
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

    @Property(bool, notify=chatOpenedChanged)
    def chatOpened(self) -> bool:
        return self._chat_opened

    @chatOpened.setter
    def chatOpened(self, value: bool) -> None:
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
        """AI 面板后台是否正在重算中。"""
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

    @drawerExpanded.setter
    def drawerExpanded(self, value: bool) -> None:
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

    @Property("QVariantMap", notify=blueprintsChanged)
    def blueprintSummary(self) -> dict[str, Any]:
        return self._blueprint_summary

    @Property(list, notify=investmentChanged)
    def investmentRows(self) -> list[dict[str, Any]]:
        return self._investment_rows

    @Property(list, notify=quickPromptsChanged)
    def quickPrompts(self) -> list[str]:
        """按当前页面返回场景一键提问列表。"""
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
        """清空机库缓存并重新加载机库列表。"""
        self._hangars = []
        self._ensure_hangars()
        self._hangar_index = max(0, min(len(self._hangars) - 1, self._hangar_index)) if self._hangars else 0
        self.hangarChanged.emit()

    @Slot(int)
    def setHangarIndex(self, index: int) -> None:
        total = len(self.hangarNames)
        if total == 0:
            return
        clamped = max(0, min(total - 1, int(index)))
        if clamped == self._hangar_index:
            return
        self._hangar_index = clamped
        self.hangarChanged.emit()
        self.refresh()

    def _current_hangar_id(self) -> int | None:
        self._ensure_hangars()
        if not self._hangars:
            return None
        index = max(0, min(len(self._hangars) - 1, self._hangar_index))
        return int(self._hangars[index].get("id") or 0) or None

    # ── 刷新 ──

    @Slot()
    def ensureLoaded(self) -> None:
        """QML `Component.onCompleted` 调一次（幂等）。"""
        if self._loaded:
            return
        self._loaded = True
        self.refresh()

    @Slot()
    def mark_dirty(self) -> None:
        """标记 AI 面板数据已过期，待切到相关页或显式刷新时重算。"""
        self._dirty = True

    @Slot()
    @Slot(bool)
    @Slot(bool, bool)
    def refresh(self, force: bool = True, sync: bool = False) -> None:
        """重算四个面板（**本地**，不调模型、不花 token）。

        默认投递到后台线程池异步执行并递增版本号 `_refresh_seq` 防止过期结果覆盖；
        `force=False` 时仅在 `_dirty` 为真时执行；`sync=True` 时在当前线程同步执行。
        """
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
        """在主线程应用最新版本号的后台计算结果，丢弃过期批次。"""
        if seq != self._refresh_seq or not isinstance(payload, dict):
            return
        self._apply_snapshot(payload)
        self._dirty = False
        self._status_text = ""
        self._set_refreshing(False)
        self.statusTextChanged.emit()

    @Slot(int, str)
    def _on_refresh_failed(self, seq: int, error_text: str) -> None:
        """在主线程处理后台刷新异常，仅当版本号匹配时更新状态。"""
        if seq != self._refresh_seq:
            return
        self._status_text = error_text
        self._set_refreshing(False)
        self.statusTextChanged.emit()

    def _apply_snapshot(self, payload: dict[str, Any]) -> None:
        """将计算完成的面板快照写入属性并通知 QML。"""
        self._appraisal_summary = payload["appraisal_summary"]
        self._appraisal_rows = payload["appraisal_rows"]
        self.appraisalChanged.emit()
        self._startable_rows = payload["startable_rows"]
        self.startableChanged.emit()
        self._blueprint_summary = payload["blueprint_summary"]
        self.blueprintsChanged.emit()
        self._investment_rows = payload["investment_rows"]
        self.investmentChanged.emit()

    def _refresh_appraisal(self, rows: list[dict[str, Any]]) -> None:
        """按已取好的库存行算盘点（避免与 investment 各查一次库）。"""
        self._appraisal_summary, self._appraisal_rows = _build_appraisal_data(rows)
        self.appraisalChanged.emit()

    def _refresh_startable(self, hangar_id: int) -> None:
        """重算可开工列表并通知 QML。"""
        self._startable_rows = _build_startable_data(hangar_id)
        self.startableChanged.emit()

    def _refresh_blueprints(self, hangar_id: int) -> None:
        """重算蓝图概览并通知 QML。"""
        self._blueprint_summary = _build_blueprint_data(hangar_id)
        self.blueprintsChanged.emit()

    def _refresh_investment(self, rows: list[dict[str, Any]]) -> None:
        """按已取好的库存行给投资建议；排序在副本上做，不改调用方的列表。"""
        self._investment_rows = _build_investment_data(rows)
        self.investmentChanged.emit()

    # ── 抽屉 ──

    @Slot()
    def toggleDrawer(self) -> None:
        self.drawerExpanded = not self._drawer_expanded

    # ── 对话 ──

    @Slot(str, str)
    def setPageContext(self, page_key: str, page_title: str) -> None:
        """按白名单映射当前所在页面；未登记的 page_key 一律置空。

        仅当目标页与 AI 面板相关且 `_dirty` 为真时触发后台重算，避免切到无关页反复重算。
        """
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
        """配置在别处改过（系统设置 → AI）时由那边调：重发通知让面板重算。

        QML 的 `ai.configured` 绑定只在 `configuredChanged` 时才求值；设置页直接写
        `services.ai_settings`，不经过本桥，所以必须补这一次通知 ——
        否则保存成功、界面仍停在「还没配置 API Key」。
        """
        self._status_text = "" if ai_settings.is_configured() else "还没配置 API Key"
        self.configuredChanged.emit()
        self.statusTextChanged.emit()

    @Slot()
    def openChat(self) -> None:
        self.chatOpened = True
        self._status_text = "" if ai_settings.is_configured() else "还没配置 API Key"
        self.statusTextChanged.emit()

    @Slot()
    def closeChat(self) -> None:
        self.chatOpened = False

    @Slot(str)
    def send(self, text: str) -> None:
        """发一条消息（子线程跑模型，主线程回填）。"""
        content = _sanitize_text(text, MAX_USER_INPUT_CHARS)
        if not content or self._busy:
            return
        config = ai_settings.load_ai_config()
        if not config.configured:
            self._status_text = "还没配置 API Key，点右上角齿轮"
            self.statusTextChanged.emit()
            return

        image = self._pending_image
        self._append({"role": "user", "text": content, "image": image} if image else {"role": "user", "text": content})
        if image:
            self.clearImage()
        pending = {"role": "assistant", "text": "", "meta": "正在思考…", "pending": True}
        self._messages.append(pending)
        self.messagesChanged.emit()

        self._busy = True
        self.busyChanged.emit()
        history = _history_payload(self._messages)
        self._worker = _ChatWorker(config, history, self, page_context=self._page_context)
        self._worker.finished_ok.connect(self._on_chat_ok)
        self._worker.failed.connect(self._on_chat_failed)
        self._worker.cancelled.connect(self._on_chat_cancelled)
        self._worker.stream_chunk.connect(self._on_stream_chunk)
        self._worker.progress.connect(self._on_progress)
        self._worker.start()

    @Slot()
    def cancel(self) -> None:
        """中止当前正在进行的 AI 生成，保留已输出内容并标记「已中止」。"""
        if not self._busy or self._worker is None:
            return
        self._worker.cancel()
        self._status_text = "正在中止…"
        self.statusTextChanged.emit()

    def _append(self, message: dict[str, Any]) -> None:
        self._messages.append(message)
        # 与落盘同一口径：内存里也不留超过 MAX_MESSAGES 条。只靠落盘裁剪的话，
        # 长会话的 UI 列表会无限增长（每轮问答两条，几百轮就是上千条字典）。
        overflow = len(self._messages) - ai_chat_store.MAX_MESSAGES
        if overflow > 0:
            del self._messages[:overflow]
        self.messagesChanged.emit()
        try:
            ai_chat_store.append_message(message)
        except OSError:
            log.debug("写对话历史失败", exc_info=True)

    @Slot(str, str)
    def _on_stream_chunk(self, reasoning_delta: str, content_delta: str) -> None:
        """把子线程流式增量追加到最后一条 pending AI 消息并通知 QML 刷新。"""
        if not self._messages or not self._messages[-1].get("pending"):
            return
        last = dict(self._messages[-1])
        if reasoning_delta:
            last["reasoning"] = str(last.get("reasoning") or "") + reasoning_delta
        if content_delta:
            last["text"] = str(last.get("text") or "") + content_delta
        self._messages = [*self._messages[:-1], last]
        self.messagesChanged.emit()

    @Slot(str)
    def _on_progress(self, text: str) -> None:
        """子线程推来的进行中提示：写进状态行（不追加消息，免得刷屏）。"""
        self._status_text = text
        self.statusTextChanged.emit()

    @Slot(dict)
    def _on_chat_ok(self, payload: dict[str, Any]) -> None:
        used = payload.get("used_tools") or []
        meta = f"调了 {len(used)} 个工具 · {int(payload.get('prompt_tokens') or 0) + int(payload.get('completion_tokens') or 0)} tokens"
        message = {
            "role": "assistant",
            "text": str(payload.get("content") or "（模型没有返回内容）"),
            "meta": meta,
            "evidence": used,
        }
        reasoning = str(payload.get("reasoning") or "").strip()
        if reasoning:
            # 思考过程默认折叠（界面按 reasoning 非空渲染可展开块）
            message["reasoning"] = reasoning
        self._messages = [m for m in self._messages if not m.get("pending")]
        self.messagesChanged.emit()
        self._append(message)
        if payload.get("proposal"):
            self._last_proposal = payload["proposal"]
            pid = self._proposal_key(self._last_proposal)
            self._applied_note = "该提案已应用" if (pid and pid in self._applied_proposal_ids) else ""
            self.proposalChanged.emit()
        self._finish_chat(payload)

    @Slot(dict)
    def _on_chat_cancelled(self, payload: dict[str, Any]) -> None:
        """处理用户中止生成：保留已输出内容并标记「已中止」。"""
        pending_text = ""
        pending_reasoning = ""
        for msg in reversed(self._messages):
            if msg.get("pending"):
                pending_text = str(msg.get("text") or "")
                pending_reasoning = str(msg.get("reasoning") or "")
                break
        used = payload.get("used_tools") or []
        content = str(payload.get("content") or "").strip() or pending_text.strip() or "（已中止生成）"
        meta = f"已中止 · 调了 {len(used)} 个工具" if used else "已中止"
        message: dict[str, Any] = {
            "role": "assistant",
            "text": content,
            "meta": meta,
            "evidence": used,
        }
        reasoning = str(payload.get("reasoning") or "").strip() or pending_reasoning.strip()
        if reasoning:
            message["reasoning"] = reasoning
        self._messages = [m for m in self._messages if not m.get("pending")]
        self.messagesChanged.emit()
        self._append(message)
        if payload.get("proposal"):
            self._last_proposal = payload["proposal"]
            pid = self._proposal_key(self._last_proposal)
            self._applied_note = "该提案已应用" if (pid and pid in self._applied_proposal_ids) else ""
            self.proposalChanged.emit()
        self._finish_chat(payload)

    @Slot(str)
    def _on_chat_failed(self, message: str) -> None:
        self._messages = [m for m in self._messages if not m.get("pending")]
        self.messagesChanged.emit()
        self._append({"role": "assistant", "text": message, "meta": "调用失败"})
        self._finish_chat(None)

    def _finish_chat(self, payload: dict[str, Any] | None) -> None:
        # 回收本轮 worker：每次 send() 都新造一个 QThread 并挂成桥的子对象，
        # 不摘的话它们会一直活到关窗（聊 50 轮就是 50 个线程对象）。
        # 这里在信号回调（主线程）里，deleteLater 安全。
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.deleteLater()
        # 发完就把 base64 摘掉（图已经发出去，历史里只需留着路径做缩略图）：
        # 一张图 ~200 KB，200 条历史全带 base64 就是几十 MB 常驻内存。
        for message in self._messages:
            message.pop("image", None)
        self._busy = False
        self.busyChanged.emit()
        self._status_text = ""
        self.statusTextChanged.emit()
        if payload is not None:
            config = ai_settings.load_ai_config()
            try:
                ai_chat_store.record_usage(
                    prompt_tokens=int(payload.get("prompt_tokens") or 0),
                    completion_tokens=int(payload.get("completion_tokens") or 0),
                    cost_cny=(int(payload.get("prompt_tokens") or 0) / 1e6) * config.price_in
                    + (int(payload.get("completion_tokens") or 0) / 1e6) * config.price_out,
                )
            except OSError:
                log.debug("写用量失败", exc_info=True)
            self.usageTextChanged.emit()

    @Slot()
    def clearHistory(self) -> None:
        self._messages = []
        self.messagesChanged.emit()
        ai_chat_store.clear()

    # ── 配置 ──
    #
    # AI 的全部配置项都在「系统设置 → AI」里做（SettingsBridge 承担，
    # 背后是同一份 services.ai_settings）。本桥只回答「配没配」给面板用，
    # 因此不再提供 loadConfig / saveConfig / testConnection / previewPrompt。
