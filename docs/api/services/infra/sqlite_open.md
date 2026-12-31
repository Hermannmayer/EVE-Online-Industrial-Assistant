# services.infra.sqlite_open

> 源文件 `services/infra/sqlite_open.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

轻量 SQLite 连接、表存在性检查与幂等补列叶模块（零业务层依赖，供迁移与仓储共享）。

## 函数

### `open_sqlite`

```python
def open_sqlite(db_path: str, *, timeout: float=30.0) -> sqlite3.Connection
```

打开带 busy_timeout=30000 的 SQLite 连接。

定义行：`20`

### `with_conn`

```python
def with_conn(db_path: str, conn: sqlite3.Connection | None) -> Iterator[tuple[sqlite3.Connection, bool]]
```

复用传入连接或打开新连接；仅在自建连接时负责关闭。

定义行：`28`

### `table_exists`

```python
def table_exists(conn: sqlite3.Connection, table: str) -> bool
```

检查连接中是否存在指定表。

定义行：`39`

### `exec_statements`

```python
def exec_statements(conn: sqlite3.Connection, sql: str) -> None
```

在当前事务内逐条执行分号分隔的 SQL 语句（避免 executescript 隐式提交）。

定义行：`48`

### `add_columns`

```python
def add_columns(db_path: str, table: str, columns: list[tuple[str, str]], conn: sqlite3.Connection | None=None) -> int
```

批量 ADD COLUMN，忽略已存在的列；返回实际新增列数。

定义行：`56`
