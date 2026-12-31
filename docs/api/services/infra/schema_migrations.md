# services.infra.schema_migrations

> 源文件 `services/infra/schema_migrations.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

集中式数据库 Schema 版本管理 — PRAGMA user_version

架构：洁净基线 DDL（schema_baseline_user.py）+ 历史增量迁移链（v1–v25 归档只读）。
用法: ensure_all_schemas() 在 Main.py 启动时调用。
所有 schema 变更必须在此注册迁移函数，不得在业务代码中写 ALTER TABLE。

版本号: 整数，从 1 开始。PRAGMA user_version = 0 视为"未知旧库"（空库直接套用基线 DDL）。

自动备份: 每次检测到需要迁移的库，先 VACUUM INTO 一份快照到
<库目录>/backups/ 下（保留最近 BACKUP_KEEP 份），迁移失败/回滚后可手动恢复。

## 函数

### `_make_add_columns_migration`

```python
def _make_add_columns_migration(table: str, columns: list[tuple[str, str]], label: str, *, post_sql: tuple[str, ...]=()) -> Callable[..., str]
```

构建幂等加列迁移函数（表不存在时跳过，可选附带建索引等后续 SQL）。

定义行：`122`

### `_make_ddl_migration`

```python
def _make_ddl_migration(statements: tuple[str, ...], label: str) -> Callable[..., str]
```

构建幂等 DDL 迁移函数。

定义行：`145`

### `_ensure_perf_indexes`

```python
def _ensure_perf_indexes(db_alias: str, conn: sqlite3.Connection) -> None
```

幂等创建复合性能索引；只读库或表/列缺失时安全跳过。

定义行：`270`

### `_get_version`

```python
def _get_version(db_path: str) -> int
```

读取 PRAGMA user_version

定义行：`291`

### `_set_version`

```python
def _set_version(db_path: str, version: int)
```

写入 PRAGMA user_version

定义行：`301`

### `_backup_db`

```python
def _backup_db(db_path: str) -> str | None
```

迁移前对库做一致快照（VACUUM INTO），返回备份文件路径；失败返回 None。

定义行：`311`

### `_cleanup_old_backups`

```python
def _cleanup_old_backups(backup_dir: str, pattern: str, keep: int=BACKUP_KEEP) -> None
```

保留最近 keep 份备份，删除更早的。删除失败仅告警，不阻断。

定义行：`339`

### `_rebuild_table`

```python
def _rebuild_table(db_path: str, table: str, create_sql: str, copy_columns: list[str]) -> None
```

大变动迁移：重建表结构并保留数据（改列类型/拆表/合并/重命名列）。

定义行：`356`

### `_restore_from_backup`

```python
def _restore_from_backup(db_path: str, backup_path: str) -> bool
```

从迁移前备份恢复目标库（用于迁移失败回滚）。

定义行：`393`

### `_read_disk_version_safe`

```python
def _read_disk_version_safe(db_path: str) -> int | None
```

安全读取磁盘上的真实 PRAGMA user_version，读取失败返回 None。

定义行：`420`

### `ensure_schema`

```python
def ensure_schema(db_alias: str) -> dict
```

检查并迁移单个库的 schema。

定义行：`430`

### `ensure_all_schemas`

```python
def ensure_all_schemas() -> dict[str, dict]
```

遍历所有 4 个库，执行必要的 schema 迁移。

定义行：`554`

### `get_db_version`

```python
def get_db_version(db_alias: str) -> int | None
```

读取当前库的磁盘版本号（诊断用）

定义行：`577`

### `get_expected_version`

```python
def get_expected_version(db_alias: str) -> int | None
```

返回代码中定义的预期版本号（诊断用）

定义行：`590`
