# services.industry.launcher_service

> 源文件 `services/industry/launcher_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

产线启动小助手的纯 Python 计算与筛选服务（零 Qt 依赖）。

## 函数

### `fmt_hms`

```python
def fmt_hms(seconds) -> str
```

将秒数格式化为 `HH:MM:SS`。

定义行：`14`

### `fmt_remaining`

```python
def fmt_remaining(plan: dict) -> str
```

返回运行中计划的剩余时长文案。

定义行：`22`

### `char_status`

```python
def char_status(per_line: dict[str, tuple[int, int]], line_types: tuple[str, ...]) -> tuple[str, str]
```

根据每类产线 `(占用, 上限)` 返回 `(状态文案, 语义色 token)`。

定义行：`32`

### `compute_occupancy_snapshot`

```python
def compute_occupancy_snapshot(all_plans: list[dict], char_list: list[str], line_types: tuple[str, ...]) -> tuple[dict, list[dict], str, int]
```

计算产线占用面板快照，返回 `(usage, raw_rows, summary, slot_total)`。

定义行：`43`

### `filter_launcher_plans`

```python
def filter_launcher_plans(all_plans: list[dict], *, cats: frozenset[str] | None, char_filter: str | None, collapsed: set[int]) -> tuple[list[dict], list[dict]]
```

按组排序、自动展开已完成组并应用类别/角色/折叠筛选，返回 `(full, visible)`。

定义行：`110`

### `compute_shortfall_count`

```python
def compute_shortfall_count(plan: dict, *, mat_hangar_id: int | None, stock: dict[int, int] | None, all_plans: list[dict]) -> int
```

计算待生产计划的材料缺口种数；异常时记录日志并返回 0。

定义行：`139`
