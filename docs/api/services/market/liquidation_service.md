# services.market.liquidation_service

> 源文件 `services/market/liquidation_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

ESI 滞销清仓与盈亏比核算服务 — 识别被压价/滞销/破发卖单，输出三档透明报价与 7/30 日 KPI。

## 函数

### `_fetch_paginated_json`

```python
async def _fetch_paginated_json(client: APIClient, url: str, token: str, *, scope_hint: str, max_pages: int=10) -> list[dict[str, Any]]
```

按 X-Pages 分页拉取 ESI 列表接口（如钱包流水与日志），避免只取第一页。

定义行：`27`

### `_fetch_character_orders_and_wallet`

```python
async def _fetch_character_orders_and_wallet(character_id: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], bool]
```

拉取角色活跃订单、成交流水与钱包日志；403/离线优雅降级。

定义行：`72`

### `_load_liquidation_metadata`

```python
def _load_liquidation_metadata(tids: list[int]) -> tuple[dict[int, tuple[str, str]], dict[tuple[int, int], tuple[float, float]]]
```

同步批量读取物品中英文名与市场买卖价，供事件循环卸载执行。

定义行：`109`

### `_resolve_region_ids_by_location`

```python
def _resolve_region_ids_by_location(location_ids: list[int]) -> dict[int, int]
```

从 reference.db 反查空间站所属真实星域 ID。

定义行：`135`

### `_fallback_local_orders`

```python
def _fallback_local_orders(character_id: int) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`157`

### `analyze_liquidation`

```python
async def analyze_liquidation(character_id: int | None=None, *, stale_days: int=7, period_days: int=30) -> dict[str, Any]
```

分析指定角色滞销卖单与近 `period_days` 天盈亏比。

定义行：`182`
