# services.storage.history_parquet_store

> 源文件 `services/storage/history_parquet_store.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

DuckDB + Parquet 历史行情冷热分离引擎（零 Qt 依赖）。

负责将 `market.db.price_history` 导出为按 `year_month` 分区的 ZSTD 压缩 Parquet 文件，
并提供增量合并写入及基于 DuckDB 窗口函数的历史行情、加权指数与滚动指标查询。

## 函数

### `release_idle_duckdb`

```python
def release_idle_duckdb(*, force: bool=False) -> None
```

释放空闲超时（或强制）的共享只读 DuckDB 连接以归还 OS 内存。

定义行：`47`

### `_configure_duckdb`

```python
def _configure_duckdb(con: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyConnection
```

限制 DuckDB 单实例线程数与内存上限，防止高并发扫描打爆主机资源。

定义行：`64`

### `_new_limited_duckdb`

```python
def _new_limited_duckdb() -> duckdb.DuckDBPyConnection
```

创建受线程数与内存上限约束的 DuckDB 内存连接（用于写入/导出）。

定义行：`71`

### `_get_cache_generation`

```python
def _get_cache_generation() -> int
```

读取全局数据缓存代际；查询失败时退回 0。

定义行：`76`

### `_shared_read_duckdb`

```python
def _shared_read_duckdb() -> Generator[duckdb.DuckDBPyConnection]
```

借用进程级受控只读 DuckDB 连接（RLock 串行化，空闲超时或异常后安全重建）。

定义行：`88`

### `default_parquet_dir`

```python
def default_parquet_dir() -> Path
```

返回默认的 Parquet 历史行情分区目录（动态跟随 `DB_PATH_MAP['mkt']`）。

定义行：`130`

### `_resolve_dir`

```python
def _resolve_dir(parquet_dir: str | Path | None) -> Path
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`137`

### `_sql_quote_path`

```python
def _sql_quote_path(p: Path) -> str
```

返回可嵌入 DuckDB SQL 单引号字面量的路径文本（POSIX 分隔符，`'` 转义为 `''`）。

定义行：`141`

### `_parquet_glob`

```python
def _parquet_glob(root: Path) -> str
```

返回已转义、可直接放入 DuckDB SQL 字符串字面量的分区 glob 路径。

定义行：`146`

### `has_parquet_history`

```python
def has_parquet_history(parquet_dir: str | Path | None=None) -> bool
```

检查目标目录下是否已存在至少一个 Parquet 分区文件。

定义行：`151`

### `_dir_size_bytes`

```python
def _dir_size_bytes(root: Path) -> int
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`159`

### `_export_via_sqlite_cursor`

```python
def _export_via_sqlite_cursor(mkt_db_path: Path, con: duckdb.DuckDBPyConnection) -> int
```

离线安全回退：通过 Python sqlite3 分批读取并写入 DuckDB 内存/临时表。

定义行：`171`

### `_export_via_duckdb_sqlite`

```python
def _export_via_duckdb_sqlite(mkt_db_path: Path, con: duckdb.DuckDBPyConnection, tmp_dir: Path) -> tuple[int, int] | None
```

优先使用 DuckDB 原生 sqlite 扩展直读并流式写出 Parquet 分区（426 万行秒级）。

定义行：`217`

### `export_sqlite_history_to_parquet`

```python
def export_sqlite_history_to_parquet(mkt_db_path: str | Path | None=None, parquet_dir: str | Path | None=None) -> dict[str, Any]
```

将 SQLite `price_history` 全量无损导出为按月分区、ZSTD 压缩的 Parquet 目录。

定义行：`270`

### `append_history_rows`

```python
def append_history_rows(rows: Sequence[dict[str, Any]], parquet_dir: str | Path | None=None) -> int
```

将增量 `price_history` 行按月度分区去重合并（保留最新 `fetched_at`）后原子写回。

定义行：`349`

### `query_item_history`

```python
def query_item_history(type_id: int, region_id: int=10000002, days: int | None=None, *, parquet_dir: str | Path | None=None) -> list[dict[str, Any]]
```

查询单物品历史行情（字段与 `services.market.price_history.get_cached_history` 等价）。

定义行：`473`

### `query_daily_weighted_index`

```python
def query_daily_weighted_index(type_ids: Sequence[int], region_id: int=10000002, *, start_date: str | None=None, end_date: str | None=None, ma_window: int=7, parquet_dir: str | Path | None=None) -> list[dict[str, Any]]
```

使用 DuckDB 窗口函数计算日度成交额加权指数与移动均线。

定义行：`516`

### `_build_rolling_sql`

```python
def _build_rolling_sql(glob_path: str, ph: str, window: int, where_extra: str='') -> str
```

构造滚动指标 DuckDB 窗口查询 SQL。

定义行：`583`

### `_list_year_month_dirs`

```python
def _list_year_month_dirs(root: Path) -> list[Path]
```

返回目录下按字典序排列的 year_month=* 分区子目录。

定义行：`603`

### `query_rolling_item_metrics`

```python
def query_rolling_item_metrics(type_ids: Sequence[int], region_id: int=10000002, *, days: int=30, parquet_dir: str | Path | None=None) -> dict[int, dict[str, Any]]
```

使用 DuckDB 窗口函数批量计算各物品最新价、7d/30d 均价、日均成交额与 7d 涨跌幅。

定义行：`610`

### `query_latest_history_date`

```python
def query_latest_history_date(region_id: int | None=None, *, parquet_dir: str | Path | None=None) -> str | None
```

查询 Parquet 历史行情中的最新日期（优先仅扫最新 year_month 分区，带 30s TTL 与缓存代际失效）。

定义行：`664`
