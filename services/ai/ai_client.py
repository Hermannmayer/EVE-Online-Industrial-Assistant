"""多协议 AI 客户端，零第三方依赖（仅用标准库，可选 truststore 证书增强）。

支持协议：
- ``openai_chat``: OpenAI Chat Completions (`/chat/completions`) 及全部兼容服务（DeepSeek / SiliconFlow / Qwen / GLM / Kimi / OpenRouter / Gemini OpenAI 端点 / Ollama / LM Studio）
- ``openai_responses``: OpenAI Responses API (`/responses`，强制 `store: false`)
- ``anthropic_messages``: Anthropic Messages API (`/messages`，原生 `x-api-key` + `anthropic-version`)
- ``ollama_native``: Ollama 原生 NDJSON 流式 API (`/api/chat` + `/api/tags`)

对外只抛 `AiClientError`；底层异常在 `chat()` / `chat_stream()` 内收敛。本模块不得出现 `esi.evetech.net`。
"""

from __future__ import annotations

import http.client
import json
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

from core.logger import log
from services.ai.ai_providers import find_provider
from services.ai.ai_settings import AiConfig, validate_base_url, verify_resolved_host

__all__ = ["AiClient", "AiClientError", "AiResponse", "AiUsage", "is_reasoning_model"]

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


#: 重试次数（不含首次）
MAX_RETRIES = 2

#: 单次非流式响应体积上限（16 MiB），防止恶意或异常网关打爆内存
MAX_RESPONSE_BYTES = 16 * 1024 * 1024

#: Anthropic API 版本头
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


def _origin(url: str) -> tuple[str, str, int | None]:
    parsed = urllib.parse.urlsplit(url)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    port = parsed.port
    if port is None:
        port = 443 if scheme == "https" else (80 if scheme == "http" else None)
    return scheme, host, port


class _NoCrossOriginRedirectHandler(urllib.request.HTTPRedirectHandler):
    """禁止自动跟随跨域 HTTP 重定向，且重定向目标仍须通过 Base URL 安全校验。"""

    def __init__(self, *, allow_lan: bool = False) -> None:
        super().__init__()
        self._allow_lan = allow_lan

    def redirect_request(
        self, req: urllib.request.Request, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> urllib.request.Request | None:
        try:
            validate_base_url(newurl, allow_lan=self._allow_lan)
        except ValueError as exc:
            raise urllib.error.HTTPError(req.full_url, code, str(exc), headers, fp) from exc
        if _origin(req.full_url) != _origin(newurl):
            raise urllib.error.HTTPError(req.full_url, code, f"禁止跨域重定向：{newurl}", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _build_ssl_context() -> ssl.SSLContext | None:
    """优先使用系统信任库（truststore，解决 Windows 代理/企业根证书问题），缺失时回落默认。"""
    try:
        import truststore  # type: ignore[import-not-found]

        ctx: ssl.SSLContext = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        return ctx
    except Exception:
        log.debug("services/ai_client.py:218 suppressed exception", exc_info=True)
        return None


def _build_opener(*, allow_lan: bool = False) -> urllib.request.OpenerDirector:
    handlers: list[Any] = [_NoCrossOriginRedirectHandler(allow_lan=allow_lan)]
    ctx = _build_ssl_context()
    if ctx is not None:
        handlers.append(urllib.request.HTTPSHandler(context=ctx))
    return urllib.request.build_opener(*handlers)


def _int_or_zero(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _parse_usage_openai(u: Any) -> AiUsage:
    if not isinstance(u, dict):
        return AiUsage()
    prompt_details = u.get("prompt_tokens_details") or {}
    completion_details = u.get("completion_tokens_details") or {}
    cached = _int_or_zero(prompt_details.get("cached_tokens")) if isinstance(prompt_details, dict) else 0
    if not cached:
        cached = _int_or_zero(u.get("prompt_cache_hit_tokens"))
    reasoning = _int_or_zero(completion_details.get("reasoning_tokens")) if isinstance(completion_details, dict) else 0
    return AiUsage(
        prompt_tokens=_int_or_zero(u.get("prompt_tokens")),
        completion_tokens=_int_or_zero(u.get("completion_tokens")),
        cached_tokens=cached,
        reasoning_tokens=reasoning,
    )


def _parse_retry_after(headers: Any) -> float | None:
    if not headers:
        return None
    raw = headers.get("Retry-After")
    if not raw:
        return None
    text = str(raw).strip()
    try:
        return max(0.0, min(30.0, float(text)))
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    delta = (dt - datetime.now(UTC)).total_seconds()
    return max(0.0, min(30.0, delta))


def _cancelled_error() -> AiClientError:
    err = AiClientError("已取消生成")
    err.retryable = False  # type: ignore[attr-defined]
    return err


def _sleep_backoff(attempt: int, retry_after: float | None, cancel_event: threading.Event | None) -> None:
    delay = retry_after if retry_after is not None else min(30.0, float(2**attempt))
    if delay <= 0:
        return
    if cancel_event is not None:
        if cancel_event.wait(delay):
            raise _cancelled_error()
    else:
        time.sleep(delay)


def _data_uri_to_anthropic_image(url: str) -> dict[str, Any] | None:
    """将 `data:image/png;base64,...` 转为 Anthropic image block。"""
    if not url.startswith("data:") or ";base64," not in url:
        return None
    head, b64 = url.split(";base64,", 1)
    media_type = head[5:].strip() or "image/png"
    return {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": media_type,
            "data": b64,
        },
    }


class AiClient:
    """多协议 AI 客户端（OpenAI Chat / Responses / Anthropic Messages / Ollama Native）。"""

    def __init__(self, config: AiConfig) -> None:
        self._config = config

    @property
    def protocol(self) -> str:
        return self._config.effective_protocol

    def _require_configured(self) -> None:
        if not self._config.configured:
            if self._config.requires_api_key:
                raise AiClientError("还没配置 API Key，先在设置里填一个")
            raise AiClientError("还没配置本地模型地址或模型名，先在设置里检查一下")

    def _validate_urls(self, url: str) -> None:
        allow_lan = bool(self._config.allow_lan)
        try:
            validate_base_url(self._config.base_url, allow_lan=allow_lan)
            validate_base_url(url, allow_lan=allow_lan)
            verify_resolved_host(url, allow_lan=allow_lan)
        except ValueError as exc:
            error = AiClientError(str(exc))
            error.retryable = False  # type: ignore[attr-defined]
            raise error from exc

    # ── OpenAI Chat Completions 构造 ──

    def _build_payload(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | None = None,
        response_format: dict[str, Any] | None = None,
        stream: bool = False,
        include_stream_usage: bool = True,
        max_tokens: int | None = None,
    ) -> bytes:
        payload: dict[str, Any] = {
            "model": self._config.model,
            "messages": _encode_messages_tool_names(messages),
        }
        eff_max_tokens = int(max_tokens) if max_tokens is not None else int(self._config.max_tokens)
        if _uses_max_completion_tokens(self._config.model, self._config.provider):
            payload["max_completion_tokens"] = eff_max_tokens
        else:
            payload["max_tokens"] = eff_max_tokens

        if not is_reasoning_model(self._config.model):
            payload["temperature"] = float(self._config.temperature)
        encoded_tools = _encode_tool_schemas(tools)
        if encoded_tools:
            payload["tools"] = encoded_tools
        if tool_choice:
            payload["tool_choice"] = tool_choice
        if response_format:
            payload["response_format"] = response_format
        if stream:
            payload["stream"] = True
            preset = find_provider(self._config.provider)
            if include_stream_usage and (preset is None or preset.supports_stream_usage):
                payload["stream_options"] = {"include_usage": True}
        return json.dumps(payload, ensure_ascii=False).encode("utf-8")

    # ── OpenAI Responses API 构造 ──

    def _build_responses_payload(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | None = None,
        stream: bool = False,
        max_tokens: int | None = None,
    ) -> bytes:
        instructions_parts: list[str] = []
        input_items: list[dict[str, Any]] = []
        for msg in messages:
            role = str(msg.get("role") or "user")
            content = msg.get("content")
            if role == "system":
                if isinstance(content, str) and content.strip():
                    instructions_parts.append(content)
                continue
            if role == "tool":
                input_items.append(
                    {
                        "type": "function_call_output",
                        "call_id": str(msg.get("tool_call_id") or ""),
                        "output": str(content or ""),
                    }
                )
                continue
            if role == "assistant" and msg.get("tool_calls"):
                if isinstance(content, str) and content.strip():
                    input_items.append({"role": "assistant", "content": content})
                for tc in msg.get("tool_calls") or []:
                    fn = tc.get("function") or {}
                    input_items.append(
                        {
                            "type": "function_call",
                            "call_id": str(tc.get("id") or ""),
                            "name": _encode_tool_name(str(fn.get("name") or "")),
                            "arguments": str(fn.get("arguments") or "{}"),
                        }
                    )
                continue
            if isinstance(content, list):
                converted_blocks: list[dict[str, Any]] = []
                for blk in content:
                    if not isinstance(blk, dict):
                        continue
                    btype = blk.get("type")
                    if btype == "text":
                        converted_blocks.append({"type": "input_text", "text": str(blk.get("text") or "")})
                    elif btype == "image_url":
                        img = blk.get("image_url") or {}
                        if isinstance(img, dict) and img.get("url"):
                            converted_blocks.append({"type": "input_image", "image_url": str(img["url"])})
                input_items.append({"role": role, "content": converted_blocks})
            else:
                input_items.append({"role": role, "content": str(content or "")})

        eff_max_tokens = int(max_tokens) if max_tokens is not None else int(self._config.max_tokens)
        payload: dict[str, Any] = {
            "model": self._config.model,
            "input": input_items,
            "max_output_tokens": eff_max_tokens,
            "store": False,
        }
        if instructions_parts:
            payload["instructions"] = "\n\n".join(instructions_parts)
        if not is_reasoning_model(self._config.model):
            payload["temperature"] = float(self._config.temperature)
        if tools:
            mapped_tools: list[dict[str, Any]] = []
            for t in tools:
                fn = t.get("function") if isinstance(t, dict) else None
                if isinstance(fn, dict):
                    mapped_tools.append(
                        {
                            "type": "function",
                            "name": _encode_tool_name(str(fn.get("name") or "")),
                            "description": str(fn.get("description") or ""),
                            "parameters": fn.get("parameters") or {"type": "object", "properties": {}},
                        }
                    )
            if mapped_tools:
                payload["tools"] = mapped_tools
        if tool_choice:
            payload["tool_choice"] = tool_choice
        if stream:
            payload["stream"] = True
        return json.dumps(payload, ensure_ascii=False).encode("utf-8")

    # ── Anthropic Messages API 构造 ──

    def _build_anthropic_payload(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        stream: bool = False,
        max_tokens: int | None = None,
    ) -> bytes:
        system_parts: list[str] = []
        converted: list[dict[str, Any]] = []
        for msg in messages:
            role = str(msg.get("role") or "user")
            content = msg.get("content")
            if role == "system":
                if isinstance(content, str) and content.strip():
                    system_parts.append(content)
                continue
            if role == "tool":
                block = {
                    "type": "tool_result",
                    "tool_use_id": str(msg.get("tool_call_id") or ""),
                    "content": str(content or ""),
                }
                # 连续 tool_result 合并到同一 user 消息中
                if converted and converted[-1]["role"] == "user" and isinstance(converted[-1]["content"], list):
                    converted[-1]["content"].append(block)
                else:
                    converted.append({"role": "user", "content": [block]})
                continue
            if role == "assistant":
                blocks: list[dict[str, Any]] = []
                if isinstance(content, str) and content.strip():
                    blocks.append({"type": "text", "text": content})
                for tc in msg.get("tool_calls") or []:
                    fn = tc.get("function") or {}
                    raw_args = fn.get("arguments") or "{}"
                    try:
                        parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                    except json.JSONDecodeError:
                        parsed_args = {}
                    blocks.append(
                        {
                            "type": "tool_use",
                            "id": str(tc.get("id") or ""),
                            "name": _encode_tool_name(str(fn.get("name") or "")),
                            "input": parsed_args if isinstance(parsed_args, dict) else {},
                        }
                    )
                if blocks:
                    converted.append({"role": "assistant", "content": blocks})
                continue
            # user message
            if isinstance(content, list):
                u_blocks: list[dict[str, Any]] = []
                for blk in content:
                    if not isinstance(blk, dict):
                        continue
                    if blk.get("type") == "text":
                        u_blocks.append({"type": "text", "text": str(blk.get("text") or "")})
                    elif blk.get("type") == "image_url":
                        img = blk.get("image_url") or {}
                        if isinstance(img, dict) and img.get("url"):
                            ab = _data_uri_to_anthropic_image(str(img["url"]))
                            if ab:
                                u_blocks.append(ab)
                converted.append({"role": "user", "content": u_blocks or [{"type": "text", "text": ""}]})
            else:
                converted.append({"role": "user", "content": str(content or "")})

        # Anthropic 协议不传 temperature/top_p/top_k，避免 Claude 4.x 与思考模式参数冲突
        eff_max_tokens = int(max_tokens) if max_tokens is not None else int(self._config.max_tokens)
        payload: dict[str, Any] = {
            "model": self._config.model,
            "max_tokens": eff_max_tokens,
            "messages": converted,
        }
        if system_parts:
            payload["system"] = "\n\n".join(system_parts)
        if tools:
            a_tools: list[dict[str, Any]] = []
            for t in tools:
                fn = t.get("function") if isinstance(t, dict) else None
                if isinstance(fn, dict):
                    a_tools.append(
                        {
                            "name": _encode_tool_name(str(fn.get("name") or "")),
                            "description": str(fn.get("description") or ""),
                            "input_schema": fn.get("parameters") or {"type": "object", "properties": {}},
                        }
                    )
            if a_tools:
                payload["tools"] = a_tools
        if stream:
            payload["stream"] = True
        return json.dumps(payload, ensure_ascii=False).encode("utf-8")

    # ── Ollama Native API 构造 ──

    def _build_ollama_payload(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        stream: bool = False,
        max_tokens: int | None = None,
    ) -> bytes:
        ollama_msgs: list[dict[str, Any]] = []
        for msg in messages:
            if not isinstance(msg, dict):
                continue
            item = dict(msg)
            tcs = item.get("tool_calls")
            if isinstance(tcs, list) and tcs:
                norm_tcs: list[dict[str, Any]] = []
                for tc in tcs:
                    if not isinstance(tc, dict):
                        continue
                    fn = tc.get("function") or {}
                    raw_args = fn.get("arguments")
                    if isinstance(raw_args, str):
                        try:
                            parsed_args = json.loads(raw_args) if raw_args.strip() else {}
                        except json.JSONDecodeError:
                            parsed_args = {}
                    elif isinstance(raw_args, dict):
                        parsed_args = raw_args
                    else:
                        parsed_args = {}
                    norm_tcs.append(
                        {
                            "function": {
                                "name": _encode_tool_name(str(fn.get("name") or "")),
                                "arguments": parsed_args if isinstance(parsed_args, dict) else {},
                            }
                        }
                    )
                item["tool_calls"] = norm_tcs
            ollama_msgs.append(item)
        ollama_payload: dict[str, Any] = {
            "model": self._config.model,
            "messages": ollama_msgs,
            "stream": stream,
        }
        encoded_tools = _encode_tool_schemas(tools)
        if encoded_tools:
            ollama_payload["tools"] = encoded_tools
        if max_tokens is not None:
            ollama_payload["options"] = {"num_predict": int(max_tokens)}
        return json.dumps(ollama_payload, ensure_ascii=False).encode("utf-8")

    # ── Headers & Endpoint ──

    def _auth_headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "EVE-Industrial-Assistant/ai",
        }
        if self.protocol == "anthropic_messages":
            if self._config.api_key:
                headers["x-api-key"] = self._config.api_key
            headers["anthropic-version"] = ANTHROPIC_VERSION
        else:
            if self._config.api_key:
                headers["Authorization"] = f"Bearer {self._config.api_key}"
        return headers

    def _endpoint_url(self) -> str:
        base = self._config.base_url.rstrip("/")
        proto = self.protocol
        if proto == "openai_responses":
            return f"{base}/responses"
        if proto == "anthropic_messages":
            return f"{base}/messages"
        if proto == "ollama_native":
            if base.endswith("/v1"):
                base = base[:-3].rstrip("/")
            return f"{base}/api/chat"
        return f"{base}/chat/completions"

    # ── 公开接口 ──

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | None = None,
        response_format: dict[str, Any] | None = None,
        timeout: float | None = None,
        max_tokens: int | None = None,
    ) -> AiResponse:
        """发一次非流式对话。失败抛 `AiClientError`（消息已是中文）。"""
        self._require_configured()
        proto = self.protocol
        if proto == "openai_responses":
            body = self._build_responses_payload(
                messages, tools=tools, tool_choice=tool_choice, stream=False, max_tokens=max_tokens
            )
        elif proto == "anthropic_messages":
            body = self._build_anthropic_payload(messages, tools=tools, stream=False, max_tokens=max_tokens)
        elif proto == "ollama_native":
            body = self._build_ollama_payload(messages, tools=tools, stream=False, max_tokens=max_tokens)
        else:
            body = self._build_payload(
                messages,
                tools=tools,
                tool_choice=tool_choice,
                response_format=response_format,
                stream=False,
                max_tokens=max_tokens,
            )

        url = self._endpoint_url()
        headers = self._auth_headers()

        use_response_format = response_format
        retried_without_rf = False
        last_error = ""
        for attempt in range(MAX_RETRIES + 1):
            try:
                raw = self._post(url, body, headers, timeout or self._config.timeout)
                if proto == "openai_responses":
                    return self._parse_responses(raw)
                if proto == "anthropic_messages":
                    return self._parse_anthropic(raw)
                if proto == "ollama_native":
                    return self._parse_ollama(raw)
                return self._parse(raw)
            except AiClientError as exc:
                if (
                    proto == "openai_chat"
                    and use_response_format is not None
                    and not retried_without_rf
                    and getattr(exc, "status_code", 0) == 400
                ):
                    use_response_format = None
                    retried_without_rf = True
                    body = self._build_payload(
                        messages,
                        tools=tools,
                        tool_choice=tool_choice,
                        response_format=None,
                        stream=False,
                        max_tokens=max_tokens,
                    )
                    log.info("网关不支持 response_format，自动去掉后重试")
                    continue
                if getattr(exc, "retryable", False) is False:
                    raise
                last_error = str(exc)
                log.warning("AI 调用失败（第 %d 次）：%s", attempt + 1, last_error)
                if attempt < MAX_RETRIES:
                    _sleep_backoff(attempt, getattr(exc, "retry_after", None), None)
        raise AiClientError(last_error or "AI 调用失败")

    def chat_stream(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | None = None,
        response_format: dict[str, Any] | None = None,
        timeout: float | None = None,
        max_tokens: int | None = None,
        on_delta: Callable[[str, str], Any] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> AiResponse:
        """流式对话（SSE / NDJSON）。`on_delta(kind, text)` 实时回调 `reasoning` / `content` 增量。"""
        self._require_configured()
        if cancel_event is not None and cancel_event.is_set():
            raise _cancelled_error()

        proto = self.protocol
        url = self._endpoint_url()
        headers = self._auth_headers()
        req_timeout = timeout or self._config.timeout

        include_usage = True
        retried_without_stream_options = False
        eff_response_format = response_format
        retried_without_rf = False
        last_error = ""
        for attempt in range(MAX_RETRIES + 1):
            if cancel_event is not None and cancel_event.is_set():
                raise _cancelled_error()

            if proto == "openai_responses":
                body = self._build_responses_payload(
                    messages, tools=tools, tool_choice=tool_choice, stream=True, max_tokens=max_tokens
                )
            elif proto == "anthropic_messages":
                body = self._build_anthropic_payload(messages, tools=tools, stream=True, max_tokens=max_tokens)
            elif proto == "ollama_native":
                body = self._build_ollama_payload(messages, tools=tools, stream=True, max_tokens=max_tokens)
            else:
                body = self._build_payload(
                    messages,
                    tools=tools,
                    tool_choice=tool_choice,
                    response_format=eff_response_format,
                    stream=True,
                    include_stream_usage=include_usage,
                    max_tokens=max_tokens,
                )

            try:
                if proto == "openai_responses":
                    return self._post_stream_responses(
                        url, body, headers, req_timeout, on_delta=on_delta, cancel_event=cancel_event
                    )
                if proto == "anthropic_messages":
                    return self._post_stream_anthropic(
                        url, body, headers, req_timeout, on_delta=on_delta, cancel_event=cancel_event
                    )
                if proto == "ollama_native":
                    return self._post_stream_ollama(
                        url, body, headers, req_timeout, on_delta=on_delta, cancel_event=cancel_event
                    )
                return self._post_stream(url, body, headers, req_timeout, on_delta=on_delta, cancel_event=cancel_event)
            except AiClientError as exc:
                # 兼容旧网关：若带 response_format 或 stream_options 返回 400，自动降级去掉后重试
                if (
                    proto == "openai_chat"
                    and eff_response_format is not None
                    and not retried_without_rf
                    and getattr(exc, "status_code", 0) == 400
                ):
                    eff_response_format = None
                    retried_without_rf = True
                    log.info("流式网关不支持 response_format，自动去掉后重试")
                    continue
                if (
                    proto == "openai_chat"
                    and include_usage
                    and not retried_without_stream_options
                    and getattr(exc, "status_code", 0) == 400
                ):
                    include_usage = False
                    retried_without_stream_options = True
                    log.info("流式网关不支持 stream_options，自动去掉后重试")
                    continue
                if getattr(exc, "retryable", False) is False:
                    raise
                last_error = str(exc)
                log.warning("AI 流式调用失败（第 %d 次）：%s", attempt + 1, last_error)
                if attempt < MAX_RETRIES:
                    _sleep_backoff(attempt, getattr(exc, "retry_after", None), cancel_event)
        raise AiClientError(last_error or "AI 调用失败")

    def test_connection(self) -> tuple[bool, str]:
        """配置页的「测试连接」。**不抛异常**，返回 (是否成功, 文案)。"""
        cap = 30.0 if is_reasoning_model(self._config.model) else 15.0
        try:
            response = self.chat(
                [{"role": "user", "content": "ping"}],
                timeout=min(cap, self._config.timeout),
            )
        except AiClientError as exc:
            return False, str(exc)
        model = response.model or self._config.model
        return True, f"连接正常 · {model} · {response.usage.total} tokens"

    @staticmethod
    def _extract_model_context_length(row: dict[str, Any]) -> int:
        """从 `/models` 单条元数据中探测上下文窗口（兼容 OpenRouter / vLLM / LM Studio / Gemini / 通用网关）。"""
        for key in (
            "context_length",
            "context_window",
            "max_model_len",
            "input_token_limit",
            "max_input_tokens",
            "max_context_length",
        ):
            val = _int_or_zero(row.get(key))
            if val >= 2048:
                return val
        top_provider = row.get("top_provider")
        if isinstance(top_provider, dict):
            val = _int_or_zero(top_provider.get("context_length"))
            if val >= 2048:
                return val
        return 0

    def list_models_with_meta(self, timeout: float = 20.0) -> tuple[list[str], dict[str, int]]:
        """拉服务商支持的模型 id 及其元数据上报的上下文窗口映射 `{model_id: context_window}`。"""
        self._require_configured()
        base = self._config.base_url.rstrip("/")
        proto = self.protocol
        if proto == "ollama_native":
            if base.endswith("/v1"):
                base = base[:-3].rstrip("/")
            url = f"{base}/api/tags"
            headers = {"User-Agent": "EVE-Industrial-Assistant/ai"}
        else:
            url = f"{base}/models"
            headers = self._auth_headers()
            headers.pop("Content-Type", None)

        raw = self._request("GET", url, None, headers, timeout)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AiClientError("模型列表不是 JSON，可能 Base URL 填错了") from exc

        ctx_map: dict[str, int] = {}
        if proto == "ollama_native":
            rows = data.get("models") if isinstance(data, dict) else None
            models = sorted({str(row.get("name")) for row in rows or [] if isinstance(row, dict) and row.get("name")})
            for row in rows or []:
                if isinstance(row, dict) and row.get("name"):
                    ctx = self._extract_model_context_length(row)
                    if ctx > 0:
                        ctx_map[str(row["name"])] = ctx
        else:
            rows = data.get("data") if isinstance(data, dict) else None
            models = sorted({str(row.get("id")) for row in rows or [] if isinstance(row, dict) and row.get("id")})
            for row in rows or []:
                if isinstance(row, dict) and row.get("id"):
                    ctx = self._extract_model_context_length(row)
                    if ctx > 0:
                        ctx_map[str(row["id"])] = ctx
        if not models:
            raise AiClientError("服务商没有返回任何模型，可能不支持自动拉取模型列表")
        return models, ctx_map

    def list_models(self, timeout: float = 20.0) -> list[str]:
        """拉服务商支持的模型 id。支持 OpenAI `/models`、Anthropic `/models` 与 Ollama `/api/tags`。"""
        models, _ctx = self.list_models_with_meta(timeout=timeout)
        return models

    # ── 内部网络与流式解析 ──

    def _post(self, url: str, body: bytes, headers: dict[str, str], timeout: float) -> bytes:
        return self._request("POST", url, body, headers, timeout)

    def _post_stream(
        self,
        url: str,
        body: bytes,
        headers: dict[str, str],
        timeout: float,
        *,
        on_delta: Callable[[str, str], Any] | None,
        cancel_event: threading.Event | None,
    ) -> AiResponse:
        self._validate_urls(url)
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        opener = _build_opener(allow_lan=bool(self._config.allow_lan))
        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        tool_calls_by_idx: dict[int, dict[str, Any]] = {}
        last_tc_idx = -1
        usage = AiUsage()
        model = ""
        finish_reason = ""
        think_splitter = _ThinkStreamSplitter()

        try:
            response = opener.open(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            raise self._http_error(exc) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            error = AiClientError(f"连不上模型服务：{exc}")
            error.retryable = True  # type: ignore[attr-defined]
            raise error from exc

        emitted_any = False

        def _emit(kind: str, piece: str) -> None:
            nonlocal emitted_any
            if not piece:
                return
            if kind == "reasoning":
                reasoning_parts.append(piece)
            else:
                content_parts.append(piece)
            if on_delta is not None:
                emitted_any = True
                on_delta(kind, piece)

        try:
            for raw_line in response:
                if cancel_event is not None and cancel_event.is_set():
                    response.close()
                    for k, p in think_splitter.flush():
                        _emit(k, p)
                    err = _cancelled_error()
                    err.partial_response = AiResponse(  # type: ignore[attr-defined]
                        content="".join(content_parts),
                        reasoning="".join(reasoning_parts),
                        tool_calls=[tool_calls_by_idx[i] for i in sorted(tool_calls_by_idx)],
                        usage=usage,
                        model=model,
                        finish_reason=finish_reason,
                    )
                    raise err
                line = raw_line.decode("utf-8", "replace").rstrip("\r\n")
                if not line or line.startswith(":") or not line.startswith("data:"):
                    continue
                payload_str = line[5:].lstrip()
                if not payload_str:
                    continue
                if payload_str == "[DONE]":
                    break
                try:
                    chunk = json.loads(payload_str)
                except json.JSONDecodeError as exc:
                    raise AiClientError("模型返回的流式数据不是合法 JSON") from exc
                if not isinstance(chunk, dict):
                    continue
                if chunk.get("error"):
                    err_obj = chunk["error"]
                    msg = err_obj.get("message") or err_obj if isinstance(err_obj, dict) else err_obj
                    err = AiClientError(f"模型报错：{msg}")
                    err.retryable = False  # type: ignore[attr-defined]
                    raise err
                if chunk.get("model"):
                    model = str(chunk["model"])
                if isinstance(chunk.get("usage"), dict):
                    usage = _parse_usage_openai(chunk["usage"])
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                first = choices[0] if isinstance(choices[0], dict) else {}
                if first.get("finish_reason"):
                    finish_reason = str(first["finish_reason"])
                delta = first.get("delta") or {}
                if not isinstance(delta, dict):
                    continue
                r_piece = delta.get("reasoning_content") or delta.get("reasoning")
                if r_piece:
                    _emit("reasoning", str(r_piece))
                c_piece = delta.get("content")
                if c_piece:
                    for k, p in think_splitter.feed(str(c_piece)):
                        _emit(k, p)
                for tc in delta.get("tool_calls") or []:
                    if not isinstance(tc, dict):
                        continue
                    raw_idx = tc.get("index")
                    if raw_idx is None:
                        tc_id = str(tc.get("id") or "")
                        if last_tc_idx < 0:
                            idx = 0
                        elif tc_id and tool_calls_by_idx.get(last_tc_idx, {}).get("id") not in ("", tc_id):
                            idx = last_tc_idx + 1
                        else:
                            idx = last_tc_idx
                    else:
                        idx = _int_or_zero(raw_idx)
                    last_tc_idx = max(last_tc_idx, idx)
                    entry = tool_calls_by_idx.setdefault(
                        idx,
                        {"id": "", "type": "function", "function": {"name": "", "arguments": ""}},
                    )
                    if tc.get("id"):
                        entry["id"] = str(tc["id"])
                    if tc.get("type"):
                        entry["type"] = str(tc["type"])
                    fn = tc.get("function") or {}
                    if isinstance(fn, dict):
                        if fn.get("name"):
                            entry["function"]["name"] += str(fn["name"])
                        if fn.get("arguments") is not None:
                            entry["function"]["arguments"] += str(fn["arguments"])
            for k, p in think_splitter.flush():
                _emit(k, p)
        except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
            for k, p in think_splitter.flush():
                _emit(k, p)
            if cancel_event is not None and cancel_event.is_set():
                err = _cancelled_error()
                err.partial_response = AiResponse(  # type: ignore[attr-defined]
                    content="".join(content_parts),
                    reasoning="".join(reasoning_parts),
                    tool_calls=[tool_calls_by_idx[i] for i in sorted(tool_calls_by_idx)],
                    usage=usage,
                    model=model,
                    finish_reason=finish_reason,
                )
                raise err from exc
            err = AiClientError(f"流式传输中断：{exc}")
            err.retryable = not emitted_any  # type: ignore[attr-defined]
            raise err from exc
        finally:
            response.close()

        return AiResponse(
            content="".join(content_parts),
            reasoning="".join(reasoning_parts),
            tool_calls=_decode_tool_calls([tool_calls_by_idx[i] for i in sorted(tool_calls_by_idx)]),
            usage=usage,
            model=model,
            finish_reason=finish_reason,
        )

    def _post_stream_responses(
        self,
        url: str,
        body: bytes,
        headers: dict[str, str],
        timeout: float,
        *,
        on_delta: Callable[[str, str], Any] | None,
        cancel_event: threading.Event | None,
    ) -> AiResponse:
        self._validate_urls(url)
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        opener = _build_opener(allow_lan=bool(self._config.allow_lan))
        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        tool_calls_by_item: dict[str, dict[str, Any]] = {}
        tool_order: list[str] = []
        usage = AiUsage()
        model = ""
        finish_reason = ""
        emitted_any = False

        try:
            response = opener.open(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            raise self._http_error(exc) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            error = AiClientError(f"连不上模型服务：{exc}")
            error.retryable = True  # type: ignore[attr-defined]
            raise error from exc

        try:
            for raw_line in response:
                if cancel_event is not None and cancel_event.is_set():
                    response.close()
                    err = _cancelled_error()
                    err.partial_response = AiResponse(  # type: ignore[attr-defined]
                        content="".join(content_parts),
                        reasoning="".join(reasoning_parts),
                        tool_calls=[tool_calls_by_item[k] for k in tool_order],
                        usage=usage,
                        model=model,
                        finish_reason=finish_reason,
                    )
                    raise err
                line = raw_line.decode("utf-8", "replace").rstrip("\r\n")
                if not line.startswith("data:"):
                    continue
                payload_str = line[5:].lstrip()
                if not payload_str or payload_str == "[DONE]":
                    continue
                try:
                    ev = json.loads(payload_str)
                except json.JSONDecodeError:
                    continue
                if not isinstance(ev, dict):
                    continue
                ev_type = str(ev.get("type") or "")
                if ev_type == "response.output_text.delta":
                    piece = str(ev.get("delta") or "")
                    if piece:
                        content_parts.append(piece)
                        if on_delta is not None:
                            emitted_any = True
                            on_delta("content", piece)
                elif ev_type in ("response.reasoning_summary_text.delta", "response.reasoning.delta"):
                    piece = str(ev.get("delta") or "")
                    if piece:
                        reasoning_parts.append(piece)
                        if on_delta is not None:
                            emitted_any = True
                            on_delta("reasoning", piece)
                elif ev_type == "response.output_item.added":
                    item = ev.get("item") or {}
                    if isinstance(item, dict) and item.get("type") == "function_call":
                        item_id = str(item.get("id") or item.get("call_id") or f"call_{len(tool_order)}")
                        if item_id not in tool_calls_by_item:
                            tool_order.append(item_id)
                        tool_calls_by_item[item_id] = {
                            "id": str(item.get("call_id") or item_id),
                            "type": "function",
                            "function": {
                                "name": str(item.get("name") or ""),
                                "arguments": str(item.get("arguments") or ""),
                            },
                        }
                elif ev_type == "response.function_call_arguments.delta":
                    item_id = str(ev.get("item_id") or "")
                    if item_id in tool_calls_by_item:
                        tool_calls_by_item[item_id]["function"]["arguments"] += str(ev.get("delta") or "")
                elif ev_type == "response.completed":
                    resp_obj = ev.get("response") or {}
                    if isinstance(resp_obj, dict):
                        model = str(resp_obj.get("model") or model)
                        finish_reason = str(resp_obj.get("status") or "completed")
                        u = resp_obj.get("usage") or {}
                        if isinstance(u, dict):
                            in_det = u.get("input_tokens_details") or {}
                            out_det = u.get("output_tokens_details") or {}
                            usage = AiUsage(
                                prompt_tokens=_int_or_zero(u.get("input_tokens")),
                                completion_tokens=_int_or_zero(u.get("output_tokens")),
                                cached_tokens=_int_or_zero(in_det.get("cached_tokens"))
                                if isinstance(in_det, dict)
                                else 0,
                                reasoning_tokens=_int_or_zero(out_det.get("reasoning_tokens"))
                                if isinstance(out_det, dict)
                                else 0,
                            )
                elif ev_type == "error":
                    msg = (ev.get("error") or {}).get("message") if isinstance(ev.get("error"), dict) else ev
                    err = AiClientError(f"模型报错：{msg}")
                    err.retryable = False  # type: ignore[attr-defined]
                    raise err
        except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
            err = AiClientError(f"流式传输中断：{exc}")
            err.retryable = not emitted_any  # type: ignore[attr-defined]
            raise err from exc
        finally:
            response.close()

        return AiResponse(
            content="".join(content_parts),
            reasoning="".join(reasoning_parts),
            tool_calls=_decode_tool_calls([tool_calls_by_item[k] for k in tool_order]),
            usage=usage,
            model=model,
            finish_reason=finish_reason,
        )

    def _post_stream_anthropic(
        self,
        url: str,
        body: bytes,
        headers: dict[str, str],
        timeout: float,
        *,
        on_delta: Callable[[str, str], Any] | None,
        cancel_event: threading.Event | None,
    ) -> AiResponse:
        self._validate_urls(url)
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        opener = _build_opener(allow_lan=bool(self._config.allow_lan))
        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        tool_calls_by_idx: dict[int, dict[str, Any]] = {}
        usage = AiUsage()
        model = ""
        finish_reason = ""
        emitted_any = False

        try:
            response = opener.open(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            raise self._http_error(exc) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            error = AiClientError(f"连不上模型服务：{exc}")
            error.retryable = True  # type: ignore[attr-defined]
            raise error from exc

        try:
            for raw_line in response:
                if cancel_event is not None and cancel_event.is_set():
                    response.close()
                    err = _cancelled_error()
                    err.partial_response = AiResponse(  # type: ignore[attr-defined]
                        content="".join(content_parts),
                        reasoning="".join(reasoning_parts),
                        tool_calls=[tool_calls_by_idx[i] for i in sorted(tool_calls_by_idx)],
                        usage=usage,
                        model=model,
                        finish_reason=finish_reason,
                    )
                    raise err
                line = raw_line.decode("utf-8", "replace").rstrip("\r\n")
                if not line.startswith("data:"):
                    continue
                payload_str = line[5:].lstrip()
                if not payload_str:
                    continue
                try:
                    ev = json.loads(payload_str)
                except json.JSONDecodeError:
                    continue
                if not isinstance(ev, dict):
                    continue
                ev_type = str(ev.get("type") or "")
                if ev_type == "message_start":
                    msg_obj = ev.get("message") or {}
                    if isinstance(msg_obj, dict):
                        model = str(msg_obj.get("model") or model)
                        u = msg_obj.get("usage") or {}
                        if isinstance(u, dict):
                            usage.prompt_tokens = _int_or_zero(u.get("input_tokens"))
                            usage.cached_tokens = _int_or_zero(u.get("cache_read_input_tokens"))
                elif ev_type == "content_block_start":
                    idx = _int_or_zero(ev.get("index"))
                    blk = ev.get("content_block") or {}
                    if isinstance(blk, dict) and blk.get("type") == "tool_use":
                        tool_calls_by_idx[idx] = {
                            "id": str(blk.get("id") or ""),
                            "type": "function",
                            "function": {"name": str(blk.get("name") or ""), "arguments": ""},
                        }
                elif ev_type == "content_block_delta":
                    idx = _int_or_zero(ev.get("index"))
                    delta = ev.get("delta") or {}
                    if not isinstance(delta, dict):
                        continue
                    dtype = delta.get("type")
                    if dtype == "text_delta":
                        piece = str(delta.get("text") or "")
                        if piece:
                            content_parts.append(piece)
                            if on_delta is not None:
                                emitted_any = True
                                on_delta("content", piece)
                    elif dtype == "thinking_delta":
                        piece = str(delta.get("thinking") or "")
                        if piece:
                            reasoning_parts.append(piece)
                            if on_delta is not None:
                                emitted_any = True
                                on_delta("reasoning", piece)
                    elif dtype == "input_json_delta" and idx in tool_calls_by_idx:
                        tool_calls_by_idx[idx]["function"]["arguments"] += str(delta.get("partial_json") or "")
                elif ev_type == "message_delta":
                    delta = ev.get("delta") or {}
                    if isinstance(delta, dict) and delta.get("stop_reason"):
                        finish_reason = str(delta["stop_reason"])
                    u = ev.get("usage") or {}
                    if isinstance(u, dict) and u.get("output_tokens") is not None:
                        usage.completion_tokens = _int_or_zero(u.get("output_tokens"))
                elif ev_type == "error":
                    err_obj = ev.get("error") or {}
                    msg = err_obj.get("message") if isinstance(err_obj, dict) else err_obj
                    err = AiClientError(f"模型报错：{msg}")
                    err.retryable = False  # type: ignore[attr-defined]
                    raise err
        except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
            err = AiClientError(f"流式传输中断：{exc}")
            err.retryable = not emitted_any  # type: ignore[attr-defined]
            raise err from exc
        finally:
            response.close()

        return AiResponse(
            content="".join(content_parts),
            reasoning="".join(reasoning_parts),
            tool_calls=_decode_tool_calls([tool_calls_by_idx[i] for i in sorted(tool_calls_by_idx)]),
            usage=usage,
            model=model,
            finish_reason=finish_reason,
        )

    def _post_stream_ollama(
        self,
        url: str,
        body: bytes,
        headers: dict[str, str],
        timeout: float,
        *,
        on_delta: Callable[[str, str], Any] | None,
        cancel_event: threading.Event | None,
    ) -> AiResponse:
        self._validate_urls(url)
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        opener = _build_opener(allow_lan=bool(self._config.allow_lan))
        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        tool_calls_acc: list[dict[str, Any]] = []
        usage = AiUsage()
        model = ""
        finish_reason = ""
        emitted_any = False
        think_splitter = _ThinkStreamSplitter()

        try:
            response = opener.open(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            raise self._http_error(exc) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            error = AiClientError(f"连不上本地 Ollama 服务：{exc}")
            error.retryable = True  # type: ignore[attr-defined]
            raise error from exc

        try:
            for raw_line in response:
                if cancel_event is not None and cancel_event.is_set():
                    response.close()
                    err = _cancelled_error()
                    err.partial_response = AiResponse(  # type: ignore[attr-defined]
                        content="".join(content_parts),
                        reasoning="".join(reasoning_parts),
                        usage=usage,
                        model=model,
                        finish_reason=finish_reason,
                    )
                    raise err
                line = raw_line.decode("utf-8", "replace").strip()
                if not line:
                    continue
                try:
                    chunk = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(chunk, dict):
                    continue
                if chunk.get("model"):
                    model = str(chunk["model"])
                msg = chunk.get("message") or {}
                if isinstance(msg, dict):
                    r_piece = msg.get("thinking") or ""
                    if r_piece:
                        reasoning_parts.append(str(r_piece))
                        if on_delta is not None:
                            emitted_any = True
                            on_delta("reasoning", str(r_piece))
                    c_piece = msg.get("content") or ""
                    if c_piece:
                        for k, p in think_splitter.feed(str(c_piece)):
                            if k == "reasoning":
                                reasoning_parts.append(p)
                            else:
                                content_parts.append(p)
                            if on_delta is not None:
                                emitted_any = True
                                on_delta(k, p)
                    raw_tcs = msg.get("tool_calls") or []
                    for tc in raw_tcs:
                        if not isinstance(tc, dict):
                            continue
                        fn = tc.get("function") or {}
                        if not isinstance(fn, dict) or not fn.get("name"):
                            continue
                        raw_args = fn.get("arguments")
                        args_str = (
                            raw_args if isinstance(raw_args, str) else json.dumps(raw_args or {}, ensure_ascii=False)
                        )
                        tool_calls_acc.append(
                            {
                                "id": str(tc.get("id") or f"ollama_call_{len(tool_calls_acc)}"),
                                "type": "function",
                                "function": {
                                    "name": str(fn.get("name") or ""),
                                    "arguments": args_str,
                                },
                            }
                        )
                if chunk.get("done"):
                    finish_reason = str(chunk.get("done_reason") or "stop")
                    usage = AiUsage(
                        prompt_tokens=_int_or_zero(chunk.get("prompt_eval_count")),
                        completion_tokens=_int_or_zero(chunk.get("eval_count")),
                    )
                    break
            for k, p in think_splitter.flush():
                if k == "reasoning":
                    reasoning_parts.append(p)
                else:
                    content_parts.append(p)
                if on_delta is not None:
                    on_delta(k, p)
        except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
            err = AiClientError(f"本地流式传输中断：{exc}")
            err.retryable = not emitted_any  # type: ignore[attr-defined]
            raise err from exc
        finally:
            response.close()

        return AiResponse(
            content="".join(content_parts),
            reasoning="".join(reasoning_parts),
            tool_calls=_decode_tool_calls(tool_calls_acc),
            usage=usage,
            model=model,
            finish_reason=finish_reason,
        )

    def _http_error(self, exc: urllib.error.HTTPError) -> AiClientError:
        detail = ""
        try:
            detail = exc.read(4096).decode("utf-8", "replace")[:300]
        except OSError:
            detail = ""
        message = _http_message(exc.code, detail)
        error = AiClientError(message)
        error.status_code = exc.code  # type: ignore[attr-defined]
        error.retryable = exc.code >= 500 or exc.code == 429  # type: ignore[attr-defined]
        error.retry_after = _parse_retry_after(getattr(exc, "headers", None))  # type: ignore[attr-defined]
        return error

    def _request(self, method: str, url: str, body: bytes | None, headers: dict[str, str], timeout: float) -> bytes:
        self._validate_urls(url)
        request = urllib.request.Request(url, data=body, headers=headers, method=method)
        opener = _build_opener(allow_lan=bool(self._config.allow_lan))
        try:
            with opener.open(request, timeout=timeout) as response:
                data: bytes = response.read(MAX_RESPONSE_BYTES + 1)
                if len(data) > MAX_RESPONSE_BYTES:
                    err = AiClientError("模型响应体过大，已中止读取")
                    err.retryable = False  # type: ignore[attr-defined]
                    raise err
                return data
        except urllib.error.HTTPError as exc:
            raise self._http_error(exc) from exc
        except TimeoutError as exc:
            error = AiClientError(f"模型响应超时（超过 {timeout:g}s），请重试或降低输出上限")
            error.retryable = False  # type: ignore[attr-defined]
            raise error from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                error = AiClientError(f"模型响应超时（超过 {timeout:g}s），请重试或降低输出上限")
                error.retryable = False  # type: ignore[attr-defined]
            else:
                error = AiClientError(f"连不上模型服务：{exc}")
                error.retryable = True  # type: ignore[attr-defined]
            raise error from exc

    # ── 非流式解析 ──

    def _parse(self, raw: bytes) -> AiResponse:
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AiClientError("模型返回的不是 JSON，可能 Base URL 填错了") from exc
        if not isinstance(data, dict):
            raise AiClientError("模型返回结构异常")
        if "error" in data and data["error"]:
            message = data["error"]
            if isinstance(message, dict):
                message = message.get("message") or message
            raise AiClientError(f"模型报错：{message}")

        choices = data.get("choices") or []
        if not choices:
            raise AiClientError("模型没有返回任何结果")
        first = choices[0] if isinstance(choices[0], dict) else {}
        message = first.get("message") or {}
        raw_content = str(message.get("content") or "")
        reasoning = str(message.get("reasoning_content") or message.get("reasoning") or "")
        if not reasoning and "<think>" in raw_content:
            reasoning, raw_content = _split_inline_think(raw_content)

        return AiResponse(
            content=raw_content,
            reasoning=reasoning,
            tool_calls=_decode_tool_calls(list(message.get("tool_calls") or [])),
            usage=_parse_usage_openai(data.get("usage")),
            model=str(data.get("model") or ""),
            finish_reason=str(first.get("finish_reason") or ""),
        )

    def _parse_responses(self, raw: bytes) -> AiResponse:
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AiClientError("模型返回的不是 JSON，可能 Base URL 填错了") from exc
        if not isinstance(data, dict):
            raise AiClientError("模型返回结构异常")
        if data.get("error"):
            err_obj = data["error"]
            msg = err_obj.get("message") if isinstance(err_obj, dict) else err_obj
            raise AiClientError(f"模型报错：{msg}")

        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        for item in data.get("output") or []:
            if not isinstance(item, dict):
                continue
            itype = item.get("type")
            if itype == "message":
                for blk in item.get("content") or []:
                    if isinstance(blk, dict) and blk.get("type") in ("output_text", "text"):
                        content_parts.append(str(blk.get("text") or ""))
            elif itype == "reasoning":
                for blk in item.get("summary") or []:
                    if isinstance(blk, dict) and blk.get("text"):
                        reasoning_parts.append(str(blk["text"]))
            elif itype == "function_call":
                tool_calls.append(
                    {
                        "id": str(item.get("call_id") or item.get("id") or ""),
                        "type": "function",
                        "function": {
                            "name": str(item.get("name") or ""),
                            "arguments": str(item.get("arguments") or "{}"),
                        },
                    }
                )
        u = data.get("usage") or {}
        in_det = u.get("input_tokens_details") or {} if isinstance(u, dict) else {}
        out_det = u.get("output_tokens_details") or {} if isinstance(u, dict) else {}
        usage = AiUsage(
            prompt_tokens=_int_or_zero(u.get("input_tokens")) if isinstance(u, dict) else 0,
            completion_tokens=_int_or_zero(u.get("output_tokens")) if isinstance(u, dict) else 0,
            cached_tokens=_int_or_zero(in_det.get("cached_tokens")) if isinstance(in_det, dict) else 0,
            reasoning_tokens=_int_or_zero(out_det.get("reasoning_tokens")) if isinstance(out_det, dict) else 0,
        )
        return AiResponse(
            content="".join(content_parts),
            reasoning="".join(reasoning_parts),
            tool_calls=_decode_tool_calls(tool_calls),
            usage=usage,
            model=str(data.get("model") or ""),
            finish_reason=str(data.get("status") or ""),
        )

    def _parse_anthropic(self, raw: bytes) -> AiResponse:
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AiClientError("模型返回的不是 JSON，可能 Base URL 填错了") from exc
        if not isinstance(data, dict):
            raise AiClientError("模型返回结构异常")
        if data.get("type") == "error" or data.get("error"):
            err_obj = data.get("error") or {}
            msg = err_obj.get("message") if isinstance(err_obj, dict) else err_obj
            raise AiClientError(f"模型报错：{msg}")

        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        for blk in data.get("content") or []:
            if not isinstance(blk, dict):
                continue
            btype = blk.get("type")
            if btype == "text":
                content_parts.append(str(blk.get("text") or ""))
            elif btype == "thinking":
                reasoning_parts.append(str(blk.get("thinking") or ""))
            elif btype == "tool_use":
                tool_calls.append(
                    {
                        "id": str(blk.get("id") or ""),
                        "type": "function",
                        "function": {
                            "name": str(blk.get("name") or ""),
                            "arguments": json.dumps(blk.get("input") or {}, ensure_ascii=False),
                        },
                    }
                )
        u = data.get("usage") or {}
        usage = AiUsage(
            prompt_tokens=_int_or_zero(u.get("input_tokens")) if isinstance(u, dict) else 0,
            completion_tokens=_int_or_zero(u.get("output_tokens")) if isinstance(u, dict) else 0,
            cached_tokens=_int_or_zero(u.get("cache_read_input_tokens")) if isinstance(u, dict) else 0,
        )
        return AiResponse(
            content="".join(content_parts),
            reasoning="".join(reasoning_parts),
            tool_calls=_decode_tool_calls(tool_calls),
            usage=usage,
            model=str(data.get("model") or ""),
            finish_reason=str(data.get("stop_reason") or ""),
        )

    def _parse_ollama(self, raw: bytes) -> AiResponse:
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AiClientError("本地 Ollama 返回的不是 JSON") from exc
        if not isinstance(data, dict):
            raise AiClientError("本地 Ollama 返回结构异常")
        if data.get("error"):
            raise AiClientError(f"Ollama 报错：{data['error']}")
        msg = data.get("message") or {}
        raw_content = str(msg.get("content") or "")
        reasoning = str(msg.get("thinking") or "")
        if not reasoning and "<think>" in raw_content:
            reasoning, raw_content = _split_inline_think(raw_content)
        raw_tcs = msg.get("tool_calls") or []
        ollama_tcs: list[dict[str, Any]] = []
        for idx, tc in enumerate(raw_tcs):
            if not isinstance(tc, dict):
                continue
            fn = tc.get("function") or {}
            if not isinstance(fn, dict) or not fn.get("name"):
                continue
            raw_args = fn.get("arguments")
            args_str = raw_args if isinstance(raw_args, str) else json.dumps(raw_args or {}, ensure_ascii=False)
            ollama_tcs.append(
                {
                    "id": str(tc.get("id") or f"ollama_call_{idx}"),
                    "type": "function",
                    "function": {
                        "name": str(fn.get("name") or ""),
                        "arguments": args_str,
                    },
                }
            )
        return AiResponse(
            content=raw_content,
            reasoning=reasoning,
            tool_calls=_decode_tool_calls(ollama_tcs),
            usage=AiUsage(
                prompt_tokens=_int_or_zero(data.get("prompt_eval_count")),
                completion_tokens=_int_or_zero(data.get("eval_count")),
            ),
            model=str(data.get("model") or ""),
            finish_reason=str(data.get("done_reason") or "stop"),
        )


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
