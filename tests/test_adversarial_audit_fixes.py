"""交叉对抗审计修复回归测试（覆盖核心 P0/P1 修复）。"""

from __future__ import annotations

import threading
import time

import pytest


def test_f1_research_rate_and_cumulative_diff():
    from domain.research import (
        RESEARCH_PROCESS_TIME_VALUE_RATE,
        research_level_base_delta,
        research_level_time_seconds,
    )

    assert RESEARCH_PROCESS_TIME_VALUE_RATE == pytest.approx(0.02 / 105.0)
    # 0 -> 10 累计表差值为 256000，而非切片求和 441679
    assert research_level_base_delta(target_level=10, current_level=0) == pytest.approx(256000.0)
    assert research_level_base_delta(target_level=10, current_level=5) == pytest.approx(256000.0 - 3360.0)
    # rank = 42000 / 105 = 400
    assert research_level_time_seconds(42000, target_level=10, current_level=0) == pytest.approx(400 * 256000.0)


def test_f4_rig_security_multipliers():
    from services.hangar_industry_config import rig_security_multiplier

    assert rig_security_multiplier(0.9) == pytest.approx(1.0)
    assert rig_security_multiplier(0.45) == pytest.approx(1.0)
    assert rig_security_multiplier(0.3) == pytest.approx(1.9)
    assert rig_security_multiplier(0.0) == pytest.approx(2.1)
    assert rig_security_multiplier(-0.5) == pytest.approx(2.1)


def test_f5_refining_scrap_and_npc_implant_uncapped_at_70():
    from core.eve_formulas import calc_refining_yield
    from core.skill_keys import REPROCESSING, REPROCESSING_EFFICIENCY

    # 非矿废料：满级 Scrapmetal = 55%，不受建筑/改件/安等影响
    assert calc_refining_yield(
        {"scrapmetal_processing": 5},
        is_player_facility=True,
        structure_type="tatara",
        rig_mult=0.03,
        security_mult=0.12,
        is_scrap=True,
    ) == pytest.approx(0.55)
    # NPC 满技能 + 4% 植入体 = 0.50 * 1.15 * 1.10 * 1.10 * 1.04 = 0.72358（不再截断在 0.70）
    npc_full = calc_refining_yield(
        {REPROCESSING: 5, REPROCESSING_EFFICIENCY: 5},
        is_player_facility=False,
        ore_skill_level=5,
        implant_bonus=0.04,
    )
    assert npc_full == pytest.approx(0.50 * 1.15 * 1.10 * 1.10 * 1.04)


def test_f8_eve_tick_min_0_01_isk():
    from domain.eve_tick import next_undercut_price, round_eve_price

    assert round_eve_price(4.999) == pytest.approx(5.0)
    assert next_undercut_price(5.0, side="sell") == pytest.approx(4.99)
    assert next_undercut_price(10.0, side="sell") == pytest.approx(9.99)
    assert next_undercut_price(5.0, side="buy") == pytest.approx(5.01)


def test_p3_format_purchase_multibuy_accepts_items_and_proposal_dict():
    from services.ai_proposals import format_purchase_multibuy

    items = [{"name": "三钛合金", "runs": 1000}]
    assert "三钛合金" in format_purchase_multibuy(items)
    assert "1000" in format_purchase_multibuy(items)
    assert "三钛合金" in format_purchase_multibuy({"kind": "purchase", "items": items})


def test_a2_database_manager_maintenance_barrier():
    from services.database_manager import DatabaseManager

    mgr = DatabaseManager()
    entered = threading.Event()
    released = threading.Event()
    maintenance_entered = threading.Event()

    def _worker():
        with mgr.connect("user"):
            entered.set()
            time.sleep(0.15)
            released.set()

    t = threading.Thread(target=_worker)
    t.start()
    assert entered.wait(timeout=2.0)

    def _maint():
        with mgr.suspend_for_maintenance(timeout=2.0):
            # 必须等在途事务释放后才进入维护块
            assert released.is_set()
            maintenance_entered.set()

    tm = threading.Thread(target=_maint)
    tm.start()
    t.join(timeout=3.0)
    tm.join(timeout=3.0)
    assert maintenance_entered.is_set()


def test_wave3a_db_locks_cross_thread_exclusion():
    """A5: async get_db_write_lock 与 sync get_sync_db_write_lock 必须真正跨线程互斥。"""
    import asyncio
    import threading

    from services.db_locks import get_db_write_lock, get_sync_db_write_lock

    events: list[str] = []
    sync_lock = get_sync_db_write_lock("audit_test_alias")

    async def _run():
        async with get_db_write_lock("audit_test_alias"):
            events.append("async_acquired")

            def _worker():
                with sync_lock:
                    events.append("sync_acquired")

            t = threading.Thread(target=_worker)
            t.start()
            await asyncio.sleep(0.05)
            events.append("async_releasing")
        t.join(timeout=2.0)

    asyncio.run(_run())
    assert events == ["async_acquired", "async_releasing", "sync_acquired"]


def test_wave3b_formulas_and_contracts():
    """F7/F16/F19/F20: 2位小数取整、经纪人费下限常量、发明技能钳制、合同制造利润扣税。"""
    from core.eve_formulas import BROKER_FEE_MIN_ISK
    from domain.contract_analysis import manufacturing_profit
    from domain.formulas import calc_material_for_runs
    from domain.research import invention_probability

    assert BROKER_FEE_MIN_ISK == 100.0
    # F7: 100.004 rounds to 100.00 -> ceil = 100
    assert calc_material_for_runs(100, me_level=0, runs=1, structure_mat_saving=1.00004) == 100
    # F19: skills > 5 clamped to 5
    assert invention_probability(0.3, 99, 99, 99) == invention_probability(0.3, 5, 5, 5)
    # F20: install fee & market tax deducted when provided
    bp = {"is_blueprint_copy": True, "runs": 1, "material_efficiency": 0}
    recipe = {"product_type_id": 100, "output_qty": 1, "materials": [(1, 10)]}
    prices = {100: 1000.0, 1: 50.0}
    gross = manufacturing_profit(bp, recipe, prices)
    net = manufacturing_profit(bp, recipe, prices, install_fee_rate=0.05, market_tax_rate=0.04)
    assert gross == 500.0
    assert net == pytest.approx(500.0 - 500.0 * 0.05 - 1000.0 * 0.04)


def test_wave3c_bpc_split_preserves_full_and_partial_rows(tmp_path):
    """W2: 多张 BPC 部分消耗时拆分为满流程副本 + 1 张剩余流程副本，不坍缩超上限。"""
    import sqlite3

    from services.plan_bp_binding import consume_bpc_runs

    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE user_blueprints ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, hangar_id INTEGER, blueprint_type_id INTEGER, "
        "is_bpo INTEGER, me_level INTEGER, te_level INTEGER, runs INTEGER, quantity INTEGER, "
        "notes TEXT, cost_per_run REAL)"
    )
    conn.execute(
        "INSERT INTO user_blueprints (hangar_id, blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, notes, cost_per_run) "
        "VALUES (1, 1001, 0, 10, 20, 10, 3, 'test', 500.0)"
    )
    conn.commit()
    res = consume_bpc_runs(conn, 1, 4)
    assert res["deleted"] is False
    assert res["new_quantity"] == 2
    assert res["new_runs"] == 10
    assert res["partial_runs"] == 6
    rows = conn.execute("SELECT quantity, runs FROM user_blueprints ORDER BY id").fetchall()
    assert rows == [(2, 10), (1, 6)]
    conn.close()


def test_wave3c_gantt_shared_source_mother_dependency():
    """W16: 跨组共享子项（source_mother_ids）推进所有引用母项的开始时间。"""
    from services.plan_gantt import _apply_dependencies

    rows = [
        {"plan": {"id": 10, "group_number": 1, "sub_level": 0, "product_type_id": 100}, "start": 0.0, "duration": 2.0},
        {"plan": {"id": 20, "group_number": 2, "sub_level": 0, "product_type_id": 200}, "start": 0.0, "duration": 2.0},
        {
            "plan": {
                "id": 30,
                "group_number": 1,
                "sub_level": 1,
                "product_type_id": 300,
                "component_parent_type_id": 100,
                "source_mother_ids": "10,20",
            },
            "start": 0.0,
            "duration": 5.0,
        },
    ]
    _apply_dependencies(rows)
    assert rows[0]["start"] == 5.0
    assert rows[1]["start"] == 5.0


def test_wave3e_ssrf_and_error_sanitization():
    """P7: 拦截 IPv4 映射 IPv6 链路本地与私有地址 SSRF，并脱敏 HTTP 错误体。"""
    from services.ai_client import _http_message
    from services.ai_settings import validate_base_url

    with pytest.raises(ValueError):
        validate_base_url("https://[::ffff:169.254.169.254]/v1")
    with pytest.raises(ValueError):
        validate_base_url("https://10.0.0.1/v1")
    assert validate_base_url("http://127.0.0.1:11434/v1") == "http://127.0.0.1:11434/v1"

    msg = _http_message(401, "<html><body>Invalid token sk-secret1234567890abcdef</body></html>")
    assert "<html>" not in msg
    assert "sk-secret1234567890abcdef" not in msg
    assert "[REDACTED]" in msg
