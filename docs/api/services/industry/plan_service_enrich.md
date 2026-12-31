# services.industry.plan_service_enrich

> 源文件 `services/industry/plan_service_enrich.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

生产计划行富化、机库名补齐与自制单件成本估算逻辑。

## 函数

### `enrich_plan_hangar_names`

```python
def enrich_plan_hangar_names(rows: list[dict], hangar_names: dict[int, str]) -> list[dict]
```

为计划行补派生显示字段（内存，不落库）。

定义行：`12`

### `_load_enrich_data`

```python
def _load_enrich_data(conn)
```

一次连接内收集 owned_bp / prod_to_bp / hangar_names / 蓝图绑定张数（供 _enrich_rows 复用）。

定义行：`27`

### `_line_levels`

```python
def _line_levels(bound: list[int], need: int, bp_level: dict[int, tuple[int, int]]) -> list[tuple[int, int]]
```

逐线 ME/TE 列表（长度 = need 条产线）。

定义行：`72`

### `_enrich_rows`

```python
def _enrich_rows(rows: list[dict], enrich: dict) -> list[dict]
```

补 has_image/group_id/child_level/category/icon_type_id + 机库显示名 + 蓝图绑定张数（不落库）。

定义行：`91`

### `_make_cost_hub`

```python
def _make_cost_hub(row: dict, ps: dict) -> str
```

本行「自制成本」用的材料 Hub（行自己的 > 全局设置 > Jita）。

定义行：`154`

### `_make_cost_hangar`

```python
def _make_cost_hangar(row: dict) -> int
```

本行「自制成本」用的材料机库 id（0 = 未指定 → helper 按 NPC 设施算）。

定义行：`159`

### `_plan_sub_level`

```python
def _plan_sub_level(p: dict) -> int
```

计划行的拆解层级（`sub_level`，旧字段名 `child_level`）。

定义行：`164`

### `_plan_group`

```python
def _plan_group(p: dict) -> int
```

计划行的拆解组号（`group_number`，enrich 后另有 `group_id` 别名）。

定义行：`169`

### `_attach_group_make_costs`

```python
def _attach_group_make_costs(rows: list[dict], service, *, price_type: str, mat_mult: float, ps: dict) -> None
```

第二遍：拆解组的**母项**按「同组更深子项的自制单件成本」折算自己的 `make_cost`。

定义行：`174`

### `_attach_make_costs`

```python
def _attach_make_costs(rows: list[dict]) -> list[dict]
```

给每行补「自己造一件」的成本 → 派生字段 `make_cost`（算不出 → `None`，界面显示 `—`）。

定义行：`274`
