# services.infra.startup_warmup

> 源文件 `services/infra/startup_warmup.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

Sidecar 启动后后台错峰静默预热高频热点缓存（不阻塞首屏且避让前台请求）。

## 函数

### `register_warmup_tasks`

```python
def register_warmup_tasks(tasks: list[WarmupTask]) -> None
```

由应用装配层显式注入后台预热任务清单，避免 services 层反向依赖 api 层。

定义行：`19`

### `_build_warmup_tasks`

```python
def _build_warmup_tasks() -> list[WarmupTask]
```

返回已注册的冷启动后台错峰预热任务清单副本。

定义行：`25`

### `_run_warmup_tasks`

```python
def _run_warmup_tasks(delay_s: float, step_gap_s: float=2.5, quiet_window_s: float=2.0, tasks: list[WarmupTask] | None=None) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`30`

### `start_background_warmup`

```python
def start_background_warmup(*, delay_s: float=5.0, step_gap_s: float=2.5, quiet_window_s: float=2.0, tasks: list[WarmupTask] | None=None) -> threading.Thread | None
```

在测试环境与显式禁用外，启动低优先级后台线程错峰预热核心缓存。

定义行：`58`

### `mark_foreground_activity`

```python
def mark_foreground_activity() -> None
```

记录最近一次前台 API 请求的单调时钟时间戳，供后台预热让出 GIL。

定义行：`78`

### `_wait_for_quiet_window`

```python
def _wait_for_quiet_window(quiet_window_s: float, max_wait_s: float=10.0) -> float
```

若距上次前台请求不足 quiet_window_s，短睡让出 GIL，最多等待 max_wait_s 防饿死。

定义行：`84`
