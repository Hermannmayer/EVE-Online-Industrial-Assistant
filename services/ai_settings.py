"""AI 配置与 API Key 存储。

密钥经 DPAPI 绑定当前用户加密后写入 `data/settings.json` 的 `ai.api_key_enc`；
非 Windows 降级为 base64 并记警告，不抛异常。价格单位为人民币元 / 百万 token。
"""

from __future__ import annotations

import base64
import ctypes
import ipaddress
import sys
import urllib.parse
from ctypes import wintypes
from dataclasses import asdict, dataclass, field

from core.logger import log
from services import user_settings

__all__ = [
    "DEFAULT_BASE_URL",
    "DEFAULT_MODEL",
    "AiConfig",
    "decrypt_secret",
    "encrypt_secret",
    "is_configured",
    "load_ai_config",
    "mask_key",
    "save_ai_config",
    "validate_base_url",
]

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost"})
_LINK_LOCAL_NET = ipaddress.ip_network("169.254.0.0/16")

#: settings.json 里 AI 配置所在的键
SETTINGS_KEY = "ai"

DEFAULT_BASE_URL = "https://api.deepseek.com/v1"
DEFAULT_MODEL = "deepseek-chat"

#: 参考价（元 / 百万 token）—— 可在配置页改
DEFAULT_PRICE_IN = 1.0
DEFAULT_PRICE_OUT = 4.0

#: 单次输出上限。原来 1200 太小：模型先吐工具调用、再吐正文，预算常在工具段就烧完，
#: 于是用户看到「调了 13 个工具 · 39046 tokens」+「（模型没有返回内容）」。
DEFAULT_MAX_TOKENS = 4000
DEFAULT_TEMPERATURE = 0.3
DEFAULT_TIMEOUT = 60.0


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
    #: 供应商预设 id（见 `services.ai_providers`）；只用于回显与预填，运行期以 base_url 为准。
    provider: str = "custom"
    #: 上次「获取模型」拉到的 id 列表（**只是候选**，真正用的是 model）。
    models: list[str] = field(default_factory=list)
    #: 当前模型能否吃图片（多模态）。模型能力接口不统一，由用户在设置里勾选。
    supports_image: bool = False
    #: 上下文窗口（tokens），0 = 未知；仅用于提示，不参与计价。
    context_window: int = 0

    @property
    def configured(self) -> bool:
        """有 Key 才算配置好 —— 空 Key 调出去只会拿到 401。"""
        return bool(self.api_key.strip())

    def as_dict(self) -> dict:
        """给 QML 的只读视图（**不含明文 Key**）。"""
        data = asdict(self)
        data["api_key"] = mask_key(self.api_key)
        data["configured"] = self.configured
        return data


def mask_key(api_key: str) -> str:
    """把 Key 打码成 `sk-…abcd`；短到没法打码时只回 4 个点。"""
    text = (api_key or "").strip()
    if not text:
        return ""
    if len(text) <= 8:
        return "•" * len(text)
    return f"{text[:3]}…{text[-4:]}"


# ── DPAPI ──


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _win32_available() -> bool:
    return sys.platform == "win32"


def _protect(raw: bytes) -> bytes | None:
    """Windows 上用当前用户凭据加密；失败返回 `None`（调用方降级）。"""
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
        # 吞的是 ctypes 调用异常：DPAPI 不可用时必须降级，不能把配置页打挂
        log.warning("DPAPI 加密失败，降级为 base64", exc_info=True)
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


def encrypt_secret(plain: str) -> str:
    """明文 → 可落盘的字符串（DPAPI 结果 base64；降级时 base64 明文并加前缀）。"""
    raw = (plain or "").encode("utf-8")
    if not raw:
        return ""
    protected = _protect(raw)
    if protected is not None:
        return "dpapi:" + base64.b64encode(protected).decode("ascii")
    log.warning("AI 密钥以明文 base64 存储（当前平台不支持 DPAPI）")
    return "b64:" + base64.b64encode(raw).decode("ascii")


def decrypt_secret(token: str) -> str:
    """落盘字符串 → 明文；认得的格式都解不开时返回空串（不让配置页炸）。"""
    text = (token or "").strip()
    if not text:
        return ""
    try:
        if text.startswith("dpapi:"):
            blob = base64.b64decode(text[len("dpapi:") :])
            plain = _unprotect(blob)
            return plain.decode("utf-8") if plain else ""
        if text.startswith("b64:"):
            return base64.b64decode(text[len("b64:") :]).decode("utf-8")
        # 历史 / 手改数据：当成 base64 试一次
        return base64.b64decode(text).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        log.warning("AI 密钥解码失败，按未配置处理", exc_info=True)
        return ""


# ── 读写 ──


def _raw_section() -> dict:
    data = user_settings.load_settings()
    section = data.get(SETTINGS_KEY)
    return section if isinstance(section, dict) else {}


def validate_base_url(url: str) -> str:
    """校验 AI Base URL，仅放行 https:// 与显式回环 http://127.0.0.1 / http://localhost。

    拒绝 file://、ftp://、data:// 等协议及 169.254.0.0/16 链路本地地址；
    合法时返回去除首尾空白与末尾斜杠的 URL，非法时抛出 ValueError。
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
        effective_ip = getattr(ip, "ipv4_mapped", None) or ip
        if effective_ip in _LINK_LOCAL_NET or effective_ip.is_link_local:
            raise ValueError("Base URL 禁止指向链路本地地址 169.254.0.0/16")
        if effective_ip.is_unspecified or effective_ip.is_multicast:
            raise ValueError("Base URL 禁止指向未指定或组播地址")
        if effective_ip.is_private and not effective_ip.is_loopback:
            raise ValueError("Base URL 禁止指向内网私有地址")
    if scheme == "http" and host not in _LOOPBACK_HOSTS:
        raise ValueError("非回环地址仅允许使用 https://")
    return text.rstrip("/")


def load_ai_config() -> AiConfig:
    """读配置。任何字段缺失/类型不对都回落到默认值，**不抛异常**。"""
    section = _raw_section()

    def _num(key: str, default: float) -> float:
        try:
            return float(section.get(key, default))
        except (TypeError, ValueError):
            return default

    def _int(key: str, default: int) -> int:
        try:
            return int(section.get(key, default))
        except (TypeError, ValueError):
            return default

    raw_base_url = str(section.get("base_url") or DEFAULT_BASE_URL).rstrip("/")
    try:
        base_url = validate_base_url(raw_base_url)
    except ValueError:
        log.warning("AI Base URL 不合法，已回落默认值：%s", raw_base_url)
        base_url = DEFAULT_BASE_URL

    return AiConfig(
        base_url=base_url,
        model=str(section.get("model") or DEFAULT_MODEL),
        api_key=decrypt_secret(str(section.get("api_key_enc") or "")),
        max_tokens=max(64, _int("max_tokens", DEFAULT_MAX_TOKENS)),
        temperature=min(2.0, max(0.0, _num("temperature", DEFAULT_TEMPERATURE))),
        price_in=max(0.0, _num("price_in", DEFAULT_PRICE_IN)),
        price_out=max(0.0, _num("price_out", DEFAULT_PRICE_OUT)),
        timeout=max(5.0, _num("timeout", DEFAULT_TIMEOUT)),
        provider=str(section.get("provider") or "custom"),
        models=[str(m) for m in (section.get("models") or []) if str(m).strip()],
        supports_image=bool(section.get("supports_image")),
        context_window=max(0, _int("context_window", 0)),
    )


def save_ai_config(config: AiConfig) -> None:
    """写配置。只覆盖 `ai` 这一段，其它设置原样保留。"""
    base_url = validate_base_url(config.base_url)
    data = user_settings.load_settings()
    data[SETTINGS_KEY] = {
        "base_url": base_url,
        "model": config.model,
        "api_key_enc": encrypt_secret(config.api_key),
        "max_tokens": int(config.max_tokens),
        "temperature": float(config.temperature),
        "price_in": float(config.price_in),
        "price_out": float(config.price_out),
        "timeout": float(config.timeout),
        "provider": config.provider,
        "models": list(config.models),
        "supports_image": bool(config.supports_image),
        "context_window": int(config.context_window),
    }
    user_settings.save_settings(data)


def is_configured() -> bool:
    """是否已填 Key（QML 用它决定面板灰显与否）。"""
    return load_ai_config().configured
