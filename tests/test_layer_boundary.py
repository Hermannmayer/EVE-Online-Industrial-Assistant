"""后端分层依赖边界与 Web 源码隔离门禁。"""

from __future__ import annotations

import ast
import re
from pathlib import Path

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
    """domain/ 必须为纯业务计算层，禁止依赖服务/接口层、桌面层与 sqlite3。"""
    domain_dir = REPO_ROOT / "domain"
    assert domain_dir.exists(), "domain/ directory must exist"
    violations = _scan_forbidden_imports(domain_dir, ("services", "sqlite3", "api", "desktop"))
    assert violations == [], "domain/ 出现跨层依赖：\n" + "\n".join(violations)


def test_core_layer_must_not_depend_on_services_or_entrypoints() -> None:
    """core/ 基础设施层禁止反向依赖 services/、api/ 或 desktop/。"""
    violations = _scan_forbidden_imports(REPO_ROOT / "core", ("services", "api", "desktop"))
    assert violations == [], "core/ 出现跨层依赖：\n" + "\n".join(violations)


def test_services_layer_must_not_depend_on_desktop_or_web() -> None:
    """services/ 服务层禁止反向依赖 desktop/ 或 web/。"""
    violations = _scan_forbidden_imports(REPO_ROOT / "services", ("desktop", "web"))
    assert violations == [], "services/ 出现跨层依赖：\n" + "\n".join(violations)


def test_api_routes_must_not_depend_on_desktop_or_test_assets() -> None:
    """api/routes/ 请求处理层禁止依赖桌面外壳、测试或脚本资产。"""
    routes_dir = REPO_ROOT / "api" / "routes"
    assert routes_dir.exists(), "api/routes directory must exist"
    violations = _scan_forbidden_imports(routes_dir, ("desktop", "desktop_electron", "scripts", "tests"))
    assert violations == [], "api/routes/ 出现跨层依赖：\n" + "\n".join(violations)


def test_services_top_level_must_stay_package_only() -> None:
    """services/ 顶层禁止直接新增 .py，服务必须归入既有域子包。"""
    offenders = sorted(path.name for path in (REPO_ROOT / "services").glob("*.py") if path.name != "__init__.py")
    assert offenders == [], "services/ 顶层出现未分组模块：\n" + "\n".join(offenders)


def test_web_source_must_not_import_python_backend() -> None:
    """web/src 只能依赖浏览器侧模块，禁止直接引用任何 Python 后端包。"""
    web_src = REPO_ROOT / "web" / "src"
    assert web_src.exists(), "web/src directory must exist"
    backend_roots = ("api", "bootstrap", "core", "database", "desktop", "domain", "services", "scripts", "tests")
    import_spec = re.compile(r"""(?:from\s+|require\(\s*|import\(\s*)['"]([^'"]+)['"]""")
    file_suffixes = {".ts", ".tsx", ".js", ".jsx"}
    offenders: list[str] = []
    for path in sorted(web_src.rglob("*")):
        if path.suffix not in file_suffixes:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for spec in import_spec.findall(text):
            target = spec
            if spec.startswith("."):
                resolved = (path.parent / spec).resolve()
                try:
                    target = resolved.relative_to(REPO_ROOT).as_posix()
                except ValueError:
                    continue
            if target.split("/", 1)[0] in backend_roots:
                offenders.append(f"{path.relative_to(REPO_ROOT).as_posix()} imports {spec}")
    assert offenders == [], "web/src 直接引用 Python 后端：\n" + "\n".join(offenders)


def test_modular_monolith_domain_isolation() -> None:
    """平级业务域（ai / contracts / market_pulse / industry / inventory）禁止新增交叉直接导入。"""
    services_dir = REPO_ROOT / "services"
    domain_prefixes: dict[str, tuple[str, ...]] = {
        "ai": ("ai_",),
        "contracts": ("contract",),
        "market_pulse": ("market_pulse", "market_index", "market_chain"),
        "industry": ("plan_", "industry_", "launcher_", "procurement_"),
        "inventory": ("inventory_", "hangar_", "blueprint_inventory"),
    }
    allowed_cross_edges: set[tuple[str, str, str]] = {
        ("industry", "ai", "services.ai.tools.common"),
        ("industry", "ai", "services.ai.tools.inventory_tools"),
        ("industry", "ai", "services.ai.tools.market_tools"),
        ("industry", "ai", "services.ai.tools.proposal_tools"),
        ("industry", "inventory", "services.industry.hangar_industry_config"),
        ("industry", "inventory", "services.storage.inventory_manager"),
        ("inventory", "ai", "services.ai.tools.common"),
        ("inventory", "industry", "services.industry.plan_category"),
        ("inventory", "industry", "services.industry.plan_job_kinds"),
    }

    def _classify(stem: str) -> str | None:
        for domain, prefixes in domain_prefixes.items():
            if any(stem.startswith(pref) for pref in prefixes):
                return domain
        return None

    violations: list[str] = []
    for path in sorted(services_dir.rglob("*.py")):
        # services/ai/tools/ 内工具按领域命名但同属 AI 工具子包，不计作跨业务域依赖
        if "tools" in path.relative_to(services_dir).parts:
            continue
        src_domain = _classify(path.stem)
        if src_domain is None:
            continue
        rel = path.relative_to(REPO_ROOT).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules = [node.module]
            for mod in modules:
                if not mod.startswith("services."):
                    continue
                target_stem = mod.split(".")[-1]
                dst_domain = _classify(target_stem)
                if dst_domain is None or dst_domain == src_domain:
                    continue
                if (src_domain, dst_domain, mod) not in allowed_cross_edges:
                    lineno = getattr(node, "lineno", 0)
                    violations.append(f"{rel}:{lineno} [{src_domain} -> {dst_domain}] imports {mod}")
    assert violations == [], "检测到未授权的业务域交叉依赖：\n" + "\n".join(violations)
