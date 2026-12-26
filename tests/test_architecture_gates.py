"""后端架构门禁：禁止静默吞异常，并要求 services 维持域子包布局。"""

from __future__ import annotations

import ast
import pathlib

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent


def test_services_top_level_has_no_ungrouped_modules() -> None:
    """services/ 顶层只允许 __init__.py；新服务必须放入业务域子包。"""
    offenders = sorted(p.name for p in (REPO_ROOT / "services").glob("*.py") if p.name != "__init__.py")
    assert offenders == [], "services/ 顶层出现未分组服务，请迁入对应业务域子包：\n" + "\n".join(offenders)


def test_no_silent_exception_swallows_in_core_pipelines() -> None:
    """core / services 生产代码禁止单行静默 `except Exception: pass/return/continue`。"""
    offenders: list[str] = []
    for top in ("core", "services"):
        for p in sorted((REPO_ROOT / top).rglob("*.py")):
            rel_str = p.relative_to(REPO_ROOT).as_posix()
            src = p.read_text(encoding="utf-8", errors="ignore")
            tree = ast.parse(src, filename=rel_str)
            for node in ast.walk(tree):
                if isinstance(node, ast.ExceptHandler):
                    if node.type is None or (isinstance(node.type, ast.Name) and node.type.id == "Exception"):
                        if len(node.body) == 1 and isinstance(node.body[0], (ast.Pass, ast.Continue, ast.Return)):
                            offenders.append(f"{rel_str}:{node.lineno}")
    assert offenders == [], "全仓生产代码发现静默吞异常（请至少记录 log.debug(..., exc_info=True)）:\n" + "\n".join(
        offenders
    )
