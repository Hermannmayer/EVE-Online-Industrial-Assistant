# services.infra.schema_migrations

> 源文件 `services/infra/schema_migrations.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

集中式数据库 Schema 版本管理 — PRAGMA user_version

用法: ensure_all_schemas() 在 Main.py 启动时调用。
所有 schema 变更必须在此注册迁移函数，不得在业务代码中写 ALTER TABLE。

版本号: 整数，从 1 开始。PRAGMA user_version = 0 视为"未知旧库"。

自动备份: 每次检测到需要迁移的库，先 VACUUM INTO 一份快照到
<库目录>/backups/ 下（保留最近 BACKUP_KEEP 份），迁移失败/回滚后可手动恢复。

## 函数

### `_with_conn`

```python
def _with_conn(db_path: str, conn: sqlite3.Connection | None)
```

复用传入连接或打开新连接；仅在自建连接时负责关闭。

定义行：`50`

### `_make_add_columns_migration`

```python
def _make_add_columns_migration(table: str, columns: list[tuple[str, str]], label: str, *, post_sql: tuple[str, ...]=()) -> Callable[..., str]
```

构建幂等加列迁移函数（表不存在时跳过，可选附带建索引等后续 SQL）。

定义行：`61`

### `_make_ddl_migration`

```python
def _make_ddl_migration(statements: tuple[str, ...], label: str) -> Callable[..., str]
```

构建幂等 DDL 迁移函数。

定义行：`84`

### `_migrate_mkt_v2_to_v3`

```python
def _migrate_mkt_v2_to_v3(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v2→v3: market_prices(fetch_time) 索引 — 加速 MAX(fetch_time) 与按时间过滤（主线程查询）

定义行：`105`

### `_migrate_mkt_v3_to_v4`

```python
def _migrate_mkt_v3_to_v4(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v3→v4: 为 market_volume_snapshots 收集统计信息（挂单变化聚合查询的规划器输入）。

定义行：`116`

### `_migrate_mkt_v4_to_v5`

```python
def _migrate_mkt_v4_to_v5(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v4→v5: 新增 market_prices(region_id, type_id) 复合索引以加速按星域过滤的价格查询。

定义行：`139`

### `_migrate_mkt_v5_to_v6`

```python
def _migrate_mkt_v5_to_v6(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v5→v6: 收口 market_index_daily 物化表及索引、price_history(region_id, date) 索引与 ai_brief_cache。

定义行：`174`

### `_migrate_user_v4_to_v5`

```python
def _migrate_user_v4_to_v5(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v4→v5: hangars/production_plans 加 solar_system_id，并补 v2→v3 遗漏的 facility_cost_mult。

定义行：`234`

### `_migrate_user_v5_to_v6`

```python
def _migrate_user_v5_to_v6(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v5→v6: hangars 加设施类型/设施税/改件 JSON 列（机库级工业配置）

定义行：`264`

### `_migrate_user_v6_to_v7`

```python
def _migrate_user_v6_to_v7(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v6→v7: plan_blueprint_bindings 多蓝图绑定表（一条计划绑定多张库存蓝图）

定义行：`289`

### `_migrate_user_v7_to_v8`

```python
def _migrate_user_v7_to_v8(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v7→v8: 回填 production_plans 空星系快照（从材料机库带出）。

定义行：`307`

### `_migrate_user_v8_to_v9`

```python
def _migrate_user_v8_to_v9(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v8→v9: 对缺失 v2 扩展列的 production_plans 重新补列。

定义行：`340`

### `_migrate_user_v9_to_v10`

```python
def _migrate_user_v9_to_v10(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v9→v10: production_plans 新增 deducted_materials 列（启动扣减快照，撤销精确返还）。

定义行：`362`

### `_migrate_user_v15_to_v16`

```python
def _migrate_user_v15_to_v16(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v15→v16: user_blueprints 原图权威化（runs<0 → is_bpo=1, runs=0）。

定义行：`383`

### `_migrate_user_v14_to_v15`

```python
def _migrate_user_v14_to_v15(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v14→v15: production_plans 新增 material_cost_snapshot 列（启动时成本快照）。

定义行：`411`

### `_migrate_user_v13_to_v14`

```python
def _migrate_user_v13_to_v14(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v13→v14: 修复「user_version 已是 13、但科研作业列不存在」的历史库。

定义行：`440`

### `_migrate_user_v12_to_v13`

```python
def _migrate_user_v12_to_v13(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v12→v13: production_plans 增科研作业列（拷贝/发明/ME-TE 研究并入计划）。

定义行：`479`

### `_migrate_user_v11_to_v12`

```python
def _migrate_user_v11_to_v12(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v11→v12: production_plans 增引用式子项需求列（共享合并 / 母项联动重算）。

定义行：`514`

### `_migrate_user_v10_to_v11`

```python
def _migrate_user_v10_to_v11(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v10→v11: price_snapshots 表从 UI 层收口到集中迁移。

定义行：`542`

### `_exec_statements`

```python
def _exec_statements(conn: sqlite3.Connection, sql: str) -> None
```

在当前事务内逐条执行分号分隔的 SQL 语句（避免 executescript 隐式提交）。

定义行：`636`

### `_migrate_user_v16_to_v17`

```python
def _migrate_user_v16_to_v17(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v16→v17: 新增 asset_snapshots（每日资产快照）与 open_orders（挂单）两张表。

定义行：`644`

### `_migrate_user_v17_to_v18`

```python
def _migrate_user_v17_to_v18(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v17→v18: asset_snapshots 新增 line_value 列 + 新增 order_events 台账表。

定义行：`667`

### `_migrate_user_v18_to_v19`

```python
def _migrate_user_v18_to_v19(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v18→v19: 新增 esi_tokens 表（按角色绑定 ESI 刷新令牌）。

定义行：`689`

### `_migrate_user_v19_to_v20`

```python
def _migrate_user_v19_to_v20(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v19→v20: open_orders 加归属列 ``char_id`` / ``is_corp``。

定义行：`707`

### `_migrate_user_v20_to_v21`

```python
def _migrate_user_v20_to_v21(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v20→v21: 回填制造计划的 ``product_name``（按 ``product_type_id`` 取 SDE 权威名）。

定义行：`735`

### `_migrate_user_v21_to_v22`

```python
def _migrate_user_v21_to_v22(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v21→v22: watchlist_items 新增 ``added_price`` 列（加入关注时的 Jita 卖价）。

定义行：`793`

### `_migrate_user_v22_to_v23`

```python
def _migrate_user_v22_to_v23(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v22→v23: production_plans 新增 ``bp_attempt_short``（发明强制完成的尝试流程缺口）。

定义行：`815`

### `_migrate_user_v23_to_v24`

```python
def _migrate_user_v23_to_v24(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v23→v24: production_plans 新增 ``subitem_cost_snapshot``（子项自制成本固化）。

定义行：`836`

### `_migrate_user_v24_to_v25`

```python
def _migrate_user_v24_to_v25(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v24→v25: 删除重复索引 idx_prod_plans_bp，收口 watchlist / inventory / AI 表结构。

定义行：`929`

### `_migrate_bp_v2_to_v3`

```python
def _migrate_bp_v2_to_v3(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v2→v3: 蓝图表查找索引（实测逐件研究成本 3.92ms → 0.10ms）

定义行：`983`

### `_migrate_bp_v1_to_v2`

```python
def _migrate_bp_v1_to_v2(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v1→v2: blueprint_materials 新增 wastefactor 列

定义行：`1002`

### `_migrate_user_v25_to_v26`

```python
def _migrate_user_v25_to_v26(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v25→v26: 新增 kv_settings 键值配置表。

定义行：`1022`

### `_table_exists`

```python
def _table_exists(conn: sqlite3.Connection, table: str) -> bool
```

检查连接中是否存在指定表

定义行：`1093`

### `_ensure_perf_indexes`

```python
def _ensure_perf_indexes(db_alias: str, conn: sqlite3.Connection) -> None
```

幂等创建复合性能索引；只读库或表/列缺失时安全跳过。

定义行：`1133`

### `_add_columns`

```python
def _add_columns(db_path: str, table: str, columns: list[tuple[str, str]], conn: sqlite3.Connection | None=None) -> int
```

批量 ADD COLUMN，忽略已存在的列。返回实际新增的列数。

定义行：`1154`

### `_open`

```python
def _open(db_path: str) -> sqlite3.Connection
```

打开连接（带 busy_timeout=30000，容忍启动期短暂写锁/被强杀后的句柄未释放）

定义行：`1193`

### `_get_version`

```python
def _get_version(db_path: str) -> int
```

读取 PRAGMA user_version

定义行：`1200`

### `_set_version`

```python
def _set_version(db_path: str, version: int)
```

写入 PRAGMA user_version

定义行：`1210`

### `_backup_db`

```python
def _backup_db(db_path: str) -> str | None
```

迁移前对库做一致快照（VACUUM INTO），返回备份文件路径；失败返回 None。

定义行：`1220`

### `_cleanup_old_backups`

```python
def _cleanup_old_backups(backup_dir: str, pattern: str, keep: int=BACKUP_KEEP) -> None
```

保留最近 keep 份备份，删除更早的。删除失败仅告警，不阻断。

定义行：`1248`

### `_rebuild_table`

```python
def _rebuild_table(db_path: str, table: str, create_sql: str, copy_columns: list[str]) -> None
```

大变动迁移：重建表结构并保留数据（改列类型/拆表/合并/重命名列）。

定义行：`1265`

### `_restore_from_backup`

```python
def _restore_from_backup(db_path: str, backup_path: str) -> bool
```

从迁移前备份恢复目标库（用于迁移失败回滚）。

定义行：`1302`

### `_read_disk_version_safe`

```python
def _read_disk_version_safe(db_path: str) -> int | None
```

安全读取磁盘上的真实 PRAGMA user_version，读取失败返回 None。

定义行：`1330`

### `ensure_schema`

```python
def ensure_schema(db_alias: str) -> dict
```

检查并迁移单个库的 schema。

定义行：`1340`

### `ensure_all_schemas`

```python
def ensure_all_schemas() -> dict[str, dict]
```

遍历所有 4 个库，执行必要的 schema 迁移。

定义行：`1442`

### `get_db_version`

```python
def get_db_version(db_alias: str) -> int | None
```

读取当前库的磁盘版本号（诊断用）

定义行：`1455`

### `get_expected_version`

```python
def get_expected_version(db_alias: str) -> int | None
```

返回代码中定义的预期版本号（诊断用）

定义行：`1468`
