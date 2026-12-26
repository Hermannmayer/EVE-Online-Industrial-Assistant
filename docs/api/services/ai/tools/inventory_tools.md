# services.ai.tools.inventory_tools

> 源文件 `services/ai/tools/inventory_tools.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

AI 只读工具：库存、蓝图、BOM、角色产能与估价分析。

## 函数

### `_h_inventory_summary`

```python
def _h_inventory_summary(args: dict[str, Any]) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`19`

### `_appraisal_rows`

```python
def _appraisal_rows(rows: list[dict[str, Any]]) -> list[AppraisalRow]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`48`

### `_merge_appraisal_rows`

```python
def _merge_appraisal_rows(rows: list[AppraisalRow]) -> list[AppraisalRow]
```

跨机库盘点时按 type_id 合并同类物品（数量相加、成本按数量加权平均），避免同一物品被重复计数。

定义行：`65`

### `_h_inventory_stock`

```python
def _h_inventory_stock(args: dict[str, Any]) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`99`

### `_h_inventory_cost_map`

```python
def _h_inventory_cost_map(args: dict[str, Any]) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`116`

### `_h_blueprint_owned`

```python
def _h_blueprint_owned(args: dict[str, Any]) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`127`

### `_h_blueprint_materials`

```python
def _h_blueprint_materials(args: dict[str, Any]) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`163`

### `_h_bom_expand`

```python
def _h_bom_expand(args: dict[str, Any]) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`194`

### `_h_analytics_appraise`

```python
def _h_analytics_appraise(args: dict[str, Any]) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`234`

### `_h_analytics_startable`

```python
def _h_analytics_startable(args: dict[str, Any]) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`261`

### `_h_item_search`

```python
def _h_item_search(args: dict[str, Any]) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`315`

### `_h_inventory_hangars`

```python
def _h_inventory_hangars(args: dict[str, Any]) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`348`

### `_h_character_capacity`

```python
def _h_character_capacity(args: dict[str, Any]) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`354`

### `_h_orders_open`

```python
def _h_orders_open(args: dict[str, Any]) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`382`

### `_h_analytics_blueprints`

```python
def _h_analytics_blueprints(args: dict[str, Any]) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`401`

### `_h_analytics_investment`

```python
def _h_analytics_investment(args: dict[str, Any]) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`427`

### `_margin_pct`

```python
def _margin_pct(row: dict[str, Any]) -> float | None
```

毛利口径：卖单价相对成本价的涨幅；缺任一侧 → `None`。

定义行：`462`
