# services.industry.research_calculator

> 源文件 `services/industry/research_calculator.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

研究成本计算 — 拷贝(copying) / 发明(invention) 成本。

- T1 物品：拷贝成本 = Σ(拷贝材料×单价) + 安装费（EIV × SCI(copying) × 结构 + 税 + SCC）。
- T2/T3 物品：发明成本 = Σ(数据核心 invention 材料×单价) + 安装费（SCI(invention)）÷ 成功率。
- 蓝图原图 / 无制造蓝图：返回 None（不写成本）。

蓝图数据经传入的 conn（ref/bp 主库）；物品价格（adjusted_price）从 mkt 库独立查询。

## 函数

### `_default_research_system_id`

```python
def _default_research_system_id() -> int
```

默认科研机库所在星系；未配置 → 默认制造材料机库 → Jita。

定义行：`27`

### `_installation_fee`

```python
def _installation_fee(activity: str, job_value: float, solar_system_id: int | None, sci: float | None=None) -> float
```

研究活动安装费 = job value × SCI(活动, 设施星系) × 结构 + 税 + SCC。

定义行：`54`

### `_batch_installation_sci`

```python
def _batch_installation_sci(solar_system_id: int | None) -> dict[str, float]
```

整批共用的 SCI：星系解析 + 两个活动各查一次（原来每个物品都要重查这两条）。

定义行：`83`

### `_prices`

```python
def _prices(type_ids: list[int]) -> dict[int, float]
```

批量取 adjusted_price（用于 EIV）；缺失按 0。

定义行：`103`

### `_market_prices`

```python
def _market_prices(type_ids: list[int]) -> dict[int, float]
```

批量取材料实际市价（优先 Jita sell_price，缺失回退 adjusted_price）。

定义行：`120`

### `_material_cost`

```python
def _material_cost(conn: Connection, prices: dict[int, float], blueprint_type_id: int, activity: str) -> float
```

蓝图某活动的材料总价（调整价 × 数量）。

定义行：`150`

### `_manufacturing_eiv`

```python
def _manufacturing_eiv(conn: Connection, prices: dict[int, float], blueprint_type_id: int) -> float
```

该蓝图**制造投入**的 EIV（安装费 job value 的官方基数，审计 01-7）。

定义行：`162`

### `research_cost_for_item`

```python
def research_cost_for_item(bp_conn: Connection, type_id: int, *, solar_system_id: int | None=None) -> float | None
```

单个物品的研究成本（拷贝或发明）；原图/无蓝图 → None。

定义行：`172`

### `research_costs_batch`

```python
def research_costs_batch(bp_conn: Connection, type_ids: list[int], *, solar_system_id: int | None=None) -> dict[int, float | None]
```

批量计算物品研究成本 &#123;type_id: cost|None&#125;（避免 N+1）。

定义行：`177`
