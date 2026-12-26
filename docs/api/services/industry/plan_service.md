# services.industry.plan_service

> 源文件 `services/industry/plan_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

生产计划共享落库 — 统一「加入制造规划」的检查/落库/重算。

把 industry_view._on_plan_add 的完整流程抽为共享函数，供仓库右键、查询页复用。
评分（ScoreWorker）与 AddPlanDialog 是 UI 层组件，编排由调用方（plan_service_add_flow）完成。

## 函数

### `_placeholders`

```python
def _placeholders(values: tuple[str, ...]) -> str
```

状态集合 → 参数化 `IN (...)` 占位串（值必须继续作为参数传入）。

定义行：`25`

### `calculate_plan_metrics`

```python
def calculate_plan_metrics(plan_input: dict, *, char_name: str='', mat_price_type: str='buy', prod_price_type: str='sell', mat_mult: float=1.0, prod_mult: float=1.0) -> dict
```

用统一方法计算派生指标（profit/margin/score/iskph/material_cost/calculated_time/daily_output）。

定义行：`30`

### `insert_plan`

```python
def insert_plan(type_id: int, product_name: str, data: dict, *, mat_hub: str='Jita', sell_hub: str='Jita', facility: str='', solar_system_id: int | None=None, mat_hangar_id: int | None=None, deposit_hangar_id: int | None=None, metrics: dict | None=None) -> int
```

INSERT 一条 pending 制造计划（24 列，含派生指标），返回 plan_id。

定义行：`56`

### `insert_plans_batch`

```python
def insert_plans_batch(rows: list[dict], *, auto_bind: bool=True) -> list[int]
```

批量 INSERT 多条 pending 制造计划（一次连接/事务），返回 plan_id 列表。

定义行：`154`

### `datetime_now_str`

```python
def datetime_now_str() -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`253`

### `enrich_plan_hangar_names`

```python
def enrich_plan_hangar_names(rows: list[dict], hangar_names: dict[int, str]) -> list[dict]
```

为计划行补派生显示字段（内存，不落库）。

定义行：`259`

### `_load_enrich_data`

```python
def _load_enrich_data(conn)
```

一次连接内收集 owned_bp / prod_to_bp / hangar_names / 蓝图绑定张数（供 _enrich_rows 复用）。

定义行：`274`

### `_line_levels`

```python
def _line_levels(bound: list[int], need: int, bp_level: dict[int, tuple[int, int]]) -> list[tuple[int, int]]
```

逐线 ME/TE 列表（长度 = need 条产线）。

定义行：`324`

### `_enrich_rows`

```python
def _enrich_rows(rows: list[dict], enrich: dict) -> list[dict]
```

补 has_image/group_id/child_level/category/icon_type_id + 机库显示名 + 蓝图绑定张数（不落库）。

定义行：`343`

### `_fetch_rows`

```python
def _fetch_rows(where_sql: str='', params: tuple=()) -> list[dict]
```

SELECT * FROM production_plans（可选 WHERE），统一排序与 enrich。

定义行：`414`

### `_make_cost_hub`

```python
def _make_cost_hub(row: dict, ps: dict) -> str
```

本行「自制成本」用的材料 Hub（行自己的 > 全局设置 > Jita）。

定义行：`438`

### `_make_cost_hangar`

```python
def _make_cost_hangar(row: dict) -> int
```

本行「自制成本」用的材料机库 id（0 = 未指定 → helper 按 NPC 设施算）。

定义行：`443`

### `_plan_sub_level`

```python
def _plan_sub_level(p: dict) -> int
```

计划行的拆解层级（`sub_level`，旧字段名 `child_level`）。

定义行：`448`

### `_plan_group`

```python
def _plan_group(p: dict) -> int
```

计划行的拆解组号（`group_number`，enrich 后另有 `group_id` 别名）。

定义行：`453`

### `_attach_group_make_costs`

```python
def _attach_group_make_costs(rows: list[dict], service, *, price_type: str, mat_mult: float, ps: dict) -> None
```

第二遍：拆解组的**母项**按「同组更深子项的自制单件成本」折算自己的 `make_cost`。

定义行：`458`

### `_attach_make_costs`

```python
def _attach_make_costs(rows: list[dict]) -> list[dict]
```

给每行补「自己造一件」的成本 → 派生字段 `make_cost`（算不出 → `None`，界面显示 `—`）。

定义行：`575`

### `load_plan`

```python
def load_plan(plan_id: int) -> dict | None
```

按 id 取单条计划（与 `load_plans` 同一条 `_fetch_rows` + enrich 管线）。

定义行：`626`

### `load_plans`

```python
def load_plans(filter_key: str) -> list[dict]
```

加载生产计划列表，并补全蓝图可用标记/类别/机库名称 + 「自制成本/件」。

定义行：`637`

### `load_plans_for_wizard`

```python
def load_plans_for_wizard() -> list[dict]
```

产线启动小助手数据源：全部非完成计划（completed/done 排除），走同一 enrich。

定义行：`655`

### `_sub_level`

```python
def _sub_level(p: dict) -> int
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`666`

### `_is_shared_child`

```python
def _is_shared_child(p: dict) -> bool
```

跨 ≥2 个母项引用的子行归入「共享组件」区（引用式需求合并）。

定义行：`670`

### `group_and_sort_plans`

```python
def group_and_sort_plans(plans: list[dict]) -> list[dict]
```

母项在前树状排序 + 独立计划 + 独立「共享组件」区殿后。

定义行：`678`

### `collect_refresh_type_ids`

```python
def collect_refresh_type_ids() -> tuple[set[int], int]
```

收集工业页定向刷新所需的 type_id 集合，并返回其中 5 分钟内已缓存的条数。

定义行：`729`

### `save_price_snapshots`

```python
def save_price_snapshots() -> int
```

为活跃计划及其物料保存当前 Jita 价格快照，返回保存条数。

定义行：`769`

### `load_active_plans_for_procurement`

```python
def load_active_plans_for_procurement() -> list[dict]
```

加载采购对话框所需的活跃计划列表。

定义行：`811`
