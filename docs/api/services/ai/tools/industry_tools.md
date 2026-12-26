# services.ai.tools.industry_tools

> 源文件 `services/ai/tools/industry_tools.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

AI 只读工具：生产计划、采购汇总、精炼、合同、研究及统一聚合入口。

## 函数

### `_h_plan_list`

```python
def _h_plan_list(args: dict[str, Any]) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`26`

### `_h_plan_metrics`

```python
def _h_plan_metrics(args: dict[str, Any]) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`51`

### `_h_plan_readiness`

```python
def _h_plan_readiness(args: dict[str, Any]) -> list[dict[str, Any]]
```

逐计划检查开工就绪状态（材料缺口、子计划依赖、阻塞原因）。

定义行：`61`

### `_h_plan_gantt`

```python
def _h_plan_gantt(args: dict[str, Any]) -> dict[str, Any]
```

生成生产排期甘特图摘要（各计划起止时间、瓶颈时长与角色产线分布）。

定义行：`111`

### `_h_procurement_aggregate`

```python
def _h_procurement_aggregate(args: dict[str, Any]) -> dict[str, Any]
```

汇总全部活跃生产计划的待采购清单（已扣减机库现有库存）。

定义行：`126`

### `_h_refining_eval`

```python
def _h_refining_eval(args: dict[str, Any]) -> dict[str, Any]
```

化矿/精炼评估：比较「直接卖原矿/装备」与「化矿后卖矿物」的收益差。

定义行：`152`

### `_h_contract_list`

```python
def _h_contract_list(args: dict[str, Any]) -> list[dict[str, Any]]
```

查询本机缓存的公开合同（交换 / 拍卖 / 快递）。

定义行：`170`

### `_h_research_cost`

```python
def _h_research_cost(args: dict[str, Any]) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`186`

### `_h_research_roi`

```python
def _h_research_roi(args: dict[str, Any]) -> dict[str, Any]
```

评估某张蓝图的科研/发明单次成本与数据核心构成。

定义行：`195`

### `_h_inventory_appraise`

```python
def _h_inventory_appraise(args: dict[str, Any]) -> dict[str, Any] | list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`206`

### `_h_analytics_startable_or_propose`

```python
def _h_analytics_startable_or_propose(args: dict[str, Any]) -> list[dict[str, Any]] | dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`212`

### `_h_market_snapshot`

```python
def _h_market_snapshot(args: dict[str, Any]) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`218`

### `_h_market_pulse`

```python
def _h_market_pulse(args: dict[str, Any]) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`241`

### `_h_research_eval`

```python
def _h_research_eval(args: dict[str, Any]) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`247`

### `_h_plan_list_unified`

```python
def _h_plan_list_unified(args: dict[str, Any]) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`261`

### `_h_plan_simulate`

```python
def _h_plan_simulate(args: dict[str, Any]) -> dict[str, Any]
```

不落库试算一条生产计划的成本、利润、利润率、ISK/h 与耗时。

定义行：`269`

### `_h_estimate_analyze`

```python
def _h_estimate_analyze(args: dict[str, Any]) -> dict[str, Any]
```

批量估价与汇总（复用 item_valuation_service.evaluate_estimate_batch）。

定义行：`318`

### `_h_contract_inspect`

```python
def _h_contract_inspect(args: dict[str, Any]) -> dict[str, Any]
```

查看单份公开合同的详情与包含物品估值对比。

定义行：`343`

### `_h_trade_batch_plan`

```python
def _h_trade_batch_plan(args: dict[str, Any]) -> dict[str, Any]
```

批量评估一组物品跨商贸枢纽的搬砖方案（价差、资金占用、总体积、建议跳数）。

定义行：`390`
