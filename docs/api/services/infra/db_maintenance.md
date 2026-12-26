# services.infra.db_maintenance

> 源文件 `services/infra/db_maintenance.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

本地数据库自动维护服务（每日后台低优先级执行，不阻塞冷启动）。

职责（严格不改动 ``user.db`` 业务数据）：
1. ``market.db`` 滚动裁剪：清理超过 ``HISTORY_KEEP_DAYS``（默认 180 天）的 ``price_history``
   与 ``market_volume_snapshots`` 记录，防止本地行情库无限膨胀。
2. 空间回收：执行 ``PRAGMA wal_checkpoint(TRUNCATE)`` 与 ``PRAGMA optimize``；当死页占比
   达到阈值（>= 20% 且 >= 8 MB）时自动 ``VACUUM`` 收缩磁盘体积。
3. 冗余清理：按 ADR-003 清理 ``database/backups/market*.db``、0 字节 ``bp.db``/``ref.db``、
   归档遗留 ``items.db``、清理 ``reference.db`` 中未使用的 ``blueprint_*`` 表。
4. 24 小时节流：通过 ``database/.last_maintenance_ts`` 控制每天最多跑一次。

## 函数

### `_default_db_dir`

```python
def _default_db_dir() -> Path
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`41`

### `_table_exists`

```python
def _table_exists(conn: sqlite3.Connection, name: str) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`47`

### `prune_market_history`

```python
def prune_market_history(market_db_path: Path, *, keep_days: int=DEFAULT_KEEP_DAYS, vacuum_min_free_bytes: int=_VACUUM_MIN_FREE_BYTES) -> dict[str, Any]
```

对 ``market.db`` 执行滚动日期裁剪、WAL 截断与按需 ``VACUUM``。

定义行：`55`

### `_cleanup_legacy_files`

```python
def _cleanup_legacy_files(db_dir: Path) -> dict[str, int]
```

清理 ADR-003 冗余市场备份、0 字节占位库、污染测试库与 reference.db 废弃表。

定义行：`115`

### `run_daily_maintenance`

```python
def run_daily_maintenance(db_dir: Path | None=None, *, keep_days: int=DEFAULT_KEEP_DAYS, vacuum_min_free_bytes: int=_VACUUM_MIN_FREE_BYTES) -> dict[str, Any]
```

立即执行一次本地数据库自动维护（不检查 24h 节流）。

定义行：`182`

### `maybe_run_daily_maintenance`

```python
def maybe_run_daily_maintenance(db_dir: Path | None=None, *, interval_seconds: int=MAINTENANCE_INTERVAL_SECONDS, keep_days: int=DEFAULT_KEEP_DAYS, force: bool=False) -> dict[str, Any]
```

按 24 小时节流执行自动维护；未到期时直接跳过（耗时 <1 ms）。

定义行：`223`
