# services.market.system_kills_service

> 源文件 `services/market/system_kills_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

ESI 星系击毁雷达服务 — 缓存 /universe/system_kills/（1 小时 TTL），供避险路由使用。

## 函数

### `_ensure_table`

```python
def _ensure_table() -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`30`

### `_load_from_db`

```python
def _load_from_db() -> tuple[dict[int, tuple[int, int]], str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`35`

### `_db_fetched_age_seconds`

```python
def _db_fetched_age_seconds(latest_iso: str) -> float | None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`51`

### `get_system_kill_map`

```python
def get_system_kill_map() -> dict[int, tuple[int, int]]
```

同步读取内存或 SQLite 缓存中的星系近 1 小时击毁映射 `&#123;system_id: (ship_kills, pod_kills)&#125;`。

定义行：`63`

### `refresh_system_kills`

```python
async def refresh_system_kills(force: bool=False) -> dict[int, tuple[int, int]]
```

异步刷新 ESI `/universe/system_kills/`（无需鉴权），写入 `market.db.system_kills_cache`。

定义行：`80`
