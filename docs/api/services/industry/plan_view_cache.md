# services.industry.plan_view_cache

> 源文件 `services/industry/plan_view_cache.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

工业计划列表与甘特排期的事件驱动 + user.db 状态签名进程内缓存。

## 函数

### `_user_db_sig`

```python
def _user_db_sig() -> str
```

读取当前 user.db 路径、文件状态与 production_plans 轻量内容签名，防直写 SQL 读到陈旧快照。

定义行：`37`

### `invalidate_plan_view_cache`

```python
def invalidate_plan_view_cache(_payload: dict[str, Any] | None=None) -> None
```

清空计划列表与甘特排期缓存，供领域事件与到期自动转 ready 路径调用。

定义行：`64`

### `ensure_plan_view_cache_wired`

```python
def ensure_plan_view_cache_wired() -> None
```

幂等订阅相关领域事件，确保任一写路径变更后自动失效缓存。

定义行：`70`

### `get_or_compute_plans`

```python
def get_or_compute_plans(status: str, category: str, compute_fn: Callable[[], dict[str, Any]], *, expired_count: int=0) -> dict[str, Any]
```

按筛选条件与 user.db 签名读取或计算计划列表缓存；命中返回深拷贝避免调用方污染缓存。

定义行：`82`

### `get_or_compute_gantt`

```python
def get_or_compute_gantt(compute_fn: Callable[[], dict[str, Any]], *, expired_count: int=0) -> dict[str, Any]
```

按 user.db 签名读取或计算甘特排期缓存；命中返回深拷贝避免调用方污染缓存。

定义行：`102`
