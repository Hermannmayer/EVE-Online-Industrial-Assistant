# services.esi.char_capacity

> 源文件 `services/esi/char_capacity.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

人物产线容量 — 由角色技能（高级量产技术）决定最大并行产线条数。

一条计划占用 `parallels` 条产线（`runs` 为每条线的流程数，不占额外线）。
最大产线 = 1 + 高级量产技术等级（基础 1 条，每级 +1）。

新：三类产线容量（制造/科研/反应），每类由两个技能叠加：
  制造 = 1 + 高级量产技术 + 批量生产学
  科研 = 1 + 实验室运作理论 + 高级实验室运作理论
  反应 = 1 + 大规模反应理论 + 高级大规模反应理论
满级（技能各 5）→ 1+5+5 = 11 条。
计划按 `category`（services.industry.plan_category 推导）归类到三类线型。

## 函数

### `capacity_line_for_category`

```python
def capacity_line_for_category(category: str) -> str
```

计划 category → 容量线型（copying/invention→research，未知→manufacturing）。

定义行：`67`

### `line_label`

```python
def line_label(line: str) -> str
```

线型 → 展示标签（en-US 返回英文，其余返回中文；未知线型回退原文）。

定义行：`76`

### `_sum_skill_levels`

```python
def _sum_skill_levels(skills: dict, names: tuple[str, ...]) -> int
```

纯函数：多个技能等级之和（缺省 0）。

定义行：`84`

### `max_lines_for_category`

```python
def max_lines_for_category(char_name: str | None, line: str, *, skills: dict | None=None) -> int
```

某线型最大产线条数 = 1 + Σ(该线型技能等级)。满级（两技能各 5）= 11。

定义行：`95`

### `active_lines_by_category`

```python
def active_lines_by_category(plans: list[dict], *, statuses: tuple[str, ...]=RUNNING_STATUSES) -> dict[str, dict[str, int]]
```

从已 enrich category 的活跃计划行聚合 &#123;char_name(''=未分配): &#123;线型: SUM(parallels)&#125;&#125;。

定义行：`107`

### `char_line_usage`

```python
def char_line_usage(plans: list[dict], *, statuses: tuple[str, ...]=RUNNING_STATUSES) -> tuple[list[tuple[str, dict[str, tuple[int, int]]]], dict[str, int]]
```

[(角色名, &#123;线型: (已占, 上限)&#125;)]，外加各线型「所有人上限里的最大值」。

定义行：`128`

### `_skill_key`

```python
def _skill_key() -> str
```

"高级量产技术" 的中文键（优先走术语服务；未命中时回退常量）。惰性求值，避免 import 时加载术语表。

定义行：`161`

### `max_production_lines`

```python
def max_production_lines(char_name: str | None) -> int
```

人物最大并行产线条数 = 1 + 高级量产技术等级（默认 0 → 1 条）。

定义行：`166`

### `active_production_lines`

```python
def active_production_lines(char_name: str | None) -> int
```

人物当前占用产线条数 = SUM(parallels)（仅 in_progress/running）。

定义行：`175`

### `active_lines_per_character`

```python
def active_lines_per_character() -> dict[str, int]
```

全人物占用 &#123;char_name: active&#125;（未分配归空串）。

定义行：`193`

### `character_line_usage`

```python
def character_line_usage(char_name: str | None) -> tuple[int, int]
```

(active, max) 供产线占用条渲染。

定义行：`209`
