"""国产 Windows 脏环境韧性回归测试：DNS 污染、混合污染、Fake-IP、系统代理、中文路径与 SSRF 拦截。"""

from __future__ import annotations

import hashlib
import io
import socket
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from core import outbound_http
from services.infra import update_download, update_service


class _FakeHeaders:
    def __init__(self, mapping: dict[str, str]) -> None:
        self._mapping = {k.lower(): v for k, v in mapping.items()}

    def get(self, key: str, default: str | None = None) -> str | None:
        return self._mapping.get(key.lower(), default)


class _FakeResponse:
    def __init__(self, payload: bytes, content_type: str = "application/octet-stream") -> None:
        self._buf = io.BytesIO(payload)
        self.headers = _FakeHeaders(
            {
                "Content-Type": content_type,
                "Content-Length": str(len(payload)),
            }
        )

    def read(self, size: int = -1) -> bytes:
        return self._buf.read(size)

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *_args: object) -> None:
        return None


def _reset_dl_state() -> None:
    update_download._update_dl_state(
        status="idle",
        filename="",
        url="",
        file_path="",
        downloaded_bytes=0,
        total_bytes=0,
        progress_pct=0.0,
        sha256_expected="",
        sha256_actual="",
        sha256_verified=None,
        error="",
        mirror_label="",
        attempt=0,
        total_attempts=0,
        tried_mirrors=[],
        started_at="",
        finished_at="",
    )


@pytest.mark.parametrize("polluted_ip", ["127.0.0.1", "0.0.0.0", "::1"])
def test_dns_pollution_does_not_block_mirror_expansion_or_fallback_download(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    polluted_ip: str,
) -> None:
    """github.com 被污染为 127.0.0.1/0.0.0.0/::1 时，start_download 仍应展开国内镜像并完成下载校验。"""
    _reset_dl_state()
    payload = b"MZ-eve-installer-fake-binary-payload"
    expected_sha = hashlib.sha256(payload).hexdigest()
    asset_url = "https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/download/v1.0.7/setup.exe"

    dl_dir = tmp_path / "downloads"
    monkeypatch.setattr(update_service, "downloads_dir", lambda: dl_dir)
    monkeypatch.setattr(update_service.user_settings, "load_settings", lambda: {"update_mirror_prefix": ""})
    monkeypatch.setattr(urllib.request, "getproxies", lambda: {})
    monkeypatch.setattr(
        update_service,
        "check_for_update",
        lambda **_kwargs: {
            "ok": True,
            "latest_version": "1.0.7",
            "asset": {
                "name": "setup.exe",
                "url": asset_url,
                "raw_url": asset_url,
                "size": len(payload),
                "sha256": expected_sha,
            },
            "assets": [
                {
                    "name": "setup.exe",
                    "url": asset_url,
                    "raw_url": asset_url,
                    "size": len(payload),
                    "sha256": expected_sha,
                }
            ],
        },
    )

    def _fake_getaddrinfo(host: str, *_args: Any, **_kwargs: Any) -> list[tuple[Any, ...]]:
        if host == "github.com":
            return [
                (
                    socket.AF_INET6 if ":" in polluted_ip else socket.AF_INET,
                    socket.SOCK_STREAM,
                    6,
                    "",
                    (polluted_ip, 443),
                )
            ]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("1.1.1.1", 443))]

    monkeypatch.setattr(update_download.socket, "getaddrinfo", _fake_getaddrinfo)
    monkeypatch.setattr(
        update_service._umf,
        "safe_urlopen",
        lambda req, timeout=15.0: _FakeResponse(payload),
    )

    started = update_service.start_download()
    assert started["ok"] is True
    assert started["total_attempts"] >= 6

    thread = update_download._DL_THREAD
    assert thread is not None
    thread.join(timeout=5.0)
    final_state = update_download.get_download_status()
    assert final_state["status"] == "completed"
    assert final_state["sha256_verified"] is True
    assert (dl_dir / "setup.exe").read_bytes() == payload


def test_mixed_ipv4_ipv6_dns_pollution_is_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    """公网 IPv4 + 污染 IPv6(::1) 混合解析结果必须被拦截。"""
    monkeypatch.setattr(urllib.request, "getproxies", lambda: {})

    def _mixed_resolver(*_args: Any, **_kwargs: Any) -> list[tuple[Any, ...]]:
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("140.82.112.4", 443)),
            (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("::1", 443)),
        ]

    ok, reason = outbound_http.validate_official_asset_url(
        "https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/download/v1.0.7/app.exe",
        check_dns=True,
        resolver=_mixed_resolver,
    )
    assert ok is False
    assert "受限地址" in reason


@pytest.mark.parametrize("fake_ip", ["198.18.0.1", "198.19.255.254", "fc00::1", "fd12:3456::1"])
def test_fake_ip_v4_and_v6_are_allowed(monkeypatch: pytest.MonkeyPatch, fake_ip: str) -> None:
    """Clash/Mihomo/sing-box TUN 模式 IPv4 与 IPv6 Fake-IP 均必须放行。"""
    monkeypatch.setattr(urllib.request, "getproxies", lambda: {})

    def _fake_resolver(*_args: Any, **_kwargs: Any) -> list[tuple[Any, ...]]:
        family = socket.AF_INET6 if ":" in fake_ip else socket.AF_INET
        return [(family, socket.SOCK_STREAM, 6, "", (fake_ip, 443))]

    ok, reason = outbound_http.validate_official_asset_url(
        "https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/download/v1.0.7/app.exe",
        check_dns=True,
        resolver=_fake_resolver,
    )
    assert ok is True, reason

    ips = outbound_http.verify_resolved_host(
        "https://api.deepseek.com/v1/models",
        allow_lan=False,
        resolver=_fake_resolver,
    )
    assert ips == [fake_ip]


def test_system_proxy_skips_local_dns_precheck(monkeypatch: pytest.MonkeyPatch) -> None:
    """存在系统代理时，官方资产校验与 _validate_https_host_and_dns 不得调用本机 DNS 预检。"""
    monkeypatch.setattr(urllib.request, "getproxies", lambda: {"https": "http://127.0.0.1:7890"})

    def _boom_resolver(*_args: Any, **_kwargs: Any) -> list[tuple[Any, ...]]:
        raise AssertionError("系统代理存在时不应触发本机 DNS 预检")

    monkeypatch.setattr(update_download.socket, "getaddrinfo", _boom_resolver)
    assert outbound_http.has_system_proxy() is True

    ok, reason = outbound_http.validate_official_asset_url(
        "https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/download/v1.0.7/app.exe",
        check_dns=True,
        resolver=_boom_resolver,
    )
    assert ok is True, reason

    ok2, reason2 = update_download._validate_https_host_and_dns(
        urllib.parse.urlsplit(
            "https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/download/v1.0.7/app.exe"
        )
    )
    assert ok2 is True, reason2


def test_chinese_space_path_download_and_silent_installer_args(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """中文与空格路径下下载、原子落盘、SHA-256 校验与静默安装启动参数均须正常。"""
    _reset_dl_state()
    chinese_dir = tmp_path / "我的 目录 (EVE)" / "downloads"
    payload = b"eve-installer-cn-path-test"
    expected_sha = hashlib.sha256(payload).hexdigest()
    target = chinese_dir / "EVE Industrial Assistant 1.0.7.exe"

    monkeypatch.setattr(update_service, "downloads_dir", lambda: chinese_dir)
    monkeypatch.setattr(update_download, "_validate_download_url", lambda *_a, **_k: (True, ""))
    monkeypatch.setattr(update_service, "_validate_download_url", lambda *_a, **_k: (True, ""))
    monkeypatch.setattr(
        update_service._umf,
        "safe_urlopen",
        lambda req, timeout=15.0: _FakeResponse(payload),
    )

    update_download._download_worker(
        ["https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/download/v1.0.7/app.exe"],
        target,
        expected_sha,
        len(payload),
        "",
    )
    state = update_download.get_download_status()
    assert state["status"] == "completed"
    assert state["sha256_verified"] is True
    assert target.read_bytes() == payload

    launched: dict[str, Any] = {}

    def _fake_popen(args: list[str], **kwargs: Any) -> None:
        launched["args"] = args
        launched["kwargs"] = kwargs

    from services.infra import update_installer

    monkeypatch.setattr(update_installer, "is_windows", lambda: True)
    monkeypatch.setattr(update_installer.subprocess, "Popen", _fake_popen)
    update_download._update_dl_state(silent_install_allowed=True)
    res_blocked = update_download.open_installer_or_dir(dir_only=False, silent=True)
    assert res_blocked["mode"] == "directory"
    assert res_blocked["silent_blocked"] is True
    res = update_download.open_installer_or_dir(dir_only=False, silent=True, allow_silent=True)
    assert res["ok"] is True
    assert res["mode"] == "installer"
    assert res["silent"] is True
    assert launched["args"][0] == str(target)
    for flag in ("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", "/CLOSEAPPLICATIONS", "/AUTOSTART"):
        assert flag in launched["args"]


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://169.254.169.254/latest/meta-data/",
        "https://192.168.1.1/setup.exe",
        "https://user:pass@github.com/org/repo/releases/download/v1.0.7/setup.exe",
        "https://evil.example/setup.exe",
        "http://github.com/org/repo/releases/download/v1.0.7/setup.exe",
    ],
)
def test_non_allowlisted_and_malicious_internal_urls_blocked(bad_url: str) -> None:
    """非白名单、HTTP 明文、带凭据及元数据/私网 URL 必须被统一出站网关拒绝。"""
    ok, _reason = outbound_http.validate_official_asset_url(bad_url, mirror_templates=(), check_dns=False)
    assert ok is False
