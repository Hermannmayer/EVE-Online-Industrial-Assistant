# services.industry.plan_start_check

> 源文件 `services/industry/plan_start_check.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

产线启动条件判定 — 纯逻辑，无 DB/Qt。

供产线启动小助手判断"该行是否可启动 / 为何不可启动"：
  缺料、无材料机库、无可用蓝图、母项有子项未完成 → 按钮留白 + 状态栏原因。
母项（child_level==0）依赖子项产物，子项未完成则母项不可启动。

## 函数

### `_plan_group_id`

```python
def _plan_group_id(plan: dict) -> int
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`33`

### `_plan_level`

```python
def _plan_level(plan: dict) -> int
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`37`

### `is_parent`

```python
def is_parent(plan: dict) -> bool
```

母项：child_level==0 且有组（有子项才可能构成组）。

定义行：`41`

### `_source_mother_tokens`

```python
def _source_mother_tokens(plan: dict) -> set[str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`46`

### `_child_belongs_to_parent`

```python
def _child_belongs_to_parent(child: dict, parent: dict) -> bool
```

判断 `child` 是否为 `parent` 的下级依赖（母项看组内/共享子项，子项看更深层级孙项）。

定义行：`51`

### `children_running`

```python
def children_running(plan: dict, all_plans: list[dict]) -> bool
```

计划存在 in_progress/running 的直接下级子项或孙项 → True。

定义行：`74`

### `_child_belongs_to_mother`

```python
def _child_belongs_to_mother(child: dict, mother_gid: int, mother_pid: str) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`82`

### `pending_children_count`

```python
def pending_children_count(plan: dict, all_plans: list[dict]) -> int
```

计划未完成（pending/in_progress/ready）的下级子项/孙项数，供「等待 N 条子项」展示。

定义行：`94`

### `plan_start_block`

```python
def plan_start_block(plan: dict, mat_hangar_id: int | None, all_plans: list[dict], *, shortfall_count: int=0, bp_short: str | None=None, allow_short: bool=False, blueprint_ready: bool | None=None) -> tuple[str, str] | None
```

启动阻塞的**唯一真源**：返回 `(类别码, 原因文案)`；None = 可启动。

定义行：`103`

### `plan_start_block_reason`

```python
def plan_start_block_reason(plan: dict, mat_hangar_id: int | None, all_plans: list[dict], *, shortfall_count: int=0, bp_short: str | None=None, allow_short: bool=False, blueprint_ready: bool | None=None) -> str | None
```

返回阻止启动的原因文本；None = 可启动（`plan_start_block` 的文案投影）。

定义行：`158`

### `can_force_start`

```python
def can_force_start(plan: dict, mat_hangar_id: int | None, all_plans: list[dict], *, shortfall_count: int, bp_short: str | None=None, blueprint_ready: bool | None=None) -> bool
```

缺料 / 蓝图流程不足 是否为**唯一**阻塞 → 允许「仍要启动」（与计划表格同口径）。

定义行：`191`
