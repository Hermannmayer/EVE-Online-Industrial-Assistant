# services.importers.everef_history

> 源文件 `services/importers/everef_history.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

EVE Ref 每日市场历史归档批量导入器（market.db 可重建缓存）。

数据源:
  https://data.everef.net/market-history/&#123;YYYY&#125;/market-history-&#123;YYYY-MM-DD&#125;.csv.bz2

表 `history_archive_meta` 位于 `market.db`，属于可重建缓存，不走 `schema_migrations`。

## 函数

### `_ensure_tables`

```python
def _ensure_tables(conn) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`36`

### `parse_everef_csv_bytes`

```python
def parse_everef_csv_bytes(bz2_bytes: bytes, target_regions: set[int]) -> list[tuple[int, int, str, float, float, float, int, int]]
```

解压 EVE Ref `.csv.bz2` 并按 `target_regions` 过滤。

定义行：`44`

### `_download_archive`

```python
def _download_archive(url: str, *, timeout: float=30.0) -> bytes | None
```

下载单个 `.csv.bz2` 归档；404 返回 None，其他异常向上抛出。

定义行：`77`

### `sync_everef_history`

```python
def sync_everef_history(region_ids: list[int] | None=None, days: int=90, progress_cb: Callable[[int, int, str], None] | None=None, _db=None) -> dict[str, Any]
```

从 EVE Ref 每日归档回填 `market.db.price_history`。

定义行：`89`
