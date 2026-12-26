"""AI 只读工具层：模型能看到的唯一数据入口。

`call()` 返回统一信封 `{ok, data, meta{rows, truncated, source, as_of}}`，`as_of` 必带。
handler 必须只读（有静态测试扫描写 SQL）；参数先按 JSON Schema 校验再进 handler。
本模块不提供任何执行 SQL 的工具。
"""

from __future__ import annotations

from services.ai.tools.common import JITA_RID, TRADE_HUBS, ToolArgumentError, ToolSpec, _as_of, _names
from services.ai.tools.inventory_tools import _appraisal_rows, _merge_appraisal_rows
from services.ai.tools.registry import (
    SYSTEM_PROMPT,
    TOOLS,
    _coerce,
    _validate,
    build_system_prompt,
    call,
    tool_names,
    tool_schemas,
    truncate_tool_result,
)
from services.infra.database_manager import get_db

__all__ = [
    "JITA_RID",
    "SYSTEM_PROMPT",
    "TOOLS",
    "TRADE_HUBS",
    "ToolArgumentError",
    "ToolSpec",
    "_appraisal_rows",
    "_as_of",
    "_coerce",
    "_merge_appraisal_rows",
    "_names",
    "_validate",
    "build_system_prompt",
    "call",
    "get_db",
    "tool_names",
    "tool_schemas",
    "truncate_tool_result",
]
