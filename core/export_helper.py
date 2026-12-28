"""导出工具 — CSV / Excel 批量导出，只依赖标准库与 openpyxl。

保存路径由调用方提供，本模块不负责原生弹窗。
"""

import csv
from typing import Any

from openpyxl import Workbook

__all__ = ["export_to_csv", "export_to_excel"]

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _sanitize_cell(value: Any) -> Any:
    """防止 CSV/Excel 公式注入：危险前缀字符串前补单引号。"""
    if isinstance(value, str) and value and value[0] in _FORMULA_PREFIXES:
        return "'" + value
    return value


def _sanitize_row(row: list[Any]) -> list[Any]:
    return [_sanitize_cell(v) for v in row]


def export_to_csv(headers: list[str], rows: list[list], filepath: str) -> None:
    """导出为 CSV（UTF-8 BOM，兼容 Excel 中文），带公式注入防护。"""
    with open(filepath, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(_sanitize_row(headers))
        for row in rows:
            writer.writerow(_sanitize_row(row))


def export_to_excel(headers: list[str], rows: list[list], filepath: str) -> None:
    """导出为 Excel（.xlsx），自动调整列宽，带公式注入防护。"""
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.append(_sanitize_row(headers))
    for row in rows:
        ws.append(_sanitize_row(row))

    # 强制所有字符串单元格保持纯文本类型，避免公式解析，并自动计算列宽
    for col_cells in ws.columns:
        max_len = 0
        col_letter = col_cells[0].column_letter
        for cell in col_cells:
            if isinstance(cell.value, str):
                cell.data_type = "s"
            val = str(cell.value) if cell.value is not None else ""
            # CJK 字符按 2 倍宽度估算
            width = sum(2 if ord(c) > 127 else 1 for c in val)
            if width > max_len:
                max_len = width
        ws.column_dimensions[col_letter].width = min(max_len + 3, 60)

    wb.save(filepath)
