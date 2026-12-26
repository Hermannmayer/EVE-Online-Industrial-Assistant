# core.export_helper

> 源文件 `core/export_helper.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

导出工具 — CSV / Excel 批量导出，只依赖标准库与 openpyxl。

保存路径由调用方提供，本模块不负责原生弹窗。

## 函数

### `export_to_csv`

```python
def export_to_csv(headers: list[str], rows: list[list], filepath: str) -> None
```

导出为 CSV（UTF-8 BOM，兼容 Excel 中文）

定义行：`13`

### `export_to_excel`

```python
def export_to_excel(headers: list[str], rows: list[list], filepath: str) -> None
```

导出为 Excel（.xlsx），自动调整列宽

定义行：`21`
