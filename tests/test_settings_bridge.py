"""验证 SettingsBridge 异步模型拉取、连接测试、备份信号及 SpinBox/主题防重入行为。"""

from __future__ import annotations

import pytest

from services import ai_settings, db_backup
from ui_qml.bridge.settings_bridge import SettingsBridge
from ui_qml.theme import registry as theme


class _FakeAiClient:
    def __init__(self, config: ai_settings.AiConfig) -> None:
        self._config = config

    def list_models(self) -> list[str]:
        return ["deepseek-chat", "deepseek-reasoner"]

    def test_connection(self) -> tuple[bool, str]:
        return True, "连接正常"


def test_fetch_ai_models_and_test_connection_async(qtbot, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("services.ai_client.AiClient", _FakeAiClient)
    bridge = SettingsBridge()

    with qtbot.waitSignal(bridge.aiModelsFetched, timeout=3000) as fetched:
        bridge.fetchAiModels("https://api.example.com/v1", "sk-test")
    assert fetched.args == [True, ["deepseek-chat", "deepseek-reasoner"], "拿到 2 个模型"]
    assert bridge.aiModelsLoading is False
    assert bridge.aiModels == ["deepseek-chat", "deepseek-reasoner"]

    with qtbot.waitSignal(bridge.aiConnectionTested, timeout=3000) as tested:
        bridge.testAiConnection("https://api.example.com/v1", "deepseek-chat", "sk-test")
    assert tested.args == [True, "成功：连接正常"]
    assert bridge.aiTestLoading is False


def test_backup_now_async_emits_signal(qtbot, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(db_backup, "backup_user_db", lambda keep=0: "/tmp/user-2026.db")
    monkeypatch.setattr(db_backup, "list_backups", lambda: ["/tmp/user-2026.db"])
    bridge = SettingsBridge()

    with qtbot.waitSignal(bridge.backupFinished, timeout=3000) as done:
        bridge.backupNow()
    assert done.args[0] is True
    assert "user-2026.db" in done.args[1]
    assert bridge.backupBusy is False
    assert bridge.backupItems == ["user-2026.db"]


def test_spinbox_updates_do_not_rescan_backups_or_decrypt_ai_config(qtbot, monkeypatch: pytest.MonkeyPatch) -> None:
    list_calls = 0
    orig_list = db_backup.list_backups

    def _counting_list() -> list[str]:
        nonlocal list_calls
        list_calls += 1
        return orig_list()

    load_calls = 0
    orig_load = ai_settings.load_ai_config

    def _counting_load() -> ai_settings.AiConfig:
        nonlocal load_calls
        load_calls += 1
        return orig_load()

    monkeypatch.setattr(db_backup, "list_backups", _counting_list)
    monkeypatch.setattr(ai_settings, "load_ai_config", _counting_load)

    bridge = SettingsBridge()
    list_calls_after_init = list_calls
    load_calls_after_init = load_calls
    orig_keep = bridge.backupKeep

    try:
        bridge.setInterval(15)
        bridge.setFontSize(14)
        bridge.setBackupKeep(5)
        _ = bridge.backupItems
        _ = bridge.aiModels

        assert list_calls == list_calls_after_init
        assert load_calls == load_calls_after_init
    finally:
        bridge.setBackupKeep(orig_keep)  # type: ignore[arg-type]


def test_apply_theme_and_font_scale_notifies_once(qtbot) -> None:
    class _Host:
        def __init__(self) -> None:
            self.notify_count = 0
            self._update_interval_minutes = 0
            self._auto_update_enabled = False

        def _on_theme_changed(self) -> None:
            self.notify_count += 1

        def _save_settings(self) -> None:
            pass

        def _stop_price_timer(self) -> None:
            pass

    orig_theme = theme.current_theme()
    orig_scale = theme.FONT_SCALE
    other_theme = next(tid for tid in theme.THEME_REGISTRY if tid != orig_theme)
    host = _Host()
    try:
        bridge = SettingsBridge(host)
        bridge.themeSelector.set_current(other_theme)  # type: ignore[attr-defined]
        bridge.setFontSize(round(theme.BASE_FONT_PX * orig_scale) + 1)
        bridge.apply()
        assert host.notify_count == 1
    finally:
        theme.apply_theme(orig_theme)
        theme.set_font_scale(orig_scale)
