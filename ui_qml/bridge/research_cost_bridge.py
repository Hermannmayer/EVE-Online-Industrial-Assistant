"""研究分析对话框的桥（阶段 4）。

对照旧 Widgets 版：
只读展示一张蓝图的拷贝/发明成本明细（材料清单、安装费、单份总成本、
可发明产物、解码器选项…）。

**判定与计算逻辑一字未改**（`_classify` / `_mats` / `_prices` / `_material_lines` /
`_build_copying` / `_build_invention` 原样搬过来），只是把「往 QFormLayout 塞 QLabel」
换成「攒成一个 `fields` 列表」。展示走通用的 `FormListDialog.qml`。
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Property, Signal, Slot

from ui_qml.dialog_host import DialogBridge, QmlDialog

__all__ = ["ResearchCostBridge", "ResearchCostQmlDialog"]

_QML_FILE = "dialogs/FormListDialog.qml"


class ResearchCostBridge(DialogBridge):
    """研究分析的 QML 后端。`db` 与蓝图 id 由调用方给（与 Widgets 版同参）。"""

    fieldsChanged = Signal()

    def __init__(self, db: Any, blueprint_type_id: int, blueprint_name: str) -> None:
        super().__init__()
        self._db = db
        self._bp_id = int(blueprint_type_id)
        self._name = str(blueprint_name)
        self._fields: list[dict] = []
        self.set_title(f"研究分析 — {blueprint_name}")

    #: [{label, value, strong}] —— strong = 强调行（截图里用主色）
    fields = Property(list, lambda self: list(self._fields), notify=fieldsChanged)

    def _row(self, label: str, value: str, *, accent: bool = False) -> None:
        self._fields.append({"label": label, "value": value, "strong": accent})

    @Slot()
    def reload(self) -> None:
        from services.bridge_queries import build_research_cost_rows

        self._fields = []
        try:
            self._fields = build_research_cost_rows(self._db, self._bp_id)
        except Exception:
            from core.logger import log

            log.exception("研究分析加载失败 bp=%s", self._bp_id)
            self._row("说明", "读取失败，详见日志。")
        self.fieldsChanged.emit()


class ResearchCostQmlDialog(QmlDialog):
    """QML 版「研究分析」。构造签名与 Widgets 版一致（db / bp_id / name / parent）。

    只读查看器 → **非模态独立窗**（`modeless=True`），调用方用 `show()` 而非 `exec()`。
    """

    def __init__(self, db: Any, blueprint_type_id: int, blueprint_name: str, *, parent: Any = None) -> None:
        bridge = ResearchCostBridge(db, blueprint_type_id, blueprint_name)
        super().__init__(_QML_FILE, bridge, parent=parent, size=(680, 560), modeless=True)
        bridge.reload()
