"""Milestone 1: 三层依赖边界与 QML 静态编译（pyside6-qmllint）自动化门禁。"""

from __future__ import annotations

import ast
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent


def _scan_forbidden_imports(root_dir: Path, forbidden_prefixes: tuple[str, ...]) -> list[str]:
    violations: list[str] = []
    for path in sorted(root_dir.rglob("*.py")):
        rel = path.relative_to(REPO_ROOT).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    for pref in forbidden_prefixes:
                        if alias.name == pref or alias.name.startswith(pref + "."):
                            violations.append(f"{rel}:{node.lineno} imports {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                for pref in forbidden_prefixes:
                    if node.module == pref or node.module.startswith(pref + "."):
                        violations.append(f"{rel}:{node.lineno} from {node.module}")
    return violations


def test_domain_layer_purity() -> None:
    """domain/ 必须为纯业务计算层，禁止依赖 PySide6 / services / ui_qml / sqlite3。"""
    domain_dir = REPO_ROOT / "domain"
    if not domain_dir.exists():
        pytest.skip("domain/ directory not present")
    violations = _scan_forbidden_imports(domain_dir, ("PySide6", "services", "ui_qml", "sqlite3"))
    assert violations == [], "domain/ 出现跨层依赖：\n" + "\n".join(violations)


def test_core_layer_must_not_depend_on_ui_or_services() -> None:
    """core/ 基础设施层禁止反向依赖 ui_qml/ 或 services/。"""
    violations = _scan_forbidden_imports(REPO_ROOT / "core", ("ui_qml", "services"))
    assert violations == [], "core/ 出现跨层依赖：\n" + "\n".join(violations)


def test_services_layer_must_not_depend_on_ui_qml() -> None:
    """services/ 服务层禁止反向依赖 ui_qml/。"""
    violations = _scan_forbidden_imports(REPO_ROOT / "services", ("ui_qml",))
    assert violations == [], "services/ 出现跨层依赖：\n" + "\n".join(violations)


def test_qmllint_zero_errors() -> None:
    """全仓 QML 文件必须通过 pyside6-qmllint 零 Error 检查。"""
    qmllint = Path(sys.executable).parent / "pyside6-qmllint"
    if not qmllint.exists():
        found = shutil.which("pyside6-qmllint")
        if not found:
            pytest.skip("pyside6-qmllint not installed in current environment")
        qmllint = Path(found)

    qml_files = sorted((REPO_ROOT / "ui_qml" / "qml").rglob("*.qml"))
    assert qml_files, "未发现任何 QML 文件"

    proc = subprocess.run(
        [str(qmllint), "-I", str(REPO_ROOT / "ui_qml" / "qml"), *(str(p) for p in qml_files)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    combined = (proc.stdout + "\n" + proc.stderr).strip()
    errors = [line for line in combined.splitlines() if line.startswith("Error:")]
    assert proc.returncode == 0 and not errors, "pyside6-qmllint 检测到错误：\n" + "\n".join(errors[:30])
