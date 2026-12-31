# services.market.market_index_service.breadth

> 源文件 `services/market/market_index_service/breadth.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

最新交易日的市场广度统计。

## 函数

### `get_breadth`

```python
def get_breadth(region_id: int=JITA_RID, _db=None) -> dict
```

最新交易日的市场广度：`&#123;date,advancers,decliners,unchanged,turnover&#125;`。

定义行：`11`
