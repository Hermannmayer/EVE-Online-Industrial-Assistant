# services.infra.db_maintenance

> 源文件 `services/infra/db_maintenance.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

本地数据库自动维护、存储诊断与一键瘦身服务（不阻塞冷启动）。

职责（严格不改动 ``user.db`` 业务数据）：
1. ``market.db`` 滚动裁剪：清理超过 ``DEFAULT_KEEP_DAYS``（35 天）的 ``price_history``
   与超过 ``SNAPSHOT_KEEP_DAYS``（30 天）的 ``market_volume_snapshots`` 记录，
   并清理同 ``region_id`` 下旧 ``fetch_time`` 的 ``market_prices`` 快照。
2. 空间回收：执行 ``PRAGMA wal_checkpoint(TRUNCATE)`` 与 ``PRAGMA optimize``；当死页占比
   达到阈值（>= 20% 且 >= 8 MB）或显式指定 ``force_vacuum`` 时 ``VACUUM`` 收缩磁盘体积。
3. 冗余清理：按 ADR-003 清理 ``database/backups/market*.db``、0 字节 ``bp.db``/``ref.db``、
   归档遗留 ``items.db``、清理 ``reference.db`` 中未使用的 ``blueprint_*`` 表。
4. 存储诊断与按需瘦身：统计四库体积、``market.db`` 前 8 大表行数、Parquet 目录体积及
   ``data/`` 下可安全清理的 SDE 原始离线包，并支持一键裁剪与白名单清理。
5. 24 小时节流：通过 ``database/.last_maintenance_ts`` 控制每天最多自动跑一次。

## 函数

### `_default_db_dir`

```python
def _default_db_dir() -> Path
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`78`

### `_default_data_dir`

```python
def _default_data_dir() -> Path
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`84`

### `_bytes_to_mb`

```python
def _bytes_to_mb(size_bytes: int) -> float
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`90`

### `_table_exists`

```python
def _table_exists(conn: sqlite3.Connection, name: str) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`94`

### `_prune_old_market_prices`

```python
def _prune_old_market_prices(conn: sqlite3.Connection) -> int
```

清理 ``market_prices`` 中每个 ``region_id`` 下早于最新 ``fetch_time`` 的旧快照。

定义行：`102`

### `prune_market_history`

```python
def prune_market_history(market_db_path: Path, *, keep_days: int=DEFAULT_KEEP_DAYS, snapshot_keep_days: int=SNAPSHOT_KEEP_DAYS, prune_history: bool=True, prune_snapshots: bool=True, prune_old_prices: bool=True, vacuum: bool=True, force_vacuum: bool=False, vacuum_min_free_bytes: int=_VACUUM_MIN_FREE_BYTES) -> dict[str, Any]
```

对 ``market.db`` 执行滚动日期裁剪、旧价格快照清理、WAL 截断与按需/强制 ``VACUUM``。

定义行：`123`

### `_reference_db_is_ready`

```python
def _reference_db_is_ready(db_dir: Path) -> bool
```

判断 ``reference.db`` 是否已建库且体积超过 1MB（允许安全清理 SDE 原始包）。

定义行：`213`

### `_dir_size_and_count`

```python
def _dir_size_and_count(path: Path) -> tuple[int, int]
```

统计目录下所有普通文件的总字节数与文件数。

定义行：`224`

### `_market_top_tables`

```python
def _market_top_tables(market_db_path: Path, limit: int=8) -> list[dict[str, Any]]
```

返回 ``market.db`` 行数最多的前 ``limit`` 张用户表。

定义行：`240`

### `get_storage_stats`

```python
def get_storage_stats(db_dir: Path | None=None, data_root: Path | None=None) -> dict[str, Any]
```

汇总四库体积、``market.db`` 前 8 大表行数、Parquet 体积与可清理 SDE 原始包列表。

定义行：`264`

### `_safe_clean_sde_files`

```python
def _safe_clean_sde_files(names: list[str] | tuple[str, ...] | set[str], *, db_dir: Path, data_root: Path) -> tuple[list[str], list[dict[str, str]], int]
```

按严格白名单删除 ``data/`` 下 SDE 原始离线包，防止路径穿越。

定义行：`337`

### `cleanup_storage`

```python
def cleanup_storage(prune_history: bool=True, prune_snapshots: bool=True, prune_old_prices: bool=True, vacuum: bool=True, clean_sde_files: list[str] | None=None, *, db_dir: Path | None=None, data_root: Path | None=None) -> dict[str, Any]
```

执行数据库热冷裁剪、可选 ``VACUUM`` 与白名单 SDE 原始包清理。

定义行：`380`

### `_cleanup_legacy_files`

```python
def _cleanup_legacy_files(db_dir: Path) -> dict[str, int]
```

清理 ADR-003 冗余市场备份、0 字节占位库、污染测试库与 reference.db 废弃表。

定义行：`465`

### `run_daily_maintenance`

```python
def run_daily_maintenance(db_dir: Path | None=None, *, keep_days: int=DEFAULT_KEEP_DAYS, vacuum_min_free_bytes: int=_VACUUM_MIN_FREE_BYTES) -> dict[str, Any]
```

立即执行一次本地数据库自动维护（不检查 24h 节流）。

定义行：`543`

### `maybe_run_daily_maintenance`

```python
def maybe_run_daily_maintenance(db_dir: Path | None=None, *, interval_seconds: int=MAINTENANCE_INTERVAL_SECONDS, keep_days: int=DEFAULT_KEEP_DAYS, force: bool=False) -> dict[str, Any]
```

按 24 小时节流执行自动维护；未到期时直接跳过（耗时 <1 ms）。

定义行：`584`
