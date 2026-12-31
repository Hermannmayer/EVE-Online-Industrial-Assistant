# services.market.market_barometer_recompute

> 源文件 `services/market/market_barometer_recompute.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

市场经济晴雨表纯内存重算子模块：基于已缓存序列重算训练画像、SP 成本表与分位指标。

## 函数

### `_estimate_accelerator_specs`

```python
def _estimate_accelerator_specs(name: str) -> tuple[int, float] | None
```

估算脑部加速器的 `(属性加成, 基础持续小时)`；非加速器返回 None。

定义行：`25`

### `recompute_economic_barometer_in_memory`

```python
def recompute_economic_barometer_in_memory(base: dict[str, Any], *, days: int | None=None, remap_mode: str='optimal', implant_bonus: int=5, biology_level: int=5, sp_tier: str='50m_80m', sales_tax_pct: float | None=None, broker_fee_pct: float=0.0, trade_mode: str='sell_order', monthly_plex: float=500.0) -> dict[str, Any] | None
```

纯内存重算经济晴雨表画像（零 SQLite 查询，<1ms）。

定义行：`39`
