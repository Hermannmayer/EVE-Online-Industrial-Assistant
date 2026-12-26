# services.market.market_barometer_service

> 源文件 `services/market/market_barometer_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

市场经济晴雨表模块：脑部加速器规格、训练画像与经济晴雨表计算/重算。

由 `services/market_chain_service.py` 拆分而来，依赖 `services.market.market_chain_core`。

## 函数

### `_estimate_accelerator_specs`

```python
def _estimate_accelerator_specs(name: str) -> tuple[int, float] | None
```

估算脑部加速器的 `(属性加成, 基础持续小时)`；非加速器返回 None。

定义行：`44`

### `_get_cached_accelerator_types`

```python
def _get_cached_accelerator_types(conn) -> list[tuple[int, str, str]]
```

进程级缓存脑部加速器 type_id，避免每次查询对 4.5 万行 ref.item 做 LIKE '%...%' 全表扫。

定义行：`61`

### `get_economic_barometer`

```python
def get_economic_barometer(region_id: int=JITA_RID, days: int=365, remap_mode: str='optimal', implant_bonus: int=5, biology_level: int=5, sp_tier: str='50m_80m', sales_tax_pct: float | None=None, monthly_plex: float=500.0, _db=None) -> dict[str, Any]
```

宏观晴雨表：PLEX、技能提取器、技能注入器、Omega 月卡与真实 EVE 技能点经济学模型。

定义行：`84`

### `recompute_economic_barometer_in_memory`

```python
def recompute_economic_barometer_in_memory(base: dict[str, Any], *, days: int | None=None, remap_mode: str='optimal', implant_bonus: int=5, biology_level: int=5, sp_tier: str='50m_80m', sales_tax_pct: float | None=None, monthly_plex: float=500.0) -> dict[str, Any] | None
```

纯内存重算经济晴雨表画像（零 SQLite 查询，<1ms）。

定义行：`506`

### `clear_accel_type_cache`

```python
def clear_accel_type_cache() -> None
```

清空脑部加速器类型缓存（同步新行情后调用）。

定义行：`851`
