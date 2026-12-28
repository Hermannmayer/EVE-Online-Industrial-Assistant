"""AI 配置、安全凭据存储与本地推理探测。

密钥存储优先级：Windows DPAPI → 系统 keyring（如已安装）→ base64 降级（记警告）。
支持本地回环（含 IPv6 ::1）零密钥推理、可选局域网私网放行与 DNS 重绑定 SSRF 校验。
"""

from __future__ import annotations

import base64
import ctypes
import ipaddress
import json
import math
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request
from ctypes import wintypes
from dataclasses import asdict, dataclass, field
from typing import Any

from core.logger import log
from services.ai import ai_providers
from services.infra import user_settings

__all__ = [
    "DEFAULT_BASE_URL",
    "DEFAULT_MODEL",
    "AiConfig",
    "decrypt_secret",
    "detect_local_providers",
    "encrypt_secret",
    "is_configured",
    "is_loopback_url",
    "load_ai_config",
    "mask_key",
    "save_ai_config",
    "secret_storage_mode",
    "validate_base_url",
    "verify_resolved_host",
]

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_LINK_LOCAL_NET = ipaddress.ip_network("169.254.0.0/16")
# Clash / Mihomo / sing-box / Surge 等 TUN 代理的 Fake-IP 网段（RFC 2544），Python 3.12+ 判定 is_private=True
_FAKE_IP_NET = ipaddress.ip_network("198.18.0.0/15")
_KEYRING_SERVICE = "EVE-Online-Industrial-Assistant"
_KEYRING_ACCOUNT = "ai_api_key"

#: settings.json 里 AI 配置所在的键
SETTINGS_KEY = "ai"

DEFAULT_BASE_URL = "https://api.deepseek.com/v1"
DEFAULT_MODEL = "deepseek-chat"

#: 参考价（元 / 百万 token）—— 可在配置页改
DEFAULT_PRICE_IN = 1.0
DEFAULT_PRICE_OUT = 4.0

DEFAULT_MAX_TOKENS = 8192
DEFAULT_TEMPERATURE = 0.3
DEFAULT_TIMEOUT = 60.0

VALID_EXECUTION_MODES = frozenset({"confirm", "auto"})
VALID_COMPACT_MODES = frozenset({"extractive", "fast_model"})


def is_loopback_url(url: str) -> bool:
    """判断 URL 是否指向本机回环（127.0.0.1 / localhost / ::1）。"""
    text = (url or "").strip()
    if not text:
        return False
    host = (urllib.parse.urlsplit(text).hostname or "").strip().lower()
    if host in _LOOPBACK_HOSTS:
        return True
    try:
        ip = ipaddress.ip_address(host)
        eff = getattr(ip, "ipv4_mapped", None) or ip
        return bool(eff.is_loopback)
    except ValueError:
        return False


@dataclass(frozen=True, slots=True)
class AiConfig:
    """一次对话需要的全部配置（不可变，改配置就换一个新实例）。"""

    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    api_key: str = ""
    max_tokens: int = DEFAULT_MAX_TOKENS
    temperature: float = DEFAULT_TEMPERATURE
    price_in: float = DEFAULT_PRICE_IN
    price_out: float = DEFAULT_PRICE_OUT
    timeout: float = DEFAULT_TIMEOUT
    #: 供应商预设 id（见 `services.ai.ai_providers`）
    provider: str = "custom"
    #: 上次「获取模型」拉到的 id 列表（只是候选，真正用的是 model）
    models: list[str] = field(default_factory=list)
    #: 当前模型能否吃图片（多模态）
    supports_image: bool = False
    #: 上下文窗口（tokens），0 = 自动/未知
    context_window: int = 0
    #: 是否放行局域网私网地址（如 192.168.x.x / 10.x.x.x 本地推理机）
    allow_lan: bool = False
    #: 轻量快模型（可选，用于会话自动命名/摘要）
    fast_model: str = ""
    #: 协议驱动覆盖（空字符串 = 按 provider 预设推断）
    protocol: str = ""
    #: 由 `/models` 接口动态探测到的各模型上下文窗口映射 `{model_id: context_tokens}`
    model_context_windows: dict[str, int] = field(default_factory=dict)
    #: 执行模式："confirm"（人工确认） | "auto"（低危自动执行）
    execution_mode: str = "confirm"
    #: 是否在上下文达到阈值时自动压缩历史
    auto_compact_enabled: bool = True
    #: 自动压缩触发阈值（占有效上下文窗口的比例，0.3 ~ 0.95）
    auto_compact_threshold: float = 0.75
    #: 压缩模式："extractive"（零费结构化提取） | "fast_model"（快模型摘要）
    compact_mode: str = "extractive"
    #: 独立弹窗是否置顶
    popout_always_on_top: bool = False
    #: 独立弹窗是否默认收起侧边栏
    popout_collapse_sidebar: bool = True

    @property
    def effective_context_window(self) -> int:
        """当前模型实际生效的上下文窗口（用户手填 > `/models` 实测 > LiteLLM 规格表 > 128K）。"""
        return ai_providers.resolve_context_window(
            self.provider,
            self.model,
            configured=self.context_window,
            detected_map=self.model_context_windows,
        )

    @property
    def effective_protocol(self) -> str:
        if self.protocol.strip():
            return self.protocol.strip()
        preset = ai_providers.find_provider(self.provider)
        if preset is not None:
            return preset.protocol
        if is_loopback_url(self.base_url):
            return "local_http"
        return "openai_chat"

    @property
    def requires_api_key(self) -> bool:
        preset = ai_providers.find_provider(self.provider)
        if preset is not None and not preset.requires_key:
            return False
        if self.effective_protocol == "local_http" or is_loopback_url(self.base_url):
            return False
        return True

    @property
    def configured(self) -> bool:
        """云端需填 Key；本地回环/Ollama/LM Studio 只需有 base_url 与 model。"""
        if not self.requires_api_key:
            return bool(self.base_url.strip() and self.model.strip())
        return bool(self.api_key.strip())

    def as_dict(self) -> dict[str, Any]:
        """给 QML 的只读视图（不含明文 Key）。"""
        storage_mode = secret_storage_mode()
        data = asdict(self)
        data["api_key"] = mask_key(self.api_key)
        data["configured"] = self.configured
        data["requires_api_key"] = self.requires_api_key
        data["effective_protocol"] = self.effective_protocol
        data["effective_context_window"] = self.effective_context_window
        data["secret_storage_mode"] = storage_mode
        data["secret_storage_warning"] = (
            "当前环境无 Windows DPAPI 与系统 keyring，密钥将以明文 base64 回退存储"
            if storage_mode == "plaintext_b64"
            else ""
        )
        return data


def mask_key(api_key: str) -> str:
    """把 Key 打码成 `sk-…abcd`；短到没法打码时只回对应数量的点。"""
    text = (api_key or "").strip()
    if not text:
        return ""
    if len(text) <= 8:
        return "•" * len(text)
    return f"{text[:3]}…{text[-4:]}"


# ── DPAPI / keyring ──


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _win32_available() -> bool:
    return sys.platform == "win32"


def _protect(raw: bytes) -> bytes | None:
    if not _win32_available():
        return None
    try:
        blob_in = _DataBlob(len(raw), ctypes.cast(ctypes.create_string_buffer(raw), ctypes.POINTER(ctypes.c_char)))
        blob_out = _DataBlob()
        ok = ctypes.windll.crypt32.CryptProtectData(  # type: ignore[attr-defined]
            ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
        )
        if not ok:
            return None
        try:
            return ctypes.string_at(blob_out.pbData, blob_out.cbData)
        finally:
            ctypes.windll.kernel32.LocalFree(blob_out.pbData)  # type: ignore[attr-defined]
    except (OSError, AttributeError, ValueError):
        log.warning("DPAPI 加密失败，尝试降级", exc_info=True)
        return None


def _unprotect(blob: bytes) -> bytes | None:
    if not _win32_available():
        return None
    try:
        blob_in = _DataBlob(len(blob), ctypes.cast(ctypes.create_string_buffer(blob), ctypes.POINTER(ctypes.c_char)))
        blob_out = _DataBlob()
        ok = ctypes.windll.crypt32.CryptUnprotectData(  # type: ignore[attr-defined]
            ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
        )
        if not ok:
            return None
        try:
            return ctypes.string_at(blob_out.pbData, blob_out.cbData)
        finally:
            ctypes.windll.kernel32.LocalFree(blob_out.pbData)  # type: ignore[attr-defined]
    except (OSError, AttributeError, ValueError):
        log.warning("DPAPI 解密失败", exc_info=True)
        return None


def _keyring_set(plain: str, account: str) -> bool:
    try:
        import keyring  # type: ignore[import-not-found]

        keyring.set_password(_KEYRING_SERVICE, account, plain)
        return True
    except Exception:
        log.debug("services/ai_settings.py:224 suppressed exception", exc_info=True)
        return False


def _keyring_get(account: str) -> str:
    try:
        import keyring  # type: ignore[import-not-found]

        return str(keyring.get_password(_KEYRING_SERVICE, account) or "")
    except Exception:
        log.debug("services/ai_settings.py:233 suppressed exception", exc_info=True)
        return ""


def secret_storage_mode() -> str:
    """探测当前环境可用的密钥落盘模式：``dpapi`` / ``keyring`` / ``plaintext_b64``。"""
    if _win32_available():
        return "dpapi"
    try:
        import keyring  # type: ignore[import-not-found]

        backend = keyring.get_keyring()
        if backend is not None and "fail" not in type(backend).__name__.lower():
            return "keyring"
    except Exception:
        log.debug("services/ai_settings.py: keyring 探测失败，回退明文 base64", exc_info=True)
    return "plaintext_b64"


def encrypt_secret(plain: str, *, account: str = _KEYRING_ACCOUNT) -> str:
    """明文 → 可落盘字符串（DPAPI → keyring → base64 降级）。

    `account` 是 keyring 槽位名，调用方为每个密钥传独立值；落盘格式为 `"keyring:<account>"`。
    """
    raw = (plain or "").encode("utf-8")
    if not raw:
        return ""
    protected = _protect(raw)
    if protected is not None:
        return "dpapi:" + base64.b64encode(protected).decode("ascii")
    if _keyring_set(plain, account):
        return "keyring:" + account
    log.warning("AI 密钥以明文 base64 存储（当前环境无 DPAPI 与系统 keyring）")
    return "b64:" + base64.b64encode(raw).decode("ascii")


def decrypt_secret(token: str) -> str:
    """落盘字符串 → 明文；无法识别或解密失败返回空串。"""
    text = (token or "").strip()
    if not text:
        return ""
    try:
        if text.startswith("dpapi:"):
            blob = base64.b64decode(text[len("dpapi:") :])
            plain = _unprotect(blob)
            return plain.decode("utf-8") if plain else ""
        if text.startswith("keyring:"):
            account = text[len("keyring:") :].strip()
            return _keyring_get(account) if account else ""
        if text.startswith("b64:"):
            return base64.b64decode(text[len("b64:") :]).decode("utf-8")
        return ""
    except (ValueError, UnicodeDecodeError):
        log.warning("AI 密钥解码失败，按未配置处理", exc_info=True)
        return ""


# ── SSRF 与 URL 校验 ──


def _check_ip_allowed(
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address,
    *,
    allow_lan: bool,
    allow_fake_ip: bool = False,
) -> None:
    effective_ip = getattr(ip, "ipv4_mapped", None) or ip
    if effective_ip in _LINK_LOCAL_NET or effective_ip.is_link_local:
        raise ValueError("Base URL 禁止指向链路本地地址 169.254.0.0/16")
    if effective_ip.is_unspecified or effective_ip.is_multicast:
        raise ValueError("Base URL 禁止指向未指定或组播地址")
    if allow_fake_ip and effective_ip in _FAKE_IP_NET:
        return
    if effective_ip.is_private and not effective_ip.is_loopback and not allow_lan:
        raise ValueError("Base URL 禁止指向内网私有地址（如需连接局域网模型，请在设置中勾选「允许局域网地址」）")


def validate_base_url(url: str, *, allow_lan: bool = False) -> str:
    """校验 AI Base URL：默认放行 https:// 与回环 http://127.0.0.1 / localhost / [::1]。

    开启 `allow_lan=True` 时允许 RFC1918 局域网私网 HTTP/HTTPS，仍严格拒绝
    169.254.0.0/16 云元数据链路本地、未指定与组播地址。
    """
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
        _check_ip_allowed(ip, allow_lan=allow_lan)
    if scheme == "http":
        is_local = host in _LOOPBACK_HOSTS or (ip is not None and (getattr(ip, "ipv4_mapped", None) or ip).is_loopback)
        is_allowed_lan = allow_lan and (ip is None or (getattr(ip, "ipv4_mapped", None) or ip).is_private)
        if not (is_local or is_allowed_lan):
            raise ValueError("非回环地址仅允许使用 https://")
    return text.rstrip("/")


def _redact_url_for_log(raw: str) -> str:
    """脱敏日志中的 URL：剥离 userinfo、query 与 fragment，避免凭据泄露。"""
    try:
        parsed = urllib.parse.urlsplit(raw)
        if not parsed.scheme and not parsed.netloc:
            return "<invalid-url>"
        host = parsed.hostname or ""
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        try:
            port = parsed.port
        except ValueError:
            port = None
        netloc = f"{host}:{port}" if port is not None else host
        return urllib.parse.urlunsplit((parsed.scheme, netloc, parsed.path, "", ""))
    except (ValueError, TypeError):
        return "<invalid-url>"


def verify_resolved_host(url: str, *, allow_lan: bool = False) -> list[str]:
    """请求发出前做 DNS 解析核验并返回已校验 IP 列表，供传输层固定连接防 DNS 重绑定。

    域名无法解析、解析结果为空或包含非法 IP 时抛 `ValueError`（fail-closed）。
    """
    parsed = urllib.parse.urlsplit(url)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").strip().lower()
    if not host or host in _LOOPBACK_HOSTS:
        return []
    try:
        literal_ip = ipaddress.ip_address(host)
    except ValueError:
        literal_ip = None
    if literal_ip is not None:
        _check_ip_allowed(literal_ip, allow_lan=allow_lan, allow_fake_ip=(scheme == "https"))
        return [str(literal_ip)]
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if scheme == "https" else 80), type=socket.SOCK_STREAM)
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
        _check_ip_allowed(ip, allow_lan=allow_lan, allow_fake_ip=(scheme == "https"))
        if scheme == "http":
            mapped = getattr(ip, "ipv4_mapped", None) or ip
            if not (mapped.is_loopback or (allow_lan and mapped.is_private)):
                raise ValueError("非回环/局域网地址仅允许使用 https://")
        ip_str = str(ip)
        if ip_str not in verified_ips:
            verified_ips.append(ip_str)
    return verified_ips


# ── 本地模型探测（Ollama / LM Studio）──


def detect_local_providers(timeout: float = 0.5) -> list[dict[str, Any]]:
    """500ms 短超时探测本机 Ollama (11434) 与 LM Studio (1234)，返回已发现的服务列表。"""
    found: list[dict[str, Any]] = []
    probes = (
        ("ollama", "Ollama（本地）", "http://127.0.0.1:11434/api/tags", "http://127.0.0.1:11434/v1"),
        ("lmstudio", "LM Studio（本地）", "http://127.0.0.1:1234/v1/models", "http://127.0.0.1:1234/v1"),
    )
    for pid, name, probe_url, base_url in probes:
        req = urllib.request.Request(probe_url, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                payload = json.loads(resp.read(1024 * 512).decode("utf-8", errors="replace"))
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, ValueError):
            continue
        models: list[str] = []
        if pid == "ollama" and isinstance(payload, dict):
            for item in payload.get("models") or []:
                if isinstance(item, dict) and item.get("name"):
                    models.append(str(item["name"]))
        elif isinstance(payload, dict):
            for item in payload.get("data") or []:
                if isinstance(item, dict) and item.get("id"):
                    models.append(str(item["id"]))
        found.append({"provider": pid, "name": name, "base_url": base_url, "models": sorted(set(models))})
    return found


# ── 读写 ──


def _raw_section() -> dict[str, Any]:
    data = user_settings.load_settings()
    section = data.get(SETTINGS_KEY)
    return section if isinstance(section, dict) else {}


def _safe_float(val: Any, default: float) -> float:
    try:
        out = float(val)
        return out if math.isfinite(out) else default
    except (TypeError, ValueError):
        return default


def _safe_int(val: Any, default: int) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def load_ai_config() -> AiConfig:
    """读配置。任何字段缺失/类型不对都回落到默认值，不抛异常。"""
    section = _raw_section()
    allow_lan = bool(section.get("allow_lan"))
    raw_base_url = str(section.get("base_url") or DEFAULT_BASE_URL).rstrip("/")
    try:
        base_url = validate_base_url(raw_base_url, allow_lan=allow_lan)
    except ValueError:
        log.warning("AI Base URL 不合法，已回落默认值：%s", _redact_url_for_log(raw_base_url))
        base_url = DEFAULT_BASE_URL

    raw_exec_mode = str(section.get("execution_mode") or "confirm").strip().lower()
    execution_mode = raw_exec_mode if raw_exec_mode in VALID_EXECUTION_MODES else "confirm"
    raw_compact_mode = str(section.get("compact_mode") or "extractive").strip().lower()
    compact_mode = raw_compact_mode if raw_compact_mode in VALID_COMPACT_MODES else "extractive"
    raw_threshold = _safe_float(section.get("auto_compact_threshold", 0.75), 0.75)
    auto_compact_threshold = min(0.95, max(0.3, raw_threshold))

    return AiConfig(
        base_url=base_url,
        model=str(section.get("model") or DEFAULT_MODEL),
        api_key=decrypt_secret(str(section.get("api_key_enc") or "")),
        max_tokens=max(64, _safe_int(section.get("max_tokens", DEFAULT_MAX_TOKENS), DEFAULT_MAX_TOKENS)),
        temperature=min(
            2.0, max(0.0, _safe_float(section.get("temperature", DEFAULT_TEMPERATURE), DEFAULT_TEMPERATURE))
        ),
        price_in=max(0.0, _safe_float(section.get("price_in", DEFAULT_PRICE_IN), DEFAULT_PRICE_IN)),
        price_out=max(0.0, _safe_float(section.get("price_out", DEFAULT_PRICE_OUT), DEFAULT_PRICE_OUT)),
        timeout=max(5.0, _safe_float(section.get("timeout", DEFAULT_TIMEOUT), DEFAULT_TIMEOUT)),
        provider=str(section.get("provider") or "custom"),
        models=[str(m) for m in (section.get("models") or []) if str(m).strip()],
        supports_image=bool(section.get("supports_image")),
        context_window=max(0, _safe_int(section.get("context_window", 0), 0)),
        allow_lan=allow_lan,
        fast_model=str(section.get("fast_model") or "").strip(),
        protocol=str(section.get("protocol") or "").strip(),
        model_context_windows={
            str(k): int(v)
            for k, v in (section.get("model_context_windows") or {}).items()
            if str(k).strip() and _safe_int(v, 0) > 0
        }
        if isinstance(section.get("model_context_windows"), dict)
        else {},
        execution_mode=execution_mode,
        auto_compact_enabled=bool(section.get("auto_compact_enabled", True)),
        auto_compact_threshold=auto_compact_threshold,
        compact_mode=compact_mode,
        popout_always_on_top=bool(section.get("popout_always_on_top", False)),
        popout_collapse_sidebar=bool(section.get("popout_collapse_sidebar", True)),
    )


def save_ai_config(config: AiConfig) -> None:
    """写配置。只覆盖 `ai` 这一段，其它设置原样保留。"""
    base_url = validate_base_url(config.base_url, allow_lan=config.allow_lan)
    data = user_settings.load_settings()
    data[SETTINGS_KEY] = {
        "base_url": base_url,
        "model": config.model,
        "api_key_enc": encrypt_secret(config.api_key),
        "max_tokens": int(config.max_tokens),
        "temperature": float(config.temperature if math.isfinite(config.temperature) else DEFAULT_TEMPERATURE),
        "price_in": float(config.price_in),
        "price_out": float(config.price_out),
        "timeout": float(config.timeout),
        "provider": config.provider,
        "models": list(config.models),
        "supports_image": bool(config.supports_image),
        "context_window": int(config.context_window),
        "allow_lan": bool(config.allow_lan),
        "fast_model": str(config.fast_model or "").strip(),
        "protocol": str(config.protocol or "").strip(),
        "model_context_windows": {
            str(k): int(v)
            for k, v in (config.model_context_windows or {}).items()
            if str(k).strip() and int(v or 0) > 0
        },
        "execution_mode": config.execution_mode if config.execution_mode in VALID_EXECUTION_MODES else "confirm",
        "auto_compact_enabled": bool(config.auto_compact_enabled),
        "auto_compact_threshold": float(min(0.95, max(0.3, float(config.auto_compact_threshold)))),
        "compact_mode": config.compact_mode if config.compact_mode in VALID_COMPACT_MODES else "extractive",
        "popout_always_on_top": bool(config.popout_always_on_top),
        "popout_collapse_sidebar": bool(config.popout_collapse_sidebar),
    }
    user_settings.save_settings(data)


def is_configured() -> bool:
    """是否已完成可用配置（云端需 Key，本地 Ollama/LM Studio 无需 Key）。"""
    return load_ai_config().configured
