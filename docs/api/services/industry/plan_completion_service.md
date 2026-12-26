# services.industry.plan_completion_service

> 源文件 `services/industry/plan_completion_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

下线确认与发明结果回填的纯 Python 业务编排（零 Qt 依赖）。

## 函数

### `bp_attempt_short`

```python
def bp_attempt_short(plan_id: int | None, *, container: Any=None) -> int
```

读取计划完成时落库的 `bp_attempt_short` 审计值；无缺口或无 ID 时返回 0。

定义行：`16`

### `is_pending_invention`

```python
def is_pending_invention(plan: dict) -> bool
```

判断是否为尚未回填实际产出的发明计划。

定义行：`32`

### `invention_defaults_from_sde`

```python
def invention_defaults_from_sde(plan: dict, *, container: Any=None) -> tuple[int, float]
```

从 SDE 读取发明计划的 `(基础流程数, 基础成功率)`；查不到返回 `(0, 0.0)`。

定义行：`39`

### `invention_attempts`

```python
def invention_attempts(plan: dict) -> int
```

返回发明计划总尝试次数（优先 breakdown 权威值，否则 `runs * parallels`）。

定义行：`67`

### `invention_expected`

```python
def invention_expected(plan: dict, *, container: Any=None) -> tuple[int, int, int, int]
```

返回 `(每次成功流程数, 期望成功产线数, 期望总流程数, 总尝试次数)`。

定义行：`75`

### `invention_row`

```python
def invention_row(plan: dict, *, container: Any=None) -> dict
```

构造发明回填批量对话框的单行只读视图数据。

定义行：`102`

### `complete_plans`

```python
def complete_plans(plans: list[dict], hangar_id: int, *, ask_outcome: bool=True, allow_bp_short: bool=False, update_hangar: bool=True, hangar_ids: list[int] | None=None, outcome_provider: OutcomeProvider | None=None, container: Any=None) -> dict
```

批量下线 ready 计划并执行入库，返回统计与告警明细字典。

定义行：`118`
