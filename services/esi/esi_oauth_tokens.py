"""ESI OAuth PKCE 令牌加密存储、刷新锁、浏览器回调与授权管理服务。"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import secrets
import threading
import time
import webbrowser
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

import aiohttp

from core.logger import log

from .esi_oauth_scopes import (
    _AUTH_TIMEOUT_S,
    _DEFAULT_EXPIRES_IN,
    _TIMEOUT,
    _TOKEN_COLUMNS,
    _TOKEN_LIST_COLUMNS,
    _TOKEN_RETRIES,
    _TOKEN_RETRY_BASE_S,
    EsiAuthRevoked,
    _authorize_url,
    _extra_scopes,
    _still_valid,
    _TokenError,
    _utc_after,
)


def _get_refresh_lock(character_id: int) -> threading.Lock:
    from . import esi_oauth_service as _svc

    with _svc._REFRESH_LOCKS_GUARD:
        lock = _svc._REFRESH_LOCKS.get(character_id)
        if lock is None:
            lock = threading.Lock()
            _svc._REFRESH_LOCKS[character_id] = lock
        return lock


async def _acquire_refresh_lock(lock: threading.Lock) -> None:
    """异步获取某角色的线程刷新锁；返回时调用方持有锁，须在 finally 中释放。

    协程在等待期间被取消时，后台线程即使随后拿到锁也会立即释放，不会把锁永久泄漏在已取消的等待里。
    """
    if lock.acquire(blocking=False):
        return
    loop = asyncio.get_running_loop()
    acquired_event = asyncio.Event()
    state = {"abandoned": False, "acquired": False}
    state_guard = threading.Lock()

    def _acquire_in_thread() -> None:
        lock.acquire()
        with state_guard:
            if state["abandoned"]:
                lock.release()
                return
            state["acquired"] = True
        try:
            loop.call_soon_threadsafe(acquired_event.set)
        except RuntimeError:
            with state_guard:
                if state["acquired"]:
                    state["acquired"] = False
                    lock.release()

    threading.Thread(target=_acquire_in_thread, daemon=True, name="esi-refresh-lock").start()
    try:
        await acquired_event.wait()
    except asyncio.CancelledError:
        with state_guard:
            state["abandoned"] = True
            if state["acquired"]:
                state["acquired"] = False
                lock.release()
        raise


def _ensure_tokens_table() -> None:
    from services.infra.database_manager import DB_PATH_MAP
    from services.infra.schema_migrations import ESI_TOKENS_SQL

    from . import esi_oauth_service as _svc

    db_key = str(DB_PATH_MAP.get("user", "user"))
    if db_key in _svc._ENSURED_PATHS:
        return
    with _svc._ENSURED_GUARD:
        if db_key in _svc._ENSURED_PATHS:
            return
        with _svc.get_db().connect("user") as conn:
            for stmt in ESI_TOKENS_SQL.split(";"):
                s = stmt.strip()
                if s:
                    conn.execute(s)
        _svc._ENSURED_PATHS.add(db_key)


def _decode_token_field(value: str | None) -> str:
    from services.ai.ai_settings import decrypt_secret

    text = str(value or "")
    if not text:
        return ""
    if text.startswith(("dpapi:", "b64:", "keyring:")):
        return decrypt_secret(text)
    return text


def _decrypt_row(row: Any) -> dict[str, Any] | None:
    from . import esi_oauth_service as _svc

    if not row:
        return None
    data = dict(row)
    data["refresh_token"] = _svc._decode_token_field(data.get("refresh_token"))
    data["access_token"] = _svc._decode_token_field(data.get("access_token"))
    return data


def load_token_row(character_name: str) -> dict[str, Any] | None:
    """按角色名读取 `esi_tokens` 绑定行。"""
    from . import esi_oauth_service as _svc

    _svc._ensure_tokens_table()
    row = _svc.get_db().query_one(
        "user",
        f"SELECT {_TOKEN_COLUMNS} FROM esi_tokens WHERE character_name = ?",
        (character_name,),
    )
    return _decrypt_row(row)


def load_token_row_by_id(character_id: int) -> dict[str, Any] | None:
    """按 character_id 读取 `esi_tokens` 绑定行。"""
    from . import esi_oauth_service as _svc

    _svc._ensure_tokens_table()
    row = _svc.get_db().query_one(
        "user",
        f"SELECT {_TOKEN_COLUMNS} FROM esi_tokens WHERE character_id = ?",
        (int(character_id),),
    )
    return _decrypt_row(row)


def list_token_rows() -> list[dict[str, Any]]:
    """列出全部已绑定角色（按角色名排序）。"""
    from . import esi_oauth_service as _svc

    _svc._ensure_tokens_table()
    rows = _svc.get_db().query_all(
        "user",
        f"SELECT {_TOKEN_COLUMNS} FROM esi_tokens ORDER BY character_name",
    )
    return [d for r in rows if (d := _decrypt_row(r)) is not None]


def save_token_row(
    character_id: int,
    character_name: str,
    refresh_token: str,
    access_token: str,
    access_expires_at: str,
) -> None:
    """加密写入或更新 `esi_tokens` 绑定行。"""
    from services.ai.ai_settings import encrypt_secret

    from . import esi_oauth_service as _svc

    _svc._ensure_tokens_table()
    char_key = int(character_id)
    enc_refresh = encrypt_secret(refresh_token, account=f"esi_{char_key}_refresh")
    enc_access = encrypt_secret(access_token, account=f"esi_{char_key}_access")
    _svc.get_db().execute_write(
        "user",
        "INSERT INTO esi_tokens"
        " (character_id, character_name, refresh_token, access_token, access_expires_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, datetime('now','localtime'))"
        " ON CONFLICT(character_id) DO UPDATE SET"
        "   character_name = excluded.character_name,"
        "   refresh_token = excluded.refresh_token,"
        "   access_token = excluded.access_token,"
        "   access_expires_at = excluded.access_expires_at,"
        "   updated_at = excluded.updated_at",
        (int(character_id), character_name, enc_refresh, enc_access, access_expires_at),
    )


def delete_token_row(character_id: int) -> None:
    """删除指定 character_id 的 ESI 令牌绑定。"""
    from . import esi_oauth_service as _svc

    _svc._ensure_tokens_table()
    _svc.get_db().execute_write("user", "DELETE FROM esi_tokens WHERE character_id = ?", (int(character_id),))


def _pkce_pair() -> tuple[str, str]:
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip("=")
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return verifier, challenge


def _jwt_claims(access_token: str) -> dict[str, Any]:
    seg = access_token.split(".")[1]
    seg += "=" * (-len(seg) % 4)
    claims = json.loads(base64.urlsafe_b64decode(seg))
    return claims if isinstance(claims, dict) else {}


def _extract_granted_scopes(access_token: str) -> set[str]:
    if not access_token:
        return set()
    try:
        claims = _jwt_claims(access_token)
        raw_scp = claims.get("scp")
        if isinstance(raw_scp, str):
            return {s.strip() for s in raw_scp.split() if s.strip()}
        if isinstance(raw_scp, list):
            return {str(s).strip() for s in raw_scp if str(s).strip()}
    except Exception:
        log.debug("解析 ESI token scp 失败", exc_info=True)
    return set()


def _character_from_claims(
    claims: dict[str, Any],
    fallback_id: int | None,
    fallback_name: str | None,
) -> tuple[int, str]:
    sub = str(claims.get("sub") or "")
    char_id = int(sub.rsplit(":", 1)[-1]) if sub.startswith("CHARACTER:EVE:") else fallback_id
    char_name = str(claims.get("name") or fallback_name or "")
    if char_id is None or not char_name:
        raise RuntimeError("无法从令牌里确定角色身份，请重新授权")
    return int(char_id), char_name


class _CallbackServer(HTTPServer):
    timeout = 0.5
    allow_reuse_address = True
    pending: dict[str, str] | None = None


class _CallbackHandler(BaseHTTPRequestHandler):
    server: _CallbackServer
    timeout = 5.0

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        params = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        if parsed.path != "/callback" or not (params.get("code") or params.get("error")):
            self.send_error(404)
            return
        expected_state = getattr(self.server, "expected_state", None)
        got_state = params.get("state") or ""
        if expected_state and not secrets.compare_digest(got_state, str(expected_state)):
            self.send_error(400, "invalid state")
            return
        self.server.pending = params
        body = (
            "<!doctype html><html><head><meta charset='utf-8'><title>已收到授权回调</title></head>"
            "<body style='font-family:sans-serif;padding:2rem;line-height:1.6'>"
            "<h2 style='margin:0 0 .5rem'>已收到授权回调</h2>"
            "<p style='margin:0'>正在助手内换取令牌并同步角色技能，请返回软件查看进度；此窗口可随时关闭。</p>"
            "</body></html>"
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        return


async def _post_token(client: Any, data: dict[str, Any]) -> dict[str, Any]:
    from . import esi_oauth_service as _svc

    last_status = 0
    for attempt in range(_TOKEN_RETRIES):
        await client.limiter.acquire()
        async with client.session.post(_svc.TOKEN_URL, data=data, timeout=_TIMEOUT) as resp:
            text = await resp.text()
            try:
                payload = json.loads(text) if text.strip() else {}
            except json.JSONDecodeError:
                payload = {}
            if resp.status == 200:
                return payload if isinstance(payload, dict) else {}
            last_status = resp.status
            if resp.status < 500 or attempt + 1 >= _TOKEN_RETRIES:
                raise _TokenError(
                    str(payload.get("error") or ""),
                    str(payload.get("error_description") or ""),
                    resp.status,
                )
        await asyncio.sleep(_TOKEN_RETRY_BASE_S * (attempt + 1))
    raise _TokenError("", "", last_status)


def _persist_token_payload(
    payload: dict[str, Any],
    *,
    previous_refresh: str | None = None,
    fallback_id: int | None = None,
    fallback_name: str | None = None,
) -> tuple[str, int, str]:
    from . import esi_oauth_service as _svc

    access = str(payload.get("access_token") or "")
    if not access:
        raise RuntimeError("token 端点没有返回 access_token")
    refresh = str(payload.get("refresh_token") or previous_refresh or "")
    if not refresh:
        raise RuntimeError("token 端点没有返回 refresh_token，无法保存授权")
    expires_at = _utc_after(int(payload.get("expires_in") or _DEFAULT_EXPIRES_IN))
    char_id, char_name = _character_from_claims(_jwt_claims(access), fallback_id, fallback_name)
    _svc.save_token_row(char_id, char_name, refresh, access, expires_at)
    return access, char_id, char_name


async def _refresh_token(client: Any, row: dict[str, Any]) -> tuple[str, int, str]:
    from . import esi_oauth_service as _svc

    payload = await _svc._post_token(
        client,
        {
            "grant_type": "refresh_token",
            "refresh_token": str(row["refresh_token"]),
            "client_id": _svc.get_active_client_id(),
        },
    )
    return _persist_token_payload(
        payload,
        previous_refresh=str(row["refresh_token"]),
        fallback_id=int(row["character_id"]),
        fallback_name=str(row["character_name"]),
    )


async def _authorize_via_browser(
    client: Any,
    fallback_name: str | None = None,
    requested_scopes: Sequence[str] | None = None,
    cancel_event: threading.Event | None = None,
    on_stage: Callable[[str], None] | None = None,
) -> tuple[str, int, str]:
    from . import esi_oauth_service as _svc

    verifier, challenge = _pkce_pair()
    state = secrets.token_urlsafe(16)
    port = _svc.CALLBACK_PORT
    try:
        server = _CallbackServer(("127.0.0.1", port), _CallbackHandler)
        server.expected_state = state  # type: ignore[attr-defined]
    except OSError as exc:
        raise RuntimeError(f"回调端口 {port} 被占用，请关掉占用它的程序后重试") from exc
    try:
        extra = _extra_scopes() if requested_scopes is None else ()
        webbrowser.open(_authorize_url(challenge, state, extra, requested_scopes=requested_scopes))
        deadline = time.monotonic() + _AUTH_TIMEOUT_S
        pending_task: asyncio.Task[None] | None = None
        try:
            while server.pending is None:
                if cancel_event is not None and cancel_event.is_set():
                    raise RuntimeError("已取消授权")
                if time.monotonic() > deadline:
                    raise RuntimeError(f"授权超时（{_AUTH_TIMEOUT_S} 秒内没收到回调），请重试")
                pending_task = asyncio.create_task(asyncio.to_thread(server.handle_request))
                await asyncio.shield(pending_task)
                pending_task = None
        finally:
            if pending_task is not None and not pending_task.done():
                try:
                    await asyncio.wait_for(asyncio.shield(pending_task), timeout=5.0)
                except (TimeoutError, asyncio.CancelledError):
                    log.debug("等待回调线程收尾超时或已取消", exc_info=True)
        got = server.pending
        if got.get("error"):
            raise RuntimeError(f"授权被拒绝：{got.get('error_description') or got['error']}")
        if not secrets.compare_digest(str(got.get("state") or ""), state):
            raise RuntimeError("回调 state 不匹配，已中止（防止 CSRF）")
        code = got.get("code")
        if not code:
            raise RuntimeError("回调里没有授权码")
    finally:
        server.server_close()

    if on_stage is not None:
        on_stage("exchanging_token")
    try:
        payload = await _svc._post_token(
            client,
            {
                "grant_type": "authorization_code",
                "code": str(code),
                "client_id": _svc.get_active_client_id(),
                "code_verifier": verifier,
            },
        )
    except _TokenError as exc:
        raise RuntimeError(f"换取令牌失败：{exc}") from exc
    return _persist_token_payload(payload, fallback_name=fallback_name)


async def _obtain_token(
    client: Any,
    character_name: str | None,
    *,
    force_browser: bool = False,
    allow_browser: bool = True,
    requested_scopes: Sequence[str] | None = None,
    cancel_event: threading.Event | None = None,
    on_stage: Callable[[str], None] | None = None,
) -> tuple[str, int, str]:
    from . import esi_oauth_service as _svc

    if character_name and not force_browser:
        row = _svc.load_token_row(character_name)
        if row:
            if _still_valid(row.get("access_expires_at")) and row.get("access_token"):
                return str(row["access_token"]), int(row["character_id"]), str(row["character_name"])
            char_id = int(row["character_id"])
            lock = _svc._get_refresh_lock(char_id)
            await _svc._acquire_refresh_lock(lock)
            try:
                latest = _svc.load_token_row_by_id(char_id) or _svc.load_token_row(character_name)
                if latest:
                    if _still_valid(latest.get("access_expires_at")) and latest.get("access_token"):
                        return (
                            str(latest["access_token"]),
                            int(latest["character_id"]),
                            str(latest["character_name"]),
                        )
                    used_refresh = str(latest.get("refresh_token") or "")
                    try:
                        return await _svc._refresh_token(client, latest)
                    except _TokenError as exc:
                        if exc.status >= 500:
                            raise RuntimeError(
                                f"ESI 登录服务暂时不可用（HTTP {exc.status}），你的授权没有失效，请稍后重试"
                            ) from exc
                        if exc.code != "invalid_grant":
                            raise RuntimeError(f"刷新授权失败：{exc}") from exc
                        current = _svc.load_token_row_by_id(char_id)
                        if current is not None:
                            if _still_valid(current.get("access_expires_at")) and current.get("access_token"):
                                return (
                                    str(current["access_token"]),
                                    int(current["character_id"]),
                                    str(current["character_name"]),
                                )
                            if str(current.get("refresh_token") or "") == used_refresh:
                                log.info("ESI 授权已撤销，转入重新授权: %s", latest.get("character_name"))
                                _svc.delete_token_row(char_id)
            finally:
                lock.release()
    if not allow_browser:
        raise EsiAuthRevoked("授权已失效或未绑定，请在角色设置中重新授权")
    return await _svc._authorize_via_browser(
        client,
        fallback_name=character_name,
        requested_scopes=requested_scopes,
        cancel_event=cancel_event,
        on_stage=on_stage,
    )


async def get_valid_access_token(character_id: int) -> tuple[str, int, str]:
    """按 character_id 静默获取有效 access_token（不弹浏览器）。

    返回 `(access_token, character_id, character_name)`。
    无绑定记录、token 已撤销时抛 `EsiAuthRevoked`。
    """
    from services.esi.client import APIClient

    from . import esi_oauth_service as _svc

    row = _svc.load_token_row_by_id(int(character_id))
    if row is None:
        raise EsiAuthRevoked(f"角色 {character_id} 尚未绑定 ESI 授权")
    name = str(row.get("character_name") or "")
    async with APIClient(timeout=30) as client:
        return await _svc._obtain_token(client, name, force_browser=False, allow_browser=False)


def _detect_storage_encryption(raw_value: str | None) -> str:
    """根据密文前缀识别本地令牌加密方式。"""
    text = str(raw_value or "")
    if text.startswith("dpapi:"):
        return "Windows DPAPI"
    if text.startswith("keyring:"):
        return "系统钥匙串"
    if text.startswith("b64:"):
        return "Base64 编码"
    return "本地存储"


def _build_auth_status_row(raw_row: Any) -> dict[str, Any]:
    from . import esi_oauth_service as _svc

    raw_dict = dict(raw_row)
    raw_refresh = str(raw_dict.get("refresh_token") or "")
    raw_access = str(raw_dict.get("access_token") or "")
    encryption = _detect_storage_encryption(raw_refresh or raw_access)
    refresh_token = _svc._decode_token_field(raw_refresh)
    access_token = _svc._decode_token_field(raw_access)
    expires_at = str(raw_dict.get("access_expires_at") or "")

    granted_scopes: list[str] = []
    remaining_seconds = 0
    if access_token:
        try:
            claims = _jwt_claims(access_token)
            raw_scp = claims.get("scp")
            if isinstance(raw_scp, str):
                granted_scopes = [s.strip() for s in raw_scp.split() if s.strip()]
            elif isinstance(raw_scp, list):
                granted_scopes = [str(s).strip() for s in raw_scp if str(s).strip()]
            raw_exp = claims.get("exp")
            if isinstance(raw_exp, int | float):
                exp_dt = datetime.fromtimestamp(float(raw_exp), tz=UTC)
                expires_at = exp_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
                remaining_seconds = max(0, int((exp_dt - datetime.now(UTC)).total_seconds()))
        except Exception:
            log.debug("解析 ESI access_token claims 失败 character_id=%s", raw_dict.get("character_id"), exc_info=True)

    if remaining_seconds == 0 and expires_at:
        try:
            exp_dt = datetime.strptime(expires_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
            remaining_seconds = max(0, int((exp_dt - datetime.now(UTC)).total_seconds()))
        except ValueError:
            remaining_seconds = 0

    return {
        "character_id": int(raw_dict["character_id"]),
        "character_name": str(raw_dict.get("character_name") or ""),
        "access_valid": bool(access_token) and _still_valid(expires_at),
        "access_expires_at": expires_at or None,
        "access_remaining_seconds": remaining_seconds,
        "has_refresh_token": bool(refresh_token),
        "granted_scopes": granted_scopes,
        "updated_at": str(raw_dict.get("updated_at") or "") or None,
        "storage_encryption": encryption,
    }


def list_esi_auth_status() -> list[dict[str, Any]]:
    """查询全部已绑定 ESI 角色的授权状态、过期倒计时、已授权 scope 与加密方式。"""
    from . import esi_oauth_service as _svc

    _svc._ensure_tokens_table()
    rows = _svc.get_db().query_all(
        "user",
        f"SELECT {_TOKEN_LIST_COLUMNS} FROM esi_tokens ORDER BY character_name",
    )
    return [_build_auth_status_row(r) for r in rows]


def _load_auth_status_by_id(character_id: int) -> dict[str, Any] | None:
    from . import esi_oauth_service as _svc

    _svc._ensure_tokens_table()
    row = _svc.get_db().query_one(
        "user",
        f"SELECT {_TOKEN_LIST_COLUMNS} FROM esi_tokens WHERE character_id = ?",
        (int(character_id),),
    )
    return _build_auth_status_row(row) if row is not None else None


async def _refresh_character_token_async(character_id: int) -> dict[str, Any]:
    from services.esi.client import APIClient

    from . import esi_oauth_service as _svc

    cid = int(character_id)
    row = _svc.load_token_row_by_id(cid)
    if row is None or not row.get("refresh_token"):
        raise EsiAuthRevoked("未找到可用的 refresh_token，请重新授权")

    lock = _svc._get_refresh_lock(cid)
    await _svc._acquire_refresh_lock(lock)
    try:
        latest = _svc.load_token_row_by_id(cid)
        if latest is None or not latest.get("refresh_token"):
            raise EsiAuthRevoked("未找到可用的 refresh_token，请重新授权")
        async with APIClient(timeout=30) as client:
            try:
                await _svc._refresh_token(client, latest)
            except _TokenError as exc:
                if exc.code == "invalid_grant":
                    _svc.delete_token_row(cid)
                    raise EsiAuthRevoked("授权已失效或被撤销，请重新授权") from exc
                raise RuntimeError(f"刷新授权失败：{exc}") from exc
    finally:
        lock.release()

    status = _load_auth_status_by_id(cid)
    if status is None:
        raise RuntimeError("刷新成功但无法读取最新授权状态")
    return status


def refresh_character_token(character_id: int) -> dict[str, Any]:
    """同步入口：使用 refresh_token 强制换新 access_token 并落库，返回最新授权状态。"""
    from . import esi_oauth_service as _svc

    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_refresh_character_token_async(character_id))
    finally:
        loop.close()
        try:
            _svc.get_db().close_thread_connections()
        except Exception:
            log.debug("ESI 刷新令牌回收线程 DB 连接失败", exc_info=True)


async def _revoke_character_auth_async(character_id: int) -> dict[str, Any]:
    from . import esi_oauth_service as _svc

    cid = int(character_id)
    row = _svc.load_token_row_by_id(cid)
    char_name = str(row.get("character_name") or "") if row else ""
    refresh_token = str(row.get("refresh_token") or "") if row else ""
    remote_revoked = False

    if refresh_token:
        try:
            async with aiohttp.ClientSession(timeout=_TIMEOUT) as session:
                async with session.post(
                    _svc.REVOKE_URL,
                    data={
                        "client_id": _svc.get_active_client_id(),
                        "token_type_hint": "refresh_token",
                        "token": refresh_token,
                    },
                ) as resp:
                    remote_revoked = resp.status in (200, 204)
                    if not remote_revoked:
                        log.warning("ESI 远端撤销令牌返回 HTTP %s character_id=%s", resp.status, cid)
        except Exception as exc:
            log.warning("ESI 远端撤销令牌失败 character_id=%s: %s", cid, exc)

    _svc.delete_token_row(cid)
    message = (
        f"已撤销「{char_name or cid}」的远端授权并清除本地令牌"
        if remote_revoked
        else f"已清除「{char_name or cid}」的本地令牌（远端撤销未确认，可在 CCP 后台手动撤销）"
    )
    return {
        "ok": True,
        "remote_revoked": remote_revoked,
        "character_id": cid,
        "character_name": char_name,
        "message": message,
    }


def revoke_character_auth(character_id: int) -> dict[str, Any]:
    """同步入口：向 CCP 撤销 refresh_token 并清除本地令牌记录。"""
    from . import esi_oauth_service as _svc

    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_revoke_character_auth_async(character_id))
    finally:
        loop.close()
        try:
            _svc.get_db().close_thread_connections()
        except Exception:
            log.debug("ESI 撤销令牌回收线程 DB 连接失败", exc_info=True)


async def _authorize_character_scopes_async(
    *,
    character_name: str | None = None,
    scopes: Sequence[str] | None = None,
    force_browser: bool = True,
    cancel_event: threading.Event | None = None,
    on_stage: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    from services.esi.client import APIClient

    from . import esi_oauth_service as _svc

    async with APIClient(timeout=30) as client:
        _access, char_id, _resolved_name = await _svc._obtain_token(
            client,
            character_name,
            force_browser=force_browser,
            allow_browser=True,
            requested_scopes=scopes,
            cancel_event=cancel_event,
            on_stage=on_stage,
        )
    status = _load_auth_status_by_id(char_id)
    if status is None:
        raise RuntimeError("授权成功但无法读取最新授权状态")
    return status


def authorize_character_scopes(
    *,
    character_name: str | None = None,
    scopes: Sequence[str] | None = None,
    force_browser: bool = True,
    cancel_event: threading.Event | None = None,
    on_stage: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """同步入口：按指定 scope 发起或重新进行浏览器 PKCE 授权，返回最新授权状态。"""
    from . import esi_oauth_service as _svc

    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(
            _authorize_character_scopes_async(
                character_name=character_name,
                scopes=scopes,
                force_browser=force_browser,
                cancel_event=cancel_event,
                on_stage=on_stage,
            )
        )
    finally:
        loop.close()
        try:
            _svc.get_db().close_thread_connections()
        except Exception:
            log.debug("ESI 授权回收线程 DB 连接失败", exc_info=True)
