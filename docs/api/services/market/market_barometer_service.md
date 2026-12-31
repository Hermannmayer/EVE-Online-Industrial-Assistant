# services.market.market_barometer_service

> 源文件 `services/market/market_barometer_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

市场经济晴雨表模块：脑部加速器规格、训练画像与经济晴雨表计算/重算。

由 `services/market_chain_service.py` 拆分而来，依赖 `services.market.market_chain_core`。

## 函数

### `_get_cached_accelerator_types`

```python
def _get_cached_accelerator_types(conn) -> list[tuple[int, str, str]]
```

进程级缓存脑部加速器 type_id，避免每次查询对 4.5 万行 ref.item 做全表扫。

定义行：`40`

### `get_economic_barometer`

```python
def get_economic_barometer(region_id: int=JITA_RID, days: int=365, remap_mode: str='optimal', implant_bonus: int=5, biology_level: int=5, sp_tier: str='50m_80m', sales_tax_pct: float | None=None, broker_fee_pct: float=0.0, trade_mode: str='sell_order', monthly_plex: float=500.0, _db=None) -> dict[str, Any]
```

宏观晴雨表：PLEX、技能提取器、技能注入器、Omega 月卡与真实 EVE 技能点经济学模型。

定义行：`61`

### `clear_accel_type_cache`

```python
def clear_accel_type_cache() -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`517`
