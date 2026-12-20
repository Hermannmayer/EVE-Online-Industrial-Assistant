"""库存剪贴板导入的后台线程 —— 解析/取数与落库/差异汇总都不再压主线程。

完整说明见 docs/dev/module-notes.md 的 ui_qml/workers/inventory_import_worker.py 一节。
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Signal

from core.constants import TRADE_HUB_IDS
from core.container import get_container
from core.logger import log
from services.inventory_clipboard_service import parse_clipboard
from services.inventory_import import compute_import_diff
from services.inventory_manager import apply_inventory_import, get_items
from ui_qml.workers.managed_worker import ManagedWorker


def item_display_name(item: dict) -> str:
    """统一显示名：display_name（terminology 覆盖优先）→ zh → en → str(type_id)。

    与预览行（``review_bridge.review_row``）同一口径；放这里是为了让 worker 与桥共用一份
    （桥原先自己有一份，改后台后两处都要用）。
    """
    return str(item.get("display_name") or item.get("zh_name") or item.get("en_name") or item.get("type_id", ""))


def snapshot_hangar(hangar_id: int) -> tuple[dict[int, tuple[int, float]], dict[int, str]]:
    """机库快照：``({type_id: (数量, 成本价)}, {type_id: 显示名})``。

    只取基础字段（``include_derived=False``）—— 预览/差异汇总都用不到计划占用与价格列。
    """
    items = get_items(hangar_id, include_derived=False)
    qty_cost = {int(it["type_id"]): (int(it["quantity"]), float(it.get("cost_price") or 0)) for it in items}
    names = {int(it["type_id"]): item_display_name(it) for it in items}
    return qty_cost, names


def build_import_preview(raw: str, target_hangar_id: int) -> dict:
    """解析剪贴板 + 取预览所需的全部数据（**阻塞活，只许在 worker 线程里调**）。

    返回 ``{parsed, filtered, existing_qty, hangar_names, sell_prices, before, names_before}``：
    - ``parsed`` / ``filtered``：``parse_clipboard`` 的结果；
    - ``existing_qty``：目标机库**整库** ``{type_id: 数量}`` —— 预览行用它显示现存量，
      全量同步的反向差集也用它（「库里有、剪贴板没有」= 待清零项）；
    - ``hangar_names``：整库显示名（待清零行要显示名称）；
    - ``sell_prices``：剪贴板涉及物品在当前贸易中心的卖单价（预览「成本价」列）；
    - ``before`` / ``names_before``：导入前快照，供导入后的变动汇总对比。
    """
    parsed, filtered = parse_clipboard(raw)
    before, hangar_names = snapshot_hangar(target_hangar_id) if target_hangar_id else ({}, {})
    existing_qty = {tid: qty for tid, (qty, _cost) in before.items()}
    type_ids = sorted({int(it["type_id"]) for it in parsed if it.get("type_id")})
    sell_prices = get_container().market_repo.get_sell_prices(type_ids, TRADE_HUB_IDS["Jita"]) if type_ids else {}
    return {
        "parsed": parsed,
        "filtered": filtered,
        "existing_qty": existing_qty,
        "hangar_names": hangar_names,
        "sell_prices": sell_prices,
        "before": before,
        "names_before": hangar_names,
    }


def apply_import_and_diff(
    hangar_id: int,
    data: list[tuple[int, int, float, int | None]],
    mode: str,
    targets: dict[int, int] | None,
    clear_missing: dict[int, int] | None,
    before: dict[int, tuple[int, float]],
    names_before: dict[int, str],
) -> dict:
    """落库 + 导入后快照 + 变动对比（**阻塞活，只许在 worker 线程里调**）。

    返回 ``{added, moved, changes}``；``changes`` 为 ``compute_import_diff`` 的行列表
    （含「只在 before」的零清行，见 ``run_clipboard_import`` 的 ``type_ids`` 拼接）。
    """
    added, moved = apply_inventory_import(hangar_id, data, mode, targets, clear_missing=clear_missing)
    after, names_after = snapshot_hangar(hangar_id)
    type_ids = list(dict.fromkeys([*before, *after]))
    names = {**names_before, **names_after}
    return {"added": added, "moved": moved, "changes": compute_import_diff(before, after, names, type_ids)}


class InventoryImportFetchWorker(ManagedWorker):
    """后台线程：解析剪贴板 + 取预览所需数据（见 ``build_import_preview``）。"""

    finished_signal = Signal(dict)
    error_signal = Signal(str)

    def __init__(self, raw: str, target_hangar_id: int, parent: Any = None) -> None:
        super().__init__(parent)
        self._raw = raw
        self._target_hangar_id = int(target_hangar_id)

    def run(self) -> None:
        try:
            payload = build_import_preview(self._raw, self._target_hangar_id)
        except Exception as exc:
            log.exception("解析剪贴板/读取库存失败")
            self.error_signal.emit(str(exc) or exc.__class__.__name__)
            return
        self.finished_signal.emit(payload)


class InventoryImportApplyWorker(ManagedWorker):
    """后台线程：落库 + 导入后快照 + 变动对比（见 ``apply_import_and_diff``）。"""

    finished_signal = Signal(dict)
    error_signal = Signal(str)

    def __init__(
        self,
        hangar_id: int,
        data: list[tuple[int, int, float, int | None]],
        mode: str,
        targets: dict[int, int] | None,
        clear_missing: dict[int, int] | None,
        before: dict[int, tuple[int, float]],
        names_before: dict[int, str],
        parent: Any = None,
    ) -> None:
        super().__init__(parent)
        self._args = (hangar_id, data, mode, targets, clear_missing, before, names_before)

    def run(self) -> None:
        try:
            result = apply_import_and_diff(*self._args)
        except Exception as exc:
            log.exception("应用库存导入失败")
            self.error_signal.emit(str(exc) or exc.__class__.__name__)
            return
        self.finished_signal.emit(result)
