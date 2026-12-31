# services.infra.bridge_queries

> 源文件 `services/infra/bridge_queries.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

QML Bridge 专用只读与轻量查询收敛层，负责执行各 Bridge 下沉的 SQL 查询。

## 函数

### `_positive_float`

```python
def _positive_float(value: Any) -> float | None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`30`

### `read_market_snapshots`

```python
def read_market_snapshots(db: Any, type_ids: Iterable[int], region_id: int, days: int=60, today: date | None=None, chunk_size: int=400) -> dict[int, list[tuple[str, float]]]
```

查询 `market_volume_snapshots` 中的挂单价序列 `&#123;type_id: [(date, price)]&#125;`（升序，仅保留 > 0）。

定义行：`40`

### `get_items_by_market_group`

```python
def get_items_by_market_group(db: Any) -> dict[int, set[int]]
```

查询 ref 库中 `market_group_id -> &#123;type_id&#125;` 的映射。

定义行：`78`

### `get_child_and_active_mother_plans`

```python
def get_child_and_active_mother_plans(db: Any) -> tuple[list[dict[str, Any]], set[int]]
```

查询所有子级生产计划与全库活跃母项 ID 集合 `(child_rows, active_mother_ids)`。

定义行：`87`

### `get_copying_max_limit`

```python
def get_copying_max_limit(db: Any, blueprint_type_id: int) -> int | None
```

查询蓝图拷贝活动的最大授权流程；无拷贝活动时返回 None。

定义行：`106`

### `get_invention_source_bundle`

```python
def get_invention_source_bundle(db: Any, blueprint_type_id: int) -> tuple[dict[str, Any] | None, dict[int, int]]
```

查询蓝图发明来源及各产物基础流程 `&#123;outcome_bp_id: base_runs&#125;`。

定义行：`119`

### `get_research_dialog_context`

```python
def get_research_dialog_context(db: Any, type_id: int, kind: str) -> tuple[int, dict[str, Any] | None, int | None, dict[int, int]] | None
```

解析物品或蓝图对应的研究弹窗上下文 `(bp_id, src, copy_limit, base_runs)`；无蓝图时返回 None。

定义行：`133`

### `_fmt_isk`

```python
def _fmt_isk(value: float) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`167`

### `_fmt_duration`

```python
def _fmt_duration(seconds: float) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`171`

### `_classify_blueprint`

```python
def _classify_blueprint(conn: Any, bp_id: int) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`181`

### `_fetch_market_prices`

```python
def _fetch_market_prices(conn: Any, type_ids: list[int]) -> dict[int, float]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`197`

### `_fetch_blueprint_materials`

```python
def _fetch_blueprint_materials(conn: Any, bp_id: int, activity: str) -> list[tuple[int, int]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`210`

### `_format_material_lines`

```python
def _format_material_lines(conn: Any, mats: list[tuple[int, int]], prices: dict[int, float], n: int) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`220`

### `_build_copying_rows`

```python
def _build_copying_rows(conn: Any, db: Any, bp_id: int) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`232`

### `_build_invention_rows`

```python
def _build_invention_rows(conn: Any, db: Any, bp_id: int) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`274`

### `build_research_cost_rows`

```python
def build_research_cost_rows(db: Any, bp_id: int) -> list[dict[str, Any]]
```

查询并构建研究分析弹窗的展示行 `[&#123;label, value, strong&#125;]`。

定义行：`331`
