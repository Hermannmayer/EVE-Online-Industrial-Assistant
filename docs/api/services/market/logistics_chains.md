# services.market.logistics_chains

> 源文件 `services/market/logistics_chains.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

智能派单与主单顺路串联推荐引擎。

## 函数

### `recommend_courier_chains`

```python
def recommend_courier_chains(start_system_id: int, candidates: list[dict[str, Any]], *, ship_capacity_m3: float, max_collateral_isk: float, route_opts: dict[str, Any] | None=None, anchor_contract_id: int | None=None, max_chains: int=5, max_contracts_per_chain: int=12, dest_system_id: int=0, strategy: str='balanced', max_total_jumps: int=0, max_detour_jumps: int=5, min_reward_isk: float=0.0, min_isk_per_jump: float=0.0, max_approach_jumps: int | None=None, return_to_start: bool=False) -> dict[str, Any]
```

智能派单与主单找顺路推荐器（编排层）。

定义行：`19`
