# services.importers.geticon

> 源文件 `services/importers/geticon.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

geticon.py — 从 EVE Image Server 批量拉取物品图标

用共享的 SDE 缓存（typeIDs.yaml）预筛出有图标的物品，跳过无图标条目。
按 iconID 去重，相同图标只下载一次后复制到其余 type_id。

图标缓存位置：data/caches/icons/&#123;type_id&#125;.png

## 函数

### `_load_type_ids_with_icons`

```python
def _load_type_ids_with_icons() -> set[int]
```

从 SDE 缓存（typeIDs.yaml）读取有 iconID 的 type_id，避免无效请求

定义行：`29`

### `_get_type_ids_from_db`

```python
def _get_type_ids_from_db() -> list[int]
```

从数据库获取所有可交易物品（兜底方案）

定义行：`52`

### `_load_type_icon_map`

```python
def _load_type_icon_map() -> dict[int, int]
```

从 typeIDs.yaml 构建 &#123;type_id: iconID&#125; 映射，用于 iconID 去重

定义行：`70`

### `_build_icon_groups`

```python
def _build_icon_groups(type_ids: list[int], type_icon_map: dict[int, int]) -> dict[int, list[int]]
```

按 iconID 对 type_id 分组，相同 iconID 的 type 共享同一个图标文件

定义行：`93`

### `download_icon`

```python
async def download_icon(session: aiohttp.ClientSession, type_id: int, semaphore: asyncio.Semaphore, progress: list) -> bool
```

为单个 type_id 下载图标（向后兼容包装，委托给 download_icon_for_group）

定义行：`102`

### `_current_icon_cache_dir`

```python
def _current_icon_cache_dir() -> Path
```

运行期动态获取并确保图标缓存目录存在，兼容 EVE_ASSISTANT_APP_ROOT 切换。

定义行：`112`

### `download_icon_for_group`

```python
async def download_icon_for_group(session: aiohttp.ClientSession, icon_id: int, type_ids: list[int], semaphore: asyncio.Semaphore, progress: list, count: int | None=None) -> bool
```

为同一 iconID 的一组 type_id 下载/复制图标（组内只下载一次）。

定义行：`119`

### `_cached_names`

```python
def _cached_names() -> set[str]
```

缓存目录里现有的文件名（一次 scandir）。

定义行：`210`

### `_pending_groups`

```python
def _pending_groups(icon_groups: dict[int, list[int]], names: set[str]) -> list[tuple[int, list[int], int]]
```

只留还有文件缺失的组，并带上「这组缺几个 type 的文件」。

定义行：`224`

### `download_all`

```python
async def download_all(session: aiohttp.ClientSession, type_ids: list, progress_cb=None)
```

批量下载图标（按 iconID 去重，相同图标只下载一次，**已缓存的整组跳过**）。

定义行：`239`

### `main`

```python
async def main(progress_cb=None, type_ids: list[int] | None=None)
```

批量拉取物品图标；未显式传入 `type_ids` 时优先走国内镜像恢复去重图标包，失败后回退逐组拉取。

定义行：`316`
