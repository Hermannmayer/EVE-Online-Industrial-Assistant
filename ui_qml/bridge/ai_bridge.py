"""AI 桥：QML 与 AI 服务层之间的唯一通道，在 shell_window.py 注册为全局 context property `ai`。

四个页面共用同一实例，以共享「当前机库」上下文。
LLM 调用在子线程（`_ChatWorker`）跑函数调用循环，结果用信号回主线程更新属性。
本桥只在用户显式点击「应用提案」时写库（生产计划或关注列表），并支持一键撤销。
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from PySide6.QtCore import Property, QObject, QThread, QThreadPool, QTimer, Signal, Slot

from core.logger import log
from services import ai_chat_store, ai_settings, inventory_manager
from services.ai_client import AiClient  # noqa: F401
from services.ai_tools import call as call_tool  # noqa: F401
from services.event_bus import (
    EVENT_HANGAR_CONFIG_CHANGED,
    EVENT_INVENTORY_CHANGED,
    EVENT_PLANS_CHANGED,
    EVENT_PRICES_UPDATED,
    EVENT_WATCHLIST_CHANGED,
    get_event_bus,
)
from ui_qml.constants import NAV_TREE
from ui_qml.models.chat_message_model import ChatMessageModel

__all__ = ["AiBridge"]

MAX_TOOL_ROUNDS = 16
MAX_TOTAL_TOOL_CALLS = 24
MAX_ROUND_TOOL_CALLS = 8
MAX_REPEAT_TOOL_CALLS = 2
MAX_TOOL_RESULT_CHARS = 8000
MAX_USER_INPUT_CHARS = 4000
MAX_PAGE_CONTEXT_CHARS = 240
DEFAULT_HISTORY_TOKEN_BUDGET = 12000
MAX_HISTORY_TOKEN_BUDGET = 12000
HISTORY_CONTEXT_RATIO = 0.65
STREAM_COALESCE_MS = 16

_PAGE_CONTEXT_WHITELIST: dict[str, str] = {key: label for key, label, _icon, _color in NAV_TREE}
_AI_PANEL_PAGE_KEYS: frozenset[str] = frozenset({"storage", "industry", "watchlist"})
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SINGLE_LINE_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")

_QUICK_PROMPTS_BY_PAGE: dict[str, list[str]] = {
    "storage": ["当前机库总价值多少？", "哪些物料值得保留或出售？", "当前库存能造什么？"],
    "industry": ["检查所有计划的开工就绪状态", "汇总当前计划的待采购清单", "当前机库能造什么？"],
    "watchlist": [
        "现在哪条热门船产业链毛利剪刀差在扩大？",
        "当前脑浆利差和主流 LP 汇率怎么样？",
        "我待开工产线里哪些原料近期涨太猛？",
    ],
    "market": [
        "现在哪条热门船产业链毛利剪刀差在扩大？",
        "当前脑浆利差和主流 LP 汇率怎么样？",
        "我待开工产线里哪些原料近期涨太猛？",
    ],
    "refining": ["帮我对比常见矿石直卖和化矿的收益", "当前机库有哪些适合化矿的物料？", "当前机库总价值多少？"],
    "contracts": ["查看吉他近期公开交换合同", "检查快递合同有没有高收益路线", "对比当前挂单与市场行情"],
    "research": ["哪些蓝图还没投入生产？", "分析我的 BPO/BPC 分布和 ME 情况", "当前角色产线槽位占用情况"],
    "query": ["分析当前活跃挂单状态", "当前角色产线槽位还剩多少？", "盘点当前机库资产"],
}
_DEFAULT_QUICK_PROMPTS: list[str] = [
    "当前机库能造什么？",
    "盘点当前机库资产",
    "检查生产计划开工状态",
]

#: 证据标签（工具名）→ 点击后跳转的页面 key
_TOOL_PAGE_MAP: dict[str, str] = {
    "inventory.": "storage",
    "blueprint.": "industry",
    "bom.": "industry",
    "plan.": "industry",
    "procurement.": "industry",
    "purchase.": "industry",
    "research.": "research",
    "refining.": "refining",
    "contract.": "contracts",
    "watchlist.": "watchlist",
    "orders.": "query",
    "character.": "industry",
    "market.": "watchlist",
    "trade.": "market",
    "analytics.appraise": "storage",
    "analytics.investment": "storage",
    "analytics.startable": "industry",
    "analytics.blueprints": "industry",
}


def _route_for_tool(tool_name: str) -> str:
    name = str(tool_name or "").strip()
    if name in _TOOL_PAGE_MAP:
        return _TOOL_PAGE_MAP[name]
    for prefix, page in _TOOL_PAGE_MAP.items():
        if prefix.endswith(".") and name.startswith(prefix):
            return page
    return ""


def _sanitize_text(text: str, max_len: int, *, single_line: bool = False) -> str:
    """清洗控制字符并按长度截断不可信自由文本。"""
    pattern = _SINGLE_LINE_CONTROL_RE if single_line else _CONTROL_CHARS_RE
    cleaned = pattern.sub("", text or "").strip()
    if len(cleaned) > max_len:
        return cleaned[:max_len]
    return cleaned


def _restore_history_messages() -> list[dict[str, Any]]:
    """启动时从本地存储恢复历史消息，剔除未完成占位与残留 base64 图片。"""
    restored: list[dict[str, Any]] = []
    for raw in ai_chat_store.load_messages():
        if not isinstance(raw, dict) or raw.get("pending"):
            continue
        entry = dict(raw)
        image = entry.get("image")
        if isinstance(image, str) and image.startswith("data:"):
            entry.pop("image", None)
        restored.append(entry)
    return restored



# ── 拆分后模块再导出（保持全部调用方与测试 import 兼容） ──
from services.ai_brief_service import (  # noqa: E402, F401
    _BRIEF_SNAPSHOT_CACHE,
    _BRIEF_SNAPSHOT_LOCK,
    _BRIEF_SNAPSHOT_TTL_SEC,
    _DEFAULT_PROFILE_CAPITAL,
    _DEFAULT_PROFILE_FOCUS,
    _DEFAULT_PROFILE_RISK,
    _PROFILE_CAPITAL_LABELS,
    _PROFILE_FOCUS_LABELS,
    _PROFILE_RISK_LABELS,
    _VALID_BRIEF_DIRECTIONS,
    _VALID_BRIEF_HORIZONS,
    _VALID_BRIEF_RISK_LEVELS,
    _build_cand_lookup,
    _build_fallback_market_brief,
    _collect_market_brief_snapshot,
    _compute_ai_brief_history_stats,
    _detect_ai_brief_mode_label,
    _fmt_brief_price,
    _format_profile_for_prompt,
    _ground_brief_cards,
    _is_ai_brief_ready,
    _is_bearish_brief_category,
    _load_ai_brief_history,
    _load_ai_trading_profile,
    _load_persisted_ai_briefs,
    _lookup_current_sell_prices,
    _normalize_brief_direction,
    _normalize_profile_capital,
    _normalize_profile_focus,
    _normalize_profile_risk,
    _parse_created_at_epoch,
    _parse_llm_brief_json,
    _record_ai_brief_history,
    _safe_pos_float,
    _save_ai_trading_profile,
    _save_persisted_ai_brief,
)
from ui_qml.workers.ai_workers import (  # noqa: E402, F401
    _IN_TAB_QA_BLOCKED_TOOL_SUBSTRINGS,
    _IN_TAB_QA_MAX_ROUNDS,
    COMPACT_KEEP_RECENT_MESSAGES,
    COMPACT_TRIGGER_TOKENS,
    _AiBriefWorker,
    _AiInTabQaWorker,
    _build_appraisal_data,
    _build_blueprint_data,
    _build_investment_data,
    _build_startable_data,
    _ChatWorker,
    _compute_panel_snapshot,
    _estimate_message_tokens,
    _estimate_text_tokens,
    _extractive_compact_summary,
    _has_chat_stream,
    _history_payload,
    _history_signature,
    _non_chat_max_tokens,
    _parse_tool_call,
    _readonly_tool_schemas,
    _record_response_usage,
    _RefreshTask,
    _stream_or_chat,
    _trim_history,
    _truncate_tool_result,
    effective_context_window,
    history_token_budget,
)


class AiBridge(QObject):
    """AI 面板 + 对话的全局桥。"""

    chatOpenedChanged = Signal()
    openChatRequested = Signal()
    pendingImageChanged = Signal()
    proposalChanged = Signal()
    configuredChanged = Signal()
    busyChanged = Signal()
    refreshingChanged = Signal()
    statusTextChanged = Signal()
    usageTextChanged = Signal()
    contextUsageChanged = Signal()
    messagesChanged = Signal()
    sessionsChanged = Signal()
    toolStepsChanged = Signal()
    contextPillsChanged = Signal()
    hangarChanged = Signal()
    appraisalChanged = Signal()
    startableChanged = Signal()
    blueprintsChanged = Signal()
    investmentChanged = Signal()
    aiBriefChanged = Signal()
    aiBriefHistoryChanged = Signal()
    inTabQaChanged = Signal()
    aiProfileChanged = Signal()
    drawerChanged = Signal()
    quickPromptsChanged = Signal()
    navigateRequested = Signal(str, "QVariantMap")  # type: ignore[arg-type]
    _domainEventTriggered = Signal(str)
    _refreshSucceeded = Signal(int, object)
    _refreshFailed = Signal(int, str)

    def __init__(self, shell: object | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._shell = shell
        self._chat_opened = False
        self._busy = False
        self._refreshing = False
        self._dirty = False
        self._refresh_seq = 0
        self._refresh_pool = QThreadPool.globalInstance()
        self._status_text = ""
        self._messages: list[dict[str, Any]] = _restore_history_messages()
        self._message_model = ChatMessageModel(self._messages, self)
        self._hangars: list[dict[str, Any]] = []
        self._hangar_index = 0
        self._drawer_expanded = False
        self._appraisal_summary: list[dict[str, Any]] = []
        self._appraisal_rows: list[dict[str, Any]] = []
        self._startable_rows: list[dict[str, Any]] = []
        self._blueprint_summary: dict[str, Any] = {}
        self._investment_rows: list[dict[str, Any]] = []
        self._ai_brief_busy = False
        self._ai_brief_stage = ""
        self._ai_brief_updated_at = ""
        self._ai_brief_scope = "market"
        self._ai_briefs_by_scope: dict[str, dict[str, Any]] = _load_persisted_ai_briefs()
        self._in_tab_qa_busy: bool = False
        self._in_tab_qa_cancelled: bool = False
        self._in_tab_qa_question: str = ""
        self._in_tab_qa_items: list[dict[str, Any]] = []
        self._in_tab_qa_worker: _AiInTabQaWorker | None = None
        self._retiring_workers: list[QThread] = []
        _init_brief = self._ai_briefs_by_scope.get("market") or {}
        self._ai_brief_updated_at = str(_init_brief.get("updated_at") or "")
        self._ai_brief_summary: list[str] = list(_init_brief.get("summary") or [])
        self._ai_brief_cards: list[dict[str, Any]] = list(_init_brief.get("cards") or [])
        self._ai_brief_history: list[dict[str, Any]] = []
        self._ai_brief_history_stats: dict[str, Any] = _compute_ai_brief_history_stats([])
        self._ai_brief_mode_label = str(_init_brief.get("mode_label") or _detect_ai_brief_mode_label())
        self._ai_brief_error = str(_init_brief.get("error") or "")
        self._ai_profile: dict[str, str] | None = None
        self._ai_brief_worker: _AiBriefWorker | None = None
        self._worker: _ChatWorker | None = None
        self._loaded = False
        self._pending_image = ""
        self._pending_image_path = ""
        self._last_proposal: dict[str, Any] = {}
        self._last_applied_action: dict[str, Any] = {}
        self._current_page_key = ""
        self._page_context = ""
        self._context_pills: list[dict[str, Any]] = []
        self._context_summary: str = ""
        self._context_summary_sig: tuple[int, str] | None = None
        self._context_banner_dismissed: bool = False
        self.messagesChanged.connect(self.contextUsageChanged)
        self._tool_steps: list[dict[str, Any]] = []
        self._applied_note = ""
        self._applied_proposal_ids: set[str] = set()
        # 35ms 流式帧合并缓冲
        self._stream_r_buf: list[str] = []
        self._stream_c_buf: list[str] = []
        self._stream_timer = QTimer(self)
        self._stream_timer.setSingleShot(True)
        self._stream_timer.setInterval(STREAM_COALESCE_MS)
        self._stream_timer.timeout.connect(self._flush_stream_buffer)

        self._event_unsubs: list[Any] = []
        self._domainEventTriggered.connect(self._on_domain_event)
        self._refreshSucceeded.connect(self._on_refresh_succeeded)
        self._refreshFailed.connect(self._on_refresh_failed)
        self._subscribe_domain_events()
        unsubs = self._event_unsubs
        self.destroyed.connect(lambda: [u() for u in unsubs])

    def _subscribe_domain_events(self) -> None:
        bus = get_event_bus()
        for event_name in (
            EVENT_HANGAR_CONFIG_CHANGED,
            EVENT_INVENTORY_CHANGED,
            EVENT_PLANS_CHANGED,
            EVENT_PRICES_UPDATED,
        ):
            self._event_unsubs.append(
                bus.subscribe(event_name, lambda _payload, ev=event_name: self._domainEventTriggered.emit(ev))  # type: ignore[misc]
            )

    @Slot(str)
    def _on_domain_event(self, event_name: str) -> None:
        if event_name == EVENT_HANGAR_CONFIG_CHANGED:
            self._reload_hangars()
        self.mark_dirty()
        self.refresh()

    def _retire_worker(self, worker: QThread) -> None:
        """安全释放 QThread：仍在运行时延后到 finished 后再 deleteLater，避免销毁运行中线程导致闪退。"""
        if not worker.isRunning():
            worker.deleteLater()
            return
        if worker in self._retiring_workers:
            return
        self._retiring_workers.append(worker)

        def _cleanup(w: QThread = worker) -> None:
            if w in self._retiring_workers:
                self._retiring_workers.remove(w)
            w.deleteLater()

        worker.finished.connect(_cleanup)
        if not worker.isRunning():
            _cleanup(worker)

    def shutdown(self) -> None:
        """取消领域事件订阅、停止流式定时器、中止在途对话线程并使后台刷新失效。"""
        self._refresh_seq += 1
        self._stream_timer.stop()
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.cancel()
            if worker.isRunning():
                worker.wait(1500)
            if not worker.isRunning():
                worker.deleteLater()
            else:
                worker.finished.connect(worker.deleteLater)
        brief_worker, self._ai_brief_worker = self._ai_brief_worker, None
        if brief_worker is not None:
            brief_worker.cancel()
            if brief_worker.isRunning():
                brief_worker.wait(1500)
            if not brief_worker.isRunning():
                brief_worker.deleteLater()
            else:
                brief_worker.finished.connect(brief_worker.deleteLater)
        self._ai_brief_busy = False
        self._ai_brief_stage = ""
        qa_worker, self._in_tab_qa_worker = self._in_tab_qa_worker, None
        if qa_worker is not None:
            qa_worker.cancel()
            if qa_worker.isRunning():
                qa_worker.wait(1500)
            if not qa_worker.isRunning():
                qa_worker.deleteLater()
            else:
                qa_worker.finished.connect(qa_worker.deleteLater)
        retiring, self._retiring_workers = self._retiring_workers, []
        for rw in retiring:
            if hasattr(rw, "cancel"):
                rw.cancel()
            if rw.isRunning():
                rw.wait(500)
            if not rw.isRunning():
                rw.deleteLater()
            else:
                rw.finished.connect(rw.deleteLater)
        self._in_tab_qa_busy = False
        self._in_tab_qa_question = ""
        while self._event_unsubs:
            unsub = self._event_unsubs.pop()
            unsub()

    # ── 提案与撤销 ──

    @Property("QVariantMap", notify=proposalChanged)  # type: ignore[arg-type]
    def lastProposal(self) -> dict[str, Any]:
        return self._last_proposal

    @Property(str, notify=proposalChanged)
    def proposalNote(self) -> str:
        return self._applied_note

    @Property(bool, notify=proposalChanged)
    def canUndoProposal(self) -> bool:
        return bool(self._last_applied_action.get("ids"))

    @staticmethod
    def _proposal_key(proposal: dict[str, Any]) -> str:
        if not proposal:
            return ""
        pid = str(proposal.get("proposal_id") or "").strip()
        if pid:
            return pid
        raw = json.dumps(
            {
                "kind": proposal.get("kind"),
                "hangar_id": proposal.get("hangar_id"),
                "title": proposal.get("title"),
                "items": proposal.get("items"),
            },
            sort_keys=True,
            ensure_ascii=False,
            default=str,
        )
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]

    def _is_applied(self, pid: str) -> bool:
        if not pid:
            return False
        if pid in self._applied_proposal_ids:
            return True
        try:
            if ai_chat_store.is_proposal_applied(pid):
                self._applied_proposal_ids.add(pid)
                return True
        except Exception:
            log.debug("检查提案是否已应用失败", exc_info=True)
        return False

    @Slot("QVariantList", result=str)
    def applyProposal(self, indices: list[Any]) -> str:
        """兼容 1 参数签名：将勾选的提案项落库（生产计划或关注列表）。"""
        return self.applyProposalWithOverrides(indices, {})

    @Slot("QVariantList", "QVariantMap", result=str)
    def applyProposalWithOverrides(self, indices: list[Any], overrides: dict[str, Any]) -> str:
        """把勾选的提案项落库，支持卡片内微调的 runs/parallels 覆盖值与持久化幂等。"""
        from services import plan_service, watchlist_manager
        from services.ai_proposals import plan_rows, watchlist_rows

        if not self._last_proposal or not self._last_proposal.get("items"):
            self._applied_note = "没有可应用的提案"
            self.proposalChanged.emit()
            return self._applied_note

        kind = str(self._last_proposal.get("kind") or "")
        if kind not in ("build", "watchlist"):
            self._applied_note = "该提案仅支持复制，不能直接落库"
            self.proposalChanged.emit()
            return self._applied_note

        pid = self._proposal_key(self._last_proposal)
        if self._is_applied(pid):
            self._applied_note = "该提案已应用，勿重复提交"
            self.proposalChanged.emit()
            return self._applied_note

        int_indices = [int(i) for i in indices]
        if kind == "watchlist":
            rows = watchlist_rows(self._last_proposal, int_indices)
            if not rows:
                self._applied_note = "没有选中任何条目"
                self.proposalChanged.emit()
                return self._applied_note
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
                self._applied_note = f"写入失败（{type(exc).__name__}），看日志"
                self.proposalChanged.emit()
                return self._applied_note
            if pid:
                self._applied_proposal_ids.add(pid)
                ai_chat_store.mark_proposal_applied(pid)
            self._last_applied_action = {"pid": pid, "kind": "watchlist", "ids": inserted_ids}
            self._applied_note = f"已加入 {len(inserted_ids)} 项到市场关注"
            self.proposalChanged.emit()
            self._status_text = self._applied_note
            self.statusTextChanged.emit()
            if inserted_ids:
                get_event_bus().publish(EVENT_WATCHLIST_CHANGED, {"source": "ai_proposal", "count": len(inserted_ids)})
            return self._applied_note

        # kind == "build"
        parsed_overrides: dict[int, dict[str, Any]] = {}
        if isinstance(overrides, dict):
            for k, v in overrides.items():
                try:
                    if isinstance(v, dict):
                        parsed_overrides[int(k)] = v
                except (TypeError, ValueError):
                    continue

        rows = plan_rows(self._last_proposal, int_indices, overrides=parsed_overrides)
        if not rows:
            self._applied_note = "没有选中任何条目"
            self.proposalChanged.emit()
            return self._applied_note
        try:
            ids = plan_service.insert_plans_batch(rows, auto_bind=True)
        except Exception as exc:
            log.exception("应用 AI 提案失败")
            self._applied_note = f"写入失败（{type(exc).__name__}），看日志"
            self.proposalChanged.emit()
            return self._applied_note
        if pid:
            self._applied_proposal_ids.add(pid)
            ai_chat_store.mark_proposal_applied(pid)
        self._last_applied_action = {"pid": pid, "kind": "build", "ids": list(ids)}
        self._applied_note = f"已新增 {len(ids)} 条计划：" + " ".join(f"#{i}" for i in ids)
        self.proposalChanged.emit()
        self._status_text = self._applied_note
        self.statusTextChanged.emit()
        if ids:
            get_event_bus().publish(EVENT_PLANS_CHANGED, {"source": "ai_proposal", "count": len(ids)})
        return self._applied_note

    @Slot(result=str)
    def undoLastProposal(self) -> str:
        """撤销最近一次已应用的提案（删除刚插入的计划或关注项）。"""
        from core.container import get_container
        from services import watchlist_manager

        action = self._last_applied_action
        ids = list(action.get("ids") or [])
        kind = str(action.get("kind") or "")
        pid = str(action.get("pid") or "")
        if not ids:
            return "没有可撤销的提案操作"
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
            self._applied_note = f"撤销失败（{type(exc).__name__}）"
            self.proposalChanged.emit()
            return self._applied_note

        if pid:
            self._applied_proposal_ids.discard(pid)
            ai_chat_store.unmark_proposal_applied(pid)
        self._last_applied_action = {}
        self._applied_note = f"已撤销刚刚写入的 {removed} 条记录"
        self.proposalChanged.emit()
        self._status_text = self._applied_note
        self.statusTextChanged.emit()
        return self._applied_note

    @Slot()
    def dismissProposal(self) -> None:
        if not self._last_proposal and not self._applied_note:
            return
        self._last_proposal = {}
        self._applied_note = ""
        self._last_applied_action = {}
        self.proposalChanged.emit()

    @Slot(result=str)
    def copyProposalMultibuy(self) -> str:
        from PySide6.QtGui import QGuiApplication

        from services import ai_proposals

        formatter = getattr(ai_proposals, "format_purchase_multibuy", None)
        if callable(formatter):
            text = str(formatter(self._last_proposal.get("items") or []) or "")
        else:
            items = self._last_proposal.get("items") or []
            text = "\n".join(
                f"{item.get('name', '')} {int(item.get('runs') or 0)}"
                for item in items
                if item.get("name") and int(item.get("runs") or 0) > 0
            )
        if not text:
            self._status_text = "没有可复制的采购条目"
            self.statusTextChanged.emit()
            return ""
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text)
        self._status_text = "已复制 Multibuy 清单到剪贴板"
        self.statusTextChanged.emit()
        return text

    # ── 图片附件 ──

    @Property(bool, notify=pendingImageChanged)
    def hasPendingImage(self) -> bool:
        return bool(self._pending_image)

    @Property(str, notify=pendingImageChanged)
    def pendingImagePath(self) -> str:
        return self._pending_image_path

    @Property(bool, notify=configuredChanged)
    def imageSupported(self) -> bool:
        return ai_settings.load_ai_config().supports_image

    @Slot(str, result=str)
    def attachImage(self, path: str) -> str:
        from services import ai_image

        if not ai_settings.load_ai_config().supports_image:
            return "当前模型未开启图片输入：系统设置 → AI → 勾选「支持图片」，或换一个多模态模型"
        url = ai_image.from_file(path or "")
        if not url:
            return "这张图片读不了（格式不支持，或超过 10 MB / 1600 万像素）"
        self._pending_image = url
        self._pending_image_path = path
        self.pendingImageChanged.emit()
        return ""

    @Slot(result=bool)
    def hasClipboardImage(self) -> bool:
        from PySide6.QtGui import QGuiApplication

        clipboard = QGuiApplication.clipboard()
        if clipboard is None:
            return False
        image = clipboard.image()
        return bool(image is not None and not image.isNull())

    @Slot(result=str)
    def pasteImage(self) -> str:
        from PySide6.QtCore import QBuffer, QIODevice
        from PySide6.QtGui import QGuiApplication

        from services import ai_image

        if not ai_settings.load_ai_config().supports_image:
            message = "当前模型未开启图片输入：系统设置 → AI → 勾选「支持图片」"
            self._status_text = message
            self.statusTextChanged.emit()
            return message
        clipboard = QGuiApplication.clipboard()
        image = clipboard.image() if clipboard is not None else None
        if image is None or image.isNull():
            message = "剪贴板里没有图片"
            self._status_text = message
            self.statusTextChanged.emit()
            return message
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, b"PNG")
        url = ai_image.from_bytes(bytes(buffer.data().data()))
        if not url:
            message = "这张图片读不了（超过 10 MB / 1600 万像素）"
            self._status_text = message
            self.statusTextChanged.emit()
            return message
        self._pending_image = url
        self._pending_image_path = ""
        self.pendingImageChanged.emit()
        self._status_text = "已从剪贴板附图"
        self.statusTextChanged.emit()
        return ""

    @Slot(str, result=str)
    def pickImage(self, parent_hint: str = "") -> str:
        from PySide6.QtWidgets import QApplication

        from ui_qml.file_dialogs import get_open_filename

        parent = QApplication.activeWindow()
        path = get_open_filename(parent, "选择要发给 AI 的图片", "图片 (*.png *.jpg *.jpeg *.webp *.gif)")
        if not path:
            return ""
        error = self.attachImage(path)
        if error:
            self._status_text = error
            self.statusTextChanged.emit()
            return error
        self._status_text = ""
        self.statusTextChanged.emit()
        return ""

    @Slot()
    def clearImage(self) -> None:
        self._pending_image = ""
        self._pending_image_path = ""
        self.pendingImageChanged.emit()

    # ── 跨页 @ 上下文胶囊 & 证据跳转 ──

    @Property(list, notify=contextPillsChanged)
    def contextPills(self) -> list[dict[str, Any]]:
        return list(self._context_pills)

    @Slot(str, str, "QVariantMap")
    def addContextPill(self, kind: str, label: str, data: dict[str, Any]) -> None:
        clean_label = _sanitize_text(label, 80, single_line=True)
        if not clean_label:
            return
        pill = {
            "kind": _sanitize_text(kind or "item", 32, single_line=True),
            "label": clean_label,
            "data": dict(data or {}),
        }
        # 去重
        for existing in self._context_pills:
            if existing["kind"] == pill["kind"] and existing["label"] == pill["label"]:
                return
        self._context_pills = [*self._context_pills[-7:], pill]
        self.contextPillsChanged.emit()

    @Slot(int)
    def removeContextPill(self, index: int) -> None:
        if 0 <= index < len(self._context_pills):
            self._context_pills = [p for i, p in enumerate(self._context_pills) if i != index]
            self.contextPillsChanged.emit()

    @Slot()
    def clearContextPills(self) -> None:
        if self._context_pills:
            self._context_pills = []
            self.contextPillsChanged.emit()

    @Slot(str, str, "QVariantMap", str)
    def askAboutEntity(self, kind: str, label: str, data: dict[str, Any], prompt: str = "") -> None:
        """从业务页面（库存/计划/市场行）一键呼出 AI 侧栏并携带实体上下文提问。"""
        self.addContextPill(kind, label, data)
        self.openChat()
        if prompt and prompt.strip() and not self._busy and self.configured:
            self.send(prompt.strip())

    @Slot(str)
    @Slot(str, str)
    def askWithContext(self, prompt: str, context_summary: str = "") -> None:
        """从大盘等业务面板一键唤起右下角 AI 对话并携带紧凑上下文。"""
        clean_prompt = _sanitize_text(prompt, MAX_USER_INPUT_CHARS)
        clean_context = _sanitize_text(context_summary, MAX_PAGE_CONTEXT_CHARS, single_line=True)
        if clean_context:
            base = self._page_context.split(" | ")[0] if self._page_context else ""
            if base and base not in clean_context:
                combined = f"{base} | {clean_context}"
            else:
                combined = clean_context
            self._page_context = _sanitize_text(combined, MAX_PAGE_CONTEXT_CHARS, single_line=True)
        self.openChat()
        self.openChatRequested.emit()
        if clean_prompt:
            if self._busy:
                self._status_text = "AI 正在回复中，请稍候或先点「停止」再提问"
                self.statusTextChanged.emit()
                return
            if clean_context:
                message = _sanitize_text(f"[当前大盘上下文] {clean_context}\n{clean_prompt}", MAX_USER_INPUT_CHARS)
            else:
                message = clean_prompt
            self.send(message)

    @Slot(str)
    def openEvidence(self, tool_name: str) -> None:
        """点击证据芯片跳转到对应业务页面。"""
        page = _route_for_tool(tool_name)
        if page:
            self.navigateRequested.emit(page, {"source": "ai_evidence", "tool": str(tool_name)})

    @Slot(str)
    def navigateTo(self, page_key: str) -> None:
        key = _sanitize_text(page_key, 40, single_line=True)
        if key in _PAGE_CONTEXT_WHITELIST:
            self.navigateRequested.emit(key, {"source": "ai_action"})

    # ── 多会话管理 ──

    @Property(list, notify=sessionsChanged)
    def sessions(self) -> list[dict[str, Any]]:
        try:
            return ai_chat_store.list_sessions()
        except Exception:
            return []

    @Property(str, notify=sessionsChanged)
    def activeSessionId(self) -> str:
        for s in ai_chat_store.list_sessions():
            if s.get("active"):
                return str(s.get("id") or "")
        return ""

    @Property(str, notify=sessionsChanged)
    def activeSessionTitle(self) -> str:
        for s in ai_chat_store.list_sessions():
            if s.get("active"):
                return str(s.get("title") or "新对话")
        return "新对话"

    @Slot(result=str)
    def newSession(self) -> str:
        if self._busy or self._worker is not None:
            self._detach_active_worker()
        session = ai_chat_store.create_session()
        self._reload_active_session_messages()
        self.sessionsChanged.emit()
        return str(session.get("id") or "")

    @Slot(str)
    def switchSession(self, session_id: str) -> None:
        if self._busy or self._worker is not None:
            self._detach_active_worker()
        if ai_chat_store.switch_session(str(session_id or "")):
            self._reload_active_session_messages()
            self.sessionsChanged.emit()

    @Slot(str, str)
    def renameSession(self, session_id: str, title: str) -> None:
        if ai_chat_store.rename_session(str(session_id or ""), str(title or "")):
            self.sessionsChanged.emit()

    @Slot(str)
    def deleteSession(self, session_id: str) -> None:
        if self._busy or self._worker is not None:
            self._detach_active_worker()
        if ai_chat_store.delete_session(str(session_id or "")):
            self._reload_active_session_messages()
            self.sessionsChanged.emit()

    @Slot(str, result=list)
    def searchSessions(self, keyword: str) -> list[dict[str, Any]]:
        return ai_chat_store.search_sessions(str(keyword or ""))

    @Slot(result=str)
    def exportMarkdown(self) -> str:
        from PySide6.QtGui import QGuiApplication

        md = ai_chat_store.export_session_markdown()
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None and md:
            clipboard.setText(md)
            self._status_text = "已复制当前对话 Markdown 到剪贴板"
            self.statusTextChanged.emit()
        return md

    def _reload_active_session_messages(self) -> None:
        self._context_summary = ""
        self._context_summary_sig = None
        self._context_banner_dismissed = False
        self._messages = _restore_history_messages()
        self._message_model.reset_messages(self._messages)
        self._last_proposal = {}
        self._applied_note = ""
        self._last_applied_action = {}
        self._tool_steps = []
        self.messagesChanged.emit()
        self.proposalChanged.emit()
        self.toolStepsChanged.emit()

    # ── 基础属性 ──

    @Property(QObject, constant=True)
    def messageModel(self) -> ChatMessageModel:
        """增量式消息模型，供 QML ListView O(1) 刷新。"""
        return self._message_model

    @Property(list, notify=toolStepsChanged)
    def toolSteps(self) -> list[dict[str, Any]]:
        return list(self._tool_steps)

    @Property(bool, notify=chatOpenedChanged)
    def chatOpened(self) -> bool:
        return self._chat_opened

    @chatOpened.setter  # type: ignore[no-redef]
    def chatOpened(self, value: bool) -> None:
        self._set_chat_opened(value)

    def _set_chat_opened(self, value: bool) -> None:
        if bool(value) != self._chat_opened:
            self._chat_opened = bool(value)
            self.chatOpenedChanged.emit()

    @Property(bool, notify=configuredChanged)
    def configured(self) -> bool:
        return ai_settings.is_configured()

    @Property(bool, notify=busyChanged)
    def busy(self) -> bool:
        return self._busy

    @Property(bool, notify=refreshingChanged)
    def refreshing(self) -> bool:
        return self._refreshing

    def _set_refreshing(self, value: bool) -> None:
        if bool(value) != self._refreshing:
            self._refreshing = bool(value)
            self.refreshingChanged.emit()

    @Property(str, notify=statusTextChanged)
    def statusText(self) -> str:
        return self._status_text

    @Property(str, notify=usageTextChanged)
    def usageText(self) -> str:
        return ai_chat_store.usage_text()

    @staticmethod
    def _fmt_tok_count(n: int) -> str:
        if n >= 1_000_000:
            return f"{n / 1_000_000:.1f}M"
        if n >= 10_000:
            return f"{n / 1000:.0f}K"
        if n >= 1000:
            return f"{n / 1000:.1f}K"
        return str(n)

    def _context_metrics(self) -> tuple[int, int, int, bool]:
        """返回 `(active_tokens, raw_tokens, budget_tokens, compacted)`。"""
        cfg = ai_settings.load_ai_config()
        ctx_win = effective_context_window(cfg)
        budget = history_token_budget(ctx_win)
        payload = _history_payload(self._messages)
        if not payload:
            return (0, 0, max(1000, budget), False)
        raw_tokens = sum(_estimate_message_tokens(m) for m in payload)
        compacted = bool(self._context_summary and len(payload) > COMPACT_KEEP_RECENT_MESSAGES)
        if compacted:
            recent_tokens = sum(_estimate_message_tokens(m) for m in payload[-COMPACT_KEEP_RECENT_MESSAGES:])
            summary_tokens = _estimate_message_tokens({"role": "system", "content": self._context_summary})
            active_tokens = recent_tokens + summary_tokens
        else:
            active_tokens = raw_tokens
        return (active_tokens, raw_tokens, max(1000, budget), compacted)

    @Property(str, notify=contextUsageChanged)
    def contextTokensText(self) -> str:
        active, _raw, budget, compacted = self._context_metrics()
        if active <= 0:
            return ""
        act_s = self._fmt_tok_count(active)
        bud_s = self._fmt_tok_count(budget)
        return f"上下文 {act_s}/{bud_s}" + (" · 已压缩" if compacted else "")

    @Property(float, notify=contextUsageChanged)
    def contextUsageRatio(self) -> float:
        active, _raw, budget, _compacted = self._context_metrics()
        return min(1.0, active / max(1, budget))

    @Property(bool, notify=contextUsageChanged)
    def contextCompacted(self) -> bool:
        return self._context_metrics()[3]

    @Property(bool, notify=contextUsageChanged)
    def suggestNewSession(self) -> bool:
        if self._context_banner_dismissed:
            return False
        non_pending = [m for m in self._messages if not m.get("pending")]
        if len(non_pending) < 6:
            return False
        active, _raw, budget, compacted = self._context_metrics()
        return compacted or (active / max(1, budget)) >= 0.75

    @Property(str, notify=contextUsageChanged)
    def contextBannerText(self) -> str:
        non_pending = [m for m in self._messages if not m.get("pending")]
        active, raw, _budget, compacted = self._context_metrics()
        act_s = f"{active / 1000:.1f}K" if active >= 1000 else str(active)
        if compacted:
            older_cnt = max(0, len(non_pending) - COMPACT_KEEP_RECENT_MESSAGES)
            return f"已压缩早期 {older_cnt} 条消息（当前约 {act_s} tokens），切换话题建议新开会话更省 Token"
        raw_s = f"{raw / 1000:.1f}K" if raw >= 1000 else str(raw)
        return f"当前会话已 {len(non_pending)} 条（约 {raw_s} tokens），继续追问较费 Token，建议新开会话或立即压缩"

    @Slot()
    def compactContext(self) -> None:
        """手动立即压缩当前会话早期上下文（零额外 API 费用，立即可生效）。"""
        if self._busy:
            return
        payload = _history_payload(self._messages)
        if len(payload) <= COMPACT_KEEP_RECENT_MESSAGES:
            self._status_text = "当前对话较短，无需压缩"
            self.statusTextChanged.emit()
            return
        older = payload[:-COMPACT_KEEP_RECENT_MESSAGES]
        summary = _extractive_compact_summary(older)
        if summary:
            self._context_summary = summary
            self._context_summary_sig = _history_signature(older)
            self._status_text = f"已压缩早期 {len(older)} 条对话，后续提问将显著节省 Token"
            self.statusTextChanged.emit()
            self.contextUsageChanged.emit()

    @Slot()
    def dismissContextBanner(self) -> None:
        self._context_banner_dismissed = True
        self.contextUsageChanged.emit()

    @Property(list, notify=messagesChanged)
    def messages(self) -> list[dict[str, Any]]:
        return self._messages

    @Property(list, notify=hangarChanged)
    def hangarNames(self) -> list[str]:
        self._ensure_hangars()
        return [str(h.get("name") or "") for h in self._hangars]

    @Property(int, notify=hangarChanged)
    def hangarIndex(self) -> int:
        return self._hangar_index

    @Property(bool, notify=drawerChanged)
    def drawerExpanded(self) -> bool:
        return self._drawer_expanded

    @drawerExpanded.setter  # type: ignore[no-redef]
    def drawerExpanded(self, value: bool) -> None:
        self._set_drawer_expanded(value)

    def _set_drawer_expanded(self, value: bool) -> None:
        if bool(value) != self._drawer_expanded:
            self._drawer_expanded = bool(value)
            self.drawerChanged.emit()

    @Property(list, notify=appraisalChanged)
    def appraisalSummary(self) -> list[dict[str, Any]]:
        return self._appraisal_summary

    @Property(list, notify=appraisalChanged)
    def appraisalRows(self) -> list[dict[str, Any]]:
        return self._appraisal_rows

    @Property(list, notify=startableChanged)
    def startableRows(self) -> list[dict[str, Any]]:
        return self._startable_rows

    @Property("QVariantMap", notify=blueprintsChanged)  # type: ignore[arg-type]
    def blueprintSummary(self) -> dict[str, Any]:
        return self._blueprint_summary

    @Property(list, notify=investmentChanged)
    def investmentRows(self) -> list[dict[str, Any]]:
        return self._investment_rows

    @Property(bool, notify=aiBriefChanged)
    def aiBriefBusy(self) -> bool:
        return self._ai_brief_busy

    @Property(str, notify=aiBriefChanged)
    def aiBriefUpdatedAt(self) -> str:
        return self._ai_brief_updated_at

    @Property(str, notify=aiBriefChanged)
    def aiBriefScope(self) -> str:
        return self._ai_brief_scope

    @Property("QVariantList", notify=aiBriefChanged)  # type: ignore[arg-type]
    def aiBriefSummary(self) -> list[str]:
        return list(self._ai_brief_summary)

    @Property("QVariantList", notify=aiBriefChanged)  # type: ignore[arg-type]
    def aiBriefCards(self) -> list[dict[str, Any]]:
        return list(self._ai_brief_cards)

    @Property(str, notify=aiBriefChanged)
    def aiBriefModeLabel(self) -> str:
        if not self._ai_brief_updated_at:
            return _detect_ai_brief_mode_label()
        return self._ai_brief_mode_label

    @Property(str, notify=aiBriefChanged)
    def aiBriefError(self) -> str:
        return self._ai_brief_error

    @Property(str, notify=aiBriefChanged)
    def aiBriefStage(self) -> str:
        return self._ai_brief_stage

    @Property("QVariantList", notify=aiBriefHistoryChanged)  # type: ignore[arg-type]
    def aiBriefHistory(self) -> list[dict[str, Any]]:
        return list(self._ai_brief_history)

    @Property("QVariantMap", notify=aiBriefHistoryChanged)  # type: ignore[arg-type]
    def aiBriefHistoryStats(self) -> dict[str, Any]:
        return dict(self._ai_brief_history_stats)

    @Slot()
    def refreshAiBriefHistory(self) -> None:
        """读取历史研判卡片并与当前 market_prices.sell_price 对比回测（0 LLM token）。"""
        self._ai_brief_history = _load_ai_brief_history()
        self._ai_brief_history_stats = _compute_ai_brief_history_stats(self._ai_brief_history)
        self.aiBriefHistoryChanged.emit()
        self.aiBriefChanged.emit()

    @Slot()
    def dismissAiBriefError(self) -> None:
        """清除当前 AI 研判错误提示。"""
        cached = self._ai_briefs_by_scope.get(self._ai_brief_scope)
        had_cached_err = isinstance(cached, dict) and bool(cached.get("error"))
        if not self._ai_brief_error and not had_cached_err:
            return
        self._ai_brief_error = ""
        if isinstance(cached, dict):
            cached["error"] = ""
        self.aiBriefChanged.emit()

    def _get_ai_profile(self) -> dict[str, str]:
        if self._ai_profile is None:
            self._ai_profile = _load_ai_trading_profile()
        return self._ai_profile

    @Property(str, notify=aiProfileChanged)
    def aiProfileCapital(self) -> str:
        return str(self._get_ai_profile().get("capital") or _DEFAULT_PROFILE_CAPITAL)

    @Property(str, notify=aiProfileChanged)
    def aiProfileFocus(self) -> str:
        return str(self._get_ai_profile().get("focus") or _DEFAULT_PROFILE_FOCUS)

    @Property(str, notify=aiProfileChanged)
    def aiProfileRisk(self) -> str:
        return str(self._get_ai_profile().get("risk") or _DEFAULT_PROFILE_RISK)

    @Slot(str, str, str)
    def saveAiTradingProfile(self, capital: str, focus: str, risk: str) -> None:
        """保存用户交易画像（资金规模 / 关注方向 / 风险偏好）到 user.db（自动映射旧枚举）。"""
        cap = _normalize_profile_capital(capital)
        foc = _normalize_profile_focus(focus)
        rsk = _normalize_profile_risk(risk)
        self._ai_profile = {"capital": cap, "focus": foc, "risk": rsk}
        _save_ai_trading_profile(cap, foc, rsk)
        self.aiProfileChanged.emit()

    @Slot(str)
    def generateAiMarketBrief(self, scope: str = "all") -> None:
        """在后台线程生成 AI 市场简报/投资研判并缓存（切页不会重复调用 LLM）。"""
        if self._ai_brief_busy:
            return
        sc = str(scope or "all").strip() or "all"
        self._ai_brief_scope = sc
        self._ai_brief_busy = True
        self._ai_brief_stage = "正在采集市场快照…"
        self._ai_brief_error = ""
        self.aiBriefChanged.emit()

        prev_entry = self._ai_briefs_by_scope.get(sc) or {}
        prev_cards = list(prev_entry.get("cards") or [])
        worker = _AiBriefWorker(sc, self, profile=self._get_ai_profile(), prev_cards=prev_cards)
        self._ai_brief_worker = worker
        worker.progress_stage.connect(self._on_ai_brief_stage)
        worker.cancelled.connect(self._on_ai_brief_cancelled)
        worker.finished_ok.connect(self._on_ai_brief_ready)
        worker.start()

    @Slot()
    def cancelMarketBrief(self) -> None:
        """协作取消当前正在运行的 AI 市场研判任务。"""
        worker, self._ai_brief_worker = self._ai_brief_worker, None
        if worker is not None:
            worker.cancel()
            if worker.isRunning():
                self._retire_worker(worker)
            else:
                worker.deleteLater()
        if self._ai_brief_busy or self._ai_brief_stage:
            self._ai_brief_busy = False
            self._ai_brief_stage = ""
            self.aiBriefChanged.emit()

    @Slot(str)
    def _on_ai_brief_stage(self, stage_text: str) -> None:
        sender = self.sender()
        if sender is not None and sender is not self._ai_brief_worker:
            return
        self._ai_brief_stage = str(stage_text or "")
        self.aiBriefChanged.emit()

    @Slot()
    def _on_ai_brief_cancelled(self) -> None:
        worker = self.sender()
        if worker is not None and worker is not self._ai_brief_worker:
            return
        if worker is self._ai_brief_worker:
            self._ai_brief_worker = None
            if worker is not None:
                self._retire_worker(worker)
        if self._ai_brief_busy or self._ai_brief_stage:
            self._ai_brief_busy = False
            self._ai_brief_stage = ""
            self.aiBriefChanged.emit()

    @Slot(str)
    def selectAiBriefScope(self, scope: str) -> None:
        """切换 AI 投资研判范围（综合大盘 / 我的关注 / 我的机库与产线），即时恢复对应范围缓存。"""
        sc = str(scope or "market").strip() or "market"
        self._ai_brief_scope = sc
        cached = self._ai_briefs_by_scope.get(sc)
        if isinstance(cached, dict):
            self._ai_brief_updated_at = str(cached.get("updated_at") or "")
            self._ai_brief_summary = list(cached.get("summary") or [])
            self._ai_brief_cards = list(cached.get("cards") or [])
            self._ai_brief_mode_label = str(cached.get("mode_label") or _detect_ai_brief_mode_label())
            self._ai_brief_error = str(cached.get("error") or "")
        else:
            self._ai_brief_updated_at = ""
            self._ai_brief_summary = []
            self._ai_brief_cards = []
            self._ai_brief_mode_label = _detect_ai_brief_mode_label()
            self._ai_brief_error = ""
        self.aiBriefChanged.emit()

    @Slot(dict)
    def _on_ai_brief_ready(self, payload: dict[str, Any]) -> None:
        sender = self.sender()
        if sender is not None and sender is not self._ai_brief_worker:
            return
        worker, self._ai_brief_worker = self._ai_brief_worker, None
        if worker is not None:
            self._retire_worker(worker)
        self._ai_brief_busy = False
        self._ai_brief_stage = ""
        sc = str(payload.get("scope") or self._ai_brief_scope)
        entry = {
            "scope": sc,
            "updated_at": str(payload.get("updated_at") or ""),
            "summary": list(payload.get("summary") or []),
            "cards": list(payload.get("cards") or []),
            "mode_label": str(payload.get("mode_label") or _detect_ai_brief_mode_label()),
            "error": str(payload.get("error") or ""),
        }
        # 始终按 scope 写入缓存，但仅当仍在当前展示 scope 时更新展示字段（防止切页竞态串台）
        self._ai_briefs_by_scope[sc] = entry
        if sc == self._ai_brief_scope:
            self._ai_brief_updated_at = entry["updated_at"]
            self._ai_brief_summary = list(entry["summary"])
            self._ai_brief_cards = list(entry["cards"])
            self._ai_brief_mode_label = entry["mode_label"]
            self._ai_brief_error = entry["error"]
        if "history" in payload and isinstance(payload["history"], list):
            self._ai_brief_history = list(payload["history"])
            stats = payload.get("history_stats")
            self._ai_brief_history_stats = (
                dict(stats) if isinstance(stats, dict) else _compute_ai_brief_history_stats(self._ai_brief_history)
            )
            self.aiBriefHistoryChanged.emit()
        if int(payload.get("prompt_tokens") or 0) > 0 or int(payload.get("completion_tokens") or 0) > 0:
            self.usageTextChanged.emit()
        self.aiBriefChanged.emit()

    @Property(bool, notify=inTabQaChanged)
    def inTabQaBusy(self) -> bool:
        return bool(self._in_tab_qa_busy)

    @Property(str, notify=inTabQaChanged)
    def inTabQaQuestion(self) -> str:
        return str(self._in_tab_qa_question)

    @Property("QVariantList", notify=inTabQaChanged)
    def inTabQaItems(self) -> list[dict[str, Any]]:
        return list(self._in_tab_qa_items)

    @Slot(str, str)
    def askStrategyInTab(self, prompt_text: str, scope: str = "market") -> None:
        """在当前「AI 投资建议」标签页内直接生成策略追问结果（不强开右侧 AI 抽屉）。"""
        clean = _sanitize_text(prompt_text, MAX_USER_INPUT_CHARS)
        if not clean or self._in_tab_qa_busy:
            return
        self._in_tab_qa_busy = True
        self._in_tab_qa_question = clean
        self.inTabQaChanged.emit()
        self._in_tab_qa_cancelled = False
        worker = _AiInTabQaWorker(clean, scope or self._ai_brief_scope, self, profile=self._get_ai_profile())
        self._in_tab_qa_worker = worker
        worker.finished_ok.connect(self._on_in_tab_qa_ready)
        worker.cancelled.connect(self._on_in_tab_qa_cancelled)
        worker.start()

    @Slot()
    def cancelInTabQa(self) -> None:
        """协作取消当前进行中的页内 AI 策略追问。"""
        self._in_tab_qa_cancelled = True
        worker, self._in_tab_qa_worker = self._in_tab_qa_worker, None
        if worker is not None:
            worker.cancel()
            if worker.isRunning():
                self._retire_worker(worker)
            else:
                worker.deleteLater()
        if self._in_tab_qa_busy:
            self._in_tab_qa_busy = False
            self._in_tab_qa_question = ""
            self.inTabQaChanged.emit()

    @Slot()
    def _on_in_tab_qa_cancelled(self) -> None:
        sender = self.sender()
        if sender is not None and sender is not self._in_tab_qa_worker:
            return
        worker, self._in_tab_qa_worker = self._in_tab_qa_worker, None
        if worker is not None:
            self._retire_worker(worker)
        self._in_tab_qa_busy = False
        self._in_tab_qa_question = ""
        self.inTabQaChanged.emit()

    @Slot(dict)
    def _on_in_tab_qa_ready(self, payload: dict[str, Any]) -> None:
        sender = self.sender()
        if sender is not None and sender is not self._in_tab_qa_worker:
            return
        worker, self._in_tab_qa_worker = self._in_tab_qa_worker, None
        if worker is not None:
            self._retire_worker(worker)
        if self._in_tab_qa_cancelled:
            self._in_tab_qa_busy = False
            self._in_tab_qa_question = ""
            self.inTabQaChanged.emit()
            return
        self._in_tab_qa_busy = False
        self._in_tab_qa_question = ""
        elapsed_ms = int(payload.get("elapsed_ms") or 0)
        item = {
            "question": str(payload.get("question") or ""),
            "answer": str(payload.get("answer") or ""),
            "scope": str(payload.get("scope") or "market"),
            "time": str(payload.get("time") or ""),
            "mode": str(payload.get("mode") or ""),
            "elapsedMs": elapsed_ms,
            "elapsedText": f"{elapsed_ms / 1000.0:.1f}s" if elapsed_ms > 0 else "",
            "usedTools": list(payload.get("used_tools") or []),
        }
        self._in_tab_qa_items = [item] + self._in_tab_qa_items[:9]
        if int(payload.get("prompt_tokens") or 0) > 0 or int(payload.get("completion_tokens") or 0) > 0:
            self.usageTextChanged.emit()
        self.inTabQaChanged.emit()

    @Slot(int, str, float, float)
    def proposeWatchlistFromCard(
        self, type_id: int, item_name: str, buy_line: float = 0.0, sell_line: float = 0.0
    ) -> None:
        """从 AI 研判卡片一键生成关注预警提案并打开右侧抽屉待用户确认（AI 严格只读）。"""
        import math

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
        self._last_proposal = proposal
        self._applied_note = ""
        self.proposalChanged.emit()
        if not self._chat_opened:
            self.openChat()
        else:
            self.openChatRequested.emit()

    @Slot(int, str, int)
    def proposeBuildFromCard(self, type_id: int, item_name: str, runs: int = 1) -> None:
        """从 AI 研判卡片一键生成制造计划提案并打开右侧抽屉待用户确认（AI 严格只读）。"""
        from services.ai_proposals import build_proposal

        tid = int(type_id or 0)
        if tid <= 0:
            return
        name = str(item_name or tid).strip() or str(tid)
        safe_runs = max(1, int(runs or 1))
        hangar_id = int(self._current_hangar_id() or 0)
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
        self._last_proposal = proposal
        self._applied_note = ""
        self.proposalChanged.emit()
        if not self._chat_opened:
            self.openChat()
        else:
            self.openChatRequested.emit()

    @Slot()
    def clearInTabQa(self) -> None:
        self._in_tab_qa_items = []
        self.inTabQaChanged.emit()

    @Slot(str, str)
    def continueInDrawer(self, question: str, answer: str) -> None:
        """将页内已生成的问答带上下文无缝转入右侧 AI 助手抽屉（避免重发浪费 Token）。"""
        if self._busy:
            self.openChat()
            return
        clean_q = _sanitize_text(question, MAX_USER_INPUT_CHARS)
        clean_a = str(answer or "").strip()
        if not clean_q and not clean_a:
            return
        if clean_q:
            self._append(
                {
                    "role": "user",
                    "text": clean_q,
                    "reasoning": "",
                    "pending": False,
                    "image": "",
                }
            )
        if clean_a:
            self._append(
                {
                    "role": "assistant",
                    "text": clean_a,
                    "reasoning": "",
                    "pending": False,
                    "image": "",
                }
            )
        if not self._chat_opened:
            self.openChat()
        else:
            self.openChatRequested.emit()

    @Slot(str)
    def askStrategyPrompt(self, prompt_text: str) -> None:
        """打开/聚焦 AI 抽屉并通过现有聊天发送路径提交策略提问。"""
        clean = _sanitize_text(prompt_text, MAX_USER_INPUT_CHARS)
        if not clean:
            return
        if not self._chat_opened:
            self.openChat()
        self.send(clean)

    @Property(list, notify=quickPromptsChanged)
    def quickPrompts(self) -> list[str]:
        return list(_QUICK_PROMPTS_BY_PAGE.get(self._current_page_key, _DEFAULT_QUICK_PROMPTS))

    # ── 机库 ──

    def _ensure_hangars(self) -> None:
        if self._hangars:
            return
        try:
            self._hangars = inventory_manager.get_hangars()
        except Exception:
            log.debug("读取机库列表失败", exc_info=True)
            self._hangars = []

    def _reload_hangars(self) -> None:
        self._hangars = []
        self._ensure_hangars()
        self._hangar_index = max(0, min(len(self._hangars) - 1, self._hangar_index)) if self._hangars else 0
        self.hangarChanged.emit()

    @Slot(int)
    def setHangarIndex(self, index: int) -> None:
        self._ensure_hangars()
        total = len(self._hangars)
        if total == 0:
            return
        clamped = max(0, min(total - 1, int(index)))
        if clamped == self._hangar_index:
            return
        self._hangar_index = clamped
        self.hangarChanged.emit()
        self.refresh()

    def _current_hangar_id(self) -> int | None:
        if not hasattr(self, "_hangars"):
            return int(getattr(self, "_hangar_id", 0) or 0) or None
        self._ensure_hangars()
        if not self._hangars:
            return None
        index = max(0, min(len(self._hangars) - 1, self._hangar_index))
        return int(self._hangars[index].get("id") or 0) or None

    # ── 刷新 ──

    @Slot()
    def ensureLoaded(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        self.refresh()

    @Slot()
    def mark_dirty(self) -> None:
        self._dirty = True

    @Slot()
    @Slot(bool)
    @Slot(bool, bool)
    def refresh(self, force: bool = True, sync: bool = False) -> None:
        if not force and not self._dirty:
            return
        hangar_id = self._current_hangar_id()
        if hangar_id is None:
            self._status_text = "还没有机库，先去「仓库管理」建一个"
            self.statusTextChanged.emit()
            return
        self._refresh_seq += 1
        seq = self._refresh_seq
        self._set_refreshing(True)
        if sync:
            try:
                payload = _compute_panel_snapshot(hangar_id)
            except Exception as exc:
                log.exception("AI 面板刷新失败")
                if seq == self._refresh_seq:
                    self._status_text = f"刷新失败（{type(exc).__name__}），看日志"
                    self._set_refreshing(False)
                    self.statusTextChanged.emit()
                return
            self._on_refresh_succeeded(seq, payload)
            return
        self._refresh_pool.start(_RefreshTask(self, seq, hangar_id))

    @Slot(int, object)
    def _on_refresh_succeeded(self, seq: int, payload: object) -> None:
        if seq != self._refresh_seq or not isinstance(payload, dict):
            return
        self._apply_snapshot(payload)
        self._dirty = False
        self._status_text = ""
        self._set_refreshing(False)
        self.statusTextChanged.emit()

    @Slot(int, str)
    def _on_refresh_failed(self, seq: int, error_text: str) -> None:
        if seq != self._refresh_seq:
            return
        self._status_text = error_text
        self._set_refreshing(False)
        self.statusTextChanged.emit()

    def _apply_snapshot(self, payload: dict[str, Any]) -> None:
        self._appraisal_summary = payload["appraisal_summary"]
        self._appraisal_rows = payload["appraisal_rows"]
        self.appraisalChanged.emit()
        self._startable_rows = payload["startable_rows"]
        self.startableChanged.emit()
        self._blueprint_summary = payload["blueprint_summary"]
        self.blueprintsChanged.emit()
        self._investment_rows = payload["investment_rows"]
        self.investmentChanged.emit()

    # ── 抽屉 ──

    @Slot()
    def toggleDrawer(self) -> None:
        self._set_drawer_expanded(not self._drawer_expanded)

    # ── 对话 ──

    @Slot(str, str)
    def setPageContext(self, page_key: str, page_title: str) -> None:
        key = _sanitize_text(page_key, 40, single_line=True)
        label = _PAGE_CONTEXT_WHITELIST.get(key)
        prev_key = self._current_page_key
        if not label:
            self._current_page_key = ""
            self._page_context = ""
            if prev_key != "":
                self.quickPromptsChanged.emit()
            return
        self._current_page_key = key
        self._page_context = f"{label}（key={key}）"
        if prev_key != key:
            self.quickPromptsChanged.emit()
        if key in _AI_PANEL_PAGE_KEYS and self._dirty:
            self.refresh(force=False)

    @Slot()
    def notifyConfigChanged(self) -> None:
        self._status_text = "" if ai_settings.is_configured() else "还没配置 API Key"
        if not self._ai_brief_updated_at:
            self._ai_brief_mode_label = _detect_ai_brief_mode_label()
        self.configuredChanged.emit()
        self.aiBriefChanged.emit()
        self.statusTextChanged.emit()

    @Slot()
    def openChat(self) -> None:
        self._set_chat_opened(True)
        self._status_text = "" if ai_settings.is_configured() else "还没配置 API Key"
        self.statusTextChanged.emit()

    @Slot()
    def closeChat(self) -> None:
        self._set_chat_opened(False)

    @Slot(str)
    def send(self, text: str) -> None:
        """发一条消息（子线程跑模型，主线程回填）。"""
        content = _sanitize_text(text, MAX_USER_INPUT_CHARS)
        if not content or self._busy:
            return
        config = ai_settings.load_ai_config()
        if not config.configured:
            self._status_text = (
                "还没配置 API Key，点右上角齿轮" if config.requires_api_key else "还没配置本地服务地址，点右上角齿轮"
            )
            self.statusTextChanged.emit()
            return

        image = self._pending_image
        self._append({"role": "user", "text": content, "image": image} if image else {"role": "user", "text": content})
        if image:
            self.clearImage()
        self._tool_steps = []
        self.toolStepsChanged.emit()
        pending = {"role": "assistant", "text": "", "meta": "正在思考…", "pending": True}
        self._messages.append(pending)
        self._message_model.append_message(pending)
        self.messagesChanged.emit()

        self._busy = True
        self.busyChanged.emit()
        history = _history_payload(self._messages)
        self._worker = _ChatWorker(
            config,
            history,
            self,
            page_context=self._page_context,
            context_pills=self._context_pills,
            cached_summary=self._context_summary,
            cached_summary_sig=self._context_summary_sig,
        )
        self._worker.finished_ok.connect(self._on_chat_ok)
        self._worker.failed.connect(self._on_chat_failed)
        self._worker.cancelled.connect(self._on_chat_cancelled)
        self._worker.stream_chunk.connect(self._on_stream_chunk)
        self._worker.progress.connect(self._on_progress)
        self._worker.tool_step.connect(self._on_tool_step)
        self._worker.start()

    @Slot(int)
    def copyMessage(self, index: int) -> None:
        from PySide6.QtGui import QGuiApplication

        if 0 <= index < len(self._messages):
            raw = str(self._messages[index].get("text") or "")
            cb = QGuiApplication.clipboard()
            if cb is not None and raw:
                cb.setText(raw)
                self._status_text = "已复制回答正文"
                self.statusTextChanged.emit()

    @Slot()
    def regenerateLast(self) -> None:
        """重新生成上一条助手回复。"""
        if self._busy or not self._messages:
            return
        last_user_idx = -1
        for i in range(len(self._messages) - 1, -1, -1):
            if self._messages[i].get("role") == "user":
                last_user_idx = i
                break
        if last_user_idx < 0:
            return
        prompt = str(self._messages[last_user_idx].get("text") or "")
        self.editAndResend(last_user_idx, prompt)

    @Slot(int, str)
    def editAndResend(self, index: int, new_text: str) -> None:
        """从指定消息下标截断历史并重新发送。"""
        if self._busy:
            return
        clean = _sanitize_text(new_text, MAX_USER_INPUT_CHARS)
        if not clean or index < 0 or index >= len(self._messages):
            return
        self._context_summary = ""
        self._context_summary_sig = None
        self._messages = self._messages[:index]
        self._message_model.reset_messages(self._messages)
        self.messagesChanged.emit()
        ai_chat_store.truncate_from(index)
        self.send(clean)

    @Slot()
    def cancel(self) -> None:
        if not self._busy or self._worker is None:
            return
        self._worker.cancel()
        self._status_text = "正在中止…"
        self.statusTextChanged.emit()

    def _append(self, message: dict[str, Any]) -> None:
        self._messages.append(message)
        self._message_model.append_message(message)
        overflow = len(self._messages) - ai_chat_store.MAX_MESSAGES
        if overflow > 0:
            del self._messages[:overflow]
            self._message_model.trim_head(overflow)
        self.messagesChanged.emit()
        try:
            ai_chat_store.append_message(message)
            self.sessionsChanged.emit()
        except OSError:
            log.debug("写对话历史失败", exc_info=True)

    @Slot(str, str)
    def _on_stream_chunk(self, reasoning_delta: str, content_delta: str) -> None:
        if self._is_stale_worker():
            return
        """首块零延迟刷出（leading-edge），35ms 窗口内后续突发块合并刷盘（trailing-edge）。"""
        if not self._messages or not self._messages[-1].get("pending"):
            return
        if reasoning_delta:
            self._stream_r_buf.append(reasoning_delta)
        if content_delta:
            self._stream_c_buf.append(content_delta)
        first_content = bool(content_delta) and not str(self._messages[-1].get("text") or "")
        if not self._stream_timer.isActive() or first_content:
            self._flush_stream_buffer()
            self._stream_timer.start()

    @Slot()
    def _flush_stream_buffer(self) -> None:
        if not self._stream_r_buf and not self._stream_c_buf:
            return
        r_piece = "".join(self._stream_r_buf)
        c_piece = "".join(self._stream_c_buf)
        self._stream_r_buf.clear()
        self._stream_c_buf.clear()
        if not self._messages or not self._messages[-1].get("pending"):
            return
        last = dict(self._messages[-1])
        if r_piece:
            last["reasoning"] = str(last.get("reasoning") or "") + r_piece
        if c_piece:
            last["text"] = str(last.get("text") or "") + c_piece
        self._messages[-1] = last
        self._message_model.update_last_pending(reasoning_delta=r_piece, content_delta=c_piece)
        self.messagesChanged.emit()

    @Slot(dict)
    def _on_tool_step(self, step: dict[str, Any]) -> None:
        if self._is_stale_worker():
            return
        name = str(step.get("name") or "")
        status = str(step.get("status") or "")
        updated = list(self._tool_steps)
        if status in ("ok", "error"):
            for i in range(len(updated) - 1, -1, -1):
                if updated[i].get("name") == name and updated[i].get("status") == "running":
                    updated[i] = dict(step)
                    break
            else:
                updated.append(dict(step))
        else:
            updated.append(dict(step))
        self._tool_steps = updated
        self._message_model.update_last_pending(tool_steps=updated)
        self.toolStepsChanged.emit()

    @Slot(str)
    def _on_progress(self, text: str) -> None:
        if self._is_stale_worker():
            return
        self._status_text = text
        self.statusTextChanged.emit()

    @Slot(dict)
    def _on_chat_ok(self, payload: dict[str, Any]) -> None:
        if self._is_stale_worker():
            return
        self._stream_timer.stop()
        self._flush_stream_buffer()
        used = payload.get("used_tools") or []
        dedup_evidence = list(dict.fromkeys(str(t) for t in used if t))
        total_tok = int(payload.get("prompt_tokens") or 0) + int(payload.get("completion_tokens") or 0)
        meta = f"调了 {len(used)} 个工具 · {total_tok} tokens"
        message: dict[str, Any] = {
            "role": "assistant",
            "text": str(payload.get("content") or "（模型没有返回内容）"),
            "meta": meta,
            "evidence": dedup_evidence,
        }
        if self._tool_steps:
            message["tool_steps"] = list(self._tool_steps)
        reasoning = str(payload.get("reasoning") or "").strip()
        if reasoning:
            message["reasoning"] = reasoning
        self._messages = [m for m in self._messages if not m.get("pending")]
        self._message_model.remove_pending()
        self.messagesChanged.emit()
        self._append(message)
        if payload.get("proposal"):
            self._last_proposal = payload["proposal"]
            pid = self._proposal_key(self._last_proposal)
            self._applied_note = "该提案已应用" if self._is_applied(pid) else ""
            self._last_applied_action = {}
            self.proposalChanged.emit()
        self._finish_chat(payload)

    @Slot(dict)
    def _on_chat_cancelled(self, payload: dict[str, Any]) -> None:
        if self._is_stale_worker():
            return
        self._stream_timer.stop()
        self._flush_stream_buffer()
        pending_text = ""
        pending_reasoning = ""
        for msg in reversed(self._messages):
            if msg.get("pending"):
                pending_text = str(msg.get("text") or "")
                pending_reasoning = str(msg.get("reasoning") or "")
                break
        used = payload.get("used_tools") or []
        dedup_evidence = list(dict.fromkeys(str(t) for t in used if t))
        content = str(payload.get("content") or "").strip() or pending_text.strip() or "（已中止生成）"
        meta = f"已中止 · 调了 {len(used)} 个工具" if used else "已中止"
        message: dict[str, Any] = {
            "role": "assistant",
            "text": content,
            "meta": meta,
            "evidence": dedup_evidence,
        }
        reasoning = str(payload.get("reasoning") or "").strip() or pending_reasoning.strip()
        if reasoning:
            message["reasoning"] = reasoning
        self._messages = [m for m in self._messages if not m.get("pending")]
        self._message_model.remove_pending()
        self.messagesChanged.emit()
        self._append(message)
        if payload.get("proposal"):
            self._last_proposal = payload["proposal"]
            pid = self._proposal_key(self._last_proposal)
            self._applied_note = "该提案已应用" if self._is_applied(pid) else ""
            self.proposalChanged.emit()
        self._finish_chat(payload)

    @Slot(str)
    def _on_chat_failed(self, message: str) -> None:
        if self._is_stale_worker():
            return
        self._stream_timer.stop()
        self._flush_stream_buffer()
        self._messages = [m for m in self._messages if not m.get("pending")]
        self._message_model.remove_pending()
        self.messagesChanged.emit()
        self._append({"role": "assistant", "text": message, "meta": "调用失败", "failed": True})
        self._finish_chat(None)

    def _finish_chat(self, payload: dict[str, Any] | None) -> None:
        worker, self._worker = self._worker, None
        if worker is not None:
            self._retire_worker(worker)
        if isinstance(payload, dict) and payload.get("context_summary"):
            self._context_summary = str(payload.get("context_summary") or "")
            sig = payload.get("context_summary_sig")
            if isinstance(sig, tuple) and len(sig) == 2:
                self._context_summary_sig = sig
            self.contextUsageChanged.emit()
        for message in self._messages:
            message.pop("image", None)
        self._busy = False
        self.busyChanged.emit()
        self._status_text = ""
        self.statusTextChanged.emit()
        if payload is not None:
            config = ai_settings.load_ai_config()
            pt = int(payload.get("prompt_tokens") or 0)
            ct = int(payload.get("completion_tokens") or 0)
            cached = int(payload.get("cached_tokens") or 0)
            rtok = int(payload.get("reasoning_tokens") or 0)
            try:
                ai_chat_store.record_usage(
                    prompt_tokens=pt,
                    completion_tokens=ct,
                    cost_cny=(pt / 1e6) * config.price_in + (ct / 1e6) * config.price_out,
                    cached_tokens=cached,
                    reasoning_tokens=rtok,
                )
            except OSError:
                log.debug("写用量失败", exc_info=True)
            self.usageTextChanged.emit()

    def _detach_active_worker(self) -> None:
        """中止并解绑当前在途 worker，避免旧会话迟到信号污染新状态。"""
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.cancel()
            self._retire_worker(worker)
        if self._busy:
            self._busy = False
            self.busyChanged.emit()

    def _is_stale_worker(self) -> bool:
        sender = self.sender()
        return sender is not None and sender is not self._worker

    @Slot()
    def clearHistory(self) -> None:
        """清空当前会话历史：先中止在途生成，并清理提案与状态。"""
        self._detach_active_worker()
        self._stream_timer.stop()
        self._stream_r_buf.clear()
        self._stream_c_buf.clear()
        self._context_summary = ""
        self._context_summary_sig = None
        self._context_banner_dismissed = False
        self._messages = []
        self._message_model.reset_messages([])
        self._last_proposal = {}
        self._applied_note = ""
        self._last_applied_action = {}
        self._tool_steps = []
        self._status_text = ""
        self.messagesChanged.emit()
        self.proposalChanged.emit()
        self.toolStepsChanged.emit()
        self.statusTextChanged.emit()
        ai_chat_store.clear()
        self.sessionsChanged.emit()
