# services.importers.getindustry

> 源文件 `services/importers/getindustry.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

从 ESI 拉取工业系统成本指数和设施数据写入 reference.db 和 user.db
用法: python -m services.importers.getindustry

## 函数

### `_ref_db_path`

```python
def _ref_db_path() -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`23`

### `_usr_db_path`

```python
def _usr_db_path() -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`27`

### `_ref_db`

```python
async def _ref_db()
```

reference.db 写库上下文：per-DB 写锁 + 连接。

定义行：`35`

### `create_tables`

```python
async def create_tables()
```

创建 reference.db 和 user.db 中的表

定义行：`85`

### `_facility_row`

```python
def _facility_row(fac: dict, now: str) -> tuple
```

一条 `/industry/facilities/` 响应 → industry_facilities 行（02-09）。

定义行：`113`

### `run_industry_update`

```python
async def run_industry_update(progress_cb=None)
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`130`

### `industry_data_is_fresh`

```python
def industry_data_is_fresh(db_path: str, max_age_days: int=1) -> bool
```

判断工业数据（成本指数/设施）是否就绪且新鲜。

定义行：`187`
