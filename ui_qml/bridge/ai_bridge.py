"""AI 桥：QML 与 AI 服务层之间的唯一通道，在 shell_window.py 注册为全局 context property `ai`。

四个页面共用同一实例，以共享「当前机库」上下文。
LLM 调用在子线程（`_ChatWorker`）跑函数调用循环，结果用信号回主线程更新属性。本桥不提供写操作。
"""

from __future__ import annotations

import json
from typing import Any

from PySide6.QtCore import Property, QObject, QThread, Signal, Slot

from core.logger import log
from domain.ai_metrics import appraise
from services import ai_chat_store, ai_settings, inventory_manager
from services.ai_client import AiClient, AiClientError
from services.ai_tools import SYSTEM_PROMPT, tool_schemas
from services.ai_tools import call as call_tool

__all__ = ["AiBridge"]

#: 函数调用最多几轮（防死循环）
MAX_TOOL_ROUNDS = 6

#: 工具结果进 prompt 前的截断长度（字符）—— 防单次结果撑爆上下文
MAX_TOOL_RESULT_CHARS = 8000


class _ChatWorker(QThread):
    """在子线程里跑「模型 → 工具 → 模型」的循环。"""

    finished_ok = Signal(dict)
    failed = Signal(str)

    def __init__(self, config: ai_settings.AiConfig, history: list[dict[str, Any]], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._config = config
        self._history = history

    def run(self) -> None:
        client = AiClient(self._config)
        messages: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}, *self._history]
        used: list[str] = []
        prompt_tokens = 0
        completion_tokens = 0
        try:
            for _ in range(MAX_TOOL_ROUNDS):
                response = client.chat(messages, tools=tool_schemas())
                prompt_tokens += response.usage.prompt_tokens
                completion_tokens += response.usage.completion_tokens
                if not response.tool_calls:
                    self.finished_ok.emit(
                        {
                            "content": response.content.strip(),
                            "used_tools": used,
                            "prompt_tokens": prompt_tokens,
                            "completion_tokens": completion_tokens,
                        }
                    )
                    return
                messages.append(
                    {
                        "role": "assistant",
                        "content": response.content or "",
                        "tool_calls": response.tool_calls,
                    }
                )
                for tool_call in response.tool_calls:
                    name, args = _parse_tool_call(tool_call)
                    used.append(name)
                    result = call_tool(name, args)
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": str((tool_call or {}).get("id") or ""),
                            "content": json.dumps(result, ensure_ascii=False)[:MAX_TOOL_RESULT_CHARS],
                        }
                    )
            self.failed.emit(f"工具调用超过 {MAX_TOOL_ROUNDS} 轮，已中断")
        except AiClientError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            log.exception("AI 对话线程异常")
            self.failed.emit(f"内部错误（{type(exc).__name__}）")


def _parse_tool_call(tool_call: Any) -> tuple[str, dict[str, Any]]:
    """容错解析 `tool_calls[i]`：字段缺失时回空，不让一条脏数据打断整轮。"""
    if not isinstance(tool_call, dict):
        return "", {}
    function = tool_call.get("function") or {}
    name = str(function.get("name") or "")
    raw_args = function.get("arguments")
    if isinstance(raw_args, dict):
        return name, dict(raw_args)
    try:
        parsed = json.loads(raw_args) if raw_args else {}
    except (TypeError, ValueError):
        log.warning("工具参数不是合法 JSON：%s", raw_args)
        return name, {}
    return name, dict(parsed) if isinstance(parsed, dict) else {}


class AiBridge(QObject):
    """AI 面板 + 对话的全局面。"""

    chatOpenedChanged = Signal()
    settingsOpenChanged = Signal()
    configuredChanged = Signal()
    busyChanged = Signal()
    statusTextChanged = Signal()
    usageTextChanged = Signal()
    messagesChanged = Signal()
    hangarChanged = Signal()
    appraisalChanged = Signal()
    startableChanged = Signal()
    blueprintsChanged = Signal()
    investmentChanged = Signal()
    drawerChanged = Signal()

    def __init__(self, shell: object | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._shell = shell
        self._chat_opened = False
        self._settings_open = False
        self._busy = False
        self._status_text = ""
        self._messages: list[dict[str, Any]] = []
        self._hangars: list[dict[str, Any]] = []
        self._hangar_index = 0
        self._drawer_expanded = False
        self._appraisal_summary: list[dict[str, Any]] = []
        self._appraisal_rows: list[dict[str, Any]] = []
        self._startable_rows: list[dict[str, Any]] = []
        self._blueprint_summary: dict[str, Any] = {}
        self._investment_rows: list[dict[str, Any]] = []
        self._worker: _ChatWorker | None = None
        self._loaded = False

    # ── 属性 ──

    @Property(bool, notify=settingsOpenChanged)
    def settingsOpen(self) -> bool:
        return self._settings_open

    @settingsOpen.setter
    def settingsOpen(self, value: bool) -> None:
        if bool(value) != self._settings_open:
            self._settings_open = bool(value)
            self.settingsOpenChanged.emit()

    @Property(bool, notify=chatOpenedChanged)
    def chatOpened(self) -> bool:
        return self._chat_opened

    @chatOpened.setter
    def chatOpened(self, value: bool) -> None:
        if bool(value) != self._chat_opened:
            self._chat_opened = bool(value)
            self.chatOpenedChanged.emit()

    @Property(bool, notify=configuredChanged)
    def configured(self) -> bool:
        return ai_settings.is_configured()

    @Property(bool, notify=busyChanged)
    def busy(self) -> bool:
        return self._busy

    @Property(str, notify=statusTextChanged)
    def statusText(self) -> str:
        return self._status_text

    @Property(str, notify=usageTextChanged)
    def usageText(self) -> str:
        return ai_chat_store.usage_text()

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

    @drawerExpanded.setter
    def drawerExpanded(self, value: bool) -> None:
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

    @Property("QVariantMap", notify=blueprintsChanged)
    def blueprintSummary(self) -> dict[str, Any]:
        return self._blueprint_summary

    @Property(list, notify=investmentChanged)
    def investmentRows(self) -> list[dict[str, Any]]:
        return self._investment_rows

    # ── 机库 ──

    def _ensure_hangars(self) -> None:
        if self._hangars:
            return
        try:
            self._hangars = inventory_manager.get_hangars()
        except Exception:
            log.debug("读取机库列表失败", exc_info=True)
            self._hangars = []

    @Slot(int)
    def setHangarIndex(self, index: int) -> None:
        total = len(self.hangarNames)
        if total == 0:
            return
        clamped = max(0, min(total - 1, int(index)))
        if clamped == self._hangar_index:
            return
        self._hangar_index = clamped
        self.hangarChanged.emit()
        self.refresh()

    def _current_hangar_id(self) -> int | None:
        self._ensure_hangars()
        if not self._hangars:
            return None
        index = max(0, min(len(self._hangars) - 1, self._hangar_index))
        return int(self._hangars[index].get("id") or 0) or None

    # ── 刷新 ──

    @Slot()
    def ensureLoaded(self) -> None:
        """QML `Component.onCompleted` 调一次（幂等）。"""
        if self._loaded:
            return
        self._loaded = True
        self.refresh()

    @Slot()
    def refresh(self) -> None:
        """重算四个面板（**本地**，不调模型、不花 token）。"""
        hangar_id = self._current_hangar_id()
        if hangar_id is None:
            self._status_text = "还没有机库，先去「仓库管理」建一个"
            self.statusTextChanged.emit()
            return
        try:
            # 库存行只取一次：appraisal 与 investment 都要用同一份，各取一次等于白查一遍库。
            rows = inventory_manager.get_inventory_rows(hangar_id)
            self._refresh_appraisal(rows)
            self._refresh_startable(hangar_id)
            self._refresh_blueprints(hangar_id)
            self._refresh_investment(rows)
            self._status_text = ""
        except Exception as exc:
            log.exception("AI 面板刷新失败")
            self._status_text = f"刷新失败（{type(exc).__name__}），看日志"
        self.statusTextChanged.emit()

    def _refresh_appraisal(self, rows: list[dict[str, Any]]) -> None:
        """按已取好的库存行算盘点（避免与 investment 各查一次库）。"""
        from domain.ai_metrics import AppraisalRow

        result = appraise(
            [
                AppraisalRow(
                    type_id=int(row["type_id"]),
                    name=str(row.get("name") or ""),
                    quantity=int(row.get("quantity") or 0),
                    unit_price=row.get("unit_price"),
                    reliable=row.get("reliable"),
                    category=str(row.get("category") or "其他"),
                    cost_price=row.get("cost_price"),
                    day_volume=row.get("day_volume"),
                    sell_volume=row.get("sell_volume"),
                )
                for row in rows
            ]
        )
        self._appraisal_summary = [
            {**item, "value": str(item.get("value") or "")} for item in result.summary_pairs()
        ]
        self._appraisal_rows = [
            {
                "category": share.category,
                "count": share.count,
                "total": share.total,
                "share": round(share.share, 4),
            }
            for share in result.by_category
        ]
        self.appraisalChanged.emit()

    def _refresh_startable(self, hangar_id: int) -> None:
        from services.bom_expander import reverse_lookup

        stock = inventory_manager.get_hangar_stock(hangar_id)
        rows = reverse_lookup(stock, limit=30)
        self._startable_rows = [
            {
                "product_type_id": int(row["product_type_id"]),
                "name": str(row["product_name"]),
                "runs": int(row["runs"]),
                "missing_count": len(row["missing"]),
                "material_count": int(row["material_count"]),
            }
            for row in rows
        ]
        self.startableChanged.emit()

    def _refresh_blueprints(self, hangar_id: int) -> None:
        from services import plan_service

        rows = inventory_manager.get_blueprints(hangar_id)
        used = {int(row.get("blueprint_type_id") or 0) for row in plan_service.load_plans_for_wizard()}
        bpo = sum(1 for row in rows if row.get("is_bpo"))
        self._blueprint_summary = {
            "total": len(rows),
            "bpo": bpo,
            "bpc": len(rows) - bpo,
            "unused": sum(1 for row in rows if int(row.get("blueprint_type_id") or 0) not in used),
        }
        self.blueprintsChanged.emit()

    def _refresh_investment(self, rows: list[dict[str, Any]]) -> None:
        """按已取好的库存行给投资建议；排序在副本上做，不改调用方的列表。"""
        from domain.ai_metrics import competitiveness, score_investment

        rows = sorted(rows, key=lambda row: -((row.get("unit_price") or 0.0) * int(row.get("quantity") or 0)))
        out: list[dict[str, Any]] = []
        for row in rows[:10]:
            price = row.get("unit_price")
            cost = row.get("cost_price")
            margin = ((float(price) - float(cost)) / float(cost)) if (price and cost) else None
            score = score_investment(
                margin_pct=margin, day_volume=row.get("day_volume"), order_volume=row.get("sell_volume")
            )
            out.append(
                {
                    "type_id": int(row["type_id"]),
                    "name": str(row.get("name") or ""),
                    "verdict": score.verdict,
                    "label": score.label,
                    "reason": "；".join(score.reasons[:1]),
                    "margin": round(margin, 4) if margin is not None else None,
                    "order_ratio": competitiveness(row.get("sell_volume"), row.get("day_volume")),
                }
            )
        self._investment_rows = out
        self.investmentChanged.emit()

    # ── 抽屉 ──

    @Slot()
    def toggleDrawer(self) -> None:
        self.drawerExpanded = not self._drawer_expanded

    # ── 对话 ──

    @Slot()
    def openChat(self) -> None:
        self.chatOpened = True
        self._status_text = "" if ai_settings.is_configured() else "还没配置 API Key"
        self.statusTextChanged.emit()

    @Slot()
    def closeChat(self) -> None:
        self.chatOpened = False

    @Slot(str)
    def send(self, text: str) -> None:
        """发一条消息（子线程跑模型，主线程回填）。"""
        content = (text or "").strip()
        if not content or self._busy:
            return
        config = ai_settings.load_ai_config()
        if not config.configured:
            self._status_text = "还没配置 API Key，点右上角齿轮"
            self.statusTextChanged.emit()
            return

        self._append({"role": "user", "text": content})
        pending = {"role": "assistant", "text": "", "meta": "正在思考…", "pending": True}
        self._messages.append(pending)
        self.messagesChanged.emit()

        self._busy = True
        self.busyChanged.emit()
        history = [
            {"role": str(m.get("role") or "user"), "content": str(m.get("text") or "")}
            for m in self._messages
            if not m.get("pending")
        ]
        self._worker = _ChatWorker(config, history, self)
        self._worker.finished_ok.connect(self._on_chat_ok)
        self._worker.failed.connect(self._on_chat_failed)
        self._worker.start()

    def _append(self, message: dict[str, Any]) -> None:
        self._messages.append(message)
        # 与落盘同一口径：内存里也不留超过 MAX_MESSAGES 条。只靠落盘裁剪的话，
        # 长会话的 UI 列表会无限增长（每轮问答两条，几百轮就是上千条字典）。
        overflow = len(self._messages) - ai_chat_store.MAX_MESSAGES
        if overflow > 0:
            del self._messages[:overflow]
        self.messagesChanged.emit()
        try:
            ai_chat_store.append_message(message)
        except OSError:
            log.debug("写对话历史失败", exc_info=True)

    @Slot(dict)
    def _on_chat_ok(self, payload: dict[str, Any]) -> None:
        used = payload.get("used_tools") or []
        meta = f"调了 {len(used)} 个工具 · {int(payload.get('prompt_tokens') or 0) + int(payload.get('completion_tokens') or 0)} tokens"
        message = {
            "role": "assistant",
            "text": str(payload.get("content") or "（模型没有返回内容）"),
            "meta": meta,
            "evidence": used,
        }
        self._messages = [m for m in self._messages if not m.get("pending")]
        self.messagesChanged.emit()
        self._append(message)
        self._finish_chat(payload)

    @Slot(str)
    def _on_chat_failed(self, message: str) -> None:
        self._messages = [m for m in self._messages if not m.get("pending")]
        self.messagesChanged.emit()
        self._append({"role": "assistant", "text": message, "meta": "调用失败"})
        self._finish_chat(None)

    def _finish_chat(self, payload: dict[str, Any] | None) -> None:
        # 回收本轮 worker：每次 send() 都新造一个 QThread 并挂成桥的子对象，
        # 不摘的话它们会一直活到关窗（聊 50 轮就是 50 个线程对象）。
        # 这里在信号回调（主线程）里，deleteLater 安全。
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.deleteLater()
        self._busy = False
        self.busyChanged.emit()
        self._status_text = ""
        self.statusTextChanged.emit()
        if payload is not None:
            config = ai_settings.load_ai_config()
            try:
                ai_chat_store.record_usage(
                    prompt_tokens=int(payload.get("prompt_tokens") or 0),
                    completion_tokens=int(payload.get("completion_tokens") or 0),
                    cost_cny=(int(payload.get("prompt_tokens") or 0) / 1e6) * config.price_in
                    + (int(payload.get("completion_tokens") or 0) / 1e6) * config.price_out,
                )
            except OSError:
                log.debug("写用量失败", exc_info=True)
            self.usageTextChanged.emit()

    @Slot()
    def clearHistory(self) -> None:
        self._messages = []
        self.messagesChanged.emit()
        ai_chat_store.clear()

    # ── 配置 ──

    @Slot()
    def openSettings(self) -> None:
        self.settingsOpen = True
        self.settingsRequested.emit()

    @Slot()
    def closeSettings(self) -> None:
        self.settingsOpen = False

    settingsRequested = Signal()

    @Slot(result="QVariantMap")
    def loadConfig(self) -> dict[str, Any]:
        return ai_settings.load_ai_config().as_dict()

    @Slot(str, str, str, float, float, result=bool)
    def saveConfig(self, base_url: str, model: str, api_key: str, price_in: float, price_out: float) -> bool:
        """保存配置。`api_key` 传空串表示「不改动已存密钥」。"""
        current = ai_settings.load_ai_config()
        config = ai_settings.AiConfig(
            base_url=(base_url or ai_settings.DEFAULT_BASE_URL).strip(),
            model=(model or ai_settings.DEFAULT_MODEL).strip(),
            api_key=api_key if api_key else current.api_key,
            max_tokens=current.max_tokens,
            temperature=current.temperature,
            price_in=float(price_in),
            price_out=float(price_out),
            timeout=current.timeout,
        )
        try:
            ai_settings.save_ai_config(config)
        except OSError:
            log.exception("保存 AI 配置失败")
            return False
        self.configuredChanged.emit()
        return True

    @Slot(str, str, str, result=str)
    def testConnection(self, base_url: str, model: str, api_key: str) -> str:
        """配置页的「测试连接」—— **不抛异常**，返回一句可显示的结果。"""
        current = ai_settings.load_ai_config()
        config = ai_settings.AiConfig(
            base_url=(base_url or ai_settings.DEFAULT_BASE_URL).strip(),
            model=(model or ai_settings.DEFAULT_MODEL).strip(),
            api_key=api_key if api_key else current.api_key,
            max_tokens=64,
            temperature=0.0,
            price_in=current.price_in,
            price_out=current.price_out,
            timeout=15.0,
        )
        ok, message = AiClient(config).test_connection()
        return ("成功：" if ok else "失败：") + message

    @Slot(result=str)
    def previewPrompt(self) -> str:
        """「预览将发送的 Prompt」——让用户亲眼看到发了什么。"""
        return SYSTEM_PROMPT + "\n\n## 可用工具\n" + "\n".join(
            f"- {schema['function']['name']}：{schema['function']['description']}"
            for schema in tool_schemas()
        )
