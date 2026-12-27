"""
物流/运输分析 — 运费估算与利润计算

提供跨区域运输的运费估算和净利润计算功能。
支持两种运输模式：公开货运（按体积+抵押计价）和自有运输（按跳跃数计价）。
数据来源：硬编码 TRADE_HUB_DISTANCES 距离表、reference.db item.volume、
market.db market_prices（经 PricingService）。

⚠️ **`compute_jumps` / 距离工具仍在使用**：`services/contract_service.py` 用它给合同每行算跳数，
`list_trade_hub_distances` 供 UI 距离表。原运费估算（`estimate_freight_cost`）与运输利润
（`calc_transport_profit`）没有 UI 调用方，已按 2026-10-17 审计 04-4 删除；将来接合同市场时再按需加回。
"""

import heapq
import threading
import time
from collections import deque
from typing import Any

from core.constants import TRADE_HUB_SYSTEM_IDS
from core.container import get_container
from core.logger import log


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
for (a, b), d in list(TRADE_HUB_DISTANCES.items()):
    TRADE_HUB_DISTANCES[(b, a)] = d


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


def clear_gate_cache() -> None:
    """清空进程内星门邻接表、安等表、星系名表与跳数缓存。"""
    global _GATE_GRAPH, _GATE_SECURITY, _GATE_NAMES
    with _CACHE_LOCK:
        _GATE_GRAPH = None
        _GATE_SECURITY = {}
        _GATE_NAMES = {}
        _JUMP_CACHE.clear()


def _load_gate_graph() -> tuple[dict[int, set[int]], dict[int, float]]:
    """从 reference.db 建星系邻接表 + 安全等级表。

    ⚠️ `stargate.destination_system_id` 这个列名是**骗人的**：实测 13,776 行里它存的
    全是**星门 id**（5xxxxxxx），没有一个落在星系 id 区间（3xxxxxxx）。必须先把它当
    星门 id 再 join 一次 `stargate` 才拿到目标星系：

        sg1.solar_system_id → sg2.solar_system_id WHERE sg2.stargate_id = sg1.destination_system_id

    实测该图正确：Jita→Amarr 最短 11 跳（走 Ahbazon 低安捷径）、限高安 45 跳，与游戏一致。

    并发：建图（DB I/O）**不在锁内**；发布时先换 `_GATE_SECURITY` 再换 `_GATE_GRAPH`，
    且两者都是整体替换引用 —— 读侧只要看到 graph 非 None，security 必已完整。
    首建并发时可能重复建图（结果同源），不做去重，避免把 DB I/O 塞进锁里。
    """
    global _GATE_GRAPH, _GATE_SECURITY, _GATE_NAMES
    graph, security = _GATE_GRAPH, _GATE_SECURITY
    if graph is not None:  # 快路径：发布顺序保证「graph 可见 ⇒ security/names 已完整」
        return graph, security

    graph = {}
    security = {}
    names: dict[int, str] = {}
    with _default_db().connect("ref") as conn:
        for sys_id, sec in conn.execute("SELECT solar_system_id, security FROM solar_system"):
            sid = int(sys_id)
            security[sid] = float(sec or 0.0)
        for a, b in conn.execute(
            """
            SELECT sg1.solar_system_id, sg2.solar_system_id
            FROM stargate sg1
            JOIN stargate sg2 ON sg2.stargate_id = sg1.destination_system_id
            """
        ):
            a, b = int(a), int(b)
            graph.setdefault(a, set()).add(b)
            graph.setdefault(b, set()).add(a)
        try:
            for sys_id, sys_name in conn.execute("SELECT solar_system_id, solar_system_name FROM solar_system"):
                names[int(sys_id)] = str(sys_name or sys_id)
        except Exception as exc:
            log.debug("读取星系名称跳过（可能为精简测试桩）: %s", exc)

    if not graph:
        log.warning("星门表为空 —— 跳跃数将回退到内置距离表（重新导入 SDE 可修复）")
    # 发布顺序：**先 security/names、后 graph**（graph 是「已就绪」标志）。两件事都写成
    # 「整体替换引用」而不是原地 clear/update —— 旧写法先发布 graph 再清空 security，
    # 窗口期的并发读会拿到空安全表（highsec 跳数变 None）且被 _JUMP_CACHE 固化。
    with _CACHE_LOCK:
        _GATE_SECURITY = security
        _GATE_NAMES = names
        _GATE_GRAPH = graph
    return graph, security


def compute_jumps(
    origin_system_id: int,
    destination_system_id: int,
    mode: str = "shortest",
    min_security: float | None = None,
) -> int | None:
    """两个星系之间的跳跃数；不可达返回 None。

    口径：
      - `"shortest"` —— 纯最短路（可能穿低安，例如 Jita→Amarr 只要 11 跳）
      - `"highsec"`  —— 只走安全等级 ≥ `HIGHSEC_MIN_SECURITY` 的中间星系与终点（45 跳）
      - `"custom"`   —— 只走安全等级 ≥ `min_security` 的星系

    起点星系不参与安全过滤（合同从哪儿发是既成事实）。
    """
    if not origin_system_id or not destination_system_id:
        return None
    if origin_system_id == destination_system_id:
        return 0

    key = (origin_system_id, destination_system_id, mode, min_security)
    with _CACHE_LOCK:
        if key in _JUMP_CACHE:
            return _JUMP_CACHE[key]

    graph, security = _load_gate_graph()
    if not graph:
        with _CACHE_LOCK:
            _JUMP_CACHE[key] = None
        return None

    floor = HIGHSEC_MIN_SECURITY if mode == "highsec" else (min_security if mode == "custom" else None)

    def passable(sys_id: int) -> bool:
        return floor is None or security.get(sys_id, 0.0) >= floor

    jumps: int | None = None
    if passable(destination_system_id):
        seen = {origin_system_id}
        queue = deque([(origin_system_id, 0)])
        while queue:
            node, dist = queue.popleft()
            for nxt in graph.get(node, ()):
                if nxt in seen or not passable(nxt):
                    continue
                if nxt == destination_system_id:
                    jumps = dist + 1
                    queue.clear()
                    break
                seen.add(nxt)
                queue.append((nxt, dist + 1))

    with _CACHE_LOCK:
        _JUMP_CACHE[key] = jumps
    return jumps


def get_distance_jumps(source: str, destination: str) -> int | None:
    """两个**贸易中心**之间的跳跃数（按高安路线 —— 跑货实际会飞的那条）。

    星门图不可用时回退到内置距离表。未知贸易中心返回 None。
    """
    src_sys = TRADE_HUB_SYSTEM_IDS.get(source)
    dst_sys = TRADE_HUB_SYSTEM_IDS.get(destination)
    if src_sys and dst_sys:
        jumps = compute_jumps(src_sys, dst_sys, mode="highsec")
        if jumps is not None:
            return jumps
    return TRADE_HUB_DISTANCES.get((source, destination))


def list_trade_hub_distances() -> list[dict]:
    """返回所有贸易中心对的跳跃距离（走高安路线），供 UI 使用。"""
    seen = set()
    result = []
    for a, b in TRADE_HUB_DISTANCES:
        key = tuple(sorted([a, b]))
        if key in seen:
            continue
        seen.add(key)
        result.append({"from": a, "to": b, "jumps": get_distance_jumps(a, b)})
    return result


def get_system_name(system_id: int) -> str:
    """从常驻内存的星门图缓存返回星系英文名。"""
    _load_gate_graph()
    return _GATE_NAMES.get(int(system_id), str(system_id))


_SAFE_SHORTCUT_LOWSEC_PENALTY = 0.35
_VALID_ROUTE_MODES = ("highsec", "safe_shortcut", "shortest")


def _resolve_route_mode(route_mode: str | None, highsec_only: bool = True) -> str:
    """将可选 `route_mode` 与旧版 `highsec_only` 统一归一化为三档之一。"""
    if route_mode:
        mode = str(route_mode).strip().lower()
        if mode in _VALID_ROUTE_MODES:
            return mode
    return "highsec" if highsec_only else "shortest"


def _dijkstra_targets(
    src: int,
    targets: set[int],
    graph: dict[int, set[int]],
    security: dict[int, float],
    *,
    effective_mode: str,
    blocked: set[int],
    whitelist: set[int],
    shortcut_max_kills: int,
    gank_kill_threshold: int,
    kills: dict[int, tuple[int, int]],
    gank_penalty: float,
) -> dict[int, dict[str, Any]]:
    """从 `src` 执行单次带权 Dijkstra，求解到所有 `targets` 的避险路线与低安/高危星系元数据。"""
    results: dict[int, dict[str, Any]] = {}
    empty_base: dict[str, Any] = {
        "jumps": None,
        "path": [],
        "high_risk_systems": [],
        "lowsec_systems": [],
        "route_mode": effective_mode,
    }
    if not targets or not graph:
        for dst in targets:
            results[dst] = dict(empty_base)
        return results

    def passable(sys_id: int) -> bool:
        if sys_id in blocked and sys_id not in targets:
            return False
        if sys_id == src:
            return True
        if effective_mode == "highsec":
            return security.get(sys_id, 0.0) >= HIGHSEC_MIN_SECURITY
        if effective_mode == "safe_shortcut":
            if sys_id in targets:
                return True
            sec_val = security.get(sys_id, 0.0)
            if sec_val >= HIGHSEC_MIN_SECURITY or sys_id in whitelist:
                return True
            if sec_val <= 0.0:
                return False
            ship_k, _pod_k = kills.get(sys_id, (0, 0))
            return ship_k <= shortcut_max_kills
        return True

    valid_targets = set()
    for dst in targets:
        if dst == src:
            results[dst] = {
                "jumps": 0,
                "path": [src],
                "high_risk_systems": [],
                "lowsec_systems": [],
                "route_mode": effective_mode,
            }
        elif effective_mode == "highsec" and security.get(dst, 0.0) < HIGHSEC_MIN_SECURITY:
            results[dst] = dict(empty_base)
        else:
            valid_targets.add(dst)

    if not valid_targets:
        return results

    remaining = set(valid_targets)
    dist: dict[int, float] = {src: 0.0}
    prev: dict[int, int] = {}
    heap: list[tuple[float, int]] = [(0.0, src)]

    while heap and remaining:
        cost, node = heapq.heappop(heap)
        if cost > dist.get(node, float("inf")):
            continue
        if node in remaining:
            remaining.discard(node)
            if not remaining:
                break
        for nxt in graph.get(node, ()):
            if not passable(nxt):
                continue
            step_cost = 1.0
            sec_nxt = security.get(nxt, 0.0)
            if effective_mode == "safe_shortcut" and sec_nxt < HIGHSEC_MIN_SECURITY and nxt != src:
                step_cost += _SAFE_SHORTCUT_LOWSEC_PENALTY
            if nxt not in valid_targets and gank_kill_threshold > 0:
                ship_k, _pod_k = kills.get(nxt, (0, 0))
                if ship_k >= gank_kill_threshold:
                    step_cost += gank_penalty
            ncost = cost + step_cost
            if ncost < dist.get(nxt, float("inf")):
                dist[nxt] = ncost
                prev[nxt] = node
                heapq.heappush(heap, (ncost, nxt))

    for dst in valid_targets:
        if dst not in prev:
            results[dst] = dict(empty_base)
            continue
        path = [dst]
        cur = dst
        while cur != src:
            cur = prev[cur]
            path.append(cur)
        path.reverse()

        high_risk: list[dict[str, Any]] = []
        lowsec: list[dict[str, Any]] = []
        for sid in path:
            ship_k, pod_k = kills.get(sid, (0, 0))
            sec = security.get(sid, 0.0)
            if sec < HIGHSEC_MIN_SECURITY:
                lowsec.append(
                    {
                        "system_id": sid,
                        "name": _GATE_NAMES.get(sid, str(sid)),
                        "security": round(sec, 2),
                        "ship_kills": ship_k,
                        "pod_kills": pod_k,
                        "whitelisted": sid in whitelist,
                    }
                )
            if (gank_kill_threshold > 0 and ship_k >= gank_kill_threshold) or (
                effective_mode != "highsec" and sec < HIGHSEC_MIN_SECURITY
            ):
                high_risk.append(
                    {
                        "system_id": sid,
                        "name": _GATE_NAMES.get(sid, str(sid)),
                        "security": round(sec, 2),
                        "ship_kills": ship_k,
                        "pod_kills": pod_k,
                    }
                )

        results[dst] = {
            "jumps": len(path) - 1,
            "path": path,
            "high_risk_systems": high_risk,
            "lowsec_systems": lowsec,
            "route_mode": effective_mode,
        }
    return results


def compute_safe_route(
    src_sys: int,
    dst_sys: int,
    *,
    highsec_only: bool = True,
    avoid_systems: set[int] | None = None,
    gank_kill_threshold: int = 5,
    kill_map: dict[int, tuple[int, int]] | None = None,
    gank_penalty: float = 50.0,
    route_mode: str | None = None,
    safe_whitelist: set[int] | None = None,
    shortcut_max_kills: int = 1,
) -> dict[str, Any]:
    """带权避险 Dijkstra 路由：支持三档路由模式、白名单、手动黑名单与近 1h 高损星系惩罚绕行。

    返回 `{"jumps": int | None, "path": list[int], "high_risk_systems": list[dict],
    "lowsec_systems": list[dict], "route_mode": str}`。
    """
    effective_mode = _resolve_route_mode(route_mode, highsec_only)
    src = int(src_sys or 0)
    dst = int(dst_sys or 0)
    if not src or not dst:
        return {"jumps": None, "path": [], "high_risk_systems": [], "lowsec_systems": [], "route_mode": effective_mode}
    if src == dst:
        return {"jumps": 0, "path": [src], "high_risk_systems": [], "lowsec_systems": [], "route_mode": effective_mode}

    graph, security = _load_gate_graph()
    if not graph:
        return {"jumps": None, "path": [], "high_risk_systems": [], "lowsec_systems": [], "route_mode": effective_mode}

    blocked = {int(x) for x in (avoid_systems or set())} - {src, dst}
    whitelist = {int(x) for x in (safe_whitelist or set())}
    kills = kill_map or {}

    res_map = _dijkstra_targets(
        src,
        {dst},
        graph,
        security,
        effective_mode=effective_mode,
        blocked=blocked,
        whitelist=whitelist,
        shortcut_max_kills=max(0, int(shortcut_max_kills)),
        gank_kill_threshold=int(gank_kill_threshold),
        kills=kills,
        gank_penalty=float(gank_penalty),
    )
    return res_map[dst]


def plan_multi_courier_route(
    start_system_id: int,
    contracts: list[dict[str, Any]],
    *,
    ship_capacity_m3: float,
    max_collateral_isk: float,
    route_opts: dict[str, Any] | None = None,
    timeout_ms: float = 50.0,
) -> dict[str, Any]:
    """多单快递 Pickup & Delivery 约束 TSP 求解器（先装后卸 + 动态舱容/抵押上限）。

    对 ≤10 单优先运行分枝定界精确求解；超时 `timeout_ms` ms 自动回退至贪心 + 2-opt 可行解。
    """
    t0 = time.perf_counter()
    opts = route_opts or {}
    highsec_only = bool(opts.get("highsec_only", True))
    effective_mode = _resolve_route_mode(opts.get("route_mode"), highsec_only)
    avoid_systems = set(opts.get("avoid_systems") or ())
    whitelist = {int(x) for x in (opts.get("safe_whitelist") or set())}
    shortcut_max_kills = max(0, int(opts.get("shortcut_max_kills", 1)))
    gank_threshold = int(opts.get("gank_kill_threshold", 5))
    kill_map = opts.get("kill_map")

    def _valid_sys_id(val: Any) -> int:
        if val is None or isinstance(val, bool):
            return 0
        try:
            n_val = int(val)
        except (TypeError, ValueError):
            return 0
        return n_val if n_val > 0 else 0

    items = [
        c
        for c in contracts
        if isinstance(c, dict)
        and _valid_sys_id(c.get("start_system_id")) > 0
        and _valid_sys_id(c.get("end_system_id")) > 0
    ][:10]
    n = len(items)
    if n == 0:
        return {
            "steps": [],
            "total_jumps": 0,
            "naive_jumps": 0,
            "saved_jumps": 0,
            "total_reward": 0.0,
            "isk_per_jump": 0.0,
            "peak_volume_m3": 0.0,
            "peak_collateral_isk": 0.0,
            "high_risk_systems": [],
            "lowsec_systems": [],
            "route_mode": effective_mode,
            "highsec_total_jumps": 0 if effective_mode == "highsec" else None,
            "shortcut_saved_jumps": None,
            "solver_mode": "bnb",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "unfeasible": False,
        }

    graph, security = _load_gate_graph()
    blocked_global = {int(x) for x in avoid_systems}
    kills_local = kill_map or {}

    # 预计算涉及的所有星系对安全路线（每起点单次 Dijkstra，全部目标命中即提前终止）
    sys_set: set[int] = {int(start_system_id)}
    for c in items:
        sys_set.add(int(c["start_system_id"]))
        sys_set.add(int(c["end_system_id"]))
    sys_list = sorted(sys_set)
    route_cache: dict[tuple[int, int], dict[str, Any]] = {}

    for src in sys_list:
        targets = set(sys_list) - {src}
        route_cache[(src, src)] = {
            "jumps": 0,
            "path": [src],
            "high_risk_systems": [],
            "lowsec_systems": [],
            "route_mode": effective_mode,
        }
        non_blocked_targets = targets - blocked_global
        if non_blocked_targets:
            res_map = _dijkstra_targets(
                src,
                non_blocked_targets,
                graph,
                security,
                effective_mode=effective_mode,
                blocked=blocked_global,
                whitelist=whitelist,
                shortcut_max_kills=shortcut_max_kills,
                gank_kill_threshold=gank_threshold,
                kills=kills_local,
                gank_penalty=50.0,
            )
            for dst, rinfo in res_map.items():
                route_cache[(src, dst)] = rinfo
        for b_dst in targets & blocked_global:
            res_map = _dijkstra_targets(
                src,
                {b_dst},
                graph,
                security,
                effective_mode=effective_mode,
                blocked=blocked_global,
                whitelist=whitelist,
                shortcut_max_kills=shortcut_max_kills,
                gank_kill_threshold=gank_threshold,
                kills=kills_local,
                gank_penalty=50.0,
            )
            route_cache[(src, b_dst)] = res_map[b_dst]

    def _get_route(a: int, b: int) -> dict[str, Any]:
        return route_cache.get(
            (a, b),
            {
                "jumps": 0 if a == b else None,
                "path": [a] if a == b else [],
                "high_risk_systems": [],
                "lowsec_systems": [],
                "route_mode": effective_mode,
            },
        )

    # 检查单笔可行性与计算朴素顺序总跳数
    naive_jumps = 0
    cur_sys = int(start_system_id)
    for c in items:
        s_sys = int(c["start_system_id"])
        e_sys = int(c["end_system_id"])
        r1 = _get_route(cur_sys, s_sys)
        r2 = _get_route(s_sys, e_sys)
        if r1["jumps"] is None or r2["jumps"] is None:
            return {
                "steps": [],
                "total_jumps": 0,
                "naive_jumps": 0,
                "saved_jumps": 0,
                "total_reward": sum(float(x.get("reward") or 0.0) for x in items),
                "isk_per_jump": 0.0,
                "peak_volume_m3": 0.0,
                "peak_collateral_isk": 0.0,
                "high_risk_systems": [],
                "lowsec_systems": [],
                "route_mode": effective_mode,
                "highsec_total_jumps": None,
                "shortcut_saved_jumps": None,
                "solver_mode": "unfeasible",
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "unfeasible": True,
                "reason": f"合同 #{c.get('contract_id')} 在当前避险条件下不可达",
            }
        naive_jumps += int(r1["jumps"]) + int(r2["jumps"])
        cur_sys = e_sys

    # 每个动作表示为 (contract_idx, is_pickup)
    def _eval_seq(seq: list[tuple[int, bool]]) -> int | None:
        pos = int(start_system_id)
        total = 0
        for idx, is_p in seq:
            nxt = int(items[idx]["start_system_id" if is_p else "end_system_id"])
            rj = _get_route(pos, nxt)["jumps"]
            if rj is None:
                return None
            total += int(rj)
            pos = nxt
        return total

    def _feasible_seq(seq: list[tuple[int, bool]]) -> bool:
        vol = 0.0
        col = 0.0
        picked: set[int] = set()
        for idx, is_p in seq:
            c = items[idx]
            if is_p:
                if idx in picked:
                    return False
                picked.add(idx)
                vol += float(c.get("volume") or 0.0)
                col += float(c.get("collateral") or 0.0)
                if vol > ship_capacity_m3 + 1e-6 or col > max_collateral_isk + 1e-6:
                    return False
            else:
                if idx not in picked:
                    return False
                vol -= float(c.get("volume") or 0.0)
                col -= float(c.get("collateral") or 0.0)
        return True

    # 先构建贪心可行解作为初始上界
    greedy_seq: list[tuple[int, bool]] = []
    picked_mask = 0
    done_mask = 0
    g_vol = 0.0
    g_col = 0.0
    g_pos = int(start_system_id)
    while done_mask != (1 << n) - 1:
        best_act: tuple[int, bool] | None = None
        best_d = float("inf")
        for i in range(n):
            bit = 1 << i
            c = items[i]
            if not (picked_mask & bit):
                nv = g_vol + float(c.get("volume") or 0.0)
                nc = g_col + float(c.get("collateral") or 0.0)
                if nv <= ship_capacity_m3 + 1e-6 and nc <= max_collateral_isk + 1e-6:
                    d = _get_route(g_pos, int(c["start_system_id"]))["jumps"]
                    if d is not None and d < best_d:
                        best_d = d
                        best_act = (i, True)
            elif not (done_mask & bit):
                d = _get_route(g_pos, int(c["end_system_id"]))["jumps"]
                if d is not None and d < best_d:
                    best_d = d
                    best_act = (i, False)
        if best_act is None:
            break
        i, is_p = best_act
        bit = 1 << i
        c = items[i]
        if is_p:
            picked_mask |= bit
            g_vol += float(c.get("volume") or 0.0)
            g_col += float(c.get("collateral") or 0.0)
            g_pos = int(c["start_system_id"])
        else:
            done_mask |= bit
            g_vol = max(0.0, g_vol - float(c.get("volume") or 0.0))
            g_col = max(0.0, g_col - float(c.get("collateral") or 0.0))
            g_pos = int(c["end_system_id"])
        greedy_seq.append(best_act)

    if len(greedy_seq) != 2 * n:
        return {
            "steps": [],
            "total_jumps": 0,
            "naive_jumps": naive_jumps,
            "saved_jumps": 0,
            "total_reward": sum(float(x.get("reward") or 0.0) for x in items),
            "isk_per_jump": 0.0,
            "peak_volume_m3": 0.0,
            "peak_collateral_isk": 0.0,
            "high_risk_systems": [],
            "lowsec_systems": [],
            "route_mode": effective_mode,
            "highsec_total_jumps": None,
            "shortcut_saved_jumps": None,
            "solver_mode": "unfeasible",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "unfeasible": True,
            "reason": "当前船型容量或安全抵押上限无法同时满足所选合同约束",
        }

    best_seq = greedy_seq
    eval_cost = _eval_seq(best_seq)
    assert eval_cost is not None
    best_cost: int = eval_cost

    # 对贪心解做轻量 2-opt 改进（严格受硬截止时间约束）
    hard_deadline = t0 + max(5.0, timeout_ms - 2.0) / 1000.0

    def _two_opt(seq: list[tuple[int, bool]], cost: int) -> tuple[list[tuple[int, bool]], int]:
        improved = True
        cur_seq = seq[:]
        cur_cost = cost
        while improved and time.perf_counter() < hard_deadline:
            improved = False
            for a in range(len(cur_seq) - 1):
                if time.perf_counter() >= hard_deadline:
                    break
                for b in range(a + 1, len(cur_seq)):
                    cand = cur_seq[:a] + list(reversed(cur_seq[a : b + 1])) + cur_seq[b + 1 :]
                    if not _feasible_seq(cand):
                        continue
                    cc = _eval_seq(cand)
                    if cc is not None and cc < cur_cost:
                        cur_seq, cur_cost = cand, cc
                        improved = True
                        break
                if improved:
                    break
        return cur_seq, cur_cost

    # 分枝定界（严格受 timeout_ms 限制，预留 8ms 收尾余量）
    deadline = t0 + max(5.0, timeout_ms - 8.0) / 1000.0
    timed_out = False
    solver_mode = "bnb"
    if n <= 8:
        cur_seq: list[tuple[int, bool]] = []
        full_mask = (1 << n) - 1

        def _dfs(pos: int, cost: int, pmask: int, dmask: int, vol: float, col: float) -> None:
            nonlocal best_cost, best_seq, timed_out
            if cost >= best_cost:
                return
            if time.perf_counter() >= deadline:
                timed_out = True
                return
            if dmask == full_mask:
                best_cost = cost
                best_seq = cur_seq[:]
                return
            # 按到当前点的距离升序枚举以加速剪枝
            cands: list[tuple[int, int, bool, int]] = []
            for i in range(n):
                bit = 1 << i
                c = items[i]
                if not (pmask & bit):
                    nv = vol + float(c.get("volume") or 0.0)
                    nc = col + float(c.get("collateral") or 0.0)
                    if nv <= ship_capacity_m3 + 1e-6 and nc <= max_collateral_isk + 1e-6:
                        nxt = int(c["start_system_id"])
                        rj = _get_route(pos, nxt)["jumps"]
                        if rj is not None:
                            cands.append((int(rj), i, True, nxt))
                elif not (dmask & bit):
                    nxt = int(c["end_system_id"])
                    rj = _get_route(pos, nxt)["jumps"]
                    if rj is not None:
                        cands.append((int(rj), i, False, nxt))
            cands.sort(key=lambda x: x[0])
            for d, i, is_p, nxt in cands:
                if cost + d >= best_cost:
                    break
                bit = 1 << i
                c = items[i]
                cur_seq.append((i, is_p))
                if is_p:
                    _dfs(
                        nxt,
                        cost + d,
                        pmask | bit,
                        dmask,
                        vol + float(c.get("volume") or 0.0),
                        col + float(c.get("collateral") or 0.0),
                    )
                else:
                    _dfs(
                        nxt,
                        cost + d,
                        pmask,
                        dmask | bit,
                        max(0.0, vol - float(c.get("volume") or 0.0)),
                        max(0.0, col - float(c.get("collateral") or 0.0)),
                    )
                cur_seq.pop()
                if timed_out:
                    return

        _dfs(int(start_system_id), 0, 0, 0, 0.0, 0.0)
        if timed_out:
            solver_mode = "greedy_2opt"
            best_seq, best_cost = _two_opt(best_seq, best_cost)
    else:
        solver_mode = "greedy_2opt"
        best_seq, best_cost = _two_opt(best_seq, best_cost)

    # 展开逐步装卸清单
    steps: list[dict[str, Any]] = []
    pos = int(start_system_id)
    vol = 0.0
    col = 0.0
    peak_vol = 0.0
    peak_col = 0.0
    risk_seen: dict[int, dict[str, Any]] = {}
    lowsec_seen: dict[int, dict[str, Any]] = {}
    for seq_idx, (i, is_p) in enumerate(best_seq, start=1):
        c = items[i]
        target_sys = int(c["start_system_id" if is_p else "end_system_id"])
        rinfo = _get_route(pos, target_sys)
        seg_jumps = int(rinfo["jumps"] or 0)
        for hr_item in rinfo["high_risk_systems"]:
            risk_seen[int(hr_item["system_id"])] = hr_item
        for ls_item in rinfo.get("lowsec_systems") or []:
            lowsec_seen[int(ls_item["system_id"])] = ls_item
        if is_p:
            vol += float(c.get("volume") or 0.0)
            col += float(c.get("collateral") or 0.0)
        else:
            vol = max(0.0, vol - float(c.get("volume") or 0.0))
            col = max(0.0, col - float(c.get("collateral") or 0.0))
        peak_vol = max(peak_vol, vol)
        peak_col = max(peak_col, col)
        steps.append(
            {
                "step": seq_idx,
                "action": "pickup" if is_p else "delivery",
                "contract_id": c.get("contract_id"),
                "system_id": target_sys,
                "system_name": _GATE_NAMES.get(target_sys, str(target_sys)),
                "location_id": c.get("start_location_id" if is_p else "end_location_id"),
                "segment_jumps": seg_jumps,
                "cargo_volume_m3": round(vol, 2),
                "cargo_collateral_isk": round(col, 0),
                "reward": float(c.get("reward") or 0.0) if not is_p else 0.0,
                "high_risk_systems": rinfo["high_risk_systems"],
                "lowsec_systems": rinfo.get("lowsec_systems") or [],
            }
        )
        pos = target_sys

    highsec_total_jumps: int | None = None
    shortcut_saved_jumps: int | None = None
    if effective_mode == "highsec":
        highsec_total_jumps = best_cost
    elif effective_mode == "safe_shortcut":
        hs_sum = 0
        hs_pos = int(start_system_id)
        hs_ok = True
        for i, is_p in best_seq:
            nxt = int(items[i]["start_system_id" if is_p else "end_system_id"])
            hs_r = compute_safe_route(
                hs_pos,
                nxt,
                route_mode="highsec",
                avoid_systems=blocked_global,
                gank_kill_threshold=gank_threshold,
                kill_map=kills_local,
            )
            if hs_r["jumps"] is None:
                hs_ok = False
                break
            hs_sum += int(hs_r["jumps"])
            hs_pos = nxt
        if hs_ok:
            highsec_total_jumps = hs_sum
            shortcut_saved_jumps = max(0, hs_sum - best_cost)

    total_reward = sum(float(x.get("reward") or 0.0) for x in items)
    return {
        "steps": steps,
        "total_jumps": best_cost,
        "naive_jumps": naive_jumps,
        "saved_jumps": max(0, naive_jumps - best_cost),
        "total_reward": round(total_reward, 0),
        "isk_per_jump": round(total_reward / max(1, best_cost), 0),
        "peak_volume_m3": round(peak_vol, 2),
        "peak_collateral_isk": round(peak_col, 0),
        "high_risk_systems": list(risk_seen.values()),
        "lowsec_systems": list(lowsec_seen.values()),
        "route_mode": effective_mode,
        "highsec_total_jumps": highsec_total_jumps,
        "shortcut_saved_jumps": shortcut_saved_jumps,
        "solver_mode": solver_mode,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "unfeasible": False,
    }


def _format_isk_short(amount: float) -> str:
    """将 ISK 金额格式化为紧凑中文摘要字符串。"""
    val = float(amount or 0.0)
    if val >= 1_000_000_000:
        return f"{val / 1_000_000_000:.2f}B"
    if val >= 1_000_000:
        return f"{val / 1_000_000:.1f}M"
    if val >= 1_000:
        return f"{val / 1_000:.0f}K"
    return f"{val:.0f}"


def recommend_courier_chains(
    start_system_id: int,
    candidates: list[dict[str, Any]],
    *,
    ship_capacity_m3: float,
    max_collateral_isk: float,
    route_opts: dict[str, Any] | None = None,
    anchor_contract_id: int | None = None,
    max_chains: int = 5,
    max_contracts_per_chain: int = 8,
    dest_system_id: int = 0,
    strategy: str = "balanced",
    max_total_jumps: int = 0,
    max_detour_jumps: int = 5,
    min_reward_isk: float = 0.0,
    min_isk_per_jump: float = 0.0,
) -> dict[str, Any]:
    """智能派单与主单找顺路推荐器。

    - 若指定 `anchor_contract_id`：锁定主单并评估其他候选加入后的边际跳数与 `marginal_isk_per_jump`；
    - 若指定 `dest_system_id > 0`：沿 `start_system_id -> dest_system_id` 主干线筛选沿途合同并计入收尾跳数；
    - 否则从 `start_system_id` 出发，取综合 `ISK/跳` 最高的种子并贪心扩展顺路/返程单。
    """
    opts = dict(route_opts or {})
    start_sys = int(start_system_id)
    dest_sys = int(dest_system_id or 0)
    cap = float(ship_capacity_m3)
    col_cap = float(max_collateral_isk)
    effective_mode = _resolve_route_mode(opts.get("route_mode"), bool(opts.get("highsec_only", True)))
    avoid_set = set(opts.get("avoid_systems") or ())
    whitelist = {int(x) for x in (opts.get("safe_whitelist") or set())}
    shortcut_max_kills = max(0, int(opts.get("shortcut_max_kills", 1)))
    gank_threshold = int(opts.get("gank_kill_threshold", 5))
    kill_map = opts.get("kill_map") or {}
    strategy_norm = str(strategy or "balanced").strip().lower()
    if strategy_norm not in ("balanced", "corridor", "roundtrip", "quick"):
        strategy_norm = "balanced"
    is_corridor = dest_sys > 0
    max_jumps_limit = max(0, int(max_total_jumps or 0))
    detour_limit = max(0, int(max_detour_jumps if max_detour_jumps is not None else 5))
    min_reward = max(0.0, float(min_reward_isk or 0.0))
    min_ipj = max(0.0, float(min_isk_per_jump or 0.0))

    valid: list[dict[str, Any]] = []
    for c in candidates:
        if not isinstance(c, dict):
            continue
        s_sys = int(c.get("start_system_id") or 0)
        e_sys = int(c.get("end_system_id") or 0)
        vol = float(c.get("volume") or 0.0)
        col = float(c.get("collateral") or 0.0)
        reward = float(c.get("reward") or 0.0)
        if not s_sys or not e_sys:
            continue
        if vol > cap + 1e-6 or col > col_cap + 1e-6:
            continue
        if min_reward > 0 and reward < min_reward:
            continue
        raw_ipj = float(c.get("isk_per_jump") or 0.0)
        if min_ipj > 0 and raw_ipj < min_ipj:
            continue
        valid.append(c)

    def _pair_jumps(
        a: int,
        b: int,
        cache: dict[tuple[int, int], int | None],
        *,
        mode_override: str | None = None,
    ) -> int | None:
        key = (a, b)
        if key not in cache:
            cache[key] = compute_safe_route(
                a,
                b,
                route_mode=mode_override or effective_mode,
                avoid_systems=avoid_set,
                gank_kill_threshold=gank_threshold,
                kill_map=kill_map,
                safe_whitelist=whitelist,
                shortcut_max_kills=shortcut_max_kills,
            )["jumps"]
        return cache[key]

    jcache: dict[tuple[int, int], int | None] = {}
    hs_jcache: dict[tuple[int, int], int | None] = {}

    if anchor_contract_id is not None:
        aid = int(anchor_contract_id)
        anchor = next((c for c in valid if int(c.get("contract_id") or 0) == aid), None)
        if anchor is None:
            anchor = next(
                (c for c in candidates if isinstance(c, dict) and int(c.get("contract_id") or 0) == aid), None
            )
        if anchor is None:
            return {
                "mode": "anchor",
                "anchor_contract_id": aid,
                "base_plan": None,
                "nearby_additions": [],
                "error": f"未在候选中找到主单 #{aid}",
            }
        base_plan = plan_multi_courier_route(
            start_sys,
            [anchor],
            ship_capacity_m3=cap,
            max_collateral_isk=col_cap,
            route_opts=opts,
            timeout_ms=40.0,
        )
        if base_plan.get("unfeasible"):
            return {
                "mode": "anchor",
                "anchor_contract_id": aid,
                "base_plan": base_plan,
                "nearby_additions": [],
            }
        base_jumps = int(base_plan["total_jumps"])
        others = [c for c in valid if int(c.get("contract_id") or 0) != aid]
        a_start = int(anchor["start_system_id"])
        a_end = int(anchor["end_system_id"])
        # 先按起终点距离+报酬做初筛取前 40 笔做精确 TSP 评估
        others.sort(
            key=lambda x: (
                min(
                    ja if (ja := _pair_jumps(a_start, int(x["start_system_id"]), jcache)) is not None else 999,
                    jb if (jb := _pair_jumps(a_end, int(x["start_system_id"]), jcache)) is not None else 999,
                ),
                -float(x.get("reward") or 0.0),
            )
        )
        additions: list[dict[str, Any]] = []
        for c in others[:40]:
            new_plan = plan_multi_courier_route(
                start_sys,
                [anchor, c],
                ship_capacity_m3=cap,
                max_collateral_isk=col_cap,
                route_opts=opts,
                timeout_ms=25.0,
            )
            if new_plan.get("unfeasible"):
                continue
            extra_jumps = max(0, int(new_plan["total_jumps"]) - base_jumps)
            reward = float(c.get("reward") or 0.0)
            marginal_ipj = round(reward / max(1, extra_jumps), 0)
            additions.append(
                {
                    "contract_id": int(c.get("contract_id") or 0),
                    "start_system_name": str(c.get("start_system_name") or get_system_name(int(c["start_system_id"]))),
                    "end_system_name": str(c.get("end_system_name") or get_system_name(int(c["end_system_id"]))),
                    "reward": reward,
                    "volume": float(c.get("volume") or 0.0),
                    "collateral": float(c.get("collateral") or 0.0),
                    "extra_jumps": extra_jumps,
                    "marginal_isk_per_jump": marginal_ipj,
                    "risk_flags": list(c.get("risk_flags") or []),
                }
            )
        additions.sort(key=lambda x: (x["marginal_isk_per_jump"], x["reward"]), reverse=True)
        return {
            "mode": "anchor",
            "anchor_contract_id": aid,
            "base_plan": base_plan,
            "nearby_additions": additions[:20],
        }

    # 一键智能派单模式
    corridor_base_jumps: int | None = None
    corridor_hs_base_jumps: int | None = None
    if is_corridor:
        base_route = compute_safe_route(
            start_sys,
            dest_sys,
            route_mode=effective_mode,
            avoid_systems=avoid_set,
            gank_kill_threshold=gank_threshold,
            kill_map=kill_map,
            safe_whitelist=whitelist,
            shortcut_max_kills=shortcut_max_kills,
        )
        corridor_base_jumps = base_route["jumps"]
        jcache[(start_sys, dest_sys)] = corridor_base_jumps
        if effective_mode == "highsec":
            corridor_hs_base_jumps = corridor_base_jumps
        elif effective_mode == "safe_shortcut" and corridor_base_jumps is not None:
            corridor_hs_base_jumps = _pair_jumps(start_sys, dest_sys, hs_jcache, mode_override="highsec")

    detour_by_cid: dict[int, int] = {}
    pool_source: list[dict[str, Any]] = valid
    if is_corridor and corridor_base_jumps is not None:
        core_pool: list[dict[str, Any]] = []
        for c in valid:
            s_sys = int(c["start_system_id"])
            e_sys = int(c["end_system_id"])
            d_s = _pair_jumps(start_sys, s_sys, jcache)
            d_m = _pair_jumps(s_sys, e_sys, jcache)
            d_e = _pair_jumps(e_sys, dest_sys, jcache)
            if d_s is None or d_m is None or d_e is None:
                continue
            detour_j = d_s + d_m + d_e - corridor_base_jumps
            cid = int(c.get("contract_id") or 0)
            detour_by_cid[cid] = max(0, detour_j)
            if detour_j <= detour_limit:
                core_pool.append(c)
        if core_pool:
            pool_source = core_pool

    pool = sorted(
        pool_source,
        key=lambda x: (
            (detour_by_cid.get(int(x.get("contract_id") or 0), 999) if is_corridor else 0),
            -float(x.get("isk_per_jump") or (float(x.get("reward") or 0.0) / max(1, int(x.get("jumps") or 1)))),
            -float(x.get("reward") or 0.0),
        ),
    )[:40]

    scored_seeds: list[tuple[float, int, dict[str, Any]]] = []
    for c in pool:
        s_sys = int(c["start_system_id"])
        e_sys = int(c["end_system_id"])
        app_j = _pair_jumps(start_sys, s_sys, jcache)
        del_j = _pair_jumps(s_sys, e_sys, jcache)
        if app_j is None or del_j is None:
            continue
        reward = float(c.get("reward") or 0.0)
        tail_j = 0
        if is_corridor:
            t_j = _pair_jumps(e_sys, dest_sys, jcache)
            if t_j is None:
                continue
            tail_j = int(t_j)
        total_j = app_j + del_j + tail_j
        if max_jumps_limit > 0 and total_j > max_jumps_limit:
            continue
        score_ipj = reward / max(1, total_j)
        if is_corridor and corridor_base_jumps is not None:
            detour_j = max(0, total_j - corridor_base_jumps)
            score_ipj = reward / max(1, detour_j + 1)
        elif strategy_norm == "roundtrip":
            ret_d = _pair_jumps(e_sys, start_sys, jcache)
            if ret_d is not None and ret_d <= 5:
                score_ipj *= 1.5
        elif strategy_norm == "quick" and total_j <= 15:
            score_ipj *= 1.25
        scored_seeds.append((score_ipj, app_j, c))

    scored_seeds.sort(key=lambda x: x[0], reverse=True)
    seed_items = scored_seeds[:10]

    seen_sets: set[frozenset[int]] = set()
    chains: list[dict[str, Any]] = []
    max_per_chain = max(1, min(int(max_contracts_per_chain), 10))

    start_name = get_system_name(start_sys)
    dest_name = get_system_name(dest_sys) if is_corridor else ""

    for seed_idx, (_seed_ipj, _seed_app, seed) in enumerate(seed_items, start=1):
        chosen: list[dict[str, Any]] = [seed]
        chosen_ids: set[int] = {int(seed.get("contract_id") or 0)}
        cur_plan = plan_multi_courier_route(
            start_sys,
            chosen,
            ship_capacity_m3=cap,
            max_collateral_isk=col_cap,
            route_opts=opts,
            timeout_ms=25.0,
        )
        if cur_plan.get("unfeasible"):
            continue
        if is_corridor:
            cur_steps = cur_plan.get("steps") or []
            cur_last = int(cur_steps[-1]["system_id"]) if cur_steps else int(chosen[-1]["end_system_id"])
            cur_tail = _pair_jumps(cur_last, dest_sys, jcache)
            if cur_tail is None:
                continue
            cur_eff_total = int(cur_plan["total_jumps"]) + int(cur_tail)
            cur_ipj = float(cur_plan["total_reward"]) / max(1, cur_eff_total)
        else:
            cur_ipj = float(cur_plan["isk_per_jump"])

        while len(chosen) < max_per_chain:
            end_systems = {int(x["end_system_id"]) for x in chosen} | {int(x["start_system_id"]) for x in chosen}
            rem = [c for c in pool if int(c.get("contract_id") or 0) not in chosen_ids]
            if not rem:
                break
            rem.sort(
                key=lambda x: (
                    (detour_by_cid.get(int(x.get("contract_id") or 0), 999) if is_corridor else 0),
                    min(
                        j if (j := _pair_jumps(es, int(x["start_system_id"]), jcache)) is not None else 999
                        for es in end_systems
                    ),
                    -float(x.get("reward") or 0.0),
                )
            )
            best_next: dict[str, Any] | None = None
            best_plan: dict[str, Any] | None = None
            best_eff_ipj = 0.0
            best_score = -1.0
            for cand in rem[:12]:
                trial_plan = plan_multi_courier_route(
                    start_sys,
                    [*chosen, cand],
                    ship_capacity_m3=cap,
                    max_collateral_isk=col_cap,
                    route_opts=opts,
                    timeout_ms=20.0,
                )
                if trial_plan.get("unfeasible"):
                    continue
                if is_corridor:
                    t_steps = trial_plan.get("steps") or []
                    t_last = int(t_steps[-1]["system_id"]) if t_steps else int(cand["end_system_id"])
                    t_tail = _pair_jumps(t_last, dest_sys, jcache)
                    if t_tail is None:
                        continue
                    t_total = int(trial_plan["total_jumps"]) + int(t_tail)
                    if max_jumps_limit > 0 and t_total > max_jumps_limit:
                        continue
                    if corridor_base_jumps is not None and (t_total - corridor_base_jumps) > detour_limit:
                        continue
                    trial_ipj = float(trial_plan["total_reward"]) / max(1, t_total)
                    score = trial_ipj
                else:
                    t_total = int(trial_plan["total_jumps"])
                    if max_jumps_limit > 0 and t_total > max_jumps_limit:
                        continue
                    trial_ipj = float(trial_plan["isk_per_jump"])
                    ret_dist = _pair_jumps(int(cand["end_system_id"]), start_sys, jcache)
                    if strategy_norm == "roundtrip":
                        bonus = 1.6 if (ret_dist is not None and ret_dist <= 5) else 1.0
                    else:
                        bonus = 1.15 if (ret_dist is not None and ret_dist <= 5) else 1.0
                    score = trial_ipj * bonus
                    if strategy_norm == "quick" and t_total > 15:
                        score *= 0.75
                # 至少维持 85% 原效率才吸收顺路单，防止被低效单拖垮
                if trial_ipj >= cur_ipj * 0.85 and score > best_score:
                    best_score = score
                    best_eff_ipj = trial_ipj
                    best_next = cand
                    best_plan = trial_plan
            if best_next is None or best_plan is None:
                break
            chosen.append(best_next)
            chosen_ids.add(int(best_next.get("contract_id") or 0))
            cur_plan = best_plan
            cur_ipj = best_eff_ipj

        key_set = frozenset(chosen_ids)
        if key_set in seen_sets:
            continue
        seen_sets.add(key_set)

        final_plan = plan_multi_courier_route(
            start_sys,
            chosen,
            ship_capacity_m3=cap,
            max_collateral_isk=col_cap,
            route_opts=opts,
            timeout_ms=50.0,
        )
        if final_plan.get("unfeasible"):
            continue
        steps = final_plan.get("steps") or []
        first_pickup_sys = int(steps[0]["system_id"]) if steps else int(chosen[0]["start_system_id"])
        last_delivery_sys = int(steps[-1]["system_id"]) if steps else int(chosen[-1]["end_system_id"])
        approach_j = _pair_jumps(start_sys, first_pickup_sys, jcache) or 0
        back_dist = _pair_jumps(last_delivery_sys, start_sys, jcache)
        chain_type = "roundtrip" if (back_dist is not None and back_dist <= 5) else "oneway"

        total_jumps = int(final_plan["total_jumps"])
        highsec_total_jumps = final_plan.get("highsec_total_jumps")
        shortcut_saved_jumps = final_plan.get("shortcut_saved_jumps")
        out_corridor_base: int | None = None
        out_corridor_detour: int | None = None

        if is_corridor:
            tail_j_opt = _pair_jumps(last_delivery_sys, dest_sys, jcache)
            if tail_j_opt is None:
                continue
            tail_jumps = int(tail_j_opt)
            total_jumps += tail_jumps
            out_corridor_base = corridor_base_jumps
            out_corridor_detour = max(0, total_jumps - corridor_base_jumps) if corridor_base_jumps is not None else None
            if highsec_total_jumps is not None:
                if effective_mode == "highsec":
                    highsec_total_jumps = int(highsec_total_jumps) + tail_jumps
                elif effective_mode == "safe_shortcut":
                    hs_tail = _pair_jumps(last_delivery_sys, dest_sys, hs_jcache, mode_override="highsec")
                    if hs_tail is not None:
                        highsec_total_jumps = int(highsec_total_jumps) + int(hs_tail)
                        shortcut_saved_jumps = max(0, int(highsec_total_jumps) - total_jumps)
                    else:
                        highsec_total_jumps = None
                        shortcut_saved_jumps = None
            elif effective_mode == "safe_shortcut" and corridor_hs_base_jumps is not None:
                shortcut_saved_jumps = None

        if max_jumps_limit > 0 and total_jumps > max_jumps_limit:
            continue

        total_reward = float(final_plan["total_reward"])
        isk_per_jump = round(total_reward / max(1, total_jumps), 0)

        if is_corridor:
            strategy_label = "沿途带货"
        elif chain_type == "roundtrip":
            strategy_label = "往返闭环"
        elif strategy_norm == "quick":
            strategy_label = "短途快跑"
        else:
            strategy_label = "顺路拼单"

        reward_str = _format_isk_short(total_reward)
        detail_parts: list[str] = []
        if is_corridor and out_corridor_detour is not None:
            detail_parts.append(f"绕 {out_corridor_detour} 跳")
        if shortcut_saved_jumps is not None and int(shortcut_saved_jumps) > 0:
            detail_parts.append(f"省 {int(shortcut_saved_jumps)} 跳")
        detail_suffix = f"（{'，'.join(detail_parts)}）" if detail_parts else ""
        if is_corridor:
            summary = f"{start_name} → {dest_name} · {strategy_label} {len(chosen)} 单 · 赚 {reward_str} · 走 {total_jumps} 跳{detail_suffix}"
        else:
            summary = f"{start_name} · {strategy_label} {len(chosen)} 单 · 赚 {reward_str} · 走 {total_jumps} 跳{detail_suffix}"

        chains.append(
            {
                "chain_id": f"chain-{seed_idx}",
                "chain_type": chain_type,
                "strategy_label": strategy_label,
                "corridor_base_jumps": out_corridor_base,
                "corridor_detour_jumps": out_corridor_detour,
                "summary": summary,
                "contract_ids": [int(x.get("contract_id") or 0) for x in chosen],
                "contracts": chosen,
                "approach_jumps": approach_j,
                "total_jumps": total_jumps,
                "highsec_total_jumps": highsec_total_jumps,
                "shortcut_saved_jumps": shortcut_saved_jumps,
                "total_reward": total_reward,
                "isk_per_jump": isk_per_jump,
                "peak_volume_m3": final_plan["peak_volume_m3"],
                "peak_collateral_isk": final_plan["peak_collateral_isk"],
                "lowsec_systems": final_plan.get("lowsec_systems") or [],
                "steps": steps,
                "solver_mode": final_plan["solver_mode"],
            }
        )

    if strategy_norm == "quick":
        short_chains = [x for x in chains if int(x["total_jumps"]) <= 15]
        if short_chains:
            short_chains.sort(key=lambda x: (float(x["isk_per_jump"]), float(x["total_reward"])), reverse=True)
            other_chains = [x for x in chains if int(x["total_jumps"]) > 15]
            other_chains.sort(
                key=lambda x: float(x["isk_per_jump"]) / max(1.0, float(x["total_jumps"]) ** 0.25),
                reverse=True,
            )
            chains = short_chains + other_chains
        else:
            chains.sort(
                key=lambda x: float(x["isk_per_jump"]) / max(1.0, float(x["total_jumps"]) ** 0.25),
                reverse=True,
            )
    elif strategy_norm == "roundtrip":
        chains.sort(
            key=lambda x: (
                float(x["isk_per_jump"]) * (1.5 if x.get("chain_type") == "roundtrip" else 1.0),
                float(x["total_reward"]),
            ),
            reverse=True,
        )
    else:
        chains.sort(key=lambda x: (float(x["isk_per_jump"]), float(x["total_reward"])), reverse=True)

    return {
        "mode": "smart",
        "start_system_id": start_sys,
        "dest_system_id": dest_sys or None,
        "strategy": strategy_norm,
        "chains": chains[: max(1, int(max_chains))],
    }
