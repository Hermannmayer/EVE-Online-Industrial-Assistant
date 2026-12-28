"""AiClient 各能力 mixin 共享的配置与辅助接口声明。"""

from __future__ import annotations

from typing import Any

from services.ai.ai_settings import AiConfig

from .models import AiClientError


class _AiClientBase:
    """声明各 mixin 共享的配置与辅助方法签名。"""

    _config: AiConfig

    @property
    def protocol(self) -> str:
        raise NotImplementedError

    def _require_configured(self) -> None:
        raise NotImplementedError

    def _validate_urls(self, url: str) -> dict[tuple[str, int], list[str]]:
        raise NotImplementedError

    def _http_error(self, exc: Any) -> AiClientError:
        raise NotImplementedError
