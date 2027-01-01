"""ESI 授权昵称解析与既有扩展权限保护回归测试。"""

from __future__ import annotations

from typing import Any

import pytest

from api.routes.system import esi_auth


def test_resolve_esi_lookup_name_prefers_esi_name_and_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        esi_auth.char_config_resolver,
        "load_all_data",
        lambda: {
            "characters": {
                "1": {"esi_name": "Meyer Hermann", "esi_character_id": 2115252966},
                "2": {"esi_character_id": 2117046954},
            }
        },
    )
    monkeypatch.setattr(
        esi_auth.esi_oauth_service,
        "list_token_rows",
        lambda: [{"character_id": 2117046954, "character_name": "MayerHermann"}],
    )

    assert esi_auth._resolve_esi_lookup_name("1") == "Meyer Hermann"
    assert esi_auth._resolve_esi_lookup_name("2") == "MayerHermann"
    assert esi_auth._resolve_esi_lookup_name("UnknownChar") == "UnknownChar"
    assert esi_auth._resolve_esi_lookup_name(None) is None


def test_import_character_from_esi_preserves_existing_extended_scopes(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}
    extended_scopes = [
        *esi_auth.esi_oauth_service.CORE_SCOPES,
        "esi-assets.read_assets.v1",
        "esi-industry.read_character_jobs.v1",
        "esi-wallet.read_corporation_wallets.v1",
    ]
    monkeypatch.setattr(
        esi_auth.char_config_resolver,
        "load_all_data",
        lambda: {"characters": {"1": {"esi_name": "Meyer Hermann", "esi_character_id": 2115252966}}},
    )
    monkeypatch.setattr(
        esi_auth.esi_oauth_service,
        "list_esi_auth_status",
        lambda: [
            {
                "character_id": 2115252966,
                "character_name": "Meyer Hermann",
                "granted_scopes": extended_scopes,
            }
        ],
    )

    def _fake_import(**kwargs: Any) -> dict[str, Any]:
        captured.update(kwargs)
        return {"character_id": 2115252966, "character_name": "Meyer Hermann", "skills": {}, "implants": []}

    monkeypatch.setattr(esi_auth.esi_oauth_service, "import_character_esi_payload", _fake_import)
    monkeypatch.setattr(
        esi_auth, "_persist_esi_character", lambda payload, target_name: {"ok": True, "target": target_name}
    )

    res = esi_auth.import_character_from_esi({"character_name": "1", "force_browser": True})
    assert res == {"ok": True, "target": "1"}
    assert captured["character_name"] == "Meyer Hermann"
    assert set(extended_scopes).issubset(set(captured["requested_scopes"]))
