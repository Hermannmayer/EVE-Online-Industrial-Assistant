"""已废弃的旧版发行目录整理工具。

旧版桌面打包链已停止维护，仅保留发行目录整理逻辑供迁移期回归；正式打包由 Electron 构建流程接管。
"""

import os
import shutil
import sqlite3
import sys
from datetime import datetime

from core.logger import log
from core.version import __version__ as VERSION

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
DIST_DIR = os.path.join(PROJECT_ROOT, "dist")
BUILD_EXE_DIR = os.path.join(DIST_DIR, "EVE商人助手")
RELEASE_DIR = os.path.join(DIST_DIR, "EVE商人助手_v" + VERSION)


def step(msg: str):
    """带时间戳输出构建步骤提示。"""
    ts = datetime.now().strftime("%H:%M:%S")
    log.info(f"[{ts}] {msg}")


RELEASE_DATA_FILES = ("terminology.json", "mfg_browser_settings.json")


def _checkpoint_wal(db_path: str) -> None:
    """复制前把 SQLite WAL 合并进主库，避免只拷主文件时丢失未落盘写入。"""
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.commit()
    finally:
        conn.close()


def organize_release() -> None:
    """整理旧版发行目录，仅复制白名单静态数据、模板库与 README。"""
    step("🔄 整理发行版目录...")
    if os.path.exists(RELEASE_DIR):
        shutil.rmtree(RELEASE_DIR)
    os.makedirs(RELEASE_DIR, exist_ok=True)

    exe_src_candidates = [
        os.path.join(BUILD_EXE_DIR, "EVE商人助手.exe"),
        os.path.join(DIST_DIR, "EVE商人助手.exe"),
    ]
    exe_src = next((candidate for candidate in exe_src_candidates if os.path.exists(candidate)), None)
    if not exe_src:
        log.error(f"❌ exe 文件未找到（查找路径: {exe_src_candidates}）")
        sys.exit(1)
    shutil.copy2(exe_src, os.path.join(RELEASE_DIR, "EVE商人助手.exe"))

    db_src = os.path.join(PROJECT_ROOT, "database")
    db_dst = os.path.join(RELEASE_DIR, "database")
    os.makedirs(db_dst, exist_ok=True)
    missing_db = [name for name in ("reference.db", "blueprint.db") if not os.path.exists(os.path.join(db_src, name))]
    if missing_db:
        log.error(f"❌ 缺少模板库: {', '.join(missing_db)}（{db_src}）")
        sys.exit(1)
    for template_name in ("reference.db", "blueprint.db"):
        src_file = os.path.join(db_src, template_name)
        _checkpoint_wal(src_file)
        shutil.copy2(src_file, os.path.join(db_dst, template_name))

    data_src = os.path.join(PROJECT_ROOT, "data")
    data_dst = os.path.join(RELEASE_DIR, "data")
    os.makedirs(data_dst, exist_ok=True)
    for name in RELEASE_DATA_FILES:
        src_file = os.path.join(data_src, name)
        if not os.path.exists(src_file):
            log.error(f"❌ 缺少 data/{name}（{data_src}）")
            sys.exit(1)
        shutil.copy2(src_file, os.path.join(data_dst, name))

    readme_src = os.path.join(PROJECT_ROOT, "README.md")
    if os.path.exists(readme_src):
        shutil.copy2(readme_src, os.path.join(RELEASE_DIR, "README.md"))
    step(f"✅ 发行版目录已整理到: {RELEASE_DIR}")


def main() -> None:
    """拒绝执行已废弃的旧版打包流程。"""
    log.error("旧版桌面打包入口已废弃；请改用 Electron 构建流程。")
    sys.exit(1)


if __name__ == "__main__":
    main()
