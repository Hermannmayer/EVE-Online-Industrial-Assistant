# services.industry.plan_aggregator

> 源文件 `services/industry/plan_aggregator.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

计划聚合查询 — 为工业制造三张汇总表提供统一数据层

将 blueprint_dialog / materials_dialog / output_dialog 公用的
蓝图库存、材料库存、产出溢出计算提取到这里。

用法:
    from services.industry.plan_aggregator import (
        expand_blueprint_requirements,
        check_user_blueprints,
        check_inventory,
        calculate_output_with_overflow,
    )

    with get_container().db.connect("user", "ref", "bp", "mkt") as conn:
        plans = ...  # list[dict]
        bps = expand_blueprint_requirements(conn, plans)
        bp_inv = check_user_blueprints(conn, set(bps.keys()))

## 函数

### `calculate_output_with_overflow`

```python
def calculate_output_with_overflow(conn, plans: list[dict], *, me_level: int=0, max_depth: int=4, region_id: int=10000002) -> list[dict[str, Any]]
```

计算所有计划的产出数据，含中间产品的 batch 溢出信息。

定义行：`65`

### `_format_overflow`

```python
def _format_overflow(details: list[dict]) -> str
```

格式化溢出信息为短文本

定义行：`171`

### `_pick_price`

```python
def _pick_price(price_map: dict[str, float], price_type: str) -> float
```

按价格类型取价；缺省回退另一个来源，均无数据返回 0.0

定义行：`188`

### `_spread`

```python
def _spread(price_map: dict[str, float], qty: float) -> float | None
```

(卖价 − 买价) × 数量 —— 同一 hub 的挂单价差，按采购量换算成金额。任一侧没有挂单 → `None`。

定义行：`197`

### `self_made_type_ids`

```python
def self_made_type_ids(plans: list[dict]) -> set[int]
```

会被「自制」覆盖的产物 id：**未完工的子项产线**的产物。

定义行：`217`

### `_plan_total_runs`

```python
def _plan_total_runs(plan: dict) -> int
```

计划的**字面**总作业数 = `runs × parallels`；`runs=0` 就是 0，不兜成 1。

定义行：`240`

### `_manufacturing_need`

```python
def _manufacturing_need(qty: int, wastefactor: int, me_level: int, runs: int, parallels: int, structure_mat_saving: float=1.0) -> int
```

一条制造配方的采购/校验需求 = **逐线各自整批取整再求和**。

定义行：`251`

### `_science_material_requirements`

```python
def _science_material_requirements(plan: dict) -> list[dict]
```

科研计划要买的材料（数据核心 / 解码器 / 拷贝与研究的耗材）[&#123;type_id, name, need&#125;]。

定义行：`275`

### `_cache_item_meta`

```python
def _cache_item_meta(conn, mid: int, names: dict, volumes: dict, zh_en: dict) -> None
```

补一份该材料的名称/体积缓存（制造、科研、强制启动缺口三条取料分支共用）。

定义行：`290`

### `_direct_recipe_materials`

```python
def _direct_recipe_materials(conn, pid: int, activity: str | None) -> tuple[str, list[tuple[int, int, int]]]
```

查询制造/反应计划的直接配方材料，返回 (规范化活动名, [(material_type_id, qty, wastefactor)])。

定义行：`303`

### `aggregate_procurement`

```python
def aggregate_procurement(conn, plans: list[dict], *, hangar_id: int | None=None, default_hangar_id: int | None=None, region_id: int=10000002, price_type: str='sell', price_mult: float=1.0, self_made: set[int] | None=None) -> tuple[list[dict], float, float]
```

聚合「备料中」计划的待采购材料并扣库存 → (rows, total_cost, total_volume)。

定义行：`317`

### `_item_meta_entry`

```python
def _item_meta_entry(conn, mid: int) -> dict
```

材料条目的元数据骨架 `&#123;name, total_qty, volume&#125;`（`expand_material_requirements` 同结构）。

定义行：`579`

### `collect_direct_materials`

```python
def collect_direct_materials(conn, plans: list[dict]) -> dict[int, dict]
```

聚合各计划的直接材料（recipe 一层，非递归），排除由子项产线自制的组件。

定义行：`592`
