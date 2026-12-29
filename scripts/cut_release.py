"""一键切版发版脚本 — 校验工作区干净、同步五处版本、更新 CHANGELOG 并创建隔离发版提交与 tag。"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

sys.stdout.reconfigure(errors="replace")  # type: ignore[union-attr]
sys.stderr.reconfigure(errors="replace")  # type: ignore[union-attr]

_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
_PY_VERSION_RE = re.compile(r'^(__version__\s*=\s*["\'])([^"\']+)(["\'])', re.MULTILINE)
_PYPROJECT_VERSION_RE = re.compile(r'^(\[project\][\s\S]*?^version\s*=\s*["\'])([^"\']+)(["\'])', re.MULTILINE)
_UV_LOCK_VERSION_RE = re.compile(r'(name\s*=\s*"eve-industrial-assistant"\s*\r?\nversion\s*=\s*")([^"]+)(")')
_PKG_VERSION_RE = re.compile(r'("version":\s*")[^"]+(")')
_CHANGELOG_MARKER = "<!-- version list -->"

_RELEASE_METADATA_FILES = (
    "core/version.py",
    "pyproject.toml",
    "CHANGELOG.md",
    "desktop-electron/package.json",
    "desktop-electron/package-lock.json",
)


def _git(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    """执行 git 子命令并返回 CompletedProcess。"""
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)


def _ensure_clean_worktree(root: Path) -> None:
    """要求 git 工作区完全干净，防止业务改动混入发版提交。"""
    proc = _git(["status", "--porcelain"], root)
    if proc.returncode != 0:
        raise SystemExit(f"❌ 无法读取 git 状态: {proc.stderr.strip()}")
    if proc.stdout.strip():
        raise SystemExit("❌ 工作区存在未提交改动，请先提交或清理后再执行切版：\n" + proc.stdout.strip())


def _ensure_tag_absent(version: str, root: Path) -> None:
    """确保目标 tag vX.Y.Z 尚未存在。"""
    tag = f"v{version}"
    proc = _git(["rev-parse", "-q", "--verify", f"refs/tags/{tag}"], root)
    if proc.returncode == 0:
        raise SystemExit(f"❌ Git tag {tag} 已存在，请勿重复切版")


def _latest_tag(root: Path) -> str | None:
    """获取当前分支最近一个 v*.*.* tag。"""
    proc = _git(["describe", "--tags", "--abbrev=0", "--match", "v[0-9]*.[0-9]*.[0-9]*"], root)
    if proc.returncode != 0:
        return None
    tag = proc.stdout.strip()
    return tag or None


def _collect_git_notes(root: Path, prev_tag: str | None) -> list[str]:
    """收集上一 tag 至今的 commit 摘要用于生成 CHANGELOG 草稿。"""
    rev_range = f"{prev_tag}..HEAD" if prev_tag else "HEAD"
    proc = _git(["log", rev_range, "--no-merges", "--pretty=format:%s"], root)
    if proc.returncode != 0:
        return []
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def _has_changelog_version(content: str, version: str) -> bool:
    """判断 CHANGELOG.md 是否已包含指定版本标题。"""
    pattern = re.compile(rf"^##\s+v?{re.escape(version)}\b", re.MULTILINE)
    return pattern.search(content) is not None


def _insert_changelog_section(
    content: str,
    version: str,
    today: str,
    notes: list[str],
) -> str:
    """在 <!-- version list --> 后插入新版本草稿节。"""
    bullet_lines = [f"- {note}" for note in notes] if notes else ["- 待补充本版本更新内容"]
    section = f"## v{version} ({today})\n\n### Changes\n\n" + "\n".join(bullet_lines) + "\n\n"
    if _CHANGELOG_MARKER in content:
        head, tail = content.split(_CHANGELOG_MARKER, maxsplit=1)
        cleaned_tail = tail.lstrip("\r\n")
        return f"{head}{_CHANGELOG_MARKER}\n\n{section}{cleaned_tail}"
    return f"{section}{content.lstrip()}"


def _update_version_files(version: str, root: Path) -> None:
    """更新 core/version.py、pyproject.toml 与双端 package*.json。"""
    version_file = root / "core" / "version.py"
    v_text = version_file.read_text(encoding="utf-8")
    v_new, v_count = _PY_VERSION_RE.subn(rf"\g<1>{version}\g<3>", v_text, count=1)
    if v_count != 1:
        raise SystemExit(f"❌ 未能在 {version_file} 更新 __version__")
    version_file.write_text(v_new, encoding="utf-8", newline="")

    pyproject_file = root / "pyproject.toml"
    p_text = pyproject_file.read_text(encoding="utf-8")
    p_new, p_count = _PYPROJECT_VERSION_RE.subn(rf"\g<1>{version}\g<3>", p_text, count=1)
    if p_count != 1:
        raise SystemExit(f"❌ 未能在 {pyproject_file} 更新 [project].version")
    pyproject_file.write_text(p_new, encoding="utf-8", newline="")

    targets = (
        (root / "desktop-electron" / "package.json", 1),
        (root / "desktop-electron" / "package-lock.json", 2),
    )
    for path, count in targets:
        text = path.read_text(encoding="utf-8")
        updated, replaced = _PKG_VERSION_RE.subn(rf"\g<1>{version}\g<2>", text, count=count)
        if replaced < count:
            raise SystemExit(f"❌ {path} 中只找到 {replaced} 处 version 字段，预期 {count} 处")
        path.write_text(updated, encoding="utf-8", newline="")

    uv_lock_file = root / "uv.lock"
    if uv_lock_file.exists():
        u_text = uv_lock_file.read_text(encoding="utf-8")
        u_new, u_count = _UV_LOCK_VERSION_RE.subn(rf"\g<1>{version}\g<3>", u_text, count=1)
        if u_count != 1:
            raise SystemExit(f"❌ 未能在 {uv_lock_file} 更新 eve-industrial-assistant 的 version")
        uv_lock_file.write_text(u_new, encoding="utf-8", newline="")


def cut_release(
    version: str,
    *,
    root: Path = ROOT,
    dry_run: bool = False,
    notes_from_git: bool = False,
    today: str | None = None,
) -> int:
    """执行完整切版流程（严禁自动 git push）。"""
    if not _SEMVER_RE.match(version):
        raise SystemExit(f"❌ 非法语义化版本号: {version!r}（预期 X.Y.Z）")

    _ensure_clean_worktree(root)
    _ensure_tag_absent(version, root)

    today_str = today or dt.date.today().isoformat()
    changelog_path = root / "CHANGELOG.md"
    changelog_text = changelog_path.read_text(encoding="utf-8")
    needs_changelog = not _has_changelog_version(changelog_text, version)
    notes = _collect_git_notes(root, _latest_tag(root)) if (needs_changelog and notes_from_git) else []

    release_files = list(_RELEASE_METADATA_FILES)
    if (root / "uv.lock").exists():
        release_files.append("uv.lock")

    if dry_run:
        print(f"ℹ️  [dry-run] 将切版至 v{version}（日期 {today_str}）：")
        for rel in release_files:
            print(f"   - 将更新 {rel}")
        if needs_changelog:
            print(f"   - 将在 CHANGELOG.md 插入 ## v{version} ({today_str})（{len(notes)} 条摘要）")
        else:
            print(f"   - CHANGELOG.md 已包含 v{version} 段落，跳过插入")
        print(f"   - 将创建提交: chore(release): 发布 v{version}")
        print(f"   - 将创建附注标签: v{version}")
        print("   - 不会修改磁盘文件，也不会执行 git push")
        return 0

    _update_version_files(version, root)
    if needs_changelog:
        updated_changelog = _insert_changelog_section(changelog_text, version, today_str, notes)
        changelog_path.write_text(updated_changelog, encoding="utf-8", newline="")
        print(f"ℹ️  已在 CHANGELOG.md 插入 ## v{version} ({today_str})，请按需润色条目")

    check_proc = subprocess.run(
        [sys.executable, str(root / "scripts" / "check_version.py")],
        cwd=root,
        check=False,
    )
    if check_proc.returncode != 0:
        raise SystemExit("❌ 版本一致性校验未通过，已中止提交与打标")

    add_proc = _git(["add", *release_files], root)
    if add_proc.returncode != 0:
        raise SystemExit(f"❌ git add 失败: {add_proc.stderr.strip()}")

    commit_msg = f"chore(release): 发布 v{version}"
    commit_proc = _git(["commit", "-m", commit_msg], root)
    if commit_proc.returncode != 0:
        raise SystemExit(f"❌ git commit 失败: {commit_proc.stderr.strip()}")

    tag = f"v{version}"
    tag_proc = _git(["tag", "-a", tag, "-m", f"Release {tag}"], root)
    if tag_proc.returncode != 0:
        raise SystemExit(f"❌ git tag 失败: {tag_proc.stderr.strip()}")

    print(f"✅ 已本地创建发版提交与标签 {tag}（未自动推送）")
    print("   人工复核后可执行：git push origin main --follow-tags")
    return 0


def main(argv: list[str] | None = None) -> int:
    """命令行入口。"""
    parser = argparse.ArgumentParser(description="一键切版与本地发版打标脚本（严禁自动 git push）")
    parser.add_argument("version", help="目标语义化版本号（如 1.0.5）")
    parser.add_argument("--dry-run", action="store_true", help="仅预演切版步骤，不修改文件")
    parser.add_argument("--notes-from-git", action="store_true", help="从上一 tag 后的 commit 摘要生成 CHANGELOG 草稿")
    args = parser.parse_args(argv)
    return cut_release(args.version, dry_run=args.dry_run, notes_from_git=args.notes_from_git)


if __name__ == "__main__":
    raise SystemExit(main())
