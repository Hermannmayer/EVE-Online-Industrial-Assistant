"""QML 外壳快照 —— 批次 6.1 的验证手段。**离屏与真窗口两种模式**。

渲染 `ui_qml.shell_window.ShellWindow`（整页 QML 外壳）到 PNG，并打印关键区域信息。

**为什么要单独一个脚本**：`scripts/ui_snapshot.py` 走的是 `MainWindow`
（Widgets 外壳）——批次 6.1 之后主窗口是 QML，那个工具只能拍到回退路径。
两者都要留着：一个验证新外壳，一个验证回退。

两种模式各有不可替代之处：
- **离屏（默认）**：不弹窗、不抢焦点、不受单实例锁影响，可反复执行；但
  `QT_QPA_PLATFORM=offscreen` 下 **`QFontDatabase.families()` 是 0 个字体**，
  文字全渲染成方框 —— 只能验结构/配色/布局。
- **`--real`**：真窗口 + 真字体 + 真 DWM 毛玻璃，是**唯一**能确认字形与合成效果的方式。
  两种模式都默认使用**隔离的应用根目录**（复制 database/ 与 data/ 到临时目录，退出时删除），
  绝不会写用户真实的设置与数据库；确需对真实数据出图时显式加 `--no-isolate`。

用法：
    python scripts/shell_snapshot.py                    # 离屏 → .claude/ui-snapshots/shell.png
    python scripts/shell_snapshot.py --size 1600x1000
    python scripts/shell_snapshot.py --page industry    # 只切到某页再拍
    python scripts/shell_snapshot.py --real             # 真窗口截图（隔离数据目录）
"""

from __future__ import annotations

import argparse
import atexit
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

_REAL = "--real" in sys.argv
if not _REAL:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

# 控制台默认是 GBK：状态栏文案里只要出现一个 GBK 没有的字符（实测 `⚠ U+26A0`，
# 来自外壳启动时的告警徽记），print 就抛 UnicodeEncodeError ——
# 那时截图**已经写完了**，却是「成功干活 + 非零退出」还带一段吓人的 traceback 的假故障。
# 与 `scripts/make_app_icon.py` 同一处理。
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

from typing import Any  # noqa: E402

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

_OUT_DIR = _ROOT / ".claude" / "ui-snapshots"

# 当前隔离出来的应用根目录（默认模式与 --real 都会设；--no-isolate 时不设）。
# 清理由两条路径兜：main() 的 finally 管正常返回，atexit 管 sys.exit 与未捕获异常 —— 重复调用是幂等的。
_ISOLATED_ROOT: str | None = None


def _cleanup_isolated_root() -> None:
    """删掉隔离的应用根目录。删不动（被占用）就放弃，绝不因为收尾失败而中断脚本。"""
    if not _ISOLATED_ROOT:
        return
    # SQLite 连接（模块级 DatabaseManager 与后台 worker）此时可能还开着文件句柄；
    # Windows 上文件被占用会让 rmtree 半途失败，把 1~1.5 GB 的临时目录留在 %TEMP%
    # （2026-10-17 实测：只删掉 data/，database/ 被锁住留下）。先关连接，再带重试地删。
    try:
        from services.database_manager import get_db

        get_db().close_all()
    except Exception:  # 收尾路径：数据库模块未加载/已卸载都不该挡住清理
        pass
    for _attempt in range(3):
        if not os.path.exists(_ISOLATED_ROOT):
            return
        shutil.rmtree(_ISOLATED_ROOT, ignore_errors=True)
        if os.path.exists(_ISOLATED_ROOT):
            time.sleep(0.3)
    if os.path.exists(_ISOLATED_ROOT):
        # 仍被后台 worker（如还在等 ESI 的 QThread）占着：本进程删不掉，交给一个
        # **独立子进程**在本进程退出、文件句柄释放后再删（实测：留着会累积 1~1.5 GB/次）。
        try:
            subprocess.Popen(
                [
                    "cmd",
                    "/c",
                    "ping",
                    "-n",
                    "4",
                    "127.0.0.1",
                    ">nul",
                    "&",
                    "rmdir",
                    "/s",
                    "/q",
                    _ISOLATED_ROOT,
                ],
                creationflags=getattr(subprocess, "DETACHED_PROCESS", 0),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:  # 收尾路径：清理失败不影响截图结果
            pass


def _isolate_app_root() -> str:
    """把应用根目录指到临时目录（复制 database/ 与 data/），**不碰用户真实数据**。

    `core.paths.app_root()` 每次调用都读 `EVE_ASSISTANT_APP_ROOT`，所以在这里设就行。

    **跑完必须删**：单份 database/ + data/ 有 600~900 MB，历史上因为从未清理，
    `%TEMP%` 里累积了 100+ 份 ≈ 60 GB。这里注册 atexit 兜住 `sys.exit` / 异常路径，
    正常路径由 `__main__` 的 finally 负责；`core.logger.prune_temp_workspaces()`
    是最后一道保险（针对被强杀、连 atexit 都没跑成的残留）。
    """
    global _ISOLATED_ROOT
    tmp = tempfile.mkdtemp(prefix="eve-shell-check-")
    _ISOLATED_ROOT = tmp
    atexit.register(_cleanup_isolated_root)
    for name in ("database", "data"):
        src = _ROOT / name
        if src.is_dir():
            shutil.copytree(src, Path(tmp) / name)
    os.environ["EVE_ASSISTANT_APP_ROOT"] = tmp
    return tmp


def _isolate_geometry_file() -> str:
    """把窗口几何文件指到系统临时目录下的固定文件名。

    **必须做**：`ShellWindow.closeEvent` 会 `save_window_geometry()`，而离屏平台的
    虚拟屏只有 800x800 —— 不隔离时每跑一次快照都会把基于那个虚拟屏的坐标
    （实测 `{"x": -1310, "y": -6, ...}`，窗口几乎全在屏幕外）写回**用户真实**的
    `data/window_geometry.json`。`--real` 那份虽然已经把应用根目录隔离到临时目录，
    这里也一并指走，两种模式口径一致。

    patch 的是 `ui_qml.shell_window` 里的模块级名字：该模块 import 时
    `from core.paths import window_geometry_file` 就把名字绑死了，改 `core.paths` 不生效。
    """
    from ui_qml import shell_window

    path = str(Path(tempfile.gettempdir()) / "eve-shell-snapshot-window_geometry.json")
    shell_window.window_geometry_file = lambda: path  # type: ignore[assignment]
    return path


def _settle(ms: int) -> None:
    """切页后再多等一段（毫秒）——给后台读库/首帧用。

    必须复用 [_spin] 的「空转事件循环」而不是 `time.sleep`：睡的时候 QML 的布局与
    重绘也一起停了，醒来拿到的还是旧帧（大盘页读库约 11 秒，实测差这一口）。
    """
    remaining = max(0, int(ms))
    while remaining > 0:
        step = min(100, remaining)
        _spin(step)
        remaining -= step


def _spin(ms: int) -> None:
    """跑一小段事件循环（页面加载、布局、定时器都要它）。"""
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--size", default="1400x900", help="窗口尺寸 WxH")
    parser.add_argument("--page", default="", help="切到某个导航 key 再拍")
    parser.add_argument(
        "--search",
        default="",
        help="切到物品查询页后先搜一个词再拍（用来核对「有结果态」的详情面板）",
    )
    parser.add_argument("--out", default="", help="输出 PNG 路径")
    parser.add_argument("--real", action="store_true", help="真窗口截图（隔离数据目录）")
    parser.add_argument(
        "--settle-ms",
        type=int,
        default=0,
        help="切页后再等这么多毫秒（大盘页要后台读十几秒库，拍真实数据时传 15000）",
    )
    parser.add_argument(
        "--opaque",
        action="store_true",
        help="真窗口模式下强制不透明底色 —— 排掉「透明窗口合成」的干扰，用于判定重影来源",
    )
    parser.add_argument(
        "--no-isolate",
        action="store_true",
        help="不隔离应用根目录（直接读写真实 database/ 与 data/；仅用于核对真实数据，慎用）",
    )
    args = parser.parse_args()

    width, _, height = args.size.partition("x")

    if not args.no_isolate:
        tmp = _isolate_app_root()
        print(f"[外壳] 应用根目录已隔离到：{tmp}（database/ + data/ 的副本，退出时删除）")

    app = QApplication([])

    # 生产样式必须与 Main.py 一致：不设样式时每页会刷 253 条
    # `The current style does not support customization` 假告警，且渲染结果偏离生产。
    try:
        from PySide6.QtQuickControls2 import QQuickStyle

        QQuickStyle.setStyle("FluentWinUI3")
    except Exception:  # 样式不可用不致命：快照仍可拍，但会偏离生产样式
        print("[警告] QQuickStyle 不可用，快照渲染将偏离生产样式", file=sys.stderr)
    from ui_qml.shell_window import ShellWindow

    # 掐掉真实价格检查/下载：否则每跑一次都快照都会联网拉 ESI（慢、且结果不确定）。
    # 与 tests/conftest.py 对 MainWindow 的处理同一个理由。
    ShellWindow._init_price_check = lambda self: None  # type: ignore[method-assign]
    # 合同页是唯一「进门就起 QThread」的页面：`navigate_to` 会触发它的 `on_shown` →
    # 自动补齐当前列表（几万次 ESI 请求）。对一次截图来说这是纯粹的无用功，而且**会让进程
    # 在退出时崩**：截图写完 → 脚本立刻 `sys.exit` → `contract_workers._LIVE_WORKERS`
    # 这个模块级强引用集合在解释器收尾时被清掉 → 仍在跑的那个 QThread 被析构 →
    # Qt `abort()`，实测 `QThread: Destroyed while thread '' is still running` +
    # 退出码 -1073740791（`--page contract` 必现，其余 6 个页面 exit=0）。
    # 与上面那句同一个手法：把会自动联网的入口换成空操作。
    from ui_qml.bridge.contract_bridge import ContractBridge

    ContractBridge._start_backfill = lambda self, rows: None  # type: ignore[method-assign]
    # 几何文件必须隔离，且必须**在构造窗口之前**生效（见 _isolate_geometry_file）
    geometry_file = _isolate_geometry_file()
    print(f"[外壳] 窗口几何文件已隔离到：{geometry_file}")

    win = ShellWindow()
    if args.opaque:
        from PySide6.QtGui import QColor

        from ui_qml.theme import registry as _theme

        win.setColor(QColor(_theme.BG_DARK))
    win.resize(int(width), int(height))
    win.show()

    if args.real:
        # 真窗口：跑真事件循环，等 DWM 合成完再抓。
        # **抓两份**：屏幕像素包含毛玻璃与真字体，但窗口是透明的（非 solid 材质），
        # 屏幕抓图会把**窗口背后的内容**一起框进来 —— 所以再抓一份窗口自己的帧缓冲，
        # 用它判断「外壳本身画得对不对」，用屏幕那份判断「合成效果」。
        grabbed: dict[str, Any] = {}

        def _capture() -> None:
            from PySide6.QtGui import QGuiApplication

            screen = QGuiApplication.primaryScreen()
            if screen is not None:
                grabbed["screen"] = screen.grabWindow(int(win.winId()))
            grabbed["framebuffer"] = win.grabWindow()
            app.quit()

        QTimer.singleShot(2500, _capture)
        app.exec()
        image = grabbed.get("framebuffer")
        extra = grabbed.get("screen")
    else:
        _spin(1500)  # 页面 QML 是同步加载的，这里留给布局与首帧
        image = win.grabWindow()
        extra = None

    if args.page:
        if not win.navigate_to(args.page):
            print(f"[错误] 没有这个页面：{args.page}（已装载：{sorted(win._pages)}）")
            return 2
        if args.real:
            _spin(600)
            _settle(args.settle_ms)
            from PySide6.QtGui import QGuiApplication

            # 与上面「抓两份」同一套口径：`image` 要窗口**自己的帧缓冲**
            # （`grabWindow()` 把内容渲染到离屏缓冲，**不受遮挡影响**），
            # 屏幕那份留作 extra 供核对毛玻璃。
            #
            # ⚠️ 这里原先写的是 `image = screen.grabWindow(winId)` —— 那在 Windows 上是
            # 抓**屏幕区域**而不是抓窗口自身像素，窗口被别的窗口挡住时会把遮挡物一起拍进来
            # （实测拍到过整个桌面、把无关窗口当成页面图），而 `image` 的契约恰恰是
            # 「外壳本身画得对不对」。用它核对特定页面时会得到彻底错误的结果。
            image = win.grabWindow()
            screen = QGuiApplication.primaryScreen()
            extra = screen.grabWindow(int(win.winId())) if screen is not None else None
        else:
            _spin(800)
            _settle(args.settle_ms)
            image = win.grabWindow()

    if args.search:
        # 走桥自己的入口（`onTextChanged` → 候选 worker → `pickSuggestion`），不要直接塞数据 ——
        # 那样只验到渲染，验不到「桥 → worker → 详情桥」这一整条。
        page = win._pages.get("query")
        bridge = getattr(page, "hooks", None)
        if bridge is None:
            print("[错误] --search 需要已装载的物品查询页")
            return 4
        bridge.onTextChanged(args.search)
        # 候选跑在 QThread 上：空转事件循环等它回来，别用 sleep（会连布局一起冻住）。
        # `onTextChanged` 有 200ms 防抖，所以这里转得比搜索那条路久一点。
        for _ in range(80):
            if bridge.suggestions:
                break
            _spin(100)
        if not bridge.suggestions:
            print(f"[错误] 「{args.search}」没有候选，进不了详情态")
            return 4
        hit = len(bridge.suggestions)
        # 点第一条候选进详情：详情面板的取数就挂在这条路上（页面已无结果表、也无「搜索」按钮），
        # 不选中的话四块面板全是占位文案，等于没验到。
        bridge.pickSuggestion(bridge.suggestions[0]["text"])
        _spin(1500)  # 详情面板的取价 / 精炼 / BOM 是同步的，留给它们把首帧画完
        image = win.grabWindow()
        if args.real:
            from PySide6.QtGui import QGuiApplication

            screen = QGuiApplication.primaryScreen()
            extra = screen.grabWindow(int(win.winId())) if screen is not None else None
        print(f"[外壳] 已搜索「{args.search}」，候选 {hit} 条，已选中第一条进详情态")

    if image is None or image.isNull():
        print("[错误] 抓到的图是空的 —— 外壳没有渲染出内容")
        return 3

    default_name = "shell.png" if not args.page else f"shell_{args.page}.png"
    if args.real:
        default_name = default_name.replace(".png", "_real.png")
    out = Path(args.out) if args.out else _OUT_DIR / default_name
    out.parent.mkdir(parents=True, exist_ok=True)
    if not image.save(str(out)):
        print(f"[错误] 写图失败：{out}")
        return 4
    if extra is not None and not extra.isNull():
        screen_out = out.with_name(out.stem + "_screen.png")
        extra.save(str(screen_out))
        print(f"[外壳] 屏幕像素（含毛玻璃/背后内容）{screen_out}")

    mode = "真窗口" if args.real else "离屏"
    print(f"[外壳] {mode} {out}  {image.width()}x{image.height()}")
    print(f"[外壳] 已装载页面 {len(win._pages)} 个：{sorted(win._pages)}")
    print(f"[外壳] 当前页 = {win.current_page_key()!r}  状态栏 = {win._status_text!r}")

    # 结构性检查：内容区必须真的有页面，且只有一个可见
    area = win._content_area
    visible = [k for k, p in win._pages.items() if p.item.isVisible()]
    print(f"[外壳] 内容区 {int(area.width())}x{int(area.height())}，可见页面 = {visible}")
    if len(visible) != 1:
        print(f"[错误] 可见页面应当恰好 1 个，实际 {len(visible)} 个")
        return 5

    win.close()
    # GUI 关闭后可能有被 drop_worker/detach_worker 摘出的后台线程仍在跑；解释器收尾时
    # 这些 QThread 被析构会让 Qt abort()，表现为「截图成功但退出码 -1073740791」。
    from ui_qml.workers.lifecycle import wait_detached

    left = wait_detached()
    if left:
        print(f"[警告] 仍有 {left} 个后台线程未退出", file=sys.stderr)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    finally:
        # --real 模式下 main() 有几条 return / sys.exit 路径，finally 保证它们都清干净
        _cleanup_isolated_root()
