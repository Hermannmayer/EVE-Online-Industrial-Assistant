# services.industry.plan_bp_binding

> 源文件 `services/industry/plan_bp_binding.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

蓝图绑定管理、覆盖线数校验、BPC 消耗拆分、自动绑定与重同步。

## 函数

### `move_bindings`

```python
def move_bindings(conn, from_plan_id: int, to_plan_id: int, blueprint_ids: list[int]) -> int
```

把蓝图绑定关系从一条计划**挪到**另一条（不是复制）。

定义行：`32`

### `existing_blueprint_ids`

```python
def existing_blueprint_ids(conn, bp_ids: list[int]) -> set[int]
```

过滤出确实存在于 `user_blueprints` 的绑定 id。

定义行：`50`

### `bind_blueprint`

```python
def bind_blueprint(plan_id: int, blueprint_id: int) -> bool
```

把一张库存蓝图绑定到计划（单条产线）。BPC 已被其他活跃计划占用时拒绝；BPO 可共享。

定义行：`62`

### `bind_blueprints_many`

```python
def bind_blueprints_many(bindings: list[tuple[int, list[int]]]) -> bool
```

批量全量替换绑定多计划（一次连接/事务，复用批量化 bind_blueprints 消除 N+1）。

定义行：`67`

### `get_plan_runs_map`

```python
def get_plan_runs_map(conn, plan_id: int, default_runs: int=1) -> dict[int, int]
```

返回计划绑定的每张蓝图独立分配流程数 `&#123;blueprint_id: runs_used&#125;`；表缺失时返回空字典。

定义行：`85`

### `_clear_plan_bindings`

```python
def _clear_plan_bindings(conn, plan_id: int) -> None
```

清空计划的多蓝图绑定关联行（兼容旧库无关联表）。

定义行：`101`

### `release_blueprint`

```python
def release_blueprint(plan_id: int) -> bool
```

计划取消/删除/回退时释放占用（清空关联表与旧单值列）。

定义行：`109`

### `get_occupied_blueprint_ids`

```python
def get_occupied_blueprint_ids(db=None, *, exclude_plan_id: int | None=None) -> set[int]
```

返回被活跃计划（非 completed/done）占用的 user_blueprints.id 集合。

定义行：`123`

### `get_running_occupied_blueprint_ids`

```python
def get_running_occupied_blueprint_ids(db=None) -> set[int]
```

返回被已运行或待下线产线（in_progress/running/ready）占用的 user_blueprints.id 集合。

定义行：`156`
