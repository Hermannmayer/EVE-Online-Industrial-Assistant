# services.market.market_source_sync

> 源文件 `services/market/market_source_sync.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

统一多空间市场源流式同步引擎：ETag/304 跳过、order_id 去重聚合、403/404 熔断与 WAL 短事务写库。

## 函数

### `aggregate_orders_page`

```python
def aggregate_orders_page(agg: dict[int, list[float]], orders: list[dict[str, Any]], *, filter_location_id: int | None=None, seen_order_ids: set[int] | None=None) -> int
```

流式将一页 ESI 订单聚合进内存 `agg[type_id] = [buy_max, sell_min, buy_vol, sell_vol]`。

定义行：`24`

### `_is_not_expired`

```python
def _is_not_expired(expires_at: str) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`68`

### `_update_source_state`

```python
def _update_source_state(source_id: str, *, status: str, last_error: str='', etag: str | None=None, expires_at: str | None=None, last_sync_at: str | None=None, disable_auto_sync: bool=False) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`87`

### `_write_source_prices_tx`

```python
def _write_source_prices_tx(source_id: str, agg: dict[int, list[float]], updated_at: str) -> int
```

单源 WAL 短事务串行写入聚合摘要表（绝不落盘全量原始盘口）。

定义行：`116`

### `_fetch_esi_page`

```python
async def _fetch_esi_page(session: Any, url: str, *, headers: dict[str, str]) -> tuple[int, Any, dict[str, str]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`133`

### `sync_market_source_async`

```python
async def sync_market_source_async(source_id: str, *, force: bool=False) -> dict[str, Any]
```

异步流式同步单个自定义市场源，含 ETag/Expires 跳过、403/404 熔断与 Error-Limit 退避。

定义行：`148`

### `sync_market_source`

```python
def sync_market_source(source_id: str, *, force: bool=False) -> dict[str, Any]
```

同步包装函数，供非 async 调用方触发单源刷新。

定义行：`284`
