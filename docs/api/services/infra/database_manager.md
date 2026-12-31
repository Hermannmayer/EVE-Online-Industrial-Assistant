# services.infra.database_manager

> 源文件 `services/infra/database_manager.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

DatabaseManager — 多库连接管理器（连接复用 + WAL 并发加固版）

封装四个独立数据库的连接管理，支持 ATTACH DATABASE 跨库查询。
同一线程内相同配置的连接自动复用，避免重复打开和 ATTACH 开销。

加固特性（v19）：
- 首次建连仅在非 WAL 模式时切换 `PRAGMA journal_mode=WAL`，避免新建连接触发排他锁竞争；
- 统一设置 `PRAGMA journal_size_limit=67108864`（64MB 上限），防止 900MB+ 大库 WAL 无限膨胀；
- 提供 `write_transaction()`（按库 RLock + `BEGIN IMMEDIATE`），杜绝并发写入 `DEFERRED -> RESERVED`
  升级触发的 `SQLITE_BUSY`；
- 提供 `checkpoint(db_name, mode)` 与 `checkpoint_all(mode)`，支持后台 `PASSIVE` 与退出期 `TRUNCATE`。

用法:
    db = DatabaseManager()
    with db.connect('user', 'ref', 'mkt') as conn:
        cursor = conn.execute("SELECT * FROM ref.item i JOIN mkt.market_prices mp ...")
    with db.write_transaction('user') as conn:
        conn.execute("INSERT INTO ...")

## 函数

### `_apply_mmap_safe`

```python
def _apply_mmap_safe(conn: sqlite3.Connection, db_alias: str) -> None
```

为只读/重读库尝试启用 64MB mmap；不支持时静默忽略。

定义行：`136`

### `_configure_connection`

```python
def _configure_connection(conn: sqlite3.Connection, db_alias: str) -> None
```

为新建立的 SQLite 连接统一应用并发与 WAL 参数。

定义行：`146`

### `get_db`

```python
def get_db() -> DatabaseManager
```

获取全局 DatabaseManager 单例

定义行：`575`

## 类

### `class _DynamicDbPathMap`（继承 `dict[str, str]`）

兼容 dict API 的动态数据库路径映射：未显式覆写时实时读取 core.paths.db_path。

定义行：`49`

#### 方法

##### `__init__`

```python
def __init__(self, defaults: dict[str, str]) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`52`
##### `_resolve`

```python
def _resolve(self, alias: str) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`57`
##### `__getitem__`

```python
def __getitem__(self, key: str) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`64`
##### `get`

```python
def get(self, key: str, default: Any=None) -> Any
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`67`
##### `__setitem__`

```python
def __setitem__(self, key: str, value: str) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`73`
##### `__delitem__`

```python
def __delitem__(self, key: str) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`80`
##### `pop`

```python
def pop(self, key: str, *args: Any) -> Any
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`84`
##### `clear`

```python
def clear(self) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`94`
##### `update`

```python
def update(self, *args: Any, **kwargs: Any) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`98`
##### `__contains__`

```python
def __contains__(self, key: object) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`102`
##### `__iter__`

```python
def __iter__(self)
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`105`
##### `keys`

```python
def keys(self)
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`108`
##### `values`

```python
def values(self)
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`111`
##### `items`

```python
def items(self)
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`114`
##### `copy`

```python
def copy(self) -> dict[str, str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`117`

### `class DatabaseManager`

线程安全的多数据库连接管理器（连接复用 + 写事务串行化版）

同一线程内，相同 (primary, attach) 配置的连接会自动复用，
避免重复打开物理连接和执行 ATTACH DATABASE。

定义行：`166`

#### 方法

##### `__init__`

```python
def __init__(self) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`173`
##### `_reap_dead_threads_locked`

```python
def _reap_dead_threads_locked(self) -> None
```

清理已退出线程遗留的连接缓存与深度表，避免短命线程导致连接与内存泄漏。

定义行：`185`
##### `_get_cache`

```python
def _get_cache(self) -> dict[str, sqlite3.Connection]
```

获取当前线程的连接缓存字典

定义行：`212`
##### `_get_conn_paths`

```python
def _get_conn_paths(self) -> dict[str, tuple[str, ...]]
```

获取当前线程按连接 key 记录的物理路径元组字典。

定义行：`224`
##### `_get_depths`

```python
def _get_depths(self) -> dict[str, int]
```

获取当前线程按连接 key 维护的事务嵌套深度字典。

定义行：`235`
##### `_cache_key`

```python
def _cache_key(primary: str, attach: tuple[str, ...]) -> str
```

生成连接配置的唯一缓存 key：primary:sorted_unique_attach

定义行：`247`
##### `_get_or_create`

```python
def _get_or_create(self, primary: DB_ALIAS, attach: tuple[str, ...]) -> sqlite3.Connection
```

从缓存获取连接，不存在则创建并缓存

定义行：`252`
##### `shrink_memory`

```python
def shrink_memory(self) -> None
```

对当前线程缓存的空闲 SQLite 连接执行 shrink_memory，释放页缓存。

定义行：`322`
##### `connect`

```python
def connect(self, primary: DB_ALIAS, *attach: DB_ALIAS) -> Generator[sqlite3.Connection]
```

获取连接（自动复用），ATTACH 需要的辅助库。

定义行：`337`
##### `write_transaction`

```python
def write_transaction(self, primary: DB_ALIAS, *attach: DB_ALIAS) -> Generator[sqlite3.Connection]
```

进程内按库串行化 + `BEGIN IMMEDIATE` 写事务。

定义行：`381`
##### `query_all`

```python
def query_all(self, primary: DB_ALIAS, sql: str, params: Sequence[Any]=(), *attach: DB_ALIAS) -> list[sqlite3.Row]
```

执行只读查询并返回全部结果行。

定义行：`395`
##### `query_one`

```python
def query_one(self, primary: DB_ALIAS, sql: str, params: Sequence[Any]=(), *attach: DB_ALIAS) -> sqlite3.Row | None
```

执行只读查询并返回首行，无匹配时返回 None。

定义行：`406`
##### `query_by_ids`

```python
def query_by_ids(self, primary: DB_ALIAS, sql_template: str, ids: Iterable[Any], *, prefix_params: Sequence[Any]=(), suffix_params: Sequence[Any]=(), attach: tuple[DB_ALIAS, ...]=(), chunk_size: int=SQLITE_IN_CHUNK) -> list[sqlite3.Row]
```

按 ID 列表去重保序分块执行 IN 查询，合并返回全部结果行；空输入不建连。

定义行：`418`
##### `execute_write`

```python
def execute_write(self, primary: DB_ALIAS, sql: str, params: Sequence[Any]=(), *attach: DB_ALIAS) -> int
```

在按库串行化写事务中执行单条写 SQL，返回受影响行数。

定义行：`441`
##### `checkpoint`

```python
def checkpoint(self, db_name: DB_ALIAS, mode: CHECKPOINT_MODE='PASSIVE') -> tuple[int, int, int]
```

执行指定库的 WAL checkpoint，返回 `(busy, log_frames, checkpointed_frames)`。

定义行：`453`
##### `checkpoint_all`

```python
def checkpoint_all(self, mode: CHECKPOINT_MODE='TRUNCATE') -> dict[str, tuple[int, int, int]]
```

对所有已存在的数据库执行 WAL checkpoint（退出收尾用，单项失败不阻断其余库）。

定义行：`479`
##### `direct_connect`

```python
def direct_connect(self, db_alias: DB_ALIAS) -> sqlite3.Connection
```

直接连接（不经过 context manager，不走缓存），用于 Worker/后台线程等简单场景。

定义行：`492`
##### `close_thread_connections`

```python
def close_thread_connections(self) -> None
```

关闭并清理当前线程的缓存连接（Worker 线程退出时调用，防止 FD 泄漏）。

定义行：`503`
##### `suspend_for_maintenance`

```python
def suspend_for_maintenance(self, timeout: float=10.0) -> Generator[None]
```

等待所有在途事务结束后关闭全部缓存连接，并在退出块前阻塞新的顶层连接。

定义行：`526`
##### `close_all`

```python
def close_all(self, timeout: float=10.0) -> None
```

安全关闭所有线程的缓存连接（等待在途事务完成后关库，应用退出或还原时调用）。

定义行：`564`
