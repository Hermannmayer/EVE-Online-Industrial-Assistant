"""AI 只读工具、多会话管理与 SSE 流式对话路由。"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from core.logger import log
from services import ai_chat_store
from services.ai_client import AiClient, AiClientError
from services.ai_settings import is_configured, load_ai_config
from services.ai_tools import TOOLS, call

router = APIRouter()

_PAGE_NAV_LABELS: dict[str, str] = {
    "query": "市场行情查询",
    "estimate": "估价与利润分析",
    "trade": "跨区套利",
    "storage": "资产仓库",
    "industry": "工业制造计划",
    "contract": "合同管理",
    "monitor": "市场脉冲监控",
}

_INTENT_RULES: list[tuple[tuple[str, ...], str, str, dict[str, Any]]] = [
    (("关注", "自选", "预警", "watchlist"), "watchlist.list", "monitor", {}),
    (("plex", "大盘", "脉冲", "行情", "市场", "走势", "趋势", "宏观"), "market.pulse", "monitor", {}),
    (("异动", "涨跌", "飙升", "暴跌", "mover"), "market.movers", "monitor", {"days": 3, "limit": 10}),
    (("lp", "军团商店", "兑换"), "market.lp_rates", "monitor", {}),
    (("库存", "资产", "机库", "仓库", "盘点"), "inventory.hangars", "storage", {}),
    (("计划", "生产", "制造", "排期", "甘特"), "plan.list", "industry", {}),
    (("采购", "缺料", "缺口", "补货"), "procurement.aggregate", "industry", {}),
    (("蓝图", "图纸"), "blueprint.owned", "industry", {}),
    (("合同", "contract"), "contract.list", "contract", {}),
    (("套利", "搬砖", "跨区"), "trade.arbitrage", "trade", {"type_id": 44992}),
]


def _sse(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False, default=str)}\n\n"


def _chunk_text(text: str, size: int = 28) -> Iterator[str]:
    for i in range(0, len(text), size):
        yield text[i : i + size]


def _pick_offline_tools(text: str) -> list[tuple[str, str, dict[str, Any]]]:
    low = (text or "").lower()
    exact = [name for name in TOOLS if name.lower() in low]
    if exact:
        return [(name, "monitor", {}) for name in exact[:2]]
    picked: list[tuple[str, str, dict[str, Any]]] = []
    seen: set[str] = set()
    for keywords, tool_name, nav, args in _INTENT_RULES:
        if tool_name in TOOLS and tool_name not in seen and any(k in low for k in keywords):
            picked.append((tool_name, nav, dict(args)))
            seen.add(tool_name)
        if len(picked) >= 2:
            break
    if not picked and "market.pulse" in TOOLS:
        picked.append(("market.pulse", "monitor", {}))
    return picked


def _summarize_tool_result(tool_name: str, result: Any) -> str:
    if isinstance(result, dict):
        if result.get("error"):
            return f"{tool_name} 返回错误: {result['error']}"
        data = result.get("data")
        if isinstance(data, list):
            return f"已查询 {tool_name}，共 {len(data)} 条记录。"
        if isinstance(data, dict):
            return f"已查询 {tool_name}，返回 {len(data)} 个字段。"
    return f"已完成 {tool_name} 查询。"


def _format_offline_reply(
    user_text: str,
    page: str,
    tool_outputs: list[tuple[str, Any]],
) -> str:
    page_label = _PAGE_NAV_LABELS.get(page, page or "终端首页")
    lines = [
        f"当前处于**本地只读工具模式**（页面：{page_label}）。已针对你的问题「{user_text[:48]}」执行以下真实数据查询：",
        "",
    ]
    for tool_name, res in tool_outputs:
        lines.append(f"### `{tool_name}`")
        data = res.get("data") if isinstance(res, dict) else res
        if isinstance(res, dict) and res.get("error"):
            lines.append(f"> 查询异常：{res['error']}")
            lines.append("")
            continue
        if isinstance(data, list):
            if not data:
                lines.append("当前无匹配记录。")
            else:
                lines.append(f"共命中 **{len(data)}** 条记录，前 {min(5, len(data))} 条摘要：")
                for row in data[:5]:
                    if isinstance(row, dict):
                        preview = " · ".join(f"{k}={v}" for k, v in list(row.items())[:4] if v is not None and v != "")
                        lines.append(f"- {preview}")
                    else:
                        lines.append(f"- {row}")
        elif isinstance(data, dict):
            keys = list(data.keys())[:8]
            for k in keys:
                val = data[k]
                if isinstance(val, (list, dict)):
                    summary = f"{len(val)} 项" if hasattr(val, "__len__") else str(val)
                    lines.append(f"- **{k}**: {summary}")
                else:
                    lines.append(f"- **{k}**: {val}")
        else:
            lines.append(str(data)[:400])
        lines.append("")
    lines.append("如需启用自由推理，请在右上角「设置 → AI 模型」中配置 API Key 或本地 Ollama 服务。")
    return "\n".join(lines)


@router.get("/tools")
def list_ai_tools() -> dict[str, Any]:
    """返回当前注册的只读 AI 工具元信息。"""
    return {
        "items": [
            {
                "name": spec.name,
                "description": spec.description,
                "params": spec.params,
                "max_rows": spec.max_rows,
                "sources": list(spec.sources),
            }
            for spec in TOOLS.values()
        ]
    }


@router.post("/tools/{tool_name}")
def invoke_ai_tool(tool_name: str, payload: dict[str, Any]) -> dict[str, Any]:
    """调用单个只读 AI 工具并返回信封结果。"""
    if tool_name not in TOOLS:
        raise HTTPException(status_code=404, detail=f"未知工具: {tool_name}")
    return dict(call(tool_name, payload or {}))


@router.get("/sessions")
def list_chat_sessions() -> dict[str, Any]:
    """列出本地保存的 AI 对话会话。"""
    return {
        "items": ai_chat_store.list_sessions(),
        "active_session_id": ai_chat_store.active_session_id(),
    }


@router.post("/sessions")
def create_chat_session(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """新建 AI 对话会话并设为当前活跃会话。"""
    title = str((payload or {}).get("title") or "新对话")
    session = ai_chat_store.create_session(title)
    return {
        "session": session,
        "items": ai_chat_store.list_sessions(),
    }


@router.get("/sessions/{session_id}/messages")
def get_session_messages(session_id: str) -> dict[str, Any]:
    """切换并读取指定会话的历史消息。"""
    messages = ai_chat_store.switch_session(session_id)
    return {
        "session_id": ai_chat_store.active_session_id(),
        "messages": messages,
    }


@router.delete("/sessions/{session_id}")
def delete_chat_session(session_id: str) -> dict[str, Any]:
    """删除指定 AI 对话会话并返回更新后的会话列表。"""
    messages = ai_chat_store.delete_session(session_id)
    return {
        "ok": True,
        "active_session_id": ai_chat_store.active_session_id(),
        "items": ai_chat_store.list_sessions(),
        "messages": messages,
    }


@router.post("/chat/stream")
def chat_stream(payload: dict[str, Any]) -> StreamingResponse:
    """流式 SSE 对话：优先调用已配置 LLM；未配置或离线时自动回退本地只读工具并流式输出。"""
    user_text = str(payload.get("message") or "").strip()
    if not user_text:
        raise HTTPException(status_code=400, detail="message 不能为空")
    req_session_id = str(payload.get("session_id") or "").strip()
    context = payload.get("context") if isinstance(payload.get("context"), dict) else {}
    page = str(context.get("page") or "monitor")
    image_data_url = payload.get("image_data_url")
    has_image = isinstance(image_data_url, str) and image_data_url.startswith("data:image/")

    if req_session_id:
        ai_chat_store.switch_session(req_session_id)
    active_sid = ai_chat_store.active_session_id()

    ai_chat_store.append_message(
        {
            "role": "user",
            "text": user_text,
            "content": user_text,
            "image": image_data_url if has_image else None,
        }
    )

    def event_gen() -> Iterator[str]:
        yield _sse({"type": "session", "session_id": active_sid})

        used_llm = False
        accumulated = ""
        accumulated_reasoning = ""
        evidence_items: list[dict[str, Any]] = []

        if is_configured():
            try:
                cfg = load_ai_config()
                client = AiClient(cfg)
                history = ai_chat_store.load_messages()[-12:]
                llm_messages: list[dict[str, Any]] = [
                    {
                        "role": "system",
                        "content": (
                            f"你是 EVE Online 莱茵工业终端 AI 助手。当前用户所在页面：{_PAGE_NAV_LABELS.get(page, page)}。"
                            "请用简洁专业中文回答。"
                        ),
                    }
                ]
                for m in history[:-1]:
                    role = str(m.get("role") or "user")
                    if role not in ("user", "assistant", "system"):
                        continue
                    llm_messages.append({"role": role, "content": str(m.get("text") or m.get("content") or "")})

                if has_image and cfg.supports_image:
                    llm_messages.append(
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": user_text},
                                {"type": "image_url", "image_url": {"url": image_data_url}},
                            ],
                        }
                    )
                else:
                    llm_messages.append({"role": "user", "content": user_text})

                pending_events: list[dict[str, Any]] = []

                def on_delta(channel: str, chunk: str) -> None:
                    if not chunk:
                        return
                    if channel == "reasoning":
                        pending_events.append({"type": "delta", "reasoning": chunk, "content": ""})
                    else:
                        pending_events.append({"type": "delta", "content": chunk})

                yield _sse(
                    {
                        "type": "tool_step",
                        "tool": "llm.chat_stream",
                        "status": "running",
                        "summary": f"正在连接 {cfg.model}...",
                    }
                )
                resp = client.chat_stream(llm_messages, on_delta=on_delta)
                for ev in pending_events:
                    if ev.get("content"):
                        accumulated += str(ev["content"])
                    if ev.get("reasoning"):
                        accumulated_reasoning += str(ev["reasoning"])
                    yield _sse(ev)
                if not accumulated and resp.content:
                    accumulated = resp.content
                    for part in _chunk_text(accumulated):
                        yield _sse({"type": "delta", "content": part})
                yield _sse(
                    {
                        "type": "tool_step",
                        "tool": "llm.chat_stream",
                        "status": "done",
                        "summary": f"{cfg.model} 响应完成",
                    }
                )
                used_llm = True
            except (AiClientError, OSError, ValueError) as exc:
                log.warning("LLM 流式调用失败，回退至本地只读工具模式: %s", exc, exc_info=True)
                yield _sse(
                    {
                        "type": "tool_step",
                        "tool": "llm.chat_stream",
                        "status": "error",
                        "summary": f"在线模型不可用，已切换至本地只读工具模式（{str(exc)[:60]}）",
                    }
                )

        if not used_llm:
            picked = _pick_offline_tools(user_text)
            tool_outputs: list[tuple[str, Any]] = []
            for tool_name, nav, args in picked:
                yield _sse(
                    {
                        "type": "tool_step",
                        "tool": tool_name,
                        "status": "running",
                        "summary": f"正在查询本地数据库：{tool_name}...",
                    }
                )
                try:
                    res = dict(call(tool_name, args))
                    summary = _summarize_tool_result(tool_name, res)
                    tool_outputs.append((tool_name, res))
                    evidence_items.append(
                        {
                            "label": f"{tool_name} → {_PAGE_NAV_LABELS.get(nav, nav)}",
                            "nav": nav,
                            "tool": tool_name,
                        }
                    )
                    yield _sse(
                        {
                            "type": "tool_step",
                            "tool": tool_name,
                            "status": "done",
                            "summary": summary,
                        }
                    )
                except Exception as exc:
                    log.warning("调用本地 AI 工具失败 tool=%s", tool_name, exc_info=True)
                    tool_outputs.append((tool_name, {"error": str(exc)}))
                    yield _sse(
                        {
                            "type": "tool_step",
                            "tool": tool_name,
                            "status": "error",
                            "summary": f"{tool_name} 调用失败：{exc}",
                        }
                    )

            if evidence_items:
                yield _sse({"type": "evidence", "items": evidence_items})

            accumulated = _format_offline_reply(user_text, page, tool_outputs)
            for part in _chunk_text(accumulated, 32):
                yield _sse({"type": "delta", "content": part})
                time.sleep(0.015)

        ai_chat_store.append_message(
            {
                "role": "assistant",
                "text": accumulated,
                "content": accumulated,
                "reasoning": accumulated_reasoning,
                "evidence": evidence_items,
            }
        )
        yield _sse({"type": "done", "mode": "llm" if used_llm else "offline_tools", "session_id": active_sid})

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
