# services.industry.industry_plan_ops

> 源文件 `services/industry/industry_plan_ops.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

工业计划表格的删行级联与子项重放业务编排（零 Qt 依赖）。

## 函数

### `plan_level`

```python
def plan_level(plan: dict) -> int
```

返回计划层级：0 为母项，>0 为子项。

定义行：`14`

### `rebuild_subitems_safe`

```python
def rebuild_subitems_safe() -> None
```

幂等联动重放子项；异常时记录日志不抛出。

定义行：`19`

### `cascade_children`

```python
def cascade_children(deleted_rows: list[dict], *, exclude: set[int], container: Any=None) -> tuple[list[dict], list[dict]]
```

计算被删子项的连带子孙，返回 `(要删除的子项行, 因在产而保留的子项行)`。

定义行：`29`

### `build_delete_confirmation_text`

```python
def build_delete_confirmation_text(deleted_rows: list[dict], selected_ids: set[int], target_ids: set[int], kept_running: list[dict]) -> str
```

构造删除产线确认弹窗文案。

定义行：`52`

### `delete_plans_with_cascade`

```python
def delete_plans_with_cascade(deleted_rows: list[dict], target_ids: set[int], *, container: Any=None) -> None
```

释放蓝图绑定、删除计划行并按母项/子项规则重放子项。

定义行：`81`
