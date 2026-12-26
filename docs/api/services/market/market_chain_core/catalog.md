# services.market.market_chain_core.catalog

> 源文件 `services/market/market_chain_core/catalog.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

产业链产物与原料目录检索。

## 函数

### `search_chain_catalog`

```python
def search_chain_catalog(chain_key: str, region_id: int=JITA_RID, query: str='', role: str='product', limit: int=200, _db=None) -> list[dict[str, Any]]
```

全量检索某条产业链下的产物或上游原料目录。

定义行：`27`
