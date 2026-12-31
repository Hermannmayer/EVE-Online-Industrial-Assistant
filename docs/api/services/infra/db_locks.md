# services.infra.db_locks

> 源文件 `services/infra/db_locks.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

并行初始化与后台线程对同一 SQLite 库的写操作串行化。

多个步骤并行下载时会写同一数据库（reference.db 有 items/implants/rigs/
industry/sde_data 五个写者）。WAL + busy_timeout 已缓解锁冲突，但大事务
并发写仍可能互相阻塞（database is locked）。

这里通过共享的底层 threading.Lock 桥接异步写锁（get_db_write_lock）与同步
可重入写锁（get_sync_db_write_lock），确保 asyncio 导入协程与后台同步线程
（如 QThread / 价格刷新 / 备份）对同一库的写操作真正互斥。

## 函数

### `_get_base_lock`

```python
def _get_base_lock(alias: str) -> threading.Lock
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`136`

### `get_db_write_lock`

```python
def get_db_write_lock(alias: str) -> _BridgedAsyncWriteLock
```

返回指定库的异步写锁（按当前运行事件循环隔离，并与同步写锁互斥）。

定义行：`147`

### `get_sync_db_write_lock`

```python
def get_sync_db_write_lock(alias: str) -> _SyncReentrantWriteLock
```

返回指定库的进程内同步可重入写锁（线程安全惰性创建，并与异步写锁互斥）。

定义行：`166`

### `reset_db_locks`

```python
def reset_db_locks() -> None
```

清理未处于锁定状态的异步写锁，保留仍在途的锁避免破坏互斥。

定义行：`178`

## 类

### `class _SyncReentrantWriteLock`

基于非重入底层 threading.Lock 的可重入同步写锁，可与异步桥接锁互斥。

定义行：`17`

#### 方法

##### `__init__`

```python
def __init__(self, base_lock: threading.Lock) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`20`
##### `acquire`

```python
def acquire(self, blocking: bool=True, timeout: float=-1) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`26`
##### `release`

```python
def release(self) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`40`
##### `__enter__`

```python
def __enter__(self) -> '_SyncReentrantWriteLock'
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`50`
##### `__exit__`

```python
def __exit__(self, exc_type, exc, tb) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`54`

### `class _BridgedAsyncWriteLock`

按事件循环隔离的异步写锁，同时获取底层跨线程写锁实现异/同步互斥。

定义行：`58`

#### 方法

##### `__init__`

```python
def __init__(self, async_lock: asyncio.Lock, base_lock: threading.Lock) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`61`
##### `locked`

```python
def locked(self) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`66`
##### `acquire`

```python
async def acquire(self) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`69`
##### `release`

```python
def release(self) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`108`
##### `__aenter__`

```python
async def __aenter__(self) -> '_BridgedAsyncWriteLock'
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`117`
##### `__aexit__`

```python
async def __aexit__(self, exc_type, exc, tb) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`121`
