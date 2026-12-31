# services.industry.plan_bp_ops

> 源文件 `services/industry/plan_bp_ops.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

计划蓝图绑定基础读写与占位符叶模块（消除 plan_bp_binding 三模块互导环）。

## 函数

### `_container`

```python
def _container()
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`11`

### `_placeholders`

```python
def _placeholders(values: tuple[str, ...]) -> str
```

状态集合 → 参数化 `IN (...)` 占位串。

定义行：`15`

### `blueprint_line_capacity`

```python
def blueprint_line_capacity(quantity: int | None) -> int
```

一条蓝图记录能覆盖几条并行产线 = 该行份数（quantity）。

定义行：`20`

### `binding_line_need`

```python
def binding_line_need(activity: str | None, parallels: int) -> int
```

返回某活动需要绑定的蓝图线数（BPO 独占规则固定 1 条）。

定义行：`25`

### `get_plan_blueprints`

```python
def get_plan_blueprints(plan_id: int, *, conn=None) -> list[int]
```

读取计划绑定的全部蓝图 ID（按 blueprint_id 排序）。

定义行：`34`

### `_occupied_ids`

```python
def _occupied_ids(conn, *, exclude_plan_id: int | None=None) -> set[int]
```

连接内查询占用蓝图 id 集合（兼容关联表与旧单值列）。

定义行：`56`

### `find_available_blueprints`

```python
def find_available_blueprints(conn, blueprint_type_id: int) -> list[dict]
```

按蓝图类型列出库存蓝图（含占用标注/可用流程）。

定义行：`81`

### `bind_blueprints`

```python
def bind_blueprints(plan_id: int, blueprint_ids: list[int], *, runs_by_bp: dict[int, int] | None=None, conn=None) -> bool
```

全量替换绑定：一条产线一张蓝图。

定义行：`116`
