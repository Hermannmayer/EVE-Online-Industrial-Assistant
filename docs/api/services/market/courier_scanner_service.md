# services.market.courier_scanner_service

> 源文件 `services/market/courier_scanner_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

公开快递合同后台异步同步、玩家建筑 403 负缓存与秒读本地扫描服务。

## 函数

### `sync_region_courier_contracts`

```python
async def sync_region_courier_contracts(region_id: int) -> dict[str, Any]
```

后台异步翻页拉取指定星域公开快递合同（`Semaphore(5)` + `X-ESI-Error-Limit-Remain`）。

定义行：`33`

### `scan_courier_contracts`

```python
def scan_courier_contracts(*, region_id: int | None=None, region_ids: list[int] | None=None, npc_only: bool=True, highsec_only: bool=True, avoid_gank_systems: bool=True, avoid_systems: set[int] | None=None, route_mode: str | None=None, safe_whitelist: set[int] | None=None, shortcut_max_kills: int=1, start_system_id: int=0, dest_system_id: int=0, max_detour_jumps: int=3, max_approach_jumps: int | None=None, min_hours_left: float | None=None, corridor_only: bool=False, direction: str='all', max_volume_m3: float=0.0, max_collateral_isk: float=0.0, min_reward_isk: float=0.0, min_isk_per_jump: float=0.0, q: str='', sort_by: str='isk_per_jump', limit: int=500) -> dict[str, Any]
```

纯本地秒读公开快递合同快照（目标 10,000 条 `< 50ms`），附加三档路由避险跳数、离我跳数、沿途绕路与建筑风险标签。

定义行：`141`
