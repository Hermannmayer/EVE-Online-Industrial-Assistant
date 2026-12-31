# services.industry.bom_decision_service

> 源文件 `services/industry/bom_decision_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

自底向上 BOM 制造/外购决策树引擎（分级买/卖单定价，零 Qt 依赖）。

## 函数

### `_collect_existing_child_plans`

```python
def _collect_existing_child_plans(db: Any, plan: dict[str, Any]) -> dict[int, dict[str, Any]]
```

收集母项关联的活跃专属子项与共享子项（按 `source_mother_ids` 多母项引用识别共享）。

定义行：`20`

### `_load_hangar_inventory`

```python
def _load_hangar_inventory(db: Any, hangar_id: int | None) -> dict[int, float]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`106`

### `_build_raw_tree`

```python
def _build_raw_tree(bp_conn: Any, user_conn: Any, type_id: int, qty: float, *, depth: int, me_override: int | None, visited: frozenset[int], bp_cache: dict[int, dict[str, Any] | None], recipe_cache: dict[int, tuple[int, str, int, list[tuple[int, int]]] | None], collected_ids: set[int]) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`117`

### `_estimate_node_job_fee`

```python
def _estimate_node_job_fee(pricing_svc: Any, node: dict[str, Any], *, system_id: int | None, hub: str, facility_tax_pct: float | None, adj_cache: dict[int, float]) -> float
```

按 EVE 加法公式估算节点作业安装费；EIV 取子节点 ME0 基础用量 `eiv_qty`。

定义行：`239`

### `_evaluate_node`

```python
def _evaluate_node(node: dict[str, Any], *, prices: dict[int, dict[str, Any]], existing_child_plans: dict[int, dict[str, Any]], pricing_svc: Any, system_id: int | None, hub: str, facility_tax_pct: float | None, adj_cache: dict[int, float], all_makeable_ids: set[int], recommended_make_ids: set[int], min_save_pct: float=5.0, min_save_isk: float=0.0) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`263`

### `_collect_leaves_and_missing`

```python
def _collect_leaves_and_missing(node: dict[str, Any], *, mode_field: str, leaf_qty: dict[int, dict[str, Any]], missing_bps: dict[int, dict[str, Any]]) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`415`

### `_scenario_summary`

```python
def _scenario_summary(cost: float, revenue: float, market_fee: float) -> dict[str, float]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`463`

### `build_plan_decision_tree`

```python
def build_plan_decision_tree(plan: dict[str, Any], *, price_mode: str | None=None, mat_mult: float | None=None, prod_price_type: str | None=None, prod_mult: float | None=None, min_save_pct: float | None=None, min_save_isk: float | None=None, container: Any=None) -> dict[str, Any]
```

构建单条计划的自底向上 BOM 制造/外购决策树与三方案对比。

定义行：`474`
