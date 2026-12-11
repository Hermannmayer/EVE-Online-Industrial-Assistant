"""基础工具与构建启动测试：日志、路径、格式化、热重载、崩溃转储、环境守卫、发布打包与 dev 启动器。"""

from __future__ import annotations

import logging
import os
import sqlite3
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import build_release as br
import dev
from core import hot_reload, paths
from core.diagnostics import _thread_excepthook, install_background_hooks, write_crash_dump
from core.formatting import fmt_isk_exact, fmt_tag
from core.logger import log, prune_logs, prune_temp_workspaces, set_debug
from core.paths import (
    app_root,
    blueprint_db_path,
    data_dir,
    database_dir,
    database_path,
    icon_cache_dir,
    is_frozen,
    market_db_path,
    reference_db_path,
    user_db_path,
)
from tests.conftest import offscreen_is_forbidden

pytestmark = pytest.mark.fast


# ── core.formatting ──────────────────────────────────────────────


@pytest.mark.parametrize(
    ("daily_profit", "expected"),
    [
        (50_000_000, "0.5亿 S"),
        (10_000_000, "1000万 A"),
        (1_000_000, "100万 B"),
        (100_000, "10万 C"),
        (50_000, "5万 D"),
    ],
    ids=["S", "A", "B", "C", "D"],
)
def test_fmt_tag_ranks(daily_profit, expected):
    assert fmt_tag(daily_profit) == expected


def test_fmt_tag_veto_wins_over_rank():
    assert fmt_tag(100_000_000, veto="no_depth") == "✗"


def test_fmt_isk_exact_keeps_full_precision():
    assert fmt_isk_exact(1234.5) == "1,234.50"


# ── core.hot_reload ──────────────────────────────────────────────


class TestHotReload:
    @pytest.fixture(autouse=True)
    def _isolate_data_dir(self, monkeypatch, tmp_path):
        monkeypatch.setattr(hot_reload, "_DATA_DIR", tmp_path)
        monkeypatch.setattr(hot_reload, "TRIGGER_FILE", tmp_path / ".hot_reload_trigger")
        monkeypatch.setattr(hot_reload, "STATE_FILE", tmp_path / ".hot_reload_state")

    def test_write_and_read_state(self):
        state = {"version": 1, "current_page": "query", "pages": {"query": {"search_text": "test"}}}
        hot_reload.write_state(state)
        assert hot_reload.read_state() == state
        hot_reload.clear_state()
        assert hot_reload.read_state() is None

    def test_trigger_cycle(self):
        hot_reload.clear_trigger()
        assert not hot_reload.is_triggered()
        hot_reload.write_trigger()
        assert hot_reload.is_triggered()
        hot_reload.clear_trigger()
        assert not hot_reload.is_triggered()

    def test_clear_all(self):
        hot_reload.write_trigger()
        hot_reload.write_state({"k": "v"})
        hot_reload.clear_all()
        assert not hot_reload.is_triggered()
        assert hot_reload.read_state() is None


# ── core.paths ───────────────────────────────────────────────────


class TestAppRoot:
    def test_app_root_contains_main_py(self):
        root = app_root()
        assert os.path.isfile(os.path.join(root, "Main.py"))

    def test_app_root_is_absolute(self):
        assert os.path.isabs(app_root())


class TestDatabaseDir:
    def test_database_dir_is_under_app_root(self):
        assert database_dir() == os.path.join(app_root(), "database")


class TestDatabasePaths:
    def test_all_db_paths_under_database_dir(self):
        expected = {
            reference_db_path: "reference.db",
            market_db_path: "market.db",
            user_db_path: "user.db",
            blueprint_db_path: "blueprint.db",
        }
        for fn, filename in expected.items():
            assert fn() == os.path.join(database_dir(), filename), fn.__name__


class TestDataPaths:
    def test_icon_cache_under_data_dir(self):
        assert icon_cache_dir() == os.path.join(data_dir(), "caches", "icons")


class TestFrozenBoundary:
    def test_app_root_frozen_uses_executable_dir(self, monkeypatch):
        monkeypatch.setattr("sys.frozen", True, raising=False)
        assert app_root() == os.path.dirname(sys.executable)

    def test_frozen_flag_off_by_default(self, monkeypatch):
        monkeypatch.delattr("sys.frozen", raising=False)
        assert is_frozen() is False

    def test_app_root_env_override_wins(self, monkeypatch):
        monkeypatch.setenv("EVE_ASSISTANT_APP_ROOT", "C:/fake/release/env")
        monkeypatch.setattr("sys.frozen", True, raising=False)
        assert app_root() == "C:/fake/release/env"
        assert database_dir() == os.path.join("C:/fake/release/env", "database")
        assert data_dir() == os.path.join("C:/fake/release/env", "data")

    def test_app_root_env_unset_uses_dev(self, monkeypatch):
        monkeypatch.delenv("EVE_ASSISTANT_APP_ROOT", raising=False)
        monkeypatch.delattr("sys.frozen", raising=False)
        assert app_root() == str(Path(__file__).resolve().parents[1])


class TestCompatBoundary:
    def test_database_path_differs_from_all_split_dbs(self):
        split_dbs = [
            reference_db_path(),
            market_db_path(),
            user_db_path(),
            blueprint_db_path(),
        ]
        assert database_path() not in split_dbs

    def test_database_path_is_under_database_dir(self):
        assert database_path() == os.path.join(database_dir(), "items.db")


# ── core.logger ──────────────────────────────────────────────────


def test_logger_default_level():
    assert log._logger.level == logging.DEBUG
    console_handlers = [h for h in log._logger.handlers if isinstance(h, logging.StreamHandler)]
    assert len(console_handlers) > 0
    assert console_handlers[0].level == logging.INFO


def test_file_handler_level_is_info(tmp_path, monkeypatch):
    import core.logger as logger_mod

    monkeypatch.setattr(logger_mod, "log_dir", lambda: tmp_path / "logs")
    lgr = logger_mod._Logger(name="eve-assistant-test-info")
    fhs = [h for h in lgr._logger.handlers if isinstance(h, logging.FileHandler)]
    assert fhs, "应挂载文件 handler"
    assert all(h.level == logging.INFO for h in fhs)

    lgr.info("功能运行信息")
    logfile = next(tmp_path.glob("logs/app_*.log"))
    assert "功能运行信息" in logfile.read_text(encoding="utf-8")


def test_set_debug_hits_file_handler(tmp_path, monkeypatch):
    import core.logger as logger_mod

    monkeypatch.setattr(logger_mod, "log_dir", lambda: tmp_path / "logs")
    logger_mod._Logger(name="eve-assistant-test-setdebug")

    console = next(
        h
        for h in log._logger.handlers
        if isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler)
    )
    set_debug(True)
    try:
        assert console.level == logging.DEBUG
    finally:
        set_debug(False)
        assert console.level == logging.INFO


def test_prune_logs_removes_expired_only(tmp_path):
    now = time.time()
    logs = tmp_path / "logs"
    crashes = tmp_path / "crashes"
    logs.mkdir()
    crashes.mkdir()

    old_log = logs / "app_20200101.log"
    old_log.write_text("old", encoding="utf-8")
    os.utime(old_log, (now - 20 * 86400, now - 20 * 86400))

    fresh_log = logs / "app_20260830.log"
    fresh_log.write_text("fresh", encoding="utf-8")
    os.utime(fresh_log, (now - 1 * 86400, now - 1 * 86400))

    old_crash = crashes / "crash_old.log"
    old_crash.write_text("old", encoding="utf-8")
    os.utime(old_crash, (now - 30 * 86400, now - 30 * 86400))

    keep_crash = crashes / "crash_keep.log"
    keep_crash.write_text("fresh", encoding="utf-8")
    os.utime(keep_crash, (now - 5, now - 5))

    unrelated = logs / "unrelated.txt"
    unrelated.write_text("x", encoding="utf-8")
    os.utime(unrelated, (now - 30 * 86400, now - 30 * 86400))

    removed = prune_logs(logs, crashes)

    assert removed == 2
    assert not old_log.exists()
    assert fresh_log.exists()
    assert not old_crash.exists()
    assert keep_crash.exists()
    assert unrelated.exists()


def test_prune_temp_workspaces_spares_unrelated_names_and_files(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    now = time.time()

    old_hit = tmp_path / "eve-shell-check-old"
    old_hit.mkdir()
    os.utime(old_hit, (now - 10 * 86400, now - 10 * 86400))

    fresh_hit = tmp_path / "eve-shell-check-fresh"
    fresh_hit.mkdir()

    unrelated = tmp_path / "some-other-tool"
    unrelated.mkdir()
    os.utime(unrelated, (now - 30 * 86400, now - 30 * 86400))

    same_name_file = tmp_path / "eve-shell-check-file"
    same_name_file.write_text("x", encoding="utf-8")
    os.utime(same_name_file, (now - 30 * 86400, now - 30 * 86400))

    removed = prune_temp_workspaces()

    assert removed == 1
    assert not old_hit.exists()
    assert fresh_hit.exists()
    assert unrelated.exists()
    assert same_name_file.exists()


# ── core.diagnostics ─────────────────────────────────────────────


def test_write_crash_dump_contains_header_and_traceback(tmp_path):
    try:
        raise ValueError("syndrome boom")
    except ValueError:
        exc_info = sys.exc_info()

    crash_file = write_crash_dump(exc_info, crash_dir=tmp_path)

    assert crash_file is not None
    assert crash_file.name.startswith("crash_")
    assert crash_file.name.endswith(".log")
    text = crash_file.read_text(encoding="utf-8")
    assert text.startswith("=")
    assert "崩溃转储" in text
    assert "app_version" in text
    assert "ValueError" in text
    assert "syndrome boom" in text


def test_write_crash_dump_accepts_bare_exception(tmp_path):
    crash_file = write_crash_dump(ValueError("bare"), crash_dir=tmp_path)
    assert crash_file is not None
    assert "ValueError" in crash_file.read_text(encoding="utf-8")


def test_thread_excepthook_writes_crash_file(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "crashes_dir", lambda: tmp_path / "crashes")

    captured = {}

    def spy(args):
        captured["args"] = args

    orig = threading.excepthook
    threading.excepthook = spy
    try:

        def boom():
            raise RuntimeError("thread boom")

        t = threading.Thread(target=boom)
        t.start()
        t.join()
    finally:
        threading.excepthook = orig

    assert "args" in captured, "真实线程异常应触发 threading.excepthook"
    _thread_excepthook(captured["args"])
    files = list((tmp_path / "crashes").glob("crash_*.log"))
    assert files
    assert "thread boom" in files[0].read_text(encoding="utf-8")


def test_install_background_hooks_registers_thread_excepthook(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "crashes_dir", lambda: tmp_path / "crashes")
    install_background_hooks()
    assert threading.excepthook is _thread_excepthook
    install_background_hooks()


# ── tests.conftest offscreen guard ───────────────────────────────


@pytest.mark.parametrize(
    ("platform_name", "qpa_platform", "allow_env", "expected"),
    [
        ("win32", "offscreen", "", True),
        ("win32", "OFFSCREEN ", "", True),
        ("win32", "offscreen", "1", False),
        ("win32", "", "", False),
        ("win32", "minimal", "", False),
        ("linux", "offscreen", "", False),
        ("darwin", "offscreen", "", False),
    ],
)
def test_offscreen_guard_only_refuses_windows(platform_name, qpa_platform, allow_env, expected):
    assert offscreen_is_forbidden(platform_name, qpa_platform, allow_env) is expected


# ── build_release ────────────────────────────────────────────────


def _make_release_src(tmp_path: Path) -> Path:
    (tmp_path / "database").mkdir()
    for name in ("reference.db", "blueprint.db", "user.db"):
        sqlite3.connect(str(tmp_path / "database" / name)).close()
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "terminology.json").write_text("{}", encoding="utf-8")
    (tmp_path / "data" / "mfg_browser_settings.json").write_text("{}", encoding="utf-8")
    (tmp_path / "data" / "sde.zip").write_bytes(b"x" * 10)
    (tmp_path / "data" / "universe_data.json").write_text("{}", encoding="utf-8")
    (tmp_path / "data" / "caches").mkdir()
    (tmp_path / "README.md").write_text("readme", encoding="utf-8")
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "EVE商人助手.exe").write_bytes(b"exe")
    return tmp_path


def _patch_release_paths(monkeypatch, src: Path, tmp_path: Path) -> Path:
    release = tmp_path / "release"
    monkeypatch.setattr(br, "PROJECT_ROOT", str(src))
    monkeypatch.setattr(br, "DIST_DIR", str(src / "dist"))
    monkeypatch.setattr(br, "BUILD_EXE_DIR", str(src / "build_exe"))
    monkeypatch.setattr(br, "RELEASE_DIR", str(release))
    return release


def test_organize_release_copies_whitelist_only(tmp_path, monkeypatch):
    src = _make_release_src(tmp_path)
    release = _patch_release_paths(monkeypatch, src, tmp_path)

    br.organize_release()

    assert sorted(p.name for p in (release / "database").iterdir()) == ["blueprint.db", "reference.db"]
    assert sorted(p.name for p in (release / "data").iterdir()) == [
        "mfg_browser_settings.json",
        "terminology.json",
    ]
    assert (release / "EVE商人助手.exe").exists()
    assert (release / "README.md").exists()


def test_organize_release_fails_without_template_db(tmp_path, monkeypatch):
    src = _make_release_src(tmp_path)
    (src / "database" / "reference.db").unlink()
    _patch_release_paths(monkeypatch, src, tmp_path)

    with pytest.raises(SystemExit):
        br.organize_release()


def test_organize_release_fails_without_whitelisted_data_file(tmp_path, monkeypatch):
    src = _make_release_src(tmp_path)
    (src / "data" / "terminology.json").unlink()
    _patch_release_paths(monkeypatch, src, tmp_path)

    with pytest.raises(SystemExit):
        br.organize_release()


def test_organize_release_checkpoints_wal_before_copy(tmp_path, monkeypatch):
    src = _make_release_src(tmp_path)
    db = src / "database" / "reference.db"
    db.unlink()
    conn = sqlite3.connect(str(db))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE t (v INTEGER)")
    conn.execute("INSERT INTO t VALUES (1)")
    conn.commit()
    try:
        release = _patch_release_paths(monkeypatch, src, tmp_path)
        br.organize_release()

        copied = sqlite3.connect(str(release / "database" / "reference.db"))
        try:
            assert copied.execute("SELECT count(*) FROM t").fetchone()[0] == 1
        finally:
            copied.close()
    finally:
        conn.close()


# ── dev launcher ─────────────────────────────────────────────────


def test_build_args_includes_hot_reload():
    args = dev.build_args(debug=False)
    assert str(dev.ROOT / "Main.py") in args
    assert "--hot-reload" in args
    assert "--debug" not in args


def test_build_args_debug_combo():
    args = dev.build_args(debug=True)
    assert "--hot-reload" in args
    assert "--debug" in args


def test_start_app_passes_args_to_popen(monkeypatch):
    captured = {}

    def fake_popen(args, **kw):
        captured["args"] = args
        captured["kw"] = kw
        return MagicMock()

    monkeypatch.setattr(dev.subprocess, "Popen", fake_popen)
    dev.start_app(debug=True)
    assert captured["kw"]["cwd"] == dev.ROOT
    assert "--hot-reload" in captured["args"]
    assert "--debug" in captured["args"]


def test_main_acquires_and_releases_dev_lock(monkeypatch, tmp_path):
    monkeypatch.setattr(dev, "DEV_LOCK", tmp_path / "dev.lock")
    monkeypatch.setattr(dev, "_run", MagicMock())
    calls = []
    monkeypatch.setattr(dev, "try_lock", lambda **kw: calls.append(("try", kw)) or True)
    monkeypatch.setattr(dev, "unlock", lambda **kw: calls.append(("unlock", kw)))
    dev.main()
    assert calls == [
        ("try", {"lock_file": tmp_path / "dev.lock"}),
        ("unlock", {"lock_file": tmp_path / "dev.lock"}),
    ]
    dev._run.assert_called_once_with()


def test_main_exits_1_when_lock_failed(monkeypatch, tmp_path):
    monkeypatch.setattr(dev, "DEV_LOCK", tmp_path / "dev.lock")
    monkeypatch.setattr(dev, "try_lock", lambda **kw: False)
    monkeypatch.setattr(dev, "_run", MagicMock())
    with pytest.raises(SystemExit) as e:
        dev.main()
    assert e.value.code == 1


def test_mtime_changed_ignores_unchanged(tmp_path):
    f = tmp_path / "x.py"
    f.write_text("a", encoding="utf-8")
    base = {os.path.normcase(str(f.resolve())): f.stat().st_mtime}
    assert dev._mtime_changed(base, f) is False
    assert base[os.path.normcase(str(f.resolve()))] == f.stat().st_mtime


def test_mtime_changed_detects_real_edit(tmp_path):
    f = tmp_path / "x.py"
    f.write_text("a", encoding="utf-8")
    st = f.stat()
    base = {os.path.normcase(str(f.resolve())): st.st_mtime}
    os.utime(f, (st.st_atime, st.st_mtime + 10))
    assert dev._mtime_changed(base, f) is True
    assert base[os.path.normcase(str(f.resolve()))] == pytest.approx(f.stat().st_mtime)


def test_mtime_changed_new_file_is_change(tmp_path):
    f = tmp_path / "new.py"
    f.write_text("x", encoding="utf-8")
    assert dev._mtime_changed({}, f) is True


def test_wait_and_cleanup_settles_after_force_kill(monkeypatch):
    proc = MagicMock()
    proc.poll.return_value = None
    sleeps: list[float] = []
    calls = {"n": 0}

    def _wait(_timeout):
        calls["n"] += 1
        if calls["n"] in (1, 2):
            raise dev.subprocess.TimeoutExpired(dev.build_args(), 5)
        return 0

    proc.wait.side_effect = _wait
    monkeypatch.setattr(dev, "write_trigger", MagicMock())
    monkeypatch.setattr(dev, "time", SimpleNamespace(sleep=sleeps.append))

    dev._wait_and_cleanup(proc)

    assert sleeps == [dev.FORCE_KILL_SETTLE]
    proc.terminate.assert_called_once_with()
    proc.kill.assert_called_once_with()


def test_restart_state_continuous_changes_push_debounce():
    s = dev.RestartState(debounce=12.0, cooldown=15.0)
    s.on_change(0)
    s.on_change(4)
    s.on_change(8)
    assert s.should_restart(9) is False
    assert s.should_restart(19) is False
    assert s.should_restart(20) is True


def test_restart_state_batch_fires_once_then_cooldown():
    s = dev.RestartState(debounce=12.0, cooldown=15.0)
    s.on_change(0)
    assert s.should_restart(12) is True
    s.mark_restarted(12)
    assert s.should_restart(20) is False
    assert s.should_restart(30) is False
    s.on_change(30)
    assert s.should_restart(41) is False
    assert s.should_restart(42) is True


def test_restart_state_change_during_cooldown_still_counts():
    s = dev.RestartState(debounce=12.0, cooldown=15.0)
    s.on_change(0)
    s.mark_restarted(12)
    s.on_change(13)
    assert s.should_restart(20) is False
    assert s.should_restart(26) is False
    assert s.should_restart(27) is True


def test_restart_state_no_change_no_restart():
    s = dev.RestartState(debounce=12.0, cooldown=15.0)
    assert s.should_restart(1000) is False


def test_ignore_dirs_excludes_background_agent_files():
    for d in (".claude", "tests", "scripts", "tools", "data", "database", "docs", "build"):
        assert d in dev.IGNORE_DIRS, f"缺少 IGNORE_DIRS 条目: {d}"


def test_is_watched_path_filters_background_vs_source(tmp_path):
    wat = dev._is_watched_path
    root = tmp_path
    assert wat(root / "core" / "logger.py") is True
    assert wat(root / "services" / "plan_decompose.py") is True
    assert wat(root / "ui_qml" / "views" / "industry_view.py") is True
    assert wat(root / "Main.py") is True
    assert wat(root / ".claude" / "worktrees" / "z" / "dev.py") is False
    assert wat(root / "tests" / "test_dev.py") is False
    assert wat(root / "scripts" / "migrate_split_db.py") is False
    assert wat(root / "tools" / "some_script.py") is False
    assert wat(root / "data" / "settings.json") is False
    assert wat(root / "database" / "user.db") is False
    assert wat(root / "docs" / "x.md") is False


def test_agent_edit_sequence_restarts_once_after_quiet(tmp_path):
    root = tmp_path
    core = root / "core"
    core.mkdir()
    tests_dir = root / "tests"
    tests_dir.mkdir()
    wt = root / ".claude" / "worktrees" / "z"
    wt.mkdir(parents=True)

    src = core / "logger.py"
    tst = tests_dir / "test_x.py"
    work = wt / "dev.py"
    for p in (src, tst, work):
        p.write_text("a", encoding="utf-8")

    state = dev.RestartState(debounce=12.0, cooldown=15.0)
    known = {os.path.normcase(str(p)): p.stat().st_mtime for p in (src, tst, work)}

    def _agent_edit(path: Path) -> bool:
        st = path.stat()
        os.utime(path, (st.st_atime, st.st_mtime + 1))
        if not dev._is_watched_path(path):
            return False
        if not dev._mtime_changed(known, path):
            return False
        state.on_change(1.0)
        return True

    assert _agent_edit(tst) is False
    assert _agent_edit(work) is False
    assert state.restart_scheduled is False

    assert _agent_edit(src) is True
    assert state.restart_scheduled is True
    assert state.should_restart(1.0) is False
    assert state.should_restart(12.0) is False
    assert state.should_restart(13.0) is True

    state.mark_restarted(13.0)
    assert state.should_restart(20.0) is False


def _fake_proc():
    class _FakeProc:
        def wait(self) -> int:
            return 0

    return _FakeProc()


def _spawn_fresh(monkeypatch, tmp_path, keep: bool, seed_existing: bool = False):
    env_dir = tmp_path / "fresh_env"
    if seed_existing:
        env_dir.mkdir(parents=True, exist_ok=True)
        (env_dir / "database").mkdir(exist_ok=True)
        marker = env_dir / "database" / "reference.db"
        marker.write_text("old-data", encoding="utf-8")
        assert marker.exists()
    monkeypatch.setattr(dev, "FRESH_ENV_DIR", env_dir)

    spawned: dict = {}

    def fake_popen(cmd, cwd, env):
        spawned["cmd"] = cmd
        spawned["cwd"] = cwd
        spawned["env"] = env
        return _fake_proc()

    monkeypatch.setattr(dev.subprocess, "Popen", fake_popen)
    dev.start_fresh(keep=keep)
    return spawned, env_dir


class TestStartFresh:
    def test_reset_cleans_old_data(self, monkeypatch, tmp_path):
        spawned, env_dir = _spawn_fresh(monkeypatch, tmp_path, keep=False, seed_existing=True)
        marker = env_dir / "database" / "reference.db"
        assert not marker.exists(), "重置模式应清空旧数据"
        assert env_dir.is_dir(), "隔离目录应已重建"
        assert spawned["cmd"] == [sys.executable, str(dev.ROOT / "Main.py"), "--force"]
        assert spawned["env"][dev.FRESH_ENV_VAR] == str(env_dir)
        assert "--hot-reload" not in spawned["cmd"]

    def test_keep_preserves_data(self, monkeypatch, tmp_path):
        spawned, env_dir = _spawn_fresh(monkeypatch, tmp_path, keep=True, seed_existing=True)
        marker = env_dir / "database" / "reference.db"
        assert marker.exists(), "keep 模式应保留旧数据"
        assert marker.read_text(encoding="utf-8") == "old-data"
        assert spawned["env"][dev.FRESH_ENV_VAR] == str(env_dir)

    def test_fresh_env_under_project_root(self):
        assert dev.FRESH_ENV_DIR == dev.ROOT / "fresh_env"
