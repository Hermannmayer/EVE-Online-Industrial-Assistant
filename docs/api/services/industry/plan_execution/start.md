# services.industry.plan_execution.start

> 源文件 `services/industry/plan_execution/start.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

生产计划启动：整单预检扣料、部分启动拆分与回滚、批量启动。

## 函数

### `_status_rejection`

```python
def _status_rejection(status: str) -> tuple[str, str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`44`

### `start_plan`

```python
def start_plan(plan: dict, *, mat_hangar_id: int | None, allow_short: bool=False, allow_bp_short: bool=False, auto_bind: bool=True, char_name: str | None=None, facility: str | None=None) -> dict
```

启动一条计划：校验 → 扣减材料 → 绑定蓝图 → 写 started_at/in_progress。

定义行：`53`

### `_rollback_split`

```python
def _rollback_split(plan_id: int, rem_id: int, total: int, src: dict, moved: list[int], *, split_clone: tuple[int, int, int] | None=None) -> None
```

部分启动失败 → 把拆出的两行与叠放蓝图并回一条（**单事务**）。

定义行：`396`

### `start_plan_partial`

```python
def start_plan_partial(plan_id: int, lines: int, *, mat_hangar_id: int | None, char_name: str | None=None, facility: str | None=None, allow_short: bool=False, allow_bp_short: bool=False) -> dict
```

部分启动：把计划拆成「已启动 lines 条」+「未启动 P−lines 条」两行，并启动前者。

定义行：`440`

### `start_plan_batch`

```python
def start_plan_batch(plans: list[dict], *, mat_hangar_id: int | None, allow_short: bool=False, char_name: str | None=None, facility: str | None=None) -> dict
```

批量启动（产线小助手/组）。逐条独立，单条失败不中断其余。

定义行：`661`
