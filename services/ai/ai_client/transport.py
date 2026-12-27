"""AI 客户端 HTTP 传输、重定向防护与响应体读取。"""

from __future__ import annotations

import ssl
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

from core.logger import log
from services.ai.ai_settings import validate_base_url, verify_resolved_host

from .base import _AiClientBase
from .errors import _http_message, _sanitize_error_detail
from .models import MAX_RESPONSE_BYTES, AiClientError


def _origin(url: str) -> tuple[str, str, int | None]:
    parsed = urllib.parse.urlsplit(url)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    port = parsed.port
    if port is None:
        port = 443 if scheme == "https" else (80 if scheme == "http" else None)
    return scheme, host, port


class _NoCrossOriginRedirectHandler(urllib.request.HTTPRedirectHandler):
    """禁止自动跟随跨域 HTTP 重定向，且重定向目标仍须通过 Base URL 与 DNS 解析安全校验。"""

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
        try:
            verify_resolved_host(newurl, allow_lan=self._allow_lan)
        except ValueError as exc:
            raise urllib.error.HTTPError(req.full_url, code, str(exc), headers, fp) from exc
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


class _TransportMixin(_AiClientBase):
    """提供 HTTP 请求、错误收敛与响应体上限保护。"""

    def _post(self, url: str, body: bytes, headers: dict[str, str], timeout: float) -> bytes:
        return self._request("POST", url, body, headers, timeout)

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
                detail = _sanitize_error_detail(str(exc))
                error = AiClientError(f"连不上模型服务：{detail}" if detail else "连不上模型服务")
                error.retryable = True  # type: ignore[attr-defined]
            raise error from exc
