"""静态 SDE 种子库极速恢复模块：优先本地内置包秒解压，缺失时走多镜像在线兜底下载。"""

from __future__ import annotations

import shutil
import sqlite3
import tempfile
import urllib.request
import zipfile
from collections.abc import Callable
from pathlib import Path

from core.logger import log
from core.paths import app_root, blueprint_db_path, reference_db_path
from core.version import __version__
from services.infra import db_backup, update_common, update_mirror_fallback, update_service, user_settings

SEED_FILENAME = "sde-seed.zip"
SEED_COVERED_STEPS: frozenset[str] = frozenset({"items", "blueprints", "sde_core", "sde_data", "implants", "rigs"})
_SEED_DOWNLOAD_TIMEOUT = 15.0
_LATEST_SEED_URL = (
    "https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest/download/sde-seed.zip"
)
_RELEASE_SEED_URL_TEMPLATE = (
    "https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/download/v{version}/{filename}"
)
_USER_AGENT = "EVE-Online-Industrial-Assistant-Seed/1.0"


def _fetch_sums_text_from_release(raw_asset_url: str, *, mirror_spec: str) -> str:
    """尝试从同 Release 目录拉取 SHA256SUMS.txt 文本；失败时返回空串。"""
    if "/" not in raw_asset_url:
        return ""
    sums_url = raw_asset_url.rsplit("/", 1)[0] + "/SHA256SUMS.txt"
    cands = update_service._resolve_candidate_urls(sums_url, filename="SHA256SUMS.txt", mirror_spec=mirror_spec)
    extra_hosts = update_common.mirror_hosts_from_spec(mirror_spec)
    for cand in cands or [sums_url]:
        ok, _ = update_service._validate_download_url(cand, mirror_prefix=mirror_spec)
        if not ok:
            continue
        try:
            req = urllib.request.Request(cand, headers={"User-Agent": _USER_AGENT})
            with update_mirror_fallback.safe_urlopen(req, timeout=6.0, extra_allowed_hosts=extra_hosts) as resp:
                content_type = str(resp.headers.get("Content-Type") or "").lower()
                if "text/html" in content_type:
                    continue
                return bytes(resp.read(256 * 1024)).decode("utf-8", errors="replace")
        except Exception as exc:
            log.debug("拉取种子校验清单 SHA256SUMS.txt 失败 (%s): %s", update_service._mirror_label(cand), exc)
    return ""


def find_local_seed_zip() -> Path | None:
    """按优先级定位本地内置或预置的 ``sde-seed.zip``。"""
    candidates = (
        Path(app_root()) / "seed" / SEED_FILENAME,
        Path(__file__).resolve().parents[2].parent / "seed" / SEED_FILENAME,
        Path(__file__).resolve().parents[2] / "desktop-electron" / "resources" / "backend" / "seed" / SEED_FILENAME,
    )
    for path in candidates:
        if path.is_file() and path.stat().st_size > 1024:
            return path
    return None


def _download_seed_zip(dest: Path, progress_cb: Callable[[int, str], None] | None = None) -> bool:
    """通过内置 6 条国内加速镜像 + GitHub 直连下载 ``sde-seed.zip``（含 latest 回退与 SHA-256 核验）。"""
    settings = user_settings.load_settings()
    mirror_spec = str(settings.get("update_mirror_prefix") or "").strip()
    ver = __version__.lstrip("vV")
    raw_urls = [
        _RELEASE_SEED_URL_TEMPLATE.format(version=ver, filename=SEED_FILENAME),
        _LATEST_SEED_URL,
    ]
    extra_hosts = update_common.mirror_hosts_from_spec(mirror_spec)
    candidates: list[tuple[str, str]] = []
    seen: set[str] = set()
    for raw_url in raw_urls:
        resolved = update_service._resolve_candidate_urls(
            raw_url,
            version=ver,
            filename=SEED_FILENAME,
            mirror_spec=mirror_spec,
        )
        for u in resolved or [raw_url]:
            if u not in seen:
                seen.add(u)
                candidates.append((u, raw_url))

    sums_cache: dict[str, str] = {}
    for idx, (cand_url, base_raw_url) in enumerate(candidates, start=1):
        label = update_service._mirror_label(cand_url)
        ok, reason = update_service._validate_download_url(cand_url, mirror_prefix=mirror_spec)
        if not ok:
            log.debug("跳过无效种子库线路 [%s]: %s", label, reason)
            continue
        try:
            if progress_cb:
                progress_cb(5, f"正在通过 {label} 下载静态种子库 ({idx}/{len(candidates)})...")
            req = urllib.request.Request(cand_url, headers={"User-Agent": _USER_AGENT})
            with update_mirror_fallback.safe_urlopen(
                req, timeout=_SEED_DOWNLOAD_TIMEOUT, extra_allowed_hosts=extra_hosts
            ) as resp:
                content_type = str(resp.headers.get("Content-Type") or "").lower()
                if "text/html" in content_type:
                    raise ValueError("代理返回 HTML 错误页")
                with dest.open("wb") as fh:
                    while chunk := resp.read(256 * 1024):
                        fh.write(chunk)
            if not zipfile.is_zipfile(dest):
                dest.unlink(missing_ok=True)
                continue
            if base_raw_url not in sums_cache:
                sums_cache[base_raw_url] = _fetch_sums_text_from_release(base_raw_url, mirror_spec=mirror_spec)
            sums_text = sums_cache[base_raw_url]
            if sums_text and not update_common.verify_bytes_sha256_from_sums(dest, SEED_FILENAME, sums_text):
                dest.unlink(missing_ok=True)
                raise ValueError("sde-seed.zip SHA-256 校验不匹配")
            log.info("静态种子库下载成功: 线路=%s", label)
            return True
        except Exception as exc:
            dest.unlink(missing_ok=True)
            log.debug("种子库线路 [%s] 下载失败: %s", label, exc)
    return False


def _verify_sqlite_table(db_path: Path, table: str, min_rows: int) -> bool:
    """校验解压后的 SQLite 文件可正常读取且关键表行数达标。"""
    if not db_path.is_file():
        return False
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(str(db_path), timeout=10)
        row = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
        if not row:
            return False
        count = int(conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
        return count >= min_rows
    except sqlite3.Error:
        return False
    finally:
        if conn is not None:
            conn.close()


def _sqlite_online_restore(src: Path, target: Path) -> None:
    """当目标库被进程持有句柄导致文件替换报 PermissionError 时，通过 SQLite 在线 backup 覆盖内容。"""
    src_conn: sqlite3.Connection | None = None
    dst_conn: sqlite3.Connection | None = None
    try:
        src_conn = sqlite3.connect(str(src), timeout=30)
        dst_conn = sqlite3.connect(str(target), timeout=30)
        src_conn.backup(dst_conn)
        dst_conn.commit()
    finally:
        if dst_conn is not None:
            dst_conn.close()
        if src_conn is not None:
            src_conn.close()


def _replace_db_atomic(src: Path, target: Path) -> None:
    """先暂存文件再以 WAL 守护原子替换目标数据库；若遇 PermissionError 则回退 SQLite 在线 backup。"""
    target.parent.mkdir(parents=True, exist_ok=True)
    staged = target.with_name(f".{target.name}.seed_tmp")
    try:
        shutil.copy2(src, staged)
        try:
            db_backup.replace_db_with_wal_guard(str(staged), str(target))
        except PermissionError:
            log.info("目标库被占用，回退 SQLite 在线 backup 恢复: %s", target)
            _sqlite_online_restore(src, target)
    finally:
        staged.unlink(missing_ok=True)


def _is_ref_db_complete(ref_path: Path) -> bool:
    """校验 reference.db 核心静态表均已就绪（含星门与星域表，防止跑商路由误判 0 跳）。"""
    return (
        _verify_sqlite_table(ref_path, "item", 50_000)
        and _verify_sqlite_table(ref_path, "solar_system", 1_000)
        and _verify_sqlite_table(ref_path, "stargate", 5_000)
        and _verify_sqlite_table(ref_path, "region", 50)
    )


def try_repair_incomplete_ref_from_local_seed() -> bool:
    """若本地已有 reference.db 但缺少星门/星域等核心表，则仅从本地内置种子包无感自愈（绝不联网）。"""
    ref_target = Path(reference_db_path())
    if not ref_target.is_file() or _is_ref_db_complete(ref_target):
        return False
    if find_local_seed_zip() is None:
        return False
    ok, _msg = try_restore_seed_dbs()
    return ok


def try_restore_seed_dbs(progress_cb: Callable[[int, str], None] | None = None) -> tuple[bool, str]:
    """尝试从本地内置包或加速镜像恢复 ``reference.db`` 与 ``blueprint.db``。

    仅覆盖静态基础库，绝不触碰 ``user.db`` 与 ``market.db``。
    返回 ``(True, 消息)`` 表示恢复成功，``(False, 原因)`` 时调用方应回退原 10 步流程。
    """
    ref_target = Path(reference_db_path())
    bp_target = Path(blueprint_db_path())

    if _is_ref_db_complete(ref_target) and _verify_sqlite_table(bp_target, "blueprint_products", 1_000):
        return False, "静态数据库已就绪"

    with tempfile.TemporaryDirectory(prefix="eve-seed-restore-") as temp_name:
        temp = Path(temp_name)
        seed_zip = find_local_seed_zip()
        if seed_zip is None:
            downloaded = temp / SEED_FILENAME
            if not _download_seed_zip(downloaded, progress_cb=progress_cb):
                return False, "未找到本地种子包且在线下载失败"
            seed_zip = downloaded

        if progress_cb:
            progress_cb(60, "正在解压静态种子库...")
        extract_dir = temp / "extracted"
        extract_dir.mkdir(parents=True, exist_ok=True)
        try:
            with zipfile.ZipFile(seed_zip, "r") as zf:
                names = set(zf.namelist())
                if "reference.db" not in names or "blueprint.db" not in names:
                    return False, "种子包缺少 reference.db 或 blueprint.db"
                zf.extract("reference.db", extract_dir)
                zf.extract("blueprint.db", extract_dir)
        except Exception as exc:
            log.warning("解压静态种子库失败: %s", exc)
            return False, f"解压种子包失败: {exc}"

        extracted_ref = extract_dir / "reference.db"
        extracted_bp = extract_dir / "blueprint.db"
        if not _verify_sqlite_table(extracted_ref, "item", 10_000):
            return False, "种子包 reference.db 校验失败"
        if not _verify_sqlite_table(extracted_bp, "blueprint_products", 1_000):
            return False, "种子包 blueprint.db 校验失败"

        try:
            from services.infra.database_manager import get_db

            with get_db().suspend_for_maintenance(timeout=10.0):
                if not _is_ref_db_complete(ref_target):
                    _replace_db_atomic(extracted_ref, ref_target)
                if not _verify_sqlite_table(bp_target, "blueprint_products", 1_000):
                    _replace_db_atomic(extracted_bp, bp_target)
        except (OSError, sqlite3.Error) as exc:
            log.warning("写入静态种子库失败: %s", exc)
            return False, f"写入种子库失败: {exc}"

    from services.market.logistics import clear_gate_cache

    clear_gate_cache()
    if progress_cb:
        progress_cb(100, "已从静态种子库极速恢复")
    log.info("已从静态种子库极速恢复 reference.db 与 blueprint.db")
    return True, "已从静态种子库极速恢复"
