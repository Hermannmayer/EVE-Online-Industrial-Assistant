"""AI 只读工具、配置读写/探测/测试/模型采集、多会话管理、提案 CRUD 与 SSE 流式对话路由。"""

from __future__ import annotations

import base64
import binascii
import json
import queue
import threading
import time
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from core.container import get_container
from core.logger import log
from services.ai import ai_chat_store, ai_image, ai_providers
from services.ai.ai_client import AiClient, AiClientError, AiResponse, AiUsage
from services.ai.ai_settings import (
    AiConfig,
    detect_local_providers,
    is_configured,
    load_ai_config,
    mask_key,
    save_ai_config,
)
from services.ai.tools import (
    TOOLS,
    build_system_prompt,
    call,
    tool_schemas,
    truncate_tool_result,
)
from services.infra.database_manager import get_db
from services.infra.event_bus import (
    EVENT_PLANS_CHANGED,
    EVENT_WATCHLIST_CHANGED,
    get_event_bus,
)
from services.infra.json_store import read_json_strict

router = APIRouter()

_MAX_TOOL_ROUNDS = 16
_MAX_TOTAL_TOOL_CALLS = 24
_MAX_ROUND_TOOL_CALLS = 8
_MAX_REPEAT_TOOL_CALLS = 2
_MAX_CONTEXT_PILLS = 8
_COMPACT_KEEP_RECENT = 6
_COMPACT_SUMMARY_MAX_CHARS = 2400
_PROPOSAL_TOOL_NAMES = frozenset(
    {
        "analytics.startable",
        "plan.propose_build",
        "plan.propose_custom",
        "plan.propose_update",
        "purchase.propose",
        "watchlist.propose",
        "watchlist.propose_update",
        "trade.propose_cart",
    }
)
_DISPLAYABLE_PROPOSAL_KINDS = frozenset(
    {
        "build",
        "purchase",
        "watchlist",
        "plan_create_custom",
        "plan_update",
        "watchlist_update",
        "trade_cart_apply",
        "composite",
    }
)
_APPLIABLE_PROPOSAL_KINDS = frozenset(
    {
        "build",
        "watchlist",
        "plan_create_custom",
        "plan_update",
        "watchlist_update",
        "trade_cart_apply",
        "composite",
    }
)
_PLAN_UPDATE_ALLOWED_FIELDS = frozenset(
    {
        "runs",
        "parallels",
        "me",
        "te",
        "mat_hub",
        "sell_hub",
        "mat_hangar_id",
        "deposit_hangar_id",
        "status",
        "char_name",
    }
)
_UNDO_MAX_ITEMS = 30

_CANCEL_LOCK = threading.RLock()
_ACTIVE_CANCELS: dict[str, threading.Event] = {}

_PROPOSAL_LOCK = threading.RLock()
_LAST_APPLIED_ACTION: dict[str, Any] = {}
_UNDO_STACK: list[dict[str, Any]] = []

_PAGE_NAV_LABELS: dict[str, str] = {
    "query": "市场行情查询",
    "estimate": "估价与利润分析",
    "trade": "跨区套利",
    "storage": "资产仓库",
    "industry": "工业制造计划",
    "contract": "合同管理",
    "watchlist": "市场脉冲监控",
}

_INTENT_RULES: list[tuple[tuple[str, ...], str, str, dict[str, Any]]] = [
    (("关注", "自选", "预警", "watchlist"), "watchlist.list", "watchlist", {}),
    (("plex", "大盘", "脉冲", "行情", "市场", "走势", "趋势", "宏观"), "market.pulse", "watchlist", {}),
    (("异动", "涨跌", "飙升", "暴跌", "mover"), "market.movers", "watchlist", {"days": 3, "limit": 10}),
    (("lp", "军团商店", "兑换"), "market.lp_rates", "watchlist", {}),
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


def _tool_result_max_chars(context_window: int = 0) -> int:
    ctx = int(context_window or 0)
    if ctx >= 200_000:
        return 64_000
    if ctx >= 64_000:
        return 32_000
    return 8_000


def _estimate_text_tokens(text: str) -> int:
    if not text:
        return 0
    total = 0.0
    for ch in text:
        total += 1.5 if ord(ch) > 127 else 0.35
    return max(1, int(total))


def _estimate_message_tokens(message: dict[str, Any]) -> int:
    text = str(message.get("text") or message.get("content") or "")
    reasoning = str(message.get("reasoning") or "")
    return 4 + _estimate_text_tokens(text) + _estimate_text_tokens(reasoning)


def _extractive_compact_summary(
    messages: list[dict[str, Any]],
    max_chars: int = _COMPACT_SUMMARY_MAX_CHARS,
) -> str:
    """零额外 token 的提取式压缩：提炼早期消息要点，保留物品/数字/决策。"""
    if not messages:
        return ""
    lines: list[str] = []
    per_msg = max(60, min(120, max_chars // max(1, len(messages))))
    for msg in messages:
        role = "用户" if msg.get("role") == "user" else "助手"
        text = " ".join(str(msg.get("text") or msg.get("content") or "").split())
        if not text:
            continue
        snippet = text if len(text) <= per_msg else (text[: per_msg - 1].rstrip() + "…")
        lines.append(f"- {role}：{snippet}")
    joined = "\n".join(lines)
    if len(joined) > max_chars:
        joined = joined[-max_chars:]
        nl = joined.find("\n")
        if 0 <= nl < 120:
            joined = joined[nl + 1 :]
    return joined.strip()


def _parse_tool_call(tool_call: Any) -> tuple[str, dict[str, Any], str]:
    if not isinstance(tool_call, dict):
        return "", {}, ""
    call_id = str(tool_call.get("id") or "")
    function = tool_call.get("function") or {}
    if not isinstance(function, dict):
        return "", {}, call_id
    name = str(function.get("name") or "")
    raw_args = function.get("arguments")
    if isinstance(raw_args, dict):
        return name, dict(raw_args), call_id
    try:
        parsed = json.loads(raw_args) if raw_args else {}
    except (TypeError, ValueError):
        log.warning("AI 工具参数不是合法 JSON：%s", raw_args)
        return name, {}, call_id
    return name, dict(parsed) if isinstance(parsed, dict) else {}, call_id


def _build_config_from_payload(cur: AiConfig, body: dict[str, Any]) -> AiConfig:
    raw_key = body.get("api_key")
    api_key = str(raw_key).strip() if isinstance(raw_key, str) and raw_key.strip() else cur.api_key
    if body.get("clear_api_key") is True:
        api_key = ""
    fast_model = str(body["fast_model"]).strip() if "fast_model" in body else cur.fast_model
    protocol = str(body["protocol"]).strip() if "protocol" in body else cur.protocol
    return AiConfig(
        base_url=str(body.get("base_url") or cur.base_url).strip(),
        model=str(body.get("model") or cur.model).strip(),
        api_key=api_key,
        max_tokens=int(body.get("max_tokens", cur.max_tokens) or cur.max_tokens),
        temperature=float(body.get("temperature", cur.temperature)),
        price_in=float(body.get("price_in", cur.price_in)),
        price_out=float(body.get("price_out", cur.price_out)),
        timeout=float(body.get("timeout", cur.timeout)),
        provider=str(body.get("provider") or cur.provider),
        models=list(body["models"]) if isinstance(body.get("models"), list) else list(cur.models),
        supports_image=bool(body.get("supports_image", cur.supports_image)),
        context_window=int(body.get("context_window", cur.context_window) or 0),
        allow_lan=bool(body.get("allow_lan", getattr(cur, "allow_lan", False))),
        fast_model=fast_model,
        protocol=protocol,
        model_context_windows=dict(cur.model_context_windows),
    )


def _validate_image_data_url(data_url: str, cfg: AiConfig | None) -> None:
    """校验多模态图片 data URL 的格式、体积（≤10MB）及当前模型视觉能力。"""
    if not data_url.startswith("data:image/") or ";base64," not in data_url:
        raise HTTPException(status_code=400, detail="图片附件格式无效，仅支持 base64 data:image/* URL")
    _head, b64_part = data_url.split(";base64,", 1)
    # 先用长度估算避免对超大字符串做全量解码
    est_bytes = (len(b64_part) * 3) // 4
    if est_bytes > ai_image.MAX_RAW_BYTES + 1024:
        raise HTTPException(status_code=400, detail="图片附件超过 10MB 体积上限")
    try:
        raw = base64.b64decode(b64_part, validate=False)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(status_code=400, detail="图片附件 base64 数据损坏") from exc
    if len(raw) > ai_image.MAX_RAW_BYTES:
        raise HTTPException(status_code=400, detail="图片附件超过 10MB 体积上限")
    if cfg is not None and not cfg.supports_image:
        raise HTTPException(
            status_code=400,
            detail="当前模型不支持图片附件，请在 AI 配置中切换支持视觉的模型或开启图片支持",
        )


def _read_session_messages_readonly(session_id: str) -> list[dict[str, Any]]:
    """无副作用读取指定会话消息列表（不改变当前活跃会话指针）。"""
    raw, failed = read_json_strict(ai_chat_store.history_path())
    if failed or not isinstance(raw, dict):
        return ai_chat_store.load_messages()
    sessions = raw.get("sessions")
    if isinstance(sessions, list):
        for sess in sessions:
            if isinstance(sess, dict) and str(sess.get("id") or "") == session_id:
                msgs = sess.get("messages")
                return list(msgs) if isinstance(msgs, list) else []
    return ai_chat_store.load_messages()


def _pick_offline_tools(text: str) -> list[tuple[str, str, dict[str, Any]]]:
    low = (text or "").lower()
    exact = [name for name in TOOLS if name.lower() in low]
    if exact:
        return [(name, "watchlist", {}) for name in exact[:2]]
    picked: list[tuple[str, str, dict[str, Any]]] = []
    seen: set[str] = set()
    for keywords, tool_name, nav, args in _INTENT_RULES:
        if tool_name in TOOLS and tool_name not in seen and any(k in low for k in keywords):
            picked.append((tool_name, nav, dict(args)))
            seen.add(tool_name)
        if len(picked) >= 2:
            break
    if not picked and "market.pulse" in TOOLS:
        picked.append(("market.pulse", "watchlist", {}))
    return picked


def _summarize_tool_result(tool_name: str, result: Any) -> str:
    if isinstance(result, dict):
        if result.get("error"):
            return f"{tool_name} 返回错误: {result['error']}"
        meta = result.get("meta")
        if isinstance(meta, dict) and meta.get("rows") is not None:
            return f"已查询 {tool_name}，共 {meta['rows']} 条记录。"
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
    lines.append("如需启用自由推理，请在右上角「设置 → AI 配置」中配置 API Key 或本地 Ollama 服务。")
    return "\n".join(lines)


def _format_context_pills_prompt(pills: list[Any]) -> str:
    lines: list[str] = []
    for pill in pills[:_MAX_CONTEXT_PILLS]:
        if not isinstance(pill, dict):
            continue
        kind = str(pill.get("kind") or pill.get("type") or "entity").strip()[:32]
        label = str(pill.get("label") or "").strip()[:80]
        raw_data = pill.get("data") if pill.get("data") is not None else {}
        data_json = json.dumps(raw_data, ensure_ascii=False, default=str)[:360]
        lines.append(f"- [{kind}] {label}: {data_json}")
    if not lines:
        return ""
    return "\n\n## 用户附加的实体上下文（@引用）\n" + "\n".join(lines) + "\n请优先围绕上述实体调用工具查证并回答。"


def _args_summary(args: dict[str, Any]) -> str:
    if not args:
        return ""
    try:
        text = json.dumps(args, ensure_ascii=False, default=str)
    except Exception:
        text = str(args)
    return text if len(text) <= 120 else (text[:117] + "…")


def _register_cancel(request_id: str) -> threading.Event:
    ev = threading.Event()
    with _CANCEL_LOCK:
        _ACTIVE_CANCELS[request_id] = ev
    return ev


def _unregister_cancel(request_id: str) -> None:
    with _CANCEL_LOCK:
        _ACTIVE_CANCELS.pop(request_id, None)


def _execute_single_tool(name: str, args: dict[str, Any]) -> tuple[str, dict[str, Any], int, bool, str, dict[str, Any]]:
    t0 = time.monotonic()
    try:
        res = dict(call(name, args))
    except Exception as exc:
        log.warning("调用 AI 工具失败 tool=%s", name, exc_info=True)
        res = {"ok": False, "data": None, "error": str(exc), "meta": {"tool": name}}
    elapsed_ms = int((time.monotonic() - t0) * 1000)
    ok_flag = bool(res.get("ok"))
    summary = _summarize_tool_result(name, res)
    return name, args, elapsed_ms, ok_flag, summary, res


def _run_chat_stream_round(
    client: AiClient,
    messages: list[dict[str, Any]],
    *,
    tools: list[dict[str, Any]] | None,
    cancel_event: threading.Event,
) -> Iterator[dict[str, Any]]:
    """在子线程运行一次 `client.chat_stream`，边读边产出 delta 事件，最后产出 `_round_done` 事件。"""
    ev_queue: queue.Queue[dict[str, Any] | None] = queue.Queue()
    result_box: dict[str, Any] = {"resp": None, "error": None}

    def on_delta(channel: str, chunk: str) -> None:
        if not chunk:
            return
        if channel == "reasoning":
            ev_queue.put({"type": "delta", "reasoning": chunk, "content": ""})
        else:
            ev_queue.put({"type": "delta", "content": chunk})

    def _worker() -> None:
        try:
            kwargs: dict[str, Any] = {"on_delta": on_delta, "cancel_event": cancel_event}
            if tools is not None:
                kwargs["tools"] = tools
            result_box["resp"] = client.chat_stream(messages, **kwargs)
        except Exception as err:
            result_box["error"] = err
        finally:
            try:
                get_db().close_thread_connections()
            except Exception:
                log.debug("AI 流式线程回收 DB 连接失败", exc_info=True)
            ev_queue.put(None)

    worker = threading.Thread(target=_worker, daemon=True, name="ai-chat-stream-round")
    worker.start()
    while True:
        ev = ev_queue.get()
        if ev is None:
            break
        yield ev
    worker.join(timeout=5.0)
    yield {"_round_done": True, "resp": result_box["resp"], "error": result_box["error"]}


@router.get("/config")
def get_ai_config() -> dict[str, Any]:
    """返回当前 AI 配置（API Key 脱敏）与可用供应商预设。"""
    cfg = load_ai_config()
    presets = []
    try:
        for p in ai_providers.AI_PROVIDERS:
            caps = ai_providers.infer_model_capabilities(p.id, p.default_model, protocol=p.protocol)
            presets.append(
                {
                    "id": p.id,
                    "name": p.name,
                    "base_url": p.base_url,
                    "default_model": p.default_model,
                    "fast_model": p.default_fast_model,
                    "protocol": p.protocol,
                    "supports_image": caps.supports_vision,
                    "context_window": caps.context_window,
                    "requires_key": p.requires_key,
                    "supports_model_list": p.supports_model_list,
                    "key_url": p.key_url,
                    "custom": p.custom,
                }
            )
    except Exception:
        log.warning("构建 AI 供应商预设列表失败", exc_info=True)
        presets = []
    return {
        "configured": is_configured(),
        "provider": cfg.provider,
        "protocol": cfg.protocol,
        "effective_protocol": cfg.effective_protocol,
        "base_url": cfg.base_url,
        "model": cfg.model,
        "fast_model": cfg.fast_model,
        "models": list(cfg.models),
        "api_key_masked": mask_key(cfg.api_key) if cfg.api_key else "",
        "has_api_key": bool(cfg.api_key),
        "max_tokens": cfg.max_tokens,
        "temperature": cfg.temperature,
        "price_in": cfg.price_in,
        "price_out": cfg.price_out,
        "context_window": cfg.context_window,
        "effective_context_window": cfg.effective_context_window,
        "model_context_windows": dict(cfg.model_context_windows),
        "supports_image": cfg.supports_image,
        "allow_lan": getattr(cfg, "allow_lan", False),
        "providers": presets,
    }


@router.patch("/config")
def update_ai_config(payload: dict[str, Any]) -> dict[str, Any]:
    """更新并持久化 AI 模型配置（空 api_key 表示保留已有密钥）。"""
    cur = load_ai_config()
    next_cfg = _build_config_from_payload(cur, payload)
    save_ai_config(next_cfg)
    return {
        "ok": True,
        "configured": is_configured(),
        "model": next_cfg.model,
        "fast_model": next_cfg.fast_model,
        "protocol": next_cfg.protocol,
    }


@router.get("/detect-local")
def detect_local_ai() -> dict[str, Any]:
    """探测本机运行的 Ollama / LM Studio / vLLM 等本地推理服务。"""
    try:
        found = detect_local_providers()
        return {"items": found}
    except Exception as exc:
        log.warning("探测本地 AI 服务失败", exc_info=True)
        return {"items": [], "error": str(exc)}


@router.post("/test")
def test_ai_connection(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """真发一次轻量对话请求测试当前或传入 AI 配置的连通性。"""
    cur = load_ai_config()
    cfg = _build_config_from_payload(cur, payload or {})
    try:
        client = AiClient(cfg)
        ok, message = client.test_connection()
        return {"ok": bool(ok), "message": str(message)}
    except Exception as exc:
        log.warning("测试 AI 连通性异常", exc_info=True)
        return {"ok": False, "message": f"连接失败：{exc}"}


@router.post("/models")
def fetch_ai_models(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """拉取服务商可用模型列表与上下文窗口元数据，并持久化到 AI 配置。"""
    cur = load_ai_config()
    cfg = _build_config_from_payload(cur, payload or {})
    try:
        client = AiClient(cfg)
        models, ctx_map = client.list_models_with_meta()
    except AiClientError as exc:
        return {"ok": False, "models": [], "context_windows": {}, "message": str(exc)}
    except Exception as exc:
        log.warning("采集 AI 模型列表异常", exc_info=True)
        return {"ok": False, "models": [], "context_windows": {}, "message": f"拉取模型失败：{exc}"}

    merged_ctx = dict(cur.model_context_windows)
    merged_ctx.update(ctx_map)
    persisted = AiConfig(
        base_url=cur.base_url,
        model=cur.model,
        api_key=cur.api_key,
        max_tokens=cur.max_tokens,
        temperature=cur.temperature,
        price_in=cur.price_in,
        price_out=cur.price_out,
        timeout=cur.timeout,
        provider=cur.provider,
        models=list(models),
        supports_image=cur.supports_image,
        context_window=cur.context_window,
        allow_lan=cur.allow_lan,
        fast_model=cur.fast_model,
        protocol=cur.protocol,
        model_context_windows=merged_ctx,
    )
    save_ai_config(persisted)
    return {
        "ok": True,
        "models": models,
        "context_windows": ctx_map,
        "message": f"已采集 {len(models)} 个可用模型",
    }


@router.get("/usage")
def get_ai_usage(session_id: str | None = None) -> dict[str, Any]:
    """返回当日 token/费用统计以及指定（或当前活跃）会话上下文占用率。"""
    cfg = load_ai_config()
    usage = ai_chat_store.usage_today()
    text = ai_chat_store.usage_text()
    target_sid = (session_id or "").strip()
    if target_sid:
        messages = _read_session_messages_readonly(target_sid)
    else:
        messages = ai_chat_store.load_messages()
    ctx_tokens = sum(_estimate_message_tokens(m) for m in messages)
    ctx_window = max(1, int(cfg.effective_context_window))
    ratio = round(ctx_tokens / ctx_window, 4)
    return {
        "usage_today": usage,
        "usage_text": text,
        "context_tokens": ctx_tokens,
        "context_window": ctx_window,
        "usage_ratio": ratio,
        "context_usage_ratio": ratio,
        "suggest_new_session": ratio >= 0.8,
    }


@router.get("/prompt-preview")
def get_prompt_preview(page: str = "") -> dict[str, Any]:
    """返回当前系统提示词预览与已注册工具摘要列表。"""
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


@router.post("/sessions/{session_id}/compact")
def compact_chat_session(session_id: str) -> dict[str, Any]:
    """对指定会话执行提取式零费历史压缩并写回会话。"""
    messages = ai_chat_store.switch_session(session_id)
    before_tokens = sum(_estimate_message_tokens(m) for m in messages)
    if len(messages) <= _COMPACT_KEEP_RECENT:
        return {
            "ok": True,
            "before_tokens": before_tokens,
            "after_tokens": before_tokens,
            "summary": "",
            "messages": messages,
        }
    older = messages[:-_COMPACT_KEEP_RECENT]
    recent = messages[-_COMPACT_KEEP_RECENT:]
    summary = _extractive_compact_summary(older, max_chars=_COMPACT_SUMMARY_MAX_CHARS)
    new_messages: list[dict[str, Any]] = []
    if summary:
        summary_text = f"【早期对话摘要（已压缩 {len(older)} 条消息）】\n{summary}"
        new_messages.append(
            {
                "role": "assistant",
                "text": summary_text,
                "content": summary_text,
                "meta": "已压缩",
            }
        )
    new_messages.extend(recent)
    ai_chat_store.truncate_from(0)
    for msg in new_messages:
        ai_chat_store.append_message(msg)
    persisted = ai_chat_store.load_messages()
    after_tokens = sum(_estimate_message_tokens(m) for m in persisted)
    return {
        "ok": True,
        "before_tokens": before_tokens,
        "after_tokens": after_tokens,
        "summary": summary,
        "messages": persisted,
    }


@router.get("/sessions/{session_id}/export")
def export_chat_session(session_id: str) -> dict[str, Any]:
    """将指定会话导出为 Markdown 文本与建议文件名。"""
    markdown = ai_chat_store.export_session_markdown(session_id)
    safe_sid = "".join(ch for ch in session_id if ch.isalnum() or ch in ("-", "_")) or "session"
    return {
        "ok": True,
        "markdown": markdown,
        "filename": f"ai-session-{safe_sid}.md",
    }


@router.post("/sessions/{session_id}/clear")
def clear_chat_session(session_id: str) -> dict[str, Any]:
    """清空指定会话的消息历史。"""
    ai_chat_store.switch_session(session_id)
    ai_chat_store.clear()
    return {"ok": True, "session_id": ai_chat_store.active_session_id(), "messages": []}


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


def _push_undo_entry(entry: dict[str, Any]) -> str:
    token = uuid.uuid4().hex[:12]
    record = {"undo_token": token, **entry}
    with _PROPOSAL_LOCK:
        _UNDO_STACK.append(record)
        if len(_UNDO_STACK) > _UNDO_MAX_ITEMS:
            del _UNDO_STACK[:-_UNDO_MAX_ITEMS]
        _LAST_APPLIED_ACTION.clear()
        _LAST_APPLIED_ACTION.update(record)
    return token


def _apply_proposal_core(
    proposal: dict[str, Any],
    int_indices: list[int],
    raw_overrides: Any = None,
) -> dict[str, Any]:
    """执行单条提案落盘，返回 `{ok, kind, ids, note, target_nav, undo_record}`（不操作撤销栈与幂等表）。"""
    from services.ai.ai_proposals import plan_rows, watchlist_rows
    from services.industry import plan_service
    from services.market import watchlist_manager
    from services.market.trade_cart_service import TradeCartService

    kind = str(proposal.get("kind") or "")
    items = proposal.get("items") or []

    if kind == "watchlist":
        rows = watchlist_rows(proposal, int_indices)
        if not rows:
            return {"ok": False, "note": "没有选中任何条目", "kind": kind, "error_code": "no_selection"}
        inserted_ids: list[int] = []
        for row in rows:
            wid = watchlist_manager.add_to_watchlist(
                type_id=int(row["type_id"]),
                region_id=int(row["region_id"]),
                note=str(row.get("note") or ""),
                buy_threshold=row.get("buy_threshold"),
                sell_threshold=row.get("sell_threshold"),
            )
            if wid:
                inserted_ids.append(int(wid))
        if inserted_ids:
            get_event_bus().publish(EVENT_WATCHLIST_CHANGED, {"source": "ai_proposal", "count": len(inserted_ids)})
        return {
            "ok": True,
            "kind": "watchlist",
            "ids": inserted_ids,
            "note": f"已加入 {len(inserted_ids)} 项到市场关注",
            "target_nav": "watchlist",
            "undo_record": {"kind": "watchlist", "ids": list(inserted_ids)},
        }

    if kind == "watchlist_update":
        updated_ids: list[int] = []
        snapshots: list[dict[str, Any]] = []
        with get_db().connect("user") as conn:
            for idx in int_indices:
                if not 0 <= idx < len(items) or not isinstance(items[idx], dict):
                    continue
                it = items[idx]
                wid = int(it.get("id") or 0)
                if wid <= 0 and it.get("type_id"):
                    r = conn.execute(
                        "SELECT id FROM watchlist_items WHERE type_id = ? LIMIT 1",
                        (int(it["type_id"]),),
                    ).fetchone()
                    if r:
                        wid = int(r[0])
                if wid <= 0:
                    continue
                prev = conn.execute(
                    "SELECT note, price_threshold_buy, price_threshold_sell FROM watchlist_items WHERE id = ?",
                    (wid,),
                ).fetchone()
                if prev is None:
                    continue
                snapshots.append(
                    {
                        "id": wid,
                        "note": prev[0],
                        "buy_threshold": prev[1],
                        "sell_threshold": prev[2],
                    }
                )
                watchlist_manager.update_watchlist_item(
                    wid,
                    note=it.get("note"),
                    buy_threshold=it.get("buy_threshold"),
                    sell_threshold=it.get("sell_threshold"),
                )
                updated_ids.append(wid)
        if not updated_ids:
            return {"ok": False, "note": "没有匹配到可更新的关注条目", "kind": kind, "error_code": "no_selection"}
        get_event_bus().publish(EVENT_WATCHLIST_CHANGED, {"source": "ai_proposal_update", "count": len(updated_ids)})
        return {
            "ok": True,
            "kind": "watchlist_update",
            "ids": updated_ids,
            "note": f"已更新 {len(updated_ids)} 项市场关注",
            "target_nav": "watchlist",
            "undo_record": {"kind": "watchlist_update", "ids": updated_ids, "snapshots": snapshots},
        }

    if kind == "plan_update":
        updated_ids = []
        snapshots = []
        with get_db().connect("user") as conn:
            for idx in int_indices:
                if not 0 <= idx < len(items) or not isinstance(items[idx], dict):
                    continue
                it = items[idx]
                plan_id = int(it.get("plan_id") or 0)
                raw_changes = it.get("changes") if isinstance(it.get("changes"), dict) else {}
                changes = {k: v for k, v in raw_changes.items() if k in _PLAN_UPDATE_ALLOWED_FIELDS}
                if plan_id <= 0 or not changes:
                    continue
                cols = list(changes.keys())
                sel_sql = ", ".join(cols)
                prev = conn.execute(f"SELECT {sel_sql} FROM production_plans WHERE id = ?", (plan_id,)).fetchone()
                if prev is None:
                    continue
                snapshots.append({"plan_id": plan_id, "fields": dict(zip(cols, prev, strict=False))})
                set_sql = ", ".join(f"{c} = ?" for c in cols)
                conn.execute(f"UPDATE production_plans SET {set_sql} WHERE id = ?", [*changes.values(), plan_id])
                updated_ids.append(plan_id)
        if not updated_ids:
            return {"ok": False, "note": "没有匹配到可更新的生产计划", "kind": kind, "error_code": "no_selection"}
        get_event_bus().publish(EVENT_PLANS_CHANGED, {"source": "ai_proposal_update", "count": len(updated_ids)})
        return {
            "ok": True,
            "kind": "plan_update",
            "ids": updated_ids,
            "note": f"已更新 {len(updated_ids)} 条生产计划",
            "target_nav": "industry",
            "undo_record": {"kind": "plan_update", "ids": updated_ids, "snapshots": snapshots},
        }

    if kind == "trade_cart_apply":
        cart = TradeCartService()
        cart.load()
        prev_items = json.loads(json.dumps(cart._items, ensure_ascii=False))
        added_ids: list[int] = []
        for idx in int_indices:
            if not 0 <= idx < len(items) or not isinstance(items[idx], dict):
                continue
            it = items[idx]
            tid = int(it.get("type_id") or it.get("id") or 0)
            qty = max(1, int(it.get("qty") or it.get("runs") or 1))
            row = {
                "id": tid,
                "z": str(it.get("zh") or it.get("name") or ""),
                "e": str(it.get("en") or ""),
                "from_hub": str(it.get("from_hub") or "Jita"),
                "to_hub": str(it.get("to_hub") or "Amarr"),
                "from_mode": str(it.get("from_mode") or "sell"),
                "to_mode": str(it.get("to_mode") or "buy"),
                "pa": float(it.get("price_a") or it.get("pa") or 0.0),
                "pb": float(it.get("price_b") or it.get("pb") or 0.0),
                "spread": float(it.get("spread") or 0.0),
                "v": float(it.get("volume") or it.get("v") or 0.0),
            }
            ok_add, _msg = cart.add(row)
            if ok_add:
                if qty > 1 and cart._items:
                    cart._items[-1]["qty"] = qty
                    cart.rebuild()
                    cart.save()
                added_ids.append(tid)
        if not added_ids:
            return {"ok": False, "note": "没有可加入购物车的搬砖条目", "kind": kind, "error_code": "no_selection"}
        return {
            "ok": True,
            "kind": "trade_cart_apply",
            "ids": added_ids,
            "note": f"已加入 {len(added_ids)} 项搬砖物品到购物车",
            "target_nav": "trade",
            "undo_record": {"kind": "trade_cart_apply", "ids": added_ids, "prev_items": prev_items},
        }

    if kind == "composite":
        sub_undo: list[dict[str, Any]] = []
        all_ids: list[int] = []
        notes: list[str] = []
        target_nav = "industry"
        for idx in int_indices:
            if not 0 <= idx < len(items) or not isinstance(items[idx], dict):
                continue
            sub_prop = items[idx].get("proposal")
            if not isinstance(sub_prop, dict):
                continue
            sub_indices = list(range(len(sub_prop.get("items") or [])))
            sub_res = _apply_proposal_core(sub_prop, sub_indices)
            if sub_res.get("ok"):
                all_ids.extend(int(i) for i in (sub_res.get("ids") or []))
                notes.append(str(sub_res.get("note") or ""))
                if sub_res.get("undo_record"):
                    sub_undo.append(sub_res["undo_record"])
                target_nav = str(sub_res.get("target_nav") or target_nav)
        if not sub_undo:
            return {"ok": False, "note": "组合提案中没有可执行的子项", "kind": kind, "error_code": "no_selection"}
        return {
            "ok": True,
            "kind": "composite",
            "ids": all_ids,
            "note": "；".join(n for n in notes if n) or f"已执行 {len(sub_undo)} 个子提案",
            "target_nav": target_nav,
            "undo_record": {"kind": "composite", "ids": all_ids, "children": sub_undo},
        }

    # kind in ("build", "plan_create_custom")
    parsed_overrides: dict[int, dict[str, Any]] = {}
    if isinstance(raw_overrides, dict):
        for k, v in raw_overrides.items():
            try:
                if isinstance(v, dict):
                    parsed_overrides[int(k)] = v
            except (TypeError, ValueError):
                continue

    if kind == "plan_create_custom":
        hangar_id = int(proposal.get("hangar_id") or 0)
        rows = []
        for idx in int_indices:
            if not 0 <= idx < len(items) or not isinstance(items[idx], dict):
                continue
            it = items[idx]
            ov = parsed_overrides.get(idx) or {}
            tid = int(it.get("type_id") or 0)
            if tid <= 0:
                continue
            rows.append(
                {
                    "type_id": tid,
                    "product_name": str(it.get("name") or str(tid)),
                    "data": {
                        "runs": max(1, int(ov.get("runs") or it.get("runs") or 1)),
                        "parallels": max(1, min(50, int(ov.get("parallels") or it.get("parallels") or 1))),
                        "me": max(0, min(10, int(it.get("me") or 0))),
                        "te": max(0, min(20, int(it.get("te") or 0))),
                    },
                    "mat_hub": str(it.get("mat_hub") or "Jita"),
                    "sell_hub": str(it.get("sell_hub") or "Jita"),
                    "mat_hangar_id": it.get("mat_hangar_id") or hangar_id or None,
                    "deposit_hangar_id": it.get("deposit_hangar_id") or hangar_id or None,
                }
            )
    else:
        rows = plan_rows(proposal, int_indices, overrides=parsed_overrides)

    if not rows:
        return {"ok": False, "note": "没有选中任何条目", "kind": kind, "error_code": "no_selection"}
    ids = [int(i) for i in plan_service.insert_plans_batch(rows, auto_bind=True)]
    if ids:
        get_event_bus().publish(EVENT_PLANS_CHANGED, {"source": "ai_proposal", "count": len(ids)})
    note = f"已新增 {len(ids)} 条计划：" + " ".join(f"#{i}" for i in ids)
    return {
        "ok": True,
        "kind": kind,
        "ids": ids,
        "note": note,
        "target_nav": "industry",
        "undo_record": {"kind": "build", "ids": list(ids)},
    }


def _rollback_undo_record(record: dict[str, Any]) -> int:
    from services.market import watchlist_manager
    from services.market.trade_cart_service import TradeCartService

    kind = str(record.get("kind") or "")
    if kind in ("build", "plan_create_custom"):
        ids = [int(i) for i in (record.get("ids") or [])]
        removed = int(get_container().plan_repo.delete_many(ids)) if ids else 0
        get_event_bus().publish(EVENT_PLANS_CHANGED, {"source": "ai_proposal_undo", "count": removed})
        return removed
    if kind == "watchlist":
        ids = [int(i) for i in (record.get("ids") or [])]
        removed = sum(1 for wid in ids if watchlist_manager.remove_from_watchlist(wid))
        get_event_bus().publish(EVENT_WATCHLIST_CHANGED, {"source": "ai_proposal_undo", "count": removed})
        return removed
    if kind == "watchlist_update":
        restored = 0
        for snap in record.get("snapshots") or []:
            wid = int(snap.get("id") or 0)
            if wid <= 0:
                continue
            watchlist_manager.update_thresholds(wid, snap.get("buy_threshold"), snap.get("sell_threshold"))
            if snap.get("note") is not None:
                watchlist_manager.update_watchlist_item(wid, note=str(snap["note"]))
            restored += 1
        get_event_bus().publish(EVENT_WATCHLIST_CHANGED, {"source": "ai_proposal_undo", "count": restored})
        return restored
    if kind == "plan_update":
        restored = 0
        with get_db().connect("user") as conn:
            for snap in record.get("snapshots") or []:
                plan_id = int(snap.get("plan_id") or 0)
                fields = snap.get("fields") or {}
                if plan_id <= 0 or not isinstance(fields, dict) or not fields:
                    continue
                cols = [c for c in fields if c in _PLAN_UPDATE_ALLOWED_FIELDS]
                if not cols:
                    continue
                set_sql = ", ".join(f"{c} = ?" for c in cols)
                conn.execute(
                    f"UPDATE production_plans SET {set_sql} WHERE id = ?", [*[fields[c] for c in cols], plan_id]
                )
                restored += 1
        get_event_bus().publish(EVENT_PLANS_CHANGED, {"source": "ai_proposal_undo", "count": restored})
        return restored
    if kind == "trade_cart_apply":
        cart = TradeCartService()
        cart.load()
        prev_items = record.get("prev_items")
        if isinstance(prev_items, list):
            cart._items = prev_items
            cart.rebuild()
            cart.save()
        return len(record.get("ids") or [])
    if kind == "composite":
        total = 0
        for child in reversed(list(record.get("children") or [])):
            total += _rollback_undo_record(child)
        return total
    return 0


@router.post("/proposals/apply")
def apply_ai_proposal(payload: dict[str, Any]) -> dict[str, Any]:
    """将提案卡片中选中的条目落库，压入撤销栈（最多 30 条）并记录幂等 ID。"""
    proposal = payload.get("proposal")
    if not isinstance(proposal, dict) or not proposal.get("items"):
        return {"ok": False, "note": "没有可应用的提案", "error_code": "empty_proposal"}

    kind = str(proposal.get("kind") or "")
    if kind not in _APPLIABLE_PROPOSAL_KINDS:
        return {"ok": False, "note": "该提案仅支持复制，不能直接落库", "kind": kind, "error_code": "unsupported_kind"}

    pid = str(proposal.get("proposal_id") or "").strip()
    if pid and ai_chat_store.is_proposal_applied(pid):
        return {
            "ok": False,
            "note": "该提案已应用，勿重复提交",
            "kind": kind,
            "pid": pid,
            "error_code": "already_applied",
        }

    raw_indices = payload.get("indices")
    if isinstance(raw_indices, list):
        int_indices = [int(i) for i in raw_indices if isinstance(i, (int, str)) and str(i).isdigit()]
    else:
        int_indices = list(range(len(proposal.get("items") or [])))

    try:
        res = _apply_proposal_core(proposal, int_indices, raw_overrides=payload.get("overrides"))
    except Exception as exc:
        log.exception("应用 AI 提案失败 kind=%s", kind)
        return {
            "ok": False,
            "note": f"写入失败（{type(exc).__name__}）",
            "kind": kind,
            "pid": pid,
            "error_code": type(exc).__name__,
        }

    if not res.get("ok"):
        return {**res, "pid": pid}

    if pid:
        ai_chat_store.mark_proposal_applied(pid)
    undo_record = dict(res.pop("undo_record", None) or {"kind": kind, "ids": list(res.get("ids") or [])})
    undo_record["pid"] = pid
    undo_token = _push_undo_entry(undo_record)
    return {
        "ok": True,
        "kind": res["kind"],
        "ids": res["ids"],
        "pid": pid,
        "note": res["note"],
        "can_undo": True,
        "undo_token": undo_token,
        "target_nav": res.get("target_nav") or "industry",
    }


@router.post("/proposals/undo")
def undo_ai_proposal(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """按 undo_token（省略则撤销最近一条）精确回滚已应用的 AI 提案并解除幂等标记。"""
    req_token = str((payload or {}).get("undo_token") or "").strip()
    action: dict[str, Any] | None = None
    with _PROPOSAL_LOCK:
        if req_token:
            for i in range(len(_UNDO_STACK) - 1, -1, -1):
                if _UNDO_STACK[i].get("undo_token") == req_token:
                    action = _UNDO_STACK.pop(i)
                    break
        elif _UNDO_STACK:
            action = _UNDO_STACK.pop()
        if action is None and not req_token and _LAST_APPLIED_ACTION:
            action = dict(_LAST_APPLIED_ACTION)
            _LAST_APPLIED_ACTION.clear()

    if not action:
        return {
            "ok": False,
            "note": "没有可撤销的提案操作",
            "message": "没有可撤销的提案操作",
            "error_code": "nothing_to_undo",
        }

    kind = str(action.get("kind") or "")
    pid = str(action.get("pid") or "")
    ids = [int(i) for i in (action.get("ids") or [])]
    token = str(action.get("undo_token") or req_token)
    try:
        removed = _rollback_undo_record(action)
    except Exception as exc:
        log.exception("撤销 AI 提案失败 kind=%s", kind)
        return {
            "ok": False,
            "note": f"撤销失败（{type(exc).__name__}）",
            "message": f"撤销失败（{type(exc).__name__}）",
            "kind": kind,
            "pid": pid,
            "error_code": type(exc).__name__,
        }

    if pid:
        ai_chat_store.unmark_proposal_applied(pid)
    with _PROPOSAL_LOCK:
        if _UNDO_STACK:
            _LAST_APPLIED_ACTION.clear()
            _LAST_APPLIED_ACTION.update(_UNDO_STACK[-1])
        else:
            _LAST_APPLIED_ACTION.clear()
    msg = f"已撤销刚刚写入的 {removed} 条记录"
    return {
        "ok": True,
        "kind": kind,
        "ids": ids,
        "removed": removed,
        "pid": pid,
        "undo_token": token,
        "note": msg,
        "message": msg,
    }


@router.post("/proposals/multibuy")
def proposal_multibuy(payload: dict[str, Any]) -> dict[str, Any]:
    """将采购提案条目格式化为 EVE Multibuy 剪贴板文本。"""
    from services.ai.ai_proposals import format_purchase_multibuy

    source = payload.get("proposal") or payload.get("items") or payload
    text = format_purchase_multibuy(source)
    return {"ok": True, "text": text}


@router.post("/chat/cancel")
def cancel_chat_stream(payload: dict[str, Any]) -> dict[str, Any]:
    """中止指定 request_id 对应的流式对话任务。"""
    request_id = str(payload.get("request_id") or "").strip()
    if not request_id:
        raise HTTPException(status_code=400, detail="request_id 不能为空")
    with _CANCEL_LOCK:
        ev = _ACTIVE_CANCELS.get(request_id)
    if ev is None:
        return {"ok": True, "found": False, "request_id": request_id}
    ev.set()
    return {"ok": True, "found": True, "request_id": request_id}


@router.post("/chat")
@router.post("/chat/stream")
def chat_stream(payload: dict[str, Any]) -> StreamingResponse:
    """流式 SSE 对话：在线模式支持 Function Calling 多轮工具循环与服务端取消；离线自动回退只读工具。"""
    req_session_id = str(payload.get("session_id") or "").strip()
    regenerate = bool(payload.get("regenerate"))
    request_id = str(payload.get("request_id") or "").strip() or uuid.uuid4().hex[:12]
    raw_context = payload.get("context")
    context: dict[str, Any] = raw_context if isinstance(raw_context, dict) else {}
    page = str(context.get("page") or "watchlist")
    raw_pills = payload.get("context_pills")
    context_pills = raw_pills[:_MAX_CONTEXT_PILLS] if isinstance(raw_pills, list) else []

    raw_image = payload.get("image_data_url")
    has_image = isinstance(raw_image, str) and bool(raw_image.strip())
    image_data_url = raw_image.strip() if has_image and isinstance(raw_image, str) else ""

    online = is_configured()
    cfg = load_ai_config() if online else None
    if has_image:
        _validate_image_data_url(image_data_url, cfg)

    if req_session_id:
        ai_chat_store.switch_session(req_session_id)
    active_sid = ai_chat_store.active_session_id()

    user_text = str(payload.get("message") or "").strip()
    if regenerate:
        existing_msgs = ai_chat_store.load_messages()
        last_user_idx = -1
        for idx in range(len(existing_msgs) - 1, -1, -1):
            if existing_msgs[idx].get("role") == "user":
                last_user_idx = idx
                break
        if last_user_idx >= 0:
            if not user_text:
                user_text = str(
                    existing_msgs[last_user_idx].get("text") or existing_msgs[last_user_idx].get("content") or ""
                ).strip()
            ai_chat_store.truncate_from(last_user_idx)

    if not user_text:
        raise HTTPException(status_code=400, detail="message 不能为空")

    user_record: dict[str, Any] = {
        "role": "user",
        "text": user_text,
        "content": user_text,
    }
    if has_image:
        user_record["has_image"] = True
    if context_pills:
        user_record["context_pills"] = context_pills
    ai_chat_store.append_message(user_record)

    cancel_event = _register_cancel(request_id)

    def event_gen() -> Iterator[str]:
        accumulated = ""
        accumulated_reasoning = ""
        evidence_items: list[dict[str, Any]] = []
        used_tools: list[str] = []
        tool_steps: list[dict[str, Any]] = []
        proposal_out: dict[str, Any] | None = None
        used_llm = False
        was_cancelled = False
        prompt_tokens = 0
        completion_tokens = 0
        cached_tokens = 0
        reasoning_tokens = 0

        try:
            yield _sse({"type": "session", "event": "session", "session_id": active_sid, "request_id": request_id})

            if online and cfg is not None:
                try:
                    client = AiClient(cfg)
                    ctx_win = cfg.effective_context_window
                    eff_tool_max_chars = _tool_result_max_chars(ctx_win)
                    history = ai_chat_store.load_messages()[-12:]
                    page_label = _PAGE_NAV_LABELS.get(page, page)
                    extra_prompt = f"## 用户当前所在页面\n{page_label}" + _format_context_pills_prompt(context_pills)
                    sys_prompt = build_system_prompt("chat", extra=extra_prompt)
                    llm_messages: list[dict[str, Any]] = [{"role": "system", "content": sys_prompt}]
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

                    schemas = tool_schemas(include_mcp=True)
                    call_counts: dict[tuple[str, str], int] = {}

                    for _round in range(_MAX_TOOL_ROUNDS):
                        if cancel_event.is_set():
                            was_cancelled = True
                            break

                        round_resp: AiResponse | None = None
                        round_err: Exception | None = None
                        for ev in _run_chat_stream_round(
                            client,
                            llm_messages,
                            tools=schemas,
                            cancel_event=cancel_event,
                        ):
                            if ev.get("_round_done"):
                                round_resp = ev.get("resp")
                                round_err = ev.get("error")
                                break
                            if ev.get("content"):
                                accumulated += str(ev["content"])
                            if ev.get("reasoning"):
                                accumulated_reasoning += str(ev["reasoning"])
                            yield _sse(ev)

                        if round_err is not None:
                            if cancel_event.is_set():
                                was_cancelled = True
                                break
                            raise round_err

                        if round_resp is not None:
                            u = getattr(round_resp, "usage", None)
                            if u is not None:
                                prompt_tokens += int(getattr(u, "prompt_tokens", 0) or 0)
                                completion_tokens += int(getattr(u, "completion_tokens", 0) or 0)
                                cached_tokens += int(getattr(u, "cached_tokens", 0) or 0)
                                reasoning_tokens += int(getattr(u, "reasoning_tokens", 0) or 0)

                        if cancel_event.is_set():
                            was_cancelled = True
                            break

                        tool_calls = list(getattr(round_resp, "tool_calls", None) or [])
                        if not tool_calls:
                            if not accumulated and round_resp is not None and round_resp.content:
                                accumulated = round_resp.content
                                for part in _chunk_text(accumulated):
                                    yield _sse({"type": "delta", "content": part})
                            used_llm = True
                            break

                        assistant_msg: dict[str, Any] = {
                            "role": "assistant",
                            "content": (round_resp.content if round_resp is not None else "") or "",
                            "tool_calls": tool_calls,
                        }
                        if round_resp is not None and round_resp.reasoning:
                            assistant_msg["reasoning_content"] = round_resp.reasoning
                        llm_messages.append(assistant_msg)

                        # 规划本轮可并发执行的工具与被熔断/跳过的条目
                        executable: list[tuple[int, str, dict[str, Any], str]] = []
                        skipped_results: dict[int, tuple[str, dict[str, Any], str, dict[str, Any]]] = {}
                        force_converge = False

                        for idx, tc in enumerate(tool_calls):
                            t_name, t_args, t_call_id = _parse_tool_call(tc)
                            if not t_name:
                                skipped_results[idx] = (
                                    "",
                                    t_args,
                                    t_call_id,
                                    {"ok": False, "error": "工具调用缺少名称"},
                                )
                                continue
                            if idx >= _MAX_ROUND_TOOL_CALLS:
                                skipped_results[idx] = (
                                    t_name,
                                    t_args,
                                    t_call_id,
                                    {
                                        "ok": False,
                                        "error": f"单轮工具调用超过上限（{_MAX_ROUND_TOOL_CALLS} 个），已跳过",
                                    },
                                )
                                continue
                            if len(used_tools) + len(executable) >= _MAX_TOTAL_TOOL_CALLS:
                                skipped_results[idx] = (
                                    t_name,
                                    t_args,
                                    t_call_id,
                                    {
                                        "ok": False,
                                        "error": f"单次对话工具调用已达上限（{_MAX_TOTAL_TOOL_CALLS} 个），请直接总结回答",
                                    },
                                )
                                force_converge = True
                                continue
                            canon = json.dumps(t_args, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
                            ckey = (t_name, canon)
                            call_counts[ckey] = call_counts.get(ckey, 0) + 1
                            if call_counts[ckey] >= _MAX_REPEAT_TOOL_CALLS:
                                skipped_results[idx] = (
                                    t_name,
                                    t_args,
                                    t_call_id,
                                    {
                                        "ok": False,
                                        "error": f"工具 {t_name} 相同参数重复调用已熔断，请直接使用已有结果回答",
                                    },
                                )
                                force_converge = True
                                continue
                            used_tools.append(t_name)
                            executable.append((idx, t_name, t_args, t_call_id))

                        executed_map: dict[int, tuple[str, dict[str, Any], int, bool, str, dict[str, Any]]] = {}
                        if executable:
                            for _idx, t_name, t_args, _t_call_id in executable:
                                yield _sse(
                                    {
                                        "event": "tool_step",
                                        "type": "tool_step",
                                        "tool": t_name,
                                        "args": t_args,
                                        "args_summary": _args_summary(t_args),
                                        "status": "running",
                                        "summary": f"正在调用 {t_name}…",
                                    }
                                )
                            max_workers = min(_MAX_ROUND_TOOL_CALLS, len(executable))

                            def _run_tool_with_cleanup(
                                name: str, args: dict[str, Any]
                            ) -> tuple[str, dict[str, Any], int, bool, str, dict[str, Any]]:
                                try:
                                    return _execute_single_tool(name, args)
                                finally:
                                    try:
                                        get_db().close_thread_connections()
                                    except Exception:
                                        log.debug("AI 工具线程回收 DB 连接失败", exc_info=True)

                            with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="ai-tool") as pool:
                                fut_map = {
                                    pool.submit(_run_tool_with_cleanup, t_name, t_args): (
                                        idx,
                                        t_name,
                                        t_args,
                                        t_call_id,
                                    )
                                    for idx, t_name, t_args, t_call_id in executable
                                }
                                for fut in as_completed(fut_map):
                                    idx, _tn, _ta, _tcid = fut_map[fut]
                                    res_tuple = fut.result()
                                    executed_map[idx] = res_tuple
                                    t_name, t_args, elapsed_ms, ok_flag, summary, raw_res = res_tuple
                                    step_ev = {
                                        "event": "tool_step",
                                        "type": "tool_step",
                                        "tool": t_name,
                                        "args": t_args,
                                        "args_summary": _args_summary(t_args),
                                        "duration_ms": elapsed_ms,
                                        "ok": ok_flag,
                                        "status": "ok" if ok_flag else "error",
                                        "summary": summary,
                                    }
                                    tool_steps.append(step_ev)
                                    yield _sse(step_ev)
                                    if t_name in _PROPOSAL_TOOL_NAMES and isinstance(raw_res, dict):
                                        p_data = raw_res.get("data")
                                        if (
                                            isinstance(p_data, dict)
                                            and p_data.get("kind") in _DISPLAYABLE_PROPOSAL_KINDS
                                        ):
                                            proposal_out = p_data
                                            yield _sse({"event": "proposal", "type": "proposal", "proposal": p_data})

                        for idx in range(len(tool_calls)):
                            if idx in executed_map:
                                _tn, _ta, _ms, _ok, _sum, raw_res = executed_map[idx]
                                _t_name, _t_args, t_call_id = _parse_tool_call(tool_calls[idx])
                                content_str = truncate_tool_result(raw_res, max_chars=eff_tool_max_chars)
                            else:
                                _t_name, _t_args, t_call_id, raw_res = skipped_results[idx]
                                content_str = truncate_tool_result(raw_res, max_chars=eff_tool_max_chars)
                            llm_messages.append(
                                {
                                    "role": "tool",
                                    "tool_call_id": t_call_id,
                                    "content": content_str,
                                }
                            )

                        if force_converge:
                            if cancel_event.is_set():
                                was_cancelled = True
                                break
                            final_resp: AiResponse | None = None
                            final_err: Exception | None = None
                            for ev in _run_chat_stream_round(
                                client,
                                llm_messages,
                                tools=None,
                                cancel_event=cancel_event,
                            ):
                                if ev.get("_round_done"):
                                    final_resp = ev.get("resp")
                                    final_err = ev.get("error")
                                    break
                                if ev.get("content"):
                                    accumulated += str(ev["content"])
                                if ev.get("reasoning"):
                                    accumulated_reasoning += str(ev["reasoning"])
                                yield _sse(ev)
                            if final_err is not None and not cancel_event.is_set():
                                raise final_err
                            if final_resp is not None and getattr(final_resp, "usage", None) is not None:
                                u = final_resp.usage
                                prompt_tokens += int(getattr(u, "prompt_tokens", 0) or 0)
                                completion_tokens += int(getattr(u, "completion_tokens", 0) or 0)
                                cached_tokens += int(getattr(u, "cached_tokens", 0) or 0)
                                reasoning_tokens += int(getattr(u, "reasoning_tokens", 0) or 0)
                            used_llm = not cancel_event.is_set()
                            was_cancelled = cancel_event.is_set()
                            break
                    else:
                        used_llm = True
                        if not accumulated:
                            accumulated = f"（工具调用达到 {_MAX_TOOL_ROUNDS} 轮上限，已收敛。）"
                            yield _sse({"type": "delta", "content": accumulated})

                    if prompt_tokens + completion_tokens > 0:
                        cost = AiUsage(
                            prompt_tokens=prompt_tokens,
                            completion_tokens=completion_tokens,
                            cached_tokens=cached_tokens,
                            reasoning_tokens=reasoning_tokens,
                        ).cost_cny(cfg.price_in, cfg.price_out)
                        ai_chat_store.record_usage(
                            prompt_tokens=prompt_tokens,
                            completion_tokens=completion_tokens,
                            cost_cny=cost,
                            cached_tokens=cached_tokens,
                            reasoning_tokens=reasoning_tokens,
                        )
                except (AiClientError, OSError, ValueError) as exc:
                    if cancel_event.is_set():
                        was_cancelled = True
                    else:
                        log.warning("LLM 流式调用失败，回退至本地只读工具模式: %s", exc, exc_info=True)
                        yield _sse(
                            {
                                "event": "tool_step",
                                "type": "tool_step",
                                "tool": "llm.chat_stream",
                                "args": {},
                                "duration_ms": 0,
                                "ok": False,
                                "status": "error",
                                "summary": f"在线模型不可用，已切换至本地只读工具模式（{str(exc)[:60]}）",
                            }
                        )

            if not used_llm and not was_cancelled:
                picked = _pick_offline_tools(user_text)
                tool_outputs: list[tuple[str, Any]] = []
                for tool_name, nav, args in picked:
                    if cancel_event.is_set():
                        was_cancelled = True
                        break
                    yield _sse(
                        {
                            "event": "tool_step",
                            "type": "tool_step",
                            "tool": tool_name,
                            "args": args,
                            "args_summary": _args_summary(args),
                            "status": "running",
                            "summary": f"正在调用 {tool_name}…",
                        }
                    )
                    t_name, t_args, elapsed_ms, ok_flag, summary, res = _execute_single_tool(tool_name, args)
                    used_tools.append(t_name)
                    tool_outputs.append((t_name, res))
                    if ok_flag:
                        evidence_items.append(
                            {
                                "label": f"{t_name} → {_PAGE_NAV_LABELS.get(nav, nav)}",
                                "nav": nav,
                                "tool": t_name,
                            }
                        )
                    step_ev = {
                        "event": "tool_step",
                        "type": "tool_step",
                        "tool": t_name,
                        "args": t_args,
                        "args_summary": _args_summary(t_args),
                        "duration_ms": elapsed_ms,
                        "ok": ok_flag,
                        "status": "ok" if ok_flag else "error",
                        "summary": summary,
                    }
                    tool_steps.append(step_ev)
                    yield _sse(step_ev)

                if not was_cancelled:
                    if evidence_items:
                        yield _sse({"type": "evidence", "event": "evidence", "items": evidence_items})
                    accumulated = _format_offline_reply(user_text, page, tool_outputs)
                    for part in _chunk_text(accumulated, 32):
                        if cancel_event.is_set():
                            was_cancelled = True
                            break
                        yield _sse({"type": "delta", "content": part})
                        time.sleep(0.015)

            assistant_record: dict[str, Any] = {
                "role": "assistant",
                "text": accumulated,
                "content": accumulated,
                "reasoning": accumulated_reasoning,
                "evidence": evidence_items,
            }
            if used_tools:
                assistant_record["used_tools"] = used_tools
            if tool_steps:
                assistant_record["tool_steps"] = tool_steps
            if proposal_out is not None:
                assistant_record["proposal"] = proposal_out
            if was_cancelled:
                assistant_record["meta"] = "已中止"
            ai_chat_store.append_message(assistant_record)

            done_mode = "cancelled" if was_cancelled else ("llm" if used_llm else "offline_tools")
            if was_cancelled:
                yield _sse(
                    {
                        "event": "cancelled",
                        "type": "cancelled",
                        "session_id": active_sid,
                        "request_id": request_id,
                    }
                )
            yield _sse(
                {
                    "event": "done",
                    "type": "done",
                    "mode": done_mode,
                    "session_id": active_sid,
                    "request_id": request_id,
                    "proposal": proposal_out,
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "meta": {
                        "mode": done_mode,
                        "used_tools": used_tools,
                        "tool_steps_count": len(tool_steps),
                        "prompt_tokens": prompt_tokens,
                        "completion_tokens": completion_tokens,
                        "cached_tokens": cached_tokens,
                        "reasoning_tokens": reasoning_tokens,
                    },
                }
            )
        finally:
            _unregister_cancel(request_id)

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
