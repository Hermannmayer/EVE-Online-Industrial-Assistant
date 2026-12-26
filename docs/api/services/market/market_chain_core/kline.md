# services.market.market_chain_core.kline

> 源文件 `services/market/market_chain_core/kline.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

单品 K 线、盘口参考价、分时快照与工业锚点。

## 函数

### `get_item_kline`

```python
def get_item_kline(type_id: int, region_id: int=JITA_RID, days: int=90, _db=None) -> dict[str, Any]
```

查询单个物品的股票级 K 线、当前盘口参考价与日内分时快照。

定义行：`20`

### `get_item_industrial_anchors`

```python
def get_item_industrial_anchors(type_id: int, region_id: int=JITA_RID, hangar_id: int | None=None, *, _db=None) -> list[dict[str, Any]]
```

返回指定物品的 K 线工业成本与持仓参考线（`FLineChart` 兼容 `refLines` 列表）。

定义行：`118`
