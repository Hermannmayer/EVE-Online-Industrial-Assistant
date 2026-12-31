# services.industry.plan_bp_binding_analysis

> 源文件 `services/industry/plan_bp_binding_analysis.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

蓝图绑定产线容量、机库错位、活动规则与缺口评估。

## 函数

### `get_plan_binding_state`

```python
def get_plan_binding_state(plan_id: int) -> dict
```

返回计划蓝图绑定状态：bound(已绑张数清单)、need(需覆盖的蓝图张数)、runs(每条产线流程)。

定义行：`15`

### `_plan_activity`

```python
def _plan_activity(conn, plan_id: int, fallback: str='') -> str
```

计划的活动类型，**以库为准**。

定义行：`62`

### `_blueprint_kind_violation`

```python
def _blueprint_kind_violation(conn, activity: str, bound_ids: list[int]) -> str
```

绑定蓝图与活动规则不符时返回可读原因；合规 → 空串。

定义行：`72`

### `plan_blueprint_ready`

```python
def plan_blueprint_ready(plan: dict) -> bool
```

该计划的输入蓝图是否已就绪（按活动规则判定，取代旧的 has_image 口径）。

定义行：`113`

### `_binding_line_capacity`

```python
def _binding_line_capacity(conn, bp_id: int) -> int
```

库存行版：读 `user_blueprints` 后按 `blueprint_line_capacity` 算覆盖条数。

定义行：`156`

### `_bp_per_copy_runs`

```python
def _bp_per_copy_runs(conn, bp_id: int) -> int | float
```

该绑定**每份**的流程数（校验用）：BPO → 大数（不会被消耗）；BPC → 该行的 runs。

定义行：`164`

### `_bp_available_runs`

```python
def _bp_available_runs(conn, bp_id: int) -> int | float
```

连接内查 BPC 可用流程 = quantity×runs；BPO 返回大数（视为无限）。

定义行：`179`

### `_binding_hangar_mismatch`

```python
def _binding_hangar_mismatch(conn, bound_ids: list[int], mat_hangar_id: int | None) -> str | None
```

绑定的蓝图不在计划的**材料机库**里 → 返回可读原因（含它现在在哪）；对齐/未设机库 → None。

定义行：`189`

### `_binding_shortfall`

```python
def _binding_shortfall(conn, bound_ids: list[int], parallels: int, runs: int, *, mat_hangar_id: int | None=None, activity: str='', runs_map: dict[int, int] | None=None) -> str | None
```

校验绑定能否覆盖所需蓝图张数、且每张流程数 ≥ runs；不足返回原因，满足 None。

定义行：`228`

### `evaluate_binding_coverage`

```python
def evaluate_binding_coverage(conn, bound_ids: list[int], parallels: int, runs: int, *, activity: str='', runs_map: dict[int, int] | None=None) -> dict
```

逐张/逐产线核算绑定覆盖度与流程缺口（单一真源：支持叠放 BPC 与 BPO+BPC 混绑）。

定义行：`277`

### `misplaced_bound_blueprints`

```python
def misplaced_bound_blueprints(plan_ids: list[int], mat_hangar_id: int | None) -> list[dict]
```

这些计划绑定的、**不在** `mat_hangar_id` 的蓝图行（供「改了机库后问一句要不要一起挪」）。

定义行：`348`

### `binding_shortfall`

```python
def binding_shortfall(plan_id: int, *, mat_hangar_id: int | None=None) -> str | None
```

预检该计划的蓝图绑定是否满足「一条产线一张、每张流程 ≥ runs」（+ 可选机库校验）。

定义行：`388`
