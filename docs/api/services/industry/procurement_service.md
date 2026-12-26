# services.industry.procurement_service

> 源文件 `services/industry/procurement_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

待采购清单的纯 Python 计算、排序与文本格式化服务（零 Qt 依赖）。

## 函数

### `load_procurement_context`

```python
def load_procurement_context() -> tuple[list[dict], int | None, str]
```

加载活跃计划、默认材料机库 ID 及窗口标题。

定义行：`26`

### `apply_deleted_filter`

```python
def apply_deleted_filter(rows: list[dict], deleted_ids: set[int]) -> list[dict]
```

过滤当前会话中已删除的物品行。

定义行：`51`

### `apply_manual_overrides`

```python
def apply_manual_overrides(rows: list[dict], manual_overrides: dict[int, float]) -> None
```

将手工修改的采购量就地回放到行列表上。

定义行：`58`

### `apply_make_costs`

```python
def apply_make_costs(rows: list[dict], *, hub_text: str, price_type: str, default_mat_hangar_id: int | None, container: Any=None) -> None
```

为每行就地补充 `make_cost`（单位自制成本）；异常时退化为 None。

定义行：`70`

### `compute_procurement_state`

```python
def compute_procurement_state(active_plans: list[dict], *, default_mat_hangar_id: int | None, hub_text: str, price_type: str, deleted_ids: set[int], manual_overrides: dict[int, float], container: Any=None) -> tuple[list[dict], str]
```

聚合待采购材料并应用过滤、手改覆盖与自制成本，返回 `(rows, complete_all_text)`。

定义行：`100`

### `sort_procurement_rows`

```python
def sort_procurement_rows(rows: list[dict], column: int, ascending: bool, *, display_name_fn, sort_fields: Sequence[str]=SORT_FIELDS) -> None
```

按指定列下标就地排序采购分区行列表。

定义行：`143`

### `format_summary_text`

```python
def format_summary_text(all_rows: list[dict], *, hub_text: str, price_type: str) -> str
```

格式化待采购窗口底部统计文案。

定义行：`161`

### `format_buy_clipboard_lines`

```python
def format_buy_clipboard_lines(rows: list[dict], *, display_name_fn) -> tuple[str, float]
```

将需采购行格式化为剪贴板文本，返回 `(文本, 总数量)`。

定义行：`176`
