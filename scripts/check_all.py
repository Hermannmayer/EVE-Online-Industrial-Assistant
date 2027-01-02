"""一键全栈验收脚本 — 按改动范围（--fast）或完整 CI 矩阵（--full）执行门禁并输出耗时汇总。"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

sys.stdout.reconfigure(errors="replace")  # type: ignore[union-attr]
sys.stderr.reconfigure(errors="replace")  # type: ignore[union-attr]

_PYTHON_PREFIXES = ("api/", "bootstrap/", "core/", "domain/", "services/", "scripts/", "tests/")
_PYTHON_EXACT = {"pyproject.toml"}
_DOC_PREFIXES = ("docs/",)
_DOC_EXACT = {"README.md", "CHANGELOG.md", "AGENTS.md"}


@dataclass(frozen=True)
class CheckTask:
    """单个验收检查任务定义。"""

    name: str
    cmd: list[str]
    cwd: Path = ROOT
    env: dict[str, str] | None = None


@dataclass(frozen=True)
class CheckResult:
    """单个验收检查执行结果。"""

    name: str
    returncode: int
    duration_sec: float


def _resolve_executable(tool: str) -> str:
    """解析跨平台可执行文件路径（Windows 下优先解析 .cmd/.exe）。"""
    resolved = shutil.which(tool)
    return resolved if resolved else tool


def _collect_changed_files(root: Path = ROOT) -> list[str]:
    """收集工作区未提交改动与相对 HEAD 的变更文件列表（POSIX 相对路径）。"""
    changed: set[str] = set()
    status_proc = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if status_proc.returncode == 0:
        for line in status_proc.stdout.splitlines():
            if len(line) >= 4:
                path_part = line[3:].strip()
                if " -> " in path_part:
                    path_part = path_part.split(" -> ", 1)[1].strip()
                changed.add(path_part.replace("\\", "/"))
    diff_proc = subprocess.run(
        ["git", "diff", "--name-only", "HEAD"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if diff_proc.returncode == 0:
        for line in diff_proc.stdout.splitlines():
            if line.strip():
                changed.add(line.strip().replace("\\", "/"))
    return sorted(changed)


def _resolve_pytest_workers() -> str:
    """计算 pytest xdist worker 数：CI 跑满 auto，本地限制在 ~50% 核心（2~6）防卡死。"""
    if os.environ.get("CI"):
        return "auto"
    cpu_count = os.cpu_count() or 4
    return str(max(2, min(6, cpu_count // 2)))


def build_full_tasks(
    root: Path = ROOT,
    *,
    include_e2e: bool = True,
    include_lint: bool = True,
) -> list[CheckTask]:
    """构建与 CI 一致的全量验收任务列表（默认包含 lint 与隔离合成库 Playwright E2E）。"""
    uv = _resolve_executable("uv")
    npm = _resolve_executable("npm")
    web_dir = root / "web"
    desktop_dir = root / "desktop-electron"
    pytest_env = {"EVE_TEST_LEDGER": "0", "PYTHONUTF8": "1"}

    tasks: list[CheckTask] = []
    if include_lint:
        tasks.extend(
            [
                CheckTask("ruff", [uv, "run", "--frozen", "ruff", "check", "."], cwd=root),
                CheckTask("mypy", [uv, "run", "--frozen", "mypy", ".", "--ignore-missing-imports"], cwd=root),
                CheckTask(
                    "check_docs_links", [uv, "run", "--frozen", "python", "scripts/check_docs_links.py"], cwd=root
                ),
            ]
        )
    tasks.extend(
        [
            CheckTask("check_version", [uv, "run", "--frozen", "python", "scripts/check_version.py"], cwd=root),
            CheckTask(
                "check_architecture", [uv, "run", "--frozen", "python", "scripts/check_architecture.py"], cwd=root
            ),
            CheckTask("check_i18n_keys", [uv, "run", "--frozen", "python", "scripts/check_i18n_keys.py"], cwd=root),
            CheckTask(
                "pytest (full)",
                [uv, "run", "--frozen", "pytest", "tests/", "-q", "-n", _resolve_pytest_workers(), "--maxfail=5"],
                cwd=root,
                env=pytest_env,
            ),
            CheckTask("web:typecheck", [npm, "run", "typecheck"], cwd=web_dir),
            CheckTask("web:test", [npm, "run", "test"], cwd=web_dir),
            CheckTask("web:build", [npm, "run", "build"], cwd=web_dir),
            CheckTask("desktop:typecheck", [npm, "run", "typecheck"], cwd=desktop_dir),
            CheckTask("desktop:test", [npm, "run", "test"], cwd=desktop_dir),
            CheckTask(
                "e2e:synthetic-smoke",
                [uv, "run", "--frozen", "python", "scripts/e2e_server.py", "--synthetic", "--smoke-check"],
                cwd=root,
                env={"PYTHONUTF8": "1"},
            ),
        ]
    )
    if include_e2e:
        tasks.append(build_e2e_task(root))
    return tasks


def build_fast_tasks(changed_files: list[str], root: Path = ROOT) -> list[CheckTask]:
    """根据改动文件列表推导增量验收任务列表。"""
    uv = _resolve_executable("uv")
    npm = _resolve_executable("npm")
    web_dir = root / "web"
    desktop_dir = root / "desktop-electron"
    pytest_env = {"EVE_TEST_LEDGER": "0"}

    has_python = any(f in _PYTHON_EXACT or f.startswith(_PYTHON_PREFIXES) for f in changed_files)
    has_web = any(f.startswith("web/") for f in changed_files)
    has_desktop = any(f.startswith("desktop-electron/") for f in changed_files)
    has_docs = any(f in _DOC_EXACT or f.startswith(_DOC_PREFIXES) for f in changed_files)

    if not any((has_python, has_web, has_desktop, has_docs)):
        return [
            CheckTask("ruff", [uv, "run", "--frozen", "ruff", "check", "."], cwd=root),
            CheckTask("check_version", [uv, "run", "--frozen", "python", "scripts/check_version.py"], cwd=root),
            CheckTask("check_docs_links", [uv, "run", "--frozen", "python", "scripts/check_docs_links.py"], cwd=root),
            CheckTask(
                "check_architecture", [uv, "run", "--frozen", "python", "scripts/check_architecture.py"], cwd=root
            ),
            CheckTask("check_i18n_keys", [uv, "run", "--frozen", "python", "scripts/check_i18n_keys.py"], cwd=root),
        ]

    tasks: list[CheckTask] = []
    if has_python:
        tasks.append(CheckTask("ruff", [uv, "run", "--frozen", "ruff", "check", "."], cwd=root))
        tasks.append(
            CheckTask("check_version", [uv, "run", "--frozen", "python", "scripts/check_version.py"], cwd=root)
        )
        tasks.append(
            CheckTask(
                "check_architecture", [uv, "run", "--frozen", "python", "scripts/check_architecture.py"], cwd=root
            )
        )
        changed_tests = [
            f for f in changed_files if f.startswith("tests/") and f.endswith(".py") and (root / f).exists()
        ]
        gate_test = "tests/test_architecture_gates.py"
        targets = changed_tests if changed_tests else [gate_test]
        if gate_test not in targets and (root / gate_test).exists():
            targets.append(gate_test)
        tasks.append(
            CheckTask(
                "pytest (targeted)",
                [uv, "run", "--frozen", "pytest", *targets, "-q"],
                cwd=root,
                env=pytest_env,
            )
        )

    if has_web:
        tasks.append(
            CheckTask("check_i18n_keys", [uv, "run", "--frozen", "python", "scripts/check_i18n_keys.py"], cwd=root)
        )
        tasks.append(CheckTask("web:typecheck", [npm, "run", "typecheck"], cwd=web_dir))
        tasks.append(CheckTask("web:test", [npm, "run", "test"], cwd=web_dir))

    if has_desktop:
        tasks.append(CheckTask("desktop:typecheck", [npm, "run", "typecheck"], cwd=desktop_dir))
        tasks.append(CheckTask("desktop:test", [npm, "run", "test"], cwd=desktop_dir))
        if not has_python:
            tasks.append(
                CheckTask(
                    "pytest (gates)",
                    [uv, "run", "--frozen", "pytest", "tests/test_architecture_gates.py", "-q"],
                    cwd=root,
                    env=pytest_env,
                )
            )

    if has_docs:
        tasks.append(
            CheckTask("check_docs_links", [uv, "run", "--frozen", "python", "scripts/check_docs_links.py"], cwd=root)
        )

    return tasks


def _run_task(task: CheckTask) -> CheckResult:
    """执行单个检查任务并记录耗时。"""
    print(f"\n==> [{task.name}] {' '.join(task.cmd)} (cwd={task.cwd.relative_to(ROOT) if task.cwd != ROOT else '.'})")
    merged_env = os.environ.copy()
    if task.env:
        merged_env.update(task.env)
    started = time.perf_counter()
    creationflags = (
        getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
        if sys.platform == "win32" and not os.environ.get("CI")
        else 0
    )
    proc = subprocess.run(task.cmd, cwd=task.cwd, env=merged_env, check=False, creationflags=creationflags)
    elapsed = time.perf_counter() - started
    return CheckResult(name=task.name, returncode=proc.returncode, duration_sec=elapsed)


def _print_summary(results: list[CheckResult]) -> None:
    """打印统一格式的检查耗时与状态汇总表。"""
    total_sec = sum(r.duration_sec for r in results)
    print("\n" + "=" * 64)
    print(f"{'Check':<24} {'Status':<10} {'Time':>10}")
    print("-" * 64)
    for res in results:
        status = "PASS" if res.returncode == 0 else f"FAIL({res.returncode})"
        print(f"{res.name:<24} {status:<10} {res.duration_sec:>8.2f}s")
    print("-" * 64)
    print(f"{'Total':<24} {'':<10} {total_sec:>8.2f}s")
    print("=" * 64)


def build_e2e_task(root: Path = ROOT) -> CheckTask:
    """构建 CI 同款最小合成库 Playwright E2E 巡检任务。"""
    npm = _resolve_executable("npm")
    return CheckTask(
        "e2e:synthetic-playwright",
        [npm, "run", "e2e"],
        cwd=root / "web",
        env={"E2E_FORCE_SYNTHETIC": "1"},
    )


def main(argv: list[str] | None = None) -> int:
    """解析命令行参数并执行增量或全量验收。"""
    parser = argparse.ArgumentParser(description="EVE Online Industrial Assistant 一键全栈验收脚本")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--fast", action="store_true", help="仅运行受当前工作区改动影响的检查（默认）")
    mode.add_argument("--full", action="store_true", help="完整运行 CI 全套门禁检查")
    parser.add_argument(
        "--e2e",
        action="store_true",
        help="额外运行 E2E_FORCE_SYNTHETIC=1 Playwright 点击巡检（--fast 下追加，--full 下幂等）",
    )
    parser.add_argument(
        "--no-e2e",
        action="store_true",
        help="--full 模式下跳过 Playwright 浏览器 E2E 巡检",
    )
    parser.add_argument(
        "--skip-lint",
        action="store_true",
        help="--full 模式下跳过已由前置钩子覆盖的 ruff/mypy/check_docs_links",
    )
    parser.add_argument("--dry-run", action="store_true", help="仅打印计划执行的命令，不实际运行")
    args = parser.parse_args(argv)

    if args.full:
        include_e2e = not args.no_e2e or args.e2e
        include_lint = not args.skip_lint
        tasks = build_full_tasks(ROOT, include_e2e=include_e2e, include_lint=include_lint)
        mode_label = "full" if include_e2e else "full (no-e2e)"
        if not include_lint:
            mode_label = f"{mode_label}, skip-lint"
    else:
        changed = _collect_changed_files(ROOT)
        tasks = build_fast_tasks(changed, ROOT)
        mode_label = f"fast ({len(changed)} changed files)"

    if args.e2e and not any(t.name == "e2e:synthetic-playwright" for t in tasks):
        tasks.append(build_e2e_task(ROOT))
        mode_label = f"{mode_label} + e2e"

    print(f"check_all mode: {mode_label}, {len(tasks)} task(s)")
    if args.dry_run:
        for task in tasks:
            rel_cwd = task.cwd.relative_to(ROOT) if task.cwd != ROOT else Path(".")
            print(f"  - [{task.name}] ({rel_cwd}) {' '.join(task.cmd)}")
        return 0

    results = [_run_task(task) for task in tasks]
    _print_summary(results)
    return 0 if all(r.returncode == 0 for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
