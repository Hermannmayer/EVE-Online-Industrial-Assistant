# services.esi.data_sync_service

> 源文件 `services/esi/data_sync_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

统一数据同步中心（ESI & 第三方行情/历史/工业/LP/资产 合一调度）。

将原先散落在顶栏「更新价格」、PLEX 页「补齐历史 (EVE Ref)」、LP 页「刷新 LP 表」等各处的
外部数据拉取收口到单一服务，按 5 个领域维护新鲜度（TTL）、支持智能增量同步与按项强制刷新，
并在同步完成后统一递增缓存版本号并清理市场监控只读缓存。

## 函数

### `subscribe_sync_event`

```python
def subscribe_sync_event(callback: Callable[[list[str], int], Any]) -> None
```

注册同步完成事件回调：`callback(domains: list[str], generation: int)`。

定义行：`28`

### `unsubscribe_sync_event`

```python
def unsubscribe_sync_event(callback: Callable[[list[str], int], Any]) -> None
```

取消注册同步完成事件回调。

定义行：`37`

### `_emit_sync_event`

```python
def _emit_sync_event(domains: list[str], generation: int) -> None
```

线程安全地广播同步完成事件；单个订阅者异常会被捕获记录，不影响同步流程。

定义行：`46`

### `get_cache_generation`

```python
def get_cache_generation() -> int
```

返回当前进程内市场数据缓存版本号（每次成功同步后自增）。

定义行：`58`

### `bump_cache_generation`

```python
def bump_cache_generation(*, _emit: bool=True) -> int
```

递增并返回进程内市场数据缓存版本号，默认自动触发同步事件广播与空闲内存回收。

定义行：`63`

### `_run_coro`

```python
def _run_coro(coro: Any) -> Any
```

在同步上下文中安全执行协程（兼容已有事件循环场景）。

定义行：`150`

### `_table_exists`

```python
def _table_exists(conn, table: str) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`163`

### `_meta_db_key`

```python
def _meta_db_key(conn_mgr: Any, conn: Any) -> str
```

Resolve a stable cache key for the market DB file (empty string if unknown/in-memory).

定义行：`175`

### `_ensure_sync_meta_table`

```python
def _ensure_sync_meta_table(conn, *, conn_mgr: Any=None, force: bool=False) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`190`

### `_format_age`

```python
def _format_age(ts: float | None, now_ts: float) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`208`

### `_probe_db_timestamps`

```python
def _probe_db_timestamps(conn, conn_mgr=None) -> dict[str, float]
```

从各业务表反推真实数据更新时间（首次运行无 meta 记录时依然准确）。

定义行：`221`

### `_parse_ts`

```python
def _parse_ts(val: Any) -> float
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`278`

### `get_sync_status`

```python
def get_sync_status(_db=None) -> list[dict[str, Any]]
```

返回所有同步领域的新鲜度状态（用于数据同步中心 UI 展示）。

定义行：`300`

### `_record_sync_meta`

```python
def _record_sync_meta(domain: str, status: str, summary: str, *, _db=None) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`351`

### `run_data_sync`

```python
def run_data_sync(domains: list[str] | tuple[str, ...] | None=None, *, force: bool=False, region_id: int=10000002, progress_cb: Callable[[str], None] | None=None, price_trigger: Callable[[], Any] | None=None, should_stop: Callable[[], bool] | None=None, _db=None) -> dict[str, Any]
```

统一执行指定领域的数据同步。

定义行：`370`

## 类

### `class SyncDomainMeta`

::: warning ⚠️ 待补 docstring
此类暂无 docstring，欢迎补充。
:::

定义行：`101`
