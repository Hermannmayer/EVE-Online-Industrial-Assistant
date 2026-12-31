# services.importers.sde_download

> 源文件 `services/importers/sde_download.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

SDE zip 下载、完整性校验、防 Zip-Bomb 解压与发布源/新鲜度管理。

## 函数

### `sde_source`

```python
def sde_source() -> str
```

当前 SDE 发布源（`EVE_SDE_SOURCE`，非法值回退 legacy 并告警）。

定义行：`18`

### `yaml_files_for`

```python
def yaml_files_for(source: str | None=None) -> set[str]
```

某发布源需要提取到 `data/` 的缓存文件集合（新源少了 agents/researchAgents）。

定义行：`36`

### `_zip_member_name`

```python
def _zip_member_name(zf: zipfile.ZipFile, cache_name: str, source: str) -> str | None
```

缓存文件名 → zip 内成员名（兼容新旧两种布局；找不到 → None）。

定义行：`46`

### `_zip_layout_source`

```python
def _zip_layout_source(zf: zipfile.ZipFile) -> str
```

从 zip 中央目录判断布局来源：根目录有 types.yaml/_sde.yaml → 新扁平包。

定义行：`63`

### `_resolve_sde_zip_url_sync`

```python
def _resolve_sde_zip_url_sync() -> tuple[str, int | None]
```

同步解析当前源应下载的 zip URL（+ 新源的 build 号）。

定义行：`73`

### `_all_cached`

```python
def _all_cached() -> bool
```

YAML 缓存是否完整：完成标记存在 + 标记内文件集合与当前 YAML_FILES 一致 + 每个文件非空。

定义行：`115`

### `validate_zip_member`

```python
def validate_zip_member(info: zipfile.ZipInfo) -> None
```

校验 Zip 成员大小与压缩比，防止 Zip Bomb 与路径穿越。

定义行：`142`

### `extract_zip_member_atomic`

```python
def extract_zip_member_atomic(zf: zipfile.ZipFile, member_name: str, dest_path: str) -> int
```

校验 Zip 成员并流式原子落盘，返回解压字节数。

定义行：`159`

### `_write_yaml_atomic`

```python
def _write_yaml_atomic(fname: str, raw: str) -> None
```

写 <目标>.part 后原子替换 —— 中断只留 .part，目标文件不会是半写状态。

定义行：`183`

### `_read_manifest`

```python
def _read_manifest() -> dict
```

读完成标记；缺失/损坏/版本不符 → 空 dict。

定义行：`203`

### `cached_sde_build`

```python
def cached_sde_build() -> int | None
```

本地缓存对应的 SDE build 号；旧 manifest 没记过 → None（= 未知，视同过期）。

定义行：`215`

### `is_sde_stale`

```python
def is_sde_stale(remote_build: int | None, local_build: int | None) -> bool
```

官方 build 比本地新（或本地未知）⇒ 过期。官方拿不到时不判过期（离线可用）。

定义行：`225`

### `_zip_build_number`

```python
def _zip_build_number(zf: zipfile.ZipFile) -> int | None
```

从 zip 的 `_sde.yaml`（新发布源的 build 元数据）读 build 号；旧包没有 → None。

定义行：`232`

### `_write_manifest`

```python
def _write_manifest(build: int | None=None, source: str | None=None) -> None
```

原子写完成标记（临时文件名唯一，多进程互踩不影响正确性）。

定义行：`244`

### `_backfill_manifest_from_zip`

```python
def _backfill_manifest_from_zip() -> bool
```

升级兼容：老缓存没有标记 → 用 zip 中央目录里的成员大小逐个比对，全对才补写标记。

定义行：`274`

### `_validate_and_finalize`

```python
def _validate_and_finalize() -> None
```

校验 zip 完整性并原子 rename；损坏则删 .part 抛错（下次从头下载）。

定义行：`312`

### `_retry_after_seconds`

```python
def _retry_after_seconds(resp: aiohttp.ClientResponse) -> float
```

429/503 的等待时长：优先服务端 Retry-After（秒），缺失/非法则用默认退避。

定义行：`327`

### `_download_zip`

```python
async def _download_zip(progress_cb: Callable[[int, str], None] | None=None, url: str | None=None) -> str
```

下载 SDE zip 到 .part（断点续传 + 流式写盘）。由 _zip_dl_lock 保证串行。

定义行：`337`

### `_cached_zip_matches_source`

```python
def _cached_zip_matches_source() -> bool
```

本地 sde.zip 的**布局**是否与当前源一致（换源后必须重下，不能拿旧包当新源）。

定义行：`431`

### `_drop_stale_zip`

```python
def _drop_stale_zip() -> None
```

换源时删掉与当前源布局不符的旧 zip/.part（可重下；不删已提取的 YAML）。

定义行：`445`

### `_sync_ensure_zip`

```python
def _sync_ensure_zip(progress_cb: Callable[[int, str], None] | None=None) -> str
```

线程安全的 zip 下载（threading.Lock 串行，跨线程/事件循环安全）。

定义行：`457`

### `ensure_sde_zip`

```python
async def ensure_sde_zip(progress_cb: Callable[[int, str], None] | None=None) -> str
```

确保 data/sde.zip 完整存在（断点续传 + 流式写盘 + 跨线程串行单飞）。

定义行：`473`

### `_sync_ensure_sde_cache`

```python
def _sync_ensure_sde_cache(progress_cb: Callable[[int, str], None] | None=None) -> None
```

线程安全的下载+提取（threading.Lock 串行）。

定义行：`489`

### `_zip_is_usable`

```python
def _zip_is_usable() -> bool
```

本地 sde.zip 能否直接复用：存在且成员校验通过。

定义行：`502`

### `_download_and_extract`

```python
async def _download_and_extract(progress_cb: Callable[[int, str], None] | None=None) -> None
```

下载 SDE zip + 提取所需 YAML（由 _zip_dl_lock 保证串行）。

定义行：`527`

### `_zip_layout_source_quiet`

```python
def _zip_layout_source_quiet() -> str
```

日志用：本地 zip 布局（读不到 → unknown）。

定义行：`591`

### `ensure_sde_cache`

```python
async def ensure_sde_cache(progress_cb: Callable[[int, str], None] | None=None)
```

确保 SDE zip 中所需的 YAML 文件已缓存到本地

定义行：`602`

### `fetch_latest_sde_build`

```python
async def fetch_latest_sde_build(timeout: int=10) -> int | None
```

官方 `latest.jsonl` 的当前 build 号（1 次小请求）。失败/离线 → None。

定义行：`628`

### `warn_if_sde_stale`

```python
async def warn_if_sde_stale() -> dict
```

02-03 A 段：检测本地 SDE build 是否落后官方并告警（不触发重下/重导）。

定义行：`657`

### `get_sde_freshness`

```python
def get_sde_freshness() -> dict
```

最近一次 SDE 新鲜度检查结果（未检查过 → 空 dict）。

定义行：`688`
