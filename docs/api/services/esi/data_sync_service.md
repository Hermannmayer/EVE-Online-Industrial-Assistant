# services.esi.data_sync_service

> 源文件 `services/esi/data_sync_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

统一数据同步中心（ESI & 第三方行情/合同/击杀/角色/工业/历史/LP 合一调度）。

将各处外部数据拉取收口到单一服务，按 7 个数据域维护新鲜度（TTL）与用户策略配置，
支持智能增量同步、按项强制刷新与后台自动调度，并在同步完成后统一递增缓存版本号。

## 函数

### `subscribe_sync_event`

```python
def subscribe_sync_event(callback: Callable[[list[str], int], Any]) -> None
```

注册同步完成事件回调：`callback(domains: list[str], generation: int)`。

定义行：`49`

### `unsubscribe_sync_event`

```python
def unsubscribe_sync_event(callback: Callable[[list[str], int], Any]) -> None
```

取消注册同步完成事件回调。

定义行：`58`

### `_emit_sync_event`

```python
def _emit_sync_event(domains: list[str], generation: int) -> None
```

线程安全地广播同步完成事件；单个订阅者异常会被捕获记录，不影响同步流程。

定义行：`67`

### `get_cache_generation`

```python
def get_cache_generation() -> int
```

返回当前进程内市场数据缓存版本号（委托 core.cache_generation）。

定义行：`79`

### `bump_cache_generation`

```python
def bump_cache_generation(*, _emit: bool=True) -> int
```

递增并返回进程内市场数据缓存版本号，默认自动触发同步事件广播与空闲内存回收。

定义行：`84`

### `default_sync_config`

```python
def default_sync_config() -> dict[str, Any]
```

返回统一数据同步引擎的默认策略配置（深拷贝）。

定义行：`208`

### `get_sync_config`

```python
def get_sync_config() -> dict[str, Any]
```

读取并合并持久化同步策略配置，同时与旧版价格更新字段平滑联动。

定义行：`223`

### `_persist_sync_config`

```python
def _persist_sync_config(cfg: dict[str, Any]) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`260`

### `save_sync_config`

```python
def save_sync_config(patch: dict[str, Any]) -> dict[str, Any]
```

校验并合并保存同步策略配置，同时回写旧版价格更新兼容字段。

定义行：`275`

### `reset_sync_config`

```python
def reset_sync_config() -> dict[str, Any]
```

将同步策略配置重置为默认值并持久化返回。

定义行：`302`

### `_run_coro`

```python
def _run_coro(coro: Any) -> Any
```

在同步上下文中安全执行协程（兼容已有事件循环场景）。

定义行：`307`

### `_table_exists`

```python
def _table_exists(conn, table: str) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`320`

### `_meta_db_key`

```python
def _meta_db_key(conn_mgr: Any, conn: Any) -> str
```

Resolve a stable cache key for the market DB file (empty string if unknown/in-memory).

定义行：`332`

### `_ensure_sync_meta_table`

```python
def _ensure_sync_meta_table(conn, *, conn_mgr: Any=None, force: bool=False) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`347`

### `_format_age`

```python
def _format_age(ts: float | None, now_ts: float) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`365`

### `_probe_db_timestamps`

```python
def _probe_db_timestamps(conn, conn_mgr=None) -> dict[str, float]
```

从各业务表反推真实数据更新时间（首次运行无 meta 记录时依然准确）。

定义行：`378`

### `_parse_ts`

```python
def _parse_ts(val: Any) -> float
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`434`

### `get_sync_status`

```python
def get_sync_status(_db=None) -> list[dict[str, Any]]
```

返回所有同步领域的新鲜度状态与策略配置（用于数据同步中心 UI 展示与调度）。

定义行：`459`

### `run_data_sync`

```python
def run_data_sync(domains: list[str] | tuple[str, ...] | None=None, *, force: bool=False, only_enabled: bool=False, region_id: int=10000002, progress_cb: Callable[[str], None] | None=None, price_trigger: Callable[[], Any] | None=None, should_stop: Callable[[], bool] | None=None, _db=None) -> dict[str, Any]
```

统一执行指定领域的数据同步（显式注入当前模块依赖给 data_sync_runner）。

定义行：`520`

### `_record_sync_meta`

```python
def _record_sync_meta(domain: str, status: str, summary: str, *, _db=None) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`558`

## 类

### `class SyncDomainMeta`

::: warning ⚠️ 待补 docstring
此类暂无 docstring，欢迎补充。
:::

定义行：`127`
