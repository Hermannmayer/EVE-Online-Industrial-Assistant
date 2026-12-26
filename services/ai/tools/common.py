"""AI 只读工具公共常量、类型与数据结构。"""

from __future__ import annotations

import inspect
import sqlite3
from collections.abc import Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from typing import Any, get_type_hints

from core.logger import log

#: 吉他（The Forge）—— 与 `services.market.price_history.REGION_ID` 同值
JITA_RID = 10000002
_NAME_CHUNK_SIZE = 500

#: 五大商贸星域（跨枢纽套利对比用）
TRADE_HUBS: dict[int, str] = {
    10000002: "Jita (The Forge)",
    10000043: "Amarr (Domain)",
    10000032: "Dodixie (Sinq Laison)",
    10000030: "Rens (Heimatar)",
    10000042: "Hek (Metropolis)",
}


class ToolArgumentError(ValueError):
    """参数不合法（类型错 / 越界 / 枚举外 / 缺必填）。"""


@dataclass(frozen=True, slots=True)
class ToolSpec:
    """一个只读工具的描述。"""

    name: str
    description: str
    params: dict[str, Any]
    handler: Callable[[dict[str, Any]], Any]
    max_rows: int = 60
    sources: tuple[str, ...] = field(default_factory=tuple)


TOOL_REGISTRY: dict[str, ToolSpec] = {}

_PY_TYPE_TO_JSON: dict[type, str] = {
    int: "integer",
    float: "number",
    bool: "boolean",
    str: "string",
    list: "array",
    dict: "object",
}


def param_spec(kind: str, *, description: str = "", **constraints: Any) -> dict[str, Any]:
    """构建单个参数的 JSON Schema 描述。"""
    spec: dict[str, Any] = {"type": kind}
    if description:
        spec["description"] = description
    spec.update(constraints)
    return spec


def object_schema(properties: dict[str, Any], required: Sequence[str] = ()) -> dict[str, Any]:
    """构建禁额外字段的 JSON Schema object 定义。"""
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


def _derive_schema_from_fn(fn: Callable[..., Any]) -> dict[str, Any]:
    sig = inspect.signature(fn)
    hints: dict[str, Any] = {}
    with suppress(Exception):
        hints = get_type_hints(fn)
    properties: dict[str, Any] = {}
    required: list[str] = []
    for pname, param in sig.parameters.items():
        if pname in ("args", "kwargs"):
            continue
        ann = hints.get(pname)
        json_type = _PY_TYPE_TO_JSON.get(ann, "string") if isinstance(ann, type) else "string"
        properties[pname] = {"type": json_type}
        if param.default is inspect.Parameter.empty:
            required.append(pname)
    return object_schema(properties, required)


def ai_tool(
    name: str,
    description: str,
    *,
    params: dict[str, Any] | None = None,
    required: Sequence[str] = (),
    max_rows: int = 80,
    sources: tuple[str, ...] = (),
) -> Callable[[Callable[[dict[str, Any]], Any]], Callable[[dict[str, Any]], Any]]:
    """装饰器：将函数注册为 AI 只读工具并自动生成或规范化 JSON Schema。"""

    def _decorator(fn: Callable[[dict[str, Any]], Any]) -> Callable[[dict[str, Any]], Any]:
        if params is None:
            schema = _derive_schema_from_fn(fn)
        elif params.get("type") == "object" and "properties" in params:
            schema = params
        else:
            schema = object_schema(params, required)
        TOOL_REGISTRY[name] = ToolSpec(
            name=name,
            description=description,
            params=schema,
            handler=fn,
            max_rows=max_rows,
            sources=sources,
        )
        return fn

    return _decorator


def _as_of(type_id: int | None = None, region_id: int | None = None) -> str | None:
    """价格快照时间 —— 优先按本次查询的 type_id/region_id 精确取，缺省时回退全局最新时间。"""
    try:
        from services.ai import tools as _ai_tools_pkg

        with _ai_tools_pkg.get_db().connect("mkt") as conn:
            row = None
            if type_id is not None and region_id is not None:
                row = conn.execute(
                    "SELECT MAX(fetch_time) FROM market_prices WHERE type_id = ? AND region_id = ?",
                    (int(type_id), int(region_id)),
                ).fetchone()
            elif type_id is not None:
                row = conn.execute(
                    "SELECT MAX(fetch_time) FROM market_prices WHERE type_id = ?",
                    (int(type_id),),
                ).fetchone()
            if not row or not row[0]:
                row = conn.execute("SELECT MAX(fetch_time) FROM market_prices").fetchone()
        return str(row[0]) if row and row[0] else None
    except sqlite3.Error:
        log.debug("读取价格快照时间失败", exc_info=True)
        return None


def _names(type_ids: list[int]) -> dict[int, str]:
    """批量取中文名（`ref.item`，空名回落到英文名），按 500 分块避免超出 SQLite 变量上限。"""
    unique_ids = list(dict.fromkeys(int(tid) for tid in type_ids))
    if not unique_ids:
        return {}
    result: dict[int, str] = {}
    try:
        from services.ai import tools as _ai_tools_pkg

        db = _ai_tools_pkg.get_db()
        if hasattr(db, "query_by_ids"):
            rows = db.query_by_ids(
                "ref",
                "SELECT type_id, COALESCE(NULLIF(zh_name, ''), en_name, CAST(type_id AS TEXT))"
                " FROM item WHERE type_id IN ({placeholders})",
                unique_ids,
                chunk_size=_NAME_CHUNK_SIZE,
            )
            for tid, name in rows:
                result[int(tid)] = str(name)
        else:
            from core.sql_utils import chunked, in_placeholders

            with db.connect("ref") as conn:
                for chunk in chunked(unique_ids, _NAME_CHUNK_SIZE):
                    rows = conn.execute(
                        "SELECT type_id, COALESCE(NULLIF(zh_name, ''), en_name, CAST(type_id AS TEXT))"
                        f" FROM item WHERE type_id IN ({in_placeholders(len(chunk))})",
                        tuple(chunk),
                    ).fetchall()
                    for tid, name in rows:
                        result[int(tid)] = str(name)
        return result
    except sqlite3.Error:
        log.debug("批量取物品名失败", exc_info=True)
        return result
