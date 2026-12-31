# services.infra.schema_migrations_mkt_bp

> 源文件 `services/infra/schema_migrations_mkt_bp.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

mkt 与 bp 库的 schema 迁移函数与相关表结构 DDL 常量。

## 函数

### `_migrate_mkt_v1_to_v2`

```python
def _migrate_mkt_v1_to_v2(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v1→v2: market_prices 新增 adjusted_price 列。

定义行：`24`

### `_migrate_mkt_v2_to_v3`

```python
def _migrate_mkt_v2_to_v3(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v2→v3: market_prices(fetch_time) 索引 — 加速 MAX(fetch_time) 与按时间过滤（主线程查询）

定义行：`37`

### `_migrate_mkt_v3_to_v4`

```python
def _migrate_mkt_v3_to_v4(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v3→v4: 为 market_volume_snapshots 收集统计信息（挂单变化聚合查询的规划器输入）。

定义行：`50`

### `_migrate_mkt_v4_to_v5`

```python
def _migrate_mkt_v4_to_v5(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v4→v5: 新增 market_prices(region_id, type_id) 复合索引以加速按星域过滤的价格查询。

定义行：`75`

### `_migrate_mkt_v5_to_v6`

```python
def _migrate_mkt_v5_to_v6(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v5→v6: 收口 market_index_daily 物化表及索引、price_history(region_id, date) 索引与 ai_brief_cache。

定义行：`93`

### `_migrate_mkt_v6_to_v7`

```python
def _migrate_mkt_v6_to_v7(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v6→v7: 新增统一多空间市场源聚合摘要表 source_market_prices。

定义行：`127`

### `_migrate_bp_v1_to_v2`

```python
def _migrate_bp_v1_to_v2(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v1→v2: blueprint_materials 新增 wastefactor 列

定义行：`143`

### `_migrate_bp_v2_to_v3`

```python
def _migrate_bp_v2_to_v3(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v2→v3: 蓝图表查找索引（实测逐件研究成本 3.92ms → 0.10ms）

定义行：`165`
