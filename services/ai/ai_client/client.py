"""AiClient 主类：协议分派、公开接口与重试编排。"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from typing import Any

from core.logger import log
from services.ai.ai_settings import AiConfig, validate_base_url, verify_resolved_host

from .errors import _cancelled_error
from .models import ANTHROPIC_VERSION, MAX_RETRIES, AiClientError, AiResponse, is_reasoning_model
from .parsing import _int_or_zero, _ParsingMixin
from .payloads import _PayloadMixin
from .streaming_native import _NativeStreamMixin
from .streaming_openai import _OpenAIStreamMixin
from .transport import _TransportMixin


def _sleep_backoff(attempt: int, retry_after: float | None, cancel_event: threading.Event | None) -> None:
    delay = retry_after if retry_after is not None else min(30.0, float(2**attempt))
    if delay <= 0:
        return
    if cancel_event is not None:
        if cancel_event.wait(delay):
            raise _cancelled_error()
    else:
        time.sleep(delay)


class AiClient(_PayloadMixin, _TransportMixin, _OpenAIStreamMixin, _NativeStreamMixin, _ParsingMixin):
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

    def _validate_urls(self, url: str) -> dict[tuple[str, int], list[str]]:
        allow_lan = bool(self._config.allow_lan)
        try:
            validate_base_url(self._config.base_url, allow_lan=allow_lan)
            validate_base_url(url, allow_lan=allow_lan)
            ips = verify_resolved_host(url, allow_lan=allow_lan)
        except ValueError as exc:
            error = AiClientError(str(exc))
            error.retryable = False  # type: ignore[attr-defined]
            raise error from exc
        if not ips:
            return {}
        from .transport import _origin

        _, host, port = _origin(url)
        if host and port is not None:
            return {(host, port): ips}
        return {}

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
