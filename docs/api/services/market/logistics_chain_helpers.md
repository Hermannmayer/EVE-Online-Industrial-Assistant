# services.market.logistics_chain_helpers

> 源文件 `services/market/logistics_chain_helpers.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

快递单智能串联参数模型、候选过滤与标签格式化辅助（自 logistics_chains.py 拆分）。

## 函数

### `format_isk_short`

```python
def format_isk_short(amount: float) -> str
```

将 ISK 金额格式化为紧凑摘要字符串。

定义行：`33`

### `build_route_label`

```python
def build_route_label(start_name: str, steps: list[dict[str, Any]], *, dest_name: str='') -> tuple[str, str]
```

根据步骤序列生成紧凑可读的起止路线标签与终点星系名。

定义行：`45`

### `parse_chain_search_params`

```python
def parse_chain_search_params(start_system_id: int, *, ship_capacity_m3: float, max_collateral_isk: float, route_opts: dict[str, Any] | None, dest_system_id: int, strategy: str, max_total_jumps: int, max_detour_jumps: int, min_reward_isk: float, min_isk_per_jump: float, max_approach_jumps: int | None, return_to_start: bool, resolve_route_mode_fn: Any) -> ChainSearchParams
```

将扁平参数归一化为不可变 `ChainSearchParams`。

定义行：`63`

### `filter_valid_chain_candidates`

```python
def filter_valid_chain_candidates(candidates: list[dict[str, Any]], params: ChainSearchParams) -> list[dict[str, Any]]
```

过滤私有建筑 403、超容、超押金与低于最低赏金/跳效阈值的候选合同。

定义行：`114`

## 类

### `class ChainSearchParams`

快递串联推荐引擎的规范化查询参数。

定义行：`10`
