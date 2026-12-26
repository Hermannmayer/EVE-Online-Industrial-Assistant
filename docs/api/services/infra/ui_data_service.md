# services.infra.ui_data_service

> 源文件 `services/infra/ui_data_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

UI 层常用数据库查询/写入的小型服务函数。

这些函数把 UI 文件中曾经直接通过 ``get_container().db.connect(...)`` 执行的
SQL/事务收敛到 services 层。UI 调用方仍可传入 ``db`` 以便测试注入和保持
原调用线程（不会把 DB 访问移到别的线程）。

## 函数

### `_resolve_db`

```python
def _resolve_db(db)
```

返回调用方传入的 DatabaseManager；未传时使用容器中的全局实例。

定义行：`25`

### `search_item_by_name`

```python
def search_item_by_name(name: str, db=None) -> dict | None
```

按中文/英文名搜索物品，返回 &#123;type_id, zh_name, en_name, iconID, volume&#125; 或 None。

定义行：`51`

### `query_suggest_items`

```python
def query_suggest_items(query: str, db=None) -> list[Any]
```

候选搜索：返回 item 表原始行 (type_id, en_name, zh_name)。

定义行：`98`

### `has_solar_system_data`

```python
def has_solar_system_data(db=None) -> bool
```

reference.solar_system 表是否已有数据。

定义行：`133`

### `search_solar_systems`

```python
def search_solar_systems(query: str, db=None) -> list[tuple[int, str, float]]
```

按名称搜索星系，返回 [(solar_system_id, display_name, security), ...]。

定义行：`145`

### `get_item_names_batch`

```python
def get_item_names_batch(type_ids: list[int], db=None) -> dict[int, str]
```

批量查询 item 名称，按当前显示语言返回 &#123;type_id: 显示名 or str(type_id)&#125;。

定义行：`177`

### `resolve_plan_blueprint_name`

```python
def resolve_plan_blueprint_name(plan: dict, db=None) -> str
```

计划行 → **这次作业要用的那张蓝图**的名字（供产线小助手 / 计划表点击复制）。

定义行：`191`

### `parse_blueprint_clipboard`

```python
def parse_blueprint_clipboard(raw: str, conn) -> tuple[list[dict], int, int]
```

解析 EVE 蓝图剪贴板 → (蓝图行, 被过滤材料行数, 未识别蓝图行数)

定义行：`214`

### `parse_blueprint_clipboard_text`

```python
def parse_blueprint_clipboard_text(raw: str, db=None) -> tuple[list[dict], int, int]
```

打开 ref/bp 连接并解析剪贴板蓝图 → (蓝图行, 被过滤材料行数, 未识别蓝图行数)。

定义行：`281`

### `_lookup_bpid_by_product`

```python
def _lookup_bpid_by_product(c, prod_name: str, acts: tuple[str, ...]) -> int | None
```

按产物中英文名反查对应的制造/反应蓝图 type_id。

定义行：`287`

### `_lookup_bpid`

```python
def _lookup_bpid(c, name_part)
```

蓝图名 → blueprint_type_id（精确匹配蓝图，未命中时按产物反查）。

定义行：`301`

### `_lookup_name`

```python
def _lookup_name(c, bpid: int, fallback: str) -> str
```

蓝图类型 ID → 显示名（找不到用剪贴板名兜底）

定义行：`333`

### `_apply_group_ops`

```python
def _apply_group_ops(uc, ops: list[dict], hangar_id: int, bpid: int, is_bpo: bool, me: int, te: int, running_locked: set[int]) -> tuple[int, int, int]
```

执行单个规格组计划出的 update/delete/insert 操作，返回 (added, removed, blocked)。

定义行：`340`

### `apply_blueprint_diff`

```python
def apply_blueprint_diff(diff_rows: list[dict], hangar_id: int, mode: str='full', *, db=None) -> tuple[int, int, int]
```

按勾选组应用增删，返回 (added, removed, blocked)。

定义行：`379`

### `search_manufacturable_items`

```python
def search_manufacturable_items(query: str, db=None) -> list[dict]
```

搜索可制造物品（item 表），返回 [&#123;type_id, zh_name, en_name&#125;, ...]。

定义行：`471`

### `get_all_manufacturable_product_ids`

```python
def get_all_manufacturable_product_ids(db=None) -> list[int]
```

获取所有制造活动蓝图的产品 type_id。

定义行：`489`

### `aggregate_procurement_summary`

```python
def aggregate_procurement_summary(plans: list[dict], *, default_mat_hangar_id: int | None=None, region_id: int=10000002, price_type: str='sell', price_mult: float=1.0, self_made: set[int] | None=None, db=None) -> tuple[float, float]
```

按统计条模式聚合备料中计划的采购金额/体积。

定义行：`501`
