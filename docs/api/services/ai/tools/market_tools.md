# services.ai.tools.market_tools

> 源文件 `services/ai/tools/market_tools.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

AI 只读工具：市场行情、历史趋势、跨区套利、产业链与 LP 汇率。

## 函数

### `_h_market_price`

```python
def _h_market_price(args: dict[str, Any]) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`11`

### `_h_market_history`

```python
def _h_market_history(args: dict[str, Any]) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`37`

### `_h_market_advice`

```python
def _h_market_advice(args: dict[str, Any]) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`61`

### `_h_market_chain`

```python
def _h_market_chain(args: dict[str, Any]) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`67`

### `_h_trade_arbitrage`

```python
def _h_trade_arbitrage(args: dict[str, Any]) -> dict[str, Any]
```

跨商贸枢纽价差对比（Jita / Amarr / Dodixie / Rens / Hek）。

定义行：`74`

### `_h_market_analyze`

```python
def _h_market_analyze(args: dict[str, Any]) -> dict[str, Any]
```

单物品市场画像：趋势 / 波动 / 流动性 / 竞争度（算术在 services.ai.ai_market）。

定义行：`131`

### `_h_watchlist_list`

```python
def _h_watchlist_list(args: dict[str, Any]) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`162`

### `_h_market_movers`

```python
def _h_market_movers(args: dict[str, Any]) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`168`

### `_h_market_pulse_overview`

```python
def _h_market_pulse_overview(args: dict[str, Any]) -> dict[str, Any]
```

市场脉搏总览：三条动态产业链摘要 + 宏观晴雨表 + 受影响生产计划告警（不含长序列）。

定义行：`183`

### `_h_market_industry_chain`

```python
def _h_market_industry_chain(args: dict[str, Any]) -> dict[str, Any]
```

查询单条动态产业链的摘要与贡献前 15 的产品/材料。

定义行：`227`

### `_h_market_lp_rates`

```python
def _h_market_lp_rates(args: dict[str, Any]) -> dict[str, Any]
```

读取 NPC 军团 LP 商店兑换比例榜（ISK/LP 降序，只读缓存）。

定义行：`253`

### `_h_esi_sync_status`

```python
def _h_esi_sync_status(args: dict[str, Any]) -> dict[str, Any]
```

查询各数据领域 ESI 同步新鲜度状态与最近同步时间。

定义行：`264`

### `_h_market_orders_live`

```python
def _h_market_orders_live(args: dict[str, Any]) -> dict[str, Any]
```

查询指定物品的盘口快照及本机活跃挂单（可选 fetch_live=true 尝试实时拉取 ESI 订单簿）。

定义行：`278`
