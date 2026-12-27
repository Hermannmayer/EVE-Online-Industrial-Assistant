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


def compute_safe_route(
    src_sys: int,
    dst_sys: int,
    *,
    highsec_only: bool = True,
    avoid_systems: set[int] | None = None,
    gank_kill_threshold: int = 5,
    kill_map: dict[int, tuple[int, int]] | None = None,
    gank_penalty: float = 50.0,
) -> dict[str, Any]:
    """带权避险 Dijkstra 路由：支持高安约束、手动黑名单与近 1h 高损星系惩罚绕行。

    返回 `{"jumps": int | None, "path": list[int], "high_risk_systems": list[dict]}`。
    """
    src = int(src_sys or 0)
    dst = int(dst_sys or 0)
    if not src or not dst:
        return {"jumps": None, "path": [], "high_risk_systems": []}
    if src == dst:
        return {"jumps": 0, "path": [src], "high_risk_systems": []}

    graph, security = _load_gate_graph()
    if not graph:
        return {"jumps": None, "path": [], "high_risk_systems": []}

    blocked = {int(x) for x in (avoid_systems or set())} - {src, dst}
    kills = kill_map or {}

    def passable(sys_id: int) -> bool:
        if sys_id in blocked:
            return False
        return not highsec_only or security.get(sys_id, 0.0) >= HIGHSEC_MIN_SECURITY

    if not passable(dst):
        return {"jumps": None, "path": [], "high_risk_systems": []}

    # (weighted_cost, hops, node)
    dist: dict[int, float] = {src: 0.0}
    prev: dict[int, int] = {}
    heap: list[tuple[float, int, int]] = [(0.0, 0, src)]
    found = False

    while heap:
        cost, hops, node = heapq.heappop(heap)
        if cost > dist.get(node, float("inf")):
            continue
        if node == dst:
            found = True
            break
        for nxt in graph.get(node, ()):
            if not passable(nxt):
                continue
            step_cost = 1.0
            if nxt != dst and gank_kill_threshold > 0:
                ship_k, _pod_k = kills.get(nxt, (0, 0))
                if ship_k >= gank_kill_threshold:
                    step_cost += gank_penalty
            ncost = cost + step_cost
            if ncost < dist.get(nxt, float("inf")):
                dist[nxt] = ncost
                prev[nxt] = node
                heapq.heappush(heap, (ncost, hops + 1, nxt))

    if not found:
        return {"jumps": None, "path": [], "high_risk_systems": []}

    path: list[int] = [dst]
    cur = dst
    while cur != src:
        cur = prev[cur]
        path.append(cur)
    path.reverse()

    high_risk: list[dict[str, Any]] = []
    for sid in path:
        ship_k, pod_k = kills.get(sid, (0, 0))
        sec = security.get(sid, 0.0)
        if (gank_kill_threshold > 0 and ship_k >= gank_kill_threshold) or (
            not highsec_only and sec < HIGHSEC_MIN_SECURITY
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

    return {"jumps": len(path) - 1, "path": path, "high_risk_systems": high_risk}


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
    avoid_systems = set(opts.get("avoid_systems") or ())
    gank_threshold = int(opts.get("gank_kill_threshold", 5))
    kill_map = opts.get("kill_map")

    items = contracts[:10]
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
            "solver_mode": "bnb",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "unfeasible": False,
        }

    _load_gate_graph()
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
        route_cache[(src, src)] = {"jumps": 0, "path": [src], "high_risk_systems": []}
        targets = set(sys_list) - {src}
        if not targets or not graph:
            continue
        remaining = set(targets)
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
                if nxt in blocked_global and nxt not in targets:
                    continue
                if highsec_only and security.get(nxt, 0.0) < HIGHSEC_MIN_SECURITY:
                    continue
                step_cost = 1.0
                if nxt not in targets and gank_threshold > 0:
                    ship_k, _pod_k = kills_local.get(nxt, (0, 0))
                    if ship_k >= gank_threshold:
                        step_cost += 50.0
                ncost = cost + step_cost
                if ncost < dist.get(nxt, float("inf")):
                    dist[nxt] = ncost
                    prev[nxt] = node
                    heapq.heappush(heap, (ncost, nxt))
        for dst in targets:
            if dst not in prev:
                route_cache[(src, dst)] = {"jumps": None, "path": [], "high_risk_systems": []}
                continue
            path = [dst]
            cur = dst
            while cur != src:
                cur = prev[cur]
                path.append(cur)
            path.reverse()
            hr_list: list[dict[str, Any]] = []
            for sid in path:
                ship_k, pod_k = kills_local.get(sid, (0, 0))
                sec = security.get(sid, 0.0)
                if (gank_threshold > 0 and ship_k >= gank_threshold) or (
                    not highsec_only and sec < HIGHSEC_MIN_SECURITY
                ):
                    hr_list.append(
                        {
                            "system_id": sid,
                            "name": _GATE_NAMES.get(sid, str(sid)),
                            "security": round(sec, 2),
                            "ship_kills": ship_k,
                            "pod_kills": pod_k,
                        }
                    )
            route_cache[(src, dst)] = {"jumps": len(path) - 1, "path": path, "high_risk_systems": hr_list}

    def _get_route(a: int, b: int) -> dict[str, Any]:
        return route_cache.get(
            (a, b), {"jumps": 0 if a == b else None, "path": [a] if a == b else [], "high_risk_systems": []}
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
    for seq_idx, (i, is_p) in enumerate(best_seq, start=1):
        c = items[i]
        target_sys = int(c["start_system_id" if is_p else "end_system_id"])
        rinfo = _get_route(pos, target_sys)
        seg_jumps = int(rinfo["jumps"] or 0)
        for hr_item in rinfo["high_risk_systems"]:
            risk_seen[int(hr_item["system_id"])] = hr_item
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
            }
        )
        pos = target_sys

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
        "solver_mode": solver_mode,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "unfeasible": False,
    }
