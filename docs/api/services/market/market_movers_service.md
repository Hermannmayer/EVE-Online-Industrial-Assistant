# services.market.market_movers_service

> 源文件 `services/market/market_movers_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

异动榜 —— 近 N 个日历天的成交均价涨幅 / 放量倍数 / 指数准入（只读）。

**只用 `market.db.price_history` 的成交均价**，不碰挂单价（计划 §2.2 第 2 条：
挂单价一个人挂/撤就能推动，不进指数、也不进异动榜）。

口径（与 `services/price_history.get_history_summary` 同一条规矩）：

- 窗口一律按**日历天**取，`近 n 天 = [锚定日 - n + 1, 锚定日]`；锚定日取该区域
  `price_history` 的最新日期（没有历史行时才退回今天），窗口内**没有记录的日子
  按 0 成交**计入分母，所以「日均」= 窗口内成交量之和 ÷ n，**不是** ÷ 有记录的天数
  （ESI 历史只返回有成交的日子，日期是跳的）。
- 涨跌 `chg` = 近 n 天成交均价 ÷ **前一个等长窗口**（再往前 n 天）的成交均价 − 1，单位 %。
  两个窗口各自取**成交量加权均价** `Σ(average×volume) / Σvolume`；窗口内成交量全为 0
  （脏数据）时退回该窗口的算术均价。
  前窗口没有记录 → 算不出涨幅 → **该物品不进榜**（不拿 0 冒充「没涨」）。
- 放量倍数 `volume_ratio` = 近 n 天日均 ÷ 近 30 天日均；近 30 天成交量合计为 0 → `None`。
- 准入 `qualified`（计划 §2.2 第 1 条）：近 30 天成交额 > 0 **且**有记录天数 ≥ 5。
- `index_keys`：该物品命中的指数（`INDEX_KEYS` 顺序）。分类口径见 `_index_membership`；
  它是「成分身份」，与 `qualified`（准入阈值）是两件事 —— 异动榜分两区靠 `qualified`
  字段表达，不属于任何指数的物品 `index_keys` 为 `[]`。

## 函数

### `_anchor_day`

```python
def _anchor_day(conn, region_id: int) -> date
```

异动窗口的锚定日：该区域 `price_history` 的最新日期，无历史行时退回今天。

定义行：`77`

### `_weighted_quantile`

```python
def _weighted_quantile(pairs: list[tuple[float, float]], q: float) -> float
```

按成交量加权的分位数（`pairs` 需按价格升序）。

定义行：`88`

### `_window_price`

```python
def _window_price(day_rows: list[tuple[str, float, float]]) -> tuple[float, float] | None
```

`(窗口价, 稳定度)`；稳定度 = 成交量加权 `p90 / p10`。数据不足 → `None`。

定义行：`102`

### `_index_membership`

```python
def _index_membership(conn_mgr, type_ids: Iterable[int]) -> dict[int, list[str]]
```

`&#123;type_id: 命中的指数 key&#125;`（顺序按 `INDEX_KEYS`），只覆盖传入的 `type_ids`。

定义行：`132`

### `get_movers`

```python
def get_movers(days: int=3, limit: int=50, region_id: int=JITA_RID, qualified_only: bool=False, _db=None) -> list[dict]
```

近 `days` 个日历天的异动榜，按 |涨幅| 降序取前 `limit` 条。

定义行：`156`

### `get_filtered_movers`

```python
def get_filtered_movers(days: int=3, min_daily_isk: float=200000000.0, limit: int=20, region_id: int=JITA_RID, _db=None) -> dict
```

按日均成交额过滤的分类异动榜（只读）。

定义行：`276`
