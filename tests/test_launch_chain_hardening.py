"""发布与开箱全链路加固测试：更新检测镜像回退、去重图标种子恢复与路径解析。"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient


def test_update_check_falls_back_to_mirror_manifest(monkeypatch) -> None:
    """当 GitHub Releases API 直连失败时，check_for_update 自动回退国内镜像拉取 update.json。"""
    from services.infra import update_service, user_settings

    monkeypatch.setattr(user_settings, "load_settings", lambda: {})
    monkeypatch.setattr(update_service, "_LAST_CHECK_TS", 0.0)
    monkeypatch.setattr(update_service, "_LAST_CHECK_RESULT", None)
    monkeypatch.setattr(update_service, "get_current_version", lambda: "1.0.2")
    monkeypatch.setattr(update_service, "_validate_download_url", lambda *_a, **_k: (True, ""))

    calls: list[str] = []

    def fake_fetch_json(url: str, timeout: float = 15.0):
        calls.append(url)
        if "api.github.com" in url:
            raise TimeoutError("direct github api timeout")
        return {
            "version": "1.0.3",
            "channel": "stable",
            "notes": "mirror ok",
            "release_url": "https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/tag/v1.0.3",
            "assets": [
                {
                    "name": "EVE-Industrial-Assistant-1.0.3-x64.exe",
                    "url": "https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/download/v1.0.3/EVE-Industrial-Assistant-1.0.3-x64.exe",
                    "size": 123456,
                    "sha256": "a" * 64,
                }
            ],
        }

    monkeypatch.setattr(update_service, "_fetch_json", fake_fetch_json)
    res = update_service.check_for_update(force=True)
    assert res["ok"] is True
    assert res["has_update"] is True
    assert res["latest_version"] == "1.0.3"
    assert res["source"] == "mirror_manifest"
    assert any("update.json" in u for u in calls)


def test_dedup_icons_seed_restore_and_api_serving(tmp_path: Path, monkeypatch) -> None:
    """icons-seed.zip 解压到 _by_icon_id/ 后，check_icons 与 /api/icons/{tid}.png 均能命中去重图标。"""
    from api.app import create_app
    from services.infra import icon_seed_bootstrap

    monkeypatch.setenv("EVE_ASSISTANT_APP_ROOT", str(tmp_path))
    icon_seed_bootstrap.invalidate_icon_map_cache()

    seed_dir = tmp_path / "seed"
    seed_dir.mkdir(parents=True, exist_ok=True)
    seed_zip = seed_dir / "icons-seed.zip"
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    mapping = {str(1000 + i): 500 + (i % 120) for i in range(150)}

    with zipfile.ZipFile(seed_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("type_to_icon.json", json.dumps(mapping))
        for iid in range(500, 620):
            zf.writestr(f"icons/{iid}.png", png_bytes)

    ok, msg = icon_seed_bootstrap.try_restore_icons_seed()
    assert ok is True, msg
    assert icon_seed_bootstrap.count_dedup_cached_types() == 150

    resolved = icon_seed_bootstrap.resolve_cached_icon_path(1005)
    assert resolved is not None and resolved.name == "505.png"

    app = create_app()
    client = TestClient(app)
    resp = client.get("/api/icons/1005.png")
    assert resp.status_code == 200
    assert resp.content == png_bytes

    miss = client.get("/api/icons/99999999.png")
    assert miss.status_code == 404
