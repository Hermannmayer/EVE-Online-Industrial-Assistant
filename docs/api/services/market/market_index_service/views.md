# services.market.market_index_service.views

> 源文件 `services/market/market_index_service/views.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

大盘指数的卡片、折线、成员表与 dashboard 组装。

## 函数

### `_pct`

```python
def _pct(value: float | None, base: float | None) -> float | None
```

百分比涨幅；基数缺失/为 0 → `None`（不用 0 冒充）。

定义行：`39`

### `_value_before`

```python
def _value_before(points: Sequence[dict], days: int) -> float | None
```

最后一个点往前 `days` 个日历天（含）之前最近一个点的点位；不够长 → `None`。

定义行：`46`

### `_cards_from_points`

```python
def _cards_from_points(points_map: Mapping[str, Sequence[dict]]) -> list[dict]
```

点位表 → 五张指数卡（`get_index_cards` / `get_dashboard` 共用这一份口径）。

定义行：`60`

### `_series_from_points`

```python
def _series_from_points(conn_mgr, region_id: int, keys: Sequence[str], points_map: Mapping[str, Sequence[dict]], member_sets: Mapping[str, set[int]], obs: Mapping[int, Sequence[tuple[str, float, int]]] | None=None) -> list[dict]
```

点位表 + 成分集 → 折线 + 篮子成员表（`get_index_series` / `get_dashboard` 共用）。

定义行：`89`

### `get_index_cards`

```python
def get_index_cards(region_id: int=JITA_RID, _db=None) -> list[dict]
```

五张指数卡：`[&#123;key,label,value,chg1,chg7,chg30,chg90,chg180,days,base_date&#125;]`。

定义行：`143`

### `get_index_series`

```python
def get_index_series(keys: Sequence[str] | None=None, region_id: int=JITA_RID, _db=None) -> list[dict]
```

指数折线 + 篮子成员表：`[&#123;key,label,points:[&#123;date,value&#125;],members:[...]&#125;]`。

定义行：`176`

### `get_dashboard`

```python
def get_dashboard(region_id: int=JITA_RID, _db=None) -> dict
```

卡片 + 序列**一次算完** → `&#123;"cards": [...], "series": [...]&#125;`。

定义行：`239`

### `_member_row`

```python
def _member_row(tid: int, weight: float, capped: bool, names: Mapping[int, str], obs: Mapping[int, Sequence[tuple[str, float, int]]], key: str, anchor: date | None) -> dict
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`301`
