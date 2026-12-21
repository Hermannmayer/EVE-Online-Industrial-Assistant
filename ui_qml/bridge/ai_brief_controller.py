"""AI 市场简报、交易画像与页内策略追问控制器（由 AiBridge 组合委托）。"""

from __future__ import annotations

import weakref
from typing import TYPE_CHECKING, Any

from services.ai_brief_service import (
    _compute_ai_brief_history_stats,
    _detect_ai_brief_mode_label,
    _load_ai_brief_history,
    _load_ai_trading_profile,
    _normalize_profile_capital,
    _normalize_profile_focus,
    _normalize_profile_risk,
    _save_ai_trading_profile,
)

MAX_USER_INPUT_CHARS = 4000

if TYPE_CHECKING:
    from ui_qml.bridge.ai_bridge import AiBridge


def _sanitize(text: str, max_len: int) -> str:
    raw = str(text or "")
    cleaned = "".join(ch for ch in raw if ch >= " " or ch in ("\n", "\t")).strip()
    return cleaned[:max_len]


class AiBriefController:
    """封装 AiBridge 中的市场研判简报、用户画像与页内策略追问流程。"""

    def __init__(self, bridge: AiBridge) -> None:
        self._bridge_ref: weakref.ReferenceType[AiBridge] = weakref.ref(bridge)

    @property
    def _b(self) -> AiBridge:
        bridge = self._bridge_ref()
        if bridge is None:
            raise RuntimeError("AiBridge 已销毁")
        return bridge

    def refresh_history(self) -> None:
        b = self._b
        b._ai_brief_history = _load_ai_brief_history()
        b._ai_brief_history_stats = _compute_ai_brief_history_stats(b._ai_brief_history)
        b.aiBriefHistoryChanged.emit()
        b.aiBriefChanged.emit()

    def dismiss_error(self) -> None:
        b = self._b
        cached = b._ai_briefs_by_scope.get(b._ai_brief_scope)
        had_cached_err = isinstance(cached, dict) and bool(cached.get("error"))
        if not b._ai_brief_error and not had_cached_err:
            return
        b._ai_brief_error = ""
        if isinstance(cached, dict):
            cached["error"] = ""
        b.aiBriefChanged.emit()

    def get_profile(self) -> dict[str, str]:
        b = self._b
        if b._ai_profile is None:
            b._ai_profile = _load_ai_trading_profile()
        return b._ai_profile

    def save_profile(self, capital: str, focus: str, risk: str) -> None:
        b = self._b
        cap = _normalize_profile_capital(capital)
        foc = _normalize_profile_focus(focus)
        rsk = _normalize_profile_risk(risk)
        b._ai_profile = {"capital": cap, "focus": foc, "risk": rsk}
        _save_ai_trading_profile(cap, foc, rsk)
        b.aiProfileChanged.emit()

    def generate_brief(self, scope: str = "all") -> None:
        b = self._b
        if b._ai_brief_busy:
            return
        sc = str(scope or "all").strip() or "all"
        b._ai_brief_scope = sc
        b._ai_brief_busy = True
        b._ai_brief_stage = "正在采集市场快照…"
        b._ai_brief_error = ""
        b.aiBriefChanged.emit()

        prev_entry = b._ai_briefs_by_scope.get(sc) or {}
        prev_cards = list(prev_entry.get("cards") or [])
        from ui_qml.bridge import ai_bridge as _ab

        worker = _ab._AiBriefWorker(sc, b, profile=self.get_profile(), prev_cards=prev_cards)
        b._ai_brief_worker = worker
        worker.progress_stage.connect(b._on_ai_brief_stage)
        worker.cancelled.connect(b._on_ai_brief_cancelled)
        worker.finished_ok.connect(b._on_ai_brief_ready)
        worker.start()

    def cancel_brief(self) -> None:
        b = self._b
        worker, b._ai_brief_worker = b._ai_brief_worker, None
        if worker is not None:
            worker.cancel()
            if worker.isRunning():
                b._retire_worker(worker)
            else:
                worker.deleteLater()
        if b._ai_brief_busy or b._ai_brief_stage:
            b._ai_brief_busy = False
            b._ai_brief_stage = ""
            b.aiBriefChanged.emit()

    def on_brief_stage(self, stage_text: str) -> None:
        b = self._b
        sender = b.sender()
        if sender is not None and sender is not b._ai_brief_worker:
            return
        b._ai_brief_stage = str(stage_text or "")
        b.aiBriefChanged.emit()

    def on_brief_cancelled(self) -> None:
        b = self._b
        worker = b.sender()
        if worker is not None and worker is not b._ai_brief_worker:
            return
        if worker is b._ai_brief_worker:
            b._ai_brief_worker = None
            if worker is not None:
                b._retire_worker(worker)
        if b._ai_brief_busy or b._ai_brief_stage:
            b._ai_brief_busy = False
            b._ai_brief_stage = ""
            b.aiBriefChanged.emit()

    def select_scope(self, scope: str) -> None:
        b = self._b
        sc = str(scope or "market").strip() or "market"
        b._ai_brief_scope = sc
        cached = b._ai_briefs_by_scope.get(sc)
        if isinstance(cached, dict):
            b._ai_brief_updated_at = str(cached.get("updated_at") or "")
            b._ai_brief_summary = list(cached.get("summary") or [])
            b._ai_brief_cards = list(cached.get("cards") or [])
            b._ai_brief_mode_label = str(cached.get("mode_label") or _detect_ai_brief_mode_label())
            b._ai_brief_error = str(cached.get("error") or "")
        else:
            b._ai_brief_updated_at = ""
            b._ai_brief_summary = []
            b._ai_brief_cards = []
            b._ai_brief_mode_label = _detect_ai_brief_mode_label()
            b._ai_brief_error = ""
        b.aiBriefChanged.emit()

    def on_brief_ready(self, payload: dict[str, Any]) -> None:
        b = self._b
        sender = b.sender()
        if sender is not None and sender is not b._ai_brief_worker:
            return
        worker, b._ai_brief_worker = b._ai_brief_worker, None
        if worker is not None:
            b._retire_worker(worker)
        b._ai_brief_busy = False
        b._ai_brief_stage = ""
        sc = str(payload.get("scope") or b._ai_brief_scope)
        entry = {
            "scope": sc,
            "updated_at": str(payload.get("updated_at") or ""),
            "summary": list(payload.get("summary") or []),
            "cards": list(payload.get("cards") or []),
            "mode_label": str(payload.get("mode_label") or _detect_ai_brief_mode_label()),
            "error": str(payload.get("error") or ""),
        }
        b._ai_briefs_by_scope[sc] = entry
        if sc == b._ai_brief_scope:
            b._ai_brief_updated_at = str(entry["updated_at"])
            b._ai_brief_summary = list(entry["summary"])
            b._ai_brief_cards = list(entry["cards"])
            b._ai_brief_mode_label = str(entry["mode_label"])
            b._ai_brief_error = str(entry["error"])
        if "history" in payload and isinstance(payload["history"], list):
            b._ai_brief_history = list(payload["history"])
            stats = payload.get("history_stats")
            b._ai_brief_history_stats = (
                dict(stats) if isinstance(stats, dict) else _compute_ai_brief_history_stats(b._ai_brief_history)
            )
            b.aiBriefHistoryChanged.emit()
        if int(payload.get("prompt_tokens") or 0) > 0 or int(payload.get("completion_tokens") or 0) > 0:
            b.usageTextChanged.emit()
        b.aiBriefChanged.emit()

    def ask_strategy_in_tab(self, prompt_text: str, scope: str = "market") -> None:
        b = self._b
        clean = _sanitize(prompt_text, MAX_USER_INPUT_CHARS)
        if not clean or b._in_tab_qa_busy:
            return
        b._in_tab_qa_busy = True
        b._in_tab_qa_question = clean
        b.inTabQaChanged.emit()
        b._in_tab_qa_cancelled = False
        from ui_qml.bridge import ai_bridge as _ab

        worker = _ab._AiInTabQaWorker(clean, scope or b._ai_brief_scope, b, profile=self.get_profile())
        b._in_tab_qa_worker = worker
        worker.finished_ok.connect(b._on_in_tab_qa_ready)
        worker.cancelled.connect(b._on_in_tab_qa_cancelled)
        worker.start()

    def cancel_in_tab_qa(self) -> None:
        b = self._b
        b._in_tab_qa_cancelled = True
        worker, b._in_tab_qa_worker = b._in_tab_qa_worker, None
        if worker is not None:
            worker.cancel()
            if worker.isRunning():
                b._retire_worker(worker)
            else:
                worker.deleteLater()
        if b._in_tab_qa_busy:
            b._in_tab_qa_busy = False
            b._in_tab_qa_question = ""
            b.inTabQaChanged.emit()

    def on_in_tab_qa_cancelled(self) -> None:
        b = self._b
        sender = b.sender()
        if sender is not None and sender is not b._in_tab_qa_worker:
            return
        worker, b._in_tab_qa_worker = b._in_tab_qa_worker, None
        if worker is not None:
            b._retire_worker(worker)
        b._in_tab_qa_busy = False
        b._in_tab_qa_question = ""
        b.inTabQaChanged.emit()

    def on_in_tab_qa_ready(self, payload: dict[str, Any]) -> None:
        b = self._b
        sender = b.sender()
        if sender is not None and sender is not b._in_tab_qa_worker:
            return
        worker, b._in_tab_qa_worker = b._in_tab_qa_worker, None
        if worker is not None:
            b._retire_worker(worker)
        if b._in_tab_qa_cancelled:
            b._in_tab_qa_busy = False
            b._in_tab_qa_question = ""
            b.inTabQaChanged.emit()
            return
        b._in_tab_qa_busy = False
        b._in_tab_qa_question = ""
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
        b._in_tab_qa_items = [item] + b._in_tab_qa_items[:9]
        if int(payload.get("prompt_tokens") or 0) > 0 or int(payload.get("completion_tokens") or 0) > 0:
            b.usageTextChanged.emit()
        b.inTabQaChanged.emit()

    def continue_in_drawer(self, question: str, answer: str) -> None:
        b = self._b
        if b._busy:
            b.openChat()
            return
        clean_q = _sanitize(question, MAX_USER_INPUT_CHARS)
        clean_a = str(answer or "").strip()
        if not clean_q and not clean_a:
            return
        if clean_q:
            b._append({"role": "user", "text": clean_q, "reasoning": "", "pending": False, "image": ""})
        if clean_a:
            b._append({"role": "assistant", "text": clean_a, "reasoning": "", "pending": False, "image": ""})
        if not b._chat_opened:
            b.openChat()
        else:
            b.openChatRequested.emit()

    def ask_strategy_prompt(self, prompt_text: str) -> None:
        b = self._b
        clean = _sanitize(prompt_text, MAX_USER_INPUT_CHARS)
        if not clean:
            return
        if not b._chat_opened:
            b.openChat()
        b.send(clean)
