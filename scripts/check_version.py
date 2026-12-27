"""版本一致性校验 — CI 阻断脚本。

完整说明见 docs/dev/module-notes.md 的 scripts/check_version.py 一节。
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

# ── 路径 ──
ROOT = Path(__file__).resolve().parent.parent
VERSION_FILE = ROOT / "core" / "version.py"
CHANGELOG_FILE = ROOT / "CHANGELOG.md"
PYPROJECT_FILE = ROOT / "pyproject.toml"
DESKTOP_PACKAGE_FILE = ROOT / "desktop-electron" / "package.json"
WEB_PACKAGE_FILE = ROOT / "web" / "package.json"

# 兼容 Windows GBK 控制台：无法编码的字符（emoji 等）用 ? 替换
# （TextIO.reconfigure 为 Python 3.7+ 运行时存在但 typeshed 未收录）
sys.stdout.reconfigure(errors="replace")  # type: ignore[union-attr]
sys.stderr.reconfigure(errors="replace")  # type: ignore[union-attr]

# CHANGELOG 最新版本段：`<!-- version list -->` 之后第一个 `## vX.Y.Z (date)` 标题
_VERSION_HEADING_RE = re.compile(r"^##\s+v?(\d+\.\d+\.\d+)\b", re.MULTILINE)
_VERSION_FILE_RE = re.compile(r'^__version__\s*=\s*["\']([^"\']+)["\']', re.MULTILINE)
_TAG_RE = re.compile(r"^v?(\d+\.\d+\.\d+)$")


def _read_version_file() -> str:
    """从 core/version.py 解析 __version__。"""
    if not VERSION_FILE.exists():
        sys.exit(f"❌ 缺少版本源文件: {VERSION_FILE}")
    m = _VERSION_FILE_RE.search(VERSION_FILE.read_text(encoding="utf-8"))
    if not m:
        sys.exit(f'❌ {VERSION_FILE} 中未找到 __version__ = "X.Y.Z"')
    return m.group(1)


def _read_latest_changelog_version() -> str:
    """返回 CHANGELOG.md 中最新版本段（无则退出码 1）。"""
    if not CHANGELOG_FILE.exists():
        sys.exit(f"❌ 缺少 CHANGELOG.md: {CHANGELOG_FILE}")
    content = CHANGELOG_FILE.read_text(encoding="utf-8")

    # 只扫描 `<!-- version list -->` 之后的版本段；无该标记则扫描全文
    marker = "<!-- version list -->"
    body = content.split(marker, maxsplit=1)[-1] if marker in content else content
    m = _VERSION_HEADING_RE.search(body)
    if not m:
        sys.exit("❌ CHANGELOG.md 中未找到 `## vX.Y.Z` 最新版本段")
    return m.group(1)


def _read_pyproject_version() -> str:
    """从 pyproject.toml 的 `[project].version` 解析包元数据版本。"""
    if not PYPROJECT_FILE.exists():
        sys.exit(f"❌ 缺少 pyproject.toml: {PYPROJECT_FILE}")
    data = tomllib.loads(PYPROJECT_FILE.read_text(encoding="utf-8"))
    version = data.get("project", {}).get("version")
    if not version:
        sys.exit("❌ pyproject.toml 中未找到 [project].version")
    return str(version)


def _head_exact_tag() -> str | None:
    """HEAD 恰好指向某个 vX.Y.Z tag 时返回该版本，否则 None。"""
    try:
        proc = subprocess.run(
            ["git", "describe", "--tags", "--exact-match", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return None
    if proc.returncode != 0:
        return None
    m = _TAG_RE.match(proc.stdout.strip())
    return m.group(1) if m else None


def _read_package_json_version(path: Path) -> str:
    """从 package.json 解析 version 字段。"""
    if not path.exists():
        sys.exit(f"❌ 缺少 package.json: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    version = data.get("version")
    if not version:
        sys.exit(f"❌ {path} 中未找到 version 字段")
    return str(version)


def main() -> int:
    version = _read_version_file()
    changelog_version = _read_latest_changelog_version()
    pyproject_version = _read_pyproject_version()
    desktop_version = _read_package_json_version(DESKTOP_PACKAGE_FILE)
    web_version = _read_package_json_version(WEB_PACKAGE_FILE)

    errors: list[str] = []

    if version != changelog_version:
        errors.append(f"core/version.py = {version!r} ≠ CHANGELOG.md 最新版本段 = {changelog_version!r}")

    if version != pyproject_version:
        errors.append(f"core/version.py = {version!r} ≠ pyproject.toml [project].version = {pyproject_version!r}")

    if version != desktop_version:
        errors.append(f"core/version.py = {version!r} ≠ desktop-electron/package.json = {desktop_version!r}")

    if version != web_version:
        errors.append(f"core/version.py = {version!r} ≠ web/package.json = {web_version!r}")

    # 发版态：HEAD 指向 tag → 全源必须一致
    if (tag := _head_exact_tag()) is not None:
        if version != tag:
            errors.append(f"core/version.py = {version!r} ≠ git tag = {tag!r}")
    else:
        print("ℹ️  开发态（HEAD 无 vX.Y.Z tag），跳过 tag 一致性校验")

    if errors:
        print("❌ 版本一致性校验失败：")
        for e in errors:
            print(f"   - {e}")
        print(
            "   请同步 core/version.py / CHANGELOG.md / pyproject.toml / "
            "desktop-electron/package.json / web/package.json / git tag 的版本。"
        )
        return 1

    print(
        f"✅ 版本一致性校验通过：core/version.py = CHANGELOG = pyproject.toml = desktop = web = {version!r}"
        + (f" = git tag v{tag}" if tag else "")
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
