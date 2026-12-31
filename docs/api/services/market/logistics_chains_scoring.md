# services.market.logistics_chains_scoring

> 源文件 `services/market/logistics_chains_scoring.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

智能派单候选打分、装箱聚合、主单边际评估与链路输出格式化纯函数叶模块。

## 函数

### `build_anchor_additions`

```python
def build_anchor_additions(start_sys: int, anchor: dict[str, Any], valid: list[dict[str, Any]], *, cap: float, col_cap: float, opts: dict[str, Any], pair_jumps: PairJumpsFn, jcache: dict[tuple[int, int], int | None], lmr: Any, routing_mod: Any) -> dict[str, Any]
```

锁定主单后评估其他候选加入的边际跳数与边际 ISK/跳。

定义行：`13`

### `build_route_pool`

```python
def build_route_pool(pool_source: list[dict[str, Any]], *, cap: float, col_cap: float, strategy_norm: str, is_corridor: bool, detour_by_cid: dict[int, int]) -> tuple[list[dict[str, Any]], dict[tuple[int, int], float]]
```

结合单笔排行与同路线装箱效率排行构建最多 140 笔的拼单候选池。

定义行：`76`

### `score_seed_candidates`

```python
def score_seed_candidates(pool: list[dict[str, Any]], bundle_ipj_by_route: dict[tuple[int, int], float], params: Any, *, corridor_base_jumps: int | None, pair_jumps: PairJumpsFn, jcache: dict[tuple[int, int], int | None]) -> list[tuple[float, int, dict[str, Any]]]
```

筛选并打分种子合同，返回按优先级降序排列的前 10 笔。

定义行：`164`

### `evaluate_chain_extension`

```python
def evaluate_chain_extension(trial_plan: dict[str, Any], cand: dict[str, Any], cur_plan: dict[str, Any], cur_eff_total: int, cur_ipj: float, params: Any, *, corridor_base_jumps: int | None, pair_jumps: PairJumpsFn, jcache: dict[tuple[int, int], int | None]) -> tuple[bool, int, float, float]
```

评估在当前链路上追加 cand 是否可行且更优，返回 (accept, t_total, trial_ipj, score)。

定义行：`221`

### `finalize_chain_record`

```python
def finalize_chain_record(seed_idx: int, chosen: list[dict[str, Any]], final_plan: dict[str, Any], params: Any, *, start_name: str, dest_name: str, corridor_base_jumps: int | None, corridor_hs_base_jumps: int | None, pair_jumps: PairJumpsFn, jcache: dict[tuple[int, int], int | None], hs_jcache: dict[tuple[int, int], int | None]) -> dict[str, Any] | None
```

计算最终收尾跳数、高安省跳对比与汇总文案，不满足约束时返回 None。

定义行：`286`

### `sort_recommended_chains`

```python
def sort_recommended_chains(chains: list[dict[str, Any]], strategy_norm: str) -> list[dict[str, Any]]
```

按推荐策略对最终链路进行排序。

定义行：`418`
