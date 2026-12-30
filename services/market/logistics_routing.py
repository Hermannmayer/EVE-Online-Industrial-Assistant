"""星门图缓存、基础跳数计算与带权避险 Dijkstra 路由。"""

from __future__ import annotations

import heapq
import threading
from collections import deque
from typing import Any

from core.constants import TRADE_HUB_SYSTEM_IDS
from core.container import get_container
from core.logger import log

HIGHSEC_MIN_SECURITY = 0.45
TRADE_HUB_DISTANCES: dict[tuple[str, str], int] = {
    ("Jita", "Amarr"): 72,
    ("Jita", "Dodixie"): 12,
    ("Jita", "Rens"): 18,
    ("Amarr", "Dodixie"): 62,
    ("Amarr", "Rens"): 60,
    ("Dodixie", "Rens"): 30,
    ("Hek", "Amarr"): 76,
    ("Hek", "Dodixie"): 28,
    ("Hek", "Jita"): 21,
    ("Hek", "Rens"): 5,
}
for (_a, _b), _d in list(TRADE_HUB_DISTANCES.items()):
    TRADE_HUB_DISTANCES[(_b, _a)] = _d

_GATE_GRAPH: dict[int, set[int]] | None = None
_GATE_SECURITY: dict[int, float] = {}
_GATE_NAMES: dict[int, str] = {}
_JUMP_CACHE: dict[tuple[int, int, str, float | None], int | None] = {}
_CACHE_LOCK = threading.Lock()
_SAFE_SHORTCUT_LOWSEC_PENALTY = 0.35
_VALID_ROUTE_MODES = ("highsec", "safe_shortcut", "shortest")


def _default_db():
    """惰性获取 DatabaseManager（经容器）。"""
    return get_container().db


def clear_gate_cache() -> None:
    """清空进程内星门邻接表、安等表、星系名表与跳数缓存。"""
    global _GATE_GRAPH, _GATE_SECURITY, _GATE_NAMES
    with _CACHE_LOCK:
        _GATE_GRAPH = None
        _GATE_SECURITY = {}
        _GATE_NAMES = {}
        _JUMP_CACHE.clear()


def _load_gate_graph() -> tuple[dict[int, set[int]], dict[int, float]]:
    global _GATE_GRAPH, _GATE_SECURITY, _GATE_NAMES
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
        if len(_JUMP_CACHE) >= 50000:
            _JUMP_CACHE.pop(next(iter(_JUMP_CACHE)), None)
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

    highsec_min_sec = HIGHSEC_MIN_SECURITY
    shortcut_lowsec_penalty = _SAFE_SHORTCUT_LOWSEC_PENALTY
    gate_names = _GATE_NAMES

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
            return security.get(sys_id, 0.0) >= highsec_min_sec
        if effective_mode == "safe_shortcut":
            if sys_id in targets:
                return True
            sec_val = security.get(sys_id, 0.0)
            if sec_val >= highsec_min_sec or sys_id in whitelist:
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
        elif effective_mode == "highsec" and security.get(dst, 0.0) < highsec_min_sec:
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
            if effective_mode == "safe_shortcut" and sec_nxt < highsec_min_sec and nxt != src:
                step_cost += shortcut_lowsec_penalty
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
            if sec < highsec_min_sec:
                lowsec.append(
                    {
                        "system_id": sid,
                        "name": gate_names.get(sid, str(sid)),
                        "security": round(sec, 2),
                        "ship_kills": ship_k,
                        "pod_kills": pod_k,
                        "whitelisted": sid in whitelist,
                    }
                )
            if (gank_kill_threshold > 0 and ship_k >= gank_kill_threshold) or (
                effective_mode != "highsec" and sec < highsec_min_sec
            ):
                high_risk.append(
                    {
                        "system_id": sid,
                        "name": gate_names.get(sid, str(sid)),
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
        hub_by_sys = {int(v): k for k, v in TRADE_HUB_SYSTEM_IDS.items()}
        src_name, dst_name = hub_by_sys.get(src), hub_by_sys.get(dst)
        if src_name and dst_name:
            fallback_jumps = TRADE_HUB_DISTANCES.get((src_name, dst_name))
            if fallback_jumps is not None:
                return {
                    "jumps": int(fallback_jumps),
                    "path": [src, dst],
                    "high_risk_systems": [],
                    "lowsec_systems": [],
                    "route_mode": effective_mode,
                    "fallback": True,
                }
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


def compute_safe_routes_batch(
    pairs: list[tuple[int, int]] | set[tuple[int, int]],
    *,
    highsec_only: bool = True,
    avoid_systems: set[int] | None = None,
    gank_kill_threshold: int = 5,
    kill_map: dict[int, tuple[int, int]] | None = None,
    gank_penalty: float = 50.0,
    route_mode: str | None = None,
    safe_whitelist: set[int] | None = None,
    shortcut_max_kills: int = 1,
) -> dict[tuple[int, int], dict[str, Any]]:
    """按起点分组批量执行带权避险 Dijkstra，与逐对调用 `compute_safe_route` 结果严格等价。"""

    effective_mode = _resolve_route_mode(route_mode, highsec_only)
    unique_pairs = [(int(s or 0), int(d or 0)) for s, d in dict.fromkeys(pairs)]
    out: dict[tuple[int, int], dict[str, Any]] = {}
    if not unique_pairs:
        return out

    graph, security = _load_gate_graph()
    if not graph:
        for src, dst in unique_pairs:
            out[(src, dst)] = compute_safe_route(
                src,
                dst,
                highsec_only=highsec_only,
                avoid_systems=avoid_systems,
                gank_kill_threshold=gank_kill_threshold,
                kill_map=kill_map,
                gank_penalty=gank_penalty,
                route_mode=effective_mode,
                safe_whitelist=safe_whitelist,
                shortcut_max_kills=shortcut_max_kills,
            )
        return out

    avoid_set = {int(x) for x in (avoid_systems or set())}
    whitelist = {int(x) for x in (safe_whitelist or set())}
    kills = kill_map or {}
    gank_thr = int(gank_kill_threshold)
    sc_max_kills = max(0, int(shortcut_max_kills))
    highsec_min_sec = HIGHSEC_MIN_SECURITY

    grouped: dict[int, set[int]] = {}
    for src, dst in unique_pairs:
        if not src or not dst:
            out[(src, dst)] = {
                "jumps": None,
                "path": [],
                "high_risk_systems": [],
                "lowsec_systems": [],
                "route_mode": effective_mode,
            }
        elif src == dst:
            out[(src, dst)] = {
                "jumps": 0,
                "path": [src],
                "high_risk_systems": [],
                "lowsec_systems": [],
                "route_mode": effective_mode,
            }
        else:
            grouped.setdefault(src, set()).add(dst)

    for src, dsts in grouped.items():
        batch_dsts: set[int] = set()
        single_dsts: list[int] = []
        for dst in dsts:
            safe_for_batch = (
                dst not in avoid_set
                and (gank_thr <= 0 or kills.get(dst, (0, 0))[0] < gank_thr)
                and (effective_mode != "safe_shortcut" or security.get(dst, 0.0) >= highsec_min_sec or dst in whitelist)
            )
            if safe_for_batch:
                batch_dsts.add(dst)
            else:
                single_dsts.append(dst)

        if batch_dsts:
            res_map = _dijkstra_targets(
                src,
                batch_dsts,
                graph,
                security,
                effective_mode=effective_mode,
                blocked=avoid_set - {src},
                whitelist=whitelist,
                shortcut_max_kills=sc_max_kills,
                gank_kill_threshold=gank_thr,
                kills=kills,
                gank_penalty=float(gank_penalty),
            )
            for dst, info in res_map.items():
                out[(src, dst)] = info

        for dst in single_dsts:
            out[(src, dst)] = compute_safe_route(
                src,
                dst,
                highsec_only=highsec_only,
                avoid_systems=avoid_systems,
                gank_kill_threshold=gank_thr,
                kill_map=kills,
                gank_penalty=gank_penalty,
                route_mode=effective_mode,
                safe_whitelist=whitelist,
                shortcut_max_kills=sc_max_kills,
            )
    return out
