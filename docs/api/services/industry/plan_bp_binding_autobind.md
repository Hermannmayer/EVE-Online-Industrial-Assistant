# services.industry.plan_bp_binding_autobind

> 源文件 `services/industry/plan_bp_binding_autobind.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

BPC 消耗拆分与自动选图、绑定重同步。

## 函数

### `consume_bpc_runs`

```python
def consume_bpc_runs(conn, bp_id: int, runs_used: int) -> dict
```

完成时消耗 BPC 剩余流程；BPO 无操作。

定义行：`15`

### `_split_bpc_consumption`

```python
def _split_bpc_consumption(quantity: int, runs: int, used: int) -> tuple[int, int | None]
```

纯函数：消耗 used 流程后返回应保留的 (数量, 每张剩余流程)。

定义行：`87`

### `_available_blueprint_options`

```python
def _available_blueprint_options(plan: dict) -> list[dict]
```

该计划**要绑的那张蓝图**的库存可选行（**不过滤占用**，每条带 `occupied` / `available_runs`）。

定义行：`108`

### `_blueprint_capable`

```python
def _blueprint_capable(option: dict, rule: str, runs: int) -> bool
```

这张蓝图是否满足活动的类型规则与流程要求（规则见 services.industry.plan_job_kinds）。

定义行：`128`

### `_auto_bind_blueprints`

```python
def _auto_bind_blueprints(plan: dict) -> list[int]
```

自动选最优库存蓝图。返回应绑定的库存蓝图 id 清单（按活动规则）。

定义行：`140`

### `_load_plan_binding_context`

```python
def _load_plan_binding_context(plan_id: int) -> dict | None
```

加载自动绑定与重对齐共用的计划最小上下文。

定义行：`197`

### `ensure_plan_auto_bind`

```python
def ensure_plan_auto_bind(plan_id: int) -> bool
```

计划尚无绑定且库存有可用蓝图时，自动绑定并行所需张数。返回是否新绑。

定义行：`218`

### `resync_plan_bindings`

```python
def resync_plan_bindings(plan_id: int) -> bool
```

按计划当前的 runs/parallels **重新对齐**蓝图绑定；返回是否改动了绑定。

定义行：`237`
