# services.market.item_valuation_service

> 源文件 `services/market/item_valuation_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

统一物品查价、成本拆解、单品制造估值与批量估价服务（零 Qt 依赖，纯 dict DTO）。

## 函数

### `_resolve_region_id`

```python
def _resolve_region_id(hub: str='Jita', region_id: int | None=None) -> int
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`20`

### `_resolve_char_config`

```python
def _resolve_char_config(plan_or_name: dict | str | None, char_config: dict | None=None) -> dict
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`26`

### `get_price_snapshot`

```python
def get_price_snapshot(type_ids: Iterable[int], *, hub: str='Jita', region_id: int | None=None, container: Any=None) -> dict[int, dict[str, Any]]
```

批量查询指定枢纽/星域最新市场价格快照，返回 `&#123;type_id: snapshot_dict&#125;`。

定义行：`41`

### `evaluate_plan_cost_breakdown`

```python
def evaluate_plan_cost_breakdown(plan_data: dict, *, char_config: dict | None=None, price_type_mat: str | None=None, price_type_prod: str | None=None, mat_mult: float=1.0, prod_mult: float=1.0, sub_cost_map: dict[int, Any] | None=None, container: Any=None) -> dict[str, Any]
```

统一计算生产计划成本明细与双口径利润/ISK·h 指标，返回纯 dict DTO。

定义行：`81`

### `evaluate_item_manufacturing`

```python
def evaluate_item_manufacturing(type_id: int, *, char_config: dict | None=None, hub: str='Jita', price_type_mat: str='sell', price_type_prod: str='sell', mat_mult: float=1.0, prod_mult: float=1.0, hangar_id: int | None=None, container: Any=None) -> dict[str, Any]
```

统一评估单件物品的市价快照与自制单位成本，返回纯 dict DTO。

定义行：`138`

### `evaluate_estimate_batch`

```python
def evaluate_estimate_batch(items: list[dict[str, Any]], *, hub: str='Jita', discount: float=1.0, price_type: str='sell', container: Any=None) -> dict[str, Any]
```

统一批量物品估价与汇总，返回 `&#123;hub, price_type, discount, total, items&#125;`。

定义行：`181`
