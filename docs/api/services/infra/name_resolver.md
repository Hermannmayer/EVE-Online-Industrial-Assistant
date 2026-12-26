# services.infra.name_resolver

> 源文件 `services/infra/name_resolver.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

统一物品名称解析服务。

将 type_id 转换为可读的中文/英文物品名称。

显示语言取用户设置 language：zh-CN 走 item.zh_name，en-US 走 item.en_name，
另一语言为空时互相回退；terminology.item_overrides 仅在 zh-CN 下优先于 item 表。

## 函数

### `current_item_language`

```python
def current_item_language() -> str
```

当前物品显示名语言（读 settings.language，缺失或非法回落 zh-CN）。

定义行：`26`

### `pick_item_name`

```python
def pick_item_name(zh: object, en: object, language: str | None=None) -> str
```

按显示语言挑物品名：en-US 优先英文、空则回退中文；zh-CN 相反；两者皆空返回空串。

定义行：`31`

### `normalize_blueprint_zh_name`

```python
def normalize_blueprint_zh_name(name: str) -> str
```

将旧顺序蓝图中文名（如「跃迁扰频器蓝图 I」「爆燃蓝图 S」）转为游戏内可搜索的名称。

定义行：`41`

### `display_blueprint_name`

```python
def display_blueprint_name(zh: object, en: object, language: str | None=None) -> str
```

蓝图显示名：zh-CN 保持中文后缀重排；en-US 优先英文名，不做中文后缀重排。

定义行：`50`

### `localize_blueprint_name`

```python
def localize_blueprint_name(name: object, language: str | None=None) -> str
```

单个已选定语言的蓝图名收尾：zh-CN 做中文后缀重排，en-US 原样返回不做重排。

定义行：`60`

### `localize_item_row`

```python
def localize_item_row(row: dict[str, Any], *, language: str | None=None) -> dict[str, Any]
```

把一行含 zh_name/en_name 的物品数据按当前语言改写显示字段（就地修改并返回）。

定义行：`67`

### `_item_name_rows`

```python
def _item_name_rows(conn: sqlite3.Connection | sqlite3.Cursor, type_ids: Iterable[int]) -> Iterator[tuple[int, str, str]]
```

按 type_id 分块读取 item 表的 (type_id, zh_name, en_name)。

定义行：`85`

### `resolve_item_display_names_batch`

```python
def resolve_item_display_names_batch(conn: sqlite3.Connection | sqlite3.Cursor, type_ids: Iterable[int], *, language: str | None=None) -> dict[int, str]
```

按当前语言批量解析物品显示名；item 表无记录或中英文皆空回退 str(type_id)。

定义行：`101`

### `resolve_blueprint_display_names_batch`

```python
def resolve_blueprint_display_names_batch(conn: sqlite3.Connection | sqlite3.Cursor, type_ids: Iterable[int], *, language: str | None=None) -> dict[int, str]
```

按当前语言批量解析蓝图显示名（en-US 不做中文后缀重排）；缺名回退 str(type_id)。

定义行：`118`

### `localize_stored_item_names`

```python
def localize_stored_item_names(conn: sqlite3.Connection | sqlite3.Cursor, rows: Iterable[dict[str, Any]], *, id_key: str, name_key: str, language: str | None=None) -> None
```

把存库的 SDE 显示名按当前语言切换（就地修改）。

定义行：`135`

### `localize_nested_item_names`

```python
def localize_nested_item_names(conn: sqlite3.Connection | sqlite3.Cursor, data: object, *, language: str | None=None) -> None
```

递归改写嵌套结构（dict/list）里带 type_id+name 或 product_type_id+product_name 的物品条目（就地修改）。

定义行：`166`

### `_ensure_name_indexes`

```python
def _ensure_name_indexes(conn: sqlite3.Connection | sqlite3.Cursor) -> None
```

模糊匹配前按需给 item 表补 zh_name / en_name 索引。

定义行：`190`

### `_terminology_reverse`

```python
def _terminology_reverse() -> dict[str, int]
```

terminology.item_overrides 反向索引 &#123;覆盖名: type_id&#125;（基础矿物 34-40 等不在 item 表）。

定义行：`209`

### `_exact_type_id`

```python
def _exact_type_id(conn: sqlite3.Connection | sqlite3.Cursor, name: str) -> int | None
```

item 表精确匹配 zh_name / en_name，未命中返回 None。

定义行：`222`

### `_exact_type_ids_batch`

```python
def _exact_type_ids_batch(conn: sqlite3.Connection | sqlite3.Cursor, names: list[str]) -> dict[str, int]
```

一次 IN 查询批量精确匹配 &#123;名字: type_id&#125;。

定义行：`228`

### `_like_type_id`

```python
def _like_type_id(conn: sqlite3.Connection | sqlite3.Cursor, name: str) -> int | None
```

LIKE 模糊匹配（含引号归一化回退），未命中返回 None。

定义行：`256`

### `search_item_type_id`

```python
def search_item_type_id(conn: sqlite3.Connection | sqlite3.Cursor, name: str) -> int | None
```

名称→type_id：精确 → terminology 反向 → LIKE 模糊 → 引号归一化 LIKE。

定义行：`281`

### `search_item_type_ids_batch`

```python
def search_item_type_ids_batch(conn: sqlite3.Connection | sqlite3.Cursor, names: list[str]) -> dict[str, int | None]
```

批量名称→type_id，键为原样传入的名字（含重复项与空串）。

定义行：`305`

### `resolve_item_name`

```python
def resolve_item_name(conn: sqlite3.Connection | sqlite3.Cursor, type_id: int) -> str
```

统一物品名称解析（当前显示语言）：term override（仅 zh-CN）→ item 表 → str(id)。

定义行：`341`

### `resolve_item_names_batch`

```python
def resolve_item_names_batch(conn: sqlite3.Connection, type_ids: list[int]) -> dict[int, str]
```

批量查询物品显示名（当前语言），减少数据库往返。

定义行：`367`

### `mat_name`

```python
def mat_name(mat_id: int, conn: sqlite3.Connection) -> str
```

查询材料名称，优先查 item 表，基础矿物走 terminology.json 覆盖。

定义行：`416`

### `resolve_system_name`

```python
def resolve_system_name(conn: sqlite3.Connection, solar_system_id: int) -> str
```

星系显示名：中文 (英文)。中文优先 terminology.system_names，fallback 英文 → str(id)。

定义行：`421`

### `resolve_system_names_batch`

```python
def resolve_system_names_batch(conn: sqlite3.Connection, solar_system_ids: list[int]) -> dict[int, str]
```

批量查询星系显示名（中英对照），减少数据库往返。

定义行：`442`

### `resolve_system_display_names_batch`

```python
def resolve_system_display_names_batch(solar_system_ids: list[int]) -> dict[int, str]
```

批量查询星系显示名；异常返回空 dict。

定义行：`464`

### `resolve_stations`

```python
def resolve_stations(conn: sqlite3.Connection, location_ids: set[int]) -> dict[int, tuple[str, str]]
```

location_id → (空间站名, 星系名)。NPC 空间站的 location_id 即 `station.station_id`。

定义行：`488`

### `resolve_stations_by_ids`

```python
def resolve_stations_by_ids(location_ids: set[int]) -> dict[int, tuple[str, str]]
```

打开 reference.db 并解析空间站名称（订单地点列兜底）。

定义行：`507`
