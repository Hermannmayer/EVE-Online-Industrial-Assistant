"""AST 结构健康门禁：Import Graph DAG 无环检查、分层红线、双水位行数与单函数上限预警。"""

from __future__ import annotations

import ast
import pathlib
import sys
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
LAYERS = ("core", "domain", "repositories", "services", "api")

# Stage 3 / Phase 3 已彻底清零全部存量强连通分量，保持空集合严禁新环回流。
CYCLE_TRANSITION_ALLOWLIST: frozenset[frozenset[str]] = frozenset()

_FORBIDDEN_DOMAIN_ROOTS = frozenset({"sqlite3", "duckdb", "fastapi", "urllib", "httpx", "services", "api"})


def _collect_modules(root: pathlib.Path = REPO_ROOT) -> dict[str, pathlib.Path]:
    """收集架构分层下的全部 Python 模块映射（模块名 -> 文件路径）。"""
    mods: dict[str, pathlib.Path] = {}
    for layer in LAYERS:
        layer_dir = root / layer
        if not layer_dir.exists():
            continue
        for py_file in sorted(layer_dir.rglob("*.py")):
            rel = py_file.relative_to(root).with_suffix("")
            parts = list(rel.parts)
            if parts[-1] == "__init__":
                parts = parts[:-1]
            mods[".".join(parts)] = py_file
    return mods


def _resolve_import_targets(cur_mod: str, node: ast.Import | ast.ImportFrom, is_pkg: bool) -> list[str]:
    """将 AST 导入节点解析为候选模块名列表。"""
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if node.level == 0:
        base = node.module or ""
    else:
        parts = cur_mod.split(".")
        if not is_pkg:
            parts = parts[:-1]
        up = node.level - 1
        if up > 0:
            parts = parts[:-up]
        base = ".".join(parts + ([node.module] if node.module else []))
    targets = [base] if base else []
    for alias in node.names:
        if alias.name != "*":
            targets.append(f"{base}.{alias.name}" if base else alias.name)
    return targets


def _match_module(name: str, known: dict[str, pathlib.Path]) -> str | None:
    """将导入路径向上收敛到已知仓库模块名。"""
    cur = name
    while cur:
        if cur in known:
            return cur
        if "." not in cur:
            break
        cur = cur.rsplit(".", 1)[0]
    return None


def _build_import_graph(root: pathlib.Path = REPO_ROOT) -> dict[str, set[str]]:
    """扫描顶层与函数体内延迟导入，构建完整模块依赖有向图。"""
    mods = _collect_modules(root)
    edges: dict[str, set[str]] = {m: set() for m in mods}
    for mod, path in mods.items():
        is_pkg = path.name == "__init__.py"
        tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"), filename=path.as_posix())
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                for cand in _resolve_import_targets(mod, node, is_pkg):
                    target = _match_module(cand, mods)
                    if target and target != mod:
                        edges[mod].add(target)
    return edges


def find_import_cycles(root: pathlib.Path = REPO_ROOT) -> list[frozenset[str]]:
    """使用 Tarjan SCC 算法返回依赖图中的所有强连通分量（长度 > 1）。"""
    edges = _build_import_graph(root)
    idx = 0
    stack: list[str] = []
    on_stack: set[str] = set()
    indices: dict[str, int] = {}
    lowlinks: dict[str, int] = {}
    sccs: list[frozenset[str]] = []

    def strongconnect(v: str) -> None:
        nonlocal idx
        indices[v] = lowlinks[v] = idx
        idx += 1
        stack.append(v)
        on_stack.add(v)
        for w in edges.get(v, ()):
            if w not in indices:
                strongconnect(w)
                lowlinks[v] = min(lowlinks[v], lowlinks[w])
            elif w in on_stack:
                lowlinks[v] = min(lowlinks[v], indices[w])
        if lowlinks[v] == indices[v]:
            comp: list[str] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp.append(w)
                if w == v:
                    break
            if len(comp) > 1:
                sccs.append(frozenset(comp))

    for node in sorted(edges):
        if node not in indices:
            strongconnect(node)
    return sorted(sccs, key=lambda c: (len(c), sorted(c)))


def find_unexpected_import_cycles(root: pathlib.Path = REPO_ROOT) -> list[list[str]]:
    """返回不在过渡白名单内的新增或膨胀循环依赖分量。"""
    unexpected: list[list[str]] = []
    for scc in find_import_cycles(root):
        if scc not in CYCLE_TRANSITION_ALLOWLIST:
            unexpected.append(sorted(scc))
    return unexpected


def find_domain_layer_violations(root: pathlib.Path = REPO_ROOT) -> list[str]:
    """检查 domain/ 是否非法导入了 IO、Web 框架、服务层或 API 层。"""
    domain_dir = root / "domain"
    if not domain_dir.exists():
        return []
    violations: list[str] = []
    for py_file in sorted(domain_dir.rglob("*.py")):
        rel = py_file.relative_to(root).as_posix()
        tree = ast.parse(py_file.read_text(encoding="utf-8", errors="ignore"), filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    if top in _FORBIDDEN_DOMAIN_ROOTS:
                        violations.append(f"{rel}:{node.lineno} import {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                top = node.module.split(".", 1)[0]
                if top in _FORBIDDEN_DOMAIN_ROOTS:
                    violations.append(f"{rel}:{node.lineno} from {node.module} import ...")
    return violations


def find_api_direct_sqlite_violations(root: pathlib.Path = REPO_ROOT) -> list[str]:
    """检查 api/ 是否直接调用 sqlite3.connect 或实例化 sqlite3.Connection。"""
    api_dir = root / "api"
    if not api_dir.exists():
        return []
    violations: list[str] = []
    for py_file in sorted(api_dir.rglob("*.py")):
        rel = py_file.relative_to(root).as_posix()
        tree = ast.parse(py_file.read_text(encoding="utf-8", errors="ignore"), filename=rel)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if (
                isinstance(func, ast.Attribute)
                and isinstance(func.value, ast.Name)
                and func.value.id == "sqlite3"
                and func.attr in {"connect", "Connection"}
            ):
                violations.append(f"{rel}:{node.lineno} sqlite3.{func.attr}()")
    return violations


def collect_line_and_function_health(root: pathlib.Path = REPO_ROOT) -> dict[str, Any]:
    """收集双水位行数（700/800，Electron 300/350 与 1500 总预算）与单函数 >120 行预警。"""
    hard_errors: list[str] = []
    warnings: list[str] = []
    long_funcs: list[str] = []

    for layer in LAYERS:
        layer_dir = root / layer
        if not layer_dir.exists():
            continue
        for py_file in sorted(layer_dir.rglob("*.py")):
            rel = py_file.relative_to(root).as_posix()
            text = py_file.read_text(encoding="utf-8", errors="ignore")
            lines = len(text.splitlines())
            if lines > 800:
                hard_errors.append(f"{rel}: {lines} > 800")
            elif lines > 700:
                warnings.append(f"{rel}: {lines} > 700 (yellow)")
            tree = ast.parse(text, filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.end_lineno is not None:
                    span = node.end_lineno - node.lineno + 1
                    if span > 120:
                        long_funcs.append(f"{rel}:{node.lineno} {node.name}() = {span} lines")

    web_src = root / "web" / "src"
    if web_src.exists():
        for ts_file in sorted(web_src.rglob("*")):
            if ts_file.suffix not in {".ts", ".tsx"}:
                continue
            rel = ts_file.relative_to(root).as_posix()
            if any(seg in rel for seg in ("/i18n/", "/__tests__/", ".test.", ".spec.", ".generated.")):
                continue
            lines = len(ts_file.read_text(encoding="utf-8", errors="ignore").splitlines())
            if lines > 800:
                hard_errors.append(f"{rel}: {lines} > 800")
            elif lines > 700:
                warnings.append(f"{rel}: {lines} > 700 (yellow)")

    electron_src = root / "desktop-electron" / "src"
    electron_total = 0
    if electron_src.exists():
        for ts_file in sorted(electron_src.rglob("*.ts")):
            if "__tests__" in ts_file.parts or ts_file.name.endswith(".test.ts"):
                continue
            rel = ts_file.relative_to(root).as_posix()
            lines = len(ts_file.read_text(encoding="utf-8", errors="ignore").splitlines())
            electron_total += lines
            if lines > 350:
                hard_errors.append(f"{rel}: {lines} > 350")
            elif lines > 300:
                warnings.append(f"{rel}: {lines} > 300 (yellow)")
        if electron_total > 1500:
            hard_errors.append(f"desktop-electron/src total: {electron_total} > 1500")

    return {
        "hard_errors": hard_errors,
        "warnings": warnings,
        "long_funcs": long_funcs,
        "electron_total": electron_total,
    }


_RAW_URLOPEN_ALLOWLIST: frozenset[str] = frozenset(
    {
        "core/outbound_http.py",
    }
)


def find_raw_urlopen_violations(root: pathlib.Path = REPO_ROOT) -> list[str]:
    """检查生产代码中是否绕过 core/outbound_http.py 直接调用 urllib.request.urlopen。"""
    violations: list[str] = []
    for layer in LAYERS:
        layer_dir = root / layer
        if not layer_dir.exists():
            continue
        for py_file in sorted(layer_dir.rglob("*.py")):
            rel = py_file.relative_to(root).as_posix()
            if rel in _RAW_URLOPEN_ALLOWLIST:
                continue
            tree = ast.parse(py_file.read_text(encoding="utf-8", errors="ignore"), filename=rel)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                if (
                    isinstance(func, ast.Attribute)
                    and func.attr == "urlopen"
                    and isinstance(func.value, ast.Attribute)
                    and func.value.attr == "request"
                ) or (isinstance(func, ast.Name) and func.id == "urlopen"):
                    violations.append(f"{rel}:{node.lineno} raw urlopen()")
    return violations


def find_services_to_api_violations(root: pathlib.Path = REPO_ROOT) -> list[str]:
    """检查 services/ 是否反向导入了 api/ 层模块（零容忍）。"""
    services_dir = root / "services"
    if not services_dir.exists():
        return []
    violations: list[str] = []
    for py_file in sorted(services_dir.rglob("*.py")):
        rel = py_file.relative_to(root).as_posix()
        tree = ast.parse(py_file.read_text(encoding="utf-8", errors="ignore"), filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "api" or alias.name.startswith("api."):
                        violations.append(f"{rel}:{node.lineno} import {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                if node.module == "api" or node.module.startswith("api."):
                    violations.append(f"{rel}:{node.lineno} from {node.module} import ...")
    return violations


def main() -> int:
    """运行全部 AST 架构与健康门禁检查并输出汇总。"""
    sccs = find_import_cycles()
    unexpected_cycles = [sorted(c) for c in sccs if c not in CYCLE_TRANSITION_ALLOWLIST]
    domain_violations = find_domain_layer_violations()
    api_sqlite_violations = find_api_direct_sqlite_violations()
    services_api_violations = find_services_to_api_violations()
    raw_urlopen_violations = find_raw_urlopen_violations()
    health = collect_line_and_function_health()

    print(
        f"Architecture check: cycles={len(sccs)} (allowlist={len(CYCLE_TRANSITION_ALLOWLIST)}, "
        f"unexpected={len(unexpected_cycles)}), domain_violations={len(domain_violations)}, "
        f"api_sqlite_violations={len(api_sqlite_violations)}, "
        f"services_to_api={len(services_api_violations)}, "
        f"raw_urlopen={len(raw_urlopen_violations)}, "
        f"line_errors={len(health['hard_errors'])}, yellow_warnings={len(health['warnings'])}, "
        f"long_funcs(>120)={len(health['long_funcs'])}, electron_total={health['electron_total']}/1500"
    )
    if health["warnings"]:
        print(f"[WARN] 贴线预警文件 ({len(health['warnings'])}):")
        for item in health["warnings"][:15]:
            print(f"  - {item}")
    if health["long_funcs"]:
        print(f"[WARN] 超 120 行函数 ({len(health['long_funcs'])}):")
        for item in health["long_funcs"][:15]:
            print(f"  - {item}")

    failed = False
    if unexpected_cycles:
        failed = True
        print("[FAIL] 发现未登记的循环依赖强连通分量:", file=sys.stderr)
        for comp in unexpected_cycles:
            print(f"  - {comp}", file=sys.stderr)
    if domain_violations:
        failed = True
        print("[FAIL] domain/ 层非法导入:", file=sys.stderr)
        for item in domain_violations:
            print(f"  - {item}", file=sys.stderr)
    if api_sqlite_violations:
        failed = True
        print("[FAIL] api/ 层直接操作 sqlite3:", file=sys.stderr)
        for item in api_sqlite_violations:
            print(f"  - {item}", file=sys.stderr)
    if services_api_violations:
        failed = True
        print("[FAIL] services/ 层反向导入 api/:", file=sys.stderr)
        for item in services_api_violations:
            print(f"  - {item}", file=sys.stderr)
    if raw_urlopen_violations:
        failed = True
        print("[FAIL] 发现绕过 core/outbound_http.py 的裸 urlopen 调用:", file=sys.stderr)
        for item in raw_urlopen_violations:
            print(f"  - {item}", file=sys.stderr)
    if health["hard_errors"]:
        failed = True
        print("[FAIL] 单文件/总量行数超过硬红线:", file=sys.stderr)
        for item in health["hard_errors"]:
            print(f"  - {item}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
