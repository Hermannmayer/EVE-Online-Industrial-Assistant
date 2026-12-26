# services.industry.industry_view_service

> 源文件 `services/industry/industry_view_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

工业计划页面筛选、库存指纹与缺料标注业务服务（零 Qt 依赖）。

## 函数

### `status_match`

```python
def status_match(row: dict, filter_key: str, status_filters: Mapping[str, set[str] | frozenset[str] | None]) -> bool
```

判断计划行是否命中状态筛选键。

定义行：`11`

### `category_match`

```python
def category_match(row: dict, line: str) -> bool
```

判断计划行是否命中产线类别筛选（空串表示全部）。

定义行：`21`

### `filter_visible_plans`

```python
def filter_visible_plans(rows: list[dict], status_filter: str, category_filter: str, status_filters: Mapping[str, set[str] | frozenset[str] | None]) -> list[dict]
```

按状态与产线类别筛出可见计划行。

定义行：`30`

### `fetch_material_stock`

```python
def fetch_material_stock(hangar_ids: set[int]) -> dict[int, dict[int, int]]
```

按机库批量读取库存快照；单机库失败时退化为空字典。

定义行：`40`

### `compute_material_fingerprint`

```python
def compute_material_fingerprint(rows: list[dict]) -> tuple
```

计算待生产行及其材料机库库存的内容指纹。

定义行：`54`

### `annotate_material_status`

```python
def annotate_material_status(rows: list[dict], *, stock_by_hangar: dict[int, dict[int, int]] | None=None) -> None
```

为待生产计划就地标注 `material_status` / `material_waiting` 等派生字段。

定义行：`72`
