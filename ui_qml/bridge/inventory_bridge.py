"""仓库页 bridge —— QML 与既有服务 / worker 之间的唯一通道。

覆盖两个 Tab（机库管理 / 蓝图管理），
是原 Widgets 版仓库页（inventory_page / hangar_tab / blueprint_tab）的 QML 替代。

**多选在本桥里实现**：机库页的批量删除/移库/改成本价、蓝图页的批量操作都靠多选，
而 QML `TableView` 的内建选中在 Qt 6.11 上不工作（见 `PlanTableBridge` 的说明）。
这里用「行号集合 + 修订号」自建：
  - QML 的 delegate 读 `selectionRevision` 触发重算（`var` 集合变化不会自己通知）；
  - 修饰键在 Python 侧读 —— QML 的 `TapHandler` 拿不到（`QEventPoint` 没有
    `modifiers`），而 `QGuiApplication.keyboardModifiers()` 在点击时是准的。

**对话框仍是 Widgets**（阶段 4 迁移）：本桥只负责「凑齐参数 → 打开对话框 → 落地 → 刷新」，
计算与落库全部走既有 service。
"""

from __future__ import annotations

import time
from typing import Any

from PySide6.QtCore import Property, QObject, Qt, QThread, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QWidget

from core.constants import TRADE_HUB_IDS, TRADE_HUBS
from services.event_bus import (
    EVENT_HANGAR_CONFIG_CHANGED,
    EVENT_INVENTORY_CHANGED,
    EVENT_PLANS_CHANGED,
    EVENT_PRICES_UPDATED,
    get_event_bus,
)
from services.user_settings import get_price_settings, save_settings
from ui_qml.bridge.industry_bridge import PRICE_TYPES
from ui_qml.models.inventory_qml_models import BlueprintQmlModel, InvQmlModel
from ui_qml.workers.managed_worker import ManagedWorker

__all__ = ["InventoryBridge"]

_LIVE_LOAD_WORKERS: set[QThread] = set()


def _spawn_load_worker(worker: QThread) -> QThread:
    _LIVE_LOAD_WORKERS.add(worker)
    worker.finished.connect(lambda: _LIVE_LOAD_WORKERS.discard(worker))
    worker.start()
    return worker


_TYPE_FILTERS = ["全部", "蓝图原图", "蓝图拷贝", "反应公式"]
_TECH_FILTERS = ["全部", "T1", "T2", "T3"]


def _hub_region(hub: object) -> int:
    """价格来源里的 hub 名 → region_id；认不出就回落到吉他。

    `settings.json` 是可手改的，认不出的 hub 名不能让整页炸掉（`KeyError`）。
    """
    return TRADE_HUB_IDS.get(str(hub or ""), TRADE_HUB_IDS["Jita"])


def _positive_mult(raw: object, default: float = 1.0) -> float:
    """倍率一律取正数；非数值 / 非正数回落 `default`（同 `get_material_price_mult`）。"""
    try:
        value = float(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


def _items_total_text(total: dict | None) -> str:
    """机库底部总额文案。

    `total` 是 `inventory_manager.get_total_value(hangar, "sell")` 的返回值（None = 空态）。
    离群卖单价的行已被服务层剔出 `market_total`，这里把「剔了多少」说出来 ——
    否则用户看到表里几行上亿的数字、总额却小得多，会以为算错了。
    """
    if not total:
        return "按卖单价格: -- ISK"
    text = f"按卖单价格: {float(total.get('market_total') or 0):,.0f} ISK"
    count = int(total.get("unreliable_count") or 0)
    if count:
        # 措辞用「市价不可信」而不是「卖单价离群」：判据同时覆盖「卖侧太薄」与「没有买盘」两支
        text += f"（{count} 项市价不可信，{float(total.get('unreliable_total') or 0):,.0f} ISK 未计入）"
    return text


class _InventoryLoadWorker(ManagedWorker):
    """后台异步加载仓库页全部数据（init_db + 机库 + 物品 + 市场分类 + 蓝图与经济指标）。"""

    finished_signal = Signal(int, dict)

    def __init__(
        self,
        gen: int,
        db_inited: bool,
        hangar_index: int,
        cached_categories: list[dict] | None,
        cached_tech_levels: dict[int, int] | None,
        cached_reaction_ids: set[int] | None,
    ) -> None:
        super().__init__(None)
        self._gen = gen
        self._db_inited = db_inited
        self._hangar_index = hangar_index
        self._cached_categories = cached_categories
        self._cached_tech_levels = cached_tech_levels
        self._cached_reaction_ids = cached_reaction_ids

    def run(self) -> None:
        from core.container import get_container
        from core.logger import log
        from services.inventory_manager import (
            get_blueprint_materials_batch,
            get_blueprint_product_info_batch,
            get_blueprint_reaction_ids,
            get_blueprint_status_map,
            get_blueprint_tech_levels,
            get_blueprints,
            get_hangars,
            get_items,
            get_total_value,
            init_db,
        )
        from services.name_resolver import resolve_system_display_names_batch

        try:
            if not self._db_inited:
                init_db()

            raw_hangars = get_hangars()
            systems = resolve_system_display_names_batch(
                [h["solar_system_id"] for h in raw_hangars if h.get("solar_system_id")]
            )
            hangars: list[dict] = []
            for hangar in raw_hangars:
                label = hangar["name"]
                sid = hangar.get("solar_system_id")
                if sid and sid in systems:
                    label = f"{label} ({systems[sid]})"
                hangars.append({**hangar, "label": label})

            if hangars:
                hangar_index = min(self._hangar_index, len(hangars) - 1)
                current_hangar_id = hangars[hangar_index]["id"]
            else:
                hangar_index = 0
                current_hangar_id = None

            if current_hangar_id is not None:
                items = get_items(current_hangar_id)
                total_text = _items_total_text(get_total_value(current_hangar_id, "sell"))
            else:
                items = []
                total_text = _items_total_text(None)

            categories = self._cached_categories
            category_error = ""
            if not categories:
                categories = [{"name": "全部", "id": None}]
                try:
                    for mgid, name in get_container().item_repo.get_root_market_categories():
                        if name:
                            categories.append({"name": name, "id": mgid})
                except Exception:
                    log.exception("加载市场分类失败")
                    category_error = "市场分类加载失败，详见日志"

            tech_levels = self._cached_tech_levels or get_blueprint_tech_levels()
            reaction_ids = self._cached_reaction_ids or get_blueprint_reaction_ids()

            blueprints = get_blueprints(current_hangar_id)
            try:
                from services.plan_execution import get_occupied_blueprint_ids

                occupied = get_occupied_blueprint_ids()
            except Exception:
                occupied = set()

            product_info = get_blueprint_product_info_batch([bp["blueprint_type_id"] for bp in blueprints])
            bp_rows: list[dict] = []
            for bp in blueprints:
                bp["occupied"] = bp["id"] in occupied
                bpid = bp["blueprint_type_id"]
                info = product_info.get(bpid)
                if info:
                    bp["product_type_id"] = info["product_type_id"]
                    bp["product_name"] = info["product_name"]
                    bp["product_quantity"] = info["product_quantity"]
                    bp["base_time"] = info["base_time"]
                else:
                    bp["product_type_id"] = None
                    bp["product_name"] = "-"
                    bp["product_quantity"] = 1
                    bp["base_time"] = 0
                if not bp.get("zh_name") and bp.get("product_name") and bp["product_name"] != "-":
                    bp["display_name"] = bp["product_name"].replace(" II", "蓝图 II").replace(" I", "蓝图 I")
                bp["tech_level"] = tech_levels.get(bpid, 1)
                bp["is_reaction"] = bpid in reaction_ids
                bp_rows.append(bp)

            status_map = get_blueprint_status_map(bp_rows)
            for row in bp_rows:
                row["status"] = status_map.get(row["id"], "-")

            if bp_rows:
                settings = get_price_settings()
                mat_region = _hub_region(settings.get("mat_hub"))
                prod_region = _hub_region(settings.get("prod_hub"))
                mat_price_type = str(settings.get("mat_price_type") or "sell")
                prod_price_type = str(settings.get("prod_price_type") or "sell")
                mat_mult = _positive_mult(settings.get("mat_mult"))
                prod_mult = _positive_mult(settings.get("prod_mult"))

                bp_materials = get_blueprint_materials_batch([r["blueprint_type_id"] for r in bp_rows])
                material_ids = {mid for mats in bp_materials.values() for mid, _ in mats}
                product_ids = {r["product_type_id"] for r in bp_rows if r.get("product_type_id")}

                repo = get_container().market_repo
                mat_prices = (
                    dict(repo.get_prices_by_region(sorted(material_ids), mat_region, mat_price_type))
                    if material_ids
                    else {}
                )
                prod_prices = (
                    dict(repo.get_prices_by_region(sorted(product_ids), prod_region, prod_price_type))
                    if product_ids
                    else {}
                )

                for row in bp_rows:
                    materials = bp_materials.get(row["blueprint_type_id"], [])
                    total_cost = sum(qty * mat_prices[mid] * mat_mult for mid, qty in materials if mat_prices.get(mid))
                    product_id = row.get("product_type_id")
                    product_price = prod_prices.get(product_id) if product_id else None
                    row["material_cost"] = total_cost if total_cost > 0 else None
                    row["revenue"] = (
                        (product_price * prod_mult * row.get("product_quantity", 1)) if product_price else None
                    )
                    cost, revenue = row["material_cost"], row["revenue"]
                    row["margin"] = ((revenue - cost) / cost * 100) if (cost and revenue) else None

            self.finished_signal.emit(
                self._gen,
                {
                    "hangars": hangars,
                    "hangar_index": hangar_index,
                    "current_hangar_id": current_hangar_id,
                    "items": items,
                    "total_text": total_text,
                    "categories": categories,
                    "category_error": category_error,
                    "tech_levels": tech_levels,
                    "reaction_ids": reaction_ids,
                    "bp_rows": bp_rows,
                },
            )
        except Exception as ex:
            log.exception("仓库后台加载失败")
            self.finished_signal.emit(
                self._gen,
                {
                    "hangars": [],
                    "hangar_index": 0,
                    "current_hangar_id": None,
                    "items": [],
                    "total_text": _items_total_text(None),
                    "categories": self._cached_categories or [{"name": "全部", "id": None}],
                    "category_error": "",
                    "tech_levels": self._cached_tech_levels or {},
                    "reaction_ids": self._cached_reaction_ids or set(),
                    "bp_rows": [],
                    "error": str(ex),
                },
            )
        finally:
            try:
                get_container().db.close_thread_connections()
            except Exception:
                log.debug("关闭仓库加载线程数据库连接失败", exc_info=True)


class InventoryBridge(QObject):
    """仓库页（机库 + 蓝图）的 QML 后端。"""

    hangarChanged = Signal()  # 机库列表 / 当前机库
    itemsChanged = Signal()  # 机库物品表 + 统计
    blueprintsChanged = Signal()  # 蓝图表 + 统计 + 过滤器
    selectionChanged = Signal()  # 选中集（含修订号）
    priceSettingsChanged = Signal()  # 蓝图管理的价格来源设置变化（QML 重读 priceSettings）
    loadingChanged = Signal()  # 异步首次加载 / 刷新态
    _domainEventTriggered = Signal(str)

    def __init__(self, shell: object | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._shell = shell
        self._db_inited = False
        self._initialized = False
        self._dirty = True
        self._last_loaded_ts = 0.0
        self._loading = False
        self._load_gen = 0
        self._load_worker: QThread | None = None
        self._active_load_workers: list[_InventoryLoadWorker] = []

        # ── 机库 ──
        self._hangars: list[dict] = []
        self._hangar_index = 0
        self._current_hangar_id: int | None = None
        self._items = InvQmlModel()
        self._items_count = ""
        self._items_total = _items_total_text(None)
        self._item_selection: set[int] = set()

        # ── 蓝图 ──
        self._blueprints = BlueprintQmlModel()
        self._bp_all_rows: list[dict] = []
        self._bp_count = ""
        self._bp_type_index = 0
        self._bp_tech_index = 0
        self._bp_market_index = 0
        self._bp_search = ""
        self._bp_selection: set[int] = set()
        self._bp_categories: list[dict] = [{"name": "全部", "id": None}]
        #: 市场分类加载失败时的说明（非空就拼进蓝图表的状态文案，见 `_load_market_categories`）
        self._bp_category_error = ""
        self._bp_tech_levels: dict[int, int] = {}
        self._bp_reaction_ids: set[int] = set()
        self._selection_revision = 0
        self._item_sort_col = -1
        self._item_sort_asc = True
        self._bp_sort_col = -1
        self._bp_sort_asc = True

        self._event_unsubs: list[Any] = []
        self._domainEventTriggered.connect(self._on_domain_event)
        bus = get_event_bus()
        for event_name in (EVENT_PLANS_CHANGED, EVENT_HANGAR_CONFIG_CHANGED, EVENT_PRICES_UPDATED):
            self._event_unsubs.append(
                bus.subscribe(event_name, lambda _payload, ev=event_name: self._domainEventTriggered.emit(ev))  # type: ignore[misc]
            )
        unsubs = self._event_unsubs
        self.destroyed.connect(lambda: [u() for u in unsubs])

    loading = Property(bool, lambda self: self._loading, notify=loadingChanged)

    def _ensure_db(self) -> None:
        if not self._db_inited:
            from services.inventory_manager import init_db

            init_db()
            self._db_inited = True

    def mark_dirty(self) -> None:
        self._dirty = True

    @Slot(str)
    def _on_domain_event(self, event_name: str) -> None:
        """响应领域事件：先标脏；计划变更刷新蓝图占用，机库变更按需异步重载。"""
        self._dirty = True
        if event_name == EVENT_PLANS_CHANGED:
            self.loadBlueprints()
        elif event_name == EVENT_HANGAR_CONFIG_CHANGED and self._initialized:
            self._start_async_refresh()

    def _discard_load_worker(self, worker: _InventoryLoadWorker) -> None:
        if worker in self._active_load_workers:
            self._active_load_workers.remove(worker)
        if self._load_worker is worker:
            self._load_worker = None

    def shutdown(self) -> None:
        """取消领域事件订阅并安全收尾后台加载线程。"""
        from shiboken6 import isValid

        from ui_qml.workers.lifecycle import drop_worker

        if isValid(self):
            self._load_gen += 1
            workers: list[Any] = list(self._active_load_workers)
            self._active_load_workers.clear()
            if self._load_worker is not None and self._load_worker not in workers:
                workers.append(self._load_worker)
            self._load_worker = None
            for w in workers:
                if isValid(w):
                    drop_worker(w, wait_ms=3000)
        while self._event_unsubs:
            unsub = self._event_unsubs.pop()
            unsub()

    # ═══════════════════════════════════════════════════════════
    #  选中集（两个 Tab 共用一套实现，各自持一份）
    # ═══════════════════════════════════════════════════════════

    selectionRevision = Property(int, lambda self: self._selection_revision, notify=selectionChanged)

    #: 选中集整批给出。
    #:
    #: 别让 delegate 逐格判断选中（`selectedItemRows.indexOf(row)`）：一张 8 列 × 25 行的表，
    #: 每次选中变化就是 **200 次跨 QML/Python 调用**（实测），点一下就能感觉到卡。
    #: QML 侧读一次列表再 `indexOf` 判断，一次选中变化只剩 1 次跨边界。
    selectedItemRows = Property(list, lambda self: sorted(self._item_selection), notify=selectionChanged)
    selectedBlueprintRows = Property(list, lambda self: sorted(self._bp_selection), notify=selectionChanged)

    @Slot(int)
    def selectItemRow(self, row: int) -> None:
        """机库表：普通=只选它，Ctrl=切换，Shift=区间。"""
        self._item_selection = self._apply_selection(
            self._item_selection, row, self._items.rowCount(), anchor_attr="_item_anchor"
        )
        self._notify_selection()

    @Slot(int)
    def selectBlueprintRow(self, row: int) -> None:
        self._bp_selection = self._apply_selection(
            self._bp_selection, row, self._blueprints.rowCount(), anchor_attr="_bp_anchor"
        )
        self._notify_selection()

    def _modifiers(self) -> Qt.KeyboardModifier:
        """当前修饰键。**留成方法是为了可测**：PySide6 的 `QGuiApplication` 是 C++ 类型，
        测试里 `monkeypatch.setattr` 它不生效（静默失败），只能从这一层注入。
        """
        return QGuiApplication.keyboardModifiers()

    # ═══════════════════════════════════════════════════════════
    #  表头排序
    # ═══════════════════════════════════════════════════════════

    itemSortChanged = Signal()
    blueprintSortChanged = Signal()

    itemSortableColumns = Property(list, lambda self: sorted(self._items.SORTABLE), constant=True)
    blueprintSortableColumns = Property(list, lambda self: sorted(self._blueprints.SORTABLE), constant=True)
    itemSortColumn = Property(int, lambda self: self._item_sort_col, notify=itemSortChanged)
    itemSortAscending = Property(bool, lambda self: self._item_sort_asc, notify=itemSortChanged)
    blueprintSortColumn = Property(int, lambda self: self._bp_sort_col, notify=blueprintSortChanged)
    blueprintSortAscending = Property(bool, lambda self: self._bp_sort_asc, notify=blueprintSortChanged)

    @Slot(int)
    def sortItems(self, column: int) -> None:
        """表头点列排序（再点同列反向）。排序键在模型里，见 `InvTableModel.sort`。"""
        asc = not (self._item_sort_col == column and self._item_sort_asc)
        self._item_sort_col = column
        self._item_sort_asc = asc
        keep = self._selected_ids(self._items, self._item_selection)
        self._items.sort(column, Qt.SortOrder.AscendingOrder if asc else Qt.SortOrder.DescendingOrder)
        # 排序会重排行号 —— 选中集按 **id** 找回新行号，别让选中集指到别的物品上
        self._item_selection = self._rows_of_ids(self._items, keep)
        self._notify_selection()
        self.itemSortChanged.emit()

    @Slot(int)
    def sortBlueprints(self, column: int) -> None:
        asc = not (self._bp_sort_col == column and self._bp_sort_asc)
        self._bp_sort_col = column
        self._bp_sort_asc = asc
        keep = self._selected_ids(self._blueprints, self._bp_selection)
        self._blueprints.sort(column, Qt.SortOrder.AscendingOrder if asc else Qt.SortOrder.DescendingOrder)
        self._bp_selection = self._rows_of_ids(self._blueprints, keep)
        self._notify_selection()
        self.blueprintSortChanged.emit()

    @staticmethod
    def _selected_ids(model: Any, selection: set[int]) -> set:
        rows = model.rows()
        return {rows[r].get("id") for r in selection if 0 <= r < len(rows)}

    @staticmethod
    def _rows_of_ids(model: Any, ids: set) -> set[int]:
        return {i for i, r in enumerate(model.rows()) if r.get("id") in ids}

    def _notify_selection(self) -> None:
        """选中集变了：先灌进模型（delegate 靠 `model.selected` 画高亮），再通知 QML。

        **必须在 `self._item_selection = ...` 赋值之后调用**：本方法读的是当前字段值，
        而 `_apply_selection` 是「返回新集合、由调用方赋值」，在它内部调用时赋值还没发生
        —— 灌给模型的是旧集合，`set_selection` 发现没变化直接返回，`dataChanged`
        一次都不发（实测：桥里选中对了、画面高亮纹丝不动）。

        **高亮必须走模型角色**：早先的做法是 QML 侧派生一个 `readonly property var`
        集合再逐格 `indexOf`。注意它不只是慢 —— 实测那个派生绑定**根本不随选中变化
        重算**（依赖没建立起来），表现为「点了这行、高亮不动」，看着就像选中了别的行。
        走 `dataChanged` 是 TableView 的原生机制，一定会刷新。
        """
        self._items.set_selection(self._item_selection)
        self._blueprints.set_selection(self._bp_selection)
        self._selection_revision += 1
        self.selectionChanged.emit()

    def _apply_selection(self, current: set[int], row: int, total: int, *, anchor_attr: str) -> set[int]:
        """普通=只选它，Ctrl=切换，Shift=从锚点连选到该行（对齐计划表的选中语义）。

        锚点**两张表各存一份**：共用会让「机库表 Shift 连选」被蓝图表的点击带偏。
        """
        if not 0 <= row < total:
            return current
        anchor = int(getattr(self, anchor_attr, -1))
        modifiers = self._modifiers()
        if modifiers & Qt.KeyboardModifier.ControlModifier:
            result = set(current)
            result.symmetric_difference_update({row})
        elif modifiers & Qt.KeyboardModifier.ShiftModifier and current:
            first, last = sorted((anchor if anchor >= 0 else row, row))
            result = set(range(first, last + 1))
        else:
            result = {row}
        setattr(self, anchor_attr, row)
        return result

    _item_anchor = -1
    _bp_anchor = -1

    @Slot(int, result=list)
    def itemsForMenu(self, row: int) -> list[int]:
        """右键作用的行集：点中的行不在选中集里就只作用于它（对齐 QAbstractItemView）。"""
        if row in self._item_selection:
            return sorted(self._item_selection)
        self._item_selection = {row}
        self._notify_selection()
        return [row]

    @Slot(int, result=list)
    def blueprintsForMenu(self, row: int) -> list[int]:
        if row in self._bp_selection:
            return sorted(self._bp_selection)
        self._bp_selection = {row}
        self._notify_selection()
        return [row]

    # ═══════════════════════════════════════════════════════════
    #  Tab 1：机库管理
    # ═══════════════════════════════════════════════════════════

    itemModel = Property(QObject, lambda self: self._items, constant=True)

    @Property(list, constant=True)
    def itemColumns(self) -> list[dict]:
        """机库表列定义（标题 + 初始宽度 + 对齐）。

        **宽度元组的项数必须与 `InvTableModel._HEADERS` 相等** —— 下面是
        `zip(..., strict=True)`，项数不一致会当场 `ValueError`（列增删时两处一起改）。
        表头与单元格都读同一份 `alignRight`（别在 QML 里按列号区间特判）。
        """
        from ui_qml.models.inventory_helpers import InvTableModel

        # (宽度, 右对齐)
        columns = (
            (36, False),
            (220, False),
            (90, True),
            (110, True),
            (80, True),
            (80, True),
            (80, True),
            (110, True),
            (120, True),
            (90, False),
        )
        return [
            {"title": title, "width": width, "alignRight": align_right}
            for title, (width, align_right) in zip(InvTableModel._HEADERS, columns, strict=True)
        ]

    itemCountText = Property(str, lambda self: self._items_count, notify=itemsChanged)
    itemTotalText = Property(str, lambda self: self._items_total, notify=itemsChanged)

    hangarNames = Property(list, lambda self: [h.get("label", "") for h in self._hangars], notify=hangarChanged)
    hangarIndex = Property(int, lambda self: self._hangar_index, notify=hangarChanged)

    @Slot(int)
    def setHangarIndex(self, index: int) -> None:
        if 0 <= index < len(self._hangars) and index != self._hangar_index:
            self._hangar_index = index
            self._current_hangar_id = self._hangars[index]["id"]
            self._item_selection = set()
            self._bp_selection = set()
            self.hangarChanged.emit()
            self.refreshItems()
            self.loadBlueprints()

    def _reload_hangars(self) -> None:
        from services.inventory_manager import get_hangars
        from services.name_resolver import resolve_system_display_names_batch

        hangars = get_hangars()
        systems = resolve_system_display_names_batch(
            [h["solar_system_id"] for h in hangars if h.get("solar_system_id")]
        )
        self._hangars = []
        for hangar in hangars:
            label = hangar["name"]
            sid = hangar.get("solar_system_id")
            if sid and sid in systems:
                label = f"{label} ({systems[sid]})"
            self._hangars.append({**hangar, "label": label})
        if self._hangars:
            self._hangar_index = min(self._hangar_index, len(self._hangars) - 1)
            self._current_hangar_id = self._hangars[self._hangar_index]["id"]
        else:
            self._hangar_index = 0
            self._current_hangar_id = None
        self.hangarChanged.emit()

    def _current_hangar_label(self) -> str:
        if 0 <= self._hangar_index < len(self._hangars):
            return str(self._hangars[self._hangar_index].get("label", ""))
        return ""

    @Slot()
    def refreshItems(self) -> None:
        from services.inventory_manager import get_items, get_total_value

        if self._current_hangar_id is None:
            self._items.set_rows([])
            self._items_count = ""
            self._items_total = _items_total_text(None)
            self.itemsChanged.emit()
            return

        items = get_items(self._current_hangar_id)
        self._items.set_rows(items)
        self._items_count = f"共 {len(items)} 项"
        # 总额直接取服务层口径（**不在桥里再 sum 一遍**）：表里第 9 列标出的离群卖单价
        # 已被同一个判据剔出合计，桥自己算就会与列上数字打架 —— 这正是本 bug 的形态。
        self._items_total = _items_total_text(get_total_value(self._current_hangar_id, "sell"))
        self.itemsChanged.emit()

    @Slot(int, result=dict)
    def itemMenuState(self, row: int) -> dict:
        """右键菜单要的状态：单行才给「编辑数量」，并给出可移动的目标机库。"""
        rows = self.itemsForMenu(row)
        targets = [h for h in self._hangars if h["id"] != self._current_hangar_id]
        single_item = self._items.item_at(int(rows[0])) if len(rows) == 1 else None
        return {
            "valid": bool(rows),
            "count": len(rows),
            "single": len(rows) == 1,
            "name": self._item_name(single_item) if single_item else "",
            "type_id": int(single_item.get("type_id") or 0) if single_item else 0,
            "moveTargets": [{"id": h["id"], "name": h["label"]} for h in targets],
        }

    # ── 机库：按钮动作（对话框仍是 Widgets）────────────────────

    @Slot(str)
    def runClipboardImport(self, mode: str) -> None:
        """库存修正（full）/ 增量粘贴（incremental）—— 走既有的审阅对话框。"""
        if self._current_hangar_id is None:
            return
        from ui_qml.bridge.review_bridge import run_clipboard_import

        run_clipboard_import(
            self._current_hangar_id,
            self._current_hangar_label(),
            None,
            mode=mode,
        )
        self.refreshItems()
        get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"hangar_id": self._current_hangar_id})

    @Slot()
    def importPurchasesFromClipboard(self) -> None:
        """从钱包交易记录粘贴购买记录（「钱包 → 交易记录」的负 ISK 行）→ 选机库 → 按单价入库。

        按钮名就叫「从钱包交易记录粘贴」：叫「从剪贴板导入」时用户分不清它和
        「增量粘贴」（那个读的是游戏里的**物品清单**），两个都以剪贴板为入口。
        与「增量粘贴」的差别：这里读的是**带单价的市场明细**，成本跟着记录走；
        目标机库现选（默认当前机库），见 `review_bridge.run_purchase_import`。
        """
        from ui_qml.bridge.review_bridge import run_purchase_import

        summary = run_purchase_import(self._current_hangar_id, None)
        if summary:
            self.refreshItems()
            self._set_items_hint(summary)
            get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"hangar_id": self._current_hangar_id})

    @Slot()
    def openMaterialCoverage(self) -> None:
        if self._current_hangar_id is None:
            return
        from ui_qml.bridge.material_coverage_bridge import MaterialCoverageQmlDialog

        parent = None
        MaterialCoverageQmlDialog(self._current_hangar_id, self._current_hangar_label(), parent).show()

    @Slot(int)
    def editItemQuantity(self, row: int) -> None:
        from PySide6.QtWidgets import QDialog

        from services.inventory_manager import update_quantity
        from ui_qml.bridge.hangar_dialogs import EditQtyQmlDialog

        item = self._items.item_at(row)
        if not item:
            return
        parent = None
        dialog = EditQtyQmlDialog(self._item_name(item), item["quantity"], parent)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.quantity() >= 0:
            update_quantity(item["id"], dialog.quantity())
            self.refreshItems()
            get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"hangar_id": self._current_hangar_id})

    @Slot("QVariantList")
    def deleteItems(self, rows: list) -> None:
        from services.inventory_manager import remove_item

        removed = False
        for row in rows:
            item = self._items.item_at(int(row))
            if item:
                remove_item(item["id"])
                removed = True
        self.refreshItems()
        if removed:
            get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"hangar_id": self._current_hangar_id})

    @Slot("QVariantList", int)
    def moveItems(self, rows: list, target_id: int) -> None:
        from services.inventory_manager import move_items

        ids = []
        for row in rows:
            item = self._items.item_at(int(row))
            if item:
                ids.append(item["id"])
        if ids:
            move_items(ids, target_id)
            self.refreshItems()
            get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"hangar_id": self._current_hangar_id})

    @Slot("QVariantList")
    def editItemsCost(self, rows: list) -> None:
        """批量设置成本价：**所选贸易中心**的卖价/买价/均价 × 材料倍率，或手动输入。

        早先这里把 region 写死成吉他（`TRADE_HUB_IDS["Jita"]`），用户报「没法设置其他
        贸易中心的价格」—— 说的就是这个窗口（机库表右键「编辑成本价」弹的）。
        现在用对话框里选中的贸易中心；认不出的名字回落吉他（见 `_hub_region`）。
        """
        from PySide6.QtWidgets import QDialog

        from services.inventory_manager import update_cost_price
        from ui_qml.bridge.hangar_dialogs import BatchCostPriceQmlDialog

        items: list[dict] = []
        for row in rows:
            item = self._items.item_at(int(row))
            if item:
                items.append(item)
        if not items:
            return

        parent = None
        dialog = BatchCostPriceQmlDialog(parent)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        source = dialog.price_type()
        updated = 0
        skipped: list[str] = []
        if source == "manual":
            manual = dialog.manual_price()
            for item in items:
                update_cost_price(item["id"], manual)
                updated += 1
        else:
            discount = dialog.discount()
            region_id = _hub_region(dialog.hub_name())
            prices = dict(self._market_repo().get_prices_by_region([it["type_id"] for it in items], region_id, source))
            for item in items:
                base = prices.get(item["type_id"])
                if base is None:
                    skipped.append(self._item_name(item))
                    continue
                update_cost_price(item["id"], round(base * discount, 2))
                updated += 1

        self.refreshItems()
        if updated:
            get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"hangar_id": self._current_hangar_id})
        message = f"已更新 {updated} 项成本价"
        if skipped:
            shown = "、".join(skipped[:3])
            if len(skipped) > 3:
                shown += " 等"
            message += f"；{len(skipped)} 项无市场价未更新（{shown}）"
        self._set_items_hint(message)

    @Slot("QVariantList")
    def copyItemNames(self, rows: list) -> None:
        names = [self._item_name(self._items.item_at(int(r)) or {}) for r in rows]
        self._copy("\n".join(n for n in names if n))

    @Slot("QVariantList")
    def copyItemTypeIds(self, rows: list) -> None:
        ids = []
        for row in rows:
            item = self._items.item_at(int(row))
            if item:
                ids.append(str(item["type_id"]))
        self._copy("\n".join(ids))

    @staticmethod
    def _item_name(item: dict) -> str:
        return str(item.get("display_name") or item.get("zh_name") or item.get("en_name") or item.get("type_id", ""))

    def _set_items_hint(self, text: str) -> None:
        self._items_count = text
        self.itemsChanged.emit()

    # ═══════════════════════════════════════════════════════════
    #  Tab 2：蓝图管理
    # ═══════════════════════════════════════════════════════════

    blueprintModel = Property(QObject, lambda self: self._blueprints, constant=True)

    @Property(list, constant=True)
    def blueprintColumns(self) -> list[dict]:
        """蓝图表列定义（固定宽度，避免按内容扫描全表卡顿 —— 与 Widgets 版同款）。

        每项带 `alignRight`：数值列右对齐、「名称/产物名/状态」等文字列左对齐。
        表头与单元格**都读这一份**，别在 QML 里按列号特判。

        元组项数必须与 `BlueprintTableModel._HEADERS` 相等 —— 下面是
        `zip(..., strict=True)`，项数不一致会当场 `ValueError`（列增删时两处一起改）。
        """
        from ui_qml.models.inventory_helpers import BlueprintTableModel

        # (宽度, 右对齐)；「每流程利润」在「销售收入」后、「利润率」前
        # 末列「蓝图成本」= T2/T3 BPC 的期望单流程成本（T1 显示 —）
        columns = (
            (28, False),
            (160, False),
            (90, True),
            (60, True),
            (60, True),
            (130, True),
            (90, True),
            (70, True),
            (100, True),
            (100, True),
            (110, True),
            (80, True),
            (140, False),
            (110, True),
        )
        return [
            {"title": title, "width": width, "alignRight": align_right}
            for title, (width, align_right) in zip(BlueprintTableModel._HEADERS, columns, strict=True)
        ]

    blueprintCountText = Property(str, lambda self: self._bp_count, notify=blueprintsChanged)
    typeFilters = Property(list, lambda self: list(_TYPE_FILTERS), constant=True)
    techFilters = Property(list, lambda self: list(_TECH_FILTERS), constant=True)
    marketCategories = Property(list, lambda self: self._bp_categories, notify=blueprintsChanged)
    typeFilterIndex = Property(int, lambda self: self._bp_type_index, notify=blueprintsChanged)
    techFilterIndex = Property(int, lambda self: self._bp_tech_index, notify=blueprintsChanged)
    marketFilterIndex = Property(int, lambda self: self._bp_market_index, notify=blueprintsChanged)
    searchText = Property(str, lambda self: self._bp_search, notify=blueprintsChanged)

    @Slot(int)
    def setTypeFilterIndex(self, index: int) -> None:
        if 0 <= index < len(_TYPE_FILTERS) and index != self._bp_type_index:
            self._bp_type_index = index
            self.applyBlueprintFilter()

    @Slot(int)
    def setTechFilterIndex(self, index: int) -> None:
        if 0 <= index < len(_TECH_FILTERS) and index != self._bp_tech_index:
            self._bp_tech_index = index
            self.applyBlueprintFilter()

    @Slot(int)
    def setMarketFilterIndex(self, index: int) -> None:
        if 0 <= index < len(self._bp_categories) and index != self._bp_market_index:
            self._bp_market_index = index
            self.applyBlueprintFilter()

    @Slot(str)
    def setBlueprintSearch(self, text: str) -> None:
        self._bp_search = str(text)
        self.applyBlueprintFilter()

    def _load_market_categories(self) -> None:
        from core.container import get_container

        self._bp_categories = [{"name": "全部", "id": None}]
        self._bp_category_error = ""
        try:
            for mgid, name in get_container().item_repo.get_root_market_categories():
                if name:
                    self._bp_categories.append({"name": name, "id": mgid})
        except Exception:  # 吞的是「读 reference.db 市场分类」失败（库缺失/被占用/表结构不符）
            from core.logger import log

            log.exception("加载市场分类失败")
            # 分类下拉会只剩「全部」——与「这个库确实没有分类」外观相同，必须让用户知道是读取失败。
            self._bp_category_error = "市场分类加载失败，详见日志"
        self.blueprintsChanged.emit()

    @Slot()
    def loadBlueprints(self) -> None:
        """从 user_blueprints 载入蓝图并算好经济指标（占用标记、产物信息、成本/收入/利润率）。"""
        from core.container import get_container
        from services.inventory_manager import (
            get_blueprint_product_info_batch,
            get_blueprint_status_map,
            get_blueprint_tech_levels,
            get_blueprints,
        )

        if not self._bp_tech_levels:
            self._bp_tech_levels = get_blueprint_tech_levels()
        if not self._bp_reaction_ids:
            from services.inventory_manager import get_blueprint_reaction_ids

            self._bp_reaction_ids = get_blueprint_reaction_ids()

        blueprints = get_blueprints(self._current_hangar_id)
        try:
            from services.plan_execution import get_occupied_blueprint_ids

            occupied = get_occupied_blueprint_ids()
        except Exception:
            occupied = set()

        product_info = get_blueprint_product_info_batch([bp["blueprint_type_id"] for bp in blueprints])

        rows: list[dict] = []
        for bp in blueprints:
            bp["occupied"] = bp["id"] in occupied
            bpid = bp["blueprint_type_id"]
            info = product_info.get(bpid)
            if info:
                bp["product_type_id"] = info["product_type_id"]
                bp["product_name"] = info["product_name"]
                bp["product_quantity"] = info["product_quantity"]
                bp["base_time"] = info["base_time"]
            else:
                bp["product_type_id"] = None
                bp["product_name"] = "-"
                bp["product_quantity"] = 1
                bp["base_time"] = 0
            if not bp.get("zh_name") and bp.get("product_name") and bp["product_name"] != "-":
                bp["display_name"] = bp["product_name"].replace(" II", "蓝图 II").replace(" I", "蓝图 I")
            bp["tech_level"] = self._bp_tech_levels.get(bpid, 1)
            bp["is_reaction"] = bpid in self._bp_reaction_ids
            rows.append(bp)

        # 「状态」列：**批量取一次**（蓝图表 1300+ 行，逐行查会卡死）；按蓝图行 id 回填
        status_map = get_blueprint_status_map(rows)
        for row in rows:
            row["status"] = status_map.get(row["id"], "-")

        self._bp_all_rows = rows
        self._calc_economics()
        self.applyBlueprintFilter()
        _ = get_container  # 保持导入（供子类/后续使用）

    def _calc_economics(self) -> None:
        """批量算材料成本 / 销售收入 / 利润率（原来的 1300 次逐条查询已批量化）。

        价格口径**整份跟随工业页工具栏的「双行价格设置」**（`settings.json` 的
        `price_settings`）：材料按 `mat_hub` + `mat_price_type` + `mat_mult`，
        销售收入按 `prod_hub` + `prod_price_type` + `prod_mult`。

        早先这里两句写死了「吉他（10000002）的卖单价」，于是用户在蓝图管理页改了
        价格来源也看不出任何变化 —— 用户报的「没有配置项 / 数字不动」就是它。
        材料与产品的价格类型**可能不同**（一个买单价、一个卖单价），所以是两个
        独立批量查询，不能合成一次。
        """
        if not self._bp_all_rows:
            return
        from services.inventory_manager import get_blueprint_materials_batch

        settings = get_price_settings()
        mat_region = _hub_region(settings.get("mat_hub"))
        prod_region = _hub_region(settings.get("prod_hub"))
        mat_price_type = str(settings.get("mat_price_type") or "sell")
        prod_price_type = str(settings.get("prod_price_type") or "sell")
        mat_mult = _positive_mult(settings.get("mat_mult"))
        prod_mult = _positive_mult(settings.get("prod_mult"))

        bp_materials = get_blueprint_materials_batch([r["blueprint_type_id"] for r in self._bp_all_rows])

        material_ids: set[int] = set()
        for mats in bp_materials.values():
            for mid, _ in mats:
                material_ids.add(mid)
        product_ids: set[int] = {r["product_type_id"] for r in self._bp_all_rows if r.get("product_type_id")}

        repo = self._market_repo()
        mat_prices: dict[int, float] = {}
        prod_prices: dict[int, float] = {}
        if material_ids:
            mat_prices = dict(repo.get_prices_by_region(sorted(material_ids), mat_region, mat_price_type))
        if product_ids:
            prod_prices = dict(repo.get_prices_by_region(sorted(product_ids), prod_region, prod_price_type))

        for row in self._bp_all_rows:
            materials = bp_materials.get(row["blueprint_type_id"], [])
            total_cost = sum(qty * mat_prices[mid] * mat_mult for mid, qty in materials if mat_prices.get(mid))
            product_id = row.get("product_type_id")
            product_price = prod_prices.get(product_id) if product_id else None

            row["material_cost"] = total_cost if total_cost > 0 else None
            row["revenue"] = (product_price * prod_mult * row.get("product_quantity", 1)) if product_price else None
            cost, revenue = row["material_cost"], row["revenue"]
            row["margin"] = ((revenue - cost) / cost * 100) if (cost and revenue) else None

    @Slot()
    def refreshEconomics(self) -> None:
        self._calc_economics()
        self.applyBlueprintFilter()

    # ── 蓝图管理：价格来源（与工业页工具栏**同一份**设置）────────

    @Property(list, constant=True)
    def hubs(self) -> list[str]:
        return list(TRADE_HUBS)

    @Property(list, constant=True)
    def priceTypes(self) -> list[dict]:
        return [{"value": value, "label": label} for value, label in PRICE_TYPES]

    @Property(dict, notify=priceSettingsChanged)
    def priceSettings(self) -> dict:
        return get_price_settings()

    @Slot(str, "QVariant")
    def setPriceSetting(self, key: str, value: Any) -> None:
        """改一项价格来源设置：落盘 → 通知 QML 回读 → 用新口径重算蓝图表。

        键名与 `services.user_settings` 的 `price_settings` 完全一致：
        `mat_hub` / `mat_price_type` / `mat_mult` / `prod_hub` / `prod_price_type` / `prod_mult`。
        **值没变就不落盘也不重算** —— 倍率微调框每次失焦都会回调一次。
        """
        settings = dict(get_price_settings())
        if settings.get(key) == value:
            return
        settings[key] = value
        save_settings({"price_settings": settings})
        self.priceSettingsChanged.emit()
        self.refreshEconomics()

    @Slot()
    def applyBlueprintFilter(self) -> None:
        """类型 / 科技等级 / 市场分类 / 搜索 —— 全部在已载入的行上过滤。"""
        rows = self._bp_all_rows
        type_sel = _TYPE_FILTERS[self._bp_type_index]
        if type_sel == "蓝图原图":
            rows = [r for r in rows if r.get("is_bpo") and not r.get("is_reaction")]
        elif type_sel == "蓝图拷贝":
            rows = [r for r in rows if not r.get("is_bpo") and not r.get("is_reaction")]
        elif type_sel == "反应公式":
            rows = [r for r in rows if r.get("is_reaction")]

        tech_sel = _TECH_FILTERS[self._bp_tech_index]
        if tech_sel != "全部":
            target = int(tech_sel[1])
            rows = [r for r in rows if r.get("tech_level") == target]

        market_id = self._bp_categories[self._bp_market_index]["id"] if self._bp_categories else None
        if market_id is not None:
            matching = self._market_descendants(int(market_id))
            rows = [r for r in rows if r.get("product_type_id") in matching]

        search = self._bp_search.strip().lower()
        if search:
            rows = [
                r
                for r in rows
                if search in (r.get("zh_name") or "").lower()
                or search in (r.get("en_name") or "").lower()
                or search in (r.get("product_name") or "").lower()
                or search in str(r.get("blueprint_type_id", ""))
            ]

        self._blueprints.set_rows(rows)
        count_text = f"共 {len(rows)} 个蓝图"
        if self._bp_category_error:
            count_text += f"（{self._bp_category_error}）"
        self._bp_count = count_text
        self.blueprintsChanged.emit()

    def _market_descendants(self, market_group_id: int) -> set[int]:
        from core.container import get_container

        try:
            return set(get_container().item_repo.get_market_descendants(market_group_id))
        except Exception:
            from core.logger import log

            log.exception("获取市场分类后代失败")
            return set()

    @Slot(int, result=dict)
    def blueprintMenuState(self, row: int) -> dict:
        rows = self.blueprintsForMenu(row)
        return {"valid": bool(rows), "count": len(rows), "single": len(rows) == 1}

    @Slot(int)
    def copyBlueprintCell(self, row: int) -> None:
        """单击单元格即复制该格文本（对齐 Widgets 版的 `_on_cell_clicked`）。"""
        item = self._blueprints.row_at(row)
        if item:
            self._copy(self._blueprints._name(item))

    # ── 蓝图：菜单动作（对话框仍是 Widgets）────────────────────

    @Slot("QVariantList")
    def _blueprints_at(self, rows: list) -> list[dict]:
        out = []
        for row in rows:
            item = self._blueprints.row_at(int(row))
            if item:
                out.append(item)
        return out

    @Slot("QVariantList")
    def deleteBlueprints(self, rows: list) -> None:
        from services.inventory_manager import delete_blueprint

        deleted = False
        for bp in self._blueprints_at(rows):
            delete_blueprint(bp["id"])
            deleted = True
        self.loadBlueprints()
        if deleted:
            get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"hangar_id": self._current_hangar_id})

    @Slot("QVariantList")
    def moveBlueprints(self, rows: list) -> None:
        """修改蓝图所在机库（弹出机库选择框）。"""
        from services.inventory_manager import move_blueprints_to_hangar
        from ui_qml.bridge.input_dialog import InputQmlDialog

        blueprints = self._blueprints_at(rows)
        if not blueprints:
            return
        targets = [h for h in self._hangars if h["id"] != self._current_hangar_id]
        if not targets:
            self._set_bp_hint("没有其他机库可移动")
            return
        parent = None
        name, ok = InputQmlDialog.get_item(parent, "移动到", "目标机库:", [h["label"] for h in targets], 0)
        if ok and name:
            target_id = next(h["id"] for h in targets if h["label"] == name)
            move_blueprints_to_hangar([bp["id"] for bp in blueprints], target_id)
            self.loadBlueprints()
            get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"hangar_id": self._current_hangar_id})

    @Slot("QVariantList")
    def setBlueprintCostPerRun(self, rows: list) -> None:
        from services.inventory_manager import update_blueprints_batch
        from ui_qml.bridge.input_dialog import InputQmlDialog

        blueprints = self._blueprints_at(rows)
        if not blueprints:
            return
        parent = None
        value, ok = InputQmlDialog.get_double(
            parent, "每流程成本", "ISK:", float(blueprints[0].get("cost_per_run") or 0)
        )
        if ok:
            update_blueprints_batch([bp["id"] for bp in blueprints], cost_per_run=float(value))
            self.loadBlueprints()
            get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"hangar_id": self._current_hangar_id})

    @Slot("QVariantList")
    def autoFillCostPerRun(self, rows: list) -> None:
        """自动填写每流程成本（T2/T3 发明）：走既有的批量计算 worker。"""
        from ui_qml.bridge.blueprint_actions import auto_fill_cost_per_run

        auto_fill_cost_per_run(self, self._blueprints_at(rows), self._current_hangar_id)

    @Slot()
    def autoFillSelectedBlueprints(self) -> None:
        """工具栏「批量填充 T2/T3 蓝图成本」：作用于蓝图表当前选中行。"""
        if not self._bp_selection:
            self._set_bp_hint("请先在蓝图表选中要填充的 T2/T3 蓝图拷贝")
            return
        self.autoFillCostPerRun(sorted(self._bp_selection))

    @Slot("QVariantList")
    def editBlueprintLevels(self, rows: list) -> None:
        self._edit_numeric(rows, "me_level", "修改蓝图材料效率 (ME)", maximum=10)

    @Slot("QVariantList")
    def editBlueprintTe(self, rows: list) -> None:
        self._edit_numeric(rows, "te_level", "修改蓝图时间效率 (TE)", maximum=20)

    @Slot("QVariantList")
    def editBlueprintRuns(self, rows: list) -> None:
        self._edit_numeric(rows, "runs", "修改流程数", maximum=1_000_000)

    def _edit_numeric(self, rows: list, field: str, title: str, *, maximum: int = 100) -> None:
        from services.inventory_manager import update_blueprints_batch
        from ui_qml.bridge.input_dialog import InputQmlDialog

        blueprints = self._blueprints_at(rows)
        if not blueprints:
            return
        parent = None
        value, ok = InputQmlDialog.get_int(parent, title, "数值:", int(blueprints[0].get(field) or 0), 0, maximum)
        if ok:
            update_blueprints_batch([bp["id"] for bp in blueprints], **{field: value})
            self.loadBlueprints()
            get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"hangar_id": self._current_hangar_id})

    @Slot("QVariantList")
    def showResearchAnalysis(self, rows: list) -> None:
        blueprints = self._blueprints_at(rows)
        if not blueprints:
            return
        from core.container import get_container
        from ui_qml.bridge.research_cost_bridge import ResearchCostQmlDialog as ResearchCostDialog

        bp = blueprints[0]
        name = bp.get("display_name") or bp.get("zh_name") or str(bp["blueprint_type_id"])
        ResearchCostDialog(get_container().db, int(bp["blueprint_type_id"]), name, parent=self._dialog_parent()).show()

    @Slot("QVariantList")
    def addToManufacturingPlan(self, rows: list) -> None:
        """加入制造业规划：调既有的批量入计划编排。"""
        from ui_qml.bridge.blueprint_actions import add_blueprints_to_plan

        add_blueprints_to_plan(self, self._blueprints_at(rows))

    @Slot("QVariantList")
    def addCopyPlan(self, rows: list) -> None:
        from ui_qml.bridge.blueprint_actions import add_research_plan

        add_research_plan(self, self._blueprints_at(rows), "copying")
        get_event_bus().publish(EVENT_PLANS_CHANGED, {"source": "inventory_blueprint"})

    @Slot("QVariantList")
    def addInventionPlan(self, rows: list) -> None:
        from ui_qml.bridge.blueprint_actions import add_research_plan

        add_research_plan(self, self._blueprints_at(rows), "invention")
        get_event_bus().publish(EVENT_PLANS_CHANGED, {"source": "inventory_blueprint"})

    @Slot("QVariantList")
    def addResearchPlan(self, rows: list) -> None:
        from ui_qml.bridge.blueprint_actions import add_research_plan

        add_research_plan(self, self._blueprints_at(rows), "research")
        get_event_bus().publish(EVENT_PLANS_CHANGED, {"source": "inventory_blueprint"})

    @Slot()
    def pasteBlueprints(self) -> None:
        """粘贴导入蓝图（剪贴板 → 审阅对话框）。"""
        from ui_qml.bridge.blueprint_actions import paste_blueprints

        paste_blueprints(self, self._current_hangar_id, self._current_hangar_label())

    def _dialog_parent(self) -> QWidget | None:
        """Widgets 对话框的父窗口。

        外壳是 `QQuickView`（`QWindow`，不是 `QWidget`），没有可用的 QWidget 父窗口，
        因此恒为 None —— 对话框不挂父窗口（与迁移前行为一致）。
        """
        return None

    def _set_bp_hint(self, text: str) -> None:
        self._bp_count = text
        self.blueprintsChanged.emit()

    # ── 公共 ──────────────────────────────────────────────────

    def _market_repo(self) -> Any:
        from core.container import get_container

        return get_container().market_repo

    def _copy(self, text: str) -> None:
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text)

    def _start_async_refresh(self) -> None:
        self._load_gen += 1
        gen = self._load_gen
        self._loading = True
        self.loadingChanged.emit()

        cached_categories = self._bp_categories if len(self._bp_categories) > 1 else None
        cached_tech_levels = self._bp_tech_levels or None
        cached_reaction_ids = self._bp_reaction_ids or None

        worker = _InventoryLoadWorker(
            gen=gen,
            db_inited=self._db_inited,
            hangar_index=self._hangar_index,
            cached_categories=cached_categories,
            cached_tech_levels=cached_tech_levels,
            cached_reaction_ids=cached_reaction_ids,
        )
        self._load_worker = worker
        self._active_load_workers.append(worker)
        worker.finished.connect(lambda w=worker: self._discard_load_worker(w))
        worker.finished_signal.connect(self._on_async_loaded)
        _spawn_load_worker(worker)

    def _on_async_loaded(self, gen: int, payload: dict[str, Any]) -> None:
        if gen != self._load_gen:
            return
        self._load_worker = None
        self._loading = False
        if payload.get("error"):
            self.loadingChanged.emit()
            return
        self._db_inited = True
        self._initialized = True
        self._dirty = False
        self._last_loaded_ts = time.monotonic()

        self._hangars = payload["hangars"]
        self._hangar_index = payload["hangar_index"]
        self._current_hangar_id = payload["current_hangar_id"]
        self.hangarChanged.emit()

        items = payload["items"]
        self._items.set_rows(items)
        self._items_count = f"共 {len(items)} 项" if self._current_hangar_id is not None else ""
        self._items_total = payload["total_text"]
        self.itemsChanged.emit()

        self._bp_categories = payload["categories"]
        self._bp_category_error = payload["category_error"]
        self._bp_tech_levels = payload["tech_levels"]
        self._bp_reaction_ids = payload["reaction_ids"]
        self._bp_all_rows = payload["bp_rows"]
        self.applyBlueprintFilter()
        self.loadingChanged.emit()

    @Slot()
    def refreshAll(self) -> None:
        self._load_gen += 1
        if self._loading:
            self._loading = False
            self.loadingChanged.emit()
        self._ensure_db()
        self._reload_hangars()
        self.refreshItems()
        if len(self._bp_categories) <= 1:
            self._load_market_categories()
        self.loadBlueprints()
        self._initialized = True
        self._dirty = False
        self._last_loaded_ts = time.monotonic()

    def on_shown(self) -> None:
        """页面被切到前台：仅在未初始化或已标脏时异步重载，避免重复切页重复重算。

        机库增删改由 `shell_window` 发布 `EVENT_HANGAR_CONFIG_CHANGED`，价格与计划变更
        分别由 `EVENT_PRICES_UPDATED` / `EVENT_PLANS_CHANGED` 标脏；本页自身增删改也会标脏。
        """
        if not self._initialized or self._dirty:
            self._start_async_refresh()
