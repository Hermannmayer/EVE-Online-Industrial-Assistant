# services.infra.schema_migrations_market_sources

> 源文件 `services/infra/schema_migrations_market_sources.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

user.db v31→v32 迁移：统一多空间市场源注册表 market_sources。

## 函数

### `_migrate_user_v31_to_v32`

```python
def _migrate_user_v31_to_v32(db_path: str, conn: sqlite3.Connection | None=None) -> str
```

v31→v32: 新增统一多空间市场源注册表 market_sources。

定义行：`33`
