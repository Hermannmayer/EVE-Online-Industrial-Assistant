"""莱茵生命主题与动效系统测试：注册表、16 键一致性、强调色预设、持久化与 QML 编译。"""

from __future__ import annotations

from pathlib import Path

import pytest

from ui_qml.bridge.theme_bridge import COLOR_TOKENS
from ui_qml.theme import registry as theme

_QML_ROOT = Path(__file__).resolve().parent.parent / "ui_qml" / "qml"


def test_rhine_themes_registered_with_exact_16_keys() -> None:
    assert set(theme.THEME_REGISTRY.keys()) == {"rhine-lab-dark", "rhine-lab-light"}
    assert "fluent-dark" not in theme.THEME_REGISTRY
    assert "fluent-light" not in theme.THEME_REGISTRY
    assert theme.THEME_REGISTRY["rhine-lab-dark"]["name_zh"] == "深色主题"
    assert theme.THEME_REGISTRY["rhine-lab-light"]["name_zh"] == "浅色主题"

    expected = set(COLOR_TOKENS)
    for tid in ("rhine-lab-dark", "rhine-lab-light"):
        spec = theme.THEME_REGISTRY[tid]
        assert set(spec["colors"].keys()) == expected
        assert spec["radius"] == 2


def test_rhine_dark_is_default_and_toggle_stays_in_family(monkeypatch: pytest.MonkeyPatch) -> None:
    saved: dict = {}
    monkeypatch.setattr("services.user_settings.load_settings", lambda: dict(saved))
    monkeypatch.setattr("services.user_settings.save_settings", lambda patch: saved.update(patch))

    orig_theme = theme.current_theme()
    try:
        assert theme.load_theme_preference() == "rhine-lab-dark"

        assert theme._resolve_theme_id("fluent-dark") == "rhine-lab-dark"
        assert theme._resolve_theme_id("fluent-light") == "rhine-lab-light"
        assert theme._resolve_theme_id("nonexistent-theme") == "rhine-lab-dark"

        theme.apply_theme("rhine-lab-dark")
        assert theme.is_rhine_theme() is True
        assert theme.toggle_theme() == "rhine-lab-light"
        assert theme.toggle_theme() == "rhine-lab-dark"

        theme.apply_theme("fluent-light")
        assert theme.current_theme() == "rhine-lab-light"
        assert theme.toggle_theme() == "rhine-lab-dark"
    finally:
        theme.apply_theme(orig_theme)


def test_rhine_options_accent_override_and_persistence(monkeypatch: pytest.MonkeyPatch) -> None:
    saved: dict = {}
    monkeypatch.setattr("services.user_settings.load_settings", lambda: dict(saved))
    monkeypatch.setattr("services.user_settings.save_settings", lambda patch: saved.update(patch))

    orig_theme = theme.current_theme()
    orig_opts = theme.get_rhine_options()
    try:
        theme.apply_theme("rhine-lab-dark")

        assert theme.set_rhine_option("accent", "green") is True
        assert theme.PRIMARY == theme.RHINE_ACCENT_PRESETS["green"]["dark"]
        assert saved["rhine"]["accent"] == "green"

        assert theme.set_rhine_option("bg_mode", "grid") is True
        assert theme.set_rhine_option("transition", "glitch") is True
        assert theme.set_rhine_option("logo_style", "plate") is True
        assert theme.set_rhine_option("toast_enabled", False) is True
        assert theme.set_rhine_option("invalid_key", "x") is False
        assert theme.set_rhine_option("bg_mode", "invalid") is False

        reloaded = theme.load_rhine_options()
        assert reloaded["accent"] == "green"
        assert reloaded["bg_mode"] == "grid"
        assert reloaded["transition"] == "glitch"
        assert reloaded["logo_style"] == "plate"
        assert reloaded["toast_enabled"] is False
    finally:
        for k, v in orig_opts.items():
            theme.set_rhine_option(k, v)
        theme.apply_theme(orig_theme)


def test_splash_qml_has_no_qtquick_controls_and_no_canvas() -> None:
    splash_src = (_QML_ROOT / "shell" / "Splash.qml").read_text(encoding="utf-8")
    assert not any(line.strip().startswith("import QtQuick.Controls") for line in splash_src.splitlines())
    for rel in (
        "shell/Splash.qml",
        "shell/RhineBackground.qml",
        "shell/RhineTransitionOverlay.qml",
        "shell/RhineToastOverlay.qml",
        "shell/ShellNavPanel.qml",
    ):
        text = (_QML_ROOT / rel).read_text(encoding="utf-8")
        assert "Canvas {" not in text, f"{rel} 不允许使用 Canvas"


@pytest.mark.ui
def test_rhine_qml_components_compile_cleanly(qapp) -> None:
    from PySide6.QtCore import QUrl
    from PySide6.QtQml import QQmlComponent, QQmlEngine

    from ui_qml.bridge.theme_bridge import CONTEXT_NAME, ThemeBridge

    engine = QQmlEngine()
    bridge = ThemeBridge()
    engine.rootContext().setContextProperty(CONTEXT_NAME, bridge)

    qml_files = [
        "shell/Splash.qml",
        "shell/RhineBackground.qml",
        "shell/RhineTransitionOverlay.qml",
        "shell/RhineToastOverlay.qml",
        "shell/ShellNavPanel.qml",
        "shell/Main.qml",
        "shell/AiChatOverlay.qml",
        "components/FCard.qml",
        "components/FButton.qml",
        "dialogs/SettingsDialog.qml",
    ]
    for rel in qml_files:
        path = _QML_ROOT / rel
        comp = QQmlComponent(engine, QUrl.fromLocalFile(str(path)))
        errors = [e.toString() for e in comp.errors()]
        assert not comp.isError(), f"{rel} 编译失败: {errors}"
    bridge.detach()
