"""多协议 AI 客户端包：重导出原 ai_client 模块的全部符号并保持 patch 目标等价。"""

from __future__ import annotations

import sys
import types
from typing import Any

from . import client as client
from . import errors as errors
from . import models as models
from . import parsing as parsing
from . import payloads as payloads
from . import streaming_native as streaming_native
from . import streaming_openai as streaming_openai
from . import transport as transport
from .client import AiClient as AiClient
from .client import _sleep_backoff as _sleep_backoff
from .errors import _cancelled_error as _cancelled_error
from .errors import _http_message as _http_message
from .errors import _sanitize_error_detail as _sanitize_error_detail
from .models import (
    _OPENAI_REASONING_RE as _OPENAI_REASONING_RE,
)
from .models import (
    _REASONING_MODEL_RE as _REASONING_MODEL_RE,
)
from .models import (
    _TOOL_NAME_DOT_ESC as _TOOL_NAME_DOT_ESC,
)
from .models import (
    ANTHROPIC_VERSION as ANTHROPIC_VERSION,
)
from .models import (
    MAX_RESPONSE_BYTES as MAX_RESPONSE_BYTES,
)
from .models import (
    MAX_RETRIES as MAX_RETRIES,
)
from .models import (
    AiClientError as AiClientError,
)
from .models import (
    AiResponse as AiResponse,
)
from .models import (
    AiUsage as AiUsage,
)
from .models import (
    _decode_tool_calls as _decode_tool_calls,
)
from .models import (
    _decode_tool_name as _decode_tool_name,
)
from .models import (
    _encode_messages_tool_names as _encode_messages_tool_names,
)
from .models import (
    _encode_tool_name as _encode_tool_name,
)
from .models import (
    _encode_tool_schemas as _encode_tool_schemas,
)
from .models import (
    _split_inline_think as _split_inline_think,
)
from .models import (
    _ThinkStreamSplitter as _ThinkStreamSplitter,
)
from .models import (
    _uses_max_completion_tokens as _uses_max_completion_tokens,
)
from .models import (
    is_reasoning_model as is_reasoning_model,
)
from .parsing import _int_or_zero as _int_or_zero
from .parsing import _parse_usage_openai as _parse_usage_openai
from .payloads import _data_uri_to_anthropic_image as _data_uri_to_anthropic_image
from .transport import (
    _build_opener as _build_opener,
)
from .transport import (
    _build_ssl_context as _build_ssl_context,
)
from .transport import (
    _NoCrossOriginRedirectHandler as _NoCrossOriginRedirectHandler,
)
from .transport import (
    _origin as _origin,
)
from .transport import (
    _parse_retry_after as _parse_retry_after,
)

__all__ = ["AiClient", "AiClientError", "AiResponse", "AiUsage", "is_reasoning_model"]

_SUBMODULES = (
    models,
    errors,
    payloads,
    transport,
    parsing,
    streaming_openai,
    streaming_native,
    client,
)
_EXPORTED_NAMES = (
    "_TOOL_NAME_DOT_ESC",
    "_encode_tool_name",
    "_decode_tool_name",
    "_encode_tool_schemas",
    "_encode_messages_tool_names",
    "_decode_tool_calls",
    "MAX_RETRIES",
    "MAX_RESPONSE_BYTES",
    "ANTHROPIC_VERSION",
    "_REASONING_MODEL_RE",
    "_OPENAI_REASONING_RE",
    "is_reasoning_model",
    "_uses_max_completion_tokens",
    "AiClientError",
    "AiUsage",
    "AiResponse",
    "_ThinkStreamSplitter",
    "_split_inline_think",
    "_origin",
    "_NoCrossOriginRedirectHandler",
    "_build_ssl_context",
    "_build_opener",
    "_int_or_zero",
    "_parse_usage_openai",
    "_parse_retry_after",
    "_cancelled_error",
    "_sleep_backoff",
    "_data_uri_to_anthropic_image",
    "AiClient",
    "_sanitize_error_detail",
    "_http_message",
)
_PATCH_TARGETS: dict[str, tuple[types.ModuleType, ...]] = {
    _name: tuple(_module for _module in _SUBMODULES if _name in vars(_module)) for _name in _EXPORTED_NAMES
}


class _PatchedModule(types.ModuleType):
    """把包属性赋值同步到持有同名绑定的子模块，保持原单模块的 patch 读取语义。"""

    def __setattr__(self, name: str, value: Any) -> None:
        for target in _PATCH_TARGETS.get(name, ()):
            setattr(target, name, value)
        super().__setattr__(name, value)


sys.modules[__name__].__class__ = _PatchedModule
