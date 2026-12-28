"""后端与全端架构门禁：禁止静默吞异常、维持域子包布局、限制单文件行数与 Electron 壳预算。"""

from __future__ import annotations

import ast
import pathlib

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent

_MAX_SOURCE_LINES = 800

_LINE_BUDGET_ALLOWLIST: dict[str, int] = {
    "services/infra/schema_migrations.py": 1480,
    "services/storage/inventory_manager.py": 982,
    "services/importers/sde_loader.py": 936,
    "services/esi/data_sync_service.py": 904,
    "services/infra/update_service.py": 887,
    "services/industry/plan_service.py": 856,
    "services/market/market_barometer_service.py": 854,
    "api/routes/industry/plans.py": 849,
    "web/src/pages/windows/commerce/ManufacturableWindow.tsx": 843,
    "domain/contract_analysis.py": 824,
    "services/importers/getlpstore.py": 815,
    "api/routes/industry/parallel.py": 812,
    "api/routes/ai/chat.py": 808,
    "services/importers/getcontracts.py": 807,
}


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
                    is_broad = (
                        node.type is None
                        or (isinstance(node.type, ast.Name) and node.type.id in ("Exception", "BaseException"))
                        or (
                            isinstance(node.type, ast.Tuple)
                            and any(
                                isinstance(elt, ast.Name) and elt.id in ("Exception", "BaseException")
                                for elt in node.type.elts
                            )
                        )
                    )
                    if (
                        is_broad
                        and len(node.body) == 1
                        and isinstance(node.body[0], (ast.Pass, ast.Continue, ast.Return))
                    ):
                        stmt = node.body[0]
                        if (
                            isinstance(stmt, ast.Return)
                            and node.name
                            and stmt.value is not None
                            and any(isinstance(sub, ast.Name) and sub.id == node.name for sub in ast.walk(stmt.value))
                        ):
                            continue
                        offenders.append(f"{rel_str}:{node.lineno}")
    assert offenders == [], "全仓生产代码发现静默吞异常（请至少记录 log.debug(..., exc_info=True)）:\n" + "\n".join(
        offenders
    )


def test_no_oversized_source_files() -> None:
    """api/core/domain/services 下的 .py 与 web/src 下的 .ts/.tsx 新文件一律 ≤ 800 行，存量白名单只减不增。"""
    offenders: list[str] = []
    for top in ("api", "core", "domain", "services"):
        for p in sorted((REPO_ROOT / top).rglob("*.py")):
            rel = p.relative_to(REPO_ROOT).as_posix()
            lines = len(p.read_text(encoding="utf-8", errors="ignore").splitlines())
            limit = _LINE_BUDGET_ALLOWLIST.get(rel, _MAX_SOURCE_LINES)
            if lines > limit:
                offenders.append(f"{rel}: {lines} > {limit}")
    for p in sorted((REPO_ROOT / "web" / "src").rglob("*")):
        if p.suffix not in {".ts", ".tsx"}:
            continue
        rel = p.relative_to(REPO_ROOT).as_posix()
        if any(seg in rel for seg in ("/i18n/", "/__tests__/", ".test.", ".spec.", ".generated.")):
            continue
        lines = len(p.read_text(encoding="utf-8", errors="ignore").splitlines())
        limit = _LINE_BUDGET_ALLOWLIST.get(rel, _MAX_SOURCE_LINES)
        if lines > limit:
            offenders.append(f"{rel}: {lines} > {limit}")
    assert offenders == [], "以下源文件超出单文件行数上限：\n" + "\n".join(offenders)


def test_electron_shell_line_budget() -> None:
    """desktop-electron/src/*.ts 总行数必须 ≤ 1,000（零业务逻辑极薄壳）。"""
    total = 0
    for p in sorted((REPO_ROOT / "desktop-electron" / "src").rglob("*.ts")):
        if "__tests__" in p.parts or p.name.endswith(".test.ts"):
            continue
        total += len(p.read_text(encoding="utf-8", errors="ignore").splitlines())
    assert total <= 1000, f"desktop-electron/src/*.ts 总行数超标：{total} > 1000"


def _strip_ts_comments(src: str) -> str:
    """剥离 // 与 /* */ 注释，避免字符串检查被注释欺骗。"""
    import re

    without_block = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"//.*", "", without_block)


def test_release_and_packaged_runtime_invariants() -> None:
    """锁死打包运行态与发版防呆不变量，防止老坑回归。"""
    import json
    import tomllib

    import yaml

    sidecar_src = _strip_ts_comments(
        (REPO_ROOT / "desktop-electron" / "src" / "sidecar.ts").read_text(encoding="utf-8")
    )
    assert "EVE_ASSISTANT_APP_ROOT" in sidecar_src, (
        "desktop-electron/src/sidecar.ts 打包态必须传入 EVE_ASSISTANT_APP_ROOT（指向 userData），"
        "禁止把 user.db 写进安装目录"
    )

    main_src = _strip_ts_comments((REPO_ROOT / "desktop-electron" / "src" / "main.ts").read_text(encoding="utf-8"))
    assert "setupAutoUpdater(" not in main_src, (
        "desktop-electron/src/main.ts 禁止启用与 UpdateBanner 冲突的 electron-updater"
    )

    desktop_pkg = json.loads((REPO_ROOT / "desktop-electron" / "package.json").read_text(encoding="utf-8"))
    assert "electron-updater" not in (desktop_pkg.get("dependencies") or {}), (
        "desktop-electron/package.json 禁止残留未使用的 electron-updater 依赖"
    )
    assert not (REPO_ROOT / "desktop-electron" / "src" / "updater.ts").exists(), (
        "desktop-electron/src/updater.ts 已停用，请保持移除状态"
    )

    release_doc = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8"))
    on_block = release_doc.get("on") or release_doc.get(True) or {}
    push_block = on_block.get("push") or {}
    assert "branches" not in push_block, (
        ".github/workflows/release.yml 禁止在 push branches 时自动发版，必须仅由 v*.*.* tag 或 workflow_dispatch 触发"
    )
    assert any("v*" in str(tag) for tag in (push_block.get("tags") or [])), (
        ".github/workflows/release.yml 必须显式配置 v*.*.* tag 触发发版"
    )

    pyproject_data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    upload_flag = (
        pyproject_data.get("tool", {}).get("semantic_release", {}).get("publish", {}).get("upload_to_vcs_release")
    )
    assert upload_flag is False, (
        "pyproject.toml [tool.semantic_release.publish].upload_to_vcs_release 必须为 false，禁止自动建空 Release"
    )
