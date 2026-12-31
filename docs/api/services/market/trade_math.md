# services.market.trade_math

> 源文件 `services/market/trade_math.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

贸易核心纯数学引擎 — 欧服真实税费、四位有效数字 tick、流动性均衡度与卫星星城白名单（零 DB/IO）。

## 函数

### `_clamp`

```python
def _clamp(value: float, low: float, high: float) -> float
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`30`

### `_clamp_level`

```python
def _clamp_level(level: int) -> int
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`34`

### `sales_tax_rate`

```python
def sales_tax_rate(accounting_level: int) -> float
```

交易税率（卖单成交或砸买单均由卖方支付）。

定义行：`38`

### `npc_broker_rate`

```python
def npc_broker_rate(broker_relations_level: int, faction_standing: float=0.0, corp_standing: float=0.0) -> float
```

NPC 空间站挂单中介费率（使用未受社交技能加成的原始声望 unmodified standing）。

定义行：`47`

### `upwell_broker_rate`

```python
def upwell_broker_rate(owner_tax_rate: float=0.0) -> float
```

玩家 Upwell 星城挂单中介费率（不受 Broker Relations 技能影响）。

定义行：`62`

### `relist_multiplier`

```python
def relist_multiplier(abr_level: int) -> float
```

单次改单费折算系数（相对中介费率的比例）。

定义行：`70`

### `relist_fee_per_update`

```python
def relist_fee_per_update(order_value: float, broker_rate: float, abr_level: int) -> float
```

单次改单手续费（ISK），每次对剩余整单收费，最低 100 ISK；订单额或费率 ≤ 0 返回 0。

定义行：`79`

### `eve_tick_size`

```python
def eve_tick_size(price: float) -> float
```

EVE 市场四位有效数字（4 significant figures）最小报价步进。

定义行：`86`

### `round_eve_price`

```python
def round_eve_price(price: float) -> float
```

将任意正价格规整为最接近的合法 EVE 四位有效数字报价（下限 0.01）。

定义行：`94`

### `next_buy_price`

```python
def next_buy_price(best_buy: float) -> float
```

买一价 + 1 个合法 tick，自动处理 999.9 -> 1000.0 等进位边界。

定义行：`102`

### `next_sell_price`

```python
def next_sell_price(best_sell: float) -> float
```

卖一价 - 1 个合法 tick，自动处理 1000.0 -> 999.9 等退位边界（下限 0.01）。

定义行：`111`

### `calc_unit_net_profit`

```python
def calc_unit_net_profit(buy_price: float, sell_price: float, *, sales_tax: float, buy_broker_rate: float=0.0, sell_broker_rate: float=0.0, buy_relists: int=0, sell_relists: int=0, abr_level: int=5, extra_unit_cost: float=0.0) -> float
```

计算扣除交易税、挂单中介费、预计改单磨损及附加运费后的单件净利。

定义行：`124`

### `calc_breakeven_relists`

```python
def calc_breakeven_relists(buy_price: float, sell_price: float, *, sales_tax: float, buy_broker_rate: float, sell_broker_rate: float, abr_level: int=5) -> int
```

计算零改单净利能承受的平均保本最大改单次数。

定义行：`143`

### `calc_breakeven_sell_price`

```python
def calc_breakeven_sell_price(cost_basis: float, *, sales_tax: float, sell_broker_rate: float=0.0, historical_relist_cost_per_unit: float=0.0) -> float
```

计算覆盖成本、交易税、卖方中介费及历史改单磨损的保本卖价（按 4 位有效数字向上规整）。

定义行：`168`

### `calc_fill_bias`

```python
def calc_fill_bias(average: float, highest: float, lowest: float, *, avg_daily_isk: float, avg_daily_orders: float, min_daily_isk: float=50000000.0) -> tuple[float, str]
```

基于近 7 日成交汇总计算买卖双向流动性均衡度与标签。

定义行：`188`

### `calc_fill_ease`

```python
def calc_fill_ease(fill_bias: float, avg_daily_orders: float, avg_daily_isk: float=0.0, min_daily_isk: float=10000000.0) -> tuple[str, str]
```

根据成交价位置百分位与日均订单数，客观诊断买单收货难易与卖单出货难易。

定义行：`214`

### `calc_price_deviation_pct`

```python
def calc_price_deviation_pct(current_price: float, avg_7d_price: float) -> float
```

计算当前报价相对近 7 日历史成交均价的偏离百分比（正值代表偏高/可能虚高操纵）。

定义行：`246`

### `infer_meta_group_id`

```python
def infer_meta_group_id(meta_group_id: int | None, en_name: str, zh_name: str='') -> int
```

在 `reference.db.item.meta_group_id` 为空时按欧服标准命名兜底识别分级 ID。

定义行：`325`

### `satellite_hub_for_region`

```python
def satellite_hub_for_region(region_id: int) -> dict[str, Any] | None
```

若该星域存在 1 跳卫星星城收单白名单则返回配置，否则返回 None。

定义行：`355`
