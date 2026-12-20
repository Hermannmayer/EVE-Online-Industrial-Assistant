"""
EVE 商人助手 — PySide6 入口点
运行: python Main.py
"""

import os
import sys
import threading
import traceback

from core.null_streams import ensure_console_streams

# --windowed 打包无控制台时 sys.stdout/stderr 为 None，必须先兜底再创建日志 handler，
# 否则 tqdm/logging 第一行输出就抛 "NoneType' object has no attribute 'write'"。
ensure_console_streams()
# PyInstaller 冻结 + 多进程 spawn 需 freeze_support，防止子进程重入主模块挂起
if sys.platform == "win32":
    import multiprocessing

    multiprocessing.freeze_support()

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from core.diagnostics import install_background_hooks, write_crash_dump  # noqa: E402
from core.logger import log, prune_logs, prune_temp_workspaces  # noqa: E402
from core.paths import (  # noqa: E402
    BP_DB_PATH,
    DB_PATH,
    REF_DB_PATH,
    USR_DB_PATH,
    crashes_dir,
    ensure_dirs_exist,
    log_dir,
)


def _migrate_split_db():
    """数据库拆分迁移：将旧 items.db 拆分为 reference.db / market.db / user.db

    只在旧 DB 存在且拆分未完成（无 _split_migration_complete 标记）时执行。
    半途中断后重跑：CREATE IF NOT EXISTS + INSERT OR IGNORE 幂等，可续传。
    迁移完成后 items.db 保留不动（作为备份），所有新代码读写三个新库。
    """
    import sqlite3

    old_db = DB_PATH
    if not os.path.exists(old_db):
        return
    # 以完成标记为准，而非「三个库文件都存在」（半迁移的库文件已存在但数据不完整）
    if os.path.exists(USR_DB_PATH):
        conn = None
        try:
            conn = sqlite3.connect(USR_DB_PATH)
            row = conn.execute("SELECT 1 FROM _split_migration_complete WHERE id = 1").fetchone()
            if row:
                return
        except sqlite3.Error:
            pass  # 标记表不存在（旧库/半迁移）→ 继续迁移
        finally:
            if conn is not None:
                conn.close()

    log.info("检测到旧版 items.db，正在迁移到拆分数据库...")
    try:
        # 动态导入以避免启动时 import 循环
        from scripts.migrate_split_db import run_migration

        run_migration()
    except Exception:
        log.exception("数据库拆分迁移失败")
        # 不阻止启动，后续仍可手动运行迁移脚本


def _migrate_blueprint_db():
    """将蓝图表从 reference.db 分离到 blueprint.db。

    原子性：按完整 DDL 建表复制（保留主键/约束/索引）→ wal_checkpoint(TRUNCATE) →
    DETACH → os.replace 替换正式文件 → 单独事务删旧表 + VACUUM。
    """
    import re
    import sqlite3

    if not os.path.exists(REF_DB_PATH):
        return
    if os.path.exists(BP_DB_PATH):
        return

    bp_tables = ["blueprint_activities", "blueprint_materials", "blueprint_products", "blueprint_skills"]

    conn = sqlite3.connect(REF_DB_PATH)
    try:
        c = conn.cursor()
        placeholders = ",".join("?" * len(bp_tables))
        c.execute(
            f"SELECT name FROM sqlite_master WHERE type='table' AND name IN ({placeholders})",
            bp_tables,
        )
        existing = {r[0] for r in c.fetchall()}

        if not existing:
            return

        tmp_path = f"{BP_DB_PATH}.tmp"
        for stale in (tmp_path, f"{tmp_path}-wal", f"{tmp_path}-shm"):
            if os.path.exists(stale):
                os.remove(stale)

        log.info("正在将蓝图表迁移到 blueprint.db...")
        safe_tmp = tmp_path.replace("\\", "/").replace("'", "''")
        conn.execute(f"ATTACH DATABASE '{safe_tmp}' AS bp_db")
        attached = True
        try:
            conn.execute("PRAGMA bp_db.journal_mode=WAL")

            for table in bp_tables:
                if table not in existing:
                    continue
                ddl_row = conn.execute(
                    "SELECT sql FROM main.sqlite_master WHERE type='table' AND name=?",
                    (table,),
                ).fetchone()
                if ddl_row and ddl_row[0]:
                    bp_ddl = re.sub(
                        r"^(CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?)",
                        r"\1bp_db.",
                        ddl_row[0].strip(),
                        count=1,
                        flags=re.IGNORECASE,
                    )
                    conn.execute(bp_ddl)
                    conn.execute(f"INSERT INTO bp_db.{table} SELECT * FROM main.{table}")
                else:
                    conn.execute(f"CREATE TABLE bp_db.{table} AS SELECT * FROM main.{table}")

                idx_rows = conn.execute(
                    "SELECT sql FROM main.sqlite_master WHERE type='index' AND tbl_name=? AND sql IS NOT NULL",
                    (table,),
                ).fetchall()
                for (idx_sql,) in idx_rows:
                    bp_idx = re.sub(
                        r"^(CREATE\s+(?:UNIQUE\s+)?INDEX\s+(?:IF\s+NOT\s+EXISTS\s+)?)",
                        r"\1bp_db.",
                        idx_sql.strip(),
                        count=1,
                        flags=re.IGNORECASE,
                    )
                    conn.execute(bp_idx)
                log.info("  已迁移: %s", table)

            conn.commit()
            conn.execute("PRAGMA bp_db.wal_checkpoint(TRUNCATE)")
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            if attached:
                if conn.in_transaction:
                    conn.rollback()
                conn.execute("DETACH DATABASE bp_db")

        os.replace(tmp_path, BP_DB_PATH)

        for table in bp_tables:
            if table in existing:
                conn.execute(f"DROP TABLE main.{table}")
        conn.commit()
        conn.execute("VACUUM")
        log.info("蓝图数据库迁移完成")
    finally:
        conn.close()


def _global_exception_handler(exc_type, exc_value, exc_traceback):
    """全局未捕获异常处理器 — 记录日志、写崩溃转储并弹窗提示"""
    # Ctrl+C 不是崩溃。照常写崩溃转储只会在 crashes/ 里堆垃圾，弹窗更会挡着退出。
    # 必须主动退出：Qt 事件循环不处理 SIGINT，这个异常只会在某个槽函数里冒出来，
    # 吞掉它就表现为「Ctrl+C 按了没反应」。
    if issubclass(exc_type, KeyboardInterrupt):
        log.info("收到 Ctrl+C，退出")
        app = QApplication.instance()
        if app is not None:
            app.quit()
        else:
            sys.exit(130)
        return

    log.error("未捕获异常", exc_info=(exc_type, exc_value, exc_traceback))
    write_crash_dump((exc_type, exc_value, exc_traceback))

    # 弹窗只在主线程且 QApplication 已创建时进行：后台线程建窗是 Qt 跨线程违规，
    # QApplication 未就绪时 exec() 会挂死。后台线程崩溃只落盘不弹窗。
    if threading.current_thread() is threading.main_thread() and QApplication.instance() is not None:
        try:
            msg = QMessageBox()
            msg.setIcon(QMessageBox.Icon.Critical)
            msg.setWindowTitle("EVE 商人助手 — 发生错误")
            msg.setText("程序遇到了意外错误，请重启应用。")
            msg.setDetailedText("".join(traceback.format_exception(exc_type, exc_value, exc_traceback)))
            msg.setStandardButtons(QMessageBox.StandardButton.Ok)
            msg.exec()
        except Exception:
            log.debug("显示崩溃弹窗失败", exc_info=True)


def _make_shell(hot_reload: bool):
    """造主窗口 —— **QML 外壳**（阶段 5 / 批次 6.1，`ui_qml.shell_window.ShellWindow`）。

    批次 6.2 删掉了 Widgets 外壳与它那条 `EVE_WIDGETS_SHELL=1` 回退开关：
    回退页与 Widgets 页面在这批一起清掉，没有「另一套外壳」可回了。
    真机验证（离屏 + 真窗口截图 + 交互）已在删除前做过。
    """
    from ui_qml.shell_window import ShellWindow

    return ShellWindow(hot_reload=hot_reload)


def _run_init_only() -> int:
    """`--init-only`：无头跑 SDE 派生步骤，生成发行包要带的模板库。

    只跑不依赖 ESI 的步骤：schema → items / blueprints / sde_core → sde_data。
    价格、图标、植入体、工业指数等运行时步骤仍由用户首次启动补齐 —— 目的是把
    「下载 112MB SDE + 解析 typeIDs.yaml（约 29s）」这段从每个用户的首启里拿掉。
    CI 在 PyInstaller 打包前调用，产物落到 database/reference.db 与 blueprint.db。
    """
    from PySide6.QtCore import QCoreApplication

    from services.init_service import InitService

    if QCoreApplication.instance() is None:  # InitService 是 QObject，先备一个 app 实例
        QCoreApplication([])

    failed: list[str] = []

    def _on_step_done(key: str, ok: bool, message: str) -> None:
        log.info("[init-only] %s: %s %s", key, "OK" if ok else "FAILED", message)
        if not ok:
            failed.append(key)

    service = InitService()
    service.on_step_completed = _on_step_done
    service.start(["schema", "items", "blueprints", "sde_core", "sde_data"])

    if failed:
        log.error("[init-only] 步骤失败: %s", ", ".join(failed))
        return 1
    log.info("[init-only] 完成 → %s / %s", REF_DB_PATH, BP_DB_PATH)
    return 0


def main():
    ensure_dirs_exist()

    # --init-only：无头生成模板库（CI 打包用），必须在创建 QApplication / 取单实例锁之前
    if "--init-only" in sys.argv:
        sys.exit(_run_init_only())

    # 尽早安装崩溃钩子：threading.excepthook 兜底后台线程、faulthandler 捕获原生段错误、
    # sys.excepthook 在主线程未捕获异常时写崩溃转储（弹窗守卫保证 QApplication 未创建时跳过）
    install_background_hooks()
    prune_logs(log_dir(), crashes_dir())
    # 清 %TEMP% 里被强杀留下的临时工作目录（快照隔离目录单份 600~900 MB，最要紧的就是它）
    prune_temp_workspaces()
    sys.excepthook = _global_exception_handler

    HOT_RELOAD = "--hot-reload" in sys.argv

    # 任务栏身份：必须在**任何窗口之前**设置 —— 单实例提示框、splash 都算。
    # 不设的话，源码运行时任务栏按钮取的是 python.exe 的图标、还会和其它 Python
    # 程序并成一组；打包后的 exe 本来就正确。
    from core.taskbar import set_app_user_model_id

    set_app_user_model_id()

    # -- Single instance lock（前置：失败不闪 splash） --
    from core.single_instance import show_message, try_lock, unlock

    if not try_lock(force="--force" in sys.argv):
        show_message()
        sys.exit(1)

    app = QApplication(sys.argv)
    app.setApplicationName("EVE 商人助手")
    app.setOrganizationName("EVEAssistant")
    # 程序图标：打包后 exe 自带（PyInstaller 的 `--icon`），但源码运行时任务栏/标题栏
    # 要从资源取。设在 QApplication 上 → 之后创建的所有窗口（含 splash）都继承。
    from ui_qml.app_icon import app_icon

    app.setWindowIcon(app_icon())

    # QML 控件样式：微软 Fluent WinUI3（由 Qt 官方维护，源自微软 Fluent Figma）。
    # 必须在加载任何 QML 之前设置。失败不致命——ui_qml 的页面会回退到 Widgets 版。
    try:
        from PySide6.QtQuickControls2 import QQuickStyle

        QQuickStyle.setStyle("FluentWinUI3")
    except Exception:
        log.warning("QQuickStyle 不可用，QML 页面将回退 Widgets 版", exc_info=True)

    # splash 配色与主窗一致（启动早期主题未初始化时先应用偏好）
    import ui_qml.theme.registry as theme

    # 默认字体随「全局字号」设置；apply_theme 内部会同步 QApplication 字体，
    # 早于此处设置可避免系统字体配置中的无效值导致警告
    theme.set_font_scale(theme.load_font_scale())
    theme.apply_theme(theme.load_theme_preference())

    # -- 启动界面：立即显示 splash，后台完成迁移 + 数据检查 --
    # QML 版（批次 7.2）。窗口语义在 qml/shell/Splash.qml 里声明；这一句本身
    # 自带兜底（QML 加载失败会退回最小 QWidget 并往 stderr 打一行），所以这里不 try。
    from ui_qml.splash_window import SplashScreen

    splash = SplashScreen()
    splash.show()

    # 其余启动初始化在 splash 显示后进行（不阻塞首帧）

    # 自定义 Qt 消息处理器，过滤字体大小警告
    from PySide6.QtCore import QtMsgType, qInstallMessageHandler

    from core import qt_noise

    def _qt_message_handler(msg_type, context, message):
        if "QFont::setPointSize" in message and "Point size <= 0" in message:
            return  # 过滤字体大小警告
        # 退出期 Qt 自带 QML 的拆除噪音（点关闭后成片刷屏，见 core.qt_noise）：
        # 只丢「退出已开始 + 出自 qrc:/qt-project.org/」这一种，运行期照旧记录
        if qt_noise.shutting_down() and qt_noise.is_qt_internal_qml(message):
            return
        # 其他消息正常处理
        if msg_type == QtMsgType.QtDebugMsg:
            log.debug(message)
        elif msg_type == QtMsgType.QtWarningMsg:
            log.warning(message)
        elif msg_type == QtMsgType.QtCriticalMsg:
            log.error(message)
        elif msg_type == QtMsgType.QtFatalMsg:
            log.critical(message)

    qInstallMessageHandler(_qt_message_handler)

    if "--debug" in sys.argv:
        from core.logger import set_debug

        set_debug(True)
        log.debug("调试模式已启用")

    from services.database_manager import get_db

    def _graceful_shutdown() -> None:
        from PySide6.QtCore import QThreadPool

        from ui_qml.window_host import reset_shared_qml_engine
        from ui_qml.workers.lifecycle import wait_detached

        try:
            QThreadPool.globalInstance().waitForDone(3000)
        except Exception:
            log.debug("QThreadPool waitForDone 跳过", exc_info=True)
        try:
            wait_detached(timeout_ms=3000)
        except Exception:
            log.debug("wait_detached 跳过", exc_info=True)
        try:
            reset_shared_qml_engine()
        except Exception:
            log.debug("reset_shared_qml_engine 跳过", exc_info=True)
        db = get_db()
        try:
            db.checkpoint_all(mode="TRUNCATE")
        except Exception:
            log.debug("退出 WAL checkpoint 跳过", exc_info=True)
        try:
            db.close_all()
        except Exception:
            log.debug("db.close_all 跳过", exc_info=True)
        unlock()

    app.aboutToQuit.connect(_graceful_shutdown)

    from ui_qml.workers.startup_worker import StartupCheckWorker

    # 不再 `parent=splash`（批次 7.2）：splash 现在是 QWindow，靠父子链隐式收尾的语义
    # 已经不成立（窗口一收，worker 跟着被删这种事不该再依赖）。改成显式持有 +
    # 线程 run() 返回后 deleteLater 收掉 —— 与 `_teardown_qml` 一样，不能让
    # 还在运行的 QThread 被析构（Qt 会直接 abort）。
    worker = StartupCheckWorker()
    worker.stage.connect(splash.set_stage)
    worker.component_checked.connect(splash.set_component)

    from PySide6.QtCore import QObject, Slot

    class _StartupHandler(QObject):
        """启动检查完成后的处理者。

        **必须是 QObject 的绑定方法，不能把普通函数直接当槽连过去**：
        `worker` 是 QThread，PySide 对普通 Python 可调用对象用 DirectConnection，
        回调会在**工作线程**上执行，于是 MainWindow 在非 GUI 线程里被构造。
        以前这里只创建 QWidget 侥幸能跑；加入 QML 页面后
        `QQuickWidget.setSource()` 会同步等待 QML 线程，跨线程调用直接死锁
        （现象：启动卡在 0%，无任何报错）。用绑定方法后 Qt 按接收者所在线程
        （GUI 线程）排队投递，这才是安全的。
        """

        def __init__(self) -> None:
            super().__init__()
            self._main_window = None

        @Slot(bool, list)
        def handle(self, ready: bool, missing_keys: list) -> None:
            if ready:
                splash.set_stage("正在装载主界面...")

                def _build_and_complete() -> None:
                    win = _make_shell(HOT_RELOAD)  # splash 仍在屏，构建期无空白
                    self._main_window = win

                    def _show_main() -> None:
                        win.show()
                        splash.close()

                    splash.complete(_show_main)

                from PySide6.QtCore import QTimer

                QTimer.singleShot(0, _build_and_complete)
            else:
                # 有缺失 → 转交 InitWizard 自动下载（splash 已查过，免二次扫描）
                from ui_qml.bridge.init_wizard_bridge import InitWizardQmlDialog as InitWizard

                def _show_wizard_then_main():
                    InitWizard(auto_mode=True, prechecked_missing=missing_keys).exec()
                    win = _make_shell(HOT_RELOAD)
                    self._main_window = win
                    win.show()

                splash.complete(_show_wizard_then_main)

    # 持有强引用：handler 若被回收，连接会失效
    _startup_handler = _StartupHandler()
    worker.finished_all.connect(_startup_handler.handle)
    # worker 的收尾（批次 7.2）：它已不是 splash 的子对象，靠这条显式回收。
    # `finished` 是 QThread 自己的信号（run() 返回后发），此时线程已停，deleteLater 安全；
    # 它排在 finished_all 之后投递，所以收尾回调一定先跑完。
    worker.finished.connect(worker.deleteLater)
    worker.start()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
