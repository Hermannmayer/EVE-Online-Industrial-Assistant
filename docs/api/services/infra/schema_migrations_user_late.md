# services.infra.schema_migrations_user_late

> 源文件 `services/infra/schema_migrations_user_late.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

user 库后期 schema 迁移函数（v15→v26）与相关表结构 DDL 常量。

## 函数

### `_migrate_user_v15_to_v16`

```python
def _migrate_user_v15_to_v16(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v15→v16: user_blueprints 原图权威化（runs<0 → is_bpo=1, runs=0）。

定义行：`141`

### `_migrate_user_v16_to_v17`

```python
def _migrate_user_v16_to_v17(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v16→v17: 新增 asset_snapshots（每日资产快照）与 open_orders（挂单）两张表。

定义行：`171`

### `_migrate_user_v17_to_v18`

```python
def _migrate_user_v17_to_v18(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v17→v18: asset_snapshots 新增 line_value 列 + 新增 order_events 台账表。

定义行：`196`

### `_migrate_user_v18_to_v19`

```python
def _migrate_user_v18_to_v19(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v18→v19: 新增 esi_tokens 表（按角色绑定 ESI 刷新令牌）。

定义行：`220`

### `_migrate_user_v19_to_v20`

```python
def _migrate_user_v19_to_v20(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v19→v20: open_orders 加归属列 ``char_id`` / ``is_corp``。

定义行：`240`

### `_migrate_user_v20_to_v21`

```python
def _migrate_user_v20_to_v21(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v20→v21: 回填制造计划的 ``product_name``（按 ``product_type_id`` 取 SDE 权威名）。

定义行：`270`

### `_migrate_user_v21_to_v22`

```python
def _migrate_user_v21_to_v22(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v21→v22: watchlist_items 新增 ``added_price`` 列（加入关注时的 Jita 卖价）。

定义行：`330`

### `_migrate_user_v22_to_v23`

```python
def _migrate_user_v22_to_v23(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v22→v23: production_plans 新增 ``bp_attempt_short``（发明强制完成的尝试流程缺口）。

定义行：`354`

### `_migrate_user_v23_to_v24`

```python
def _migrate_user_v23_to_v24(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v23→v24: production_plans 新增 ``subitem_cost_snapshot``（子项自制成本固化）。

定义行：`377`

### `_migrate_user_v24_to_v25`

```python
def _migrate_user_v24_to_v25(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v24→v25: 删除重复索引 idx_prod_plans_bp，收口 watchlist / inventory / AI 表结构。

定义行：`402`

### `_migrate_user_v25_to_v26`

```python
def _migrate_user_v25_to_v26(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v25→v26: 新增 kv_settings 键值配置表。

定义行：`458`

### `_migrate_user_v26_to_v27`

```python
def _migrate_user_v26_to_v27(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v26→v27: 为 watchlist_items 增加 buy_trigger_mode 列（默认 'sell'，支持卖一/买一触发切换）。

定义行：`482`

### `_migrate_user_v27_to_v28`

```python
def _migrate_user_v27_to_v28(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v27→v28: user_blueprints 补 esi_item_id/esi_source 列，新建 esi_industry_jobs 与 plan_esi_job_bindings 表。

定义行：`537`

### `_migrate_user_v28_to_v29`

```python
def _migrate_user_v28_to_v29(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v28→v29: open_orders 补 unit_cost/escrow 列，order_events 补 type_id/char_id/unit_cost/source/realized_profit 列。

定义行：`565`

### `_migrate_user_v29_to_v30`

```python
def _migrate_user_v29_to_v30(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v29→v30: 新增追加式幂等账本表 inventory_ledger 及查询索引。

定义行：`621`

### `_migrate_user_v30_to_v31`

```python
def _migrate_user_v30_to_v31(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v30→v31: 为存量 inventory_items 幂等补写期初账本流水并建立重放复合索引。

定义行：`639`
