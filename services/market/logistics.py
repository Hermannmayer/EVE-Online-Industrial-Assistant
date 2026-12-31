"""
物流/运输分析 — 运费估算与利润计算（Facade）

提供跨区域运输的跳数计算、带权避险路由、多单约束 TSP 规划与智能派单推荐。
数据来源：硬编码 TRADE_HUB_DISTANCES 距离表、reference.db stargate/solar_system 表。

⚠️ **`compute_jumps` / 距离工具仍在使用**：`services/contract_service.py` 用它给合同每行算跳数，
`list_trade_hub_distances` 供 UI 距离表。原运费估算（`estimate_freight_cost`）与运输利润
（`calc_transport_profit`）没有 UI 调用方，已按 2026-10-17 审计 04-4 删除；将来接合同市场时再按需加回。
"""
# ruff: noqa: E402

# 显式 re-export 原有公开与半公开符号，保持单向聚合入口兼容
from .logistics_chain_helpers import (
    format_isk_short as _format_isk_short,  # noqa: F401
)
from .logistics_chains import (
    recommend_courier_chains as recommend_courier_chains,
)
from .logistics_multi_route import (
    plan_multi_courier_route as plan_multi_courier_route,
)
from .logistics_routing import (
    _CACHE_LOCK as _CACHE_LOCK,
)
from .logistics_routing import (
    _GATE_GRAPH as _GATE_GRAPH,
)
from .logistics_routing import (
    _GATE_NAMES as _GATE_NAMES,
)
from .logistics_routing import (
    _GATE_SECURITY as _GATE_SECURITY,
)
from .logistics_routing import (
    _JUMP_CACHE as _JUMP_CACHE,
)
from .logistics_routing import (
    _SAFE_SHORTCUT_LOWSEC_PENALTY as _SAFE_SHORTCUT_LOWSEC_PENALTY,
)
from .logistics_routing import (
    _VALID_ROUTE_MODES as _VALID_ROUTE_MODES,
)
from .logistics_routing import (
    HIGHSEC_MIN_SECURITY as HIGHSEC_MIN_SECURITY,
)
from .logistics_routing import (
    TRADE_HUB_DISTANCES as TRADE_HUB_DISTANCES,
)
from .logistics_routing import (
    _default_db as _default_db,
)
from .logistics_routing import (
    _dijkstra_targets as _dijkstra_targets,
)
from .logistics_routing import (
    _load_gate_graph as _load_gate_graph,
)
from .logistics_routing import (
    _resolve_route_mode as _resolve_route_mode,
)
from .logistics_routing import (
    clear_gate_cache as clear_gate_cache,
)
from .logistics_routing import (
    compute_jumps as compute_jumps,
)
from .logistics_routing import (
    compute_safe_route as compute_safe_route,
)
from .logistics_routing import (
    compute_safe_routes_batch as compute_safe_routes_batch,
)
from .logistics_routing import (
    get_distance_jumps as get_distance_jumps,
)
from .logistics_routing import (
    get_system_name as get_system_name,
)
from .logistics_routing import (
    list_trade_hub_distances as list_trade_hub_distances,
)
