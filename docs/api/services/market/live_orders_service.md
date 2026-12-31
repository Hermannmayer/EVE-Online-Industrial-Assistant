# services.market.live_orders_service

> 源文件 `services/market/live_orders_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

ESI 实时盘口订单拉取与空间站名称解析服务（供查询路由与 AI 工具共享）。

## 函数

### `invalidate_station_name_cache`

```python
def invalidate_station_name_cache() -> None
```

清空空间站名称内存缓存。

定义行：`18`

### `fetch_esi_order_side`

```python
async def fetch_esi_order_side(client: Any, url: str, type_id: int, order_type: str) -> tuple[int | None, list[dict[str, Any]]]
```

拉取单侧（buy/sell）ESI 市场订单，最多翻页 20 页。

定义行：`23`

### `resolve_order_station_names`

```python
async def resolve_order_station_names(client: Any, location_ids: list[int]) -> None
```

优先从本地静态库解析空间站名，未命中的 NPC 空间站批量回查 ESI `/universe/names/`。

定义行：`46`

### `fetch_live_orders_async`

```python
async def fetch_live_orders_async(type_id: int, region_id: int, *, error_message: str='ESI 订单拉取失败（网络/限流）') -> tuple[list[dict[str, Any]], list[dict[str, Any]]]
```

并发拉取指定物品在星域内的实时买卖盘口并附带空间站名。

定义行：`77`
