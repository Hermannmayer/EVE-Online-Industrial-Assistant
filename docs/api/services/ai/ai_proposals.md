# services.ai.ai_proposals

> 源文件 `services/ai/ai_proposals.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

AI 提案：把只读查询的结果包装成「可应用的计划/关注提案」，并转成落库用的行。

**提案不落库、不落盘** —— 它只在当前会话里存在，用户点「应用」才由 QML 桥调用
`insert_plans_batch` / `watchlist_manager.add_to_watchlist` 真正写库。提案里的每个数字都来自本地工具
（库存 / 蓝图 / 行情），模型只负责挑选与解说，不参与计算 —— 这样 AI 不可能凭空说「利润 30%」。

「采购计划」不单独建表：它由 `plan_aggregator.aggregate_procurement` 从计划派生，
所以应用提案 = 新增计划行，采购清单随后自动出现。

## 函数

### `_item`

```python
def _item(row: dict[str, Any]) -> dict[str, Any]
```

一条可造项 → 提案里的一行（字段与 PlanProposalCard 对齐）。

定义行：`38`

### `summarize`

```python
def summarize(items: list[dict[str, Any]]) -> str
```

一句话摘要（进对话正文，让用户不用展开卡片也知道大概）。

定义行：`52`

### `build_proposal`

```python
def build_proposal(rows: list[dict[str, Any]], *, hangar_id: int, limit: int=5) -> dict[str, Any]
```

可开工榜单 → 提案。`rows` 来自 `bom_expander.reverse_lookup`。

定义行：`60`

### `_resolve_hubs`

```python
def _resolve_hubs(mat_hub: str | None, sell_hub: str | None) -> tuple[str, str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`73`

### `_owned_blueprint_index`

```python
def _owned_blueprint_index() -> dict[int, list[dict[str, Any]]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`90`

### `_best_me_te`

```python
def _best_me_te(bp_id: int, hangar_id: int, by_bp_id: dict[int, list[dict[str, Any]]]) -> tuple[int, int]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`107`

### `plan_rows`

```python
def plan_rows(proposal: dict[str, Any], indices: list[int], *, mat_hub: str | None=None, sell_hub: str | None=None, overrides: Mapping[int, Mapping[str, Any]] | None=None) -> list[dict[str, Any]]
```

按勾选的下标把提案转成 `insert_plans_batch` 的行，并自动关联已有蓝图 ME/TE 与默认枢纽。

定义行：`127`

### `build_purchase_proposal`

```python
def build_purchase_proposal(product_name: str, materials: list[dict[str, Any]], *, hangar_id: int, budget_isk: float=0.0) -> dict[str, Any]
```

按材料缺口生成采购提案。

定义行：`175`

### `build_watchlist_proposal`

```python
def build_watchlist_proposal(entries: list[dict[str, Any]], *, region_id: int=10000002, title: str='加入市场关注列表') -> dict[str, Any]
```

将推荐监控的物品列表包装为可勾选的「关注提案」（`kind = "watchlist"`）。

定义行：`217`

### `watchlist_rows`

```python
def watchlist_rows(proposal: dict[str, Any], indices: list[int]) -> list[dict[str, Any]]
```

按勾选下标把关注提案转成 `watchlist_manager.add_to_watchlist` 参数列表。

定义行：`256`

### `format_purchase_multibuy`

```python
def format_purchase_multibuy(items: Iterable[Mapping[str, Any]] | Mapping[str, Any]) -> str
```

将采购提案条目格式化为 EVE 客户端可粘贴的 Multibuy 文本（`物品名 数量`）。

定义行：`284`

### `build_custom_plan_proposal`

```python
def build_custom_plan_proposal(entries: list[dict[str, Any]], *, hangar_id: int=0, title: str='新建自定义生产计划', summary: str='') -> dict[str, Any]
```

将 AI 指定的自定义制造条目包装为 `kind = "plan_create_custom"` 提案。

定义行：`301`

### `build_plan_update_proposal`

```python
def build_plan_update_proposal(updates: list[dict[str, Any]], *, title: str='修改生产计划', summary: str='') -> dict[str, Any]
```

将计划字段修改建议包装为 `kind = "plan_update"` 提案。

定义行：`346`

### `build_watchlist_update_proposal`

```python
def build_watchlist_update_proposal(updates: list[dict[str, Any]], *, title: str='更新市场关注阈值', summary: str='') -> dict[str, Any]
```

将关注列表阈值/备注修改建议包装为 `kind = "watchlist_update"` 提案。

定义行：`382`

### `build_trade_cart_proposal`

```python
def build_trade_cart_proposal(entries: list[dict[str, Any]], *, title: str='加入跨区搬砖购物车', summary: str='') -> dict[str, Any]
```

将跨区搬砖建议包装为 `kind = "trade_cart_apply"` 提案。

定义行：`422`

### `build_plan_delete_proposal`

```python
def build_plan_delete_proposal(plan_ids: list[int], *, names_map: Mapping[int, str] | None=None, title: str='删除生产计划（高危操作）', summary: str='') -> dict[str, Any]
```

将删除生产计划建议包装为高危 `kind = "plan_delete"` 提案。

定义行：`478`

### `build_watchlist_delete_proposal`

```python
def build_watchlist_delete_proposal(entries: list[dict[str, Any]], *, title: str='移除市场关注（高危操作）', summary: str='') -> dict[str, Any]
```

将移除市场关注条目建议包装为高危 `kind = "watchlist_delete"` 提案。

定义行：`516`

### `build_courier_systems_update_proposal`

```python
def build_courier_systems_update_proposal(*, list_type: str, action: str, systems: list[dict[str, Any]], title: str='更新快递星系避险/白名单', summary: str='') -> dict[str, Any]
```

将增删快递星系黑/白名单建议包装为 `kind = "courier_systems_update"` 提案。

定义行：`551`

### `build_composite_proposal`

```python
def build_composite_proposal(proposals: list[dict[str, Any]], *, title: str='组合操作提案', summary: str='') -> dict[str, Any]
```

将多个子提案组合为一个 `kind = "composite"` 提案。

定义行：`594`
