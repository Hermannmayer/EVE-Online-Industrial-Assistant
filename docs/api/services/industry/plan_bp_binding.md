# services.industry.plan_bp_binding

> 源文件 `services/industry/plan_bp_binding.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

蓝图绑定管理、覆盖线数校验、BPC 消耗拆分、自动绑定与重同步。

## 函数

### `_container`

```python
def _container()
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`9`

### `_placeholders`

```python
def _placeholders(values: tuple[str, ...]) -> str
```

状态集合 → 参数化 `IN (...)` 占位串。值必须继续作为参数传入，禁止拼进 SQL。

定义行：`15`

### `move_bindings`

```python
def move_bindings(conn, from_plan_id: int, to_plan_id: int, blueprint_ids: list[int]) -> int
```

把蓝图绑定关系从一条计划**挪到**另一条（不是复制）。

定义行：`20`

### `existing_blueprint_ids`

```python
def existing_blueprint_ids(conn, bp_ids: list[int]) -> set[int]
```

过滤出确实存在于 `user_blueprints` 的绑定 id。

定义行：`38`

### `_plan_activity`

```python
def _plan_activity(conn, plan_id: int, fallback: str='') -> str
```

计划的活动类型，**以库为准**。

定义行：`50`

### `_blueprint_kind_violation`

```python
def _blueprint_kind_violation(conn, activity: str, bound_ids: list[int]) -> str
```

绑定蓝图与活动规则不符时返回可读原因；合规 → 空串。

定义行：`60`

### `plan_blueprint_ready`

```python
def plan_blueprint_ready(plan: dict) -> bool
```

该计划的输入蓝图是否已就绪（按活动规则判定，取代旧的 has_image 口径）。

定义行：`93`

### `bind_blueprint`

```python
def bind_blueprint(plan_id: int, blueprint_id: int) -> bool
```

把一张库存蓝图绑定到计划（单条产线）。BPC 已被其他活跃计划占用时拒绝；BPO 可共享。

定义行：`136`

### `bind_blueprints`

```python
def bind_blueprints(plan_id: int, blueprint_ids: list[int], *, runs_by_bp: dict[int, int] | None=None) -> bool
```

全量替换绑定：一条产线一张蓝图。

定义行：`141`

### `bind_blueprints_many`

```python
def bind_blueprints_many(bindings: list[tuple[int, list[int]]]) -> bool
```

批量全量替换绑定多计划（一次连接/事务）。

定义行：`202`

### `get_plan_binding_state`

```python
def get_plan_binding_state(plan_id: int) -> dict
```

返回计划蓝图绑定状态：bound(已绑张数清单)、need(需覆盖的蓝图张数)、runs(每条产线流程)。

定义行：`262`

### `binding_line_need`

```python
def binding_line_need(activity: str | None, parallels: int) -> int
```

绑定校验需要覆盖的**蓝图张数**（单一真源，启动/完成/重对齐/UI 共用）。

定义行：`330`

### `blueprint_line_capacity`

```python
def blueprint_line_capacity(quantity: int | None) -> int
```

一条蓝图记录能覆盖**几条并行产线** = 该行**份数**（quantity）。

定义行：`343`

### `_binding_line_capacity`

```python
def _binding_line_capacity(conn, bp_id: int) -> int
```

库存行版：读 `user_blueprints` 后按 `blueprint_line_capacity` 算覆盖条数。

定义行：`357`

### `_bp_per_copy_runs`

```python
def _bp_per_copy_runs(conn, bp_id: int) -> int | float
```

该绑定**每份**的流程数（校验用）：BPO → 大数（不会被消耗）；BPC → 该行的 runs。

定义行：`365`

### `_bp_available_runs`

```python
def _bp_available_runs(conn, bp_id: int) -> int | float
```

连接内查 BPC 可用流程 = quantity×runs；BPO 返回大数（视为无限）。

定义行：`380`

### `_binding_hangar_mismatch`

```python
def _binding_hangar_mismatch(conn, bound_ids: list[int], mat_hangar_id: int | None) -> str | None
```

绑定的蓝图不在计划的**材料机库**里 → 返回可读原因（含它现在在哪）；对齐/未设机库 → None。

定义行：`390`

### `_binding_shortfall`

```python
def _binding_shortfall(conn, bound_ids: list[int], parallels: int, runs: int, *, mat_hangar_id: int | None=None, activity: str='', runs_map: dict[int, int] | None=None) -> str | None
```

校验绑定能否覆盖所需蓝图张数、且每张流程数 ≥ runs；不足返回原因，满足 None。

定义行：`429`

### `misplaced_bound_blueprints`

```python
def misplaced_bound_blueprints(plan_ids: list[int], mat_hangar_id: int | None) -> list[dict]
```

这些计划绑定的、**不在** `mat_hangar_id` 的蓝图行（供「改了机库后问一句要不要一起挪」）。

定义行：`492`

### `binding_shortfall`

```python
def binding_shortfall(plan_id: int, *, mat_hangar_id: int | None=None) -> str | None
```

预检该计划的蓝图绑定是否满足「一条产线一张、每张流程 ≥ runs」（+ 可选机库校验）。

定义行：`532`

### `get_plan_runs_map`

```python
def get_plan_runs_map(conn, plan_id: int, default_runs: int=1) -> dict[int, int]
```

返回计划绑定的每张蓝图独立分配流程数 `&#123;blueprint_id: runs_used&#125;`；表缺失时返回空字典。

定义行：`560`

### `get_plan_blueprints`

```python
def get_plan_blueprints(plan_id: int, *, conn=None) -> list[int]
```

返回计划绑定的库存蓝图 id 列表（关联表；无关联表时回退旧单值列）。

定义行：`576`

### `_clear_plan_bindings`

```python
def _clear_plan_bindings(conn, plan_id: int) -> None
```

清空计划的多蓝图绑定关联行（兼容旧库无关联表）。

定义行：`598`

### `release_blueprint`

```python
def release_blueprint(plan_id: int) -> bool
```

计划取消/删除/回退时释放占用（清空关联表与旧单值列）。

定义行：`606`

### `get_occupied_blueprint_ids`

```python
def get_occupied_blueprint_ids(db=None, *, exclude_plan_id: int | None=None) -> set[int]
```

返回被活跃计划（非 completed/done）占用的 user_blueprints.id 集合。

定义行：`620`

### `get_running_occupied_blueprint_ids`

```python
def get_running_occupied_blueprint_ids(db=None) -> set[int]
```

返回被已运行或待下线产线（in_progress/running/ready）占用的 user_blueprints.id 集合。

定义行：`653`

### `find_available_blueprints`

```python
def find_available_blueprints(conn, blueprint_type_id: int) -> list[dict]
```

按蓝图类型列出库存蓝图（含占用标注/可用流程）。

定义行：`681`

### `consume_bpc_runs`

```python
def consume_bpc_runs(conn, bp_id: int, runs_used: int) -> dict
```

完成时消耗 BPC 剩余流程；BPO 无操作。

定义行：`719`

### `_split_bpc_consumption`

```python
def _split_bpc_consumption(quantity: int, runs: int, used: int) -> tuple[int, int | None]
```

纯函数：消耗 used 流程后返回应保留的 (数量, 每张剩余流程)。

定义行：`791`

### `_occupied_ids`

```python
def _occupied_ids(conn, *, exclude_plan_id: int | None=None) -> set[int]
```

连接内查询占用蓝图 id 集合（兼容关联表与旧单值列）。

定义行：`812`

### `_available_blueprint_options`

```python
def _available_blueprint_options(plan: dict) -> list[dict]
```

该计划**要绑的那张蓝图**的库存可选行（**不过滤占用**，每条带 `occupied` / `available_runs`）。

定义行：`837`

### `_blueprint_capable`

```python
def _blueprint_capable(option: dict, rule: str, runs: int) -> bool
```

这张蓝图是否满足活动的类型规则与流程要求（规则见 services.industry.plan_job_kinds）。

定义行：`857`

### `_auto_bind_blueprints`

```python
def _auto_bind_blueprints(plan: dict) -> list[int]
```

自动选最优库存蓝图。返回应绑定的库存蓝图 id 清单（按活动规则）。

定义行：`869`

### `_load_plan_binding_context`

```python
def _load_plan_binding_context(plan_id: int) -> dict | None
```

加载自动绑定与重对齐共用的计划最小上下文。

定义行：`926`

### `ensure_plan_auto_bind`

```python
def ensure_plan_auto_bind(plan_id: int) -> bool
```

计划尚无绑定且库存有可用蓝图时，自动绑定并行所需张数。返回是否新绑。

定义行：`947`

### `resync_plan_bindings`

```python
def resync_plan_bindings(plan_id: int) -> bool
```

按计划当前的 runs/parallels **重新对齐**蓝图绑定；返回是否改动了绑定。

定义行：`966`
