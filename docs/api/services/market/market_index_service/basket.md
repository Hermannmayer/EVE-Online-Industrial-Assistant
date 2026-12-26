# services.market.market_index_service.basket

> 源文件 `services/market/market_index_service/basket.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

官方 MER 指数篮子的成员映射与分类规则。

## 函数

### `classify_official_basket`

```python
def classify_official_basket(type_id: int, market_group_id: int | None) -> str | None
```

官方 MER 篮子分类（纯函数，不查库）：`type_id` + SDE `market_group_id` → 指数 key 或 `None`。

定义行：`349`
