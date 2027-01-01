"""阶段 1：ESI 预览星系/建筑/军团名称/代表物品聚合与同步即绑定回归测试。"""

from __future__ import annotations

from typing import Any

import pytest

from api.routes.inventory import esi_sync
from services.storage import esi_hangar_sync_service, hangar_service


def test_fetch_and_group_returns_system_location_kind_top_items_and_corp_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        esi_hangar_sync_service.esi_oauth_service,
        "fetch_corp_assets",
        lambda _cid: {
            "ok": True,
            "character_id": 1001,
            "corporation_id": 98795184,
            "divisions": {"CorpSAG3": "制造材料"},
            "items": [
                {"item_id": 1, "type_id": 34, "quantity": 500, "location_id": 60003760, "location_flag": "CorpSAG3"},
                {"item_id": 2, "type_id": 35, "quantity": 1000, "location_id": 60003760, "location_flag": "CorpSAG3"},
                {
                    "item_id": 3,
                    "type_id": 34,
                    "quantity": 200,
                    "location_id": 1030000000001,
                    "location_flag": "CorpSAG4",
                },
            ],
        },
    )
    monkeypatch.setattr(
        esi_hangar_sync_service,
        "normalize_assets_with_tree",
        lambda items, **_kw: (list(items), {}, 0),
    )
    monkeypatch.setattr(esi_hangar_sync_service, "put_cached_tree", lambda *_args: None)
    monkeypatch.setattr(
        esi_hangar_sync_service,
        "_resolve_type_names",
        lambda _ids: {34: "三钛合金", 35: "类晶体胶矿"},
    )
    monkeypatch.setattr(
        esi_hangar_sync_service,
        "_resolve_station_meta",
        lambda _ids: {60003760: ("Jita IV - Moon 4", 30000142, "Jita")},
    )
    monkeypatch.setattr(
        esi_hangar_sync_service,
        "safe_resolve_structure_names",
        lambda _cid, _ids: {1030000000001: "New Caldari - Freeport"},
    )
    monkeypatch.setattr(
        esi_hangar_sync_service,
        "_resolve_systems_by_prefix",
        lambda _prefs: {"new caldari": (30000145, "New Caldari")},
    )
    monkeypatch.setattr(
        esi_hangar_sync_service.name_resolver,
        "resolve_system_display_names_batch",
        lambda _ids: {30000142: "吉他 (Jita)", 30000145: "新加达里 (New Caldari)"},
    )
    monkeypatch.setattr(
        esi_hangar_sync_service, "_resolve_corp_name", lambda cid: "星际工业联盟" if cid == 98795184 else ""
    )

    res = esi_hangar_sync_service.fetch_and_group_esi_inventory(scope="corp", kind="items", char_id=1001)
    assert res["ok"] is True
    assert res["corp_name"] == "星际工业联盟"
    assert len(res["groups"]) == 2
    by_key = {g["key"]: g for g in res["groups"]}

    jita_grp = by_key["60003760:CorpSAG3"]
    assert jita_grp["solar_system_id"] == 30000142
    assert jita_grp["solar_system_name"] == "吉他 (Jita)"
    assert jita_grp["location_kind"] == "station"
    assert jita_grp["top_items"][0] == {"type_id": 35, "name": "类晶体胶矿", "quantity": 1000}

    nc_grp = by_key["1030000000001:CorpSAG4"]
    assert nc_grp["solar_system_id"] == 30000145
    assert nc_grp["solar_system_name"] == "新加达里 (New Caldari)"
    assert nc_grp["location_kind"] == "structure"


def test_apply_esi_inventory_saves_binding_and_backfills_system(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg_path = tmp_path / "hangar_config.json"
    monkeypatch.setattr(hangar_service, "HANGAR_CONFIG_PATH", str(cfg_path))
    monkeypatch.setattr(esi_sync, "_ensure_tables", lambda: None)
    monkeypatch.setattr(esi_sync, "_refresh_asset_snapshot_safe", lambda: None)
    monkeypatch.setattr(
        esi_sync.esi_hangar_sync_service,
        "fetch_and_group_esi_inventory",
        lambda **_kw: {
            "ok": True,
            "char_id": 1001,
            "corp_id": 98795184,
            "groups": [
                {
                    "key": "60003760:CorpSAG3",
                    "solar_system_id": 30000142,
                    "location_id": 60003760,
                    "location_name": "Jita IV - Moon 4",
                    "location_flag": "CorpSAG3",
                    "division": "CorpSAG3 · 制造材料",
                    "items": [{"type_id": 34, "quantity": 100}],
                }
            ],
        },
    )
    monkeypatch.setattr(
        esi_sync,
        "_apply_groups_to_hangar",
        lambda **_kw: {"ok": True, "applied": 1, "skipped": 0, "message": "ok"},
    )
    updated_sys: list[tuple[int, int | None]] = []

    def _fake_update_sys(hid: int, sid: int | None) -> bool:
        updated_sys.append((hid, sid))
        return True

    monkeypatch.setattr(hangar_service, "get_hangar_system_id", lambda _hid: None)
    monkeypatch.setattr(hangar_service, "update_hangar_system", _fake_update_sys)

    res = esi_sync.apply_esi_inventory(
        {
            "scope": "corp",
            "kind": "items",
            "hangar_id": 7,
            "mode": "full",
            "group_keys": ["60003760:CorpSAG3"],
            "save_binding": True,
        }
    )
    assert res["ok"] is True
    assert res["bound"] is True
    assert updated_sys == [(7, 30000142)]
    saved = hangar_service.get_hangar_esi_binding(7)
    assert saved["mode"] == "corp"
    assert saved["location_id"] == 60003760
    assert saved["location_flag"] == "CorpSAG3"
