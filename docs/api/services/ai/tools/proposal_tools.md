# services.ai.tools.proposal_tools

> 源文件 `services/ai/tools/proposal_tools.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

AI 只读工具：采购建议、生产排产建议与自选清单提案（仅生成待确认草案）。

## 函数

### `_h_purchase_propose`

```python
def _h_purchase_propose(args: dict[str, Any]) -> dict[str, Any]
```

按 BOM 缺口生成采购清单提案（**不可应用**：采购由计划派生，见 ai_proposals 说明）。

定义行：`10`

### `_h_plan_propose_build`

```python
def _h_plan_propose_build(args: dict[str, Any]) -> dict[str, Any]
```

把「能造什么」包装成可应用的计划提案（**不写库**，写库只由用户点应用触发）。

定义行：`43`

### `_h_watchlist_propose`

```python
def _h_watchlist_propose(args: dict[str, Any]) -> dict[str, Any]
```

把推荐关注的物品包装成可勾选的关注提案（不写库，用户点应用才调用 watchlist_manager）。

定义行：`56`

### `_h_plan_propose_custom`

```python
def _h_plan_propose_custom(args: dict[str, Any]) -> dict[str, Any]
```

生成自定义生产计划提案（不写库，用户点应用后才落盘）。

定义行：`80`

### `_h_plan_propose_update`

```python
def _h_plan_propose_update(args: dict[str, Any]) -> dict[str, Any]
```

生成修改已有生产计划的提案（不写库，用户点应用后才落盘）。

定义行：`105`

### `_h_watchlist_propose_update`

```python
def _h_watchlist_propose_update(args: dict[str, Any]) -> dict[str, Any]
```

生成修改市场关注阈值/备注的提案（不写库，用户点应用后才落盘）。

定义行：`116`

### `_h_trade_propose_cart`

```python
def _h_trade_propose_cart(args: dict[str, Any]) -> dict[str, Any]
```

生成加入跨区搬砖购物车的提案（不写库，用户点应用后才落盘）。

定义行：`138`

### `_h_plan_propose_delete`

```python
def _h_plan_propose_delete(args: dict[str, Any]) -> dict[str, Any]
```

生成删除生产计划的高危提案（不写库，必须经用户确认）。

定义行：`160`

### `_h_watchlist_propose_delete`

```python
def _h_watchlist_propose_delete(args: dict[str, Any]) -> dict[str, Any]
```

生成移除市场关注条目的高危提案（不写库，必须经用户确认）。

定义行：`183`
