"""统一出站 HTTP 网关与三级安全策略（官方资产 / 受信任 API / 用户自定义 URL）。"""

from __future__ import annotations

import ipaddress
import json
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from enum import Enum
from typing import Any

from core.logger import log

__all__ = [
    "FAKE_IP_V4_NET",
    "FAKE_IP_V6_NET",
    "LINK_LOCAL_NET",
    "TRUSTED_DOWNLOAD_HOSTS",
    "OutboundPolicy",
    "build_ssl_context",
    "fetch_json",
    "has_system_proxy",
    "is_blocked_ip",
    "is_fake_ip",
    "is_github_asset_url",
    "open_local_url",
    "open_url",
    "validate_https_url_syntax",
    "validate_official_asset_url",
    "validate_user_url",
    "verify_resolved_host",
]

LINK_LOCAL_NET = ipaddress.ip_network("169.254.0.0/16")
FAKE_IP_V4_NET = ipaddress.ip_network("198.18.0.0/15")
FAKE_IP_V6_NET = ipaddress.ip_network("fc00::/7")
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
TRUSTED_DOWNLOAD_HOSTS = frozenset(
    {
        "github.com",
        "objects.githubusercontent.com",
        "raw.githubusercontent.com",
        "release-assets.githubusercontent.com",
    }
)
OFFICIAL_GITHUB_ASSET_PATH_PREFIXES: tuple[str, ...] = (
    "/hermannmayer/eve-online-industrial-assistant/releases/download/",
    "/hermannmayer/eve-online-industrial-assistant/releases/latest/download/",
)
DEFAULT_MIRROR_HOSTS = frozenset(
    {
        "gh-proxy.com",
        "hk.gh-proxy.com",
        "edgeone.gh-proxy.com",
        "cdn.gh-proxy.com",
        "gh-proxy.org",
        "ghproxy.net",
    }
)
TRUSTED_API_HOSTS = TRUSTED_DOWNLOAD_HOSTS | frozenset({"api.github.com"})
_RETRYABLE_HTTP_CODES = frozenset({429, 502, 503, 504})
_DEFAULT_MAX_JSON_BYTES = 10 * 1024 * 1024

ResolverFn = Callable[..., list[tuple[Any, ...]]]


class OutboundPolicy(Enum):
    """出站网络三级安全策略枚举。"""

    OFFICIAL_SIGNED_ASSET = "official_signed_asset"
    TRUSTED_API = "trusted_api"
    USER_SUPPLIED_URL = "user_supplied_url"


def _effective_ip(
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address,
) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    """将 IPv4-mapped IPv6 地址还原为 IPv4 以便统一网段判定。"""
    mapped = getattr(ip, "ipv4_mapped", None)
    return mapped if mapped is not None else ip


def is_fake_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """判断是否为 Clash/Mihomo/sing-box TUN 常用的 IPv4/IPv6 Fake-IP 网段。"""
    eff = _effective_ip(ip)
    if isinstance(eff, ipaddress.IPv4Address):
        return eff in FAKE_IP_V4_NET
    return eff in FAKE_IP_V6_NET


def is_blocked_ip(
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address,
    *,
    allow_lan: bool = False,
    allow_loopback: bool = False,
    allow_fake_ip: bool = True,
) -> bool:
    """按策略判断目标 IP 是否被禁止访问。

    参数:
        ip: 已解析或字面量的 IPv4/IPv6 地址。
        allow_lan: 是否放行私有局域网地址。
        allow_loopback: 是否放行本机回环地址。
        allow_fake_ip: 是否放行代理 Fake-IP（198.18.0.0/15 与 fc00::/7）。
    返回:
        True 表示应拦截该 IP。
    """
    eff = _effective_ip(ip)
    if (
        (isinstance(eff, ipaddress.IPv4Address) and eff in LINK_LOCAL_NET)
        or eff.is_link_local
        or eff.is_unspecified
        or eff.is_multicast
    ):
        return True
    if allow_fake_ip and is_fake_ip(eff):
        return False
    if eff.is_loopback:
        return not allow_loopback
    if eff.is_private:
        return not allow_lan
    return False


def has_system_proxy() -> bool:
    """探测当前进程是否配置了 HTTP/HTTPS/ALL 系统代理。"""
    proxies = urllib.request.getproxies()
    return any(str(proxies.get(key) or "").strip() for key in ("http", "https", "all"))


def is_github_asset_url(url: str) -> bool:
    """判断 URL 是否为受信任的官方 GitHub 资产 HTTPS 地址（github.com 锁定官方仓库路径前缀）。"""
    parsed = urllib.parse.urlsplit(str(url or "").strip())
    if parsed.scheme.lower() != "https":
        return False
    host = (parsed.hostname or "").strip().lower()
    if host not in TRUSTED_DOWNLOAD_HOSTS:
        return False
    if host == "github.com":
        raw_path = (parsed.path or "").lower()
        decoded_path = urllib.parse.unquote(parsed.path or "").lower()
        if "/../" in decoded_path or decoded_path.endswith("/..") or "\\" in decoded_path:
            return False
        for prefix in OFFICIAL_GITHUB_ASSET_PATH_PREFIXES:
            if raw_path.startswith(prefix) and decoded_path.startswith(prefix):
                return len(decoded_path) > len(prefix)
        return False
    return True


def validate_https_url_syntax(parsed: urllib.parse.SplitResult) -> tuple[bool, str]:
    """校验 HTTPS URL 语法、禁用凭据、禁用 localhost 及字面量受限 IP。"""
    if parsed.scheme.lower() != "https":
        return False, "仅支持 https:// 地址"
    if parsed.username or parsed.password:
        return False, "URL 不允许包含认证凭据"
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False, "URL 缺少主机名"
    if host == "localhost":
        return False, "禁止访问本机回环地址"
    try:
        _ = parsed.port
    except ValueError:
        return False, "URL 端口无效"
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return True, ""
    if is_blocked_ip(ip, allow_lan=False, allow_loopback=False, allow_fake_ip=True):
        return False, "禁止访问私有/回环/链路本地 IP 地址"
    return True, ""


def _resolve_and_check_dns(
    host: str,
    port: int,
    *,
    resolver: ResolverFn | None = None,
    allow_fake_ip: bool = True,
) -> tuple[bool, str]:
    """解析域名并校验所有返回地址均未被污染为受限地址。"""
    resolve_fn = resolver or socket.getaddrinfo
    try:
        infos = resolve_fn(host, port, type=socket.SOCK_STREAM)
    except OSError:
        return False, f"域名无法解析: {host}"
    if not infos:
        return False, f"域名无法解析: {host}"
    for info in infos:
        addr = str(info[4][0])
        try:
            resolved_ip = ipaddress.ip_address(addr)
        except ValueError:
            continue
        if is_blocked_ip(resolved_ip, allow_lan=False, allow_loopback=False, allow_fake_ip=allow_fake_ip):
            return False, f"域名解析到受限地址: {host}"
    return True, ""


def _matches_mirror_template(raw_url: str, mirror_templates: Sequence[str]) -> bool:
    """判断 URL 是否匹配任一合法镜像模板且内嵌目标为官方 GitHub 资产。"""
    for tpl in mirror_templates:
        if "{url}" not in tpl:
            continue
        tpl_prefix = tpl.split("{url}", 1)[0]
        if not tpl_prefix:
            continue
        norm_prefix = tpl_prefix if tpl_prefix.endswith("/") else tpl_prefix + "/"
        if raw_url.startswith(norm_prefix):
            inner_url = raw_url[len(norm_prefix) :]
            if is_github_asset_url(inner_url):
                return True
    return False


def validate_official_asset_url(
    url: str,
    *,
    mirror_templates: Sequence[str] = (),
    check_dns: bool = False,
    resolver: ResolverFn | None = None,
) -> tuple[bool, str]:
    """校验官方签名资产或国内镜像候选 URL。

    默认不做本机 DNS 预检（`check_dns=False`），避免 DNS 污染误杀整条镜像列表；
    当 `check_dns=True` 且未配置系统代理时才执行解析校验，并放行 IPv4/IPv6 Fake-IP。
    """
    raw = str(url or "").strip()
    if not raw:
        return False, "下载地址为空"
    parsed = urllib.parse.urlsplit(raw)
    ok, reason = validate_https_url_syntax(parsed)
    if not ok:
        return False, reason
    host = (parsed.hostname or "").strip().lower()
    if not is_github_asset_url(raw) and not _matches_mirror_template(raw, mirror_templates):
        if host == "github.com":
            return False, "不支持的 GitHub 仓库更新路径"
        return False, f"不支持的更新下载域名: {host}"
    if check_dns and not has_system_proxy():
        try:
            ipaddress.ip_address(host)
        except ValueError:
            port = parsed.port or 443
            return _resolve_and_check_dns(host, port, resolver=resolver, allow_fake_ip=True)
    return True, ""


def _check_user_ip_allowed(
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address,
    *,
    allow_lan: bool,
    allow_fake_ip: bool = False,
) -> None:
    """按用户自定义 URL 策略校验 IP，拦截时抛出带明确中文原因的 ValueError。"""
    eff = _effective_ip(ip)
    if (isinstance(eff, ipaddress.IPv4Address) and eff in LINK_LOCAL_NET) or eff.is_link_local:
        raise ValueError("Base URL 禁止指向链路本地地址 169.254.0.0/16")
    if eff.is_unspecified or eff.is_multicast:
        raise ValueError("Base URL 禁止指向未指定或组播地址")
    if allow_fake_ip and is_fake_ip(eff):
        return
    if eff.is_private and not eff.is_loopback and not allow_lan:
        raise ValueError("Base URL 禁止指向内网私有地址（如需连接局域网模型，请在设置中勾选「允许局域网地址」）")


def validate_user_url(url: str, *, allow_lan: bool = False) -> str:
    """校验用户提供的 AI/MCP/自定义 URL：放行 https 与本地回环 http，按需放行局域网。"""
    text = (url or "").strip()
    if not text:
        raise ValueError("Base URL 不能为空")
    parsed = urllib.parse.urlsplit(text)
    scheme = parsed.scheme.lower()
    if scheme not in ("https", "http"):
        raise ValueError("Base URL 仅支持 https:// 或本地回环 http://127.0.0.1 / http://localhost")
    try:
        _ = parsed.port
    except ValueError as exc:
        raise ValueError("Base URL 端口格式无效") from exc
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("Base URL 缺少主机名")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None:
        _check_user_ip_allowed(ip, allow_lan=allow_lan)
    if scheme == "http":
        is_local = host in LOOPBACK_HOSTS or (ip is not None and _effective_ip(ip).is_loopback)
        is_allowed_lan = allow_lan and (ip is None or _effective_ip(ip).is_private)
        if not (is_local or is_allowed_lan):
            raise ValueError("非回环地址仅允许使用 https://")
    return text.rstrip("/")


def verify_resolved_host(
    url: str,
    *,
    allow_lan: bool = False,
    resolver: ResolverFn | None = None,
) -> list[str]:
    """为用户自定义 URL 执行 DNS 解析核验并返回已校验 IP 列表以防重绑定。"""
    parsed = urllib.parse.urlsplit(url)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").strip().lower()
    if not host or host in LOOPBACK_HOSTS:
        return []
    try:
        literal_ip = ipaddress.ip_address(host)
    except ValueError:
        literal_ip = None
    if literal_ip is not None:
        _check_user_ip_allowed(literal_ip, allow_lan=allow_lan, allow_fake_ip=(scheme == "https"))
        return [str(literal_ip)]
    resolve_fn = resolver or socket.getaddrinfo
    try:
        infos = resolve_fn(host, parsed.port or (443 if scheme == "https" else 80), type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError(f"Base URL 域名无法解析：{host}") from exc
    if not infos:
        raise ValueError(f"Base URL 域名无法解析：{host}")
    verified_ips: list[str] = []
    for info in infos:
        addr = str(info[4][0])
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError as exc:
            raise ValueError(f"Base URL 解析到非法 IP 地址：{addr}") from exc
        _check_user_ip_allowed(ip, allow_lan=allow_lan, allow_fake_ip=(scheme == "https"))
        if scheme == "http":
            eff = _effective_ip(ip)
            if not (eff.is_loopback or (allow_lan and eff.is_private)):
                raise ValueError("非回环/局域网地址仅允许使用 https://")
        ip_str = str(ip)
        if ip_str not in verified_ips:
            verified_ips.append(ip_str)
    return verified_ips


def build_ssl_context() -> ssl.SSLContext | None:
    """优先使用系统信任库（truststore），缺失时回退标准库默认上下文。"""
    try:
        import truststore  # type: ignore[import-not-found]

        ctx: ssl.SSLContext = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        return ctx
    except Exception:
        log.debug("truststore 不可用，回退标准库默认 SSL 上下文", exc_info=True)
        return None


class _OfficialRedirectHandler(urllib.request.HTTPRedirectHandler):
    """官方资产下载重定向每跳复验 HTTPS 语法、主机白名单；无系统代理时复验解析非污染地址。"""

    def __init__(
        self,
        *,
        resolver: ResolverFn | None = None,
        allowed_hosts: frozenset[str] | None = None,
    ) -> None:
        super().__init__()
        self._resolver = resolver
        self._allowed_hosts = allowed_hosts if allowed_hosts is not None else (TRUSTED_API_HOSTS | DEFAULT_MIRROR_HOSTS)

    def redirect_request(
        self,
        req: Any,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        parsed = urllib.parse.urlsplit(str(newurl or "").strip())
        ok, reason = validate_https_url_syntax(parsed)
        if not ok:
            raise ValueError(f"重定向目标被拒绝: {reason}")
        host = (parsed.hostname or "").strip().lower()
        if host not in self._allowed_hosts:
            raise ValueError(f"重定向目标主机不在白名单内: {host}")
        if not has_system_proxy():
            try:
                ipaddress.ip_address(host)
            except ValueError:
                dns_ok, dns_reason = _resolve_and_check_dns(
                    host,
                    parsed.port or 443,
                    resolver=self._resolver,
                    allow_fake_ip=True,
                )
                if not dns_ok:
                    raise ValueError(f"重定向目标被拒绝: {dns_reason}") from None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_url(
    req: urllib.request.Request | str,
    *,
    policy: OutboundPolicy,
    timeout: float = 15.0,
    max_retries: int = 2,
    resolver: ResolverFn | None = None,
    extra_allowed_hosts: Sequence[str] = (),
) -> Any:
    """按三级出站策略打开请求；`TRUSTED_API` 的幂等 GET 支持轻量退避重试。"""
    request = urllib.request.Request(req) if isinstance(req, str) else req
    ssl_ctx = build_ssl_context()
    handlers: list[Any] = []
    if ssl_ctx is not None:
        handlers.append(urllib.request.HTTPSHandler(context=ssl_ctx))

    extra = frozenset(str(h).strip().lower() for h in extra_allowed_hosts if str(h).strip())
    req_host = (urllib.parse.urlsplit(request.full_url).hostname or "").strip().lower()
    base_hosts = TRUSTED_API_HOSTS | DEFAULT_MIRROR_HOSTS | extra
    allowed_hosts = base_hosts | ({req_host} if req_host and policy == OutboundPolicy.TRUSTED_API else frozenset())

    if policy == OutboundPolicy.OFFICIAL_SIGNED_ASSET:
        handlers.insert(0, _OfficialRedirectHandler(resolver=resolver, allowed_hosts=allowed_hosts))
        opener = urllib.request.build_opener(*handlers)
        return opener.open(request, timeout=timeout)

    if policy == OutboundPolicy.TRUSTED_API:
        handlers.insert(0, _OfficialRedirectHandler(resolver=resolver, allowed_hosts=allowed_hosts))
        opener = urllib.request.build_opener(*handlers)
        is_idempotent = (request.get_method() or "GET").upper() == "GET"
        attempts = (max_retries + 1) if is_idempotent else 1
        last_exc: Exception | None = None
        for idx in range(attempts):
            try:
                return opener.open(request, timeout=timeout)
            except urllib.error.HTTPError as exc:
                last_exc = exc
                if exc.code not in _RETRYABLE_HTTP_CODES or idx >= attempts - 1:
                    raise
                time.sleep(min(2.0, 0.3 * (2**idx)))
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_exc = exc
                if idx >= attempts - 1:
                    raise
                time.sleep(min(2.0, 0.3 * (2**idx)))
        if last_exc is not None:
            raise last_exc
        raise RuntimeError("出站请求未能完成")

    raise ValueError("USER_SUPPLIED_URL 请通过带 IP 固定的传输层发起请求")


def open_local_url(
    req: urllib.request.Request | str,
    *,
    timeout: float = 0.5,
) -> Any:
    """仅允许访问本机回环地址（127.0.0.1/localhost/::1）的探活请求。"""
    request = urllib.request.Request(req) if isinstance(req, str) else req
    parsed = urllib.parse.urlsplit(request.full_url)
    host = (parsed.hostname or "").strip().lower()
    if host not in LOOPBACK_HOSTS:
        raise ValueError(f"open_local_url 仅允许回环地址，拒绝访问: {host}")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return opener.open(request, timeout=timeout)


def fetch_json(
    url: str,
    *,
    policy: OutboundPolicy = OutboundPolicy.TRUSTED_API,
    timeout: float = 15.0,
    headers: dict[str, str] | None = None,
    max_bytes: int = _DEFAULT_MAX_JSON_BYTES,
    resolver: ResolverFn | None = None,
    extra_allowed_hosts: Sequence[str] = (),
) -> dict[str, Any]:
    """发起受控 JSON GET 请求并解析返回对象。"""
    req = urllib.request.Request(url, headers=headers or {})
    with open_url(
        req,
        policy=policy,
        timeout=timeout,
        resolver=resolver,
        extra_allowed_hosts=extra_allowed_hosts,
    ) as resp:
        raw = resp.read(max_bytes + 1)
        if len(raw) > max_bytes:
            raise ValueError("更新源 JSON 响应超出大小上限")
        payload = json.loads(raw.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("更新源响应不是 JSON 对象")
    return payload
