# core.sql_utils

> 源文件 `core/sql_utils.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

SQL 查询分块与占位符公共工具，防止 SQLite IN 参数超限。

## 函数

### `chunked`

```python
def chunked(items: Iterable[T], size: int=SQLITE_IN_CHUNK) -> Iterator[list[T]]
```

将可迭代对象按指定大小分块产出列表。

定义行：`10`

### `in_placeholders`

```python
def in_placeholders(n: int) -> str
```

生成 n 个逗号分隔的 SQLite 参数占位符 '?'。

定义行：`24`
