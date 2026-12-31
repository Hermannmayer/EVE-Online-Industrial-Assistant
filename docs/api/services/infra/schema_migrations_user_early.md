# services.infra.schema_migrations_user_early

> 源文件 `services/infra/schema_migrations_user_early.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

user 库早期 schema 迁移函数（v4→v15）与 production_plans v2 扩展列定义。

## 函数

### `_migrate_user_v4_to_v5`

```python
def _migrate_user_v4_to_v5(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v4→v5: hangars/production_plans 加 solar_system_id，并补 v2→v3 遗漏的 facility_cost_mult。

定义行：`22`

### `_migrate_user_v5_to_v6`

```python
def _migrate_user_v5_to_v6(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v5→v6: hangars 加设施类型/设施税/改件 JSON 列（机库级工业配置）

定义行：`54`

### `_migrate_user_v6_to_v7`

```python
def _migrate_user_v6_to_v7(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v6→v7: plan_blueprint_bindings 多蓝图绑定表（一条计划绑定多张库存蓝图）

定义行：`81`

### `_migrate_user_v7_to_v8`

```python
def _migrate_user_v7_to_v8(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v7→v8: 回填 production_plans 空星系快照（从材料机库带出）。

定义行：`101`

### `_migrate_user_v8_to_v9`

```python
def _migrate_user_v8_to_v9(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v8→v9: 对缺失 v2 扩展列的 production_plans 重新补列。

定义行：`136`

### `_migrate_user_v9_to_v10`

```python
def _migrate_user_v9_to_v10(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v9→v10: production_plans 新增 deducted_materials 列（启动扣减快照，撤销精确返还）。

定义行：`160`

### `_migrate_user_v10_to_v11`

```python
def _migrate_user_v10_to_v11(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v10→v11: price_snapshots 表从 UI 层收口到集中迁移。

定义行：`183`

### `_migrate_user_v11_to_v12`

```python
def _migrate_user_v11_to_v12(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v11→v12: production_plans 增引用式子项需求列（共享合并 / 母项联动重算）。

定义行：`214`

### `_migrate_user_v12_to_v13`

```python
def _migrate_user_v12_to_v13(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v12→v13: production_plans 增科研作业列（拷贝/发明/ME-TE 研究并入计划）。

定义行：`244`

### `_migrate_user_v13_to_v14`

```python
def _migrate_user_v13_to_v14(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v13→v14: 修复「user_version 已是 13、但科研作业列不存在」的历史库。

定义行：`281`

### `_migrate_user_v14_to_v15`

```python
def _migrate_user_v14_to_v15(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v14→v15: production_plans 新增 material_cost_snapshot 列（启动时成本快照）。

定义行：`322`
