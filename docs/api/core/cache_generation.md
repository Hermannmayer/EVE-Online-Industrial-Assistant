# core.cache_generation

> 源文件 `core/cache_generation.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

全局缓存代次计数器与失效回调注册中心（供 core/services/api 单向依赖，避免逆向导入）。

## 函数

### `get_cache_generation`

```python
def get_cache_generation() -> int
```

读取当前全局市场/同步缓存代次号。

定义行：`15`

### `bump_cache_generation`

```python
def bump_cache_generation() -> int
```

原子递增全局缓存代次号并返回新值。

定义行：`21`

### `register_cache_invalidator`

```python
def register_cache_invalidator(fn: Callable[[], None]) -> None
```

注册同步完成后需触发的缓存失效回调（幂等去重）。

定义行：`29`

### `run_cache_invalidators`

```python
def run_cache_invalidators() -> None
```

依次执行所有已注册的缓存失效回调；单个回调异常仅记录日志不阻断其余回调。

定义行：`36`
