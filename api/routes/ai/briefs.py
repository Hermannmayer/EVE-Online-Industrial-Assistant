"""AI 系统提示词预览、只读工具清单与单工具调用路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from ._common import _PAGE_NAV_LABELS

router = APIRouter()


@router.get("/prompt-preview")
def get_prompt_preview(page: str = "") -> dict[str, Any]:
    """返回当前系统提示词预览与已注册工具摘要列表。"""
    from services.ai.tools import TOOLS, build_system_prompt

    extra = ""
    if page.strip():
        label = _PAGE_NAV_LABELS.get(page.strip(), page.strip())
        extra = f"## 用户当前所在页面\n{label}"
    prompt = build_system_prompt("chat", extra=extra)
    tools = [
        {"name": spec.name, "description": spec.description, "sources": list(spec.sources)} for spec in TOOLS.values()
    ]
    return {
        "ok": True,
        "system_prompt": prompt,
        "prompt": prompt,
        "tools": tools,
        "tool_count": len(tools),
    }


@router.get("/tools")
def list_ai_tools() -> dict[str, Any]:
    """返回当前注册的只读 AI 工具元信息。"""
    from services.ai.tools import TOOLS

    items = [
        {
            "name": spec.name,
            "description": spec.description,
            "params": spec.params,
            "max_rows": spec.max_rows,
            "sources": list(spec.sources),
        }
        for spec in TOOLS.values()
    ]
    return {"items": items, "tools": items}


@router.post("/tools/{tool_name}")
def invoke_ai_tool(tool_name: str, payload: dict[str, Any]) -> dict[str, Any]:
    """调用单个只读 AI 工具并返回信封结果。"""
    from services.ai.tools import TOOLS, call

    if tool_name not in TOOLS:
        raise HTTPException(status_code=404, detail=f"未知工具: {tool_name}")
    return dict(call(tool_name, payload or {}))
