"""导出工具 — CSV / Excel 批量导出，只依赖标准库与 openpyxl。

保存路径由调用方提供，本模块不负责原生弹窗。
"""

import csv

from openpyxl import Workbook

__all__ = ["export_to_csv", "export_to_excel"]


def export_to_csv(headers: list[str], rows: list[list], filepath: str) -> None:
    """导出为 CSV（UTF-8 BOM，兼容 Excel 中文）"""
    with open(filepath, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        writer.writerows(rows)


def export_to_excel(headers: list[str], rows: list[list], filepath: str) -> None:
    """导出为 Excel（.xlsx），自动调整列宽"""
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.append(headers)
    for row in rows:
        ws.append(row)

    # 自动列宽
    for col_cells in ws.columns:
        max_len = 0
        col_letter = col_cells[0].column_letter
        for cell in col_cells:
            val = str(cell.value) if cell.value is not None else ""
            # CJK 字符按 2 倍宽度估算
            width = sum(2 if ord(c) > 127 else 1 for c in val)
            if width > max_len:
                max_len = width
        ws.column_dimensions[col_letter].width = min(max_len + 3, 60)

    wb.save(filepath)
