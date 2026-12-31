# services.importers.everef_contracts

> 源文件 `services/importers/everef_contracts.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

EVE Ref 公开合同快照批量导入器（market.db 可重建缓存）。

## 函数

### `_to_int`

```python
def _to_int(val: Any, default: int=0) -> int
```

安全将 CSV 字符串转换为整数，空值或非法值返回 default。

定义行：`91`

### `_to_opt_int`

```python
def _to_opt_int(val: Any) -> int | None
```

安全将 CSV 字符串转换为可选整数，空值或非法值返回 None。

定义行：`107`

### `_to_float`

```python
def _to_float(val: Any, default: float=0.0) -> float
```

安全将 CSV 字符串转换为浮点数，空值或非法值返回 default。

定义行：`123`

### `_to_bool`

```python
def _to_bool(val: Any, default: bool=False) -> bool
```

安全将 CSV 字符串转换为布尔值，支持 true/false/1/0。

定义行：`136`

### `_ensure_tables`

```python
def _ensure_tables(conn: sqlite3.Connection) -> None
```

确保 market.db 中合同、物品、出价及快照元数据表结构就绪。

定义行：`152`

### `_head_remote_headers`

```python
def _head_remote_headers(url: str, *, timeout: float=15.0) -> tuple[str, str]
```

发送 HEAD 请求获取远程 Last-Modified 与 ETag。

定义行：`178`

### `_download_archive_to_temp`

```python
def _download_archive_to_temp(url: str, *, timeout: float=60.0, max_bytes: int=_MAX_ARCHIVE_BYTES) -> tuple[str, str, str]
```

流式下载 tar.bz2 归档至临时文件并限制大小，返回 (临时文件路径, Last-Modified, ETag)。

定义行：`189`

### `_find_member`

```python
def _find_member(tar: tarfile.TarFile, filename: str) -> tarfile.TarInfo | None
```

按文件名后缀定位 tar 包中的成员。

定义行：`228`

### `_parse_contracts_csv`

```python
def _parse_contracts_csv(tar: tarfile.TarFile, target_regions: set[int] | None, scrape_end: str) -> tuple[list[tuple[Any, ...]], set[int]]
```

解析 contracts.csv 并按星域集合过滤，返回入库行与匹配的 contract_id 集合。

定义行：`240`

### `_parse_items_csv`

```python
def _parse_items_csv(tar: tarfile.TarFile, contract_ids: set[int]) -> list[tuple[Any, ...]]
```

解析 contract_items.csv，仅保留 contract_ids 中存在的合同物品。

定义行：`293`

### `_parse_bids_csv`

```python
def _parse_bids_csv(tar: tarfile.TarFile, contract_ids: set[int]) -> list[tuple[Any, ...]]
```

解析 contract_bids.csv，仅保留 contract_ids 中存在的合同出价。

定义行：`331`

### `_executemany_batched`

```python
def _executemany_batched(conn: sqlite3.Connection, sql: str, rows: list[tuple[Any, ...]]) -> None
```

按固定批次执行 executemany，避免单批过大。

定义行：`363`

### `sync_everef_contracts`

```python
def sync_everef_contracts(region_ids: list[int] | None=None, *, force: bool=False, progress_cb: Callable[[int, int, str], None] | None=None, should_stop: Callable[[], bool] | None=None) -> dict[str, Any]
```

从 EVE Ref 公开合同快照批量导入 market.db。

定义行：`369`
