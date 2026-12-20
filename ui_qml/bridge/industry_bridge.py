"""工业页页面骨架的 Python ↔ QML 桥。

覆盖阶段 2b 前的五个 Widgets 子控件：顶部工具栏（蓝图导入 / 价格来源 / 视图筛选）、
底部状态栏（统计 + 采购汇总 + 全部下线）、功能按钮组、甘特图。

**只做转发**：业务动作仍留在 `ui_qml/views/industry_view.py` 的 `IndustryPage`
里，QML 的每次交互都调 `bridge.<方法>` 转过去，保证迁移期只有一份业务实现。

QML 侧以 context property `bridge` 注入（见 `ui_qml/host.PageHost`）。
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from core.constants import TRADE_HUBS
from core.logger import log
from services.char_capacity import LINE_TYPES, line_label
from services.event_bus import (
    EVENT_CHAR_CONFIG_CHANGED,
    EVENT_HANGAR_CONFIG_CHANGED,
    EVENT_PLANS_CHANGED,
    get_event_bus,
)
from services.terminology import term
from services.user_settings import get_price_settings, save_settings

__all__ = ["CATEGORY_FILTERS", "FILTERS", "PRICE_TYPES", "IndustryBridge"]

#: 计划状态筛选（与旧 TopToolbar.FILTERS 一致，顺序即下拉项顺序）
FILTERS: tuple[str, ...] = ("全部", "待排", "运行中", "待下线", "已完成")

#: 计划**类别**筛选（与状态筛选正交）：空串 = 全部，其余取 `char_capacity.LINE_TYPES`。
#:
#: 归线口径复用 `char_capacity.capacity_line_for_category`（拷贝 / 发明 / ME-TE 研究 →
#: 科研），与「人物占用」面板同一套三类产线 —— 这正是游戏工业窗口的作业类型分法。
#: 标签同源 `char_capacity.line_label`（制造 / 科研 / 反应），不在这里另写一份中文。
#: ⚠️ 值必须是 `plan_category` 真会返回的 category 能映射到的线型（同
#: `production_launcher._ACTIVITY_FILTERS` 那条注释记的历史缺陷：值写错 = 永远筛不出东西）。
CATEGORY_FILTERS: tuple[tuple[str, str], ...] = (("", "全部"),) + tuple((line, line_label(line)) for line in LINE_TYPES)

#: 价格类型：(值, 显示名)。显示名走术语中心，不写死中文。
PRICE_TYPES: tuple[tuple[str, str], ...] = (
    ("sell", term.label("sell_price")),
    ("buy", term.label("buy_price")),
)

#: 蓝图输入框的搜索防抖（ms），与旧 TopToolbar 一致
_SEARCH_DEBOUNCE_MS = 200
#: 少于该长度不触发搜索
_MIN_SEARCH_LEN = 2


class IndustryBridge(QObject):
    """工业页桥。`_page` 是 `IndustryPage` 实例（避免循环导入用 Any 标注）。"""

    #: 状态栏文案变化
    statusChanged = Signal()
    #: 统计/采购汇总变化
    statsChanged = Signal()
    #: 价格设置变化（QML 重读 priceSettings）
    priceSettingsChanged = Signal()
    #: 蓝图输入的搜索候选变化
    suggestionsChanged = Signal()
    #: 筛选条件变化
    filterChanged = Signal()
    #: 类别筛选变化（与 `filterChanged` 正交：两者一起决定显示行）
    categoryChanged = Signal()
    #: 视图模式变化（数据视图 ↔ 甘特图）
    viewModeChanged = Signal()
    #: 甘特图数据变化
    ganttChanged = Signal()
    #: 「从库存填充」候选列表 / 开关变化
    startableFillChanged = Signal()
    _domainEventTriggered = Signal(str)

    def __init__(self, page: Any, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._page = page
        self._filter_index = 0
        self._category_index = 0
        self._view_mode = "data"
        self._suggestions: list[str] = []
        self._last_query = ""
        self._stats_text = "计划总数: 0 | 运行中: 0 | 待排: 0 | 产线(备料): 0"
        self._material_text = "备料中采购: 0 ISK | 体积: 0.0 m3"
        self._message = ""
        self._plan_total = 0
        self._complete_all_text = ""
        self._complete_all_visible = False
        self._gantt_rows: list[dict] = []
        self._gantt_max_hours = 48
        self._gantt_axis_start_ms = 0.0
        self._fill_open = False
        self._fill_rows: list[dict] = []
        self._last_price_settings_snapshot = self._snapshot_price_settings()
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.timeout.connect(self._run_search)
        self._message_timer = QTimer(self)
        self._message_timer.setSingleShot(True)
        self._message_timer.timeout.connect(self.clear_message)
        self._event_unsubs: list[Any] = []
        self._domainEventTriggered.connect(self._on_domain_event)
        bus = get_event_bus()
        for event_name in (EVENT_CHAR_CONFIG_CHANGED, EVENT_HANGAR_CONFIG_CHANGED):
            self._event_unsubs.append(
                bus.subscribe(event_name, lambda _payload, ev=event_name: self._domainEventTriggered.emit(ev))  # type: ignore[misc]
            )
        unsubs = self._event_unsubs
        self.destroyed.connect(lambda: [u() for u in unsubs])

    @Slot(str)
    def _on_domain_event(self, _event_name: str) -> None:
        """人物或机库配置变更后刷新计划指标与展示。"""
        load_plans = getattr(self._page, "load_plans", None)
        if callable(load_plans):
            load_plans()
            return
        refresh_display = getattr(self._page, "refresh_display", None)
        if callable(refresh_display):
            refresh_display()

    def shutdown(self) -> None:
        """取消领域事件订阅。"""
        while self._event_unsubs:
            unsub = self._event_unsubs.pop()
            unsub()

    # ── 页面抬头 ──────────────────────────────────────────────

    @Property(str, constant=True)
    def titleText(self) -> str:
        return "生产规划"

    @Property(str, notify=statsChanged)
    def planCountText(self) -> str:
        return f"共 {self._plan_total} 条计划"

    # ── 筛选 ─────────────────────────────────────────────────

    @Property(list, constant=True)
    def filterOptions(self) -> list[str]:
        return list(FILTERS)

    @Property(int, notify=filterChanged)
    def filterIndex(self) -> int:
        return self._filter_index

    @Slot(int)
    def setFilterIndex(self, index: int) -> None:
        index = max(0, min(int(index), len(FILTERS) - 1))
        if index == self._filter_index:
            return
        self._filter_index = index
        self.filterChanged.emit()
        self._page.load_plans()

    def current_filter(self) -> str:
        """当前筛选文案（`IndustryPage` 读它组装查询条件）。"""
        return FILTERS[self._filter_index] if 0 <= self._filter_index < len(FILTERS) else FILTERS[0]

    # ── 类别筛选（制造 / 科研 / 反应）────────────────────────────

    @Property(list, constant=True)
    def categoryOptions(self) -> list[str]:
        return [label for _value, label in CATEGORY_FILTERS]

    @Property(int, notify=categoryChanged)
    def categoryIndex(self) -> int:
        return self._category_index

    @Slot(int)
    def setCategoryIndex(self, index: int) -> None:
        index = max(0, min(int(index), len(CATEGORY_FILTERS) - 1))
        if index == self._category_index:
            return
        self._category_index = index
        self.categoryChanged.emit()
        self._page.load_plans()

    def current_category(self) -> str:
        """当前类别线型（`""` = 全部）。`IndustryPage` 读它过滤**显示**行。"""
        if 0 <= self._category_index < len(CATEGORY_FILTERS):
            return CATEGORY_FILTERS[self._category_index][0]
        return ""

    # ── 视图模式 ──────────────────────────────────────────────

    @Property(str, notify=viewModeChanged)
    def viewMode(self) -> str:
        return self._view_mode

    @Slot(str)
    def setViewMode(self, mode: str) -> None:
        # 三态：数据视图 / 甘特图 / 可开工（AI 反查）。其它值一律落回 data。
        mode = mode if mode in ("data", "gantt", "startable") else "data"
        if mode == self._view_mode:
            return
        self._view_mode = mode
        self.viewModeChanged.emit()
        if mode == "gantt":
            self._page.refresh_gantt()

    @Property(bool, notify=viewModeChanged)
    def statusVisible(self) -> bool:
        """甘特图模式下隐藏状态栏与功能按钮（与旧 `_on_view_changed` 一致）。"""
        return self._view_mode == "data"

    # ── 从库存填充（E：动作式）────────────────────────────────
    #
    # 「可开工」有两个用法：**看**（P2 第三视图）和**做**（这里）。榜单是看、填充是做，
    # 两个需求都存在，所以都做（docs/dev/ai-plan.md 第 5.8 节「A + E」）。
    #
    # 候选来自 services.bom_expander.reverse_lookup —— 与第三视图**同一个函数**，
    # 不另写一套口径（否则同一份库存会给出两种「能开工」）。

    @Property(bool, notify=startableFillChanged)
    def startableFillOpen(self) -> bool:
        return self._fill_open

    @Property(list, notify=startableFillChanged)
    def startableFillRows(self) -> list[dict]:
        return self._fill_rows

    @Property(str, notify=startableFillChanged)
    def startableFillSummary(self) -> str:
        total = len(self._fill_rows)
        picked = sum(1 for row in self._fill_rows if row.get("selected"))
        return f"候选 {total} 条 · 已选 {picked} 条"

    @Slot()
    def openStartableFill(self) -> None:
        """算出「现在能开工」的候选并打开挑选框。

        只列**能开工**的（runs ≥ 1）：这个入口的语义是「一键把能做的排上」，
        把 runs=0 的也列出来会让用户误以为可以。
        """
        from services import inventory_manager
        from services.bom_expander import reverse_lookup

        hangar_id, _system = inventory_manager.get_default_mat_hangar_and_system()
        if hangar_id is None:
            log.info("从库存填充：还没有默认材料机库")
            self._fill_rows = []
            self._fill_open = True
            self.startableFillChanged.emit()
            return
        stock = inventory_manager.get_hangar_stock(int(hangar_id))
        rows = reverse_lookup(stock, limit=120)
        self._fill_rows = [
            {
                "product_type_id": int(row["product_type_id"]),
                "name": str(row["product_name"]),
                "blueprint_type_id": int(row["blueprint_type_id"]),
                "me_level": int(row["me_level"]),
                "te_level": int(row.get("te_level") or 0),
                "runs": int(row["runs"]),
                "missing_count": len(row["missing"]),
                "selected": int(row["runs"]) > 0,
            }
            for row in rows
            if int(row["runs"]) > 0
        ]
        self._fill_open = True
        self.startableFillChanged.emit()

    @Slot()
    def closeStartableFill(self) -> None:
        if not self._fill_open:
            return
        self._fill_open = False
        self.startableFillChanged.emit()

    @Slot(int)
    def toggleStartableFillRow(self, row: int) -> None:
        index = int(row)
        if not 0 <= index < len(self._fill_rows):
            return
        self._fill_rows[index]["selected"] = not bool(self._fill_rows[index].get("selected"))
        self.startableFillChanged.emit()

    @Slot(result=int)
    def fillPlansFromStock(self) -> int:
        """把勾选的候选落成 pending 计划行，返回成功条数。

        落库走 `services.plan_service.insert_plan`（与「加入制造列表」同一条路径），
        指标先留空 —— 页面刷新时会按当前价格重算，这里不重复实现评分。
        """
        from services import inventory_manager, user_settings
        from services.plan_service import insert_plan

        chosen = [row for row in self._fill_rows if row.get("selected") and int(row.get("runs") or 0) > 0]
        if not chosen:
            self._fill_open = False
            self.startableFillChanged.emit()
            return 0

        hangar_id, solar_system_id = inventory_manager.get_default_mat_hangar_and_system()
        deposit = user_settings.get_default_hangar_id("default_deposit_hangar_id")
        settings = get_price_settings()
        hub = str(settings.get("mat_hub") or "Jita")
        created = 0
        for row in chosen:
            data = {
                "runs": int(row["runs"]),
                "parallels": 1,
                "me": int(row["me_level"]),
                "te": int(row["te_level"]),
                "char": "",
            }
            try:
                insert_plan(
                    int(row["product_type_id"]),
                    str(row["name"]),
                    data,
                    mat_hub=hub,
                    sell_hub=hub,
                    facility="",
                    solar_system_id=solar_system_id,
                    mat_hangar_id=hangar_id,
                    deposit_hangar_id=deposit,
                    metrics={},
                )
                created += 1
            except Exception:
                # 吞的是**单条 insert_plan 的落库异常**（约束冲突 / 库被锁）：
                # 一条失败不该让整批回滚 —— 用户勾了 10 条，成果不该是 0。
                log.exception("从库存填充：写入计划失败 type_id=%s", row.get("product_type_id"))
        self._fill_open = False
        self.startableFillChanged.emit()
        if created:
            self._page.load_plans()
            get_event_bus().publish(EVENT_PLANS_CHANGED, {"source": "fill_from_stock", "count": created})
        return created

    # ── 蓝图导入 ──────────────────────────────────────────────

    @Property(list, notify=suggestionsChanged)
    def suggestions(self) -> list[str]:
        return self._suggestions

    @Slot(str)
    def requestSuggestions(self, text: str) -> None:
        text = text.strip()
        self._last_query = text
        if len(text) < _MIN_SEARCH_LEN:
            self._search_timer.stop()
            self._set_suggestions([])
            return
        self._search_timer.start(_SEARCH_DEBOUNCE_MS)

    @Slot()
    def clearSuggestions(self) -> None:
        self._search_timer.stop()
        self._last_query = ""
        self._set_suggestions([])

    def _run_search(self) -> None:
        from ui_qml.workers.compare_chart import search_items

        # 用**发起时的文本**搜，不回头去问输入框：用户可能在防抖窗口里又改了字，
        # 那时该等下一次触发，而不是拿新文本去配旧候选。
        text = self._last_query
        if len(text) < _MIN_SEARCH_LEN:
            return
        items = search_items(text)
        out: list[str] = []
        for i in items:
            zh, en = i.get("zh_name"), i.get("en_name")
            out.append(f"{zh} ({en})" if zh else str(en))
        self._set_suggestions(out)

    def _set_suggestions(self, value: list[str]) -> None:
        if value == self._suggestions:
            return
        self._suggestions = value
        self.suggestionsChanged.emit()

    @Slot(str)
    def addPlan(self, text: str) -> None:
        text = text.strip()
        if not text:
            self.show_message("请输入蓝图名称或粘贴蓝图信息", timeout=4000)
            return
        self.clearSuggestions()
        self._page.add_plan(text)
        get_event_bus().publish(EVENT_PLANS_CHANGED, {"source": "add_plan"})

    @Slot()
    def openManufacturableBrowser(self) -> None:
        self._page.open_manufacturable_browser()

    # ── 价格来源 ──────────────────────────────────────────────

    @Property(list, constant=True)
    def hubs(self) -> list[str]:
        return list(TRADE_HUBS)

    @Property(list, constant=True)
    def priceTypes(self) -> list[dict]:
        return [{"value": value, "label": label} for value, label in PRICE_TYPES]

    @Property(dict, notify=priceSettingsChanged)
    def priceSettings(self) -> dict:
        return get_price_settings()

    @staticmethod
    def _snapshot_price_settings(settings: dict[str, Any] | None = None) -> tuple[tuple[str, Any], ...]:
        raw = get_price_settings() if settings is None else settings
        return tuple(sorted((str(k), v) for k, v in raw.items()))

    @Slot(str, "QVariant")
    def setPriceSetting(self, key: str, value: Any) -> None:
        """任一价格设置变化 → 落盘 + 通知外部重算。

        键名与 `services.user_settings` 的 `price_settings` 字段一致：
        `mat_hub` / `mat_price_type` / `mat_mult` / `prod_hub` / `prod_price_type` / `prod_mult`。
        """
        settings = dict(get_price_settings())
        if settings.get(key) == value:
            return
        settings[key] = value
        save_settings({"price_settings": settings})
        self._last_price_settings_snapshot = self._snapshot_price_settings(settings)
        self.priceSettingsChanged.emit()
        self._page.load_plans()

    @Slot(result=bool)
    def reloadPriceSettings(self) -> bool:
        """页面重新可见时同步一次。

        材料倍率与仓库页（导入预览 / 批量设置成本价）是**同一个** settings 字段，
        在那边改完回到本页时不能还停在旧值；未变更时直接跳过发射信号。
        """
        snapshot = self._snapshot_price_settings()
        if snapshot == self._last_price_settings_snapshot:
            return False
        self._last_price_settings_snapshot = snapshot
        self.priceSettingsChanged.emit()
        return True

    # ── 状态栏 ────────────────────────────────────────────────

    @Property(str, notify=statusChanged)
    def statusText(self) -> str:
        """状态栏文案：有临时消息时显示消息，否则显示统计。"""
        return self._message or self._stats_text

    @Property(str, notify=statsChanged)
    def completeAllText(self) -> str:
        return self._complete_all_text

    @Property(bool, notify=statsChanged)
    def completeAllVisible(self) -> bool:
        return self._complete_all_visible

    @Property(str, notify=statsChanged)
    def materialText(self) -> str:
        return self._material_text

    def update_stats(self, plans: list[dict]) -> None:
        """按计划集刷新统计与「全部下线」按钮（原 `StatusBar.update_stats`）。"""
        self._plan_total = len(plans)
        running = sum(1 for p in plans if p.get("status") in ("in_progress", "running"))
        pending = sum(1 for p in plans if p.get("status") == "pending")
        ready = sum(1 for p in plans if p.get("status") == "ready")
        mats_lines = sum(int(p.get("parallels") or 0) for p in plans if p.get("materials_ready", 0))
        self._stats_text = f"计划总数: {len(plans)} | 运行中: {running} | 待排: {pending} | 产线(备料): {mats_lines}"
        self._complete_all_visible = ready > 0
        self._complete_all_text = f"全部下线 ({ready})" if ready else "全部下线"
        self.statsChanged.emit()
        self.statusChanged.emit()

    def update_material(self, total_cost: float, volume: float) -> None:
        self._material_text = f"备料中采购: {total_cost:,.0f} ISK | 体积: {volume:,.1f} m3"
        self.statsChanged.emit()

    def show_message(self, text: str, timeout: int = 0) -> None:
        """临时消息；`timeout>0` 时到期自动恢复统计文案。"""
        self._message = text
        self.statusChanged.emit()
        self._message_timer.stop()
        if timeout > 0:
            self._message_timer.start(int(timeout))

    @Slot()
    def clear_message(self) -> None:
        if not self._message:
            return
        self._message = ""
        self.statusChanged.emit()

    @Slot()
    def savePrices(self) -> None:
        self._page.save_prices()

    @Slot()
    def completeAll(self) -> None:
        self._page.complete_all()
        get_event_bus().publish(EVENT_PLANS_CHANGED, {"source": "complete_all"})

    # ── 功能按钮 ──────────────────────────────────────────────

    @Slot()
    def refreshPrices(self) -> None:
        self._page.refresh_prices()

    @Slot()
    def launchWizard(self) -> None:
        self._page.open_launcher(None)

    @Slot()
    def openProcurement(self) -> None:
        self._page.open_procurement()

    @Slot()
    def openBlueprintList(self) -> None:
        self._page.open_blueprint_list()

    @Slot()
    def openMaterialsSummary(self) -> None:
        self._page.open_materials_summary()

    @Slot()
    def openOutputSummary(self) -> None:
        self._page.open_output_summary()

    @Slot()
    def openCharUsage(self) -> None:
        self._page.open_char_usage()

    # ── 甘特图 ────────────────────────────────────────────────

    @Property(list, notify=ganttChanged)
    def ganttRows(self) -> list[dict]:
        return self._gantt_rows

    @Property(int, notify=ganttChanged)
    def ganttMaxHours(self) -> int:
        return self._gantt_max_hours

    @Property(float, notify=ganttChanged)
    def ganttAxisStartMs(self) -> float:
        """横轴起点的绝对时刻（UTC 毫秒）—— QML 靠它把「第 n 天」换算成几月几号。

        起点就是排期用的那个「现在」（在产行按剩余时长画、完工行不画），所以图会随
        时间推进而收窄，而不是每刷新一次整张右滑。
        """
        return self._gantt_axis_start_ms

    def set_gantt_plans(self, plans: list[dict]) -> None:
        """按计划集重算甘特条（排期逻辑在 `services.plan_gantt`，这里只搬运）。"""
        from datetime import UTC, datetime

        from services.plan_gantt import axis_start_ms, build_rows, max_hours

        # **同一个 now** 喂给排期与轴起点：各取一次 `datetime.now()` 的话刻度会和柱形条
        # 错开（毫秒级，但没有理由让它错开）。
        now = datetime.now(UTC)
        self._gantt_rows = build_rows(plans, now=now)
        self._gantt_max_hours = max_hours(self._gantt_rows)
        self._gantt_axis_start_ms = axis_start_ms(now)
        self.ganttChanged.emit()
