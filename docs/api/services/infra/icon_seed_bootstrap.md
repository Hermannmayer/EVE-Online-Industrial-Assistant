# services.infra.icon_seed_bootstrap

> 源文件 `services/infra/icon_seed_bootstrap.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

按 iconID 去重的静态图标种子包（icons-seed.zip）极速恢复与本地路径解析。

设计要点：
- 全量 EVE 物品 21,785 个仅对应约 3,371 张不重复 iconID，按 iconID 去重打包后约 12–16 MB。
- 解压到 ``&#123;icon_cache_dir&#125;/_by_icon_id/&#123;icon_id&#125;.png`` 与 ``&#123;icon_cache_dir&#125;/type_to_icon.json``，
  避免在 Windows NTFS 上创建/删除 2 万+ 零碎小文件。
- 优先使用本地预置 ``icons-seed.zip``，缺失时自动通过内置 6 条国内镜像 + GitHub 直连下载。

## 函数

### `invalidate_icon_map_cache`

```python
def invalidate_icon_map_cache() -> None
```

清空内存中的 type_id -> icon_id 映射缓存。

定义行：`45`

### `load_type_to_icon_map`

```python
def load_type_to_icon_map() -> dict[int, int]
```

读取去重图标映射表 ``type_to_icon.json``（按文件 mtime 做内存缓存）。

定义行：`54`

### `resolve_cached_icon_path`

```python
def resolve_cached_icon_path(type_id: int, *, icon_root: Path | None=None) -> Path | None
```

解析本地图标文件路径：优先兼容 ``&#123;type_id&#125;.png``，其次查去重 ``_by_icon_id/&#123;icon_id&#125;.png``。

定义行：`87`

### `present_dedup_type_ids`

```python
def present_dedup_type_ids() -> set[int]
```

返回所有已在去重目录 ``_by_icon_id/`` 中存在对应 PNG 的 ``type_id`` 集合。

定义行：`107`

### `count_dedup_cached_types`

```python
def count_dedup_cached_types(cache_dir: str | Path | None=None) -> int
```

统计已通过去重图标包覆盖的 ``type_id`` 数量；指定目录不存在时返回 0。

定义行：`125`

### `find_local_icons_seed_zip`

```python
def find_local_icons_seed_zip() -> Path | None
```

按优先级定位本地预置 ``icons-seed.zip``。

定义行：`133`

### `_download_icons_seed_zip`

```python
def _download_icons_seed_zip(dest: Path, progress_cb: Callable[[int, str], None] | None=None) -> bool
```

通过内置 6 条国内镜像 + GitHub 直连下载 ``icons-seed.zip``。

定义行：`151`

### `try_restore_icons_seed`

```python
def try_restore_icons_seed(progress_cb: Callable[[int, str], None] | None=None) -> tuple[bool, str]
```

尝试从本地预置包或国内加速镜像恢复去重图标包。

定义行：`201`

### `_try_restore_icons_seed_locked`

```python
def _try_restore_icons_seed_locked(progress_cb: Callable[[int, str], None] | None=None) -> tuple[bool, str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`210`
