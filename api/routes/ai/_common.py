"""AI 路由共享的常量与无状态辅助函数。"""

from __future__ import annotations

import base64
import binascii
import json
import queue
import threading
import time
from collections.abc import Iterator
from typing import Any

from fastapi import HTTPException

from core.logger import log
from services.ai import ai_chat_store, ai_image
from services.ai.ai_client import AiClient
from services.ai.ai_settings import AiConfig
from services.ai.tools import TOOLS, call
from services.infra.database_manager import get_db
from services.infra.json_store import read_json_strict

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

_MAX_CONTEXT_PILLS = 8

_MAX_TOOL_ROUNDS = 16

_MAX_TOTAL_TOOL_CALLS = 24

_MAX_ROUND_TOOL_CALLS = 8

_MAX_REPEAT_TOOL_CALLS = 2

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
    """在子线程运行一次 `client.chat_stream`，边读边产出 delta 事件，最后产出 `_round_done` 事件。

    等待增量时每 0.2 秒检查一次取消；取消或消费者提前关闭时置位取消事件，
    让客户端关闭上游响应流，而不是无限期等待已阻塞的读线程。
    """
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
    completed = False
    try:
        while True:
            if cancel_event.is_set():
                break
            try:
                ev = ev_queue.get(timeout=0.2)
            except queue.Empty:
                continue
            if ev is None:
                completed = True
                break
            yield ev
    finally:
        if not completed:
            cancel_event.set()
        worker.join(timeout=5.0 if completed else 0.2)
    yield {"_round_done": True, "resp": result_box["resp"], "error": result_box["error"]}
