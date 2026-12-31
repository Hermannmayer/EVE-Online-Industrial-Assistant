# services.infra.seed_bootstrap

> 源文件 `services/infra/seed_bootstrap.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

静态 SDE 种子库极速恢复模块：优先本地内置包秒解压，缺失时走多镜像在线兜底下载。

## 函数

### `find_local_seed_zip`

```python
def find_local_seed_zip() -> Path | None
```

按优先级定位本地内置或预置的 ``sde-seed.zip``。

定义行：`27`

### `_download_seed_zip`

```python
def _download_seed_zip(dest: Path, progress_cb: Callable[[int, str], None] | None=None) -> bool
```

通过内置 6 条国内加速镜像 + GitHub 直连下载 ``sde-seed.zip``。

定义行：`40`

### `_verify_sqlite_table`

```python
def _verify_sqlite_table(db_path: Path, table: str, min_rows: int) -> bool
```

校验解压后的 SQLite 文件可正常读取且关键表行数达标。

定义行：`81`

### `_sqlite_online_restore`

```python
def _sqlite_online_restore(src: Path, target: Path) -> None
```

当目标库被进程持有句柄导致文件替换报 PermissionError 时，通过 SQLite 在线 backup 覆盖内容。

定义行：`100`

### `_replace_db_atomic`

```python
def _replace_db_atomic(src: Path, target: Path) -> None
```

先暂存文件再以 WAL 守护原子替换目标数据库；若遇 PermissionError 则回退 SQLite 在线 backup。

定义行：`116`

### `_is_ref_db_complete`

```python
def _is_ref_db_complete(ref_path: Path) -> bool
```

校验 reference.db 核心静态表均已就绪（含星门与星域表，防止跑商路由误判 0 跳）。

定义行：`131`

### `try_repair_incomplete_ref_from_local_seed`

```python
def try_repair_incomplete_ref_from_local_seed() -> bool
```

若本地已有 reference.db 但缺少星门/星域等核心表，则仅从本地内置种子包无感自愈（绝不联网）。

定义行：`141`

### `try_restore_seed_dbs`

```python
def try_restore_seed_dbs(progress_cb: Callable[[int, str], None] | None=None) -> tuple[bool, str]
```

尝试从本地内置包或加速镜像恢复 ``reference.db`` 与 ``blueprint.db``。

定义行：`152`
