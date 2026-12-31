# services.importers.getprices_constants

> 源文件 `services/importers/getprices_constants.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

市场价格抓取共享常量叶模块（零业务层循环依赖，供 getprices 子模块共享）。

## 函数

### `get_market_db_path`

```python
def get_market_db_path() -> str
```

动态解析市场库路径，同时兼容测试对 DATABASE_PATH 的 monkeypatch。

定义行：`12`
