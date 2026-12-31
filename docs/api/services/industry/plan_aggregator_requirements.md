# services.industry.plan_aggregator_requirements

> 源文件 `services/industry/plan_aggregator_requirements.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

计划需求展开与蓝图/库存/市场价批量查询，供计划聚合与绑定弹窗共用。

## 函数

### `_resolve_name`

```python
def _resolve_name(conn, type_id: int) -> str
```

委托给 name_resolver（有 terminology 覆盖兜底）

定义行：`31`

### `_resolve_bp_name`

```python
def _resolve_bp_name(conn, bp_type_id: int) -> str
```

查出蓝图名称（优先从 item 表）

定义行：`36`

### `_get_per_run_output`

```python
def _get_per_run_output(conn, bp_type_id: int, activity: str=ACTIVITY_MANUFACTURING) -> int
```

获取蓝图每次作业的产出数量（默认制造；反应产物的产出挂在 `activity='reaction'` 行上）

定义行：`52`

### `_source_label`

```python
def _source_label(activity: str | None) -> str
```

「用途/来源」列文案 —— 这张蓝图在本计划里是干什么用的。

定义行：`76`

### `_bound_blueprint_type`

```python
def _bound_blueprint_type(conn, plan: dict) -> int | None
```

计划绑定的那张库存蓝图的 **blueprint_type_id**（未绑定/取不到 → None）。

定义行：`90`

### `plan_input_blueprint_type_id`

```python
def plan_input_blueprint_type_id(conn, plan: dict) -> int | None
```

本计划要绑的那张**输入蓝图** type_id（活动契约的取数实现；反查不到 → None）。

定义行：`114`

### `_science_input_blueprint`

```python
def _science_input_blueprint(conn, plan: dict, pid: int) -> int | None
```

科研行真正要消耗的那张蓝图 type_id（反查不到 → None，不编造）。

定义行：`139`

### `_science_needed_runs`

```python
def _science_needed_runs(plan: dict, activity: str) -> int
```

科研行的「所需流程数」（缺列按制造行同一套 defaults 兜 1，不编造不存在的量）。

定义行：`162`

### `_add_source`

```python
def _add_source(entry: dict, label: str) -> None
```

同一张蓝图被多条计划以不同用途需要时并起用途标签（同一用途不重复）。

定义行：`177`

### `_invention_input_suffix`

```python
def _invention_input_suffix(conn, activity: str, bp_tid: int) -> str
```

发明输入**不是蓝图**时补的括注 —— T3 发明的输入是古遗物，不是 T1 蓝图。

定义行：`184`

### `expand_blueprint_requirements`

```python
def expand_blueprint_requirements(conn, plans: list[dict], *, me_level: int=0) -> dict[int, dict[str, Any]]
```

收集每个生产计划**真正要消耗的那张蓝图**（不递归展开 BOM 子项）。

定义行：`197`

### `check_user_blueprints`

```python
def check_user_blueprints(conn, bp_type_ids: set[int]) -> dict[int, dict[str, Any]]
```

查询用户蓝图库存，返回每个 blueprint_type_id 的拥有情况。

定义行：`273`

### `check_inventory`

```python
def check_inventory(conn, type_ids: set[int]) -> dict[int, int]
```

查询用户库存（所有机库合计），返回 &#123;type_id: total_quantity&#125;

定义行：`370`

### `get_market_prices`

```python
def get_market_prices(conn, type_ids: set[int], region_id: int=10000002) -> dict[int, dict[str, float]]
```

批量查询市场价，返回 &#123;type_id: &#123;"sell": float, "buy": float, "avg": float&#125;&#125;

定义行：`401`
