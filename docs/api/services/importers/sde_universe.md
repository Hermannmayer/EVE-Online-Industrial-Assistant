# services.importers.sde_universe

> 源文件 `services/importers/sde_universe.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

SDE universe/ 星系与星门宇宙缓存解析、路径区域反查及名称映射。

## 函数

### `_universe_cache_has_names`

```python
def _universe_cache_has_names(systems: list) -> bool
```

universe JSON 缓存有效性：至少一个星系带非空名。

定义行：`20`

### `_localized_name`

```python
def _localized_name(data: Mapping) -> str
```

取本地化名称里的 `en`（再退 `zh`/纯字符串）；没有 → 空串。

定义行：`31`

### `_flat_zip_systems`

```python
def _flat_zip_systems(zf: zipfile.ZipFile) -> list[dict]
```

新源（扁平布局）`mapSolarSystems.yaml` → 与旧 universe 解析同形的 systems 列表。

定义行：`44`

### `_flat_zip_regions`

```python
def _flat_zip_regions(zf: zipfile.ZipFile) -> list[dict]
```

新源（扁平布局）`mapRegions.yaml` → regions 列表。

定义行：`88`

### `_flat_zip_stargates`

```python
def _flat_zip_stargates(zf: zipfile.ZipFile) -> list[dict]
```

新源（扁平布局）`mapStargates.yaml` → stargates 列表。

定义行：`110`

### `_flat_name_map`

```python
def _flat_name_map(zf: zipfile.ZipFile) -> dict[int, str]
```

新源：从 mapRegions/mapConstellations/mapSolarSystems 的名称内联字段建 `&#123;id: en名&#125;`。

定义行：`145`

### `_build_name_map`

```python
def _build_name_map(zip_path: str) -> dict[int, str]
```

从 bsd/invNames.yaml 构建 &#123;itemID: itemName&#125; 映射（名称按 itemID 索引）。

定义行：`168`

### `_normalize_system_dir`

```python
def _normalize_system_dir(name: str) -> str
```

星系目录名 ↔ 库内星系名的宽松匹配键（去空格/大小写/标点）。

定义行：`224`

### `_universe_geo_maps`

```python
def _universe_geo_maps(zf: zipfile.ZipFile) -> tuple[dict[tuple[str, str], int], dict[tuple[str, str, str], int]]
```

只读 region.yaml + constellation.yaml，返回「路径目录 → ID」两张映射。

定义行：`233`

### `load_universe_geo_maps`

```python
def load_universe_geo_maps(zip_path: str) -> tuple[dict[tuple[str, str], int], dict[tuple[str, str, str], int]]
```

`_universe_geo_maps` 的路径版（供 `asyncio.to_thread` 在后台线程调用）。

定义行：`262`

### `_universe_path_geo`

```python
def _universe_path_geo(path: str, geo_maps: tuple[dict[tuple[str, str], int], dict[tuple[str, str, str], int]] | None) -> tuple[int | None, int | None]
```

一条 universe 路径 → `(region_id, constellation_id)`（推不出 → None）。

定义行：`269`

### `load_universe_geo`

```python
def load_universe_geo(zip_path: str, name_to_id: Mapping[str, int] | None=None) -> dict[int, tuple[int | None, int | None]]
```

从 SDE zip 的 universe 路径层级解析 `&#123;solar_system_id: (region_id, constellation_id)&#125;`。

定义行：`283`

### `_attach_universe_geo`

```python
def _attach_universe_geo(systems: list[dict], geo: Mapping[int, tuple[int | None, int | None]]) -> int
```

给 systems 附上 `region_id`/`constellation_id`（只填 None，不覆盖已有值）。

定义行：`343`

### `_parse_universe_chunk`

```python
def _parse_universe_chunk(paths: list[str], zip_path: str, name_map: dict[int, str] | None=None, geo_maps: tuple[dict[tuple[str, str], int], dict[tuple[str, str, str], int]] | None=None) -> tuple[list, list, list, list]
```

在线程池/进程池 worker 中解析一批 universe YAML 文件（委托 sde_universe_parser）。

定义行：`367`

### `_parse_universe_chunk_with_names`

```python
def _parse_universe_chunk_with_names(paths: list[str], zip_path: str, geo_maps: tuple[dict[tuple[str, str], int], dict[tuple[str, str, str], int]] | None=None) -> tuple[list, list, list, list]
```

进程池 worker：先加载名称映射（pkl 缓存秒级），再解析一批星系 YAML。

定义行：`377`

### `ensure_universe_cache`

```python
async def ensure_universe_cache(progress_cb: Callable[[int, str], None] | None=None)
```

确保 SDE zip 已缓存，解析 universe/ 下全部星系并返回星系数据

定义行：`391`
