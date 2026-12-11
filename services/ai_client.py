"""OpenAI 兼容的聊天客户端，只用标准库。

对外只抛 `AiClientError`；底层异常在 `chat()` 内收敛。本模块不得出现 `esi.evetech.net`。
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from core.logger import log
from services.ai_settings import AiConfig, validate_base_url

__all__ = ["AiClient", "AiClientError", "AiResponse", "AiUsage"]

#: 重试次数（不含首次）
MAX_RETRIES = 1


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


class AiClient:
    """`/v1/chat/completions` 的最小客户端。"""

    def __init__(self, config: AiConfig) -> None:
        self._config = config

    # ── 公开接口 ──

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

        payload: dict[str, Any] = {
            "model": self._config.model,
            "messages": messages,
            "max_tokens": int(self._config.max_tokens),
            "temperature": float(self._config.temperature),
        }
        if tools:
            payload["tools"] = tools
        if tool_choice:
            payload["tool_choice"] = tool_choice
        if response_format:
            payload["response_format"] = response_format

        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        url = f"{self._config.base_url}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self._config.api_key}",
            "User-Agent": "EVE-Industrial-Assistant/ai",
        }

        last_error = ""
        for attempt in range(MAX_RETRIES + 1):
            try:
                raw = self._post(url, body, headers, timeout or self._config.timeout)
                return self._parse(raw)
            except AiClientError as exc:
                # 4xx 是配置/参数问题，重试没意义
                if getattr(exc, "retryable", False) is False:
                    raise
                last_error = str(exc)
                log.warning("AI 调用失败（第 %d 次）：%s", attempt + 1, last_error)
        raise AiClientError(last_error or "AI 调用失败")

    def test_connection(self) -> tuple[bool, str]:
        """配置页的「测试连接」。**不抛异常**，返回 (是否成功, 文案)。"""
        try:
            response = self.chat(
                [{"role": "user", "content": "ping"}],
                timeout=min(15.0, self._config.timeout),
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
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:300]
            except OSError:
                detail = ""
            message = _http_message(exc.code, detail)
            error = AiClientError(message)
            # 5xx / 429 可重试；其余 4xx 不重试
            error.retryable = exc.code >= 500 or exc.code == 429  # type: ignore[attr-defined]
            raise error from exc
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
    return f"{base}：{detail}" if detail else base
