# services.industry.bp_flow_planner

> 源文件 `services/industry/bp_flow_planner.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

蓝图流程复用规划器（方案 A：单行子计划 + 逐张蓝图异构 runs_used）、max_production_limit 约束与角色槽位统筹。

## 函数

### `get_blueprint_max_limit`

```python
def get_blueprint_max_limit(db: Any, blueprint_type_id: int | None, activity: str='manufacturing') -> int
```

查询 blueprint_activities.max_production_limit；缺失或异常返回 0。

定义行：`15`

### `is_tiny_scrap_bpc`

```python
def is_tiny_scrap_bpc(avail_runs: int, *, total_needed_runs: int, unit_sec: float, has_larger_alt: bool) -> bool
```

判断 BPC 是否为不值得白占一条角色槽位的极小残图。

定义行：`42`

### `_waterfill_bpc_runs`

```python
def _waterfill_bpc_runs(bpc_caps: list[tuple[int, int]], target_runs: int) -> dict[int, int]
```

对 (bp_id, avail_runs) 做水位均衡分配，使单张最大用量最小化且总量不超过可用容量之和。

定义行：`62`

### `plan_blueprint_flow_allocation`

```python
def plan_blueprint_flow_allocation(db: Any, plan: dict[str, Any], *, total_runs: int, unit_sec: float, target_hours: float=24.0, strategy: str | None=None, ignore_tiny_scraps: bool | None=None, exclude_plan_id: int | None=None) -> dict[str, Any]
```

按库存蓝图、max_production_limit 与复用策略规划单计划并行线数与每张蓝图分配流程。

定义行：`85`

### `compute_slot_summary`

```python
def compute_slot_summary(plans: list[dict[str, Any]]) -> dict[str, Any]
```

复用 char_capacity 汇总制造/反应/科研三类产线的总槽位、在产与已规划占用。

定义行：`367`

### `allocate_runs_across_selected_blueprints`

```python
def allocate_runs_across_selected_blueprints(db: Any, plan: dict[str, Any], blueprint_ids: list[int], total_runs: int) -> tuple[int, int, dict[int, int]]
```

按用户勾选的蓝图集合（可混 BPO/BPC）均摊分配总流程，返回 (new_parallels, max_line_runs, runs_by_bp)。

定义行：`425`

### `auto_assign_characters`

```python
def auto_assign_characters(db: Any, plan_ids: list[int] | None=None, *, only_unassigned: bool=True) -> dict[str, Any]
```

按长周期优先贪心分配空闲角色执行待产计划，返回已分配数与超载溢出数。

定义行：`489`
