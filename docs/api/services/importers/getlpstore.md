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

定义行：`116`

### `_table_exists`

```python
def _table_exists(conn: sqlite3.Connection, table_name: str, schema: str='main') -> bool
```

检查指定库中是否存在表。

定义行：`155`

### `_fetch_corp_offers`

```python
async def _fetch_corp_offers(session: aiohttp.ClientSession, corp_id: int, *, timeout_s: float=20.0) -> tuple[int, list[dict[str, Any]] | None, str | None, bool]
```

拉取单个军团 LP 商店列表；返回 (corp_id, offers_or_none, etag, not_modified)。

定义行：`164`

### `sync_lp_store_offers_async`

```python
async def sync_lp_store_offers_async(corps: dict[int, str] | list[int] | None=None, _db=None) -> dict[str, Any]
```

异步拉取公开 ESI LP 商店报价并写入 `market.db.lp_store_offers`。

定义行：`219`

### `sync_lp_store_offers`

```python
def sync_lp_store_offers(corps: dict[int, str] | list[int] | None=None, _db=None) -> dict[str, Any]
```

同步包装器：在无运行事件循环时直接 `asyncio.run`；否则新开事件循环执行。

定义行：`296`
