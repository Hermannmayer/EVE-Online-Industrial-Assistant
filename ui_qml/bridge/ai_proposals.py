"""AI 提案应用 / 撤销 / 投研卡片一键建案子域。

从 `ai_bridge.py` 拆出，并提供显式 `ProposalActionResult` 结果契约。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from core.logger import log
from services import ai_chat_store
from services.event_bus import EVENT_PLANS_CHANGED, EVENT_WATCHLIST_CHANGED, get_event_bus

__all__ = [
    "ProposalActionResult",
    "execute_apply_proposal",
    "execute_propose_build_from_card",
    "execute_propose_watchlist_from_card",
    "execute_undo_proposal",
]


@dataclass(frozen=True)
class ProposalActionResult:
    """提案写入/撤销操作的结构化返回值，避免用隐式空值判断成败。"""

    ok: bool
    note: str
    kind: str = ""
    ids: tuple[int, ...] = ()
    pid: str = ""
    error_code: str = ""


def execute_apply_proposal(
    bridge: Any,
    indices: list[Any],
    overrides: dict[str, Any],
) -> ProposalActionResult:
    """把勾选的提案项落库，支持卡片内微调的 runs/parallels 覆盖值与持久化幂等。"""
    from services import plan_service, watchlist_manager
    from services.ai_proposals import plan_rows, watchlist_rows

    if not bridge._last_proposal or not bridge._last_proposal.get("items"):
        note = "没有可应用的提案"
        bridge._applied_note = note
        bridge.proposalChanged.emit()
        return ProposalActionResult(ok=False, note=note, error_code="empty_proposal")

    kind = str(bridge._last_proposal.get("kind") or "")
    if kind not in ("build", "watchlist"):
        note = "该提案仅支持复制，不能直接落库"
        bridge._applied_note = note
        bridge.proposalChanged.emit()
        return ProposalActionResult(ok=False, note=note, kind=kind, error_code="unsupported_kind")

    pid = bridge._proposal_key(bridge._last_proposal)
    if bridge._is_applied(pid):
        note = "该提案已应用，勿重复提交"
        bridge._applied_note = note
        bridge.proposalChanged.emit()
        return ProposalActionResult(ok=False, note=note, kind=kind, pid=pid, error_code="already_applied")

    int_indices = [int(i) for i in indices]
    if kind == "watchlist":
        rows = watchlist_rows(bridge._last_proposal, int_indices)
        if not rows:
            note = "没有选中任何条目"
            bridge._applied_note = note
            bridge.proposalChanged.emit()
            return ProposalActionResult(ok=False, note=note, kind=kind, pid=pid, error_code="no_selection")
        inserted_ids: list[int] = []
        try:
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
        except Exception as exc:
            log.exception("应用 AI 关注提案失败")
            note = f"写入失败（{type(exc).__name__}），看日志"
            bridge._applied_note = note
            bridge.proposalChanged.emit()
            return ProposalActionResult(ok=False, note=note, kind=kind, pid=pid, error_code=type(exc).__name__)
        if pid:
            bridge._applied_proposal_ids.add(pid)
            ai_chat_store.mark_proposal_applied(pid)
        bridge._last_applied_action = {"pid": pid, "kind": "watchlist", "ids": inserted_ids}
        note = f"已加入 {len(inserted_ids)} 项到市场关注"
        bridge._applied_note = note
        bridge.proposalChanged.emit()
        bridge._status_text = note
        bridge.statusTextChanged.emit()
        if inserted_ids:
            get_event_bus().publish(EVENT_WATCHLIST_CHANGED, {"source": "ai_proposal", "count": len(inserted_ids)})
        return ProposalActionResult(ok=True, note=note, kind="watchlist", ids=tuple(inserted_ids), pid=pid)

    # kind == "build"
    parsed_overrides: dict[int, dict[str, Any]] = {}
    if isinstance(overrides, dict):
        for k, v in overrides.items():
            try:
                if isinstance(v, dict):
                    parsed_overrides[int(k)] = v
            except (TypeError, ValueError):
                continue

    rows = plan_rows(bridge._last_proposal, int_indices, overrides=parsed_overrides)
    if not rows:
        note = "没有选中任何条目"
        bridge._applied_note = note
        bridge.proposalChanged.emit()
        return ProposalActionResult(ok=False, note=note, kind="build", pid=pid, error_code="no_selection")
    try:
        ids = plan_service.insert_plans_batch(rows, auto_bind=True)
    except Exception as exc:
        log.exception("应用 AI 提案失败")
        note = f"写入失败（{type(exc).__name__}），看日志"
        bridge._applied_note = note
        bridge.proposalChanged.emit()
        return ProposalActionResult(ok=False, note=note, kind="build", pid=pid, error_code=type(exc).__name__)
    if pid:
        bridge._applied_proposal_ids.add(pid)
        ai_chat_store.mark_proposal_applied(pid)
    bridge._last_applied_action = {"pid": pid, "kind": "build", "ids": list(ids)}
    note = f"已新增 {len(ids)} 条计划：" + " ".join(f"#{i}" for i in ids)
    bridge._applied_note = note
    bridge.proposalChanged.emit()
    bridge._status_text = note
    bridge.statusTextChanged.emit()
    if ids:
        get_event_bus().publish(EVENT_PLANS_CHANGED, {"source": "ai_proposal", "count": len(ids)})
    return ProposalActionResult(ok=True, note=note, kind="build", ids=tuple(int(i) for i in ids), pid=pid)


def execute_undo_proposal(bridge: Any) -> ProposalActionResult:
    """撤销最近一次已应用的提案（删除刚插入的计划或关注项）。"""
    from core.container import get_container
    from services import watchlist_manager

    action = bridge._last_applied_action
    ids = list(action.get("ids") or [])
    kind = str(action.get("kind") or "")
    pid = str(action.get("pid") or "")
    if not ids:
        return ProposalActionResult(ok=False, note="没有可撤销的提案操作", error_code="nothing_to_undo")
    removed = 0
    try:
        if kind == "build":
            removed = int(get_container().plan_repo.delete_many([int(plan_id) for plan_id in ids]))
            get_event_bus().publish(EVENT_PLANS_CHANGED, {"source": "ai_proposal_undo", "count": removed})
        elif kind == "watchlist":
            for wid in ids:
                if watchlist_manager.remove_from_watchlist(int(wid)):
                    removed += 1
            get_event_bus().publish(EVENT_WATCHLIST_CHANGED, {"source": "ai_proposal_undo", "count": removed})
    except Exception as exc:
        log.exception("撤销 AI 提案失败")
        note = f"撤销失败（{type(exc).__name__}）"
        bridge._applied_note = note
        bridge.proposalChanged.emit()
        return ProposalActionResult(ok=False, note=note, kind=kind, pid=pid, error_code=type(exc).__name__)

    if pid:
        bridge._applied_proposal_ids.discard(pid)
        ai_chat_store.unmark_proposal_applied(pid)
    bridge._last_applied_action = {}
    note = f"已撤销刚刚写入的 {removed} 条记录"
    bridge._applied_note = note
    bridge.proposalChanged.emit()
    bridge._status_text = note
    bridge.statusTextChanged.emit()
    return ProposalActionResult(ok=True, note=note, kind=kind, ids=tuple(int(i) for i in ids), pid=pid)


def execute_propose_watchlist_from_card(
    bridge: Any,
    type_id: int,
    item_name: str,
    buy_line: float = 0.0,
    sell_line: float = 0.0,
) -> None:
    """从 AI 研判卡片一键生成关注预警提案并打开右侧抽屉待用户确认（AI 严格只读）。"""
    from services.ai_proposals import build_watchlist_proposal

    tid = int(type_id or 0)
    if tid <= 0:
        return
    name = str(item_name or tid).strip() or str(tid)
    buy_v = (
        float(buy_line)
        if (buy_line is not None and math.isfinite(float(buy_line)) and float(buy_line) > 0)
        else None
    )
    sell_v = (
        float(sell_line)
        if (sell_line is not None and math.isfinite(float(sell_line)) and float(sell_line) > 0)
        else None
    )
    proposal = build_watchlist_proposal(
        [
            {
                "type_id": tid,
                "name": name,
                "buy_threshold": buy_v,
                "sell_threshold": sell_v,
                "note": "来自 AI 投研卡片建议",
            }
        ],
        title=f"AI 投研预警提案：{name}",
    )
    bridge._last_proposal = proposal
    bridge._applied_note = ""
    bridge.proposalChanged.emit()
    if not bridge._chat_opened:
        bridge.openChat()
    else:
        bridge.openChatRequested.emit()


def execute_propose_build_from_card(bridge: Any, type_id: int, item_name: str, runs: int = 1) -> None:
    """从 AI 研判卡片一键生成制造计划提案并打开右侧抽屉待用户确认（AI 严格只读）。"""
    from services.ai_proposals import build_proposal

    tid = int(type_id or 0)
    if tid <= 0:
        return
    name = str(item_name or tid).strip() or str(tid)
    safe_runs = max(1, int(runs or 1))
    hangar_id = int(bridge._current_hangar_id() or 0)
    bp_id = 0
    try:
        from services import bom_cost_engine
        from services.database_manager import get_db

        with get_db().connect("bp", "ref") as conn:
            bp_map = bom_cost_engine.batch_load_blueprint_products(conn, [tid])
            if tid in bp_map:
                bp_id = int(bp_map[tid][0])
    except Exception:
        log.debug("proposeBuildFromCard 查询蓝图失败: type_id=%s", tid, exc_info=True)
        bp_id = 0
    proposal = build_proposal(
        [
            {
                "product_type_id": tid,
                "product_name": name,
                "blueprint_type_id": bp_id,
                "runs": safe_runs,
                "material_count": 0,
                "missing": [],
            }
        ],
        hangar_id=hangar_id,
        limit=1,
    )
    proposal["title"] = f"AI 投研制造草案：{name} × {safe_runs}"
    bridge._last_proposal = proposal
    bridge._applied_note = ""
    bridge.proposalChanged.emit()
    if not bridge._chat_opened:
        bridge.openChat()
    else:
        bridge.openChatRequested.emit()
