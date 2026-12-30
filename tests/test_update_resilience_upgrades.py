"""应用更新升级体验优化回归测试：并发镜像竞速、断点续传、本地复用、低速熔断、取消、磁盘预检与旧包清理。"""

from __future__ import annotations

import hashlib
import io
import os
import threading
import time
from collections import namedtuple
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from services.infra import update_common, update_download, update_mirror_fallback, update_service


class _FakeHeaders:
    def __init__(self, mapping: dict[str, str]) -> None:
        self._mapping = {k.lower(): v for k, v in mapping.items()}

    def get(self, key: str, default: str | None = None) -> str | None:
        return self._mapping.get(key.lower(), default)


class _FakeStreamResponse:
    def __init__(
        self,
        payload: bytes,
        *,
        status: int = 200,
        content_type: str = "application/octet-stream",
        content_range: str = "",
        chunk_delay: float = 0.0,
    ) -> None:
        self._buf = io.BytesIO(payload)
        self.status = status
        self._chunk_delay = chunk_delay
        headers = {
            "Content-Type": content_type,
            "Content-Length": str(len(payload)),
        }
        if content_range:
            headers["Content-Range"] = content_range
        self.headers = _FakeHeaders(headers)

    def read(self, size: int = -1) -> bytes:
        if self._chunk_delay > 0:
            time.sleep(self._chunk_delay)
        return self._buf.read(size)

    def getcode(self) -> int:
        return self.status

    def __enter__(self) -> _FakeStreamResponse:
        return self

    def __exit__(self, *_args: object) -> None:
        return None


@pytest.fixture(autouse=True)
def _reset_update_state() -> Any:
    def _clear() -> None:
        update_common.clear_preferred_mirror()
        update_download._DL_CANCEL_EVENT.clear()
        update_download._update_dl_state(
            status="idle",
            filename="",
            url="",
            file_path="",
            downloaded_bytes=0,
            total_bytes=0,
            progress_pct=0.0,
            speed_bps=0.0,
            eta_seconds=None,
            resumed=False,
            already_downloaded=False,
            cancelled=False,
            sha256_expected="",
            sha256_actual="",
            sha256_verified=None,
            error="",
            mirror_label="",
            attempt=0,
            total_attempts=0,
            tried_mirrors=[],
            started_at="",
            finished_at="",
        )

    _clear()
    yield
    _clear()


def test_concurrent_mirror_race_picks_fastest_and_remembers_host() -> None:
    """并发镜像竞速应立刻采纳最快响应的镜像并记录 preferred mirror，避免被慢镜像阻塞。"""

    def _fake_fetch(url: str, timeout: float = 6.0) -> dict[str, Any]:
        if "hk.gh-proxy.com" in url:
            return {"version": "2.0.1", "assets": []}
        time.sleep(1.5)
        return {"version": "2.0.0", "assets": []}

    def _fake_parse(data: dict[str, Any], *, current_version: str, mirror_prefix: str) -> dict[str, Any]:
        return {
            "ok": True,
            "current_version": current_version,
            "latest_version": data["version"],
            "has_update": True,
        }

    t0 = time.monotonic()
    res = update_mirror_fallback.try_check_via_mirror_manifest(
        current_version="1.0.0",
        mirror_prefix="",
        fetch_json_fn=_fake_fetch,
        parse_manifest_fn=_fake_parse,
    )
    elapsed = time.monotonic() - t0
    assert res is not None
    assert res["latest_version"] == "2.0.1"
    assert res["source"] == "mirror_manifest"
    assert elapsed < 0.8
    assert update_common.get_preferred_mirror() == "hk.gh-proxy.com"

    candidates = update_common.resolve_candidate_urls(
        "https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/download/v2.0.1/app.exe",
        version="2.0.1",
        filename="app.exe",
        mirror_spec="",
    )
    assert "hk.gh-proxy.com" in candidates[0]


def test_local_verified_installer_reused_without_network(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """downloads/ 已存在 SHA-256 校验通过的目标安装包时，start_download 应 0 秒复用且不发起网络请求。"""
    dl_dir = tmp_path / "downloads"
    dl_dir.mkdir(parents=True)
    payload = b"MZ-verified-local-installer-bytes"
    expected_sha = hashlib.sha256(payload).hexdigest()
    filename = "EVE-Industrial-Assistant-1.9.0-x64.exe"
    target = dl_dir / filename
    target.write_bytes(payload)
    asset_url = f"https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/download/v1.9.0/{filename}"

    monkeypatch.setattr(update_service, "downloads_dir", lambda: dl_dir)
    monkeypatch.setattr(update_service.user_settings, "load_settings", lambda: {"update_mirror_prefix": ""})
    monkeypatch.setattr(
        update_service,
        "check_for_update",
        lambda **_kwargs: {
            "ok": True,
            "latest_version": "1.9.0",
            "asset": {
                "name": filename,
                "url": asset_url,
                "raw_url": asset_url,
                "size": len(payload),
                "sha256": expected_sha,
            },
            "assets": [
                {
                    "name": filename,
                    "url": asset_url,
                    "raw_url": asset_url,
                    "size": len(payload),
                    "sha256": expected_sha,
                }
            ],
        },
    )

    def _boom(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("本地已校验安装包命中时不应发起网络请求")

    monkeypatch.setattr(update_mirror_fallback, "safe_urlopen", _boom)

    started = update_service.start_download()
    assert started["ok"] is True
    assert started["status"] == "completed"
    assert started["already_downloaded"] is True
    assert started["sha256_verified"] is True
    assert started["progress"] == 100.0
    assert Path(started["path"]) == target


def test_http_range_resume_206_and_200_fallback(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """支持 HTTP 206 Range 续传并正确校验全量 SHA-256；服务端忽略 Range 返回 200 时平滑回退重下。"""
    dl_dir = tmp_path / "downloads"
    dl_dir.mkdir(parents=True)
    full_payload = b"0123456789ABCDEF" * 32
    expected_sha = hashlib.sha256(full_payload).hexdigest()
    target = dl_dir / "EVE-Industrial-Assistant-1.9.1-x64.exe"
    part = target.with_suffix(target.suffix + ".part")
    split = 100
    part.write_bytes(full_payload[:split])

    seen_ranges: list[str | None] = []
    monkeypatch.setattr(update_download, "_validate_download_url", lambda *_a, **_k: (True, ""))

    def _fake_urlopen_206(req: Any, timeout: float = 15.0) -> _FakeStreamResponse:
        seen_ranges.append(req.get_header("Range"))
        return _FakeStreamResponse(
            full_payload[split:],
            status=206,
            content_range=f"bytes {split}-{len(full_payload) - 1}/{len(full_payload)}",
        )

    monkeypatch.setattr(update_mirror_fallback, "safe_urlopen", _fake_urlopen_206)
    update_download._download_worker(
        ["https://mirror1.example/setup.exe"],
        target,
        expected_sha,
        len(full_payload),
        "",
    )
    st = update_download.get_download_status()
    assert seen_ranges == [f"bytes={split}-"]
    assert st["status"] == "completed"
    assert st["resumed"] is True
    assert st["sha256_verified"] is True
    assert target.read_bytes() == full_payload

    target.unlink()
    part.write_bytes(full_payload[:50])
    monkeypatch.setattr(
        update_mirror_fallback,
        "safe_urlopen",
        lambda req, timeout=15.0: _FakeStreamResponse(full_payload, status=200),
    )
    update_download._download_worker(
        ["https://mirror1.example/setup.exe"],
        target,
        expected_sha,
        len(full_payload),
        "",
    )
    st2 = update_download.get_download_status()
    assert st2["status"] == "completed"
    assert st2["resumed"] is False
    assert st2["sha256_verified"] is True
    assert target.read_bytes() == full_payload


def test_low_speed_stall_switches_to_next_mirror_and_resumes(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """首条线路速率低于阈值时触发熔断，保留 .part 并切换到下一线路续传完成。"""
    dl_dir = tmp_path / "downloads"
    dl_dir.mkdir(parents=True)
    payload = b"A" * 1024 + b"B" * 1024
    expected_sha = hashlib.sha256(payload).hexdigest()
    target = dl_dir / "EVE-Industrial-Assistant-1.9.2-x64.exe"

    monkeypatch.setattr(update_download, "_validate_download_url", lambda *_a, **_k: (True, ""))
    monkeypatch.setattr(update_download, "_STALL_GRACE_SECONDS", 0.0)
    monkeypatch.setattr(update_download, "_STALL_WINDOW_SECONDS", 0.01)
    monkeypatch.setattr(update_download, "_STALL_MIN_SPEED_BYTES_PER_SEC", 10_000_000.0)
    monkeypatch.setattr(update_common, "DOWNLOAD_CHUNK_SIZE", 512)

    attempts: list[tuple[str, str | None]] = []

    def _fake_urlopen(req: Any, timeout: float = 15.0) -> _FakeStreamResponse:
        range_hdr = req.get_header("Range")
        attempts.append((req.full_url, range_hdr))
        if "slow.example" in req.full_url:
            return _FakeStreamResponse(payload, status=200, chunk_delay=0.03)
        start = int(range_hdr.split("bytes=")[1].split("-")[0]) if range_hdr else 0
        return _FakeStreamResponse(
            payload[start:],
            status=206 if start > 0 else 200,
            content_range=f"bytes {start}-{len(payload) - 1}/{len(payload)}" if start > 0 else "",
        )

    monkeypatch.setattr(update_mirror_fallback, "safe_urlopen", _fake_urlopen)
    update_download._download_worker(
        ["https://slow.example/app.exe", "https://fast.example/app.exe"],
        target,
        expected_sha,
        len(payload),
        "",
    )
    st = update_download.get_download_status()
    assert st["status"] == "completed"
    assert st["sha256_verified"] is True
    assert st["resumed"] is True
    assert len(attempts) == 2
    assert attempts[1][1] is not None and attempts[1][1].startswith("bytes=")
    assert target.read_bytes() == payload


def test_cancel_download_stops_worker_and_keeps_part_file(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """取消下载应立即中止后台线程、标记状态 cancelled，并保留 .part 分片。"""
    dl_dir = tmp_path / "downloads"
    dl_dir.mkdir(parents=True)
    payload = b"X" * 4096
    expected_sha = hashlib.sha256(payload).hexdigest()
    target = dl_dir / "EVE-Industrial-Assistant-1.9.3-x64.exe"
    part = target.with_suffix(target.suffix + ".part")

    monkeypatch.setattr(update_download, "_validate_download_url", lambda *_a, **_k: (True, ""))
    monkeypatch.setattr(update_common, "DOWNLOAD_CHUNK_SIZE", 512)
    monkeypatch.setattr(
        update_mirror_fallback,
        "safe_urlopen",
        lambda req, timeout=15.0: _FakeStreamResponse(payload, status=200, chunk_delay=0.05),
    )

    update_download._update_dl_state(status="downloading", file_path=str(target))
    worker = threading.Thread(
        target=update_download._download_worker,
        args=(["https://slow.example/app.exe"], target, expected_sha, len(payload), ""),
        daemon=True,
    )
    worker.start()
    time.sleep(0.08)

    res = update_download.cancel_download()
    worker.join(timeout=2.0)

    assert res["ok"] is True
    assert res["status"] == "cancelled"
    assert res["was_running"] is True
    assert not worker.is_alive()
    assert part.is_file() and part.stat().st_size > 0
    assert not target.exists()


def test_disk_space_precheck_blocks_insufficient_storage(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """剩余磁盘空间不足时 start_download 应返回明确错误且不启动下载线程。"""
    dl_dir = tmp_path / "downloads"
    filename = "EVE-Industrial-Assistant-1.9.4-x64.exe"
    asset_url = f"https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/download/v1.9.4/{filename}"

    monkeypatch.setattr(update_service, "downloads_dir", lambda: dl_dir)
    monkeypatch.setattr(update_service.user_settings, "load_settings", lambda: {"update_mirror_prefix": ""})
    monkeypatch.setattr(
        update_service,
        "check_for_update",
        lambda **_kwargs: {
            "ok": True,
            "latest_version": "1.9.4",
            "asset": {
                "name": filename,
                "url": asset_url,
                "raw_url": asset_url,
                "size": 100 * 1024 * 1024,
                "sha256": "a" * 64,
            },
            "assets": [],
        },
    )

    Usage = namedtuple("Usage", ["total", "used", "free"])
    monkeypatch.setattr(update_common.shutil, "disk_usage", lambda _p: Usage(total=1000, used=900, free=1024 * 1024))

    res = update_service.start_download()
    assert res["ok"] is False
    assert res["status"] == "failed"
    assert "磁盘可用空间不足" in res["error"]


def test_cleanup_stale_installers_keeps_target_and_unrelated_files(tmp_path: Path) -> None:
    """旧安装包清理只应删除非当前版本的官方前缀安装包与 .part，不误删无关文件。"""
    dl_dir = tmp_path / "downloads"
    dl_dir.mkdir()
    old_exe = dl_dir / "EVE-Industrial-Assistant-1.0.1-x64.exe"
    old_part = dl_dir / "EVE-Industrial-Assistant-1.0.2-x64.exe.part"
    curr_exe = dl_dir / "EVE-Industrial-Assistant-1.0.5-x64.exe"
    unrelated = dl_dir / "my-notes.exe"
    for f in (old_exe, old_part, curr_exe, unrelated):
        f.write_bytes(b"data")

    removed = update_common.cleanup_stale_installers(dl_dir, keep_names={curr_exe.name})
    assert removed == 2
    assert not old_exe.exists()
    assert not old_part.exists()
    assert curr_exe.exists()
    assert unrelated.exists()


def test_cancel_download_api_route() -> None:
    """POST /api/system/update/download/cancel 路由应正常返回状态快照。"""
    os.environ.setdefault("EVE_TEST_LEDGER", "0")
    app = create_app()
    client = TestClient(app)
    resp = client.post("/api/system/update/download/cancel")
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert "status" in body
