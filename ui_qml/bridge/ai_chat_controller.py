"""AI 对话流式发送、图片附件与跨页上下文胶囊控制器（由 AiBridge 组合委托）。"""

from __future__ import annotations

import weakref
from typing import TYPE_CHECKING, Any

from core.logger import log
from services import ai_chat_store, ai_settings
from ui_qml.bridge import ai_sessions as _sessions_mod
from ui_qml.workers.ai_workers import _history_payload

MAX_USER_INPUT_CHARS = 4000
MAX_PAGE_CONTEXT_CHARS = 240

if TYPE_CHECKING:
    from ui_qml.bridge.ai_bridge import AiBridge


def _sanitize_text(text: str, max_len: int, *, single_line: bool = False) -> str:
    raw = str(text or "")
    cleaned = "".join(ch for ch in raw if ch >= " " or ch in ("\n", "\t"))
    if single_line:
        cleaned = " ".join(cleaned.split())
    else:
        cleaned = cleaned.strip()
    return cleaned[:max_len]


class AiChatController:
    """封装 AiBridge 的聊天收发、流式缓冲、图片附件与跨页上下文胶囊逻辑。"""

    def __init__(self, bridge: AiBridge) -> None:
        self._bridge_ref: weakref.ReferenceType[AiBridge] = weakref.ref(bridge)

    @property
    def _b(self) -> AiBridge:
        bridge = self._bridge_ref()
        if bridge is None:
            raise RuntimeError("AiBridge 已销毁")
        return bridge

    # ── 图片附件 ──

    def attach_image(self, path: str) -> str:
        from services import ai_image
        from ui_qml.ai_image_codec import install_qt_image_encoder

        install_qt_image_encoder()
        b = self._b
        if not ai_settings.load_ai_config().supports_image:
            return "当前模型未开启图片输入：系统设置 → AI → 勾选「支持图片」，或换一个多模态模型"
        url = ai_image.from_file(path or "")
        if not url:
            return "这张图片读不了（格式不支持，或超过 10 MB / 1600 万像素）"
        b._pending_image = url
        b._pending_image_path = path
        b.pendingImageChanged.emit()
        return ""

    def has_clipboard_image(self) -> bool:
        from PySide6.QtGui import QGuiApplication

        clipboard = QGuiApplication.clipboard()
        if clipboard is None:
            return False
        image = clipboard.image()
        return bool(image is not None and not image.isNull())

    def paste_image(self) -> str:
        from PySide6.QtCore import QBuffer, QIODevice
        from PySide6.QtGui import QGuiApplication

        from services import ai_image
        from ui_qml.ai_image_codec import install_qt_image_encoder

        install_qt_image_encoder()
        b = self._b
        if not ai_settings.load_ai_config().supports_image:
            message = "当前模型未开启图片输入：系统设置 → AI → 勾选「支持图片」"
            b._status_text = message
            b.statusTextChanged.emit()
            return message
        clipboard = QGuiApplication.clipboard()
        image = clipboard.image() if clipboard is not None else None
        if image is None or image.isNull():
            message = "剪贴板里没有图片"
            b._status_text = message
            b.statusTextChanged.emit()
            return message
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, b"PNG")
        url = ai_image.from_bytes(bytes(buffer.data().data()))
        if not url:
            message = "这张图片读不了（超过 10 MB / 1600 万像素）"
            b._status_text = message
            b.statusTextChanged.emit()
            return message
        b._pending_image = url
        b._pending_image_path = ""
        b.pendingImageChanged.emit()
        b._status_text = "已从剪贴板附图"
        b.statusTextChanged.emit()
        return ""

    def pick_image(self, parent_hint: str = "") -> str:
        from PySide6.QtWidgets import QApplication

        from ui_qml.file_dialogs import get_open_filename

        b = self._b
        parent = QApplication.activeWindow()
        path = get_open_filename(parent, "选择要发给 AI 的图片", "图片 (*.png *.jpg *.jpeg *.webp *.gif)")
        if not path:
            return ""
        error = b.attachImage(path)
        if error:
            b._status_text = error
            b.statusTextChanged.emit()
            return error
        b._status_text = ""
        b.statusTextChanged.emit()
        return ""

    # ── 上下文胶囊 ──

    def add_context_pill(self, kind: str, label: str, data: dict[str, Any]) -> None:
        b = self._b
        clean_label = _sanitize_text(label, 80, single_line=True)
        if not clean_label:
            return
        pill = {
            "kind": _sanitize_text(kind or "item", 32, single_line=True),
            "label": clean_label,
            "data": dict(data or {}),
        }
        for existing in b._context_pills:
            if existing["kind"] == pill["kind"] and existing["label"] == pill["label"]:
                return
        b._context_pills = [*b._context_pills[-7:], pill]
        b._context_pills_model.set_items(b._context_pills)
        b.contextPillsChanged.emit()

    def remove_context_pill(self, index: int) -> None:
        b = self._b
        if 0 <= index < len(b._context_pills):
            b._context_pills = [p for i, p in enumerate(b._context_pills) if i != index]
            b._context_pills_model.set_items(b._context_pills)
            b.contextPillsChanged.emit()

    def clear_context_pills(self) -> None:
        b = self._b
        if b._context_pills:
            b._context_pills = []
            b._context_pills_model.clear()
            b.contextPillsChanged.emit()

    def ask_with_context(self, prompt: str, context_summary: str = "") -> None:
        b = self._b
        clean_prompt = _sanitize_text(prompt, MAX_USER_INPUT_CHARS)
        clean_context = _sanitize_text(context_summary, MAX_PAGE_CONTEXT_CHARS, single_line=True)
        if clean_context:
            base = b._page_context.split(" | ")[0] if b._page_context else ""
            combined = f"{base} | {clean_context}" if (base and base not in clean_context) else clean_context
            b._page_context = _sanitize_text(combined, MAX_PAGE_CONTEXT_CHARS, single_line=True)
        b.openChat()
        b.openChatRequested.emit()
        if clean_prompt:
            if b._busy:
                b._status_text = "AI 正在回复中，请稍候或先点「停止」再提问"
                b.statusTextChanged.emit()
                return
            message = (
                _sanitize_text(f"[当前大盘上下文] {clean_context}\n{clean_prompt}", MAX_USER_INPUT_CHARS)
                if clean_context
                else clean_prompt
            )
            b.send(message)

    # ── 对话收发与流式处理 ──

    def send(self, text: str) -> None:
        b = self._b
        content = _sanitize_text(text, MAX_USER_INPUT_CHARS)
        if not content or b._busy:
            return
        config = ai_settings.load_ai_config()
        if not config.configured:
            b._status_text = (
                "还没配置 API Key，点右上角齿轮" if config.requires_api_key else "还没配置本地服务地址，点右上角齿轮"
            )
            b.statusTextChanged.emit()
            return

        image = b._pending_image
        b._append({"role": "user", "text": content, "image": image} if image else {"role": "user", "text": content})
        if image:
            b.clearImage()
        b._tool_steps = []
        b.toolStepsChanged.emit()
        pending = {"role": "assistant", "text": "", "meta": "正在思考…", "pending": True}
        b._messages.append(pending)
        b._message_model.append_message(pending)
        b.messagesChanged.emit()

        b._busy = True
        b.busyChanged.emit()
        history = _history_payload(b._messages)
        from ui_qml.bridge import ai_bridge as _ab

        b._worker = _ab._ChatWorker(
            config,
            history,
            b,
            page_context=b._page_context,
            context_pills=b._context_pills,
            cached_summary=b._context_summary,
            cached_summary_sig=b._context_summary_sig,
        )
        b._worker.finished_ok.connect(b._on_chat_ok)
        b._worker.failed.connect(b._on_chat_failed)
        b._worker.cancelled.connect(b._on_chat_cancelled)
        b._worker.stream_chunk.connect(b._on_stream_chunk)
        b._worker.progress.connect(b._on_progress)
        b._worker.tool_step.connect(b._on_tool_step)
        b._worker.start()

    def copy_message(self, index: int) -> None:
        from PySide6.QtGui import QGuiApplication

        b = self._b
        if 0 <= index < len(b._messages):
            raw = str(b._messages[index].get("text") or "")
            cb = QGuiApplication.clipboard()
            if cb is not None and raw:
                cb.setText(raw)
                b._status_text = "已复制回答正文"
                b.statusTextChanged.emit()

    def regenerate_last(self) -> None:
        b = self._b
        if b._busy or not b._messages:
            return
        last_user_idx = -1
        for i in range(len(b._messages) - 1, -1, -1):
            if b._messages[i].get("role") == "user":
                last_user_idx = i
                break
        if last_user_idx < 0:
            return
        prompt = str(b._messages[last_user_idx].get("text") or "")
        b.editAndResend(last_user_idx, prompt)

    def edit_and_resend(self, index: int, new_text: str) -> None:
        b = self._b
        if b._busy:
            return
        clean = _sanitize_text(new_text, MAX_USER_INPUT_CHARS)
        if not clean or index < 0 or index >= len(b._messages):
            return
        b._context_summary = ""
        b._context_summary_sig = None
        b._messages = b._messages[:index]
        b._message_model.reset_messages(b._messages)
        b.messagesChanged.emit()
        ai_chat_store.truncate_from(index)
        b.send(clean)

    def append_message(self, message: dict[str, Any]) -> None:
        b = self._b
        b._messages.append(message)
        b._message_model.append_message(message)
        overflow = len(b._messages) - ai_chat_store.MAX_MESSAGES
        if overflow > 0:
            del b._messages[:overflow]
            b._message_model.trim_head(overflow)
        b.messagesChanged.emit()
        try:
            ai_chat_store.append_message(message)
            _sessions_mod.sync_sessions_model(b._sessions_model)
            b.sessionsChanged.emit()
        except OSError:
            log.debug("写对话历史失败", exc_info=True)

    def on_stream_chunk(self, reasoning_delta: str, content_delta: str) -> None:
        b = self._b
        if b._is_stale_worker():
            return
        if not b._messages or not b._messages[-1].get("pending"):
            return
        if reasoning_delta:
            b._stream_r_buf.append(reasoning_delta)
        if content_delta:
            b._stream_c_buf.append(content_delta)
        first_content = bool(content_delta) and not str(b._messages[-1].get("text") or "")
        if not b._stream_timer.isActive() or first_content:
            self.flush_stream_buffer()
            b._stream_timer.start()

    def flush_stream_buffer(self) -> None:
        b = self._b
        if not b._stream_r_buf and not b._stream_c_buf:
            return
        r_piece = "".join(b._stream_r_buf)
        c_piece = "".join(b._stream_c_buf)
        b._stream_r_buf.clear()
        b._stream_c_buf.clear()
        if not b._messages or not b._messages[-1].get("pending"):
            return
        last = dict(b._messages[-1])
        if r_piece:
            last["reasoning"] = str(last.get("reasoning") or "") + r_piece
        if c_piece:
            last["text"] = str(last.get("text") or "") + c_piece
        b._messages[-1] = last
        b._message_model.update_last_pending(reasoning_delta=r_piece, content_delta=c_piece)
        b.messagesChanged.emit()

    def on_tool_step(self, step: dict[str, Any]) -> None:
        b = self._b
        if b._is_stale_worker():
            return
        name = str(step.get("name") or "")
        status = str(step.get("status") or "")
        updated = list(b._tool_steps)
        if status in ("ok", "error"):
            for i in range(len(updated) - 1, -1, -1):
                if updated[i].get("name") == name and updated[i].get("status") == "running":
                    updated[i] = dict(step)
                    break
            else:
                updated.append(dict(step))
        else:
            updated.append(dict(step))
        b._tool_steps = updated
        b._message_model.update_last_pending(tool_steps=updated)
        b.toolStepsChanged.emit()

    def on_chat_ok(self, payload: dict[str, Any]) -> None:
        b = self._b
        if b._is_stale_worker():
            return
        b._stream_timer.stop()
        self.flush_stream_buffer()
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
        if b._tool_steps:
            message["tool_steps"] = list(b._tool_steps)
        reasoning = str(payload.get("reasoning") or "").strip()
        if reasoning:
            message["reasoning"] = reasoning
        b._messages = [m for m in b._messages if not m.get("pending")]
        b._message_model.remove_pending()
        b.messagesChanged.emit()
        b._append(message)
        if payload.get("proposal"):
            b._last_proposal = payload["proposal"]
            pid = b._proposal_key(b._last_proposal)
            b._applied_note = "该提案已应用" if b._is_applied(pid) else ""
            b._last_applied_action = {}
            b.proposalChanged.emit()
        self.finish_chat(payload)

    def on_chat_cancelled(self, payload: dict[str, Any]) -> None:
        b = self._b
        if b._is_stale_worker():
            return
        b._stream_timer.stop()
        self.flush_stream_buffer()
        pending_text = ""
        pending_reasoning = ""
        for msg in reversed(b._messages):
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
        b._messages = [m for m in b._messages if not m.get("pending")]
        b._message_model.remove_pending()
        b.messagesChanged.emit()
        b._append(message)
        if payload.get("proposal"):
            b._last_proposal = payload["proposal"]
            pid = b._proposal_key(b._last_proposal)
            b._applied_note = "该提案已应用" if b._is_applied(pid) else ""
            b.proposalChanged.emit()
        self.finish_chat(payload)

    def on_chat_failed(self, message: str) -> None:
        b = self._b
        if b._is_stale_worker():
            return
        b._stream_timer.stop()
        self.flush_stream_buffer()
        b._messages = [m for m in b._messages if not m.get("pending")]
        b._message_model.remove_pending()
        b.messagesChanged.emit()
        b._append({"role": "assistant", "text": message, "meta": "调用失败", "failed": True})
        self.finish_chat(None)

    def finish_chat(self, payload: dict[str, Any] | None) -> None:
        b = self._b
        worker, b._worker = b._worker, None
        if worker is not None:
            b._retire_worker(worker)
        if isinstance(payload, dict) and payload.get("context_summary"):
            b._context_summary = str(payload.get("context_summary") or "")
            sig = payload.get("context_summary_sig")
            if isinstance(sig, tuple) and len(sig) == 2:
                b._context_summary_sig = sig
            b.contextUsageChanged.emit()
        for message in b._messages:
            message.pop("image", None)
        b._busy = False
        b.busyChanged.emit()
        b._status_text = ""
        b.statusTextChanged.emit()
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
            b.usageTextChanged.emit()

    def clear_history(self) -> None:
        b = self._b
        b._detach_active_worker()
        b._stream_timer.stop()
        b._stream_r_buf.clear()
        b._stream_c_buf.clear()
        b._context_summary = ""
        b._context_summary_sig = None
        b._context_banner_dismissed = False
        b._messages = []
        b._message_model.reset_messages([])
        b._last_proposal = {}
        b._applied_note = ""
        b._last_applied_action = {}
        b._tool_steps = []
        b._status_text = ""
        b.messagesChanged.emit()
        b.proposalChanged.emit()
        b.toolStepsChanged.emit()
        b.statusTextChanged.emit()
        ai_chat_store.clear()
        _sessions_mod.sync_sessions_model(b._sessions_model)
        b.sessionsChanged.emit()
