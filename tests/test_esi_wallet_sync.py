"""ESI 钱包同步回归测试：个人/军团钱包分离容错、NPC 军团跳过、设置读取与余额分项落库。"""

from __future__ import annotations

import asyncio

from services.esi import esi_oauth_actions as actions
from services.esi.esi_oauth_scopes import EsiScopeMissing
from services.infra import user_settings
from services.storage import asset_snapshot_service as snap_svc


class _DummyClient:
    def __init__(self, timeout: int = 30) -> None:
        self.timeout = timeout

    async def __aenter__(self) -> _DummyClient:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None


def _patch_sync_env(monkeypatch, rows: list[dict], responses: dict[str, object]) -> list[str]:
    """注入模拟角色令牌与 ESI 响应，并记录实际请求的 URL。"""
    requested: list[str] = []

    monkeypatch.setattr("services.esi.client.APIClient", _DummyClient)
    monkeypatch.setattr(actions._tk, "list_token_rows", lambda: list(rows))

    async def _fake_obtain(_client, name: str, **_kwargs):
        for r in rows:
            if r["character_name"] == name:
                return f"tok-{r['character_id']}", r["character_id"], name
        raise RuntimeError(f"unknown char: {name}")

    async def _fake_get_json(_client, url: str, _token: str, **_kwargs):
        requested.append(url)
        val = responses.get(url)
        if callable(val):
            return val()
        if isinstance(val, Exception):
            raise val
        return val

    monkeypatch.setattr(actions._tk, "_obtain_token", _fake_obtain)
    monkeypatch.setattr(actions, "_get_json", _fake_get_json)
    return requested


def test_personal_wallet_persists_when_corp_wallet_403(monkeypatch):
    """个人钱包成功但军团钱包 403 时，个人余额应正常落库且保留军团告警。"""
    base = actions._sc.ESI_BASE
    rows = [{"character_id": 1001, "character_name": "Alpha"}]
    responses = {
        f"{base}/characters/1001/wallet/": 1_234_567.89,
        f"{base}/characters/1001/orders/": [],
        f"{base}/characters/1001/": {"corporation_id": 98_000_001},
        f"{base}/corporations/98000001/wallets/": EsiScopeMissing("missing"),
    }
    _patch_sync_env(monkeypatch, rows, responses)

    saved_orders = []
    monkeypatch.setattr("services.infra.query_dashboard_service.snapshot_orders", lambda: [])
    monkeypatch.setattr(
        "services.infra.query_dashboard_service.replace_order_groups",
        lambda _groups, recs: saved_orders.extend(recs),
    )
    monkeypatch.setattr(
        "services.storage.order_inventory_bridge.reconcile_orders_with_trade_hangar",
        lambda *_a, **_kw: {"events": []},
    )
    snapshots = []
    monkeypatch.setattr(
        snap_svc,
        "record_snapshot",
        lambda wallet=None: snapshots.append(wallet) or {"wallet": wallet},
    )

    res = actions.sync_all_characters_wallet_and_orders(include_corp=True)

    assert res["ok"] is True
    assert res["personal_wallet_total"] == 1_234_567.89
    assert res["corp_total"] == 0.0
    assert res["wallet_total"] == 1_234_567.89
    assert len(res["errors"]) == 1
    assert "军团钱包" in res["errors"][0]
    assert snap_svc.get_wallet_balance() == 1_234_567.89
    assert snap_svc.get_wallet_breakdown() == {"personal": 1_234_567.89, "corp": 0.0}
    assert snapshots == [1_234_567.89]


def test_npc_corp_skipped_and_player_corp_summed(monkeypatch):
    """混合 NPC 军团与玩家军团角色时，跳过 NPC 军团请求且不记错误，正确合计个人与玩家军团余额。"""
    base = actions._sc.ESI_BASE
    rows = [
        {"character_id": 1001, "character_name": "NpcChar"},
        {"character_id": 1002, "character_name": "PlayerChar"},
    ]
    responses = {
        f"{base}/characters/1001/wallet/": 500.0,
        f"{base}/characters/1001/orders/": [],
        f"{base}/characters/1001/": {"corporation_id": 1_000_044},
        f"{base}/characters/1002/wallet/": 700.0,
        f"{base}/characters/1002/orders/": [],
        f"{base}/characters/1002/": {"corporation_id": 98_111_222},
        f"{base}/corporations/98111222/wallets/": [{"balance": 1000.0}, {"balance": 250.5}],
    }
    requested = _patch_sync_env(monkeypatch, rows, responses)

    payload = asyncio.run(actions._sync_wallets_and_orders_async(include_corp=True))

    assert not any("1000044/wallets" in u for u in requested)
    assert payload["personal_wallet_total"] == 1200.0
    assert payload["corp_total"] == 1250.5
    assert payload["wallet_total"] == 2450.5
    assert payload["errors"] == []


def test_same_corp_second_char_succeeds_clears_error(monkeypatch):
    """同军团两角色：前一个无会计权限报错，后一个成功读取时清除错误并正确合计。"""
    base = actions._sc.ESI_BASE
    rows = [
        {"character_id": 2001, "character_name": "NoRole"},
        {"character_id": 2002, "character_name": "Accountant"},
    ]
    calls = {"corp": 0}

    def _corp_wallet():
        calls["corp"] += 1
        if calls["corp"] == 1:
            raise EsiScopeMissing("no role")
        return [{"balance": 888.0}]

    responses = {
        f"{base}/characters/2001/wallet/": 100.0,
        f"{base}/characters/2001/orders/": [],
        f"{base}/characters/2001/": {"corporation_id": 98_333_444},
        f"{base}/characters/2002/wallet/": 200.0,
        f"{base}/characters/2002/orders/": [],
        f"{base}/characters/2002/": {"corporation_id": 98_333_444},
        f"{base}/corporations/98333444/wallets/": _corp_wallet,
    }
    _patch_sync_env(monkeypatch, rows, responses)

    payload = asyncio.run(actions._sync_wallets_and_orders_async(include_corp=True))

    assert calls["corp"] == 2
    assert payload["personal_wallet_total"] == 300.0
    assert payload["corp_total"] == 888.0
    assert payload["wallet_total"] == 1188.0
    assert payload["errors"] == []


def test_include_corp_none_follows_user_setting(monkeypatch):
    """include_corp=None 时遵循 user_settings.get_include_corp_wallet()。"""
    seen_flags: list[bool] = []

    async def _fake_async(include_corp: bool, _progress_cb=None, _should_stop=None):
        seen_flags.append(include_corp)
        return {
            "orders": [],
            "groups": set(),
            "wallet_total": 100.0,
            "personal_wallet_total": 100.0,
            "corp_total": 0.0,
            "include_corp": include_corp,
            "chars": 1,
            "errors": [],
        }

    monkeypatch.setattr(actions, "_sync_wallets_and_orders_async", _fake_async)
    monkeypatch.setattr(snap_svc, "record_snapshot", lambda wallet=None: {"wallet": wallet})

    user_settings.set_include_corp_wallet(False)
    res_off = actions.sync_all_characters_wallet_and_orders(include_corp=None)
    assert res_off["include_corp"] is False
    assert seen_flags[-1] is False

    user_settings.set_include_corp_wallet(True)
    res_on = actions.sync_all_characters_wallet_and_orders(include_corp=None)
    assert res_on["include_corp"] is True
    assert seen_flags[-1] is True


def test_include_corp_assets_reads_esi_setting():
    """asset_snapshot_service._include_corp_assets 必须读取 esi_include_corp_wallet 键。"""
    user_settings.set_include_corp_wallet(False)
    assert snap_svc._include_corp_assets() is False

    user_settings.set_include_corp_wallet(True)
    assert snap_svc._include_corp_assets() is True
