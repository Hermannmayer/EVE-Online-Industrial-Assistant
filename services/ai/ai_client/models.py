"""多协议 AI 客户端的数据模型、协议常量、工具名编解码与推理模型判定。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_TOOL_NAME_DOT_ESC = "__"


def _encode_tool_name(name: str) -> str:
    """将工具名中的 `.` 转义为 `__`（兼容 OpenAI/Anthropic 仅允许 `[a-zA-Z0-9_-]` 的限制）。"""
    return str(name or "").replace(".", _TOOL_NAME_DOT_ESC)


def _decode_tool_name(name: str) -> str:
    """将模型返回的工具名中的 `__` 还原为 `.`。"""
    return str(name or "").replace(_TOOL_NAME_DOT_ESC, ".")


def _encode_tool_schemas(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
    if not tools:
        return None
    encoded: list[dict[str, Any]] = []
    for t in tools:
        if not isinstance(t, dict):
            continue
        fn = t.get("function")
        if isinstance(fn, dict) and fn.get("name"):
            new_fn = dict(fn)
            new_fn["name"] = _encode_tool_name(str(fn["name"]))
            new_t = dict(t)
            new_t["function"] = new_fn
            encoded.append(new_t)
        else:
            encoded.append(t)
    return encoded or None


def _encode_messages_tool_names(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for msg in messages:
        tcs = msg.get("tool_calls") if isinstance(msg, dict) else None
        if isinstance(tcs, list) and tcs:
            new_tcs: list[dict[str, Any]] = []
            for tc in tcs:
                if isinstance(tc, dict) and isinstance(tc.get("function"), dict) and tc["function"].get("name"):
                    new_fn = dict(tc["function"])
                    new_fn["name"] = _encode_tool_name(str(new_fn["name"]))
                    new_tc = dict(tc)
                    new_tc["function"] = new_fn
                    new_tcs.append(new_tc)
                else:
                    new_tcs.append(tc)
            new_msg = dict(msg)
            new_msg["tool_calls"] = new_tcs
            out.append(new_msg)
        else:
            out.append(msg)
    return out


def _decode_tool_calls(tool_calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    decoded: list[dict[str, Any]] = []
    for tc in tool_calls:
        if isinstance(tc, dict) and isinstance(tc.get("function"), dict) and tc["function"].get("name"):
            new_fn = dict(tc["function"])
            new_fn["name"] = _decode_tool_name(str(new_fn["name"]))
            new_tc = dict(tc)
            new_tc["function"] = new_fn
            decoded.append(new_tc)
        else:
            decoded.append(tc)
    return decoded


MAX_RETRIES = 2


MAX_RESPONSE_BYTES = 16 * 1024 * 1024


ANTHROPIC_VERSION = "2023-06-01"


_REASONING_MODEL_RE = re.compile(
    r"(?:^|[/:-])("
    r"o[134](?:$|[-_.])"
    r"|deepseek-r1"
    r"|deepseek-reasoner"
    r"|qwq"
    r"|qwen3[^/]*thinking"
    r"|kimi-k2-thinking"
    r"|glm-z1"
    r"|gemini-2\.5"
    r"|gemini-3"
    r"|thinking(?:$|[-_.])"
    r")"
)


_OPENAI_REASONING_RE = re.compile(r"(?:^|[/:-])(o[134](?:$|[-_.])|gpt-5(?:$|[-_.]))")


def is_reasoning_model(model: str) -> bool:
    """判断模型是否为推理模型（DeepSeek-R1 / OpenAI o1/o3/o4 / QwQ / Thinking 等）。"""
    name = str(model or "").strip().lower()
    if not name:
        return False
    return bool(_REASONING_MODEL_RE.search(name))


def _uses_max_completion_tokens(model: str, provider: str) -> bool:
    """OpenAI 官方/兼容推理模型（o1/o3/o4/gpt-5）使用 max_completion_tokens。"""
    name = str(model or "").strip().lower()
    if not name:
        return False
    if provider in {"openai", "openai_responses"} and _OPENAI_REASONING_RE.search(name):
        return True
    return bool(re.match(r"^o[134](?:$|[-_.])", name))


class AiClientError(RuntimeError):
    """AI 调用失败。`message` 是给用户看的中文文案。"""


@dataclass(slots=True)
class AiUsage:
    """一次调用的 token 用量。"""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0
    reasoning_tokens: int = 0

    @property
    def total(self) -> int:
        return int(self.prompt_tokens) + int(self.completion_tokens)

    def cost_cny(self, price_in: float, price_out: float) -> float:
        """按「元 / 百万 token」折算人民币。"""
        return (self.prompt_tokens / 1_000_000.0) * float(price_in) + (self.completion_tokens / 1_000_000.0) * float(
            price_out
        )


@dataclass(slots=True)
class AiResponse:
    """一次对话的返回。"""

    content: str = ""
    #: 思考过程（DeepSeek / 部分推理模型的 `reasoning_content` 或 `<think>` 块）。空串 = 该模型不返回。
    reasoning: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    usage: AiUsage = field(default_factory=AiUsage)
    model: str = ""
    finish_reason: str = ""


class _ThinkStreamSplitter:
    """将正文中的 `<think>...</think>` 实时拆分为 reasoning 与 content 双通道。

    支持标签跨任意 SSE chunk 边界（如 `<thi` + `nk>`）切分，不丢字不乱序。
    """

    _OPEN = "<think>"
    _CLOSE = "</think>"

    def __init__(self) -> None:
        self._in_think = False
        self._buf = ""

    def feed(self, chunk: str) -> list[tuple[str, str]]:
        if not chunk:
            return []
        self._buf += chunk
        out: list[tuple[str, str]] = []
        while self._buf:
            tag = self._CLOSE if self._in_think else self._OPEN
            kind = "reasoning" if self._in_think else "content"
            idx = self._buf.find(tag)
            if idx != -1:
                if idx > 0:
                    out.append((kind, self._buf[:idx]))
                self._buf = self._buf[idx + len(tag) :]
                self._in_think = not self._in_think
                continue
            # 检查末尾是否可能是标签的未完整前缀
            keep = 0
            max_check = min(len(tag) - 1, len(self._buf))
            for k in range(max_check, 0, -1):
                if self._buf.endswith(tag[:k]):
                    keep = k
                    break
            emit_len = len(self._buf) - keep
            if emit_len > 0:
                out.append((kind, self._buf[:emit_len]))
                self._buf = self._buf[emit_len:]
            break
        return out

    def flush(self) -> list[tuple[str, str]]:
        if not self._buf:
            return []
        kind = "reasoning" if self._in_think else "content"
        piece = self._buf
        self._buf = ""
        return [(kind, piece)]


def _split_inline_think(text: str) -> tuple[str, str]:
    """非流式文本拆分 `<think>...</think>`，返回 `(reasoning, content)`。"""
    if "<think>" not in text:
        return "", text
    splitter = _ThinkStreamSplitter()
    r_parts: list[str] = []
    c_parts: list[str] = []
    for kind, piece in splitter.feed(text) + splitter.flush():
        if kind == "reasoning":
            r_parts.append(piece)
        else:
            c_parts.append(piece)
    return "".join(r_parts).strip(), "".join(c_parts).lstrip("\n")
