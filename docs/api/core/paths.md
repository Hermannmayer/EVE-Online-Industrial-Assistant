# core.paths

> 源文件 `core/paths.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

集中式路径管理 —— 兼容开发环境与冻结打包环境

完整说明见 docs/dev/module-notes.md 的 core/paths.py 一节。

## 函数

### `is_frozen`

```python
def is_frozen() -> bool
```

判断是否运行在冻结打包环境中。

定义行：`11`

### `app_root`

```python
def app_root() -> str
```

返回应用根目录（优先级：环境变量覆盖 > 打包环境 > 开发环境）

定义行：`16`

### `database_dir`

```python
def database_dir() -> str
```

数据库目录

定义行：`35`

### `database_path`

```python
def database_path() -> str
```

旧单库文件路径（迁移后保持兼容）

定义行：`40`

### `reference_db_path`

```python
def reference_db_path() -> str
```

参考数据库路径（item, industry_*, market_tree, item_dogma）

定义行：`45`

### `market_db_path`

```python
def market_db_path() -> str
```

市场价格数据库路径（market_prices, market_volume_snapshots）

定义行：`50`

### `user_db_path`

```python
def user_db_path() -> str
```

用户数据数据库路径（hangars, inventory_items, production_plans, user_skills）

定义行：`55`

### `blueprint_db_path`

```python
def blueprint_db_path() -> str
```

蓝图数据库路径（blueprint_activities, blueprint_materials, blueprint_products, blueprint_skills）

定义行：`60`

### `db_path`

```python
def db_path(alias: str) -> str
```

按库别名动态返回数据库文件路径（响应 EVE_ASSISTANT_APP_ROOT 变化）。

定义行：`76`

### `data_dir`

```python
def data_dir() -> str
```

数据目录（图标缓存、搜索历史等）

定义行：`92`

### `icon_cache_dir`

```python
def icon_cache_dir() -> str
```

图标缓存目录

定义行：`97`

### `progress_file`

```python
def progress_file() -> str
```

更新进度文件路径

定义行：`102`

### `search_history_file`

```python
def search_history_file() -> str
```

搜索历史文件路径

定义行：`107`

### `window_geometry_file`

```python
def window_geometry_file() -> str
```

窗口位置文件路径

定义行：`112`

### `trade_cart_file`

```python
def trade_cart_file() -> str
```

贸易购物车文件路径（跨区域价差排行加入的候选）

定义行：`117`

### `log_dir`

```python
def log_dir() -> Path
```

日志目录（用户主目录 .eve-assistant 下，不随 exe 目录移动）

定义行：`122`

### `crashes_dir`

```python
def crashes_dir() -> Path
```

崩溃转储目录（用户主目录 .eve-assistant 下，不随 exe 目录移动）

定义行：`127`

### `ensure_dirs_exist`

```python
def ensure_dirs_exist()
```

确保所有必要目录存在（打包后首次运行时创建）

定义行：`132`
