# services.importers.getprices_orders

> 源文件 `services/importers/getprices_orders.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

市场挂单分页抓取、PLEX 全局盘口与价格快照落库（由 getprices.py 拆分）。

## 函数

### `fetch_baseline_prices`

```python
async def fetch_baseline_prices() -> dict[int, dict]
```

/markets/prices/ — 1次请求，极快。

定义行：`20`

### `fetch_plex_global_book`

```python
async def fetch_plex_global_book() -> dict[int, dict]
```

用 Global PLEX Market（region `_gp_const.PLEX_REGION_ID`）的真实盘口覆盖 PLEX 兜底价。

定义行：`49`

### `_fetch_order_pages_detailed`

```python
async def _fetch_order_pages_detailed(client: APIClient, region_id: int, order_type: str, total_pages: int) -> tuple[list, bool]
```

并发拉取一个区域指定方向的所有订单页（全局限流 ≤20 req/s）。

定义行：`98`

### `fetch_order_pages`

```python
async def fetch_order_pages(client: APIClient, region_id: int, order_type: str, total_pages: int) -> list
```

并发拉取一个区域指定方向的所有订单页（兼容旧签名，只返回数据）。

定义行：`137`

### `discover_pages`

```python
async def discover_pages(client: APIClient, targets: list[tuple[str, int]] | None=None) -> dict
```

并发获取所有流的总页数（8次请求）

定义行：`143`

### `fetch_orders_detailed`

```python
async def fetch_orders_detailed(regions: list[tuple[str, int]] | None=None) -> tuple[dict[int, dict[int, dict]], set[int]]
```

4 区域实时订单，按 region_id → type_id 组织，并返回完整拉取成功的区域。

定义行：`179`

### `fetch_orders`

```python
async def fetch_orders(regions: list[tuple[str, int]] | None=None) -> dict[int, dict[int, dict]]
```

兼容旧签名：只返回 &#123;region_id: &#123;type_id: &#123;...&#125;&#125;&#125;。

定义行：`244`

### `_complete_regions_only`

```python
def _complete_regions_only(order_prices: dict[int, dict[int, dict]], complete_regions: set[int] | None) -> dict[int, dict[int, dict]]
```

只保留「买卖两方向全部页都成功」的区域，供成交量快照写入（02-06）。

定义行：`250`

### `save_snapshot`

```python
async def save_snapshot(all_regions: dict[int, dict[int, dict]])
```

保存各区域当日成交量快照

定义行：`264`

### `save_prices`

```python
async def save_prices(baseline: dict[int, dict], order_prices: dict[int, dict[int, dict]], region_ids: list[int] | None=None, complete_regions: set[int] | None=None) -> int
```

写入各区域价格（仅覆盖指定区域）。

定义行：`298`
