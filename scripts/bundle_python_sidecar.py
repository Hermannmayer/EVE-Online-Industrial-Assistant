"""打包 Electron 嵌入式 Python Sidecar：解释器、生产依赖、后端源码与前端产物。"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import tarfile
import tempfile
import tomllib
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = ROOT / "desktop-electron" / "resources" / "backend"
DEFAULT_RELEASE_TAG = "20261215"
RELEASE_TAG_ENV = "PYTHON_STANDALONE_TAG"
TOKEN_ENVS = ("GITHUB_TOKEN", "GH_TOKEN")
RELEASE_API = "https://api.github.com/repos/astral-sh/python-build-standalone/releases/tags/{tag}"
APP_DIRS = ("api", "bootstrap", "core", "database", "domain", "repositories", "services", "data")
SKIP_DIRS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", "backups", "logs"}
SKIP_FILES = {
    "settings.json",
    "char_config.json",
    "score_settings.json",
    "ai_chat_history.json",
    "ai_audit_undo.json",
    "sp_holdings_cost.json",
    "search_history.json",
    "trade_cart.json",
    "window_geometry.json",
    "update_progress.json",
    "sde.zip",
}
SKIP_SUFFIXES = (".pyc", ".pyo", ".pkl", ".log", ".tmp", "-wal", "-shm")


def _release_tag() -> str:
    """返回要拉取的 python-build-standalone 发行 tag：PYTHON_STANDALONE_TAG 非空时覆盖默认锁定值。"""
    return os.environ.get(RELEASE_TAG_ENV, "").strip() or DEFAULT_RELEASE_TAG


def _github_headers() -> dict[str, str]:
    """构造 GitHub API 请求头，存在 GITHUB_TOKEN/GH_TOKEN 时附加 Bearer 鉴权；token 不写入输出或异常信息。"""
    headers = {
        "User-Agent": "eve-sidecar-bundler",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    for env_name in TOKEN_ENVS:
        token = os.environ.get(env_name, "").strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"
            break
    return headers


def _python_asset(version: str, system: str, machine: str) -> tuple[str, str, str]:
    """从 Astral python-build-standalone 锁定发行（或 PYTHON_STANDALONE_TAG 指定发行）中筛选匹配平台的资产名与下载地址。

    `version` 可为完整版本（如 3.12.16）或主次版本（如 3.12）；主次版本时取该系列最高补丁版。
    """
    triple = {
        "win32": "pc-windows-msvc",
        "linux": "unknown-linux-gnu",
        "darwin": "apple-darwin",
    }.get(system)
    if triple is None:
        raise SystemExit(f"不支持的系统: {system}")
    arch = {"AMD64": "x86_64", "x86_64": "x86_64", "ARM64": "aarch64", "arm64": "aarch64"}.get(machine)
    if arch is None:
        raise SystemExit(f"不支持的架构: {machine}")
    tag = _release_tag()
    request = urllib.request.Request(RELEASE_API.format(tag=tag), headers=_github_headers())
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            release: dict[str, Any] = json.load(response)
    except urllib.error.HTTPError as error:
        raise SystemExit(f"获取 python-build-standalone 发行 {tag} 失败: HTTP {error.code} {error.reason}") from error
    needle = f"cpython-{version}"
    candidates: list[dict[str, Any]] = []
    for asset in release.get("assets", []):
        name = str(asset.get("name") or "")
        if (
            (name.startswith(f"{needle}+") or name.startswith(f"{needle}."))
            and f"-{arch}-{triple}-" in name
            and "install_only" in name
            and name.endswith(".tar.gz")
            and "freethreaded" not in name
        ):
            candidates.append(asset)
    if not candidates:
        raise SystemExit(f"未找到 python-build-standalone {tag} 发行中的 {version} / {arch}-{triple} 资产")
    chosen = max(
        candidates,
        key=lambda item: (_asset_version(str(item["name"])), "stripped" not in str(item["name"])),
    )
    digest = str(chosen.get("digest") or "")
    sha256 = digest.split(":", 1)[1].strip().lower() if digest.lower().startswith("sha256:") else ""
    if not sha256:
        raise SystemExit(f"python-build-standalone 资产缺少 SHA-256 摘要，已中止下载: {chosen.get('name')}")
    return str(chosen["name"]), str(chosen["browser_download_url"]), sha256


def _asset_version(name: str) -> tuple[int, ...]:
    """从资产文件名解析 cpython 版本号，供候选排序。"""
    match = re.match(r"cpython-(\d+(?:\.\d+)+)\+", name)
    return tuple(int(part) for part in match.group(1).split(".")) if match else ()


def _download(url: str, target: Path, expected_sha256: str = "") -> None:
    """流式下载构建资产到目标路径，并在提供 expected_sha256 时校验完整性。"""
    request = urllib.request.Request(url, headers={"User-Agent": "eve-sidecar-bundler"})
    print(f"[bundle] 下载 {url}")
    hasher = hashlib.sha256()
    with urllib.request.urlopen(request, timeout=120) as response, target.open("wb") as handle:
        while chunk := response.read(1024 * 1024):
            handle.write(chunk)
            hasher.update(chunk)
    actual = hasher.hexdigest().lower()
    if not expected_sha256:
        target.unlink(missing_ok=True)
        raise SystemExit(f"缺少期望 SHA-256 摘要，拒绝未校验的下载资产: {url}")
    if actual != expected_sha256.lower():
        target.unlink(missing_ok=True)
        raise SystemExit(f"下载资产 SHA-256 校验失败: 期望 {expected_sha256}, 实际 {actual}")


def _find_python_executable(root: Path) -> Path:
    """在解压后的 standalone 目录中定位解释器可执行文件。"""
    candidates = [
        root / "python" / "python.exe",
        root / "python" / "bin" / "python3",
        root / "python.exe",
        root / "bin" / "python3",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    found = next((path for path in root.rglob("python.exe") if path.is_file()), None) or next(
        (path for path in root.rglob("python3") if path.is_file()), None
    )
    if found is None:
        raise RuntimeError(f"找不到 python-build-standalone 解释器: {root}")
    return found


def _install_dependencies(python_exe: Path, site_packages: Path) -> None:
    """用 uv pip install 将锁定的生产依赖安装到 Sidecar 私有 site-packages。"""
    uv = shutil.which("uv")
    if not uv:
        raise RuntimeError("找不到 uv，请先安装 uv 再打包 Sidecar")
    site_packages.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "UV_LINK_MODE": "copy"}
    lock_file = ROOT / "uv.lock"
    if lock_file.is_file():
        req_file = site_packages.parent / "requirements.lock.txt"
        try:
            subprocess.run(
                [uv, "export", "--frozen", "--no-dev", "--no-emit-project", "-o", str(req_file)],
                cwd=str(ROOT),
                check=True,
                env=env,
            )
            command = [
                uv,
                "pip",
                "install",
                "--require-hashes",
                "--target",
                str(site_packages),
                "--python",
                str(python_exe),
                "-r",
                str(req_file),
            ]
            print(f"[bundle] 按 uv.lock（含哈希校验）安装锁定生产依赖到 {site_packages}")
            subprocess.run(command, check=True, env=env)
            return
        finally:
            req_file.unlink(missing_ok=True)
    with (ROOT / "pyproject.toml").open("rb") as handle:
        dependencies = list(tomllib.load(handle)["project"]["dependencies"])
    command = [uv, "pip", "install", "--target", str(site_packages), "--python", str(python_exe), *dependencies]
    print(f"[bundle] 安装 {len(dependencies)} 项生产依赖到 {site_packages}")
    subprocess.run(command, check=True, env=env)


def _ignore_for(source_root: Path, *, is_database: bool, is_data: bool) -> Any:
    """返回 copytree ignore：排除缓存、测试、运行期用户配置与数据库。"""

    def _ignore(directory: str, names: list[str]) -> set[str]:
        ignored: set[str] = set()
        for name in names:
            lower = name.lower()
            path = Path(directory) / name
            if (
                name in SKIP_DIRS
                or name.endswith(SKIP_SUFFIXES)
                or fnmatch.fnmatch(lower, "test_*.py")
                or fnmatch.fnmatch(lower, "*_test.py")
            ):
                ignored.add(name)
            elif is_database and (
                lower.startswith(("user.db", "market.db", "items.db", "reference.db", "blueprint.db"))
                or lower in {"backups", "archive", "price_history_parquet", "table-layouts.json"}
            ):
                ignored.add(name)
            elif is_data and (
                name in SKIP_FILES
                or lower.endswith((".yaml", ".yml", ".pkl", ".zip"))
                or lower.startswith("market_monitor_cache")
            ):
                ignored.add(name)
            elif source_root.name == "data" and path.is_dir() and name in {"caches", "logs", "tmp"}:
                ignored.add(name)
        return ignored

    return _ignore


def _prune_embedded_runtime(python_dir: Path, site_packages: Path, python_exe: Path | None = None) -> None:
    """裁剪嵌入式 Python 中运行时不需要的调试符号、GUI/测试标准库与预装 pip。"""
    prune_dirs = (
        python_dir / "tcl",
        python_dir / "include",
        python_dir / "libs",
        python_dir / "Scripts",
        python_dir / "Lib" / "site-packages",
        python_dir / "Lib" / "idlelib",
        python_dir / "Lib" / "tkinter",
        python_dir / "Lib" / "turtledemo",
        python_dir / "Lib" / "ensurepip",
        python_dir / "Lib" / "lib2to3",
        python_dir / "Lib" / "pydoc_data",
        python_dir / "Lib" / "test",
        python_dir / "Lib" / "unittest",
    )
    for target in prune_dirs:
        if target.is_dir():
            shutil.rmtree(target, ignore_errors=True)

    dlls_dir = python_dir / "DLLs"
    if dlls_dir.is_dir():
        for pattern in ("tcl86t.dll", "tk86t.dll", "_tkinter.pyd", "*_test*.pyd", "xxlimited*.pyd"):
            for item in dlls_dir.glob(pattern):
                if item.is_file():
                    item.unlink(missing_ok=True)

    for root in (python_dir, site_packages):
        if not root.is_dir():
            continue
        for cache_dir in list(root.rglob("__pycache__")):
            if cache_dir.is_dir():
                shutil.rmtree(cache_dir, ignore_errors=True)
        for pattern in ("*.pdb", "*.pyc", "*.pyo"):
            for item in list(root.rglob(pattern)):
                if item.is_file():
                    item.unlink(missing_ok=True)

    # 裁剪 site-packages 里的测试目录与静态类型存根，减少数千个零碎小文件以加速 NSIS 安装/卸载
    if site_packages.is_dir():
        for test_dir_name in ("tests", "test", "testing"):
            for target_dir in list(site_packages.rglob(test_dir_name)):
                if target_dir.is_dir() and target_dir.parent != site_packages:
                    shutil.rmtree(target_dir, ignore_errors=True)
        for pattern in ("*.pyi", "*.c", "*.h", "*.pxd"):
            for item in list(site_packages.rglob(pattern)):
                if item.is_file():
                    item.unlink(missing_ok=True)

    _compact_stdlib_to_zip(python_dir, python_exe)


def _precompile_bytecode(python_exe: Path, *roots: Path) -> None:
    """使用目标嵌入式 Python 预编译 .pyc 字节码，消除首次启动与只读目录重复编译开销。"""
    targets = [str(p) for p in roots if p.is_dir()]
    if not targets:
        return
    print(f"[bundle] 预编译字节码: {', '.join(Path(t).name for t in targets)}")
    subprocess.run(
        [str(python_exe), "-m", "compileall", "-q", "-j", "0", *targets],
        check=True,
    )


def _compact_stdlib_to_zip(python_dir: Path, python_exe: Path | None = None) -> None:
    """将纯 .py 标准库模块/包编译为 .pyc 后压入 python3XX.zip，兼顾零散文件合并与零冷启编译。"""
    lib_dir = python_dir / "Lib"
    if not lib_dir.is_dir():
        return
    dll_match = next(python_dir.glob("python3[0-9][0-9].dll"), None)
    if dll_match is None:
        return
    zip_path = python_dir / f"{dll_match.stem}.zip"
    skip_top = {"site-packages", "encodings", "importlib", "ctypes", "venv", "distutils", "config"}
    candidates = [
        entry
        for entry in sorted(lib_dir.iterdir())
        if entry.name not in skip_top and ((entry.is_file() and entry.suffix == ".py") or entry.is_dir())
    ]
    if zip_path.is_file() and not any(
        (e.is_file() and e.suffix == ".py")
        or (e.is_dir() and any(f.suffix == ".py" for f in e.rglob("*") if f.is_file()))
        for e in candidates
    ):
        print(f"[bundle] 保留已压缩的标准库归档 {zip_path.name}")
        return
    use_pyc = python_exe is not None and python_exe.is_file()
    if use_pyc:
        subprocess.run(
            [str(python_exe), "-m", "compileall", "-q", "-b", "-j", "0", str(lib_dir)],
            check=True,
        )
    packed_files: list[Path] = []
    packed_dirs: list[Path] = []
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for entry in candidates:
            if entry.is_file() and entry.suffix == ".py":
                pyc = entry.with_suffix(".pyc")
                if use_pyc and pyc.is_file():
                    zf.write(pyc, arcname=pyc.name)
                    packed_files.append(pyc)
                else:
                    zf.write(entry, arcname=entry.name)
                packed_files.append(entry)
            elif entry.is_dir():
                all_files = [f for f in entry.rglob("*") if f.is_file()]
                if all_files and all(f.suffix in {".py", ".pyc"} for f in all_files):
                    for f in all_files:
                        if use_pyc and f.suffix == ".py" and f.with_suffix(".pyc").is_file():
                            continue
                        zf.write(f, arcname=f.relative_to(lib_dir).as_posix())
                    packed_dirs.append(entry)
    for f in packed_files:
        f.unlink(missing_ok=True)
    for d in packed_dirs:
        shutil.rmtree(d, ignore_errors=True)
    print(
        f"[bundle] 已将 {len(packed_files)} 个顶层模块与 {len(packed_dirs)} 个纯 Python 标准库包合并进 {zip_path.name}"
    )


def _copy_sources(app_dir: Path) -> int:
    """复制后端包与前端构建产物，返回复制文件数。"""
    copied = 0
    for name in APP_DIRS:
        source = ROOT / name
        if not source.is_dir():
            if name == "database":
                continue
            raise RuntimeError(f"缺少源码目录: {source}")
        ignore = _ignore_for(source, is_database=name == "database", is_data=name == "data")
        destination = app_dir / name
        shutil.copytree(source, destination, ignore=ignore, dirs_exist_ok=True)
        copied += sum(1 for path in destination.rglob("*") if path.is_file())
    dist = ROOT / "web" / "dist"
    if not (dist / "index.html").is_file():
        raise RuntimeError("web/dist 尚未构建，请先在 web/ 执行 npm ci && npm run build")
    shutil.copytree(dist, app_dir / "web" / "dist", dirs_exist_ok=True)
    copied += sum(1 for path in (app_dir / "web" / "dist").rglob("*") if path.is_file())
    for cache in list(app_dir.rglob("__pycache__")):
        shutil.rmtree(cache, ignore_errors=True)
    return copied


def bundle(
    *,
    output: Path,
    python_version: str,
    system: str,
    machine: str,
    python_dir: Path | None = None,
    archive: Path | None = None,
    skip_deps: bool = False,
    seed_zip: Path | None = None,
) -> None:
    """构建完整 backend 目录：python/、site-packages/、app/ 与可选 seed/sde-seed.zip。"""
    output = output.resolve()
    if output == ROOT or output in ROOT.parents:
        raise SystemExit("拒绝写入仓库根目录")
    staged_seed: Path | None = None
    seed_holder: tempfile.TemporaryDirectory[str] | None = None
    if seed_zip is not None and seed_zip.is_file():
        seed_holder = tempfile.TemporaryDirectory(prefix="eve-seed-stage-")
        staged_seed = Path(seed_holder.name) / "sde-seed.zip"
        shutil.copy2(seed_zip.resolve(), staged_seed)
    try:
        if output.exists():
            shutil.rmtree(output)
        output.mkdir(parents=True)
        with tempfile.TemporaryDirectory(prefix="eve-sidecar-bundle-") as temp_name:
            temp = Path(temp_name)
            if python_dir is not None:
                source_python_dir = python_dir.resolve()
            else:
                if archive is None:
                    asset_name, url, expected_sha256 = _python_asset(python_version, system, machine)
                    archive = temp / asset_name
                    _download(url, archive, expected_sha256)
                extracted = temp / "extracted"
                extracted.mkdir()
                with tarfile.open(archive, "r:gz") as tar:
                    tar.extractall(extracted, filter="data")
                source_python_dir = _find_python_executable(extracted).parent
                if source_python_dir.name == "bin":
                    source_python_dir = source_python_dir.parent
            python_exe_in_source = source_python_dir / ("python.exe" if system == "win32" else "bin/python3")
            if not python_exe_in_source.exists():
                raise SystemExit(f"Python 目录无效（未找到 {python_exe_in_source}）: {source_python_dir}")
            shutil.copytree(source_python_dir, output / "python")
            python_exe = output / "python" / python_exe_in_source.relative_to(source_python_dir)
            if not skip_deps:
                _install_dependencies(python_exe, output / "site-packages")
            _prune_embedded_runtime(output / "python", output / "site-packages", python_exe)
            copied = _copy_sources(output / "app")
            _precompile_bytecode(python_exe, output / "site-packages", output / "app")
        if staged_seed is not None and staged_seed.is_file():
            seed_dest = output / "seed" / "sde-seed.zip"
            seed_dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(staged_seed, seed_dest)
            print(f"[bundle] 已内置静态种子库: {seed_dest} ({seed_dest.stat().st_size / 1024 / 1024:.2f} MB)")
    finally:
        if seed_holder is not None:
            seed_holder.cleanup()
    total_files = sum(1 for path in output.rglob("*") if path.is_file())
    total_bytes = sum(path.stat().st_size for path in output.rglob("*") if path.is_file())
    print(
        f"[bundle] 完成：{copied} 个应用文件，总计 {total_files} 个文件 / {total_bytes / 1024 / 1024:.1f} MB -> {output}"
    )


def main() -> int:
    """解析参数并构建 Sidecar。"""
    parser = argparse.ArgumentParser(description="打包嵌入式 Python Sidecar")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="输出 backend 目录")
    parser.add_argument(
        "--python-version",
        default="3.12",
        help="python-build-standalone 版本，可用主次版本取该系列最新补丁（默认 3.12）",
    )
    parser.add_argument(
        "--platform",
        choices=("win32", "linux", "darwin"),
        default="win32" if os.name == "nt" else ("darwin" if platform.system() == "Darwin" else "linux"),
    )
    parser.add_argument("--arch", default=platform.machine(), help="目标架构（默认本机 machine）")
    parser.add_argument(
        "--python-dir", type=Path, default=None, help="复用已解压的 python-build-standalone 目录（跳过下载）"
    )
    parser.add_argument("--archive", type=Path, default=None, help="复用已下载的 .tar.gz 资产")
    parser.add_argument("--skip-deps", action="store_true", help="仅复制解释器、源码与前端，不安装第三方依赖")
    parser.add_argument("--seed-zip", type=Path, default=None, help="可选：内置静态 SDE 种子库压缩包路径")
    args = parser.parse_args()
    bundle(
        output=args.output,
        python_version=args.python_version,
        system=args.platform,
        machine=args.arch,
        python_dir=args.python_dir,
        archive=args.archive,
        skip_deps=args.skip_deps,
        seed_zip=args.seed_zip,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
