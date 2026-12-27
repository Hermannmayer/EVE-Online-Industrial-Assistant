"""AI 配置读写/探测/测试/模型采集、工具与会话管理、SSE 流式对话路由。"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from core.logger import log
from services.ai import ai_chat_store
from services.ai.ai_client import AiClient, AiClientError, AiResponse, AiUsage
from services.ai.ai_settings import (
    is_configured,
    load_ai_config,
)
from services.ai.tools import (
    build_system_prompt,
    tool_schemas,
    truncate_tool_result,
)
from services.infra.database_manager import get_db

from ._common import (
    _ACTIVE_CANCELS,
    _CANCEL_LOCK,
    _COMPACT_KEEP_RECENT,
    _COMPACT_SUMMARY_MAX_CHARS,
    _DISPLAYABLE_PROPOSAL_KINDS,
    _MAX_CONTEXT_PILLS,
    _MAX_REPEAT_TOOL_CALLS,
    _MAX_ROUND_TOOL_CALLS,
    _MAX_TOOL_ROUNDS,
    _MAX_TOTAL_TOOL_CALLS,
    _PAGE_NAV_LABELS,
    _PROPOSAL_TOOL_NAMES,
    _args_summary,
    _chunk_text,
    _estimate_message_tokens,
    _execute_single_tool,
    _extractive_compact_summary,
    _format_context_pills_prompt,
    _format_offline_reply,
    _parse_tool_call,
    _pick_offline_tools,
    _register_cancel,
    _run_chat_stream_round,
    _sse,
    _tool_result_max_chars,
    _unregister_cancel,
    _validate_image_data_url,
)

router = APIRouter()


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
    target_session_id = ai_chat_store.active_session_id()

    user_text = str(payload.get("message") or "").strip()
    if regenerate:
        existing_msgs = ai_chat_store.load_messages(target_session_id)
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
            ai_chat_store.truncate_from(last_user_idx, session_id=target_session_id)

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
    ai_chat_store.append_message(user_record, session_id=target_session_id)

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
        stream_finished = False

        try:
            yield _sse(
                {"type": "session", "event": "session", "session_id": target_session_id, "request_id": request_id}
            )

            if online and cfg is not None:
                try:
                    client = AiClient(cfg)
                    ctx_win = cfg.effective_context_window
                    eff_tool_max_chars = _tool_result_max_chars(ctx_win)
                    history = ai_chat_store.load_messages(target_session_id)[-12:]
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
            ai_chat_store.append_message(assistant_record, session_id=target_session_id)

            done_mode = "cancelled" if was_cancelled else ("llm" if used_llm else "offline_tools")
            if was_cancelled:
                yield _sse(
                    {
                        "event": "cancelled",
                        "type": "cancelled",
                        "session_id": target_session_id,
                        "request_id": request_id,
                    }
                )
            stream_finished = True
            yield _sse(
                {
                    "event": "done",
                    "type": "done",
                    "mode": done_mode,
                    "session_id": target_session_id,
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
            if not stream_finished:
                cancel_event.set()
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
