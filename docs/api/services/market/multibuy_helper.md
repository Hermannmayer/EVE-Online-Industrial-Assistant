# services.market.multibuy_helper

> 源文件 `services/market/multibuy_helper.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

EVE Multibuy 文本生成与基于 reference.db 体积的快递运费估算服务。

## 函数

### `format_multibuy`

```python
def format_multibuy(items: Iterable[Mapping[str, Any]]) -> str
```

将物品列表格式化为 EVE 客户端可粘贴的 Multibuy 文本（``物品名 数量``）。

定义行：`16`

### `_open_ref_conn`

```python
def _open_ref_conn(db: Any)
```

统一适配 None / 路径 / sqlite3.Connection / DatabaseManager 的只读连接上下文。

定义行：`39`

### `_lookup_volumes`

```python
def _lookup_volumes(conn: sqlite3.Connection | None, type_ids: set[int], names: set[str]) -> tuple[dict[int, float], dict[str, float]]
```

从 reference.db 的 item 表批量查询单件体积（m³）。

定义行：`60`

### `estimate_hauling`

```python
def estimate_hauling(items: Iterable[Mapping[str, Any]], *, db: Any=None, isk_per_m3: float=800.0, collateral_rate: float=0.01) -> dict[str, Any]
```

查询物品体积并估算快递运费与单件分摊运费。

定义行：`104`
