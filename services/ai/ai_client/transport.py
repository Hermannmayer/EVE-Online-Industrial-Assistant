"""AI 客户端 HTTP 传输、重定向防护、IP 固定防重绑定与响应体读取。"""

from __future__ import annotations

import http.client
import socket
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


def _connect_pinned_socket(
    ips: list[str], port: int, timeout: Any, source_address: tuple[str, int] | None
) -> socket.socket:
    last_err: OSError | None = None
    for ip in ips:
        try:
            return socket.create_connection((ip, port), timeout, source_address)
        except OSError as exc:
            last_err = exc
    raise last_err or OSError("无法连接到已校验 IP")


class _PinnedHTTPConnection(http.client.HTTPConnection):
    """连接已通过 SSRF 校验的固定 IP，同时保留原始 Host 头。"""

    def __init__(
        self, host: str, *args: Any, pinned_ips: dict[tuple[str, int], list[str]] | None = None, **kwargs: Any
    ) -> None:
        super().__init__(host, *args, **kwargs)
        self._pinned_ips = pinned_ips or {}

    def connect(self) -> None:
        if getattr(self, "_tunnel_host", None):
            super().connect()
            return
        ips = self._pinned_ips.get((self.host.lower(), self.port))
        if not ips:
            super().connect()
            return
        self.sock = _connect_pinned_socket(ips, self.port, self.timeout, getattr(self, "source_address", None))


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """连接已通过 SSRF 校验的固定 IP，并保持原始主机名用于 TLS SNI 与证书校验。"""

    def __init__(
        self, host: str, *args: Any, pinned_ips: dict[tuple[str, int], list[str]] | None = None, **kwargs: Any
    ) -> None:
        super().__init__(host, *args, **kwargs)
        self._pinned_ips = pinned_ips or {}

    def connect(self) -> None:
        if getattr(self, "_tunnel_host", None):
            super().connect()
            return
        ips = self._pinned_ips.get((self.host.lower(), self.port))
        if not ips:
            super().connect()
            return
        raw_sock = _connect_pinned_socket(ips, self.port, self.timeout, getattr(self, "source_address", None))
        try:
            ssl_ctx: ssl.SSLContext = self._context  # type: ignore[attr-defined]
            self.sock = ssl_ctx.wrap_socket(raw_sock, server_hostname=self.host)
        except Exception:
            raw_sock.close()
            raise


class _PinnedHTTPHandler(urllib.request.HTTPHandler):
    def __init__(self, *, pinned_ips: dict[tuple[str, int], list[str]]) -> None:
        super().__init__()
        self._pinned_ips = pinned_ips

    def http_open(self, req: urllib.request.Request) -> http.client.HTTPResponse:
        pinned = self._pinned_ips

        def _factory(host: str, **kwargs: Any) -> _PinnedHTTPConnection:
            return _PinnedHTTPConnection(host, pinned_ips=pinned, **kwargs)

        return self.do_open(_factory, req)  # type: ignore[arg-type]


class _PinnedHTTPSHandler(urllib.request.HTTPSHandler):
    def __init__(self, *, context: ssl.SSLContext | None = None, pinned_ips: dict[tuple[str, int], list[str]]) -> None:
        super().__init__(context=context)
        self._pinned_ips = pinned_ips
        self._ssl_ctx = context

    def https_open(self, req: urllib.request.Request) -> http.client.HTTPResponse:
        pinned = self._pinned_ips

        def _factory(host: str, **kwargs: Any) -> _PinnedHTTPSConnection:
            return _PinnedHTTPSConnection(host, pinned_ips=pinned, **kwargs)

        return self.do_open(_factory, req, context=self._ssl_ctx)  # type: ignore[arg-type]


class _NoCrossOriginRedirectHandler(urllib.request.HTTPRedirectHandler):
    """禁止自动跟随跨域 HTTP 重定向，且重定向目标仍须通过 Base URL 与 DNS 解析安全校验。"""

    def __init__(self, *, allow_lan: bool = False, pinned_ips: dict[tuple[str, int], list[str]] | None = None) -> None:
        super().__init__()
        self._allow_lan = allow_lan
        self._pinned_ips = pinned_ips if pinned_ips is not None else {}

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
            ips = verify_resolved_host(newurl, allow_lan=self._allow_lan)
        except ValueError as exc:
            raise urllib.error.HTTPError(req.full_url, code, str(exc), headers, fp) from exc
        if ips:
            _, host, port = _origin(newurl)
            if host and port is not None:
                self._pinned_ips[(host, port)] = ips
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


def _build_opener(
    *, allow_lan: bool = False, pinned_ips: dict[tuple[str, int], list[str]] | None = None
) -> urllib.request.OpenerDirector:
    shared_pinned: dict[tuple[str, int], list[str]] = dict(pinned_ips or {})
    ctx = _build_ssl_context()
    handlers: list[Any] = [
        _NoCrossOriginRedirectHandler(allow_lan=allow_lan, pinned_ips=shared_pinned),
        _PinnedHTTPHandler(pinned_ips=shared_pinned),
        _PinnedHTTPSHandler(context=ctx, pinned_ips=shared_pinned),
    ]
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
        pinned_ips = self._validate_urls(url)
        request = urllib.request.Request(url, data=body, headers=headers, method=method)
        opener = _build_opener(allow_lan=bool(self._config.allow_lan), pinned_ips=pinned_ips)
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
