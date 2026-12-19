"""OpenAI 兼容的聊天客户端，只用标准库。

对外只抛 `AiClientError`；底层异常在 `chat()` 内收敛。本模块不得出现 `esi.evetech.net`。
"""

from __future__ import annotations

import http.client
import json
import re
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
from services.ai_settings import AiConfig, validate_base_url

__all__ = ["AiClient", "AiClientError", "AiResponse", "AiUsage", "is_reasoning_model"]

#: 重试次数（不含首次）
MAX_RETRIES = 2

_REASONING_MODEL_RE = re.compile(r"(?:^|[/:-])(o[134](?:$|[-_.])|deepseek-r1|deepseek-reasoner|qwq)")


def is_reasoning_model(model: str) -> bool:
    """判断模型是否为推理模型（DeepSeek-R1 / OpenAI o1/o3/o4 / QwQ 等）。"""
    name = str(model or "").strip().lower()
    if not name:
        return False
    return bool(_REASONING_MODEL_RE.search(name))


class AiClientError(RuntimeError):
    """AI 调用失败。`message` 是给用户看的中文文案。"""


@dataclass(slots=True)
class AiUsage:
    """一次调用的 token 用量。"""

    prompt_tokens: int = 0
    completion_tokens: int = 0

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
    #: 思考过程（DeepSeek / 部分推理模型的 `reasoning_content`）。空串 = 该模型不返回。
    reasoning: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    usage: AiUsage = field(default_factory=AiUsage)
    model: str = ""
    finish_reason: str = ""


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

    def redirect_request(
        self, req: urllib.request.Request, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> urllib.request.Request | None:
        try:
            validate_base_url(newurl)
        except ValueError as exc:
            raise urllib.error.HTTPError(req.full_url, code, str(exc), headers, fp) from exc
        if _origin(req.full_url) != _origin(newurl):
            raise urllib.error.HTTPError(req.full_url, code, f"禁止跨域重定向：{newurl}", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _int_or_zero(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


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


class AiClient:
    """`/v1/chat/completions` 的最小客户端。"""

    def __init__(self, config: AiConfig) -> None:
        self._config = config

    # ── 公开接口 ──

    def _build_payload(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | None = None,
        response_format: dict[str, Any] | None = None,
        stream: bool = False,
    ) -> bytes:
        payload: dict[str, Any] = {
            "model": self._config.model,
            "messages": messages,
            "max_tokens": int(self._config.max_tokens),
        }
        if not is_reasoning_model(self._config.model):
            payload["temperature"] = float(self._config.temperature)
        if tools:
            payload["tools"] = tools
        if tool_choice:
            payload["tool_choice"] = tool_choice
        if response_format:
            payload["response_format"] = response_format
        if stream:
            payload["stream"] = True
            payload["stream_options"] = {"include_usage": True}
        return json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def _auth_headers(self) -> dict[str, str]:
        return {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self._config.api_key}",
            "User-Agent": "EVE-Industrial-Assistant/ai",
        }

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | None = None,
        response_format: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> AiResponse:
        """发一次对话。失败抛 `AiClientError`（消息已是中文）。"""
        if not self._config.configured:
            raise AiClientError("还没配置 API Key，先在设置里填一个")

        body = self._build_payload(
            messages,
            tools=tools,
            tool_choice=tool_choice,
            response_format=response_format,
            stream=False,
        )
        url = f"{self._config.base_url}/chat/completions"
        headers = self._auth_headers()

        last_error = ""
        for attempt in range(MAX_RETRIES + 1):
            try:
                raw = self._post(url, body, headers, timeout or self._config.timeout)
                return self._parse(raw)
            except AiClientError as exc:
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
        on_delta: Callable[[str, str], Any] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> AiResponse:
        """流式对话（SSE）。`on_delta(kind, text)` 实时回调 `reasoning` / `content` 增量。"""
        if not self._config.configured:
            raise AiClientError("还没配置 API Key，先在设置里填一个")
        if cancel_event is not None and cancel_event.is_set():
            raise _cancelled_error()

        body = self._build_payload(
            messages,
            tools=tools,
            tool_choice=tool_choice,
            response_format=response_format,
            stream=True,
        )
        url = f"{self._config.base_url}/chat/completions"
        headers = self._auth_headers()
        req_timeout = timeout or self._config.timeout

        last_error = ""
        for attempt in range(MAX_RETRIES + 1):
            if cancel_event is not None and cancel_event.is_set():
                raise _cancelled_error()
            try:
                return self._post_stream(url, body, headers, req_timeout, on_delta=on_delta, cancel_event=cancel_event)
            except AiClientError as exc:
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

    # ── 内部 ──

    def list_models(self, timeout: float = 20.0) -> list[str]:
        """拉服务商支持的模型 id（OpenAI 兼容的 `GET {base_url}/models`）。

        返回去重排序后的 id。拿不到时抛 `AiClientError`（中文可读）——最常见的原因是
        base_url 不是标准 OpenAI 兼容端点（例如智谱的部分协议、或各家自建的网关）。
        """
        if not self._config.configured:
            raise AiClientError("还没配置 API Key，先在设置里填一个")
        url = f"{self._config.base_url.rstrip('/')}/models"
        headers = {
            "Authorization": f"Bearer {self._config.api_key}",
            "User-Agent": "EVE-Industrial-Assistant/ai",
        }
        raw = self._request("GET", url, None, headers, timeout)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AiClientError("模型列表不是 JSON，可能 Base URL 填错了") from exc
        rows = data.get("data") if isinstance(data, dict) else None
        models = sorted({str(row.get("id")) for row in rows or [] if isinstance(row, dict) and row.get("id")})
        if not models:
            raise AiClientError("服务商没有返回任何模型，可能不是标准 OpenAI 兼容端点（需要支持 GET /models）")
        return models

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
        try:
            validate_base_url(self._config.base_url)
            validate_base_url(url)
        except ValueError as exc:
            error = AiClientError(str(exc))
            error.retryable = False  # type: ignore[attr-defined]
            raise error from exc

        request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        opener = urllib.request.build_opener(_NoCrossOriginRedirectHandler())
        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        tool_calls_by_idx: dict[int, dict[str, Any]] = {}
        usage = AiUsage()
        model = ""
        finish_reason = ""

        try:
            response = opener.open(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            raise self._http_error(exc) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            error = AiClientError(f"连不上模型服务：{exc}")
            error.retryable = True  # type: ignore[attr-defined]
            raise error from exc

        emitted_any = False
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
                    u = chunk["usage"]
                    usage = AiUsage(
                        prompt_tokens=_int_or_zero(u.get("prompt_tokens")),
                        completion_tokens=_int_or_zero(u.get("completion_tokens")),
                    )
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
                    text = str(r_piece)
                    reasoning_parts.append(text)
                    if on_delta is not None:
                        emitted_any = True
                        on_delta("reasoning", text)
                c_piece = delta.get("content")
                if c_piece:
                    text = str(c_piece)
                    content_parts.append(text)
                    if on_delta is not None:
                        emitted_any = True
                        on_delta("content", text)
                for tc in delta.get("tool_calls") or []:
                    if not isinstance(tc, dict):
                        continue
                    idx = _int_or_zero(tc.get("index"))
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
        except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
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
            tool_calls=[tool_calls_by_idx[i] for i in sorted(tool_calls_by_idx)],
            usage=usage,
            model=model,
            finish_reason=finish_reason,
        )

    def _http_error(self, exc: urllib.error.HTTPError) -> AiClientError:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")[:300]
        except OSError:
            detail = ""
        message = _http_message(exc.code, detail)
        error = AiClientError(message)
        error.retryable = exc.code >= 500 or exc.code == 429  # type: ignore[attr-defined]
        error.retry_after = _parse_retry_after(getattr(exc, "headers", None))  # type: ignore[attr-defined]
        return error

    def _request(self, method: str, url: str, body: bytes | None, headers: dict[str, str], timeout: float) -> bytes:
        try:
            validate_base_url(self._config.base_url)
            validate_base_url(url)
        except ValueError as exc:
            error = AiClientError(str(exc))
            error.retryable = False  # type: ignore[attr-defined]
            raise error from exc
        request = urllib.request.Request(url, data=body, headers=headers, method=method)
        opener = urllib.request.build_opener(_NoCrossOriginRedirectHandler())
        try:
            with opener.open(request, timeout=timeout) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            raise self._http_error(exc) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            error = AiClientError(f"连不上模型服务：{exc}")
            error.retryable = True  # type: ignore[attr-defined]
            raise error from exc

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
        usage_raw = data.get("usage") or {}
        return AiResponse(
            content=str(message.get("content") or ""),
            # 各家字段名略有差异：OpenAI 兼容推理模型用 reasoning_content，
            # 有的网关用 reasoning。都认，取不到就是空串（界面上就不显示折叠块）。
            reasoning=str(message.get("reasoning_content") or message.get("reasoning") or ""),
            tool_calls=list(message.get("tool_calls") or []),
            usage=AiUsage(
                prompt_tokens=_int_or_zero(usage_raw.get("prompt_tokens")),
                completion_tokens=_int_or_zero(usage_raw.get("completion_tokens")),
            ),
            model=str(data.get("model") or ""),
            finish_reason=str(first.get("finish_reason") or ""),
        )


def _sanitize_error_detail(detail: str) -> str:
    import re

    clean = re.sub(r"<[^>]+>", " ", detail or "")
    clean = re.sub(r"(?i)(bearer\s+|sk-[a-z0-9_-]{8,})\S*", "[REDACTED]", clean)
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
