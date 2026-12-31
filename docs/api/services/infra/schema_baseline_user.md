# services.infra.schema_baseline_user

> 源文件 `services/infra/schema_baseline_user.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

user.db v29 单一洁净基线 DDL：供新安装、E2E 合成库与测试库共用，避免重放历史增量迁移。

## 函数

### `init_fresh_user_db`

```python
def init_fresh_user_db(db_path: str | Path) -> None
```

使用单一权威基线 DDL 初始化全新 user.db 并写入 PRAGMA user_version。

定义行：`301`
