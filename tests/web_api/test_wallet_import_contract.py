"""钱包买入导入前后端契约回归：真实路由与 unmatched 列表/计数一致。"""

from __future__ import annotations

from typing import Any


def test_wallet_preview_apply_contract(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    hangar_resp = client.get("/api/inventory/hangars")
    assert hangar_resp.status_code == 200, hangar_resp.text
    hangar_id = int(hangar_resp.json()["items"][0]["id"])
    wallet_text = (
        "2026.12.24 10:00\t1\tUnknown Item\t10 ISK\t-10 ISK\tSeller\tJita\tBuyer\tWallet\n"
        "2026.12.24 10:01\t2\tTritanium\t4.5 ISK\t-9 ISK\tSeller\tJita\tBuyer\tWallet"
    )

    preview = client.post(
        "/api/inventory/import/wallet-preview",
        json={"hangar_id": hangar_id, "text": wallet_text},
    )
    assert preview.status_code == 200, preview.text
    payload = preview.json()
    assert payload["unmatched"] == ["Unknown Item"]
    assert payload["unmatched_count"] == 1
    assert [item["type_id"] for item in payload["items"] if item["checked"]] == [34]

    applied = client.post(
        "/api/inventory/import/wallet-apply",
        json={"hangar_id": hangar_id, "items": payload["items"]},
    )
    assert applied.status_code == 200, applied.text
    result = applied.json()
    assert result["ok"] is True
    assert result["added"] == 1
