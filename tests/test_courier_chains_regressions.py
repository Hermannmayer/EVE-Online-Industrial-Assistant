"""快递合同链路推荐、多单抵押瓶颈、大货仓聚合与方向过滤回归测试。"""

from __future__ import annotations

from typing import Any

import pytest

from services.market import (
    courier_scanner_service,
    logistics,
    logistics_chains,
    logistics_multi_route,
    logistics_routing,
)


@pytest.fixture
def patch_routing(monkeypatch: pytest.MonkeyPatch):
    """返回可注入星系名/星门图/固定跳数的路由边界替身工厂。"""

    def _apply(
        *,
        names: dict[int, str],
        graph: dict[int, set[int]] | None = None,
        sec: dict[int, float] | None = None,
        fixed_jumps: int = 1,
    ) -> None:
        if graph is not None and sec is not None:
            monkeypatch.setattr(logistics_routing, "_load_gate_graph", lambda: (graph, sec))
        monkeypatch.setattr(logistics_routing, "_GATE_NAMES", names)
        monkeypatch.setattr(logistics_routing, "get_system_name", lambda sid: names.get(int(sid), str(sid)))
        for mod in (logistics_routing, logistics):
            monkeypatch.setattr(
                mod,
                "compute_safe_route",
                lambda a, b, **kw: {
                    "jumps": 0 if a == b else fixed_jumps,
                    "path": [a] if a == b else [a, b],
                    "high_risk_systems": [],
                    "lowsec_systems": [],
                    "route_mode": "highsec",
                },
            )
            monkeypatch.setattr(
                mod,
                "compute_safe_routes_batch",
                lambda pairs, **kw: {
                    p: {"jumps": fixed_jumps, "path": list(p), "high_risk_systems": [], "lowsec_systems": []}
                    for p in pairs
                },
            )

    return _apply


def test_courier_recommend_chains_empty_candidates_returns_empty() -> None:
    """显式传入空 candidates 时，recommend-chains 必须直接返回空结果而不绕过筛选。"""
    from api.routes.contract_trade import courier as courier_route

    res = courier_route.api_recommend_courier_chains({"start_system_id": 30000142, "candidates": []})
    assert res["chains"] == []
    assert res["elapsed_ms"] >= 0


def test_courier_recommend_chains_filters_private_403_and_respects_detour(monkeypatch: pytest.MonkeyPatch) -> None:
    """structure_private_403 合同应被过滤，且推荐链应返回 elapsed_ms（不依赖本地参考库）。"""
    monkeypatch.setattr(logistics_routing, "get_system_name", lambda sid: str(sid))
    candidates = [
        {
            "contract_id": 101,
            "start_system_id": 30000142,
            "end_system_id": 30000144,
            "start_system_name": "Jita",
            "end_system_name": "Perimeter",
            "reward": 10_000_000,
            "collateral": 50_000_000,
            "volume": 1000,
            "jumps": 2,
            "approach_jumps": 0,
            "risk_flags": ["structure_private_403"],
        }
    ]
    res = logistics_chains.recommend_courier_chains(
        start_system_id=30000142,
        candidates=candidates,
        ship_capacity_m3=60000,
        max_collateral_isk=1_000_000_000,
    )
    assert res["chains"] == []
    assert "elapsed_ms" in res


def test_plan_multi_route_reports_collateral_bottleneck(patch_routing) -> None:
    """货舱未满但抵押接近上限时，plan_multi_courier_route 应报告 collateral_bottleneck=True。"""
    patch_routing(names={1: "Jita", 2: "Perimeter"}, graph={1: {2}, 2: {1}}, sec={1: 0.9, 2: 0.9})
    res = logistics_multi_route.plan_multi_courier_route(
        start_system_id=1,
        contracts=[
            {
                "contract_id": 5001,
                "start_system_id": 1,
                "end_system_id": 2,
                "reward": 10_000_000,
                "collateral": 1_400_000_000,
                "volume": 50_000,
            }
        ],
        ship_capacity_m3=350_000,
        max_collateral_isk=1_500_000_000,
    )
    assert res["unfeasible"] is False
    assert res["volume_utilization"] < 0.6
    assert res["collateral_utilization"] >= 0.85
    assert res["collateral_bottleneck"] is True


def test_recommend_chains_large_freighter_aggregates_same_route_and_exceeds_10(patch_routing) -> None:
    """大货仓在存在 >40 笔高单价分散单时，仍能通过同路线聚合打包突破前 40 截断并拼出 >10 单。"""
    patch_routing(
        names={1: "Jita", 2: "Perimeter", 3: "Amarr"},
        graph={1: {2, 3}, 2: {1}, 3: {1}},
        sec={1: 0.9, 2: 0.9, 3: 0.9},
        fixed_jumps=1,
    )
    candidates: list[dict[str, Any]] = []
    for i in range(45):
        candidates.append(
            {
                "contract_id": 1000 + i,
                "start_system_id": 1,
                "end_system_id": 3,
                "start_system_name": "Jita",
                "end_system_name": "Amarr",
                "reward": 12_000_000,
                "collateral": 2_000_000_000,
                "volume": 300_000,
                "jumps": 1,
                "approach_jumps": 0,
                "isk_per_jump": 12_000_000,
                "total_isk_per_jump": 12_000_000,
            }
        )
    for i in range(12):
        candidates.append(
            {
                "contract_id": 2000 + i,
                "start_system_id": 1,
                "end_system_id": 2,
                "start_system_name": "Jita",
                "end_system_name": "Perimeter",
                "reward": 3_000_000,
                "collateral": 100_000_000,
                "volume": 20_000,
                "jumps": 1,
                "approach_jumps": 0,
                "isk_per_jump": 3_000_000,
                "total_isk_per_jump": 3_000_000,
            }
        )

    res = logistics_chains.recommend_courier_chains(
        start_system_id=1,
        candidates=candidates,
        ship_capacity_m3=350_000,
        max_collateral_isk=2_500_000_000,
        max_contracts_per_chain=15,
    )
    assert res["chains"]
    best = res["chains"][0]
    assert len(best["contract_ids"]) == 12
    assert best["route_label"] == "Jita → Perimeter"
    assert best["volume_utilization"] > 0.6


def test_recommend_chains_roundtrip_respects_first_pickup_approach_without_dropping_return_legs(patch_routing) -> None:
    """return_to_start=True 且 max_approach_jumps=0 时，首单必须从起点出发，同时能吸收回程单形成真闭环。"""
    patch_routing(names={1: "Jita", 2: "Amarr"}, graph={1: {2}, 2: {1}}, sec={1: 0.9, 2: 0.9}, fixed_jumps=5)
    candidates = [
        {
            "contract_id": 3001,
            "start_system_id": 1,
            "end_system_id": 2,
            "start_system_name": "Jita",
            "end_system_name": "Amarr",
            "reward": 10_000_000,
            "collateral": 200_000_000,
            "volume": 50_000,
            "jumps": 5,
            "approach_jumps": 0,
            "isk_per_jump": 2_000_000,
            "total_isk_per_jump": 2_000_000,
        },
        {
            "contract_id": 3002,
            "start_system_id": 2,
            "end_system_id": 1,
            "start_system_name": "Amarr",
            "end_system_name": "Jita",
            "reward": 25_000_000,
            "collateral": 200_000_000,
            "volume": 50_000,
            "jumps": 5,
            "approach_jumps": 5,
            "isk_per_jump": 5_000_000,
            "total_isk_per_jump": 2_500_000,
        },
    ]

    res = logistics_chains.recommend_courier_chains(
        start_system_id=1,
        candidates=candidates,
        ship_capacity_m3=350_000,
        max_collateral_isk=2_500_000_000,
        max_approach_jumps=0,
        return_to_start=True,
    )
    assert res["chains"]
    best = res["chains"][0]
    assert best["chain_type"] == "roundtrip"
    assert set(best["contract_ids"]) == {3001, 3002}
    assert best["steps"][0]["action"] == "pickup"
    assert best["steps"][0]["system_id"] == 1


def test_scan_courier_direction_filter(monkeypatch: pytest.MonkeyPatch, patch_routing) -> None:
    """scan_courier_contracts 应支持 direction=outbound / inbound 过滤。"""
    monkeypatch.setattr(courier_scanner_service, "_ensure_tables", lambda: None)
    monkeypatch.setattr(courier_scanner_service, "get_system_kill_map", lambda: {})
    monkeypatch.setattr(
        courier_scanner_service,
        "_load_station_meta",
        lambda ids: {60003760: ("Jita 4-4", 1, "Jita", 0.9), 60008494: ("Amarr VIII", 2, "Amarr", 1.0)},
    )
    rows = [
        {
            "contract_id": 1,
            "region_id": 10000002,
            "title": "out",
            "reward": 10_000_000,
            "collateral": 100_000_000,
            "volume": 10_000,
            "days_to_complete": 3,
            "date_issued": "",
            "date_expired": "",
            "start_location_id": 60003760,
            "end_location_id": 60008494,
            "issuer_id": 1,
            "fetch_time": "",
        },
        {
            "contract_id": 2,
            "region_id": 10000002,
            "title": "in",
            "reward": 12_000_000,
            "collateral": 100_000_000,
            "volume": 10_000,
            "days_to_complete": 3,
            "date_issued": "",
            "date_expired": "",
            "start_location_id": 60008494,
            "end_location_id": 60003760,
            "issuer_id": 1,
            "fetch_time": "",
        },
    ]

    class _FakeDB:
        def query_all(self, _alias: str, _sql: str, _params: tuple[Any, ...]) -> list[dict[str, Any]]:
            return rows

    monkeypatch.setattr(courier_scanner_service, "get_db", lambda: _FakeDB())
    patch_routing(names={1: "Jita", 2: "Amarr"}, fixed_jumps=1)

    out_res = courier_scanner_service.scan_courier_contracts(start_system_id=1, direction="outbound", npc_only=True)
    assert [x["contract_id"] for x in out_res["items"]] == [1]

    in_res = courier_scanner_service.scan_courier_contracts(start_system_id=1, direction="inbound", npc_only=True)
    assert [x["contract_id"] for x in in_res["items"]] == [2]
