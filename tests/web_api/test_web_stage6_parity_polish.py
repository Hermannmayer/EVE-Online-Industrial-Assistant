"""阶段 B 回归测试：ESI 人物技能/增效体导入接口与工业页蓝图联想接口。"""

from __future__ import annotations

from typing import Any

import pytest

from services.esi import esi_oauth_service

pytestmark = pytest.mark.web_api


def test_characters_esi_import_creates_and_merges_skills_and_implants(
    isolated_web_env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = isolated_web_env["client"]

    calls: list[tuple[str | None, bool]] = []

    def _fake_import(
        *,
        character_name: str | None = None,
        force_browser: bool = False,
        requested_scopes: list[str] | None = None,
    ) -> dict[str, Any]:
        calls.append((character_name, force_browser))
        if len(calls) == 1:
            return {
                "character_id": 90000001,
                "character_name": "EsiPilot",
                "skills": {"工业理论": 5, "科学原理": 4, "无关测试技能": 3},
                "implants": [27170, 999999999],
            }
        return {
            "character_id": 90000001,
            "character_name": "EsiPilot",
            "skills": {"工业理论": 5, "科学原理": 5},
            "implants": [999999999],
        }

    from api.routes.system import esi_auth as system_esi_auth

    monkeypatch.setattr(
        system_esi_auth,
        "load_implants",
        lambda: [{"type_id": 27170, "slot": "A", "name": "测试工业增效体"}],
    )
    monkeypatch.setattr(esi_oauth_service, "import_character_esi_payload", _fake_import)

    # 1. 新角色绑定（force_browser=True）
    resp1 = client.post("/api/system/characters/esi-import", json={"force_browser": True})
    assert resp1.status_code == 200
    body1 = resp1.json()
    assert body1["ok"] is True
    assert body1["character_name"] == "EsiPilot"
    assert body1["current"] == "EsiPilot"
    assert "EsiPilot" in body1["names"]
    assert "已添加角色「EsiPilot」" in body1["note"]
    assert "1 个不属于本应用可选的工业增效体" in body1["note"]
    created = body1["data"]["characters"]["EsiPilot"]
    assert created["skills"]["工业理论"] == 5
    assert created["skills"]["科学原理"] == 4
    assert created["implants"] == [27170, None, None]
    assert "无关测试技能" not in created["skills"]

    # 2. 已有角色静默刷新（force_browser=False）
    resp2 = client.post(
        "/api/system/characters/esi-import",
        json={"character_name": "EsiPilot", "force_browser": False},
    )
    assert resp2.status_code == 200
    body2 = resp2.json()
    assert body2["ok"] is True
    assert "已更新「EsiPilot」" in body2["note"]
    updated = body2["data"]["characters"]["EsiPilot"]
    assert updated["skills"]["科学原理"] == 5
    assert calls == [(None, True), ("EsiPilot", False)]


def test_industry_blueprint_suggest_returns_only_manufacturable_items(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    resp = client.get("/api/industry/blueprints/suggest", params={"q": "裂变"})
    assert resp.status_code == 200
    rows = resp.json()
    assert isinstance(rows, list)
    # 至少不能报错；查夹具里明确插入的 blueprint_products (787 -> 587)
    resp_id = client.get("/api/industry/blueprints/suggest", params={"q": "587"})
    assert resp_id.status_code == 200
    id_rows = resp_id.json()
    assert any(r["type_id"] == 587 and r["blueprint_type_id"] == 787 for r in id_rows)

    # 非蓝图普通物品（如矿石 34，若不在 blueprint_products）不应出现在联想结果
    resp_mat = client.get("/api/industry/blueprints/suggest", params={"q": "34"})
    assert resp_mat.status_code == 200
    assert all(r["type_id"] != 34 for r in resp_mat.json())
