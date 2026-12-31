# services.market.market_index_service.index_math

> 源文件 `services/market/market_index_service/index_math.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

大盘指数的纯计算：加权中位数、权重封顶、逐日点位与增量补点。

## 函数

### `clamp_return`

```python
def clamp_return(value: float | None) -> float | None
```

单成分日收益去极值：超过 :data:`RETURN_CLAMP`（±20%）按 ±20% 计。

定义行：`27`

### `weighted_median`

```python
def weighted_median(values: Sequence[float], weights: Sequence[float]) -> float | None
```

成交量加权中位数（权重非正的样本不参与）。

定义行：`38`

### `cap_weights`

```python
def cap_weights(raw: Mapping[K, float]) -> dict[K, tuple[float, bool]]
```

成交额权重：单成分上限 :data:`WEIGHT_CAP`（25%）后按合计归一化。

定义行：`65`

### `_build_index`

```python
def _build_index(obs: Mapping[int, Sequence[tuple[str, float, int]]], members: Iterable[int]) -> _IndexPoints
```

把「成员 → 逐日 `(date, average, volume)`」链式累乘成指数。

定义行：`87`

### `_price_change`

```python
def _price_change(rows: Sequence[tuple[str, float, int]], days: int) -> float | None
```

成员自身近 `days` 个日历天的成交均价涨幅（%）—— 数据不足 → `None`。

定义行：`192`

### `_last_price`

```python
def _last_price(rows: Sequence[tuple[str, float, int]], anchor: date | None) -> float | None
```

成员在 `anchor` 日（含）之前**最近一次**成交均价；没有可用观测 → `None`（不用 0 冒充）。

定义行：`210`

### `_weights_at`

```python
def _weights_at(obs: Mapping[int, Sequence[tuple[str, float, int]]], members: Iterable[int], anchor: date) -> dict[int, tuple[float, bool]]
```

以 `anchor` 为最后一天，算成员表用的 30 天成交额权重（准入 + 25% 上限 + 归一化）。

定义行：`226`

### `_append_missing_days`

```python
def _append_missing_days(points: list[dict], obs: Mapping[int, Sequence[tuple[str, float, int]]], members: Iterable[int], anchor: date) -> list[dict]
```

在已物化点位后**只补缺失的指数日**（通常今天 1 个点），历史点位一棵不动。

定义行：`253`

## 类

### `class _IndexPoints`（继承 `NamedTuple`）

一条指数的计算结果：逐日点位 + 最后一个指数日的成分权重。

定义行：`20`
