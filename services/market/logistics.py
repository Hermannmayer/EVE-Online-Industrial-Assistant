"""
物流/运输分析 — 运费估算与利润计算（Facade）

提供跨区域运输的跳数计算、带权避险路由、多单约束 TSP 规划与智能派单推荐。
数据来源：硬编码 TRADE_HUB_DISTANCES 距离表、reference.db stargate/solar_system 表。

⚠️ **`compute_jumps` / 距离工具仍在使用**：`services/contract_service.py` 用它给合同每行算跳数，
`list_trade_hub_distances` 供 UI 距离表。原运费估算（`estimate_freight_cost`）与运输利润
（`calc_transport_profit`）没有 UI 调用方，已按 2026-10-17 审计 04-4 删除；将来接合同市场时再按需加回。
"""
# ruff: noqa: E402

import threading

from core.container import get_container


def _default_db():
    """惰性获取 DatabaseManager（经容器）。"""
    return get_container().db


# ════════════════════════════════════════════════════
#  四大贸易中心之间的跳跃数（High-sec 安全路线）
# ════════════════════════════════════════════════════
#: 高安门槛：星系安全等级 ≥ 此值算高安（EVE 的高安上限是 1.0，0.45 是高安的下界）。
HIGHSEC_MIN_SECURITY = 0.45

#: 兜底距离表 —— 只在 reference.db 的 stargate 表为空（全新安装尚未导 SDE）时启用。
#: ⚠️ 这张表**与实测不符**，仅作降级：Amarr↔Dodixie 标 62（真值高安 34）、
#: Amarr↔Rens 标 60（真值 20）、Hek↔Amarr 标 76（真值 26）、Jita↔Amarr 标 72（真值 45）。
#: 真值由 `compute_jumps` 走本地星门图 BFS 得出，经游戏内跳数核对。
TRADE_HUB_DISTANCES: dict[tuple[str, str], int] = {
    ("Jita", "Amarr"): 72,
    ("Jita", "Dodixie"): 12,
    ("Jita", "Rens"): 18,
    ("Amarr", "Dodixie"): 62,
    ("Amarr", "Rens"): 60,
    ("Dodixie", "Rens"): 30,
    # Hek — Metropolis 贸易中心
    ("Hek", "Amarr"): 76,
    ("Hek", "Dodixie"): 28,
    ("Hek", "Jita"): 21,
    ("Hek", "Rens"): 5,
}
# 反向对称
for (_a, _b), _d in list(TRADE_HUB_DISTANCES.items()):
    TRADE_HUB_DISTANCES[(_b, _a)] = _d


#: 星系邻接表与安全等级表 —— 进程内只建一次（13,776 行的星门表，建图约几十毫秒）。
#:
#: **并发约定**（2026-10-17 06-9 加固）：合同页的查询若将来下放 QThread、或同一进程内
#: 有第二个线程调 `compute_jumps`，这些缓存就会被并发访问。`_CACHE_LOCK` **只**包缓存
#: 的读写与发布，不包 DB I/O（建图）与 BFS（都是慢操作）—— 首建并发时两个线程可能各建
#: 一次图，结果同源、最后写者胜，**可接受的唯一代价是几十毫秒重复建图**；
#: 换来的是锁内没有慢操作、不会把 UI 线程卡在 DB 上。
_GATE_GRAPH: dict[int, set[int]] | None = None
_GATE_SECURITY: dict[int, float] = {}
_GATE_NAMES: dict[int, str] = {}
#: `(起点, 终点, 口径, 最低安全) → 跳数 | None`。单次 BFS 是毫秒级，缓存是为了让
#: 表格滚动/重排时不重复算。
_JUMP_CACHE: dict[tuple[int, int, str, float | None], int | None] = {}
_CACHE_LOCK = threading.Lock()

_SAFE_SHORTCUT_LOWSEC_PENALTY = 0.35
_VALID_ROUTE_MODES = ("highsec", "safe_shortcut", "shortest")

# 显式 re-export 原有公开与半公开符号，保持 Facade 与 monkeypatch 兼容
from .logistics_chains import (  # noqa: E402
    _format_isk_short as _format_isk_short,
)
from .logistics_chains import (
    recommend_courier_chains as recommend_courier_chains,
)
from .logistics_multi_route import (  # noqa: E402
    plan_multi_courier_route as plan_multi_courier_route,
)
from .logistics_routing import (  # noqa: E402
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
