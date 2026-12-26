# services.infra.json_store

> 源文件 `services/infra/json_store.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

统一 JSON 文件原子读写与 `user.db.kv_settings` 键值持久化。

## 函数

### `_get_path_lock`

```python
def _get_path_lock(path: str | Path) -> threading.RLock
```

按归一化绝对路径返回可重入锁。

定义行：`30`

### `_resolve_db`

```python
def _resolve_db(db: DatabaseManager | None) -> DatabaseManager
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`41`

### `read_json`

```python
def read_json(path: str | Path, default: Any=None) -> Any
```

读取 JSON 文件；文件不存在、损坏或读取失败时返回 default。

定义行：`49`

### `read_json_strict`

```python
def read_json_strict(path: str | Path) -> tuple[Any, bool]
```

严格读取 JSON 文件。

定义行：`62`

### `write_json`

```python
def write_json(path: str | Path, data: Any, *, indent: int | None=2, fsync: bool=False) -> None
```

通过同目录临时文件与 `os.replace` 原子写入 JSON 文件。

定义行：`78`

### `update_json`

```python
def update_json(path: str | Path, patch: dict[str, Any], *, indent: int | None=2, fsync: bool=False) -> dict[str, Any]
```

在路径锁保护下对 JSON 字典文件执行合并写入并返回合并结果。

定义行：`107`

### `ensure_kv_table`

```python
def ensure_kv_table(db: DatabaseManager | None=None) -> None
```

幂等创建 `user.db.kv_settings` 表。

定义行：`125`

### `get_kv`

```python
def get_kv(key: str, default: Any=None, *, db: DatabaseManager | None=None) -> Any
```

从 `user.db.kv_settings` 读取并反序列化 JSON 值；表或键不存在时返回 default。

定义行：`131`

### `set_kv`

```python
def set_kv(key: str, value: Any, *, db: DatabaseManager | None=None) -> None
```

将 value 序列化为 JSON 并 upsert 写入 `user.db.kv_settings`。

定义行：`147`

### `delete_kv`

```python
def delete_kv(key: str, *, db: DatabaseManager | None=None) -> bool
```

从 `user.db.kv_settings` 删除指定键，返回是否实际删除了记录。

定义行：`161`

### `load_kv_or_migrate_json`

```python
def load_kv_or_migrate_json(key: str, legacy_path: str | Path, default: Any=None, *, db: DatabaseManager | None=None) -> Any
```

优先读取 `kv_settings`；未命中时尝试从旧 JSON 文件迁入（保留旧文件）。

定义行：`171`
