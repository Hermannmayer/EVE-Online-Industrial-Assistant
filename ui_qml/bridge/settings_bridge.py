"""系统设置对话框的桥（阶段 4b）：主题卡片选择器 + ESI/数据 · 外观 · 默认参数。

对照旧 Widgets 版的设置对话框与主题选择器。两者必须同一个桥族：

- `SettingsDialog` 里**嵌着** `ThemeSelector`，拆成两个模块会留下跨模块的 Widgets 依赖；
- 主题卡片点击要**立刻切主题**（`theme.apply_theme`），再回填到宿主的“应用/确定”流程 ——
  这条链只有放在一起才看得清。

**业务逻辑一行没重写**：全部委托 `ui_qml.theme.registry` 与宿主 main_window 上既有方法
（`_save_settings` / `_start_price_timer` / `_show_init_wizard` …），与原版逐条对齐。

`ThemeSelectorBridge` 不是对话框，只是个 QObject 驱动的组件源（见 `FThemeCards.qml`），
但保留了原 `ThemeSelector` 的同名 Python 访问器（`current_theme_id` / `set_current`），
主流程若要把它单独接到别处，按同样的两个方法驱动即可。
"""

from __future__ import annotations

import math
import os
import weakref
from dataclasses import replace
from datetime import datetime
from typing import Any

from PySide6.QtCore import Property, QObject, QThread, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QWidget

from services import ai_chat_store, ai_settings, db_backup, user_settings
from services.ai_providers import AI_PROVIDERS, infer_model_capabilities
from services.user_settings import BACKUP_KEEP_ALLOWED, BACKUP_KEEP_DEFAULT
from ui_qml.dialog_host import DialogBridge, QmlDialog
from ui_qml.file_dialogs import get_save_filename
from ui_qml.theme import registry as theme
from ui_qml.workers.managed_worker import ManagedWorker

__all__ = ["SettingsBridge", "SettingsQmlDialog", "ThemeSelectorBridge"]

_QML_FILE = "dialogs/SettingsDialog.qml"


def _format_backup_label(path: str) -> str:
    """将备份文件路径格式化为简洁标签（如 '2026-12-20 12:00 · 1.2 MB'）。"""
    try:
        st = os.stat(path)
        ts = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
        size = st.st_size
        if size >= 1024 * 1024:
            size_text = f"{size / (1024 * 1024):.1f} MB"
        elif size >= 1024:
            size_text = f"{size / 1024:.0f} KB"
        else:
            size_text = f"{size} B"
        return f"{ts} · {size_text}"
    except OSError:
        return os.path.basename(path)


def _normalize_tab_index(tab: int | str) -> int:
    """兼容旧版 tab 下标与字符串名，映射到新版 4 栏侧边栏索引（0常规 / 1主题 / 2AI / 3备份）。"""
    if isinstance(tab, str):
        key = tab.strip().lower()
        return {"general": 0, "theme": 1, "appearance": 1, "ai": 2, "backup": 3}.get(key, 0)
    idx = int(tab)
    if idx <= 0:
        return 0
    if idx == 1:
        return 1
    if idx == 2:
        return 2
    if idx == 3:
        return 3
    # 旧版 initial_tab=4 为 AI 页签
    return 2


#: 卡片上预览的三个色块（与 Widgets 版 `_SWATCH_KEYS` 同序同源）
_SWATCH_KEYS = ("BG_SURFACE", "PRIMARY", "TEXT_PRIMARY")

_INFLIGHT_WORKERS: set[QThread] = set()


class _AiModelsWorker(ManagedWorker):
    """后台拉取 AI 模型列表（同时采集服务商上报的各模型上下文窗口长度）。"""

    resultReady = Signal(bool, list, str, dict)

    def __init__(self, config: ai_settings.AiConfig) -> None:
        super().__init__(None)
        self._config = config

    def run(self) -> None:
        from services.ai_client import AiClient, AiClientError

        client = AiClient(self._config)
        try:
            if hasattr(client, "list_models_with_meta"):
                models, ctx_map = client.list_models_with_meta()
            else:
                models, ctx_map = client.list_models(), {}
        except AiClientError as exc:
            self.resultReady.emit(False, [], str(exc), {})
            return
        self.resultReady.emit(True, models, f"拿到 {len(models)} 个模型", ctx_map)


class _AiTestWorker(ManagedWorker):
    """后台测试 AI 连通性。"""

    resultReady = Signal(bool, str)

    def __init__(self, config: ai_settings.AiConfig) -> None:
        super().__init__(None)
        self._config = config

    def run(self) -> None:
        from services.ai_client import AiClient

        ok, message = AiClient(self._config).test_connection()
        self.resultReady.emit(ok, ("成功：" if ok else "失败：") + message)


class _LocalDetectWorker(ManagedWorker):
    """后台探测本机 Ollama / LM Studio 运行状态。"""

    resultReady = Signal(list)

    def run(self) -> None:
        found = ai_settings.detect_local_providers(timeout=1.2)
        self.resultReady.emit(found)


class _BackupWorker(ManagedWorker):
    """后台执行用户数据备份、导出或还原。"""

    resultReady = Signal(bool, str, list, list)

    def __init__(self, op: str, *, keep: int = 0, dest: str = "", target: str = "") -> None:
        super().__init__(None)
        self._op = op
        self._keep = keep
        self._dest = dest
        self._target = target

    def run(self) -> None:
        if self._op == "backup":
            path = db_backup.backup_user_db(keep=self._keep)
            paths = list(db_backup.list_backups())
            items = [os.path.basename(p) for p in paths]
            if path is None:
                self.resultReady.emit(False, "备份失败，详见日志", items, paths)
            else:
                self.resultReady.emit(True, f"已备份 {os.path.basename(path)}（现有 {len(items)} 份）", items, paths)
            return
        if self._op == "export":
            path = db_backup.export_user_db(self._dest)
            paths = list(db_backup.list_backups())
            items = [os.path.basename(p) for p in paths]
            if path:
                self.resultReady.emit(True, f"已导出到 {path}", items, paths)
            else:
                self.resultReady.emit(False, "导出失败，详见日志", items, paths)
            return
        ok = db_backup.restore_user_db(self._target)
        paths = list(db_backup.list_backups())
        items = [os.path.basename(p) for p in paths]
        if not ok:
            self.resultReady.emit(False, "还原失败，详见日志", items, paths)
        else:
            self.resultReady.emit(
                True, f"已还原 {os.path.basename(self._target)} —— 请重启应用让界面读到新数据", items, paths
            )


class ThemeSelectorBridge(QObject):
    """主题卡片网格的数据源（对齐 `theme_selector.ThemeSelector` 的对外接口）。

    色值**只能**来自 `theme.THEME_REGISTRY`：卡片要预览“各主题自己长什么样”，
    当前主题的 token 恰好不是它要显示的东西，写死或借用 `Theme.xxx` 都会预览错。
    """

    changed = Signal()
    #: 用户点了某张卡片（切换已即时生效并持久化，此信号只通知宿主要刷新状态）
    themeSelected = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._current_id: str = theme.current_theme()
        # 绑定方法 → theme 内部用 WeakMethod 存，桥被回收时监听自动失效，不必手动注销
        theme.add_theme_listener(self._on_theme_changed)

    # ── QML 读 ────────────────────────────────────────────────

    themes = Property(
        list,
        lambda self: [
            {
                "id": spec["id"],
                "name": spec["name_zh"],
                "badge": "暗" if spec["mode"] == "dark" else "亮",
                "material": spec["material"],
                "swatches": [{"color": spec["colors"][k], "border": spec["colors"]["BORDER"]} for k in _SWATCH_KEYS],
            }
            for spec in theme.THEME_REGISTRY.values()
        ],
        constant=True,
    )

    @Property(str, notify=changed)
    def currentThemeId(self) -> str:
        return self._current_id

    # ── QML 写 ────────────────────────────────────────────────

    @Slot(str)
    def setCurrentTheme(self, theme_id: str) -> None:
        """卡片点击：立即切换。

        `apply_theme` 内部会持久化偏好并通知所有主题监听器（含主窗口重刷 QSS），
        所以这里**不做** Widgets 版那套 `setUpdatesEnabled(False)` 防闪烁 ——
        QML 侧换色由场景图合成，不存在中间态。

        改完由 `_on_theme_changed` 回填 `currentThemeId`，QML 的选中描边自己跟上。
        """
        if theme_id == self._current_id or theme_id not in theme.THEME_REGISTRY:
            return
        theme.apply_theme(theme_id)
        self.themeSelected.emit(theme_id)

    # ── 给 Python 调用方（与原 ThemeSelector 同名）─────────────

    def current_theme_id(self) -> str:
        return self._current_id

    def set_current(self, theme_id: str) -> None:
        """同步选中态（不触发切换/持久化）—— 同原版 `ThemeSelector.set_current`。"""
        self._current_id = theme_id
        self.changed.emit()

    def _on_theme_changed(self) -> None:
        self.set_current(theme.current_theme())


def _hold_host(widget: Any) -> tuple[weakref.ref[Any] | None, Any]:
    """决定怎么持有宿主：**QWidget 宿主必须弱引用**，其余原样强引用。

    为什么 QWidget 特殊：`SettingsQmlDialog` 会把宿主当作对话框的 Qt 父窗口
    （`parent=parent or main_window`，为了居中/模态），于是
    「宿主（C++ 父）→ 对话框（Python 包装）→ 桥 → 宿主」连成一个**跨所有权的引用环**。
    Python 的 GC 会在**任意分配点**收这个环，而析构顺序会跨过 Qt 的父子边界 ——
    实测直接 access violation，且崩点还在**别处**（`-m ui` 全量档偶发崩在 storage 页的
    fixture 拆除里，一路追到这里）。

    普通 Python 对象（测试替身、控制器）没有 Qt 父子关系，连不成环，强引用无害；
    对它弱引用反而有害：`SettingsBridge(_Host())` 这种「宿主是临时对象」的写法会立刻丢失宿主，
    桥静默空转（原有用例当场变红）。
    """
    if isinstance(widget, QWidget):
        return weakref.ref(widget), None
    return None, widget


class SettingsBridge(DialogBridge):
    """系统设置对话框的桥。宿主 main_window 可为 None（只读展示，不落设置）。"""

    stateChanged = Signal()
    initialTabChanged = Signal(int)
    tabRequested = Signal(int)
    backupItemsChanged = Signal()
    backupStatusChanged = Signal()
    backupBusyChanged = Signal()
    backupFinished = Signal(bool, str)
    aiStateChanged = Signal()
    aiModelsLoadingChanged = Signal()
    aiTestLoadingChanged = Signal()
    aiModelsFetched = Signal(bool, list, str)
    aiConnectionTested = Signal(bool, str)
    aiLocalProvidersDetected = Signal(list)

    def __init__(self, main_window: Any = None, *, initial_tab: int | str = 0) -> None:
        super().__init__()
        self.set_title("系统设置")
        #: 打开时停在哪个分组（0 常规 / 1 主题 / 2 AI / 3 备份；兼容旧版 initial_tab=4 -> 2）。
        self._initial_tab = _normalize_tab_index(initial_tab)
        self._mw_ref, self._mw_strong = _hold_host(main_window)
        self._themes = ThemeSelectorBridge(self)
        self._interval = 0
        self._auto_update = False
        self._font_size = theme.BASE_FONT_PX
        #: 备份设置**直接落 `services.user_settings`**，不走宿主 `_save_settings()`
        self._backup_enabled = True
        self._backup_keep = BACKUP_KEEP_DEFAULT
        self._backup_status = ""
        self._backup_items: list[str] = []
        self._backup_labels: list[str] = []
        self._backup_paths: list[str] = []
        self._backup_busy = False
        self._backup_loaded = False
        self._ai_models: list[str] = []
        self._ai_usage_text = ""
        self._ai_models_loading = False
        self._ai_test_loading = False
        self._ai_loaded = False
        self.reload_general_state()

    @property
    def _mw(self) -> Any:
        """当前宿主（QWidget 宿主可能已被回收 → None）。见 `_hold_host` 的说明。"""
        return self._mw_ref() if self._mw_ref is not None else self._mw_strong

    # ── 主题选择器（内嵌组件）──────────────────────────────────

    @Property(QObject, constant=True)
    def themeSelector(self) -> ThemeSelectorBridge:
        return self._themes

    # ── 表单字段 ──────────────────────────────────────────────

    @Property(int, notify=initialTabChanged)
    def initialTab(self) -> int:
        """打开对话框时选中的分组下标（0 常规 / 1 主题 / 2 AI / 3 备份）。"""
        return self._initial_tab

    @Slot(int)
    def selectTab(self, tab: int) -> None:
        normalized = _normalize_tab_index(tab)
        self._initial_tab = normalized
        self.initialTabChanged.emit(normalized)
        self.tabRequested.emit(normalized)

    @Property(int, notify=stateChanged)
    def interval(self) -> int:
        return self._interval

    #: 原 `QSpinBox.setRange(0, 1440)`；步长 5 由 QML 侧写（与 `setSingleStep(5)` 对应）
    intervalMax = Property(int, lambda self: 1440, constant=True)

    @Property(bool, notify=stateChanged)
    def autoUpdate(self) -> bool:
        return self._auto_update

    @Property(int, notify=stateChanged)
    def fontSize(self) -> int:
        return self._font_size

    #: 原 `QSpinBox.setRange(10, 20)`
    fontSizeMin = Property(int, lambda self: 10, constant=True)
    fontSizeMax = Property(int, lambda self: 20, constant=True)

    @Slot(int)
    def setInterval(self, minutes: int) -> None:
        self._interval = int(minutes)
        self.stateChanged.emit()

    @Slot(bool)
    def setAutoUpdate(self, enabled: bool) -> None:
        self._auto_update = bool(enabled)
        self.stateChanged.emit()

    @Slot(int)
    def setFontSize(self, px: int) -> None:
        self._font_size = int(px)
        self.stateChanged.emit()

    # ── 用户数据备份（设置页「备份」标签）──────────────────────

    @Property(bool, notify=stateChanged)
    def backupEnabled(self) -> bool:
        """是否每天自动备份用户数据（user.db）。"""
        return self._backup_enabled

    @Property(int, notify=stateChanged)
    def backupKeep(self) -> int:
        """最多保留几份备份。"""
        return self._backup_keep

    #: 保留份数的可选项 —— 设置页的下拉只给这几个（白名单在 `user_settings` 里兜底）
    backupKeepOptions = Property(list, lambda self: list(BACKUP_KEEP_ALLOWED), constant=True)

    @Property(str, notify=backupStatusChanged)
    def backupStatus(self) -> str:
        """上一次「立即备份 / 导出」的结果文案；空串 = 本次打开还没操作过。"""
        return self._backup_status

    @Property(bool, notify=backupBusyChanged)
    def backupBusy(self) -> bool:
        """是否有备份/导出/还原任务正在后台执行。"""
        return self._backup_busy

    @Slot(bool)
    def setBackupEnabled(self, enabled: bool) -> None:
        """开关**即时落盘** —— 与主题卡片同样「点了就生效」，不吃「应用/确定」。"""
        self._backup_enabled = bool(enabled)
        user_settings.set_backup_enabled(self._backup_enabled)
        self.stateChanged.emit()

    @Slot(int)
    def setBackupKeep(self, keep: int) -> None:
        """保留份数即时落盘；**回读**一次，让白名单兜底后的真实值回到界面。"""
        user_settings.set_backup_keep(int(keep))
        self._backup_keep = user_settings.get_backup_keep()
        self.stateChanged.emit()

    @Slot()
    def backupNow(self) -> None:
        """立即备份一份 —— 手动入口**不受「每天一次」限制**（用户点了就该备）。"""
        if self._backup_busy:
            return
        self._backup_busy = True
        self.backupBusyChanged.emit()
        self._start_worker(_BackupWorker("backup", keep=self._backup_keep), self._on_backup_finished)

    @Slot()
    def exportNow(self) -> None:
        """把 user.db 导出到用户选定的位置（原生保存框）。"""
        if self._backup_busy:
            return
        parent = self._mw if isinstance(self._mw, QWidget) else None
        dest = get_save_filename(parent, "eve-user-data.db", "SQLite 数据库 (*.db)")
        if not dest:
            return
        self._backup_busy = True
        self.backupBusyChanged.emit()
        self._start_worker(_BackupWorker("export", dest=dest), self._on_backup_finished)

    @Property(list, notify=backupItemsChanged)
    def backupItems(self) -> list[str]:
        """已有备份的**文件名**（新的在前）—— 兼容既有调用方。"""
        return list(self._backup_items)

    @Property(list, notify=backupItemsChanged)
    def backupLabels(self) -> list[str]:
        """已有备份的格式化标签（如 '2026-12-20 12:00 · 1.2 MB'）。"""
        return list(self._backup_labels)

    @Slot()
    def openBackupFolder(self) -> None:
        """在系统文件管理器中打开备份目录。"""
        folder = db_backup.backup_dir()
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    @Slot(int)
    def restoreBackup(self, index: int) -> None:
        """用选中的那份备份覆盖当前用户数据。

        `restore_user_db` **会先把「现在这个库」也备一份**，所以选错了还能退回来。
        还原成功后**必须重启应用**：外壳/页面/桥里全是旧库的数据与缓存，不重启会看到
        「还原了但界面没变」，之后任何一次写回都可能把旧数据盖到新库上。
        """
        if self._backup_busy:
            return
        paths = self._backup_paths or db_backup.list_backups()
        if not 0 <= index < len(paths):
            return
        target = paths[index]
        self._backup_busy = True
        self.backupBusyChanged.emit()
        self._start_worker(_BackupWorker("restore", target=target), self._on_backup_finished)

    @Slot(bool, str, list, list)
    def _on_backup_finished(self, ok: bool, message: str, items: list[str], paths: list[str]) -> None:
        self._backup_busy = False
        self.backupBusyChanged.emit()
        self._backup_items = list(items)
        self._backup_paths = list(paths)
        self._backup_labels = [_format_backup_label(p) for p in paths]
        self._backup_loaded = True
        self.backupItemsChanged.emit()
        self._set_backup_status(message)
        self.backupFinished.emit(ok, message)

    def _set_backup_status(self, text: str) -> None:
        self._backup_status = text
        self.backupStatusChanged.emit()

    # ── 状态同步 ──────────────────────────────────────────────

    # ── AI（设置页「AI」标签）──────────────────────────────────
    #
    # AI 配置**只在系统设置里做**，不再单独开一个对话框：背后仍是同一份
    # `services.ai_settings`，调用点只此一处。表单值由 QML 持有（打开时用
    # `loadAiConfig()` 回填），点「应用 / 确定」才落盘（`saveAiConfig`）。

    @Property(str, notify=aiStateChanged)
    def aiUsageText(self) -> str:
        """今日用量文案（如「今日 37 次 · 62k tokens · ¥0.42」）。"""
        return self._ai_usage_text

    @Property(bool, notify=aiModelsLoadingChanged)
    def aiModelsLoading(self) -> bool:
        """是否正在后台拉取 AI 模型列表。"""
        return self._ai_models_loading

    @Property(bool, notify=aiTestLoadingChanged)
    def aiTestLoading(self) -> bool:
        """是否正在后台测试 AI 连接。"""
        return self._ai_test_loading

    @Slot(result="QVariantMap")  # type: ignore[arg-type]
    def loadAiConfig(self) -> dict[str, Any]:
        """读已存配置。`api_key` 是**打码值**，真密钥不回显。"""
        return ai_settings.load_ai_config().as_dict()

    @Property(list, constant=True)
    def aiProviders(self) -> list[dict[str, Any]]:
        """供应商预设（含协议类型、是否需要 Key、推荐默认模型等）。"""
        return [
            {
                "id": item.id,
                "name": item.name,
                "base_url": item.base_url,
                "protocol": item.protocol,
                "requires_key": item.requires_key,
                "supports_model_list": item.supports_model_list,
                "default_model": item.default_model,
                "default_fast_model": item.default_fast_model,
                "key_url": item.key_url,
                "custom": item.custom,
            }
            for item in AI_PROVIDERS
        ]

    @Property(list, notify=aiStateChanged)
    def aiModels(self) -> list[str]:
        """上次「获取模型」拉到的 id 列表（打开设置时用已存的候选回填下拉）。"""
        return list(self._ai_models)

    @Slot(str, result="QVariantMap")  # type: ignore[arg-type]
    def inferAiModelCapabilities(self, model_name: str) -> dict[str, Any]:
        """根据模型名启发式推荐多模态与上下文窗口配置。"""
        provider_id = ai_settings.load_ai_config().provider
        profile = infer_model_capabilities(provider_id, model_name)
        return {
            "supports_image": profile.supports_vision,
            "context_window": profile.context_window,
            "is_reasoning": profile.supports_reasoning,
        }

    @Slot()
    def detectLocalAiProviders(self) -> None:
        """后台探测本机 Ollama / LM Studio，完成后发射 `aiLocalProvidersDetected(list)`。"""
        self._start_worker(_LocalDetectWorker(), self.aiLocalProvidersDetected.emit)

    @Slot(str, str)
    @Slot(str, str, "QVariantMap")
    def fetchAiModels(self, base_url: str, api_key: str, extra: dict[str, Any] | None = None) -> None:
        """后台拉取模型列表，完成后发射 `aiModelsFetched(ok, models, message)`。"""
        if self._ai_models_loading:
            return
        current = ai_settings.load_ai_config()
        extra = extra or {}
        config = replace(
            current,
            base_url=(base_url or current.base_url).strip().rstrip("/"),
            api_key=(api_key or current.api_key),
            provider=str(extra.get("provider") or current.provider),
            protocol=str(extra.get("protocol") or current.protocol),
            allow_lan=bool(extra.get("allow_lan", current.allow_lan)),
            timeout=20.0,
        )
        self._ai_models_loading = True
        self.aiModelsLoadingChanged.emit()
        self._start_worker(_AiModelsWorker(config), self._on_ai_models_fetched)

    @Slot(bool, list, str, dict)
    def _on_ai_models_fetched(
        self, ok: bool, models: list[str], message: str, ctx_map: dict[str, int] | None = None
    ) -> None:
        self._ai_models_loading = False
        self.aiModelsLoadingChanged.emit()
        if ok:
            self._ai_models = list(models)
            if ctx_map:
                merged = dict(getattr(self, "_ai_model_ctx_map", None) or {})
                merged.update({str(k): int(v) for k, v in ctx_map.items() if int(v or 0) > 0})
                self._ai_model_ctx_map = merged
                try:
                    cur = ai_settings.load_ai_config()
                    persisted_map = dict(cur.model_context_windows or {})
                    persisted_map.update(merged)
                    ai_settings.save_ai_config(replace(cur, model_context_windows=persisted_map))
                except OSError:
                    pass
            self.aiStateChanged.emit()
        self.aiModelsFetched.emit(ok, list(models), message)

    @Slot(str, str, str, float, float, "QVariantMap", result=bool)
    def saveAiConfig(
        self,
        base_url: str,
        model: str,
        api_key: str,
        price_in: float,
        price_out: float,
        extra: dict[str, Any] | None = None,
    ) -> bool:
        """保存配置。`api_key` 传空串表示「不改动已存密钥」。"""
        current = ai_settings.load_ai_config()
        extra = extra or {}
        raw_temp = extra.get("temperature", current.temperature)
        try:
            temp = float(raw_temp)
            if not math.isfinite(temp):
                temp = current.temperature
        except (TypeError, ValueError):
            temp = current.temperature
        p_in = float(price_in) if math.isfinite(float(price_in)) else current.price_in
        p_out = float(price_out) if math.isfinite(float(price_out)) else current.price_out

        raw_model = (model or "").strip()
        existing_model = (current.model or "").strip()
        resolved_model = raw_model or existing_model or ai_settings.DEFAULT_MODEL

        config = ai_settings.AiConfig(
            base_url=(base_url or ai_settings.DEFAULT_BASE_URL).strip(),
            model=resolved_model,
            api_key=api_key if api_key else current.api_key,
            max_tokens=max(64, int(extra.get("max_tokens", current.max_tokens) or current.max_tokens)),
            temperature=min(2.0, max(0.0, temp)),
            price_in=max(0.0, p_in),
            price_out=max(0.0, p_out),
            timeout=current.timeout,
            provider=str(extra.get("provider") or current.provider),
            models=[str(m) for m in (extra.get("models") or current.models)],
            supports_image=bool(extra.get("supports_image", current.supports_image)),
            context_window=max(0, int(extra.get("context_window", current.context_window) or 0)),
            allow_lan=bool(extra.get("allow_lan", current.allow_lan)),
            fast_model=str(extra.get("fast_model", current.fast_model) or "").strip(),
            protocol=str(extra.get("protocol", current.protocol) or "").strip(),
            model_context_windows={
                **(current.model_context_windows or {}),
                **(getattr(self, "_ai_model_ctx_map", None) or {}),
            },
        )
        try:
            ai_settings.save_ai_config(config)
        except OSError:
            return False
        notify = getattr(getattr(self._mw, "_ai_bridge", None), "notifyConfigChanged", None)
        if callable(notify):
            notify()
        self._ai_models = list(config.models)
        self._ai_usage_text = ai_chat_store.usage_text_fast()
        self._ai_loaded = True
        self.aiStateChanged.emit()
        return True

    @Slot(str, str, str)
    @Slot(str, str, str, "QVariantMap")
    def testAiConnection(
        self,
        base_url: str,
        model: str,
        api_key: str,
        extra: dict[str, Any] | None = None,
    ) -> None:
        """后台测试 AI 连通性（支持未保存草稿的 provider / protocol / allow_lan）。"""
        if self._ai_test_loading:
            return
        current = ai_settings.load_ai_config()
        extra = extra or {}
        config = ai_settings.AiConfig(
            base_url=(base_url or ai_settings.DEFAULT_BASE_URL).strip(),
            model=(model or ai_settings.DEFAULT_MODEL).strip(),
            api_key=api_key if api_key else current.api_key,
            max_tokens=64,
            temperature=0.0,
            price_in=current.price_in,
            price_out=current.price_out,
            timeout=15.0,
            provider=str(extra.get("provider") or current.provider),
            allow_lan=bool(extra.get("allow_lan", current.allow_lan)),
            protocol=str(extra.get("protocol") or current.protocol),
        )
        self._ai_test_loading = True
        self.aiTestLoadingChanged.emit()
        self._start_worker(_AiTestWorker(config), self._on_ai_connection_tested)

    @Slot(bool, str)
    def _on_ai_connection_tested(self, ok: bool, message: str) -> None:
        self._ai_test_loading = False
        self.aiTestLoadingChanged.emit()
        self.aiConnectionTested.emit(ok, message)

    def _start_worker(self, worker: QThread, on_result: Any) -> None:
        """保活并启动后台线程，完成后安全释放。"""
        _INFLIGHT_WORKERS.add(worker)
        worker.resultReady.connect(on_result)  # type: ignore[attr-defined]

        def _cleanup(w: QThread = worker) -> None:
            _INFLIGHT_WORKERS.discard(w)
            w.deleteLater()

        worker.finished.connect(_cleanup)
        worker.start()

    @Slot(result=str)
    def previewAiPrompt(self) -> str:
        """「预览将发送的 Prompt」—— 让用户亲眼看到发了什么。"""
        from services.ai_tools import SYSTEM_PROMPT, tool_schemas

        return (
            SYSTEM_PROMPT
            + "\n\n## 可用工具\n"
            + "\n".join(
                f"- {schema['function']['name']}：{schema['function']['description']}" for schema in tool_schemas()
            )
        )

    def reload_general_state(self) -> None:
        """轻量刷新常规与主题状态（单次读 settings.json，不扫备份目录、不解 AI 密钥、不读聊天历史）。"""
        if self._mw is not None:
            self._interval = int(getattr(self._mw, "_update_interval_minutes", 0))
            self._auto_update = bool(getattr(self._mw, "_auto_update_enabled", False))
        self._font_size = round(theme.BASE_FONT_PX * theme.FONT_SCALE)
        # 单次读 settings.json 缓存备份开关与保留份数，避免多次读盘
        raw_settings = user_settings.load_settings()
        self._backup_enabled = bool(raw_settings.get("backup_enabled", True))
        raw_keep = raw_settings.get("backup_keep", BACKUP_KEEP_DEFAULT)
        try:
            keep_int = int(raw_keep)
        except (TypeError, ValueError):
            keep_int = BACKUP_KEEP_DEFAULT
        self._backup_keep = keep_int if keep_int in BACKUP_KEEP_ALLOWED else BACKUP_KEEP_DEFAULT
        self._themes.set_current(theme.current_theme())
        self.stateChanged.emit()

    @Slot()
    def ensure_backup_loaded(self) -> None:
        """首次进入「备份」页时惰性扫描备份目录。"""
        if self._backup_loaded:
            return
        self._backup_paths = list(db_backup.list_backups())
        self._backup_items = [os.path.basename(p) for p in self._backup_paths]
        self._backup_labels = [_format_backup_label(p) for p in self._backup_paths]
        self._backup_loaded = True
        self.backupItemsChanged.emit()

    @Slot()
    def ensure_ai_loaded(self) -> None:
        """首次进入「AI」页时惰性读取 AI 模型列表与今日用量缓存。"""
        if self._ai_loaded:
            return
        self._ai_models = list(ai_settings.load_ai_config().models)
        self._ai_usage_text = ai_chat_store.usage_text_fast()
        self._ai_loaded = True
        self.aiStateChanged.emit()

    def reload_state(self) -> None:
        """完整刷新（保留给外部调用与测试复用）。"""
        self._backup_loaded = False
        self._ai_loaded = False
        self.reload_general_state()
        self.ensure_backup_loaded()
        self.ensure_ai_loaded()

    # ── 按钮 ──────────────────────────────────────────────────

    @Slot()
    def apply(self) -> None:
        """「应用」：写回宿主与主题（不关窗）—— 逐条对齐原 `_on_apply`。"""
        mw = self._mw
        if mw is None:
            return

        if hasattr(mw, "_update_interval_minutes"):
            mw._update_interval_minutes = self._interval
        if hasattr(mw, "_auto_update_enabled"):
            mw._auto_update_enabled = self._auto_update

        # 主题：卡片点击已即时生效，这里只兜底（例如 Python 侧改了选择器状态）
        new_theme = self._themes.current_theme_id()
        theme_changed = new_theme != theme.current_theme()
        if theme_changed:
            theme.apply_theme(new_theme)

        # 全局字号：改缩放并重放主题（`set_font_scale` 内部就会重放，各页面随之重套样式）
        new_scale = self._font_size / theme.BASE_FONT_PX
        scale_changed = abs(new_scale - theme.FONT_SCALE) > 1e-6
        if scale_changed:
            theme.set_font_scale(new_scale)
            theme.save_font_scale(new_scale)

        if theme_changed or scale_changed:
            self._notify_theme_changed()

        if hasattr(mw, "_save_settings"):
            mw._save_settings()

        # 重启 / 停掉价格定时器（间隔为 0 视为关闭）
        if self._auto_update and self._interval > 0:
            if hasattr(mw, "_start_price_timer"):
                mw._start_price_timer()
        elif hasattr(mw, "_stop_price_timer"):
            mw._stop_price_timer()

        status = getattr(mw, "_status_label", None)
        if status is not None:
            status.setText(f"设置已保存（间隔: {self._interval} 分钟）")

    @Slot()
    def accept(self) -> None:
        """「确定」：先应用再关窗（原 `_on_save` → `_on_apply` + `accept`）。"""
        self.apply()
        self.accepted.emit()

    @Slot()
    def openInitWizard(self) -> None:
        """「数据初始化」：先关掉设置，等 exec 返回、主事件循环恢复后再弹向导。

        直接在这里 show 会在 exec 的嵌套循环里再开一个模态窗，原版就是用
        `QTimer.singleShot(0)` 排到下一个事件循环 —— 这条时序不能省。
        """
        mw = self._mw
        if mw is None or not hasattr(mw, "_show_init_wizard"):
            return
        self.accepted.emit()  # 关掉本对话框，退出 exec
        QTimer.singleShot(0, mw._show_init_wizard)

    @Slot()
    def openAbout(self) -> None:
        mw = self._mw
        if mw is not None and hasattr(mw, "_show_about"):
            mw._show_about()

    def _notify_theme_changed(self) -> None:
        mw = self._mw
        if mw is not None and hasattr(mw, "_on_theme_changed"):
            mw._on_theme_changed()


class SettingsQmlDialog(QmlDialog):
    """QML 版系统设置。`SettingsDialog(main_window, parent)` 的调用方原样可用。"""

    def __init__(self, main_window: Any, parent: Any = None, *, initial_tab: int | str = 0) -> None:
        bridge = SettingsBridge(main_window, initial_tab=initial_tab)
        # 原版 `super().__init__(parent or main_window)`：没给 parent 就拿主窗口兜底（居中用）
        super().__init__(_QML_FILE, bridge, parent=parent or main_window, size=(820, 620))
        self.setMinimumSize(740, 540)
        self._settings_bridge = bridge

    def prepare_show(self, initial_tab: int | str = 0) -> None:
        """复用既有对话框实例时刷新轻量状态并切换到目标分组。"""
        self._settings_bridge._backup_loaded = False
        self._settings_bridge._ai_loaded = False
        self._settings_bridge.reload_general_state()
        self._settings_bridge.selectTab(_normalize_tab_index(initial_tab))
