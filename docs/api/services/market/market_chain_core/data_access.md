# services.market.market_chain_core.data_access

> 源文件 `services/market/market_chain_core/data_access.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

产业链数据访问辅助：表探测、分批、成交额与名称查询。

## 函数

### `_table_exists`

```python
def _table_exists(conn, name: str, schema: str='main') -> bool
```

检查指定 schema 里有没有这张表（`connect("mkt", ...)` 主库是 `main`，`connect("ref", "mkt", ...)` 时才传 `schema="mkt"`）。

定义行：`13`

### `_chunks`

```python
def _chunks(ids: list[int]) -> Iterator[list[int]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`28`

### `_item_columns`

```python
def _item_columns(conn) -> set[str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`33`

### `_table_exists_in`

```python
def _table_exists_in(conn, schema: str, name: str) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`42`

### `_latest_history_date`

```python
def _latest_history_date(conn, region_id: int, schema: str='main') -> date | None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`56`

### `_load_turnover_rows`

```python
def _load_turnover_rows(conn, region_id: int, anchor_date: date) -> list[tuple[int, float]]
```

一次查询近 30 天成交额排行（供多条产业链共享）。

定义行：`69`

### `_resolve_names_ref`

```python
def _resolve_names_ref(conn_mgr, tids: list[int]) -> dict[int, str]
```

用 ref 为主库的连接解析物品名，避免在 `connect('mkt', 'ref')` 下报 `no such table: item`。

定义行：`88`

### `_batch_blueprint_products`

```python
def _batch_blueprint_products(conn, product_ids: list[int], activity: str='manufacturing') -> dict[int, tuple[int, int]]
```

批量预加载 `product_type_id -> (blueprint_type_id, output_qty)`（优先非测试蓝图、确定性排序）。

定义行：`100`
