"""AI 配置读写/探测/测试/模型采集、工具与会话管理、SSE 流式对话路由。"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from core.logger import log
from services.ai import ai_chat_store
from services.ai.ai_client import AiClient, AiResponse, AiUsage
from services.ai.ai_settings import (
    is_configured,
    load_ai_config,
)
from services.ai.tools import (
    build_system_prompt,
    tool_schemas,
    truncate_tool_result,
)

from ._common import (
    _APPLIABLE_PROPOSAL_KINDS,
    _AUTO_EXECUTE_MAX_ITEMS,
    _BASE_PROMPT_OVERHEAD_TOKENS,
    _COMPACT_KEEP_RECENT,
    _DISPLAYABLE_PROPOSAL_KINDS,
    _HIGH_RISK_PROPOSAL_KINDS,
    _MAX_CONTEXT_PILLS,
    _MAX_REPEAT_TOOL_CALLS,
    _MAX_ROUND_TOOL_CALLS,
    _MAX_TOOL_ROUNDS,
    _MAX_TOTAL_TOOL_CALLS,
    _PAGE_NAV_LABELS,
    _PROPOSAL_TOOL_NAMES,
    _UI_ACTION_TOOL_NAMES,
    _args_summary,
    _chunk_text,
    _estimate_message_tokens,
    _execute_single_tool,
    _format_context_pills_prompt,
    _format_offline_reply,
    _parse_tool_call,
    _pick_offline_tools,
    _register_cancel,
    _run_chat_stream_round,
    _sse,
    _tool_result_max_chars,
    _trim_history_to_window,
    _unregister_cancel,
    _validate_image_data_url,
)
from .proposals import _execute_and_record_proposal

router = APIRouter()


from .chat_sessions import (  # noqa: E402
    _compact_session_messages,
    cancel_chat_stream,
    clear_chat_session,
    compact_chat_session,
    create_chat_session,
    delete_chat_session,
    export_chat_session,
    get_session_messages,
    list_chat_sessions,
    update_chat_session,
)
from .chat_sessions import (  # noqa: E402
    router as _sessions_router,
)

router.include_router(_sessions_router)

__all__ = [
    "router",
    "_compact_session_messages",
    "cancel_chat_stream",
    "chat_stream",
    "clear_chat_session",
    "compact_chat_session",
    "create_chat_session",
    "delete_chat_session",
    "export_chat_session",
    "get_session_messages",
    "list_chat_sessions",
    "update_chat_session",
]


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
        known_ids = {str(s.get("id") or "") for s in ai_chat_store.list_sessions()}
        target_session_id = req_session_id if req_session_id in known_ids else ai_chat_store.active_session_id()
    else:
        target_session_id = ai_chat_store.active_session_id()

    user_text = str(payload.get("message") or "").strip()
    regen_truncate_idx = -1
    if regenerate:
        existing_msgs = ai_chat_store.load_messages(target_session_id)
        for idx in range(len(existing_msgs) - 1, -1, -1):
            if existing_msgs[idx].get("role") == "user":
                regen_truncate_idx = idx
                break
        if regen_truncate_idx >= 0 and not user_text:
            user_text = str(
                existing_msgs[regen_truncate_idx].get("text") or existing_msgs[regen_truncate_idx].get("content") or ""
            ).strip()

    if not user_text:
        if has_image:
            user_text = "请分析这张图片"
        else:
            raise HTTPException(status_code=400, detail="message 不能为空")

    if regenerate and regen_truncate_idx >= 0:
        ai_chat_store.truncate_from(regen_truncate_idx, session_id=target_session_id)

    persisted_exec_mode = str((cfg.execution_mode if cfg is not None else "confirm") or "confirm").strip().lower()
    req_exec_mode = str(payload.get("execution_mode") or persisted_exec_mode).strip().lower()
    if req_exec_mode == "auto" and persisted_exec_mode == "auto":
        execution_mode = "auto"
    else:
        execution_mode = "confirm"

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
        online_failed = False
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
                    ctx_win = max(1, int(cfg.effective_context_window))
                    eff_tool_max_chars = _tool_result_max_chars(ctx_win)
                    full_history = ai_chat_store.load_messages(target_session_id)
                    est_ctx_tokens = _BASE_PROMPT_OVERHEAD_TOKENS + sum(
                        _estimate_message_tokens(m) for m in full_history
                    )
                    if (
                        cfg.auto_compact_enabled
                        and len(full_history) > _COMPACT_KEEP_RECENT
                        and (est_ctx_tokens / ctx_win) >= float(cfg.auto_compact_threshold)
                    ):
                        comp = _compact_session_messages(target_session_id, mode=cfg.compact_mode, cfg=cfg)
                        full_history = list(comp.get("messages") or full_history)
                        yield _sse(
                            {
                                "type": "context_compacted",
                                "before_tokens": comp["before_tokens"],
                                "after_tokens": comp["after_tokens"],
                                "mode": comp["mode"],
                                "summary": comp["summary"],
                            }
                        )
                    history = _trim_history_to_window(full_history, ctx_win)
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

                    schemas = tool_schemas(include_mcp=True, include_actions=True)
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
                        from .chat_stream_helpers import execute_tools_parallel, plan_tool_calls

                        executable, skipped_results, force_converge = plan_tool_calls(
                            tool_calls,
                            used_tools,
                            call_counts,
                            parse_tool_call_fn=_parse_tool_call,
                            max_round_calls=_MAX_ROUND_TOOL_CALLS,
                            max_total_calls=_MAX_TOTAL_TOOL_CALLS,
                            max_repeat_calls=_MAX_REPEAT_TOOL_CALLS,
                        )
                        executed_map: dict[int, tuple[str, dict[str, Any], int, bool, str, dict[str, Any]]] = {}
                        for sse_line, meta in execute_tools_parallel(
                            executable,
                            execute_single_tool_fn=_execute_single_tool,
                            args_summary_fn=_args_summary,
                            sse_fn=_sse,
                            max_round_calls=_MAX_ROUND_TOOL_CALLS,
                            execution_mode=execution_mode,
                            ui_action_tool_names=_UI_ACTION_TOOL_NAMES,
                            proposal_tool_names=_PROPOSAL_TOOL_NAMES,
                            displayable_kinds=_DISPLAYABLE_PROPOSAL_KINDS,
                            appliable_kinds=_APPLIABLE_PROPOSAL_KINDS,
                            high_risk_kinds=_HIGH_RISK_PROPOSAL_KINDS,
                            auto_execute_max_items=_AUTO_EXECUTE_MAX_ITEMS,
                            execute_and_record_proposal_fn=_execute_and_record_proposal,
                        ):
                            if meta is not None:
                                if meta["_kind"] == "step":
                                    executed_map[meta["idx"]] = meta["res"]
                                    tool_steps.append(meta["step"])
                                elif meta["_kind"] == "proposal":
                                    proposal_out = meta["proposal"]
                            yield sse_line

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

                except Exception as exc:
                    if cancel_event.is_set():
                        was_cancelled = True
                    else:
                        log.warning("LLM 流式调用失败: %s", exc, exc_info=True)
                        retryable = bool(getattr(exc, "retryable", isinstance(exc, (OSError, TimeoutError))))
                        err_code = str(getattr(exc, "code", None) or type(exc).__name__)
                        yield _sse(
                            {
                                "type": "error",
                                "code": err_code,
                                "message": str(exc) or "模型服务调用失败",
                                "retryable": retryable,
                                "hint": "请检查网络、Base URL、API Key 与模型配置后重试",
                            }
                        )
                        online_failed = True
                finally:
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
            else:
                online_failed = False

            if not online and not used_llm and not was_cancelled:
                from .chat_stream_helpers import run_offline_fallback

                for sse_line, meta in run_offline_fallback(
                    user_text,
                    page,
                    cancel_event,
                    pick_offline_tools_fn=_pick_offline_tools,
                    execute_single_tool_fn=_execute_single_tool,
                    args_summary_fn=_args_summary,
                    format_offline_reply_fn=_format_offline_reply,
                    chunk_text_fn=_chunk_text,
                    page_nav_labels=_PAGE_NAV_LABELS,
                    sse_fn=_sse,
                ):
                    if meta is not None:
                        mk = meta["_kind"]
                        if mk == "cancelled":
                            was_cancelled = True
                            break
                        if mk == "offline_step":
                            used_tools.append(meta["tool"])
                            tool_steps.append(meta["step"])
                            if meta["evidence"] is not None:
                                evidence_items.append(meta["evidence"])
                        elif mk == "delta":
                            accumulated += str(meta["content"])
                    if sse_line:
                        yield sse_line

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

            if was_cancelled:
                done_mode = "cancelled"
            elif used_llm:
                done_mode = "llm"
            elif online_failed:
                done_mode = "error"
            else:
                done_mode = "offline_tools"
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
