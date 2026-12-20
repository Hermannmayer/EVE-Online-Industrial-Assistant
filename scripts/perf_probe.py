#!/usr/bin/env python3
"""独立只读性能探针脚本 —— 测量冷启动、标签页切换、对话框开启与热路径 SQL 耗时。

特性：
- 无显示器时自动设置 ``QT_QPA_PLATFORM=offscreen``。
- 禁用网络访问与窗口几何写入（仅做只读探测，不修改数据库与用户配置）。
- 输出结构化 Markdown 摘要与完整 JSON 报告。
"""

from __future__ import annotations

import argparse
import inspect
import json
import os
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any

# 确保仓库根目录在 sys.path 中
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _ensure_headless_env() -> None:
    if not os.environ.get("QT_QPA_PLATFORM") and not os.environ.get("DISPLAY") and sys.platform != "win32":
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    # 避免只读探针写入用户配置或发起外网请求
    os.environ.setdefault("EVE_DISABLE_NETWORK", "1")
    os.environ.setdefault("EVE_DISABLE_GEOMETRY_SAVE", "1")


def _count_qobjects(root: Any) -> int:
    """统计 QObject 树节点数（仅作相对内存/对象膨胀参考）。"""
    if root is None:
        return 0
    try:
        from PySide6.QtCore import QObject

        return 1 + len(root.findChildren(QObject))
    except Exception:
        return 0


def _measure_cold_start(app: Any) -> tuple[dict[str, float], Any]:
    """测量 Splash、ShellWindow 创建与 show() 耗时。"""
    timings: dict[str, float] = {}

    t0 = time.perf_counter()
    from ui_qml.splash_window import SplashScreen

    splash = SplashScreen()
    splash.show()
    app.processEvents()
    timings["splash_ms"] = round((time.perf_counter() - t0) * 1000, 2)
    splash.close()
    app.processEvents()

    t1 = time.perf_counter()
    from ui_qml.shell_window import ShellWindow

    shell = ShellWindow()
    timings["shell_init_ms"] = round((time.perf_counter() - t1) * 1000, 2)

    t2 = time.perf_counter()
    shell.show()
    app.processEvents()
    timings["shell_show_ms"] = round((time.perf_counter() - t2) * 1000, 2)
    return timings, shell


def _measure_tabs(app: Any, shell: Any) -> list[dict[str, Any]]:
    """测量全部导航页的首次切换、二次切换耗时及 QObject 数。"""
    from ui_qml.constants import NAV_TREE

    rows: list[dict[str, Any]] = []
    switch_fn = getattr(shell, "navigate_to", None) or getattr(shell, "switch_page", None) or getattr(shell, "_switch_page", None)
    if not callable(switch_fn):
        return [{"page": "N/A", "error": "ShellWindow 缺少 switch_page 接口"}]

    for entry in NAV_TREE:
        key = entry[0]
        row: dict[str, Any] = {"page": key}
        try:
            t0 = time.perf_counter()
            switch_fn(key)
            app.processEvents()
            row["first_ms"] = round((time.perf_counter() - t0) * 1000, 2)
            row["qobjects"] = _count_qobjects(shell)
        except Exception as exc:
            row["error"] = str(exc)
        rows.append(row)

    # 二次切换（已缓存页）
    for entry, row in zip(NAV_TREE, rows, strict=True):
        if "error" in row:
            continue
        key = entry[0]
        try:
            t0 = time.perf_counter()
            switch_fn(key)
            app.processEvents()
            row["repeat_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        except Exception as exc:
            row["repeat_error"] = str(exc)

    return rows


def _measure_dialogs(app: Any, shell: Any = None) -> list[dict[str, Any]]:
    """测量典型 QML 对话框构建耗时（验证共享 QQmlEngine 复用）。"""
    specs = [
        ("Settings", "ui_qml.bridge.settings_bridge", "SettingsQmlDialog"),
        ("Character", "ui_qml.bridge.char_settings_bridge", "CharSettingsQmlDialog"),
        ("Hangar", "ui_qml.bridge.hangar_settings_bridge", "HangarSettingsQmlDialog"),
        ("Buildable", "ui_qml.bridge.manufacturable_items_bridge", "ManufacturableItemsQmlDialog"),
    ]
    rows: list[dict[str, Any]] = []
    for label, mod_name, cls_name in specs:
        row: dict[str, Any] = {"dialog": label}
        try:
            mod = __import__(mod_name, fromlist=[cls_name])
            cls = getattr(mod, cls_name)
            t0 = time.perf_counter()
            dlg = cls(shell) if "main_window" in inspect.signature(cls.__init__).parameters else cls()
            app.processEvents()
            row["open_ms"] = round((time.perf_counter() - t0) * 1000, 2)
            row["ok"] = bool(dlg.ok()) if hasattr(dlg, "ok") else True
            if hasattr(dlg, "close"):
                dlg.close()
            if hasattr(dlg, "deleteLater"):
                dlg.deleteLater()
            app.processEvents()
        except Exception as exc:
            row["error"] = str(exc)
        rows.append(row)
    return rows


def _measure_hot_sql(db_dir: Path) -> list[dict[str, Any]]:
    """只读测量热路径 SQL 查询耗时（price_history / market_index_daily / public_contracts）。"""
    targets = [
        ("market.db", "price_history", "SELECT COUNT(*) FROM price_history"),
        ("market.db", "market_index_daily", "SELECT COUNT(*) FROM market_index_daily"),
        ("market.db", "public_contracts", "SELECT COUNT(*) FROM public_contracts"),
    ]
    rows: list[dict[str, Any]] = []
    for db_name, table, sql in targets:
        db_path = db_dir / db_name
        row: dict[str, Any] = {"db": db_name, "table": table}
        if not db_path.exists():
            row["status"] = "db_missing"
            rows.append(row)
            continue
        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
            ).fetchone()
            if not exists:
                row["status"] = "table_missing"
            else:
                t0 = time.perf_counter()
                count = conn.execute(sql).fetchone()[0]
                row["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 3)
                row["rows"] = count
                row["status"] = "ok"
            conn.close()
        except Exception as exc:
            row["status"] = f"error: {exc}"
        rows.append(row)
    return rows


def _render_markdown(report: dict[str, Any]) -> str:
    lines: list[str] = ["## EVE Industrial Assistant — Perf Probe", ""]
    lines.append("### Cold Start")
    lines.append("| Metric | ms |")
    lines.append("|---|---|")
    for k, v in report["cold_start"].items():
        lines.append(f"| `{k}` | {v} |")

    lines.extend(["", "### Tab Switches", "| Page | First (ms) | Repeat (ms) | QObjects | Notes |", "|---|---|---|---|---|"])
    for r in report["tabs"]:
        lines.append(
            f"| `{r.get('page')}` | {r.get('first_ms', '—')} | {r.get('repeat_ms', '—')} | "
            f"{r.get('qobjects', '—')} | {r.get('error', r.get('repeat_error', ''))} |"
        )

    lines.extend(["", "### Dialog Open", "| Dialog | Open (ms) | OK | Notes |", "|---|---|---|---|"])
    for r in report["dialogs"]:
        lines.append(
            f"| `{r.get('dialog')}` | {r.get('open_ms', '—')} | {r.get('ok', '—')} | {r.get('error', '')} |"
        )

    lines.extend(["", "### Hot SQL (read-only)", "| DB | Table | Status | Elapsed (ms) | Rows |", "|---|---|---|---|---|"])
    for r in report["sql"]:
        lines.append(
            f"| `{r['db']}` | `{r['table']}` | {r['status']} | {r.get('elapsed_ms', '—')} | {r.get('rows', '—')} |"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="只读性能探针（冷启动 / 标签页 / 对话框 / SQL）")
    parser.add_argument("--skip-ui", action="store_true", help="仅运行只读 SQL 探测，不启动 Qt")
    parser.add_argument("--json-out", type=Path, default=None, help="可选：将 JSON 报告写入文件")
    args = parser.parse_args(argv)

    _ensure_headless_env()

    report: dict[str, Any] = {
        "cold_start": {},
        "tabs": [],
        "dialogs": [],
        "sql": _measure_hot_sql(REPO_ROOT / "database"),
    }

    if not args.skip_ui:
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication(sys.argv[:1])
        cold_start, shell = _measure_cold_start(app)
        report["cold_start"] = cold_start
        report["tabs"] = _measure_tabs(app, shell)
        report["dialogs"] = _measure_dialogs(app, shell)
        try:
            shell.close()
            shell.deleteLater()
            app.processEvents()
            from PySide6.QtCore import QThreadPool

            QThreadPool.globalInstance().waitForDone(3000)
            app.processEvents()
        except Exception:
            pass

    print(_render_markdown(report))
    print("\n```json")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("```")

    if args.json_out is not None:
        args.json_out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
