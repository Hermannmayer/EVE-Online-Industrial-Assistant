"""AI 对话流式工具规划、并发执行与离线回复编排辅助叶模块。"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from core.logger import log
from services.infra.database_manager import get_db


def plan_tool_calls(
    tool_calls: list[Any],
    used_tools: list[str],
    call_counts: dict[tuple[str, str], int],
    *,
    parse_tool_call_fn: Any,
    max_round_calls: int,
    max_total_calls: int,
    max_repeat_calls: int,
) -> tuple[
    list[tuple[int, str, dict[str, Any], str]], dict[int, tuple[str, dict[str, Any], str, dict[str, Any]]], bool
]:
    """规划本轮可并发执行的工具调用与被限流/熔断跳过的条目。"""
    executable: list[tuple[int, str, dict[str, Any], str]] = []
    skipped_results: dict[int, tuple[str, dict[str, Any], str, dict[str, Any]]] = {}
    force_converge = False

    for idx, tc in enumerate(tool_calls):
        t_name, t_args, t_call_id = parse_tool_call_fn(tc)
        if not t_name:
            skipped_results[idx] = ("", t_args, t_call_id, {"ok": False, "error": "工具调用缺少名称"})
            continue
        if idx >= max_round_calls:
            skipped_results[idx] = (
                t_name,
                t_args,
                t_call_id,
                {"ok": False, "error": f"单轮工具调用超过上限（{max_round_calls} 个），已跳过"},
            )
            continue
        if len(used_tools) + len(executable) >= max_total_calls:
            skipped_results[idx] = (
                t_name,
                t_args,
                t_call_id,
                {"ok": False, "error": f"单次对话工具调用已达上限（{max_total_calls} 个），请直接总结回答"},
            )
            force_converge = True
            continue
        canon = json.dumps(t_args, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        ckey = (t_name, canon)
        call_counts[ckey] = call_counts.get(ckey, 0) + 1
        if call_counts[ckey] >= max_repeat_calls:
            skipped_results[idx] = (
                t_name,
                t_args,
                t_call_id,
                {"ok": False, "error": f"工具 {t_name} 相同参数重复调用已熔断，请直接使用已有结果回答"},
            )
            force_converge = True
            continue
        used_tools.append(t_name)
        executable.append((idx, t_name, t_args, t_call_id))

    return executable, skipped_results, force_converge


def execute_tools_parallel(
    executable: list[tuple[int, str, dict[str, Any], str]],
    *,
    execute_single_tool_fn: Any,
    args_summary_fn: Any,
    sse_fn: Any,
    max_round_calls: int,
    execution_mode: str,
    ui_action_tool_names: Any,
    proposal_tool_names: Any,
    displayable_kinds: Any,
    appliable_kinds: Any,
    high_risk_kinds: Any,
    auto_execute_max_items: int,
    execute_and_record_proposal_fn: Any,
) -> Iterator[tuple[str, dict[str, Any] | None]]:
    """并发执行工具并逐条产出 `(sse_line, maybe_event)`；其中 event 用于收集 tool_step / proposal。"""
    if not executable:
        return
    for _idx, t_name, t_args, _t_call_id in executable:
        yield (
            sse_fn(
                {
                    "event": "tool_step",
                    "type": "tool_step",
                    "call_id": _t_call_id,
                    "tool": t_name,
                    "args": t_args,
                    "args_summary": args_summary_fn(t_args),
                    "status": "running",
                    "summary": f"正在调用 {t_name}…",
                }
            ),
            None,
        )

    def _run_with_cleanup(
        name: str, args: dict[str, Any]
    ) -> tuple[str, dict[str, Any], int, bool, str, dict[str, Any]]:
        try:
            res: tuple[str, dict[str, Any], int, bool, str, dict[str, Any]] = execute_single_tool_fn(name, args)
            return res
        finally:
            try:
                get_db().close_thread_connections()
            except Exception:
                log.debug("AI 工具线程回收 DB 连接失败", exc_info=True)

    max_workers = min(max_round_calls, len(executable))
    with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="ai-tool") as pool:
        fut_map = {
            pool.submit(_run_with_cleanup, t_name, t_args): (idx, t_name, t_args, t_call_id)
            for idx, t_name, t_args, t_call_id in executable
        }
        for fut in as_completed(fut_map):
            idx, _tn, _ta, _tcid = fut_map[fut]
            res_tuple = fut.result()
            t_name, t_args, elapsed_ms, ok_flag, summary, raw_res = res_tuple
            step_ev = {
                "event": "tool_step",
                "type": "tool_step",
                "call_id": _tcid,
                "tool": t_name,
                "args": t_args,
                "args_summary": args_summary_fn(t_args),
                "duration_ms": elapsed_ms,
                "ok": ok_flag,
                "status": "ok" if ok_flag else "error",
                "summary": summary,
            }
            yield sse_fn(step_ev), {"_kind": "step", "idx": idx, "res": res_tuple, "step": step_ev}
            if t_name in ui_action_tool_names and ok_flag and isinstance(raw_res, dict):
                ui_data = raw_res.get("data")
                if isinstance(ui_data, dict):
                    yield sse_fn({"type": "ui_action", **ui_data}), None
            if t_name in proposal_tool_names and isinstance(raw_res, dict):
                p_data = raw_res.get("data")
                if isinstance(p_data, dict) and p_data.get("kind") in displayable_kinds:
                    p_kind = str(p_data.get("kind") or "")
                    p_items = p_data.get("items") or []
                    can_auto = (
                        execution_mode == "auto"
                        and p_kind in appliable_kinds
                        and p_kind not in high_risk_kinds
                        and not t_name.startswith("esi.")
                        and 0 < len(p_items) <= auto_execute_max_items
                    )
                    if can_auto:
                        auto_res = execute_and_record_proposal_fn(p_data, list(range(len(p_items))))
                        if auto_res.get("ok"):
                            yield (
                                sse_fn(
                                    {
                                        "type": "action_executed",
                                        "kind": auto_res["kind"],
                                        "note": auto_res["note"],
                                        "ids": auto_res["ids"],
                                        "undo_token": auto_res["undo_token"],
                                        "target_nav": auto_res.get("target_nav") or "industry",
                                    }
                                ),
                                None,
                            )
                            continue
                    yield (
                        sse_fn({"event": "proposal", "type": "proposal", "proposal": p_data}),
                        {
                            "_kind": "proposal",
                            "proposal": p_data,
                        },
                    )


def run_offline_fallback(
    user_text: str,
    page: str,
    cancel_event: Any,
    *,
    pick_offline_tools_fn: Any,
    execute_single_tool_fn: Any,
    args_summary_fn: Any,
    format_offline_reply_fn: Any,
    chunk_text_fn: Any,
    page_nav_labels: dict[str, str],
    sse_fn: Any,
) -> Iterator[tuple[str, dict[str, Any] | None]]:
    """离线模式执行只读工具并分片输出回复。"""
    picked = pick_offline_tools_fn(user_text)
    tool_outputs: list[tuple[str, Any]] = []
    evidence_items: list[dict[str, Any]] = []
    for tool_name, nav, args in picked:
        if cancel_event.is_set():
            yield "", {"_kind": "cancelled"}
            return
        yield (
            sse_fn(
                {
                    "event": "tool_step",
                    "type": "tool_step",
                    "tool": tool_name,
                    "args": args,
                    "args_summary": args_summary_fn(args),
                    "status": "running",
                    "summary": f"正在调用 {tool_name}…",
                }
            ),
            None,
        )
        t_name, t_args, elapsed_ms, ok_flag, summary, res = execute_single_tool_fn(tool_name, args)
        tool_outputs.append((t_name, res))
        ev_item = None
        if ok_flag:
            ev_item = {"label": f"{t_name} → {page_nav_labels.get(nav, nav)}", "nav": nav, "tool": t_name}
            evidence_items.append(ev_item)
        step_ev = {
            "event": "tool_step",
            "type": "tool_step",
            "tool": t_name,
            "args": t_args,
            "args_summary": args_summary_fn(t_args),
            "duration_ms": elapsed_ms,
            "ok": ok_flag,
            "status": "ok" if ok_flag else "error",
            "summary": summary,
        }
        yield sse_fn(step_ev), {"_kind": "offline_step", "tool": t_name, "step": step_ev, "evidence": ev_item}

    if evidence_items:
        yield sse_fn({"type": "evidence", "event": "evidence", "items": evidence_items}), None
    reply = format_offline_reply_fn(user_text, page, tool_outputs)
    for part in chunk_text_fn(reply, 32):
        if cancel_event.is_set():
            yield "", {"_kind": "cancelled"}
            return
        yield sse_fn({"type": "delta", "content": part}), {"_kind": "delta", "content": part}
        time.sleep(0.015)
