# services.market.market_source_registry

> 源文件 `services/market/market_source_registry.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

统一多空间市场源（MarketSource）注册表：内置五大交易中心播种、SDE 权威回填与 CRUD。

## 函数

### `_row_to_dict`

```python
def _row_to_dict(row: Any) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`35`

### `resolve_source_id`

```python
def resolve_source_id(raw: str | int | None) -> str
```

将旧 hub 名、纯数字 region_id 或标准 source_id 统一规范化；空或未知回落 Jita。

定义行：`60`

### `is_builtin_region_source`

```python
def is_builtin_region_source(source_id: str) -> tuple[bool, int]
```

判断 source_id 是否属于内置五大星域；返回 (is_builtin, region_id)。

定义行：`83`

### `source_id_to_hub_name`

```python
def source_id_to_hub_name(source_id: str) -> str | None
```

若 source_id 是内置五大星域，返回其旧 hub 名（如 'Jita'）。

定义行：`93`

### `_ensure_table`

```python
def _ensure_table(conn: Any) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`99`

### `_lookup_sde_region`

```python
def _lookup_sde_region(region_id: int) -> tuple[str, str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`103`

### `_lookup_sde_station`

```python
def _lookup_sde_station(station_id: int) -> dict[str, Any] | None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`119`

### `ensure_builtin_sources`

```python
def ensure_builtin_sources() -> None
```

幂等初始化 market_sources 表并播种五大交易中心内置预设源。

定义行：`144`

### `list_sources`

```python
def list_sources(*, include_disabled: bool=True) -> list[dict[str, Any]]
```

列出全部市场源（自动确保内置源已播种）。

定义行：`187`

### `get_source`

```python
def get_source(source_id: str) -> dict[str, Any] | None
```

按 source_id（兼容旧 hub 名/纯数字）查询单条市场源配置。

定义行：`202`

### `get_source_broker_fee_pct`

```python
def get_source_broker_fee_pct(source_id: str) -> float | None
```

若市场源配置了自定义中介费百分比（如玩家堡垒），返回该值，否则返回 None。

定义行：`211`

### `create_source`

```python
def create_source(payload: dict[str, Any]) -> dict[str, Any]
```

创建自定义市场源（region / npc_station / structure），SDE 权威回填地理与安等。

定义行：`226`

### `update_source`

```python
def update_source(source_id: str, patch: dict[str, Any]) -> dict[str, Any]
```

更新市场源配置（内置基准源禁止禁用或清除基准锚点）。

定义行：`314`

### `delete_source`

```python
def delete_source(source_id: str) -> dict[str, Any]
```

删除自定义市场源并同步清理其聚合价格摘要；禁止删除内置或基准源。

定义行：`358`

### `search_sde_locations`

```python
def search_sde_locations(q: str, limit: int=20) -> list[dict[str, Any]]
```

从本地 reference.db 搜索星域与 NPC 空间站（供零门槛添加低安/00 市场源）。

定义行：`382`

### `discover_character_structures`

```python
def discover_character_structures(character_id: int | None=None) -> list[dict[str, Any]]
```

从本地角色挂单表中发现去重的玩家堡垒 ID（缺表或无数据时静默返回空列表）。

定义行：`444`
