"""市场大盘「区间统计」（`MarketPulseBridge.rangeStats`）的口径测试。

只测桥算出来的数值与文案 —— 纯逻辑，不需要 `QApplication` / QML，故**不**整文件标 `ui`
（整文件标 `ui` 会让这些用例离开 validate/CI，见 CLAUDE.md「测试边界」）。

序列铺法走真实链路 `_apply_indices`（`get_index_series` → 切点 → `_series` / `_series_dates`），
这样「日期与点位一一对应」这个前提也一起被锁住；后端服务、磁盘缓存与设置一律换掉，
用例不碰真实数据。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

_JITA = 10000002


def _raw_series() -> list[dict]:
    """`get_index_series` 的返回形状（五条线各取一条，覆盖正常与退化区间）。

    日期是连续交易日（跳过周末，与真实序列一样有缺口 —— 只有点数才决定下标）；
    sppi 只有 1 个点（短历史），cpi 的首点为 0（涨跌的分母是 0）。
    """
    dates = ("2026-03-04", "2026-03-05", "2026-03-06", "2026-03-09", "2026-03-10")

    def line(key: str, label: str, values: tuple[float, ...]) -> dict:
        return {
            "key": key,
            "label": label,
            "points": [{"date": day, "value": value} for day, value in zip(dates, values, strict=True)],
        }

    return [
        line("mpi", "矿物指数 (MPI)", (100.0, 110.0, 120.0, 90.0, 105.0)),
        line("pppi", "初级投入品 (PPPI)", (100.0, 110.0, 120.0, 130.0, 140.0)),
        {
            "key": "sppi",
            "label": "次级投入品 (SPPI)",
            "points": [{"date": dates[0], "value": 7.0}],
        },
        line("cpi", "消费品 (CPI)", (0.0, 100.0, 110.0, 120.0, 130.0)),
    ]


def _new_bridge(monkeypatch):
    """构造一个不读真实缓存/设置/后端服务的桥（序列由用例自己铺）。"""
    import ui_qml.bridge.market_pulse_bridge as mpb

    monkeypatch.setattr(mpb, "_index_service", lambda: SimpleNamespace(JITA_RID=_JITA))
    monkeypatch.setattr(mpb, "_load_cached_payload", lambda region_id: {})
    monkeypatch.setattr(mpb, "_read_settings", lambda: {})
    return mpb.MarketPulseBridge(None)


@pytest.fixture
def bridge(monkeypatch):
    pulse = _new_bridge(monkeypatch)
    pulse._apply_indices([], _raw_series())
    return pulse


def test_range_stats_normal_window(bridge):
    """正常区间：起止日期/交易日个数、涨跌、最高最低与波动幅度都按原始点位算。"""
    stats = bridge.rangeStats(1, 3)

    assert stats["ok"] is True
    assert (stats["fromDate"], stats["toDate"], stats["days"]) == ("2026-03-05", "2026-03-09", 3)
    assert [row["key"] for row in stats["rows"]] == ["mpi", "pppi", "sppi", "cpi"]

    mpi = stats["rows"][0]
    assert (mpi["label"], mpi["token"]) == ("矿物指数 (MPI)", "PRIMARY")
    # 110 → 90：-18.18%；最高 120、最低 90，波动 (120-90)/90 = 33.33%
    assert (mpi["chgText"], mpi["chgToken"]) == ("-18.18%", "ACCENT_RED")
    assert (mpi["highText"], mpi["lowText"], mpi["rangeText"]) == ("120.00", "90.00", "33.33%")

    pppi = stats["rows"][1]
    assert (pppi["chgText"], pppi["chgToken"]) == ("+18.18%", "ACCENT_GREEN")
    assert (pppi["highText"], pppi["lowText"], pppi["rangeText"]) == ("130.00", "110.00", "18.18%")

    # 区间内一个点都没有的线：全给 `—`，不拿 0 冒充
    sppi = stats["rows"][2]
    assert (sppi["chgText"], sppi["chgToken"]) == ("—", "TEXT_SECONDARY")
    assert (sppi["highText"], sppi["lowText"], sppi["rangeText"]) == ("—", "—", "—")


def test_range_stats_single_point_and_zero_base_windows(bridge):
    """区间内不足 2 点、或首点为 0：涨跌给 `—`（不用 0 冒充「没涨没跌」）。"""
    single = bridge.rangeStats(2, 2)
    assert single["ok"] is True and single["days"] == 1
    assert (single["fromDate"], single["toDate"]) == ("2026-03-06", "2026-03-06")
    mpi = single["rows"][0]
    assert (mpi["chgText"], mpi["chgToken"]) == ("—", "TEXT_SECONDARY")
    # 只有一个点 → 最高 = 最低，波动 0.00%（这里算得出来，不该给 `—`）
    assert (mpi["highText"], mpi["lowText"], mpi["rangeText"]) == ("120.00", "120.00", "0.00%")

    # cpi 首点为 0：末点/首点算不出来，波动幅度的分母同样是 0
    zero_base = bridge.rangeStats(0, 1)["rows"][3]
    assert (zero_base["chgText"], zero_base["chgToken"]) == ("—", "TEXT_SECONDARY")
    assert (zero_base["highText"], zero_base["lowText"], zero_base["rangeText"]) == ("100.00", "0.00", "—")


@pytest.mark.parametrize(
    ("from_index", "to_index", "expected_dates", "expected_days"),
    [
        (4, 1, ("2026-03-05", "2026-03-10"), 4),  # 反向：交换后按 1..4 算
        (99, -5, ("2026-03-04", "2026-03-10"), 5),  # 两侧越界：夹到两端
        (0, 99, ("2026-03-04", "2026-03-10"), 5),  # 只越上界
        (-9, -3, ("2026-03-04", "2026-03-04"), 1),  # 全在下界外：夹成第一个点
    ],
)
def test_range_stats_clamps_out_of_range_indices(bridge, from_index, to_index, expected_dates, expected_days):
    """越界/反向下标按最近的有效端点夹住，不抛错也不返回空态。"""
    stats = bridge.rangeStats(from_index, to_index)

    assert stats["ok"] is True
    assert (stats["fromDate"], stats["toDate"]) == expected_dates
    assert stats["days"] == expected_days


def test_range_stats_without_series_is_not_ok(monkeypatch):
    """一条序列都没有（没加载/空态）：ok=False + 空 rows，不返回假数字。"""
    assert _new_bridge(monkeypatch).rangeStats(0, 3) == {"ok": False, "rows": []}


def test_range_stats_uses_raw_points_not_ma7(bridge):
    """7 日均线开关只改主图画什么，区间统计仍用原始点位（均线会把波动抹平）。"""
    raw = bridge.rangeStats(1, 3)
    bridge.setShowMa7(True)
    assert bridge.rangeStats(1, 3) == raw
