# services.importers.getlpstore

> 源文件 `services/importers/getlpstore.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

NPC 军团 LP 商店兑换比例同步与只读查询。

公开 ESI 端点（无需 OAuth 令牌）：
  GET https://esi.evetech.net/latest/loyalty/stores/&#123;corp_id&#125;/offers/

表 `lp_store_offers` 位于 `market.db`，属于可重建缓存，不进 `schema_migrations.py`。

## 函数

### `_faction_label`

```python
def _faction_label(corp_id: int) -> str
```

军团所属阵营的显示名；en-US 返回英文阵营名。

定义行：`110`

### `_table_exists`

```python
def _table_exists(conn: sqlite3.Connection, table_name: str, schema: str='main') -> bool
```

检查指定库中是否存在表。

定义行：`149`

### `_fetch_corp_offers`

```python
async def _fetch_corp_offers(session: aiohttp.ClientSession, corp_id: int, *, timeout_s: float=20.0) -> tuple[int, list[dict[str, Any]] | None, str | None, bool]
```

拉取单个军团 LP 商店列表；返回 (corp_id, offers_or_none, etag, not_modified)。

定义行：`158`

### `sync_lp_store_offers_async`

```python
async def sync_lp_store_offers_async(corps: dict[int, str] | list[int] | None=None, _db=None) -> dict[str, Any]
```

异步拉取公开 ESI LP 商店报价并写入 `market.db.lp_store_offers`。

定义行：`212`

### `sync_lp_store_offers`

```python
def sync_lp_store_offers(corps: dict[int, str] | list[int] | None=None, _db=None) -> dict[str, Any]
```

同步包装器：在无运行事件循环时直接 `asyncio.run`；否则新开事件循环执行。

定义行：`288`

### `_load_latest_prices`

```python
def _load_latest_prices(conn: sqlite3.Connection, region_id: int) -> dict[int, dict[str, Any]]
```

读取指定星域最新 `market_prices` 行（只读）。

定义行：`305`

### `_load_daily_stats_30d`

```python
def _load_daily_stats_30d(conn: sqlite3.Connection, region_id: int) -> dict[int, tuple[float, float]]
```

计算最近 30 天（按最新日期向前 30 天）各物品的 `(日均ISK成交额, 日均成交量)`。

定义行：`325`

### `_load_daily_isk_30d`

```python
def _load_daily_isk_30d(conn: sqlite3.Connection, region_id: int) -> dict[int, float]
```

计算最近 30 天（按最新日期向前 30 天）各物品的日均 ISK 成交额（只读）。

定义行：`344`

### `_lp_cache_generation`

```python
def _lp_cache_generation() -> int
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`355`

### `_lp_cache_get`

```python
def _lp_cache_get(key: tuple) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]] | None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`365`

### `_lp_cache_set`

```python
def _lp_cache_set(key: tuple, all_rows: list[dict[str, Any]], factions: list[dict[str, Any]], corps: list[dict[str, Any]]) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`378`

### `get_lp_exchange_rates`

```python
def get_lp_exchange_rates(region_id: int=JITA_RID, limit: int=200, min_daily_isk: float=0.0, faction: str='', corp_id: int=0, price_mode: str='sell', query: str='', offer_type: str='all', sales_tax_pct: float | None=None, broker_fee_pct: float | None=None, solar_system_id: int | None=None, _db=None) -> dict[str, Any]
```

只读计算 LP 兑换率榜（ISK/LP 降序），支持阵营/军团/成交额/关键词/买卖价模式/报价类型/税率筛选。

定义行：`392`

### `_attach_lp_names_inplace`

```python
def _attach_lp_names_inplace(conn_mgr, rows: list[dict[str, Any]]) -> None
```

用 ref 为主库的连接批量填充中英文名及 BPC 产物名，避免 `no such table: item`。

定义行：`760`

### `_attach_lp_names`

```python
def _attach_lp_names(conn_mgr, updated_at: str | None, top_rows: list[dict[str, Any]]) -> dict[str, Any]
```

用 ref 为主库的连接调用 `resolve_item_names_batch`，避免 `no such table: item`。

定义行：`798`
