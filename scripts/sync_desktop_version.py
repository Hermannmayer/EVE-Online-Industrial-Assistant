"""把桌面壳与前端的 package.json / package-lock.json 版本同步为应用版本。

默认读取 `core/version.py` 的 `__version__`；发版工作流在 semantic-release 改完版本后调用。
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION_FILE = ROOT / "core" / "version.py"
DESKTOP_DIR = ROOT / "desktop-electron"
PACKAGE_JSON = DESKTOP_DIR / "package.json"
PACKAGE_LOCK = DESKTOP_DIR / "package-lock.json"
WEB_DIR = ROOT / "web"
WEB_PACKAGE_JSON = WEB_DIR / "package.json"
WEB_PACKAGE_LOCK = WEB_DIR / "package-lock.json"
_VERSION_RE = re.compile(r'^__version__\s*=\s*["\']([^"\']+)["\']', re.MULTILINE)
_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")


def _read_app_version() -> str:
    """从 core/version.py 读取当前应用版本。"""
    match = _VERSION_RE.search(VERSION_FILE.read_text(encoding="utf-8"))
    if not match:
        raise SystemExit(f"未在 {VERSION_FILE} 找到 __version__")
    return match.group(1)


def _replace_versions(path: Path, version: str, count: int) -> None:
    """替换 JSON 文本中前 `count` 处 `"version": "..."` 字段，保持其余格式不变。"""
    text = path.read_text(encoding="utf-8")
    updated, replaced = re.subn(r'("version":\s*")[^"]+(")', rf"\g<1>{version}\g<2>", text, count=count)
    if replaced < count:
        raise SystemExit(f"{path} 中只找到 {replaced} 处 version 字段，预期 {count} 处")
    path.write_text(updated, encoding="utf-8", newline="")


def main() -> int:
    """同步桌面壳版本并打印结果。"""
    parser = argparse.ArgumentParser(description="同步桌面壳 package.json 与 package-lock.json 的版本")
    parser.add_argument("--version", default=None, help="显式指定版本；缺省读取 core/version.py")
    args = parser.parse_args()
    version = args.version or _read_app_version()
    if not _SEMVER_RE.match(version):
        raise SystemExit(f"非法版本号: {version}")
    _replace_versions(PACKAGE_JSON, version, 1)
    _replace_versions(PACKAGE_LOCK, version, 2)
    _replace_versions(WEB_PACKAGE_JSON, version, 1)
    _replace_versions(WEB_PACKAGE_LOCK, version, 2)
    print(f"desktop-electron 与 web 版本已同步为 {version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
