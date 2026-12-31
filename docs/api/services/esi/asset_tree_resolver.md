# services.esi.asset_tree_resolver

> 源文件 `services/esi/asset_tree_resolver.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

ESI 个人/军团资产与蓝图树归一化解析器（展开 Office 与集装箱父链并缓存 60s）。

## 函数

### `invalidate_asset_tree_cache`

```python
def invalidate_asset_tree_cache(scope: str | None=None, owner_id: int | None=None) -> None
```

清理 ESI 资产树归一化缓存；不传参时清空全部。

定义行：`40`

### `get_cached_tree`

```python
def get_cached_tree(scope: str, owner_id: int) -> dict[str, Any] | None
```

读取未过期的资产树缓存（含 parent_map 与 raw_items）。

定义行：`53`

### `put_cached_tree`

```python
def put_cached_tree(scope: str, owner_id: int, data: dict[str, Any]) -> None
```

写入资产树短 TTL 缓存。

定义行：`69`

### `_is_fitted_or_excluded_flag`

```python
def _is_fitted_or_excluded_flag(flag: str) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`80`

### `build_asset_parent_map`

```python
def build_asset_parent_map(raw_assets: list[dict[str, Any]]) -> dict[int, tuple[int, str, int]]
```

构建 `item_id -> (location_id, location_flag, type_id)` 映射，供蓝图与箱内物品向上溯源。

定义行：`86`

### `resolve_root_location`

```python
def resolve_root_location(location_id: int, location_flag: str, parent_map: dict[int, tuple[int, str, int]], *, is_corp: bool) -> tuple[int, str, bool]
```

沿 Office 与集装箱父链递归向上解析真实空间站/建筑 ID 与根分部标志。

定义行：`100`

### `normalize_assets_with_tree`

```python
def normalize_assets_with_tree(raw_assets: list[dict[str, Any]], *, is_corp: bool, include_containers: bool=True) -> tuple[list[dict[str, Any]], dict[int, tuple[int, str, int]], int]
```

展开军团 Office 与集装箱嵌套树，过滤 Office 本体与船舱装配槽位。

定义行：`148`

### `normalize_blueprints_with_tree`

```python
def normalize_blueprints_with_tree(raw_blueprints: list[dict[str, Any]], parent_map: dict[int, tuple[int, str, int]], *, is_corp: bool, include_containers: bool=True) -> tuple[list[dict[str, Any]], int]
```

利用资产树 `parent_map` 将蓝图真实位置解析回空间站/建筑与 `CorpSAG` 分部。

定义行：`190`

### `format_division_label`

```python
def format_division_label(loc_flag: str, divisions: dict[str, str], *, is_corp: bool) -> str
```

将稳定 `location_flag` 转为可读中文分部标签。

定义行：`219`

### `safe_resolve_structure_names`

```python
def safe_resolve_structure_names(char_id: int | None, loc_ids: set[int]) -> dict[int, str]
```

尝试通过 ESI 解析玩家建筑 ID（`>= 1e12`），失败或无权限时优雅降级返回空映射。

定义行：`242`
