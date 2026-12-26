# services.industry.plan_execution.runtime

> 源文件 `services/industry/plan_execution/runtime.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

生产计划执行的计时、成本快照解析与运行期容器转发。

## 函数

### `_container`

```python
def _container()
```

转发到包级 `_container`，使子模块随 `plan_execution._container` 的替换而变。

定义行：`15`

### `parse_cost_snapshot`

```python
def parse_cost_snapshot(raw: str | None) -> dict
```

解析 `material_cost_snapshot` JSON → ``&#123;"total": float | None, "unit": &#123;type_id: 单价&#125;&#125;``。

定义行：`22`

### `_snapshot_total`

```python
def _snapshot_total(raw: str | None) -> float | None
```

快照里的材料总成本；无快照返回 None（调用方回退 material_cost）。

定义行：`50`

### `_now_str`

```python
def _now_str() -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`55`

### `remaining_seconds`

```python
def remaining_seconds(plan: dict, *, now: datetime | None=None) -> int | None
```

倒计时剩余秒数。非进行中 / 无 started_at / 无时长 → None；已超时返回负值。

定义行：`59`

### `expire_overdue_plans`

```python
def expire_overdue_plans(db=None) -> int
```

把已超时的进行中计划置为 ready（重启补算）。返回受影响行数。

定义行：`80`
