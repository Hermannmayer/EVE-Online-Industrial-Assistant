"""QML 外壳（阶段 5 / 批次 6.1）的护栏。

这一批把主窗口从 `QMainWindow` 换成 `QQuickView`，**页面宿主必须跟着从
`QQuickWidget` 变成 `QQuickItem`** —— `QQuickWidget` 是 QWidget，Qt 明确不支持
嵌进 `QQuickWindow`。这条不变量的失败方式很隐蔽：QML 照旧能加载、页面照旧能建，
只是**永远不显示**（或整块空白）。所以单列一条断言钉死「页面不是 QWidget」。

其余几条护栏对着外壳对页面承诺的接口：切页只显示一个、状态栏/进度条能到 QML、
状态存取能把当前页带过去。

批次 6.2 删掉了 Widgets 外壳与它的 `EVE_WIDGETS_SHELL` 回退开关（连同回退页一起），
所以「回退开关可用」那条护栏也一并删了 —— 没有另一套外壳可回。
"""

from __future__ import annotations

import asyncio
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QObject, QThread, QTimer, Signal
from PySide6.QtQml import QQmlEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtWidgets import QWidget

from ui_qml.constants import NAV_TREE
from ui_qml.shell_window import ShellWindow, ShellWindowBridge
from ui_qml.splash_window import SplashScreen, _FallbackSplash

pytestmark = pytest.mark.ui

#: 导航树里的页面 key（顺序即 `NAV_TREE` 的显示顺序）
_KEYS = [key for key, _label, _icon, _color in NAV_TREE]


@pytest.fixture(autouse=True)
def _no_price_network(monkeypatch):
    """掐掉启动即发的价格检查：它是真 QThread + 真 ESI。

    （「每天一次的自动备份」由 conftest 的 `no_auto_daily_backup` 全局关掉 —— 那是
    写磁盘 + 写 settings.json 的副作用，不止本文件受影响。）
    """
    monkeypatch.setattr(ShellWindow, "_init_price_check", lambda self: None)


def _make_mock_inv_mgr():
    from unittest.mock import MagicMock

    cursor = MagicMock()
    cursor.fetchone.return_value = None
    cursor.fetchall.return_value = []
    conn = MagicMock()
    conn.cursor.return_value = cursor
    conn.execute.return_value = cursor
    conn.executescript = MagicMock()
    cm = MagicMock()
    cm.__enter__ = MagicMock(return_value=conn)
    cm.__exit__ = MagicMock(return_value=False)
    mgr = MagicMock()
    mgr.connect.return_value = cm
    return mgr


@pytest.fixture(scope="module")
def shell(app):
    """模块级只读 QML 外壳：供非破坏性用例共享，避免 12 次重复装载。"""
    import tempfile
    from pathlib import Path
    from unittest.mock import patch

    from bootstrap import container as _bootstrap_container

    mock_mgr = _make_mock_inv_mgr()
    real = _bootstrap_container._container
    saved_state = dict(vars(real)) if real is not None else None
    tmpdir = tempfile.mkdtemp(prefix="qml_shell_mod_")

    with (
        patch.object(ShellWindow, "_init_price_check", lambda self: None),
        patch("services.user_settings.get_backup_enabled", lambda: False),
        patch("services.user_settings.SETTINGS_PATH", str(Path(tmpdir) / "settings.json")),
        patch("ui_qml.shell_window.window_geometry_file", lambda: str(Path(tmpdir) / "window_geometry.json")),
        patch("services.inventory_manager._default_db", mock_mgr),
        patch("services.database_manager.get_db", return_value=mock_mgr),
        patch("core.container.get_container") as mock_cont,
        patch("services.plan_service.get_container") as mock_plan_cont,
    ):
        cont = mock_cont.return_value
        cont.db = mock_mgr
        mock_plan_cont.return_value = cont
        win = ShellWindow()
        try:
            yield win
        finally:
            win.close()
            win.deleteLater()
            app.processEvents()
            if real is not None and saved_state is not None:
                vars(real).clear()
                vars(real).update(saved_state)
            elif real is None and _bootstrap_container._container is not None:
                _bootstrap_container._container = None
            import shutil

            shutil.rmtree(tmpdir, ignore_errors=True)


@pytest.fixture
def fresh_shell(app, mock_db, monkeypatch):
    """独立函数级 QML 外壳：供关闭/销毁/线程收尾等破坏性用例使用。"""
    monkeypatch.setattr("services.inventory_manager._default_db", _make_mock_inv_mgr())

    win = ShellWindow()
    yield win
    win.close()
    win.deleteLater()


# ── 1. 页面宿主形态（本批次的核心不变量）────────────────────


def test_every_page_is_a_qml_item_not_a_widget(shell):
    """页面必须是 `QQuickItem` —— 默认启动懒加载首屏，遍历导航后全部按需装载。"""
    assert len(shell._pages) == 1, "启动时应仅预载首屏页面"
    for key in _KEYS:
        assert shell.navigate_to(key) is True
    assert sorted(shell._pages) == sorted(_KEYS), "有页面没装载"
    for key, page in shell._pages.items():
        assert isinstance(page.item, QQuickItem), f"{key} 的页面不是 QQuickItem"
        assert not isinstance(page.item, QWidget), f"{key} 的页面是 QWidget，装不进 QQuickWindow"
        assert page.item.parentItem() is shell._content_area, f"{key} 的页面没挂进内容区"


# ── 2. 切页 ────────────────────────────────────────────────


def test_exactly_one_page_is_visible_and_navigation_switches_it(shell):
    visible = [k for k, p in shell._pages.items() if p.item.isVisible()]
    assert len(visible) == 1, f"可见页面应当恰好 1 个，实际 {visible}"

    target = next(k for k in _KEYS if k != shell.current_page_key())
    assert shell.navigate_to(target) is True
    assert shell.current_page_key() == target
    visible = [k for k, p in shell._pages.items() if p.item.isVisible()]
    assert visible == [target], f"切页后可见的应该是 {target}，实际 {visible}"


def test_navigating_to_an_unknown_key_is_a_noop(shell):
    before = shell.current_page_key()
    assert shell.navigate_to("不存在的页") is False
    assert shell.current_page_key() == before


# ── 3. 外壳给页面的接口（ShellBridge 按鸭子类型调）──────────


def test_status_and_progress_reach_the_bridge(shell):
    bridge = shell._bridge

    shell.set_status("正在读取")
    assert bridge.statusText == "正在读取"

    shell.show_progress("处理中", 20)
    assert bridge.progressVisible is True
    assert bridge.progressMaximum == 20

    shell.update_progress(7, "第七个")
    assert (bridge.progressValue, bridge.statusText) == (7, "第七个")

    shell.hide_progress("就绪")
    assert bridge.progressVisible is False
    assert bridge.statusText == "就绪"


def test_status_label_shim_keeps_the_settings_bridges_working(shell):
    """设置族桥按 Widgets 版的形状调 `mw._status_label.setText(...)`。

    外壳没有 QLabel，靠一个薄壳转发 —— 少了它，保存设置后状态栏不会有反馈
    （而且是静默的：`getattr(..., None)` 拿不到就跳过）。
    """
    shell._status_label.setText("设置已保存")
    assert shell._bridge.statusText == "设置已保存"


def test_region_and_auto_update_text_follow_the_state(shell):
    bridge = shell._bridge
    shell._update_regions = ["Jita", "Amarr"]
    assert bridge.regionText == "区域: Jita, Amarr"

    shell._update_regions = ["Jita", "Amarr", "Rens", "Dodixie"]
    assert bridge.regionText == "区域: Jita, Amarr +2"

    shell._auto_update_enabled = True
    shell._update_interval_minutes = 45
    assert bridge.autoUpdateText == "每 45 分钟"
    shell._auto_update_enabled = False
    assert bridge.autoUpdateText == "自动更新: 关"


# ── 图标：语义键必须经 ICON_MAP 换成文件名 ──────────────────


def test_icon_file_maps_semantic_keys_to_phosphor_filenames(shell):
    """`iconFile` 把语义键换成**文件名**（键与文件名不是一回事）。

    回归背景：外壳最初把语义键直接拼进 `image://phosphor/<file>` ——
    `close` 实际是 `x.svg`、`hangar` 是 `warehouse.svg`，取不到图时 provider
    返回**空白图且不报错**，表现为「图标整片消失」。只有 `user` / `gear-six`
    这类「键恰好等于文件名」的能显示出来，所以极易漏掉。
    """
    assert shell._bridge.iconFile("close") == "x"
    assert shell._bridge.iconFile("hangar") == "warehouse"
    assert shell._bridge.iconFile("settings") == "gear-six"
    # 未知键原样返回（沿用 `ICON_MAP.get(k, k)` 的约定），不至于拼出空 URL
    assert shell._bridge.iconFile("no-such-key") == "no-such-key"


def test_every_nav_icon_color_is_a_token_and_meets_graphic_contrast(shell):
    """导航图标配色：`NAV_TREE` 写 token 名，桥解析后**两个主题下都要 ≥3:1**。

    这条是 `ensure_contrast` 那道兜底的护栏。浅色主题的琥珀 `#ffb300` 对白底只有
    1.79:1（WCAG 1.4.11 要求图形 3:1），直接画会糊成一片 —— 桥那边压暗到达标，
    这里守住「每条都有可解析的 token」+「解析结果真的达标」。
    """
    from domain.theme_contrast import MIN_NON_TEXT_RATIO, contrast_ratio
    from ui_qml.shell_window import theme

    tokens = [color for _k, _l, _i, color in NAV_TREE]
    assert all(isinstance(t, str) and t for t in tokens), "每个导航条目都要写配色 token"

    original = theme.current_theme()
    try:
        for name in ("rhine-lab-dark", "rhine-lab-light"):
            theme.apply_theme(name)
            items = shell._bridge.navItems
            for key, label, _icon, _token in NAV_TREE:
                color = next(i["color"] for i in items if i["key"] == key)
                ratio = contrast_ratio(color, theme.BG_SURFACE)
                assert ratio >= MIN_NON_TEXT_RATIO, f"{label} 的图标色 {color} 在 {name} 下对侧栏底色只有 {ratio:.2f}:1"
            colors = [i["color"] for i in items]
            assert len(set(colors)) == len(NAV_TREE), f"{name} 下图例颜色有重复，看不出区分"
    finally:
        theme.apply_theme(original)


def test_unknown_nav_color_token_falls_back_instead_of_blanking(shell):
    """token 名写错时退回次要文字色，不返回空串 —— 空串会让图标整片消失。"""
    assert shell._bridge.navIconColor("NO_SUCH_TOKEN") == shell._bridge.navIconColor("TEXT_SECONDARY")


# ── 3b. 退出期的拆除顺序 ───────────────────────────────────


def test_closing_dismantles_the_qml_scene_before_the_engine_goes_away(fresh_shell, app):
    """关闭时必须**先**拆掉页面与根对象，再让引擎/窗口析构。

    反序（引擎先走、场景还在）时，任何一次绑定重算都会撞上已经被拆掉的上下文，
    抛成片 `Cannot read property 'xxx' of null`（`Theme` / `fresh_shell` 全变 null）。
    """
    assert fresh_shell._pages, "没有页面可拆，护栏自身失效"
    fresh_shell.show()  # 没显示过的窗口 `close()` 不派发 closeEvent
    fresh_shell._bridge.closeWindow()
    app.processEvents()  # 关闭是延迟一拍的（见 closeWindow 的说明），这里放它跑

    assert fresh_shell._pages == {}, "关闭后页面 Item 没被拆掉"
    assert fresh_shell.rootObject() is None, "关闭后根对象还在（QML 场景没清）"


def test_close_window_defers_so_the_qml_handler_can_return(fresh_shell, app):
    """`closeWindow()` 必须**延迟一拍**再真的关。

    它是从 QML 的 `onClicked` 调进来的，而关闭会同步拆掉 QML 场景 —— 在信号处理器
    还没返回时销毁它自己所属的对象，Qt 直接报 CRITICAL：
    「Object 0x… destroyed while one of its QML signal handlers is in progress」。
    """
    fresh_shell.show()
    fresh_shell._bridge.closeWindow()
    assert fresh_shell.rootObject() is not None, "closeWindow() 立刻就把场景拆了 —— 处理器还在栈上"
    app.processEvents()
    assert fresh_shell.rootObject() is None, "延迟一拍之后应当已经关掉"


def test_bridge_stops_notifying_qml_after_shutdown_begins(fresh_shell, monkeypatch):
    """退出期不许再发 `stateChanged` —— 那会让整个场景重算。

    外壳里几乎所有 QML 属性都挂在它上面：一发就是几百次绑定求值，
    而那时上下文正在被拆，必然成片报 null。
    """
    from core import qt_noise

    seen: list[int] = []
    fresh_shell._bridge.stateChanged.connect(lambda: seen.append(1))

    fresh_shell._bridge.notify()
    assert len(seen) == 1, "运行期 notify 应当照常发"

    monkeypatch.setattr(qt_noise, "_shutting_down", True)
    fresh_shell._bridge.notify()
    assert len(seen) == 1, "退出期 notify 不该再发"


# ── 4. 状态存取 ────────────────────────────────────────────


def test_save_and_restore_state_round_trips_the_current_page(shell):
    keys = list(_KEYS)
    shell.navigate_to(keys[-1])
    state = shell.save_state()
    assert state["current_page"] == keys[-1]

    shell.navigate_to(keys[0])
    shell.restore_state(state)
    assert shell.current_page_key() == keys[-1]


# ── 5. QML 必须干净加载 ────────────────────────────────────


def test_shell_qml_loads_without_warnings(app, mock_db, monkeypatch):
    """外壳 QML 不许有加载告警（缺 import / 绑错属性这类问题只在运行时吐一条）。"""
    from PySide6.QtCore import QtMsgType, qInstallMessageHandler

    monkeypatch.setattr(ShellWindow, "_init_price_check", lambda self: None)
    messages: list[str] = []

    def _handler(msg_type, context, message):
        if msg_type in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            messages.append(message)

    previous = qInstallMessageHandler(_handler)
    try:
        win = ShellWindow()
        win.close()
        win.deleteLater()
    finally:
        qInstallMessageHandler(previous)

    # 只盯**我们自己的** QML：Qt 自带样式的告警（`qrc:/qt-project.org/...`）与
    # 引擎创建顺序有关，真机同序不报（见 tests/test_qml_dialogs.py 的 _is_qt_internal）。
    qml_issues = [m for m in messages if ".qml" in m and "qrc:/qt-project.org/" not in m]
    assert not qml_issues, "外壳 QML 加载有告警：\n" + "\n".join(qml_issues)


# ── 6. 两条页面钩子分发（批次 7.4 新加，都是静默失效型）────────


def test_switching_to_a_page_calls_its_on_shown_hook(shell, monkeypatch):
    """切到某页必须调它的 `on_shown`。

    批次 7.4 起工业页控制器是 `QObject`，**没有 `showEvent` 可依赖** ——
    这条分发是唯一的「页面重新可见」唤醒路径。丢了它不会报错，只是从仓库页
    改完材料倍率切回工业页时，工具栏旋钮停在旧值。
    """
    seen: list[str] = []
    for key, page in shell._pages.items():
        if page.hooks is None:
            continue
        monkeypatch.setattr(page.hooks, "on_shown", lambda k=key: seen.append(k), raising=False)

    target = next(k for k in _KEYS if k != shell.current_page_key())
    assert shell.navigate_to(target) is True
    assert seen == [target], f"切到 {target} 应当只调它的 on_shown，实际 {seen}"


def test_hangar_settings_refreshes_the_storage_page(shell, monkeypatch):
    """关掉「机库设置」后，仓库管理页的机库列表要立刻重取。

    回归（2026-10-06 用户报）：机库增/删/改只落在 DB 里、**不发信号**，而仓库管理页的
    机库下拉是构造时算好的 —— 原先 `show_hangar_settings` 只刷工业页，于是新建的机库
    在仓库管理里看不到、也没法当入库目标，要重启才出现。
    """
    from types import SimpleNamespace

    from ui_qml.bridge import hangar_settings_bridge as hsb

    storage = shell._pages["storage"].hooks
    monkeypatch.setattr(
        "services.inventory_manager.get_hangars",
        lambda: [{"id": 1, "name": "研发", "solar_system_id": None}],
    )
    monkeypatch.setattr(hsb, "HangarSettingsQmlDialog", lambda *a, **k: SimpleNamespace(exec=lambda: 0))

    shell.show_hangar_settings()

    assert storage.hangarNames == ["研发"], "新建的机库没出现在仓库管理页"


def test_shutdown_hook_reaches_page_controllers(fresh_shell, app, monkeypatch):
    """关窗必须把页面控制器的关机钩子也走一遍。

    外壳自己的线程靠 `findChildren(QThread)` 收得到，但**页面控制器不是外壳的子对象**：
    `IndustryPage(main_window)` 的第一个参数是位置参数、不是 `parent`，所以
    `findChildren` 找不到它名下的 worker。漏掉的后果是 `QThread` 在运行中被析构 ——
    Qt 直接 `abort()`，静默死进程且不留一行日志。

    ⚠️ 必须走**真实 `closeEvent`**（`fresh_shell.close()`），不能图省事直接调
    `_stop_running_threads()` —— 钩子能不能被分发，取决于它在 `closeEvent` 里的**次序**：
    `_teardown_qml()` 会 `_pages.clear()`，钩子分发一旦排在它后面就是**静默空转**。
    回归背景（2026-09-28）：采购窗与产线小助手的 QML 场景正挂在工业页的关机钩子里拆，
    空转后它们活到解释器收尾，`Theme` 单例一被回收，场景里的绑定就成片对着 null 求值
    —— 实测 183 行 `Cannot read property 'xxx' of null`。原先这条用例直接调
    `_stop_running_threads()`，恰好绕开了那个次序，所以没能拦住它。
    """
    called: list[str] = []
    for key, page in fresh_shell._pages.items():
        if page.hooks is None:
            continue
        monkeypatch.setattr(page.hooks, "shutdown", lambda k=key: called.append(k), raising=False)

    expected = {k for k, p in fresh_shell._pages.items() if p.hooks is not None}
    fresh_shell.show()  # 没显示过的窗口 `close()` 不派发 closeEvent（Qt 的行为）
    fresh_shell.close()
    app.processEvents()
    assert set(called) == expected, f"关机钩子没覆盖到全部页面：{sorted(expected - set(called))}"


def test_shutdown_detaches_uninterruptible_worker(fresh_shell, monkeypatch):
    """关窗时收不完的后台线程必须被**摘出**外壳，否则会被连带析构 → Qt 直接 abort()。

    回归背景：`_stop_running_threads` 曾内联写 `requestInterruption() + wait(3000)`，
    超时之后**什么也不做** —— worker 仍是本窗的子对象。紧接着 `closeEvent` 拆窗，
    运行中的 QThread 被连带析构，而 Qt 对这件事的处理是 `abort()`：实测进程以
    `0xC0000409` 退出、**一行 Python traceback 都不留**，日志里只剩一对先兆
    （`QObject::killTimer: Timers cannot be stopped from another thread`）和临终通告
    （`QThread: Destroyed while thread '' is still running`）。

    为什么必须有一条：中断请求对阻塞式 worker **无效** —— `PriceUpdateWorker.run`
    跑的是 `getprices.run_price_update()`（实测一次 809 页订单簿），中途不查中断标志。
    所以「超时之后怎么办」才是唯一能防住崩溃的地方。

    这里验的是**可观察契约**「摘出去了」：不再是外壳的子对象 → 拆窗带不走它。
    没断言 `drop_worker` 被调用（那是实现细节代理）。
    """
    import threading

    from PySide6.QtCore import QThread

    import ui_qml.workers.lifecycle as lifecycle_mod

    started = threading.Event()
    release = threading.Event()

    class _StubbornWorker(QThread):
        """无视 `requestInterruption()` —— 模拟阻塞式 ESI 拉取。"""

        def run(self) -> None:
            started.set()
            release.wait(timeout=5.0)

    real_drop_worker = lifecycle_mod.drop_worker
    monkeypatch.setattr(
        lifecycle_mod,
        "drop_worker",
        lambda worker, *, cancel=False, wait_ms=3000: real_drop_worker(worker, cancel=cancel, wait_ms=80),
    )
    monkeypatch.setattr(ShellWindow, "_init_price_check", lambda self: None)
    fresh_shell._pages.clear()  # 只关心线程收尾，绕开页面关机钩子

    w = _StubbornWorker(fresh_shell)
    w.start()
    try:
        assert started.wait(timeout=2.0), "前提：worker 必须在跑"
        assert w.isRunning(), "前提：worker 必须在跑"

        fresh_shell._stop_running_threads()

        assert w.isRunning(), "前提：它不该被中断请求停掉 —— 否则测的不是超时分支"
        assert w.parent() is not fresh_shell, (
            "超时后必须把线程摘出对话树（`lifecycle.drop_worker` 的 `_detach`），"
            "否则紧随其后的拆窗会连带析构一个运行中的 QThread → Qt abort()"
        )
    finally:
        release.set()
        w.wait(5000)  # 立刻释放并等它收尾，别把运行中的线程留给别的用例


# ── 7. 主题监听器在「窗口已销毁」时自己收敛 ────────────────────


def test_theme_change_after_the_window_is_destroyed_is_harmless(app, mock_db, monkeypatch):
    """窗口**没走 `closeEvent` 就被销毁**时，切主题不许把栈刷进日志。

    回归背景：`closeEvent` 会注销主题监听器，但那条路只覆盖正常关闭。测试与截图工具里
    大量「建窗后直接 `deleteLater()`、从不 `close()`」，于是监听器还活着、窗口的 C++ 对象
    已经没了 —— 下一次 `apply_theme` 就在 `_sync_window_color` 的 `setColor` 上撞
    `RuntimeError: Internal C++ object already deleted`，日志成片刷「主题监听器回调失败」
    （真机连跑几次快照能刷出十几条）。

    这里验的是**行为**而不是日志文本：切一次主题之后，那条已经没救的监听器应当被注销掉。
    """
    from PySide6.QtCore import QEvent

    from ui_qml.theme import registry as theme
    from ui_qml.theme.registry import apply_theme

    monkeypatch.setattr(ShellWindow, "_init_price_check", lambda self: None)
    win = ShellWindow()
    before = len(theme._theme_listeners)

    win.deleteLater()
    # ⚠️ 必须 sendPostedEvents 才真删：`processEvents()` 在嵌套层级不匹配时不处理
    # DeferredDelete（本仓在 `PageHost` 那边踩过同一条）
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    apply_theme("light")  # 不许抛

    assert len(theme._theme_listeners) < before, "已销毁窗口的监听器没有被注销，下次切主题还会再撞一次"
    del win


def test_ai_chat_overlay_renders_user_and_assistant_messages_via_model(shell, app, monkeypatch, tmp_path):
    """回归：AiChatOverlay 绑定 ChatMessageModel 后必须正确渲染角色与正文（防 Qt6 required property 屏蔽 role 导致全空「你」气泡）。"""
    from PySide6.QtCore import QMetaObject, QObject

    monkeypatch.setenv("EVE_ASSISTANT_APP_ROOT", str(tmp_path))
    monkeypatch.setattr("services.ai_settings.is_configured", lambda: True)
    ai = shell._ai_bridge
    ai.notifyConfigChanged()
    shell.resize(1280, 800)
    shell.show()
    ai.openChat()
    ai._messages = [
        {"role": "user", "text": "看看我的库存"},
        {"role": "assistant", "text": "当前机库共有 3 项库存。", "meta": "调了 1 个工具 · 42 tokens", "pending": True},
    ]
    ai._message_model.reset_messages(ai._messages)
    ai.messagesChanged.emit()
    for _ in range(5):
        app.processEvents()

    root_obj = shell.rootObject()
    lv = root_obj.findChild(QObject, "aiChatMessages")
    assert lv is not None
    QMetaObject.invokeMethod(lv, "forceLayout")
    for _ in range(5):
        app.processEvents()

    content_item = lv.property("contentItem")
    delegates = {int(ch.property("index")): ch for ch in content_item.childItems() if ch.property("index") is not None}
    assert 0 in delegates and 1 in delegates

    who0 = delegates[0].findChild(QObject, "aiChatMessageWho0")
    txt0 = delegates[0].findChild(QObject, "aiChatMessageText0")
    who1 = delegates[1].findChild(QObject, "aiChatMessageWho1")
    txt1 = delegates[1].findChild(QObject, "aiChatMessageText1")

    assert who0 is not None and txt0 is not None
    assert who1 is not None and txt1 is not None
    assert who0.property("text") == "你"
    assert txt0.property("text").strip() == "看看我的库存"
    assert who1.property("text") == "AI"
    assert "当前机库共有 3 项库存。" in txt1.property("text")

    # 增量流式更新必须实时反映到同一 delegate 上
    ai._message_model.update_last_pending(content_delta="建议优先补三钛。")
    for _ in range(5):
        app.processEvents()
    assert "建议优先补三钛。" in txt1.property("text")
    ai.closeChat()


# ── Merged from test_phase0_ui_seams.py ──

def test_complete_one_plan_uses_fmessage_dialog(monkeypatch) -> None:
    import ui_qml.bridge.complete_guard as complete_guard
    import ui_qml.bridge.complete_plans_bridge as complete_plans_bridge
    import ui_qml.views.industry.complete_plans_dialog as mod

    class _FakeDialog:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        def exec(self) -> int:
            return 1

        def selected_hangar_id(self) -> int:
            return 1

    calls: list[tuple[str, str]] = []
    monkeypatch.setattr(complete_plans_bridge, "CompletePlansQmlDialog", _FakeDialog)
    monkeypatch.setattr(complete_guard, "confirm_bp_shortfall", lambda *_args: False)
    monkeypatch.setattr("services.inventory_manager.get_hangars", lambda: [])
    monkeypatch.setattr("services.user_settings.get_default_hangar_id", lambda *_args: 1)
    monkeypatch.setattr(
        mod.FMessageDialog,
        "warning",
        staticmethod(lambda _parent, title, detail: calls.append(("warning", f"{title}:{detail}"))),
    )
    monkeypatch.setattr(
        mod.FMessageDialog,
        "information",
        staticmethod(lambda _parent, title, detail: calls.append(("information", f"{title}:{detail}"))),
    )

    monkeypatch.setattr(
        mod,
        "complete_plans",
        lambda *_args, **_kwargs: {"completed": 0, "failed": ["A"], "failed_reasons": ["库存不足"]},
    )
    assert mod.complete_one_plan(None, {"id": 1}) is None
    assert calls[-1] == ("warning", "下线失败:库存不足")

    monkeypatch.setattr(
        mod,
        "complete_plans",
        lambda *_args, **_kwargs: {"completed": 1, "shortfalls": [{"name": "A", "gap": 2}], "notices": ["缺口 2"]},
    )
    assert mod.complete_one_plan(None, {"id": 1}) is not None
    assert calls[-1] == ("information", "下线完成（有流程缺口）:缺口 2")


def test_qml_page_holds_context_and_binds_destroyed_shutdown(monkeypatch, tmp_path, qapp) -> None:
    import ui_qml.registry as reg

    qml_dir = tmp_path / "qml"
    qml_dir.mkdir()
    (qml_dir / "Dummy.qml").write_text("import QtQuick\nItem {}\n", encoding="utf-8")
    monkeypatch.setattr(reg, "QML_ROOT", qml_dir)

    shutdown_calls: list[str] = []

    class _Hooks(QObject):
        def shutdown(self) -> None:
            shutdown_calls.append("called")

    hooks = _Hooks()
    bridge_obj = QObject()
    spec = reg.PageSpec(
        qml_file="Dummy.qml",
        context={"bridge": bridge_obj},
        object_name="dummy_page",
        hooks=hooks,
    )
    monkeypatch.setattr(reg, "build_page_spec", lambda _key, _shell: spec)

    engine = QQmlEngine()
    parent_item = QQuickItem()
    page = reg.build_qml_page("dummy", object(), engine, parent_item)
    assert page is not None
    assert page.qml_context is not None
    assert page.qml_context.parent() is page.item
    assert page.context_objects == {"bridge": bridge_obj}

    page.item.destroyed.emit()
    assert shutdown_calls == ["called"]


def test_replace_order_groups_rolls_back_delete_on_insert_failure(monkeypatch) -> None:
    import ui_qml.bridge.query_dashboard_bridge as mod

    db = sqlite3.connect(":memory:")
    db.execute(
        "CREATE TABLE open_orders ("
        "order_id INTEGER PRIMARY KEY, is_buy INTEGER, price REAL, volume_total INTEGER, "
        "volume_remain INTEGER, location_id INTEGER, location_name TEXT, type_id INTEGER, "
        "type_name TEXT, issued TEXT, duration INTEGER, char_id INTEGER, is_corp INTEGER, imported_at TEXT)"
    )
    db.execute(
        "INSERT INTO open_orders VALUES (101, 1, 10.0, 5, 5, 60003760, 'Jita', 34, 'Tritanium', '2026-01-01', 90, 1, 0, '2026-01-01')"
    )
    db.commit()

    @contextmanager
    def _fake_conn():
        with db:
            yield db

    monkeypatch.setattr(mod, "_user_conn", _fake_conn)
    bridge = mod.QueryDashboardBridge.__new__(mod.QueryDashboardBridge)

    bad_records = [{"order_id": 202}]
    try:
        bridge._replace_order_groups({(1, 0)}, bad_records)
    except KeyError:
        pass

    rows = db.execute("SELECT order_id FROM open_orders").fetchall()
    assert rows == [(101,)]


def test_wait_worker_queued_connection_completes_cleanly(qapp) -> None:
    from ui_qml.bridge.review_bridge import _wait_worker

    class _FastWorker(QThread):
        finished_signal = Signal(dict)
        error_signal = Signal(str)

        def run(self) -> None:
            self.finished_signal.emit({"ok": True, "count": 3})

    worker = _FastWorker()
    payload = _wait_worker(worker, None, "测试解析")  # type: ignore[arg-type]
    assert payload == {"ok": True, "count": 3}


def test_save_refreshed_prices_uses_lock_and_invalidates_scoring_cache(monkeypatch, tmp_path) -> None:
    import services.price_refresh_service as prs
    import services.scoring_service as scoring_mod

    db_file = tmp_path / "market.db"
    conn = sqlite3.connect(db_file)
    conn.execute(
        "CREATE TABLE market_prices ("
        "type_id INTEGER, region_id INTEGER, buy_price REAL, sell_price REAL, "
        "adjusted_price REAL, buy_volume INTEGER, sell_volume INTEGER, fetch_time TEXT)"
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(prs, "MKT_DB", str(db_file))

    lock_entered = False

    class _FakeLock:
        async def __aenter__(self):
            nonlocal lock_entered
            lock_entered = True
            return self

        async def __aexit__(self, *_args):
            return False

    monkeypatch.setattr(prs, "get_db_write_lock", lambda alias: _FakeLock() if alias == "market" else None)

    invalidated: list[str] = []
    monkeypatch.setattr(scoring_mod, "invalidate_cache", lambda: invalidated.append("module"))
    fake_scoring = SimpleNamespace(invalidate_cache=lambda: invalidated.append("instance"))
    monkeypatch.setattr("core.container.get_container", lambda: SimpleNamespace(scoring_service=lambda: fake_scoring))

    written = asyncio.run(
        prs.save_refreshed_prices({34: {"buy_price": 4.5, "sell_price": 5.0, "buy_volume": 100, "sell_volume": 200}})
    )
    assert written == 1
    assert lock_entered is True
    assert invalidated == ["module", "instance"]


def test_shell_on_price_update_done_refreshes_all_linked_pages(monkeypatch) -> None:
    from ui_qml.page_hooks import refresh_page_after_price_update
    from ui_qml.shell_window import ShellWindow

    detail = SimpleNamespace(reload=MagicMock())
    dashboard = SimpleNamespace(refresh=MagicMock())
    query_hooks = SimpleNamespace(detail=detail, dashboard=dashboard)

    pulse_bridge = SimpleNamespace(refresh=MagicMock())
    watchlist_hooks = SimpleNamespace(refresh=MagicMock(), _pulse=pulse_bridge)
    industry_hooks = SimpleNamespace(refresh_display=MagicMock())
    ai_bridge = SimpleNamespace(refresh=MagicMock())

    fake_shell: Any = SimpleNamespace(
        _price_active=None,
        _ai_bridge=ai_bridge,
        _current_key="query",
        _dirty_pages=set(),
        _pages={
            "query": SimpleNamespace(hooks=query_hooks),
            "watchlist": SimpleNamespace(hooks=watchlist_hooks),
            "industry": SimpleNamespace(hooks=industry_hooks),
        },
        hide_progress=MagicMock(),
        _fire_price_callbacks=MagicMock(),
        _drain_price_queue=MagicMock(),
        _refresh_price_age=MagicMock(),
        _check_and_notify_price_changes=MagicMock(),
        _refresh_pages_after_price_update=lambda: ShellWindow._refresh_pages_after_price_update(fake_shell),
    )

    monkeypatch.setattr("services.scoring_service.invalidate_cache", lambda: None)
    monkeypatch.setattr(
        "ui_qml.shell_window.get_container",
        lambda: SimpleNamespace(scoring_service=lambda: SimpleNamespace(invalidate_cache=lambda: None)),
    )

    ShellWindow._on_price_update_done(fake_shell, True, "ok")

    # Active page refreshes immediately; inactive loaded pages are queued in _dirty_pages
    detail.reload.assert_called_once_with()
    dashboard.refresh.assert_called_once_with()
    assert fake_shell._dirty_pages == {"watchlist", "industry"}
    watchlist_hooks.refresh.assert_not_called()
    pulse_bridge.refresh.assert_not_called()
    industry_hooks.refresh_display.assert_not_called()

    # Lazy refresh upon navigating to each dirty page
    for key in ("watchlist", "industry"):
        refresh_page_after_price_update(key, fake_shell._pages[key])
    watchlist_hooks.refresh.assert_called_once_with()
    pulse_bridge.refresh.assert_called_once_with(force=True)
    industry_hooks.refresh_display.assert_called_once_with()


def test_qml_shortcuts_have_visible_guard() -> None:
    pulse_qml = Path("ui_qml/qml/pages/MarketPulsePane.qml").read_text(encoding="utf-8")
    detail_qml = Path("ui_qml/qml/pages/watchlist/WatchlistDetailPane.qml").read_text(encoding="utf-8")
    assert "enabled: page.visible &&" in pulse_qml
    assert 'enabled: pane.visible && pane.expandedChart !== ""' in detail_qml


# ── Merged from test_phase2_shell_async.py ──

class _StubWindow(QObject):
    def __init__(self) -> None:
        super().__init__()
        self._status_text = "就绪"
        self._progress_visible = False
        self._progress_value = 0
        self._progress_maximum = 0
        self._price_age_text = "价格: —"
        self._price_age_color = None
        self._update_regions = ["Jita"]
        self._auto_update_enabled = True
        self._pinned = False
        self._current_key = NAV_TREE[0][0]

    def current_page_key(self) -> str:
        return self._current_key

    def region_text(self) -> str:
        return "区域: Jita"

    def auto_update_text(self) -> str:
        return "每 30 分钟"

    def is_pinned(self) -> bool:
        return self._pinned


def test_bridge_fine_grained_signals_and_logo_cache(app, monkeypatch) -> None:
    stub = _StubWindow()
    bridge = ShellWindowBridge(stub)  # type: ignore[arg-type]

    counts = {"progress": 0, "status": 0, "nav": 0, "theme": 0, "state": 0}
    bridge.progressChanged.connect(lambda: counts.__setitem__("progress", counts["progress"] + 1))
    bridge.statusChanged.connect(lambda: counts.__setitem__("status", counts["status"] + 1))
    bridge.navChanged.connect(lambda: counts.__setitem__("nav", counts["nav"] + 1))
    bridge.themeChanged.connect(lambda: counts.__setitem__("theme", counts["theme"] + 1))
    bridge.stateChanged.connect(lambda: counts.__setitem__("state", counts["state"] + 1))

    bridge.notify_progress()
    assert counts == {"progress": 1, "status": 0, "nav": 0, "theme": 0, "state": 0}

    bridge.notify_status()
    bridge.notify_nav()
    assert counts == {"progress": 1, "status": 1, "nav": 1, "theme": 0, "state": 0}

    exists_calls = 0
    orig_exists = Path.exists

    def _counting_exists(path_obj: Path) -> bool:
        nonlocal exists_calls
        exists_calls += 1
        return orig_exists(path_obj)

    monkeypatch.setattr(Path, "exists", _counting_exists)
    first = bridge.logoSource
    second = bridge.logoSource
    assert first == second
    assert exists_calls == 1


def test_daily_backup_runs_in_background_thread(app, monkeypatch) -> None:
    done = threading.Event()
    caller_threads: list[int] = []

    monkeypatch.setattr("services.user_settings.get_backup_enabled", lambda: True)
    monkeypatch.setattr("services.user_settings.get_backup_keep", lambda: 5)

    def _fake_backup(*, keep: int) -> None:
        caller_threads.append(threading.get_ident())
        done.set()

    monkeypatch.setattr("services.db_backup.maybe_daily_backup", _fake_backup)

    win = ShellWindow.__new__(ShellWindow)
    from PySide6.QtQuick import QQuickView

    QQuickView.__init__(win)
    win._closing = False
    win._backup_worker = None

    win._maybe_daily_backup()
    assert done.wait(timeout=3.0)
    assert caller_threads and caller_threads[0] != threading.main_thread().ident
    if win._backup_worker is not None:
        win._backup_worker.wait(2000)
    app.processEvents()
    win.deleteLater()


def test_price_timer_delete_later_on_replace_and_stop(app) -> None:
    from PySide6.QtQuick import QQuickView

    win = ShellWindow.__new__(ShellWindow)
    QQuickView.__init__(win)
    win._price_timer = None
    win._update_interval_minutes = 30

    win._start_price_timer()
    first_timer = win._price_timer
    assert isinstance(first_timer, QTimer)

    with patch.object(first_timer, "deleteLater", wraps=first_timer.deleteLater) as mock_del:
        win._start_price_timer()
        assert mock_del.call_count == 1

    second_timer = win._price_timer
    assert second_timer is not None and second_timer is not first_timer
    with patch.object(second_timer, "deleteLater", wraps=second_timer.deleteLater) as mock_del2:
        win._stop_price_timer()
        assert mock_del2.call_count == 1
    assert win._price_timer is None
    win.deleteLater()


def test_splash_fallback_fade_uses_window_opacity(app) -> None:
    splash = SplashScreen.__new__(SplashScreen)
    from PySide6.QtCore import QObject

    QObject.__init__(splash)
    fallback = _FallbackSplash()
    splash._window = fallback
    splash._fade = None
    splash._on_done = lambda: None

    splash._fade_out()
    assert splash._fade is not None
    assert splash._fade.propertyName() == b"windowOpacity"
    splash._fade.stop()
    fallback.deleteLater()
    splash.deleteLater()
