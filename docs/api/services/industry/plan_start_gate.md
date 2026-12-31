# services.industry.plan_start_gate

> 源文件 `services/industry/plan_start_gate.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

计划开工预检、材料需求校验与扣减、部分开工预览与状态/机库闸门检查。

## 函数

### `_container`

```python
def _container()
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`17`

### `material_requirements`

```python
def material_requirements(plan: dict, *, strict: bool=False) -> list[dict]
```

计算计划总材料需求 [&#123;type_id, name, need&#125;]。

定义行：`49`

### `_active_plans_for_material_check`

```python
def _active_plans_for_material_check() -> list[dict]
```

全量**活跃**计划行（`completed`/`done` 排除），供材料校验算「子线将产出」。

定义行：`111`

### `_pending_children_output_by_type`

```python
def _pending_children_output_by_type(all_plans: list[dict]) -> dict[int, int]
```

子线将产出的成品数量 &#123;type_id: 数量&#125;（只算**未完成**的子项行）。

定义行：`130`

### `check_materials`

```python
def check_materials(plan: dict, mat_hangar_id: int | None, *, stock: dict[int, int] | None=None, all_plans: list[dict] | dict[int, int] | None=None, strict: bool=False) -> list[dict]
```

对照材料机库库存，返回 [&#123;type_id, name, need, owned, missing&#125;]。

定义行：`168`

### `get_plans_for_mat_hangar`

```python
def get_plans_for_mat_hangar(mat_hangar_id: int) -> list[dict]
```

列出以该机库为材料机库的活跃计划（`PLAN_TERMINAL_STATUSES` 排除）。

定义行：`222`

### `aggregate_material_requirements`

```python
def aggregate_material_requirements(plans: list[dict], mat_hangar_id: int) -> list[dict]
```

跨计划聚合材料需求：按 type_id 累加 need，对照材料机库库存算缺口。

定义行：`237`

### `deduct_materials`

```python
def deduct_materials(plan: dict, mat_hangar_id: int) -> list[dict]
```

从材料机库逐个扣减，返回 [&#123;type_id, name, need, owned, deducted, missing&#125;]。

定义行：`268`

### `_plan_status`

```python
def _plan_status(plan_id: int) -> str
```

计划的 DB 权威状态（小写）；行不存在返回空串。

定义行：`281`

### `_has_pending_children`

```python
def _has_pending_children(conn, plan: dict) -> bool
```

计划是否还有未完成下级子项或孙项（母项查组内/共享子项，子项按 component_parent_type_id 查孙项）。

定义行：`288`

### `preview_partial_start`

```python
def preview_partial_start(plan_id: int, lines: int, mat_hangar_id: int | None) -> dict
```

拆行前预览「只启动 N 条」的材料缺口与蓝图短板。

定义行：`340`

## 类

### `class MaterialRequirementError`（继承 `RuntimeError`）

材料需求计算失败（评分链路异常）。

`material_requirements(strict=True)` 抛出；启动闸门据此**拒绝启动**，
不允许把「算不出需求」当成「零需求」静默放行（那会不校验、不扣料直接写 in_progress，
完成时照常入库 —— 材料守恒被无声破坏，见 03-9）。

定义行：`23`
