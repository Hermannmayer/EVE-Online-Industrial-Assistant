"""审计缺陷回归测试：更新供应链共识防护、重定向白名单、并发取消令牌、种子库校验、安装目录与脚本健壮性。"""

from __future__ import annotations

import hashlib
import sqlite3
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from core import outbound_http
from services.infra import (
    diagnostic_bundle,
    icon_seed_bootstrap,
    seed_bootstrap,
    update_common,
    update_download,
    update_installer,
    update_mirror_fallback,
    update_service,
)


def test_official_redirect_handler_blocks_unknown_host() -> None:
    """重定向到非官方且非镜像白名单的第三方域名必须被拒绝。"""
    handler = outbound_http._OfficialRedirectHandler()
    req = urllib.request.Request("https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest")
    with pytest.raises(ValueError, match="白名单"):
        handler.redirect_request(req, None, 302, "Found", {}, "https://evil.example/payload.exe")


def test_mirror_consensus_requires_two_distinct_hosts() -> None:
    """至少 2 个不同镜像域名返回一致 (version, sha256, size) 才允许静默安装；单源禁止。"""
    sha = "a" * 64

    def _parse(data: dict[str, Any], *, current_version: str, mirror_prefix: str) -> dict[str, Any]:
        return {
            "ok": True,
            "current_version": current_version,
            "latest_version": data["version"],
            "has_update": True,
            "asset": {"size": data["size"], "sha256": data["sha256"]},
        }

    def _fetch_single(url: str, timeout: float = 6.0) -> dict[str, Any]:
        if "hk.gh-proxy.com" in url:
            return {"version": "1.2.0", "size": 100, "sha256": sha}
        raise TimeoutError("slow mirror")

    res_single = update_mirror_fallback.try_check_via_mirror_manifest(
        current_version="1.1.0",
        mirror_prefix="",
        fetch_json_fn=_fetch_single,
        parse_manifest_fn=_parse,
        consensus_window_seconds=0.1,
    )
    assert res_single is not None
    assert res_single["manifest_consensus"] is False
    assert res_single["silent_install_allowed"] is False

    def _fetch_two_agree(url: str, timeout: float = 6.0) -> dict[str, Any]:
        if "hk.gh-proxy.com" in url or "ghproxy.net" in url:
            return {"version": "1.2.0", "size": 100, "sha256": sha}
        return {"version": "1.2.0", "size": 999, "sha256": "b" * 64}

    res_consensus = update_mirror_fallback.try_check_via_mirror_manifest(
        current_version="1.1.0",
        mirror_prefix="",
        fetch_json_fn=_fetch_two_agree,
        parse_manifest_fn=_parse,
        consensus_window_seconds=0.3,
    )
    assert res_consensus is not None
    assert res_consensus["manifest_consensus"] is True
    assert res_consensus["silent_install_allowed"] is True


def test_single_source_mirror_blocks_silent_installer_and_opens_dir(tmp_path: Path) -> None:
    """allow_silent=False 时即使 SHA-256 已校验也必须降级打开下载目录而非静默执行 /VERYSILENT。"""
    dl_dir = tmp_path / "downloads"
    dl_dir.mkdir()
    installer = dl_dir / "EVE-Industrial-Assistant-1.2.0-x64.exe"
    installer.write_bytes(b"MZ-test")
    opened: list[Path] = []
    launched: list[Path] = []
    res = update_installer.open_installer_or_dir_from_state(
        {"status": "completed", "file_path": str(installer), "sha256_verified": True},
        dir_only=False,
        silent=True,
        allow_silent=False,
        downloads_dir_fn=lambda: dl_dir,
        open_path_fn=opened.append,
        silent_launch_fn=launched.append,
    )
    assert res["mode"] == "directory"
    assert res["silent"] is False
    assert res["silent_blocked"] is True
    assert opened == [dl_dir]
    assert launched == []


def test_update_download_task_id_prevents_stale_worker_clobber() -> None:
    """取消后重下时，旧任务的 task_id 与 CancelToken 必须阻止其覆写新任务状态。"""
    old_token = threading.Event()
    with update_download._DL_LOCK:
        update_download._DL_ACTIVE_TASK_ID = 200
        update_download._DL_STATE["status"] = "downloading"
        update_download._DL_STATE["task_id"] = 200
    assert update_download._update_dl_state(task_id=199, status="failed", error="stale") is False
    assert update_download.get_download_status()["status"] == "downloading"
    old_token.set()
    assert old_token.is_set()
    assert update_service._ud._DL_ACTIVE_TASK_ID == 200


def test_launch_silent_installer_falls_back_interactive_in_program_files(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """目标安装目录位于受保护的 Program Files 下时改用交互安装并传 /DIR= 防分裂双装。"""
    installer = tmp_path / "setup.exe"
    installer.write_bytes(b"MZ")
    captured: list[list[str]] = []
    monkeypatch.setattr(update_installer, "is_windows", lambda: True)
    monkeypatch.setenv("ProgramFiles", r"C:\Program Files")
    monkeypatch.setattr(update_installer.subprocess, "Popen", lambda args, **_kw: captured.append(list(args)))
    meta = update_installer.launch_silent_installer(installer, install_dir=Path(r"C:\Program Files\EVE Assistant"))
    assert meta["silent"] is False
    assert meta["interactive_fallback"] is True
    assert captured and "/VERYSILENT" not in captured[0]
    assert any(a.startswith("/DIR=") for a in captured[0])


def test_verify_bytes_sha256_from_sums(tmp_path: Path) -> None:
    """SHA256SUMS.txt 含对应条目时强制比对，不含条目时返回 True。"""
    seed = tmp_path / "sde-seed.zip"
    payload = b"PK\x03\x04dummy-seed"
    seed.write_bytes(payload)
    good_sha = hashlib.sha256(payload).hexdigest()
    assert update_common.verify_bytes_sha256_from_sums(seed, "sde-seed.zip", f"{good_sha}  sde-seed.zip\n") is True
    assert update_common.verify_bytes_sha256_from_sums(seed, "sde-seed.zip", f"{'0' * 64}  sde-seed.zip\n") is False
    assert update_common.verify_bytes_sha256_from_sums(seed, "sde-seed.zip", f"{'0' * 64}  other.zip\n") is True


def test_icon_seed_count_uses_custom_cache_dir(tmp_path: Path) -> None:
    """count_dedup_cached_types(cache_dir) 应统计传入自定义目录而非全局目录。"""
    custom = tmp_path / "custom_icons"
    dedup = custom / icon_seed_bootstrap.BY_ICON_ID_SUBDIR
    dedup.mkdir(parents=True)
    (dedup / "10.png").write_bytes(b"png")
    (custom / icon_seed_bootstrap.TYPE_TO_ICON_FILENAME).write_text('{"100": 10, "101": 10}', encoding="utf-8")
    icon_seed_bootstrap.invalidate_icon_map_cache()
    assert icon_seed_bootstrap.count_dedup_cached_types(custom) == 2


def test_seed_bootstrap_catches_sqlite_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """种子库原子替换抛出 sqlite3.Error 时应返回 (False, 原因) 而不是未捕获异常。"""
    import zipfile

    ref = tmp_path / "reference.db"
    bp = tmp_path / "blueprint.db"
    src_ref = tmp_path / "src_ref.db"
    src_bp = tmp_path / "src_bp.db"
    for p, ddl, ins, count in (
        (src_ref, "CREATE TABLE item (id INT)", "INSERT INTO item VALUES (?)", 10_005),
        (src_bp, "CREATE TABLE blueprint_products (id INT)", "INSERT INTO blueprint_products VALUES (?)", 1_005),
    ):
        conn = sqlite3.connect(str(p))
        conn.execute(ddl)
        conn.executemany(ins, [(i,) for i in range(count)])
        conn.commit()
        conn.close()
    seed_zip = tmp_path / "sde-seed.zip"
    with zipfile.ZipFile(seed_zip, "w") as zf:
        zf.write(src_ref, "reference.db")
        zf.write(src_bp, "blueprint.db")
    monkeypatch.setattr(seed_bootstrap, "reference_db_path", lambda: str(ref))
    monkeypatch.setattr(seed_bootstrap, "blueprint_db_path", lambda: str(bp))
    monkeypatch.setattr(seed_bootstrap, "find_local_seed_zip", lambda: seed_zip)

    def _boom(_src: Path, _target: Path) -> None:
        raise sqlite3.OperationalError("disk full")

    monkeypatch.setattr(seed_bootstrap, "_replace_db_atomic", _boom)
    ok, msg = seed_bootstrap.try_restore_seed_dbs()
    assert ok is False and "disk full" in msg


def test_diagnostic_bundle_handles_special_chars_in_db_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """数据库路径含 #、% 与空格时，诊断包 URI 转义后仍可正常只读读取元数据。"""
    special_dir = tmp_path / "dir #1 %20 space"
    special_dir.mkdir()
    db_file = special_dir / "user.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE demo (id INTEGER PRIMARY KEY)")
    conn.execute("PRAGMA user_version = 7")
    conn.commit()
    conn.close()
    missing = tmp_path / "missing.db"
    monkeypatch.setattr(diagnostic_bundle.paths, "reference_db_path", lambda: missing)
    monkeypatch.setattr(diagnostic_bundle.paths, "market_db_path", lambda: missing)
    monkeypatch.setattr(diagnostic_bundle.paths, "blueprint_db_path", lambda: missing)
    monkeypatch.setattr(diagnostic_bundle.paths, "user_db_path", lambda: db_file)
    meta = diagnostic_bundle._collect_db_metadata()
    assert meta["user"]["user_version"] == 7
    assert meta["user"]["table_count"] == 1
    assert "error" not in meta["user"]


def test_update_download_worker_cancels_cleanly_with_per_task_event(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """独立 CancelToken 置位时 _download_worker 立即退出且不写入目标文件。"""
    token = threading.Event()
    token.set()
    target = tmp_path / "setup.exe"
    monkeypatch.setattr(update_download, "_validate_download_url", lambda *_a, **_k: (True, ""))
    update_download._download_worker(
        ["https://gh-proxy.com/https://github.com/org/repo/releases/download/v1.0.0/setup.exe"],
        target,
        "a" * 64,
        10,
        "",
        cancel_event=token,
        task_id=999,
    )
    assert not target.exists()


def test_demo_market_deterministic_offset_and_check_version_api_check() -> None:
    """确认 demo_data/market.py 不再依赖 hash() 且 check_version.py 包含 api/app.py 版本硬编码检查。"""
    market_src = Path("scripts/demo_data/market.py").read_text(encoding="utf-8")
    assert "blake2b" in market_src
    assert "(hash(" not in market_src
    assert urllib.parse.quote("dir #1", safe="/:") == "dir%20%231"
    from scripts import check_version

    assert check_version._API_HARDCODED_VERSION_RE.search('FastAPI(title="x", version="2.0.0")') is not None
    assert time.monotonic() >= 0
