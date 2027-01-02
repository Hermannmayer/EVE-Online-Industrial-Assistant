"""版本一致性校验 — CI 阻断脚本。

完整说明见 docs/dev/module-notes.md 的 scripts/check_version.py 一节。
"""

from __future__ import annotations

import json
import os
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
UV_LOCK_FILE = ROOT / "uv.lock"
DESKTOP_PACKAGE_FILE = ROOT / "desktop-electron" / "package.json"
API_APP_FILE = ROOT / "api" / "app.py"

# 兼容 Windows GBK 控制台：无法编码的字符（emoji 等）用 ? 替换
# （TextIO.reconfigure 为 Python 3.7+ 运行时存在但 typeshed 未收录）
sys.stdout.reconfigure(errors="replace")  # type: ignore[union-attr]
sys.stderr.reconfigure(errors="replace")  # type: ignore[union-attr]

# CHANGELOG 最新版本段：`<!-- version list -->` 之后第一个 `## vX.Y.Z (date)` 标题
_VERSION_HEADING_RE = re.compile(r"^##\s+v?(\d+\.\d+\.\d+)\b", re.MULTILINE)
_VERSION_FILE_RE = re.compile(r'^__version__\s*=\s*["\']([^"\']+)["\']', re.MULTILINE)
_UV_LOCK_VERSION_RE = re.compile(r'name\s*=\s*"eve-industrial-assistant"\s*\r?\nversion\s*=\s*"([^"]+)"')
_API_HARDCODED_VERSION_RE = re.compile(r'FastAPI\([^)]*?\bversion\s*=\s*["\'](\d+\.\d+\.\d+[^"\']*)["\']', re.DOTALL)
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


def _read_uv_lock_version() -> str | None:
    """从 uv.lock 解析主包 eve-industrial-assistant 的 version（文件不存在时返回 None）。"""
    if not UV_LOCK_FILE.exists():
        return None
    m = _UV_LOCK_VERSION_RE.search(UV_LOCK_FILE.read_text(encoding="utf-8"))
    if not m:
        sys.exit(f"❌ {UV_LOCK_FILE} 中未找到 eve-industrial-assistant 的 version 字段")
    return m.group(1)


_RELEASE_ALLOWED_EXACT = frozenset(
    {
        "core/version.py",
        "CHANGELOG.md",
        "pyproject.toml",
        "uv.lock",
        "README.md",
        "README.zh-CN.md",
        "desktop-electron/package.json",
        "desktop-electron/package-lock.json",
        "desktop-electron/electron-builder.yml",
        "web/package.json",
        "web/package-lock.json",
        "scripts/release_notes.py",
        "scripts/sync_desktop_version.py",
        ".github/workflows/release.yml",
    }
)
_RELEASE_ALLOWED_PREFIXES = (
    "docs/",
    "desktop-electron/build/",
    "scripts/release/",
)


def _is_release_metadata_file(rel_path: str) -> bool:
    """判断路径是否属于发版提交允许改动的版本/文档/打包元数据文件。"""
    normalized = rel_path.replace("\\", "/").strip()
    return normalized in _RELEASE_ALLOWED_EXACT or normalized.startswith(_RELEASE_ALLOWED_PREFIXES)


def _head_changed_files() -> list[str]:
    """返回 HEAD 单笔提交改动的文件列表（失败时返回空列表）。"""
    try:
        proc = subprocess.run(
            ["git", "diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return []
    if proc.returncode != 0:
        return []
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def _check_release_commit_isolation(changed_files: list[str]) -> list[str]:
    """校验发版 tag 提交是否混入业务源码改动；返回违规文件列表。"""
    if os.environ.get("EVE_ALLOW_MIXED_RELEASE_COMMIT") == "1":
        return []
    return [f for f in changed_files if not _is_release_metadata_file(f)]


def main() -> int:
    version = _read_version_file()
    changelog_version = _read_latest_changelog_version()
    pyproject_version = _read_pyproject_version()
    uv_lock_version = _read_uv_lock_version()
    desktop_version = _read_package_json_version(DESKTOP_PACKAGE_FILE)

    errors: list[str] = []

    if version != changelog_version:
        errors.append(f"core/version.py = {version!r} ≠ CHANGELOG.md 最新版本段 = {changelog_version!r}")

    if version != pyproject_version:
        errors.append(f"core/version.py = {version!r} ≠ pyproject.toml [project].version = {pyproject_version!r}")

    if uv_lock_version is not None and version != uv_lock_version:
        errors.append(f"core/version.py = {version!r} ≠ uv.lock = {uv_lock_version!r}")

    if version != desktop_version:
        errors.append(f"core/version.py = {version!r} ≠ desktop-electron/package.json = {desktop_version!r}")

    if API_APP_FILE.is_file():
        api_match = _API_HARDCODED_VERSION_RE.search(API_APP_FILE.read_text(encoding="utf-8"))
        if api_match and api_match.group(1) != version:
            errors.append(
                f"api/app.py 硬编码了旧版本 FastAPI(version={api_match.group(1)!r}) ≠ core/version.py {version!r}，"
                "请改用 core.version.__version__"
            )

    # 发版态：HEAD 指向 tag → 全源必须一致且提交不得混入业务源码重构
    if (tag := _head_exact_tag()) is not None:
        if version != tag:
            errors.append(f"core/version.py = {version!r} ≠ git tag = {tag!r}")
        mixed = _check_release_commit_isolation(_head_changed_files())
        if mixed:
            preview = ", ".join(mixed[:8]) + (f" 等共 {len(mixed)} 个文件" if len(mixed) > 8 else "")
            errors.append(
                "发版 tag 提交混入了非发版元数据文件"
                "（请拆分业务提交与发版提交，紧急绕过可设 EVE_ALLOW_MIXED_RELEASE_COMMIT=1）："
                f"{preview}"
            )
    else:
        print("ℹ️  开发态（HEAD 无 vX.Y.Z tag），跳过 tag 一致性校验")

    if errors:
        print("❌ 版本一致性校验失败：")
        for e in errors:
            print(f"   - {e}")
        print(
            "   请同步 core/version.py / CHANGELOG.md / pyproject.toml / "
            "uv.lock / desktop-electron/package.json / git tag 的版本。"
        )
        return 1

    lock_part = " = uv.lock" if uv_lock_version is not None else ""
    print(
        f"✅ 版本一致性校验通过：core/version.py = CHANGELOG = pyproject.toml{lock_part} = desktop = {version!r}"
        + (f" = git tag v{tag}" if tag else "")
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
