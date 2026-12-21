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
    get_event_bus,
)
from ui_qml.bridge import ai_proposals as _proposals_mod
from ui_qml.bridge import ai_sessions as _sessions_mod
from ui_qml.bridge.ai_brief_controller import AiBriefController
from ui_qml.bridge.ai_chat_controller import AiChatController
from ui_qml.constants import NAV_TREE
from ui_qml.models.chat_message_model import ChatMessageModel
from ui_qml.models.dict_list_model import DictListModel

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
        self._sessions_model = DictListModel(_sessions_mod.list_sessions_safe(), parent=self)
        self._context_pills_model = DictListModel([], parent=self)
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
        self._brief_ctrl_inst: AiBriefController | None = None
        self._chat_ctrl_inst: AiChatController | None = None
        self._subscribe_domain_events()
        unsubs = self._event_unsubs
        self.destroyed.connect(lambda: [u() for u in unsubs])

    @property
    def _brief_ctrl(self) -> AiBriefController:
        ctrl = getattr(self, "_brief_ctrl_inst", None)
        if ctrl is None:
            ctrl = AiBriefController(self)
            self._brief_ctrl_inst = ctrl
        return ctrl

    @property
    def _chat_ctrl(self) -> AiChatController:
        ctrl = getattr(self, "_chat_ctrl_inst", None)
        if ctrl is None:
            ctrl = AiChatController(self)
            self._chat_ctrl_inst = ctrl
        return ctrl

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
        return _proposals_mod.execute_apply_proposal(self, indices, overrides).note

    @Slot(result=str)
    def undoLastProposal(self) -> str:
        """撤销最近一次已应用的提案（删除刚插入的计划或关注项）。"""
        return _proposals_mod.execute_undo_proposal(self).note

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
        return self._chat_ctrl.attach_image(path)

    @Slot(result=bool)
    def hasClipboardImage(self) -> bool:
        return self._chat_ctrl.has_clipboard_image()

    @Slot(result=str)
    def pasteImage(self) -> str:
        return self._chat_ctrl.paste_image()

    @Slot(str, result=str)
    def pickImage(self, parent_hint: str = "") -> str:
        return self._chat_ctrl.pick_image(parent_hint)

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
        self._chat_ctrl.add_context_pill(kind, label, data)

    @Slot(int)
    def removeContextPill(self, index: int) -> None:
        self._chat_ctrl.remove_context_pill(index)

    @Slot()
    def clearContextPills(self) -> None:
        self._chat_ctrl.clear_context_pills()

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
        self._chat_ctrl.ask_with_context(prompt, context_summary)

    @Slot(str)
    def openEvidence(self, tool_name: str) -> None:
        """点击证据芯片跳转到对应业务页面。"""
        page = _route_for_tool(tool_name)
        if page:
            self.navigateRequested.emit(page, {"source": "ai_evidence", "tool": str(tool_name)})  # type: ignore[call-arg]

    @Slot(str)
    def navigateTo(self, page_key: str) -> None:
        key = _sanitize_text(page_key, 40, single_line=True)
        if key in _PAGE_CONTEXT_WHITELIST:
            self.navigateRequested.emit(key, {"source": "ai_action"})  # type: ignore[call-arg]

    # ── 多会话管理 ──

    @Property(list, notify=sessionsChanged)
    def sessions(self) -> list[dict[str, Any]]:
        return _sessions_mod.list_sessions_safe()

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
        return _sessions_mod.create_session_action(self).session_id

    @Slot(str)
    def switchSession(self, session_id: str) -> None:
        _sessions_mod.switch_session_action(self, session_id)

    @Slot(str, str)
    def renameSession(self, session_id: str, title: str) -> None:
        _sessions_mod.rename_session_action(self, session_id, title)

    @Slot(str)
    def deleteSession(self, session_id: str) -> None:
        _sessions_mod.delete_session_action(self, session_id)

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
        self.contextUsageChanged.emit()

    # ── 基础属性 ──

    @Property(QObject, constant=True)
    def messageModel(self) -> ChatMessageModel:
        """增量式消息模型，供 QML ListView O(1) 刷新。"""
        return self._message_model

    @Property(QObject, constant=True)
    def sessionsModel(self) -> DictListModel:
        """增量式多会话模型，供会话标签栏绑定。"""
        return self._sessions_model

    @Property(QObject, constant=True)
    def contextPillsModel(self) -> DictListModel:
        """增量式上下文胶囊模型，避免点击移除时整包重建。"""
        return self._context_pills_model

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
        self._brief_ctrl.refresh_history()

    @Slot()
    def dismissAiBriefError(self) -> None:
        """清除当前 AI 研判错误提示。"""
        self._brief_ctrl.dismiss_error()

    def _get_ai_profile(self) -> dict[str, str]:
        return self._brief_ctrl.get_profile()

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
        self._brief_ctrl.save_profile(capital, focus, risk)

    @Slot(str)
    def generateAiMarketBrief(self, scope: str = "all") -> None:
        self._brief_ctrl.generate_brief(scope)

    @Slot()
    def cancelMarketBrief(self) -> None:
        self._brief_ctrl.cancel_brief()

    @Slot(str)
    def _on_ai_brief_stage(self, stage_text: str) -> None:
        self._brief_ctrl.on_brief_stage(stage_text)

    @Slot()
    def _on_ai_brief_cancelled(self) -> None:
        self._brief_ctrl.on_brief_cancelled()

    @Slot(str)
    def selectAiBriefScope(self, scope: str) -> None:
        self._brief_ctrl.select_scope(scope)

    @Slot(dict)
    def _on_ai_brief_ready(self, payload: dict[str, Any]) -> None:
        self._brief_ctrl.on_brief_ready(payload)

    @Property(bool, notify=inTabQaChanged)
    def inTabQaBusy(self) -> bool:
        return bool(self._in_tab_qa_busy)

    @Property(str, notify=inTabQaChanged)
    def inTabQaQuestion(self) -> str:
        return str(self._in_tab_qa_question)

    @Property("QVariantList", notify=inTabQaChanged)  # type: ignore[arg-type]
    def inTabQaItems(self) -> list[dict[str, Any]]:
        return list(self._in_tab_qa_items)

    @Slot(str, str)
    def askStrategyInTab(self, prompt_text: str, scope: str = "market") -> None:
        self._brief_ctrl.ask_strategy_in_tab(prompt_text, scope)

    @Slot()
    def cancelInTabQa(self) -> None:
        self._brief_ctrl.cancel_in_tab_qa()

    @Slot()
    def _on_in_tab_qa_cancelled(self) -> None:
        self._brief_ctrl.on_in_tab_qa_cancelled()

    @Slot(dict)
    def _on_in_tab_qa_ready(self, payload: dict[str, Any]) -> None:
        self._brief_ctrl.on_in_tab_qa_ready(payload)

    @Slot(int, str, float, float)
    def proposeWatchlistFromCard(
        self, type_id: int, item_name: str, buy_line: float = 0.0, sell_line: float = 0.0
    ) -> None:
        """从 AI 研判卡片一键生成关注预警提案并打开右侧抽屉待用户确认（AI 严格只读）。"""
        _proposals_mod.execute_propose_watchlist_from_card(self, type_id, item_name, buy_line, sell_line)

    @Slot(int, str, int)
    def proposeBuildFromCard(self, type_id: int, item_name: str, runs: int = 1) -> None:
        """从 AI 研判卡片一键生成制造计划提案并打开右侧抽屉待用户确认（AI 严格只读）。"""
        _proposals_mod.execute_propose_build_from_card(self, type_id, item_name, runs)

    @Slot()
    def clearInTabQa(self) -> None:
        self._in_tab_qa_items = []
        self.inTabQaChanged.emit()

    @Slot(str, str)
    def continueInDrawer(self, question: str, answer: str) -> None:
        self._brief_ctrl.continue_in_drawer(question, answer)

    @Slot(str)
    def askStrategyPrompt(self, prompt_text: str) -> None:
        self._brief_ctrl.ask_strategy_prompt(prompt_text)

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
        self._chat_ctrl.send(text)

    @Slot(int)
    def copyMessage(self, index: int) -> None:
        self._chat_ctrl.copy_message(index)

    @Slot()
    def regenerateLast(self) -> None:
        """重新生成上一条助手回复。"""
        self._chat_ctrl.regenerate_last()

    @Slot(int, str)
    def editAndResend(self, index: int, new_text: str) -> None:
        """从指定消息下标截断历史并重新发送。"""
        self._chat_ctrl.edit_and_resend(index, new_text)

    @Slot()
    def cancel(self) -> None:
        if not self._busy or self._worker is None:
            return
        self._worker.cancel()
        self._status_text = "正在中止…"
        self.statusTextChanged.emit()

    def _append(self, message: dict[str, Any]) -> None:
        self._chat_ctrl.append_message(message)

    @Slot(str, str)
    def _on_stream_chunk(self, reasoning_delta: str, content_delta: str) -> None:
        self._chat_ctrl.on_stream_chunk(reasoning_delta, content_delta)

    @Slot()
    def _flush_stream_buffer(self) -> None:
        self._chat_ctrl.flush_stream_buffer()

    @Slot(dict)
    def _on_tool_step(self, step: dict[str, Any]) -> None:
        self._chat_ctrl.on_tool_step(step)

    @Slot(str)
    def _on_progress(self, text: str) -> None:
        if self._is_stale_worker():
            return
        self._status_text = text
        self.statusTextChanged.emit()

    @Slot(dict)
    def _on_chat_ok(self, payload: dict[str, Any]) -> None:
        self._chat_ctrl.on_chat_ok(payload)

    @Slot(dict)
    def _on_chat_cancelled(self, payload: dict[str, Any]) -> None:
        self._chat_ctrl.on_chat_cancelled(payload)

    @Slot(str)
    def _on_chat_failed(self, message: str) -> None:
        self._chat_ctrl.on_chat_failed(message)

    def _finish_chat(self, payload: dict[str, Any] | None) -> None:
        self._chat_ctrl.finish_chat(payload)

    def _detach_active_worker(self) -> None:
        """中止并解绑当前在途 worker，避免旧会话迟到信号污染新状态。"""
        worker, self._worker = self._worker, None
        self._stream_timer.stop()
        self._stream_r_buf.clear()
        self._stream_c_buf.clear()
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
        self._chat_ctrl.clear_history()
