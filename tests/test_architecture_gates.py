"""后端与全端架构门禁：禁止静默吞异常、维持域子包布局、限制单文件行数与 Electron 壳预算。"""

from __future__ import annotations

import ast
import pathlib

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent

_MAX_SOURCE_LINES = 800

_LINE_BUDGET_ALLOWLIST: dict[str, int] = {}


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
    """desktop-electron/src/*.ts 须满足单文件 ≤ 350 行且总行数 ≤ 1,500（零业务逻辑薄壳）。"""
    max_file_lines = 350
    max_total_lines = 1500
    total = 0
    offenders: list[str] = []
    for p in sorted((REPO_ROOT / "desktop-electron" / "src").rglob("*.ts")):
        if "__tests__" in p.parts or p.name.endswith(".test.ts"):
            continue
        lines = len(p.read_text(encoding="utf-8", errors="ignore").splitlines())
        total += lines
        if lines > max_file_lines:
            rel = p.relative_to(REPO_ROOT).as_posix()
            offenders.append(f"{rel}: {lines} > {max_file_lines}")
    assert offenders == [], "desktop-electron/src/ 以下单文件超出 350 行上限：\n" + "\n".join(offenders)
    assert total <= max_total_lines, f"desktop-electron/src/*.ts 总行数超标：{total} > {max_total_lines}"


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

    inno_iss = REPO_ROOT / "desktop-electron" / "build" / "inno" / "eve-industrial-assistant.iss"
    inno_isl = REPO_ROOT / "desktop-electron" / "build" / "inno" / "ChineseSimplified.isl"
    assert inno_iss.is_file(), "缺少 Inno Setup 安装脚本 desktop-electron/build/inno/eve-industrial-assistant.iss"
    assert inno_isl.is_file(), "缺少 Inno Setup 简体中文覆写包 desktop-electron/build/inno/ChineseSimplified.isl"
    iss_text = inno_iss.read_text(encoding="utf-8")
    assert "CloseApplications=force" in iss_text, "Inno Setup 脚本必须启用 CloseApplications=force"
    assert "PrivilegesRequired=lowest" in iss_text, (
        "Inno Setup 脚本必须默认每用户免 UAC 安装 (PrivilegesRequired=lowest)"
    )
    assert "python.exe" in iss_text and "KillEmbeddedPython" in iss_text, (
        "Inno Setup 脚本必须在安装前无条件清理嵌入式 python.exe"
    )
    assert "CleanupLegacyNsisUninstall" in iss_text, "Inno Setup 脚本必须清理旧 NSIS 卸载注册表项与卸载程序"
    assert "/AUTOSTART" in iss_text and "IsAutoStartRequested" in iss_text, (
        "Inno Setup 脚本必须支持 /AUTOSTART 静默升级后自动重启"
    )
    assert "not FileExists(ExpandConstant('{autodesktop}\\EVE Industrial Assistant.lnk'))" in iss_text, (
        "Inno Setup 脚本桌面快捷方式必须保留用户图标位置，仅在缺失时创建"
    )
    assert not (REPO_ROOT / "desktop-electron" / "build" / "installer.nsh").exists(), (
        "旧 NSIS 脚本 desktop-electron/build/installer.nsh 已停用，请保持移除"
    )
    builder_yml = (REPO_ROOT / "desktop-electron" / "electron-builder.yml").read_text(encoding="utf-8")
    assert "nsis:" not in builder_yml, "desktop-electron/electron-builder.yml 禁止残留 nsis: 配置块"

    import sys

    scripts_dir = str(REPO_ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import bundle_python_sidecar as bundle_mod
    import check_architecture

    missing_layers = sorted(set(check_architecture.LAYERS) - set(bundle_mod.APP_DIRS))
    assert not missing_layers, (
        f"scripts/bundle_python_sidecar.py APP_DIRS 缺少架构分层目录: {missing_layers}，会导致打包后 ModuleNotFoundError"
    )


def test_no_native_select_in_web_src() -> None:
    """web/src/**/*.tsx 禁止直接使用原生 <select>，统一收口到 RhineSelect。"""
    import re

    offenders: list[str] = []
    web_src = REPO_ROOT / "web" / "src"
    for p in sorted(web_src.rglob("*.tsx")):
        if "__tests__" in p.parts or p.name.endswith((".test.tsx", ".spec.tsx")):
            continue
        cleaned = _strip_ts_comments(p.read_text(encoding="utf-8", errors="ignore"))
        if re.search(r"<select\b", cleaned):
            offenders.append(str(p.relative_to(REPO_ROOT)))
    assert not offenders, f"禁止在 web/src/**/*.tsx 中使用原生 <select>（请改用 RhineSelect）：{offenders}"


def test_cold_start_packaging_and_cors_invariants() -> None:
    """校验冷启动优化不变量：打包预编译字节码、CORS 仅放行本地环回与 app://eve。"""
    bundler = (REPO_ROOT / "scripts" / "bundle_python_sidecar.py").read_text(encoding="utf-8")
    assert "compileall" in bundler, "bundle_python_sidecar.py 必须使用 compileall 预编译 .pyc 字节码"
    assert "_precompile_bytecode(" in bundler, "bundle_python_sidecar.py 必须在复制源码后预编译字节码"

    app_py = (REPO_ROOT / "api" / "app.py").read_text(encoding="utf-8")
    assert 'allow_origins=["*"]' not in app_py, "api/app.py 禁止将 CORS 放宽为通配符 *"
    assert "app://eve" in app_py, "api/app.py CORS 必须显式放行 app://eve 桌面协议源"


def test_services_sqlite_connect_requires_timeout() -> None:
    """services/ 生产代码调用 sqlite3.connect 时必须显式传入 timeout 参数。"""
    offenders: list[str] = []
    for p in sorted((REPO_ROOT / "services").rglob("*.py")):
        rel_str = p.relative_to(REPO_ROOT).as_posix()
        tree = ast.parse(p.read_text(encoding="utf-8", errors="ignore"), filename=rel_str)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            is_sqlite_connect = (
                isinstance(func, ast.Attribute)
                and func.attr == "connect"
                and isinstance(func.value, ast.Name)
                and func.value.id == "sqlite3"
            )
            if not is_sqlite_connect:
                continue
            has_timeout_kw = any(kw.arg == "timeout" for kw in node.keywords)
            has_timeout_pos = len(node.args) >= 2
            if not has_timeout_kw and not has_timeout_pos:
                offenders.append(f"{rel_str}:{node.lineno}")
    assert offenders == [], "services/ 存在未显式指定 timeout 的 sqlite3.connect 调用：\n" + "\n".join(offenders)


def test_import_graph_dag_and_layer_boundaries() -> None:
    """校验 AST 导入图无新增循环依赖、domain/ 零 IO/服务依赖且 api/ 不直连 sqlite3。"""
    from scripts import check_architecture

    assert check_architecture.find_domain_layer_violations(REPO_ROOT) == []
    assert check_architecture.find_api_direct_sqlite_violations(REPO_ROOT) == []
    assert check_architecture.find_unexpected_import_cycles(REPO_ROOT) == []


def test_no_global_os_name_monkeypatch_in_tests() -> None:
    """禁止在测试中篡改全局 os.name（会导致 Linux CI 上 Path() 抛出 WindowsPath NotImplementedError）。"""
    import re

    pattern = re.compile(r'setattr\([^)]*os\s*,\s*["\']name["\']\s*,')
    offenders: list[str] = []
    for py_file in sorted((REPO_ROOT / "tests").rglob("*.py")):
        if py_file.name == "test_architecture_gates.py":
            continue
        text = py_file.read_text(encoding="utf-8", errors="replace")
        for lineno, line in enumerate(text.splitlines(), 1):
            if pattern.search(line):
                offenders.append(f"{py_file.relative_to(REPO_ROOT).as_posix()}:{lineno}: {line.strip()}")
    assert not offenders, "禁止 monkeypatch 全局 os.name，请改用模块级 _is_windows() 辅助函数：\n" + "\n".join(
        offenders
    )
