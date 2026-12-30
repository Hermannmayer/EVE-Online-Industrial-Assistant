"""pytest 共享配置与 fixtures"""

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# 测试分档由 marker 驱动：fast = 纯计算/轻服务白名单；其余业务测试归默认档。


# ════════════════════════════════════════════════════════════════
#  跑测账本：把「一次任务跑一次测试」变成一道可执行的门
# ════════════════════════════════════════════════════════════════
#
# 约定（docs/dev/testing.md「测试边界」）原先只有散文，没有任何执行点 —— 同一档被跑第二遍、
# `--lf` 在没有失败项时退化成**整档**、两个整档同时对撞只会互相拖慢，这些都只在「事后自述」
# 里才看得见。这里补三道闸：
#
#   1. 重复闸：同一档（同一 marker 整档 / 同一组文件）窗口期内已跑绿 → 拒绝启动；
#   2. 并发闸：已有整档在跑 → 拒绝再起整档（点名不同文件仍可并行）；
#   3. `--lf` 空缓存：它会退化成整档跑 → 直接拒绝。
#
# 测试约定明文允许的例外**不受闸限制**：单文件（TDD 迭代）、`-k`、具体 node id、
# 有失败项的 `--lf`。账本落在 `.pytest_cache/`（已 gitignore）。
# 逃生：`EVE_TEST_RERUN=1` 放行重复闸；`EVE_TEST_LEDGER=0` 整关。
# CI 每个 job 只跑一次 `pytest tests/`，不受影响。


def _lower_process_priority_on_windows() -> None:
    """在 Windows 本地非 CI 环境下将 pytest 主进程及 xdist worker 设为低于正常优先级，防止拉满 CPU 导致桌面卡死。"""
    if sys.platform != "win32" or os.environ.get("CI") or os.environ.get("EVE_TEST_NORMAL_PRIORITY") == "1":
        return
    try:
        import ctypes

        below_normal_priority_class = 0x00004000
        handle = ctypes.windll.kernel32.GetCurrentProcess()
        ctypes.windll.kernel32.SetPriorityClass(handle, below_normal_priority_class)
    except (OSError, AttributeError):
        return


_lower_process_priority_on_windows()

_LEDGER_DIR = Path(__file__).resolve().parent.parent / ".pytest_cache"
_LEDGER_FILE = _LEDGER_DIR / "eve_test_ledger.jsonl"
_ACTIVE_DIR = _LEDGER_DIR / "eve_test_active"
_REPEAT_WINDOW_S = 30 * 60
_ACTIVE_STALE_S = 2 * 60 * 60
_STATE: dict = {}


def _opt(config, name, default=None):
    """取 pytest 选项；插件被禁用（如 `-p no:cacheprovider`）时不炸。"""
    try:
        return config.getoption(name)
    except Exception:
        return default


def _targets(config) -> list[str]:
    return [str(a) for a in config.args if not str(a).startswith("-")]


def _is_whole(config) -> bool:
    targets = _targets(config)
    return not targets or targets in (["tests"], ["tests/"])


def _run_key(config) -> str:
    """档位键：整档按 marker 表达式的原文分，点名按文件集合分。"""
    expr = " ".join(str(_opt(config, "markexpr") or "").split())
    if expr:
        return f"marker:{expr}" if _is_whole(config) else "files:" + "|".join(sorted(_targets(config)))
    return "full" if _is_whole(config) else "files:" + "|".join(sorted(_targets(config)))


def _is_narrow(config) -> bool:
    """测试约定明文允许的例外：单文件 TDD、`-k`、具体 node id、有失败项的 `--lf`。"""
    if _opt(config, "lf") or _opt(config, "keyword"):
        return True
    targets = _targets(config)
    if any("::" in t for t in targets):
        return True
    return len(targets) == 1 and targets[0].endswith(".py")


def _ledger_rows() -> list[dict]:
    try:
        text = _LEDGER_FILE.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    rows = []
    for line in text.splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows


def _active_rows() -> list[dict]:
    """当前活跃的跑测记录；顺手清掉被强杀留下的僵尸条目。"""
    if not _ACTIVE_DIR.is_dir():
        return []
    now = time.time()
    rows = []
    for path in list(_ACTIVE_DIR.glob("*.json")):
        try:
            row = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if now - float(row.get("started") or 0) > _ACTIVE_STALE_S:
            path.unlink(missing_ok=True)
            continue
        rows.append(row)
    return rows


def _hhmm(ts) -> str:
    return time.strftime("%H:%M:%S", time.localtime(float(ts or 0)))


def _refuse(reason: str) -> None:
    pytest.exit(
        f"\n[跑测账本] {reason}\n"
        "  约定见 docs/dev/testing.md「测试边界」；逃生："
        "EVE_TEST_RERUN=1（放行重复闸）/ EVE_TEST_LEDGER=0（整关）\n",
        returncode=2,
    )


def _drop_active_entry() -> None:
    entry = _STATE.pop("entry", None)
    if entry is None:
        return
    try:
        entry.unlink(missing_ok=True)
    except OSError as exc:
        print(f"[跑测账本] 摘除活跃标记失败：{exc}", file=sys.stderr)


def _enter_test_run_gate(config) -> None:
    if _opt(config, "collectonly"):
        return
    if os.environ.get("EVE_TEST_LEDGER") == "0":
        return
    # xdist worker 不参与账本：控制器进程已经登记过一次，每个 worker 再登记会被判
    # 「同一档已经在跑」并 pytest.exit —— 实测会让整批 worker 以 exit 5 崩掉。
    if hasattr(config, "workerinput"):
        return
    key = _run_key(config)
    narrow = _is_narrow(config)
    whole = _is_whole(config)

    cache = getattr(config, "cache", None)
    lastfailed = (cache.get("cache/lastfailed", {}) or {}) if cache is not None else {}
    if _opt(config, "lf") and not lastfailed:
        _refuse("`--lf` 现在没有失败项可跑 —— pytest 会退化成**整档**跑（踩过这个坑）。请点名 node id，或先让它红。")

    for row in _active_rows():
        if row.get("key") == key:
            _refuse(f"同一档已经在跑：{key}（pid {row.get('pid')}，起于 {_hhmm(row.get('started'))}）。")
        if whole and row.get("whole"):
            _refuse(
                f"已有整档在跑（{row.get('key')}，pid {row.get('pid')}，起于 {_hhmm(row.get('started'))}）"
                "—— 两个整档对撞只会互相拖慢，Qt 档还会一起卡死。等它跑完，或点名不同文件并行。"
            )

    if not narrow and not os.environ.get("EVE_TEST_RERUN"):
        now = time.time()
        for row in reversed(_ledger_rows()):
            if float(row.get("ts") or 0) < now - _REPEAT_WINDOW_S:
                break
            if row.get("key") == key and row.get("ok"):
                _refuse(
                    f"这一档刚跑绿过：{key} @ {_hhmm(row.get('ts'))}（{row.get('summary')}）。"
                    "「一次任务跑一次测试」—— 不要为「确认一下没坏」重跑已经绿过的档。"
                )

    _ACTIVE_DIR.mkdir(parents=True, exist_ok=True)
    entry = _ACTIVE_DIR / f"{os.getpid()}.json"
    entry.write_text(
        json.dumps({"pid": os.getpid(), "key": key, "whole": whole, "started": time.time()}), encoding="utf-8"
    )
    _STATE.update(entry=entry, key=key, narrow=narrow)


def _leave_test_run_gate(session, exitstatus) -> None:
    _drop_active_entry()
    key = _STATE.pop("key", None)
    narrow = _STATE.pop("narrow", False)
    if key is None or narrow:
        return  # 例外档（单文件 / -k / node id / --lf）不入账，免得挡住后续
    collected = int(getattr(session, "testscollected", 0) or 0)
    failed = int(getattr(session, "testsfailed", 0) or 0)
    ok = int(exitstatus) == 0 and not failed
    summary = f"{collected - failed} passed" if ok else f"{failed} failed / exit {int(exitstatus)}（{collected} 条）"
    try:
        _LEDGER_DIR.mkdir(parents=True, exist_ok=True)
        with _LEDGER_FILE.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": time.time(), "key": key, "ok": bool(ok), "summary": summary}) + "\n")
    except OSError as exc:
        print(f"[跑测账本] 写账本失败：{exc}", file=sys.stderr)


def pytest_sessionstart(session) -> None:
    try:
        _enter_test_run_gate(session.config)
    except BaseException:
        _drop_active_entry()
        raise


def pytest_sessionfinish(session, exitstatus) -> None:
    """只在**测试真的跑过**时记账 —— 收集期就退出的（UsageError / 收集失败）不算一次跑测。"""
    if _opt(session.config, "collectonly"):
        _drop_active_entry()
        _STATE.clear()
        return
    _leave_test_run_gate(session, exitstatus)


@pytest.fixture(autouse=True)
def reset_db_locks_each_test():
    """每次测试后重置 per-DB 写锁。

    services.infra.db_locks 的 asyncio.Lock 是模块级持久，会绑定首次使用的事件循环；
    pytest-asyncio 每个测试独立循环，跨测试复用同一把锁会抛
    "bound to a different event loop"，故每个测试结束清空。
    """
    yield
    from services.infra.db_locks import reset_db_locks

    reset_db_locks()


def _refuse_network(*args, **kwargs):
    """应用**自动**发起的下载路径：测试里一律空转。"""
    return None


@pytest.fixture(autouse=True)
def no_auto_price_download(monkeypatch):
    """阻断应用自动发起的价格刷新，避免测试访问网络。"""
    from services.importers import getprices

    monkeypatch.setattr(getprices, "run_price_update", _refuse_network)
    yield


@pytest.fixture(autouse=True)
def no_auto_daily_backup(monkeypatch):
    """禁用每日自动备份，避免测试写入真实备份目录与 settings.json。"""
    monkeypatch.setattr("services.infra.user_settings.get_backup_enabled", lambda: False)


@pytest.fixture(autouse=True)
def isolate_char_config(tmp_path, monkeypatch):
    """默认隔离 data/char_config.json 到临时目录，防止测试读写仓库真实配置。"""
    import services.esi.char_config_resolver as _ccr

    fake_cfg = str(tmp_path / "char_config.json")
    monkeypatch.setattr(_ccr, "char_config_path", lambda: fake_cfg)


@pytest.fixture(autouse=True)
def isolate_user_settings(tmp_path, monkeypatch):
    """把 settings.json 与聊天历史指向临时文件，测试不写用户真实数据。"""
    monkeypatch.setattr("services.infra.user_settings.SETTINGS_PATH", str(tmp_path / "settings.json"))
    monkeypatch.setattr("services.ai.ai_chat_store.history_path", lambda: str(tmp_path / "ai_chat_history.json"))
    yield


@pytest.fixture(autouse=True)
def isolate_market_db_importer_writes(tmp_path, monkeypatch):
    """默认隔离 getprices 写入目标到临时库，防止单测漏 patch 时写穿真实 database/market.db。"""
    guard_db = str(tmp_path / "market_guard.db")
    monkeypatch.setattr("services.importers.getprices_constants.DATABASE_PATH", guard_db)
    monkeypatch.setattr("services.importers.getprices.DATABASE_PATH", guard_db)
    yield


# ════════════════════════════════════════════════════════════════
#  辅助：创建标准临时数据库套件
# ════════════════════════════════════════════════════════════════


def _create_temp_databases(tmpdir: str):
    """在 tmpdir 中创建 ref/mkt/bp/user 四个数据库，返回 {alias: path} 字典"""
    ref_path = Path(tmpdir) / "reference.db"
    mkt_path = Path(tmpdir) / "market.db"
    bp_path = Path(tmpdir) / "blueprint.db"
    user_path = Path(tmpdir) / "user.db"

    # ── reference.db ──
    conn = sqlite3.connect(str(ref_path))
    conn.executescript("""
        CREATE TABLE item (
            type_id INTEGER PRIMARY KEY,
            zh_name TEXT,
            en_name TEXT,
            volume REAL DEFAULT 1.0,
            market_group_id INTEGER
        );
        CREATE TABLE industry_system_costs (
            solar_system_id INTEGER,
            activity TEXT,
            cost_index REAL
        );
        -- 市场分类树：4/9 是顶层，100 挂在 4 下面（跨区域排行的分类筛选走递归 CTE）
        CREATE TABLE market_tree (
            market_group_id INTEGER PRIMARY KEY,
            parent_group_id INTEGER,
            zh_name TEXT,
            en_name TEXT
        );
        INSERT INTO market_tree VALUES (4, NULL, '舰船', 'Ships');
        INSERT INTO market_tree VALUES (9, NULL, '舰船装备', 'Ship Equipment');
        INSERT INTO market_tree VALUES (19, NULL, '贸易货物', 'Trade Goods');
        INSERT INTO market_tree VALUES (100, 4, '护卫舰', 'Frigates');
        INSERT INTO item (type_id, zh_name, en_name, volume, market_group_id)
            VALUES (1001, '三钛合金', 'Tritanium', 0.01, 19);
        INSERT INTO item (type_id, zh_name, en_name, volume, market_group_id)
            VALUES (1002, '类银超金属', 'Pyerite', 0.01, 19);
        INSERT INTO item (type_id, zh_name, en_name, volume, market_group_id)
            VALUES (2001, '渡鸦级', 'Raven', 50000, 100);
        INSERT INTO item (type_id, zh_name, en_name, volume, market_group_id)
            VALUES (2002, '无人机', 'Drone', 5, 9);
    """)
    conn.execute("PRAGMA user_version = 1")
    conn.commit()
    conn.close()

    # ── market.db ──
    conn = sqlite3.connect(str(mkt_path))
    conn.executescript("""
        CREATE TABLE market_prices (
            type_id INTEGER,
            region_id INTEGER,
            buy_price REAL,
            sell_price REAL,
            adjusted_price REAL DEFAULT 0.0,
            buy_volume INTEGER DEFAULT 0,
            sell_volume INTEGER DEFAULT 0,
            fetch_time TEXT
        );
        -- 材料价格 (Jita region 10000002)
        INSERT INTO market_prices VALUES (1001, 10000002, 4.0, 5.0, 0.0, 10000000, 8000000, '2026-01-01 00:00:00');
        INSERT INTO market_prices VALUES (1002, 10000002, 8.0, 9.0, 0.0, 5000000, 4000000, '2026-01-01 00:00:00');
        -- 成品价格 (Jita region 10000002)
        INSERT INTO market_prices VALUES (2001, 10000002, 50000000, 55000000, 50000000, 1000000, 800000, '2026-01-01 00:00:00');
        INSERT INTO market_prices VALUES (2002, 10000002, 100000, 120000, 110000, 500000, 400000, '2026-01-01 00:00:00');
        -- 挂单量快照（跨区域排行的「B侧挂单变化」读它；日期由各用例自己插）
        CREATE TABLE market_volume_snapshots (
            type_id INTEGER NOT NULL,
            region_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            buy_price REAL DEFAULT 0,
            sell_price REAL DEFAULT 0,
            buy_volume BIGINT DEFAULT 0,
            sell_volume BIGINT DEFAULT 0,
            PRIMARY KEY (type_id, region_id, date)
        );
    """)
    conn.execute("PRAGMA user_version = 4")  # 与 DB_SCHEMA_VERSIONS["mkt"] 同步（见 docs/dev/schema-migration.md）
    conn.commit()
    conn.close()

    # ── blueprint.db ──
    conn = sqlite3.connect(str(bp_path))
    conn.executescript("""
        CREATE TABLE blueprint_activities (
            blueprint_type_id INTEGER,
            activity TEXT,
            time INTEGER
        );
        CREATE TABLE blueprint_products (
            blueprint_type_id INTEGER,
            activity TEXT,
            product_type_id INTEGER,
            quantity INTEGER
        );
        CREATE TABLE blueprint_materials (
            blueprint_type_id INTEGER,
            activity TEXT,
            material_type_id INTEGER,
            quantity INTEGER,
            wastefactor INTEGER DEFAULT 10
        );
        -- 制造所需技能（评分链路会读它算「每级 -1% 生产时间」；本夹具留空 = 无减免）
        CREATE TABLE blueprint_skills (
            blueprint_type_id INTEGER,
            activity TEXT,
            skill_type_id INTEGER,
            level INTEGER,
            PRIMARY KEY (blueprint_type_id, activity, skill_type_id)
        );
        -- 渡鸦级蓝图: 需要 1000 Trit + 500 Pyer, 产出 1 个, 时间 3600s
        INSERT INTO blueprint_activities VALUES (3001, 'manufacturing', 3600);
        INSERT INTO blueprint_activities VALUES (3002, 'manufacturing', 600);
        INSERT INTO blueprint_products VALUES (3001, 'manufacturing', 2001, 1);
        INSERT INTO blueprint_products VALUES (3002, 'manufacturing', 2002, 1);
        INSERT INTO blueprint_materials VALUES (3001, 'manufacturing', 1001, 1000, 10);
        INSERT INTO blueprint_materials VALUES (3001, 'manufacturing', 1002, 500, 10);
        INSERT INTO blueprint_materials VALUES (3002, 'manufacturing', 1001, 100, 10);
    """)
    conn.execute("PRAGMA user_version = 2")
    conn.commit()
    conn.close()

    # ── user.db ──
    conn = sqlite3.connect(str(user_path))
    conn.execute("PRAGMA user_version = 20")
    conn.commit()
    conn.close()

    return {
        "ref": str(ref_path),
        "mkt": str(mkt_path),
        "bp": str(bp_path),
        "user": str(user_path),
    }


def _create_user_v4(db_path):
    """构造 v4 的 user.db（模拟 ALTER 迁移缺口库）。

    - hangars：**无** solar_system_id 列（v5 迁移待加）
    - production_plans：**显式不含** facility_cost_mult 列
      （该列现仅存在于 CREATE TABLE 路径，v2→v3 ALTER 迁移遗漏 → v4→v5 需补）
    - 已含 v3→v4 执行列（assigned_blueprint_id / mat_hangar_id / material_short）
    """
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
        CREATE TABLE hangars (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            notes TEXT DEFAULT ''
        );
        CREATE TABLE production_plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_type_id INTEGER NOT NULL,
            product_name TEXT,
            blueprint_type_id INTEGER,
            runs INTEGER DEFAULT 1,
            parallels INTEGER DEFAULT 1,
            me_level INTEGER DEFAULT 0,
            te_level INTEGER DEFAULT 0,
            mat_hub TEXT DEFAULT 'Jita',
            sell_hub TEXT DEFAULT 'Jita',
            facility TEXT DEFAULT '',
            char_name TEXT DEFAULT '',
            status TEXT DEFAULT 'pending',
            profit REAL DEFAULT 0,
            margin REAL DEFAULT 0,
            score REAL DEFAULT 0,
            material_cost REAL DEFAULT 0,
            created_at TEXT,
            started_at TEXT,
            completed_at TEXT,
            calculated_time REAL DEFAULT 0,
            notes TEXT DEFAULT '',
            group_number INTEGER DEFAULT 0,
            sub_level INTEGER DEFAULT 0,
            output_location TEXT DEFAULT '',
            market_margin REAL DEFAULT 0,
            personal_margin REAL DEFAULT 0,
            daily_output REAL DEFAULT 0,
            materials_ready INTEGER DEFAULT 0,
            iskph REAL DEFAULT 0,
            deposit_hangar_id INTEGER DEFAULT NULL,
            deposited INTEGER DEFAULT 0,
            assigned_blueprint_id INTEGER DEFAULT NULL,
            mat_hangar_id INTEGER DEFAULT NULL,
            material_short TEXT DEFAULT ''
        );
        """
    )
    conn.execute("PRAGMA user_version = 4")
    conn.commit()
    conn.close()


def _create_user_v5(db_path):
    """构造 v5 的 user.db（hangars 含 solar_system_id、production_plans 含 v5 全列，无 v6 设施列）"""
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
        CREATE TABLE hangars (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            notes TEXT DEFAULT '',
            solar_system_id INTEGER DEFAULT NULL
        );
        CREATE TABLE production_plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_type_id INTEGER NOT NULL,
            product_name TEXT,
            blueprint_type_id INTEGER,
            runs INTEGER DEFAULT 1,
            parallels INTEGER DEFAULT 1,
            me_level INTEGER DEFAULT 0,
            te_level INTEGER DEFAULT 0,
            mat_hub TEXT DEFAULT 'Jita',
            sell_hub TEXT DEFAULT 'Jita',
            facility TEXT DEFAULT '',
            char_name TEXT DEFAULT '',
            status TEXT DEFAULT 'pending',
            profit REAL DEFAULT 0,
            margin REAL DEFAULT 0,
            score REAL DEFAULT 0,
            material_cost REAL DEFAULT 0,
            created_at TEXT,
            started_at TEXT,
            completed_at TEXT,
            facility_cost_mult REAL DEFAULT 1.0,
            calculated_time REAL DEFAULT 0,
            notes TEXT DEFAULT '',
            group_number INTEGER DEFAULT 0,
            sub_level INTEGER DEFAULT 0,
            output_location TEXT DEFAULT '',
            market_margin REAL DEFAULT 0,
            personal_margin REAL DEFAULT 0,
            daily_output REAL DEFAULT 0,
            materials_ready INTEGER DEFAULT 0,
            iskph REAL DEFAULT 0,
            deposit_hangar_id INTEGER DEFAULT NULL,
            deposited INTEGER DEFAULT 0,
            assigned_blueprint_id INTEGER DEFAULT NULL,
            mat_hangar_id INTEGER DEFAULT NULL,
            material_short TEXT DEFAULT '',
            solar_system_id INTEGER DEFAULT NULL
        );
        """
    )
    conn.execute("PRAGMA user_version = 5")
    conn.commit()
    conn.close()


# ════════════════════════════════════════════════════════════════
#  Mock helpers
# ════════════════════════════════════════════════════════════════


def _mock_db_manager():
    """返回一个用于替换 database_manager.get_db 的 mock DatabaseManager"""
    manager = MagicMock()
    conn = MagicMock()
    cursor = MagicMock()
    cursor.fetchall.return_value = []
    cursor.fetchone.return_value = None
    conn.cursor.return_value = cursor
    conn.executescript = MagicMock()
    conn.execute.return_value = cursor

    cm = MagicMock()
    cm.__enter__ = MagicMock(return_value=conn)
    cm.__exit__ = MagicMock(return_value=False)
    manager.connect.return_value = cm
    manager.direct_connect.return_value = conn
    return manager


# ════════════════════════════════════════════════════════════════
#  Fixtures — Mock Database
# ════════════════════════════════════════════════════════════════


@pytest.fixture
def mock_db():
    """在 with 块内将 DB 相关依赖替换为 mock"""
    mock_mgr = _mock_db_manager()

    # 清除数据库管理器的线程局部连接缓存，防止旧连接指向已清理的 tempdir
    from services.infra.database_manager import get_db as _get_db

    _scoring_db = _get_db()
    _scoring_db._local.connections.clear() if hasattr(_scoring_db._local, "connections") else None

    # plan_service 用 `from core.container import get_container` 绑定旧引用，
    # patch core.container 无法覆盖已导入模块里的名字；须同时 patch 该模块引用，
    # 否则依赖 load_plans 的 UI 测试会穿透到真实库（no such table）。
    #
    # ⚠️ `AppContainer` 是**进程级单例**，`db` / `item_repo` / `scoring_service` … 都是
    # 「解析一次就永久缓存」。`patch("core.container.get_container")` 只堵住这一个入口：
    # 窗口期内若有代码经 `bootstrap.container.get_container`（`core.container` 只是它的
    # 转发）或经**早已绑好的模块级引用**拿到那个**真容器**，真容器的 `_db` 就会被解析成
    # mock 并留在单例里 —— 窗口关掉之后，同进程后续用例继续拿到 mock db。
    # 实测（2026-10-01，无本地库的 CI 环境）：建 QML 外壳的用例跑过之后，
    # `test_watchlist_manager.py` 的 CRUD 拿到 MagicMock 游标
    # （`'>' not supported between 'MagicMock' and 'int'`）、`test_research_calculator.py`
    # 的 SCI 查询退化成默认值（`assert 54.62 > 54.62`）。
    # 因此：把真容器的缓存状态整个存下来，窗口关掉后原样放回。
    from bootstrap import container as _bootstrap_container

    real = _bootstrap_container._container
    saved_state = dict(vars(real)) if real is not None else None

    with (
        patch("services.infra.database_manager.get_db", return_value=mock_mgr),
        patch("core.container.get_container") as mock_cont,
        patch("services.industry.plan_service.get_container") as mock_plan_cont,
    ):
        cont = mock_cont.return_value
        cont.db = mock_mgr
        mock_plan_cont.return_value = cont
        try:
            yield
        finally:
            if real is not None and saved_state is not None:
                vars(real).clear()
                vars(real).update(saved_state)
            elif real is None and _bootstrap_container._container is not None:
                # 真容器是这段窗口里第一次被建出来的（`_db` 已经是 mock）→ 丢掉这个单例，
                # 下次 `get_container()` 会重新建一个干净的。
                _bootstrap_container._container = None


# ════════════════════════════════════════════════════════════════
#  Fixtures — 真实临时数据库
# ════════════════════════════════════════════════════════════════


@pytest.fixture(scope="session")
def _temp_db_template():
    """会话级模板数据库：只建表填数据一次，各用例通过 copy2 极速克隆。"""
    tmpdir = tempfile.mkdtemp(prefix="eve_tpl_")
    db_paths = _create_temp_databases(tmpdir)
    yield db_paths
    shutil.rmtree(tmpdir, ignore_errors=True)


@pytest.fixture
def temp_db(_temp_db_template):
    """创建临时 SQLite 数据库（含标准测试数据），返回 DatabaseManager 实例。

    数据包含:
      - item 表: 三钛合金(1001), 类银超金属(1002), 渡鸦级(2001), 无人机(2002)
      - market_prices: Jita 区域买卖价格
      - blueprint: 渡鸦级蓝图(3001) + 无人机蓝图(3002)
    """
    from services.infra.database_manager import DB_PATH_MAP, DatabaseManager, get_db

    tmpdir = tempfile.mkdtemp(prefix="eve_test_")
    db_paths = {}
    for alias, src in _temp_db_template.items():
        dst = str(Path(tmpdir) / Path(src).name)
        shutil.copy2(src, dst)
        db_paths[alias] = dst

    saved = dict(DB_PATH_MAP)
    DB_PATH_MAP.update(db_paths)
    get_db().close_all()

    db = DatabaseManager()
    yield db

    # 恢复 & 清理
    DB_PATH_MAP.clear()
    DB_PATH_MAP.update(saved)
    get_db().close_all()  # 清共享单例缓存的临时库连接，防泄漏污染后续测试
    shutil.rmtree(tmpdir, ignore_errors=True)


@pytest.fixture
def db_manager():
    """创建一个使用临时数据库的 DatabaseManager，与 temp_db 功能相同。

    区别：此 fixture 不预填充测试数据，适用于需要纯净数据库的测试。
    """
    from services.infra.database_manager import DB_PATH_MAP, DatabaseManager, get_db

    tmpdir = tempfile.mkdtemp(prefix="eve_dbmgr_")
    ref_path = Path(tmpdir) / "reference.db"
    mkt_path = Path(tmpdir) / "market.db"
    bp_path = Path(tmpdir) / "blueprint.db"
    user_path = Path(tmpdir) / "user.db"

    # 创建空数据库（仅建表，不插入数据）
    for p in (ref_path, mkt_path, bp_path, user_path):
        conn = sqlite3.connect(str(p))
        conn.close()

    db_paths = {"ref": str(ref_path), "mkt": str(mkt_path), "bp": str(bp_path), "user": str(user_path)}

    saved = dict(DB_PATH_MAP)
    DB_PATH_MAP.update(db_paths)
    get_db().close_all()

    db = DatabaseManager()
    yield db

    DB_PATH_MAP.clear()
    DB_PATH_MAP.update(saved)
    get_db().close_all()  # 清共享单例缓存的临时库连接，防泄漏污染后续测试
    shutil.rmtree(tmpdir, ignore_errors=True)


@pytest.fixture(autouse=True)
def _pin_default_test_language(monkeypatch: pytest.MonkeyPatch) -> None:
    """固定测试环境未显式配置语言时的默认探测结果为 zh-CN，消除 Linux CI 英文 locale 漂移。"""
    from services.infra import user_settings

    monkeypatch.setattr(user_settings, "detect_system_language", lambda: "zh-CN")


@pytest.fixture
def sample_char_config():
    """返回一个标准的角色配置 dict，含满级技能和 Jita 声望"""
    return {
        "skills": {
            "工业理论": 5,
            "高级工业理论": 5,
            "经纪人关系学": 5,
            "高级经纪人关系学": 5,
            "会计学": 5,
        },
        "market": {
            "jita": {"faction_standing": 6.7, "corp_standing": 5.0},
        },
    }
