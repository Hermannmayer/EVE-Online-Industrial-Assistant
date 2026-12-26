"""初始化检测测试 — 使用临时 SQLite 数据库"""

import asyncio
import os
import shutil
import sqlite3
import tempfile
import time
from contextlib import ExitStack
from unittest.mock import AsyncMock, patch

import pytest

from services.infra.init_check import (
    ITEMS_NAMED_READY,
    check_all,
    check_blueprints,
    check_icons,
    check_implants,
    check_items,
    check_prices,
    missing_count,
)
from services.infra.init_service import STEPS, InitService, StepStatus

# ═══════════════════════════════════════════
#  Fixture: 临时数据库
# ═══════════════════════════════════════════


@pytest.fixture
def db_paths():
    """创建临时数据库目录，返回 { "ref": str, "mkt": str, "bp": str }"""
    tmp = tempfile.mkdtemp(prefix="init_check_")
    paths = {
        "ref": os.path.join(tmp, "reference.db"),
        "mkt": os.path.join(tmp, "market.db"),
        "bp": os.path.join(tmp, "blueprint.db"),
    }
    yield paths
    shutil.rmtree(tmp, ignore_errors=True)


def _patch_init_check(paths):
    """返回一个 patcher 上下文，覆盖 services.infra.init_check 中引用的路径常量"""
    return patch.multiple(
        "services.infra.init_check",
        REF_DB_PATH=paths["ref"],
        MKT_DB_PATH=paths["mkt"],
        BP_DB_PATH=paths["bp"],
    )


@pytest.fixture(scope="module")
def _full_dbs_template():
    """模块级模板库：批量 executemany 建一次，各用例 copy2 克隆。"""
    tmp = tempfile.mkdtemp(prefix="init_check_tpl_")
    paths = {
        "ref": os.path.join(tmp, "reference.db"),
        "mkt": os.path.join(tmp, "market.db"),
        "bp": os.path.join(tmp, "blueprint.db"),
    }
    conn = sqlite3.connect(paths["ref"])
    conn.execute("CREATE TABLE item (type_id INTEGER PRIMARY KEY, en_name TEXT, zh_name TEXT, market_group_id INTEGER)")
    conn.executemany(
        "INSERT INTO item (type_id, en_name, zh_name, market_group_id) VALUES (?, ?, ?, ?)",
        [(i, f"item_{i}", f"物品{i}", i if i <= 500 else None) for i in range(1, ITEMS_NAMED_READY + 1)],
    )
    conn.execute("CREATE TABLE item_dogma (type_id INTEGER, attribute_id INTEGER)")
    conn.executemany("INSERT INTO item_dogma VALUES (?, 1)", [(i,) for i in range(1, 301)])
    conn.execute("CREATE TABLE market_tree (market_group_id INTEGER PRIMARY KEY, parent_group_id INTEGER)")
    conn.executemany("INSERT INTO market_tree VALUES (?, ?)", [(i, None) for i in range(1, 502)])
    conn.execute("CREATE TABLE industry_system_costs (solar_system_id INTEGER PRIMARY KEY, cost REAL)")
    conn.executemany("INSERT INTO industry_system_costs VALUES (?, 1.0)", [(i,) for i in range(1, 102)])
    conn.execute("CREATE TABLE meta_group (meta_group_id INTEGER PRIMARY KEY, en_name TEXT)")
    conn.execute("INSERT INTO meta_group VALUES (1, 'Tech I')")
    conn.execute("CREATE TABLE reprocessing_materials (type_id INTEGER, material_type_id INTEGER)")
    conn.execute("INSERT INTO reprocessing_materials VALUES (1, 1)")
    conn.execute("CREATE TABLE dogma_attribute (attribute_id INTEGER PRIMARY KEY, en_name TEXT)")
    conn.execute("INSERT INTO dogma_attribute VALUES (1, 'test')")
    conn.execute("CREATE TABLE station (station_id INTEGER PRIMARY KEY, station_name TEXT)")
    conn.execute("INSERT INTO station VALUES (1, 'test')")
    conn.execute(
        "CREATE TABLE solar_system (solar_system_id INTEGER PRIMARY KEY, solar_system_name TEXT, security REAL)"
    )
    conn.execute("INSERT INTO solar_system VALUES (1, 'Jita', 0.9)")
    conn.execute("CREATE TABLE structure_rigs (type_id INTEGER PRIMARY KEY, mat_bonus REAL, time_bonus REAL)")
    conn.executemany("INSERT INTO structure_rigs VALUES (?, 0, 0)", [(i,) for i in range(100)])
    conn.commit()
    conn.close()

    conn = sqlite3.connect(paths["mkt"])
    conn.execute("CREATE TABLE market_prices (type_id INTEGER, region_id INTEGER, buy_price REAL)")
    conn.execute("INSERT INTO market_prices VALUES (1, 10000002, 1.0)")
    conn.commit()
    conn.close()

    conn = sqlite3.connect(paths["bp"])
    conn.execute("CREATE TABLE blueprint_activities (blueprint_type_id INTEGER, activity TEXT, time INTEGER)")
    conn.executemany(
        "INSERT INTO blueprint_activities VALUES (?, 'manufacturing', 3600)",
        [(4000 + i,) for i in range(1002)],
    )
    conn.commit()
    conn.close()

    yield paths
    shutil.rmtree(tmp, ignore_errors=True)


@pytest.fixture
def full_dbs(db_paths, _full_dbs_template):
    """从模块级模板克隆含完整数据的数据库。"""
    for alias, src in _full_dbs_template.items():
        shutil.copy2(src, db_paths[alias])
    return db_paths


# ═══════════════════════════════════════════
#  Tests: 各 check_* 函数
# ═══════════════════════════════════════════


def test_check_items_full(full_dbs):
    """check_items 返回 >=ITEMS_NAMED_READY 表示就绪"""
    with _patch_init_check(full_dbs):
        assert check_items() >= ITEMS_NAMED_READY


def test_check_items_empty(db_paths):
    """空的 item 表返回 <ITEMS_NAMED_READY"""
    conn = sqlite3.connect(db_paths["ref"])
    conn.execute("CREATE TABLE item (type_id INTEGER PRIMARY KEY)")
    conn.commit()
    conn.close()
    for key in ("mkt", "bp"):
        sqlite3.connect(db_paths[key]).close()
    with _patch_init_check(db_paths):
        assert check_items() < ITEMS_NAMED_READY


def test_check_prices_has_data(full_dbs):
    """check_prices 返回 >0"""
    with _patch_init_check(full_dbs):
        assert check_prices() > 0


def test_check_prices_no_table(db_paths):
    """无 market_prices 表返回 0"""
    sqlite3.connect(db_paths["ref"]).close()
    sqlite3.connect(db_paths["mkt"]).close()
    sqlite3.connect(db_paths["bp"]).close()
    with _patch_init_check(db_paths):
        assert check_prices() == 0


def test_check_blueprints_ready(full_dbs):
    """check_blueprints 返回 >=1000 表示就绪"""
    with _patch_init_check(full_dbs):
        assert check_blueprints() >= 1000


def test_check_blueprints_no_table(db_paths):
    """蓝图表不存在返回 0"""
    sqlite3.connect(db_paths["ref"]).close()
    sqlite3.connect(db_paths["mkt"]).close()
    conn = sqlite3.connect(db_paths["bp"])
    conn.execute("CREATE TABLE other (id INTEGER)")
    conn.commit()
    conn.close()
    with _patch_init_check(db_paths):
        assert check_blueprints() == 0


def test_check_implants_has_data(full_dbs):
    """check_implants 返回 >0"""
    with _patch_init_check(full_dbs):
        assert check_implants() > 0


def test_check_implants_no_table(db_paths):
    """无 item_dogma 表返回 0"""
    conn = sqlite3.connect(db_paths["ref"])
    conn.execute("CREATE TABLE item (type_id INTEGER PRIMARY KEY)")
    conn.commit()
    conn.close()
    sqlite3.connect(db_paths["mkt"]).close()
    sqlite3.connect(db_paths["bp"]).close()
    with _patch_init_check(db_paths):
        assert check_implants() == 0


# ═══════════════════════════════════════════
#  Tests: check_icons
# ═══════════════════════════════════════════


def test_check_icons_cache_missing(full_dbs):
    """图标缓存目录不存在时 cached=0，但 total 反映 item 表（避免误判已就绪）"""
    with (
        _patch_init_check(full_dbs),
        patch("core.paths.icon_cache_dir", return_value="/nonexistent/icons"),
    ):
        cached, total = check_icons()
        assert cached == 0
        assert total == 500  # full_dbs 有 500 行 market_group_id


# ═══════════════════════════════════════════
#  Tests: check_all / missing_count
# ═══════════════════════════════════════════


def test_check_all_full(full_dbs, tmp_path):
    """所有组件就绪时 check_all 全 True"""
    icons_dir = tmp_path / "icons_all"
    icons_dir.mkdir()
    for i in range(80):
        (icons_dir / f"{i}.png").touch()
    with (
        _patch_init_check(full_dbs),
        patch("core.paths.icon_cache_dir", return_value=str(icons_dir)),
    ):
        status = check_all()
        assert status["items"] is True
        assert status["price_baseline"] is True
        assert status["blueprints"] is True
        assert status["implants"] is True
        assert status["sde_core"] is True, "universe/materials/dogma/stations 都就绪 → sde_core 应 True"
        assert status["sde_data"] is True, "region 有行 + 其它扩展表就绪 → sde_data 应 True"


def test_sde_data_false_when_solar_system_empty(db_paths):
    """solar_system 表 0 行 → sde_core False（即使其它扩展表有数据）

    修复目标：已有库永不触发 universe 写入 → solar_system 0 行 → sde_core 必须判 False，
    从而触发 sde_core 步骤重跑 universe。
    """
    conn = sqlite3.connect(db_paths["ref"])
    for table, ddl in [
        ("meta_group", "meta_group_id INTEGER PRIMARY KEY, en_name TEXT"),
        ("reprocessing_materials", "type_id INTEGER, material_type_id INTEGER"),
        ("dogma_attribute", "attribute_id INTEGER PRIMARY KEY"),
        ("station", "station_id INTEGER PRIMARY KEY"),
    ]:
        conn.execute(f"CREATE TABLE {table} ({ddl})")
    conn.execute("INSERT INTO meta_group VALUES (1, 'Tech I')")
    conn.execute("INSERT INTO reprocessing_materials VALUES (1, 1)")
    conn.execute("INSERT INTO dogma_attribute VALUES (1)")
    conn.execute("INSERT INTO station VALUES (1)")
    conn.execute(
        "CREATE TABLE solar_system (solar_system_id INTEGER PRIMARY KEY, solar_system_name TEXT, security REAL)"
    )  # 0 行
    conn.commit()
    conn.close()
    sqlite3.connect(db_paths["mkt"]).close()
    sqlite3.connect(db_paths["bp"]).close()
    with _patch_init_check(db_paths):
        status = check_all()
        assert status["sde_core"] is False


def test_sde_data_true_when_solar_system_has_rows(full_dbs):
    """solar_system 有行 → sde_core True；meta_group + 蓝图名全 → sde_data True（full_dbs 已含）"""
    with _patch_init_check(full_dbs):
        status = check_all()
        assert status["sde_core"] is True
        assert status["sde_data"] is True


def test_missing_count_zero(full_dbs, tmp_path):
    """全就绪时 missing_count 为 0"""
    icons_dir = tmp_path / "icons_zero"
    icons_dir.mkdir()
    for i in range(401):
        (icons_dir / f"{i}.png").touch()
    with (
        _patch_init_check(full_dbs),
        patch("core.paths.icon_cache_dir", return_value=str(icons_dir)),
        patch("services.infra.init_check.check_schema", return_value=True),
    ):
        assert missing_count() == 0


def test_missing_db_file_returns_zero():
    """数据库文件不存在时函数返回 0"""
    with _patch_init_check({"ref": "/nope/ref.db", "mkt": "/nope/mkt.db", "bp": "/nope/bp.db"}):
        assert check_items() == 0
        assert check_prices() == 0
        assert check_blueprints() == 0
        assert check_implants() == 0


def test_missing_count_partial(db_paths):
    """部分就绪时 missing_count 反映未就绪组件数"""
    # 只有 ref 有 item 数据
    conn = sqlite3.connect(db_paths["ref"])
    conn.execute("CREATE TABLE item (type_id INTEGER PRIMARY KEY)")
    for i in range(1, 10001):
        conn.execute("INSERT INTO item (type_id) VALUES (?)", (i,))
    conn.commit()
    conn.close()
    for key in ("mkt", "bp"):
        sqlite3.connect(db_paths[key]).close()
    with (
        _patch_init_check(db_paths),
        patch("core.paths.icon_cache_dir", return_value="/nonexistent_icons"),
        patch("services.infra.init_check.check_schema", return_value=True),
    ):
        cnt = missing_count()
        # items=False, price_baseline=False, blueprints=False, implants=False,
        # industry=False, sde_core=False, sde_data=False, rigs=False, icons=False（共 9 项，schema=True）
        assert cnt == 9


# ════════════════════════════════════════════════════════════════
#  InitService 并行调度与取消语义（原 test_init_service.py）
# ════════════════════════════════════════════════════════════════

ALL_KEYS = [s.key for s in STEPS]


@pytest.fixture
def service():
    return InitService()


def _patch_execution(service, run_step):
    """patch 掉下载执行与网络检查，替换为可控的 fake（返回 ExitStack 作上下文管理器）"""
    stack = ExitStack()
    stack.enter_context(patch.object(service, "_run_step", side_effect=run_step))
    stack.enter_context(patch.object(service, "check_network", new=AsyncMock(return_value=True)))
    stack.enter_context(patch.object(service, "_prepare_ref_db_for_parallel", new=lambda: None))
    return stack


class TestDependencyOrder:
    @pytest.mark.asyncio
    async def test_schema_before_items_before_dependents(self, service):
        """依赖顺序：schema 先于一切；仅依赖 item 表的步骤（icons/sde_data）在 items 后，
        仅依赖 zip/网络的步骤（blueprints/implants/rigs/industry/price_baseline/sde_core）在 schema 后即可并行。
        """
        order: list[str] = []

        async def fake_run_step(key):
            order.append(key)
            return True, "ok"

        with _patch_execution(service, fake_run_step):
            await service._run_sequence(ALL_KEYS)

        assert order[0] == "schema", "schema 无依赖，最先执行"
        idx = {k: order.index(k) for k in order}
        assert idx["schema"] < idx["items"]
        # 依赖 item 表（需 items 写完）→ 在 items 后
        for dep in ["icons", "sde_data", "implants", "rigs"]:
            assert idx["items"] < idx[dep], f"{dep} 应在 items 之后"
        # 仅依赖 zip/网络 → 与 items 并行（只需在 schema 后）
        for dep in ["blueprints", "industry", "price_baseline", "sde_core"]:
            assert idx["schema"] < idx[dep], f"{dep} 应在 schema 之后"
        # sde_data 依赖 blueprints/sde_core/items 都完成
        assert idx["blueprints"] < idx["sde_data"]
        assert idx["sde_core"] < idx["sde_data"]
        assert all(service.get_status()[k] == StepStatus.COMPLETED for k in ALL_KEYS)


class TestParallelExecution:
    @pytest.mark.asyncio
    async def test_wall_clock_is_less_than_serial(self, service):
        """9 步各 50ms：串行需 450ms，并行关键路径仅 schema+items+max(其余)≈150ms"""

        async def fake_run_step(key):
            await asyncio.sleep(0.05)
            return True, "ok"

        with _patch_execution(service, fake_run_step):
            t0 = time.monotonic()
            await service._run_sequence(ALL_KEYS)
            elapsed = time.monotonic() - t0

        # 串行 = 9 × 50ms = 450ms；并行 ≈ 3 × 50ms = 150ms，留足调度余量
        assert elapsed < 0.35, f"应并行执行缩短总耗时，实际 {elapsed:.2f}s"


class TestFailureIsolation:
    @pytest.mark.asyncio
    async def test_one_failure_does_not_block_others(self, service):
        """implants 失败 → 自身 FAILED，其它步骤正常 COMPLETED"""

        async def fake_run_step(key):
            if key == "implants":
                return False, "网络超时"
            return True, "ok"

        with _patch_execution(service, fake_run_step):
            await service._run_sequence(ALL_KEYS)

        status = service.get_status()
        assert status["implants"] == StepStatus.FAILED
        assert service.get_errors()["implants"] == "网络超时"
        for k in [
            "schema",
            "items",
            "blueprints",
            "rigs",
            "industry",
            "icons",
            "sde_core",
            "sde_data",
            "price_baseline",
        ]:
            assert status[k] == StepStatus.COMPLETED, f"{k} 不应被 implants 失败影响"


class TestCancel:
    @pytest.mark.asyncio
    async def test_cancel_marks_unfinished_steps_cancelled(self, service):
        """运行中 cancel → items 置 CANCELLED，其后的依赖步骤也置 CANCELLED"""
        started = asyncio.Event()
        release = asyncio.Event()

        async def fake_run_step(key):
            if key == "items":
                started.set()
                await release.wait()
                return True, "ok"
            return True, "ok"

        async def run():
            with _patch_execution(service, fake_run_step):
                task = asyncio.create_task(service._run_sequence(ALL_KEYS))
                await started.wait()
                service.cancel()
                release.set()
                await task

        await run()

        status = service.get_status()
        assert status["items"] == StepStatus.CANCELLED
        # 依赖 items 的步骤（icons/sde_data/implants/rigs）被取消
        assert status["icons"] == StepStatus.CANCELLED, "依赖 items 的步骤应被取消"
        assert status["sde_data"] == StepStatus.CANCELLED, "依赖 items 的步骤应被取消"
        assert status["implants"] == StepStatus.CANCELLED, "依赖 items 的步骤应被取消"
        assert status["rigs"] == StepStatus.CANCELLED, "依赖 items 的步骤应被取消"
        # 仅依赖 zip/网络的步骤不再被 items 取消（提前并行）
        assert status["blueprints"] == StepStatus.COMPLETED
        assert status["sde_core"] == StepStatus.COMPLETED


class TestNetworkPrecheck:
    @pytest.mark.asyncio
    async def test_network_precheck_failure_does_not_block_steps(self, service):
        """网络预检失败 → 不 FAILED 步骤，继续尝试实际下载。

        大 YAML 解析（C loader 持 GIL）会阻塞事件循环导致预检超时误判，
        预检失败不应连累步骤——实际下载成功才算成功。
        """
        ran: list[str] = []

        async def fake_run_step(key):
            ran.append(key)
            return True, "ok"

        with (
            patch.object(service, "_run_step", side_effect=fake_run_step),
            patch.object(service, "check_network", new=AsyncMock(return_value=False)),
            patch.object(service, "_prepare_ref_db_for_parallel", new=lambda: None),
        ):
            await service._run_sequence(ALL_KEYS)

        # 所有网络步骤都实际执行了（而非被预检失败直接 FAILED）
        assert "blueprints" in ran
        assert "icons" in ran
        status = service.get_status()
        assert status["blueprints"] == StepStatus.COMPLETED
        assert status["icons"] == StepStatus.COMPLETED
