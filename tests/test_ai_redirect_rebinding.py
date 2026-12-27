"""P2-3 回归：同源重定向后的 DNS 重绑定复检与解析失败 fail-closed。"""

from __future__ import annotations

import socket
import urllib.error
import urllib.request
from typing import Any

import pytest

from services.ai import ai_settings
from services.ai.ai_client.transport import _NoCrossOriginRedirectHandler

_ORIGIN = "https://api.example.com/v1/chat/completions"
_TARGET = "https://api.example.com/v2/chat/completions"


def _addrinfo(ip: str) -> list[tuple[Any, ...]]:
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443))]


def _redirect_error(monkeypatch: pytest.MonkeyPatch, resolver: Any) -> urllib.error.HTTPError:
    monkeypatch.setattr(ai_settings.socket, "getaddrinfo", resolver)
    handler = _NoCrossOriginRedirectHandler(allow_lan=False)
    req = urllib.request.Request(_ORIGIN, method="GET")
    with pytest.raises(urllib.error.HTTPError) as excinfo:
        handler.redirect_request(req, None, 302, "Found", {}, _TARGET)
    assert isinstance(excinfo.value, urllib.error.HTTPError)
    return excinfo.value


def test_same_origin_redirect_rejects_dns_rebinding_to_private(monkeypatch: pytest.MonkeyPatch) -> None:
    """同源重定向目标重新解析到内网地址时，必须在跟随前拒绝。"""
    resolved: list[str] = []

    def _resolver(host: Any, *args: Any, **kwargs: Any) -> list[tuple[Any, ...]]:
        resolved.append(str(host))
        return _addrinfo("192.168.1.10")

    err = _redirect_error(monkeypatch, _resolver)
    assert "内网私有地址" in str(err)
    assert resolved == ["api.example.com"]


def test_same_origin_redirect_rejects_dns_resolution_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    """同源重定向目标解析失败时 fail-closed，不得继续跟随。"""

    def _resolver(*args: Any, **kwargs: Any) -> list[tuple[Any, ...]]:
        raise socket.gaierror(socket.EAI_AGAIN, "temporary failure in name resolution")

    err = _redirect_error(monkeypatch, _resolver)
    assert "无法解析" in str(err)


def test_same_origin_redirect_still_follows_public_resolution(monkeypatch: pytest.MonkeyPatch) -> None:
    """解析到公网地址的同源重定向保持原有跟随行为。"""

    def _resolver(*args: Any, **kwargs: Any) -> list[tuple[Any, ...]]:
        return _addrinfo("93.184.216.34")

    monkeypatch.setattr(ai_settings.socket, "getaddrinfo", _resolver)
    handler = _NoCrossOriginRedirectHandler(allow_lan=False)
    req = urllib.request.Request(_ORIGIN, method="GET")
    redirected = handler.redirect_request(req, None, 302, "Found", {}, _TARGET)
    assert redirected is not None
    assert redirected.full_url == _TARGET


def test_same_origin_redirect_passes_allow_lan_to_resolution_check(monkeypatch: pytest.MonkeyPatch) -> None:
    """allow_lan=True 时同源重定向仍放行解析到私网的局域网模型，且照常复核。"""

    def _resolver(*args: Any, **kwargs: Any) -> list[tuple[Any, ...]]:
        return _addrinfo("192.168.1.10")

    monkeypatch.setattr(ai_settings.socket, "getaddrinfo", _resolver)
    handler = _NoCrossOriginRedirectHandler(allow_lan=True)
    req = urllib.request.Request(_ORIGIN, method="GET")
    redirected = handler.redirect_request(req, None, 302, "Found", {}, _TARGET)
    assert redirected is not None
    assert redirected.full_url == _TARGET


def test_verify_resolved_host_fails_closed_when_lookup_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    """解析抛 OSError 或返回空结果时均拒绝，不跳过核验。"""

    def _resolver(*args: Any, **kwargs: Any) -> list[tuple[Any, ...]]:
        raise OSError("dns unavailable")

    monkeypatch.setattr(ai_settings.socket, "getaddrinfo", _resolver)
    with pytest.raises(ValueError, match="无法解析"):
        ai_settings.verify_resolved_host("https://api.example.com/v1", allow_lan=False)

    monkeypatch.setattr(ai_settings.socket, "getaddrinfo", lambda *args, **kwargs: [])
    with pytest.raises(ValueError, match="无法解析"):
        ai_settings.verify_resolved_host("https://api.example.com/v1", allow_lan=False)
