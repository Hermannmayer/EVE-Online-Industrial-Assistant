# services.market.courier_scanner_helpers

> 源文件 `services/market/courier_scanner_helpers.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

快递合同扫描参数数据类与过滤、安全评估、排序纯辅助叶模块。

## 函数

### `build_scan_sql`

```python
def build_scan_sql(*, region_id: int | None, region_ids: list[int] | None, npc_only: bool, start_sys: int, max_approach_jumps: int | None, min_hours_left: float | None, max_volume_m3: float, max_collateral_isk: float, min_reward_isk: float, limit: int) -> tuple[str, tuple[Any, ...]]
```

构建公开快递合同 SQLite 预筛选查询。

定义行：`52`

### `_append_nearby_region_filter`

```python
def _append_nearby_region_filter(where: list[str], params: list[Any], start_sys: int, max_jumps: int) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`104`

### `load_struct_sys_meta`

```python
def load_struct_sys_meta(struct_cache: dict[int, dict[str, Any]]) -> dict[int, tuple[str, float]]
```

批量加载玩家建筑所在星系名称与安等。

定义行：`140`

### `filter_and_tag_candidates`

```python
def filter_and_tag_candidates(rows: list[Any], scan_params: CourierScanParams, station_meta: dict[int, tuple[str, int, str, float]], struct_cache: dict[int, dict[str, Any]], struct_sys_meta: dict[int, tuple[str, float]], *, is_player_structure_fn: Any, highsec_min_security: float) -> tuple[list[tuple[Any, ...]], list[tuple[int, int]]]
```

过滤候选合同、标注玩家建筑风险标签并收集去重星系对。

定义行：`161`

### `sort_courier_items`

```python
def sort_courier_items(out: list[dict[str, Any]], sort_by: str) -> list[dict[str, Any]]
```

按指定排序字段排序快递合同结果。

定义行：`251`

## 类

### `class CourierScanParams`

快递合同扫描归一化参数。

定义行：`29`
