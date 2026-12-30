"""keyring 密钥按 account 隔离的回归测试：AI Key 与多角色 ESI Token 互不覆盖且往返正确。"""

from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

from services.ai import ai_settings
from services.esi import esi_oauth_service

pytestmark = pytest.mark.fast


class _FakeKeyring:
    """内存版 keyring，按 (service, account) 存密码。"""

    def __init__(self) -> None:
        self.store: dict[tuple[str, str], str] = {}

    def set_password(self, service: str, account: str, password: str) -> None:
        self.store[(service, account)] = password

    def get_password(self, service: str, account: str) -> str | None:
        return self.store.get((service, account))


class _FakeDB:
    """只记录 save_token_row 写入参数的假库。"""

    def __init__(self) -> None:
        self.rows: dict[int, tuple] = {}

    def execute_write(self, alias: str, sql: str, params: tuple) -> None:
        self.rows[int(params[0])] = params


@pytest.fixture
def fake_keyring(monkeypatch):
    fake = _FakeKeyring()
    monkeypatch.setitem(
        sys.modules,
        "keyring",
        SimpleNamespace(set_password=fake.set_password, get_password=fake.get_password),
    )
    monkeypatch.setattr(ai_settings, "_protect", lambda raw: None)
    return fake


@pytest.fixture
def fake_db(monkeypatch):
    from services.esi import esi_oauth_tokens

    db = _FakeDB()
    monkeypatch.setattr(esi_oauth_service, "_ensure_tokens_table", lambda: None)
    monkeypatch.setattr(esi_oauth_tokens, "_ensure_tokens_table", lambda: None)
    monkeypatch.setattr(esi_oauth_service, "get_db", lambda: db)
    monkeypatch.setattr(esi_oauth_tokens, "get_db", lambda: db)
    return db


def test_ai_key_and_multiple_esi_tokens_do_not_overwrite(fake_keyring, fake_db) -> None:
    ai_enc = ai_settings.encrypt_secret("sk-ai-secret")
    assert ai_enc == "keyring:ai_api_key"

    esi_oauth_service.save_token_row(1001, "Alpha", "refresh-alpha", "access-alpha", "2030-01-01T00:00:00Z")
    esi_oauth_service.save_token_row(1002, "Beta", "refresh-beta", "access-beta", "2030-01-01T00:00:00Z")

    alpha = fake_db.rows[1001]
    beta = fake_db.rows[1002]
    assert alpha[2] == "keyring:esi_1001_refresh"
    assert alpha[3] == "keyring:esi_1001_access"
    assert beta[2] == "keyring:esi_1002_refresh"
    assert beta[3] == "keyring:esi_1002_access"
    assert len({ai_enc, alpha[2], alpha[3], beta[2], beta[3]}) == 5

    assert ai_settings.decrypt_secret(ai_enc) == "sk-ai-secret"
    assert esi_oauth_service._decode_token_field(alpha[2]) == "refresh-alpha"
    assert esi_oauth_service._decode_token_field(alpha[3]) == "access-alpha"
    assert esi_oauth_service._decode_token_field(beta[2]) == "refresh-beta"
    assert esi_oauth_service._decode_token_field(beta[3]) == "access-beta"


def test_b64_fallback_and_legacy_keyring_account_still_work(fake_keyring, monkeypatch) -> None:
    fake_keyring.set_password(ai_settings._KEYRING_SERVICE, "ai_api_key", "legacy-ai-key")
    assert ai_settings.decrypt_secret("keyring:ai_api_key") == "legacy-ai-key"
    assert ai_settings.decrypt_secret("keyring:") == ""

    def _broken_set(service: str, account: str, password: str) -> None:
        raise RuntimeError("keyring unavailable")

    monkeypatch.setitem(
        sys.modules,
        "keyring",
        SimpleNamespace(set_password=_broken_set, get_password=fake_keyring.get_password),
    )
    enc = ai_settings.encrypt_secret("plain-secret", account="esi_1001_access")
    assert enc.startswith("b64:")
    assert ai_settings.decrypt_secret(enc) == "plain-secret"
    assert esi_oauth_service._decode_token_field(enc) == "plain-secret"
