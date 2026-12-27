"""纯 Python ESI OAuth PKCE 与角色技能/增效体导入服务。

协议参数、scope 与 `esi_tokens` 加密存储供 FastAPI 路由直接调用，与桌面端调用方保持 1:1 一致。
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import secrets
import threading
import time
import webbrowser
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

import aiohttp

from core.char_settings_common import apply_skill_queue_finished
from core.logger import log
from services.infra.database_manager import get_db

CLIENT_ID = "248d379a8723486bbc2a7d6d0c1718a1"
CALLBACK_PORT = 8721
CALLBACK_URL = f"http://localhost:{CALLBACK_PORT}/callback"
AUTHORIZE_URL = "https://login.eveonline.com/v2/oauth/authorize"
TOKEN_URL = "https://login.eveonline.com/v2/oauth/token"
ESI_BASE = "https://esi.evetech.net/latest"

SCOPES = (
    "esi-skills.read_skills.v1",
    "esi-skills.read_skillqueue.v1",
    "esi-clones.read_implants.v1",
    "esi-wallet.read_character_wallet.v1",
    "esi-markets.read_character_orders.v1",
    "esi-characters.read_standings.v1",
    "esi-universe.read_structures.v1",
    "esi-contracts.read_character_contracts.v1",
)
CORP_WALLET_SCOPE = "esi-wallet.read_corporation_wallets.v1"

_EXPIRY_MARGIN_S = 60
_DEFAULT_EXPIRES_IN = 1200
_AUTH_TIMEOUT_S = 600
_TIMEOUT = aiohttp.ClientTimeout(total=30)
_TOKEN_RETRIES = 3
_TOKEN_RETRY_BASE_S = 1.0
_TOKEN_COLUMNS = "character_id, character_name, refresh_token, access_token, access_expires_at"

_ENSURED_GUARD = threading.Lock()
_ENSURED_PATHS: set[str] = set()
_REFRESH_LOCKS_GUARD = threading.Lock()
_REFRESH_LOCKS: dict[int, threading.Lock] = {}


class _TokenError(RuntimeError):
    """token 端点返回非 200 时抛出，区分 4xx invalid_grant 与 5xx 瞬时故障。"""

    def __init__(self, code: str, desc: str, status: int) -> None:
        super().__init__(desc or code or f"token 端点返回 {status}")
        self.code = code
        self.status = status


class EsiAuthRevoked(RuntimeError):
    """401：令牌失效或授权已被撤销，需要重新授权。"""


class EsiScopeMissing(RuntimeError):
    """403：令牌有效但缺少所需 scope。"""


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _utc_after(seconds: int) -> str:
    return (datetime.now(UTC) + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _still_valid(expires_at: str | None) -> bool:
    if not expires_at:
        return False
    deadline = datetime.now(UTC) + timedelta(seconds=_EXPIRY_MARGIN_S)
    return expires_at > deadline.strftime("%Y-%m-%dT%H:%M:%SZ")


def _get_refresh_lock(character_id: int) -> threading.Lock:
    with _REFRESH_LOCKS_GUARD:
        lock = _REFRESH_LOCKS.get(character_id)
        if lock is None:
            lock = threading.Lock()
            _REFRESH_LOCKS[character_id] = lock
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

    db_key = str(DB_PATH_MAP.get("user", "user"))
    if db_key in _ENSURED_PATHS:
        return
    with _ENSURED_GUARD:
        if db_key in _ENSURED_PATHS:
            return
        with get_db().connect("user") as conn:
            for stmt in ESI_TOKENS_SQL.split(";"):
                s = stmt.strip()
                if s:
                    conn.execute(s)
        _ENSURED_PATHS.add(db_key)


def _decode_token_field(value: str | None) -> str:
    from services.ai.ai_settings import decrypt_secret

    text = str(value or "")
    if not text:
        return ""
    if text.startswith(("dpapi:", "b64:", "keyring:")):
        return decrypt_secret(text)
    return text


def _decrypt_row(row: Any) -> dict[str, Any] | None:
    if not row:
        return None
    data = dict(row)
    data["refresh_token"] = _decode_token_field(data.get("refresh_token"))
    data["access_token"] = _decode_token_field(data.get("access_token"))
    return data


def load_token_row(character_name: str) -> dict[str, Any] | None:
    """按角色名读取 `esi_tokens` 绑定行。"""
    _ensure_tokens_table()
    row = get_db().query_one(
        "user",
        f"SELECT {_TOKEN_COLUMNS} FROM esi_tokens WHERE character_name = ?",
        (character_name,),
    )
    return _decrypt_row(row)


def load_token_row_by_id(character_id: int) -> dict[str, Any] | None:
    """按 character_id 读取 `esi_tokens` 绑定行。"""
    _ensure_tokens_table()
    row = get_db().query_one(
        "user",
        f"SELECT {_TOKEN_COLUMNS} FROM esi_tokens WHERE character_id = ?",
        (int(character_id),),
    )
    return _decrypt_row(row)


def list_token_rows() -> list[dict[str, Any]]:
    """列出全部已绑定角色（按角色名排序）。"""
    _ensure_tokens_table()
    rows = get_db().query_all(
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

    _ensure_tokens_table()
    char_key = int(character_id)
    enc_refresh = encrypt_secret(refresh_token, account=f"esi_{char_key}_refresh")
    enc_access = encrypt_secret(access_token, account=f"esi_{char_key}_access")
    get_db().execute_write(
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
    _ensure_tokens_table()
    get_db().execute_write("user", "DELETE FROM esi_tokens WHERE character_id = ?", (int(character_id),))


def _pkce_pair() -> tuple[str, str]:
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip("=")
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return verifier, challenge


def _jwt_claims(access_token: str) -> dict[str, Any]:
    seg = access_token.split(".")[1]
    seg += "=" * (-len(seg) % 4)
    claims = json.loads(base64.urlsafe_b64decode(seg))
    return claims if isinstance(claims, dict) else {}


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

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        params = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        if parsed.path != "/callback" or not (params.get("code") or params.get("error")):
            self.send_error(404)
            return
        self.server.pending = params
        body = (
            "<!doctype html><html><head><meta charset='utf-8'><title>授权完成</title></head>"
            "<body style='font-family:sans-serif;padding:2rem'>授权完成，可以关闭此窗口并回到助手。</body></html>"
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        return


def _extra_scopes() -> tuple[str, ...]:
    from services.infra.user_settings import get_include_corp_wallet

    return (CORP_WALLET_SCOPE,) if get_include_corp_wallet() else ()


def _authorize_url(code_challenge: str, state: str, extra_scopes: tuple[str, ...] = ()) -> str:
    params = {
        "response_type": "code",
        "client_id": CLIENT_ID,
        "redirect_uri": CALLBACK_URL,
        "scope": " ".join((*SCOPES, *extra_scopes)),
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "state": state,
    }
    return f"{AUTHORIZE_URL}?{urlencode(params)}"


async def _post_token(client: Any, data: dict[str, Any]) -> dict[str, Any]:
    last_status = 0
    for attempt in range(_TOKEN_RETRIES):
        await client.limiter.acquire()
        async with client.session.post(TOKEN_URL, data=data, timeout=_TIMEOUT) as resp:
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


async def _get_json(client: Any, url: str, token: str, *, scope_hint: str = "技能/增效体") -> Any:
    headers = {"Authorization": f"Bearer {token}"}
    max_attempts = 3
    for attempt in range(max_attempts):
        wait_s = 0.0
        try:
            await client.limiter.acquire()
            async with client.session.get(url, headers=headers, timeout=_TIMEOUT) as resp:
                if resp.status == 401:
                    raise EsiAuthRevoked("授权已失效，请重新授权")
                if resp.status == 403:
                    raise EsiScopeMissing(f"授权缺少{scope_hint}权限，请在开发者应用勾选对应 scope 后重新授权")
                if resp.status == 429 and attempt + 1 < max_attempts:
                    retry_after = resp.headers.get("Retry-After", "5")
                    wait_s = float(min(int(retry_after) if str(retry_after).isdigit() else 5 * (2**attempt), 60))
                elif resp.status >= 500 and attempt + 1 < max_attempts:
                    wait_s = float(min(2**attempt, 8))
                else:
                    resp.raise_for_status()
                    text = await resp.text()
                    return json.loads(text) if text.strip() else None
        except (EsiAuthRevoked, EsiScopeMissing):
            raise
        except (TimeoutError, aiohttp.ClientError):
            if attempt + 1 >= max_attempts:
                raise
            wait_s = float(min(2**attempt, 8))
        if wait_s > 0:
            await asyncio.sleep(wait_s)
    return None


def _persist_token_payload(
    payload: dict[str, Any],
    *,
    previous_refresh: str | None = None,
    fallback_id: int | None = None,
    fallback_name: str | None = None,
) -> tuple[str, int, str]:
    access = str(payload.get("access_token") or "")
    if not access:
        raise RuntimeError("token 端点没有返回 access_token")
    refresh = str(payload.get("refresh_token") or previous_refresh or "")
    if not refresh:
        raise RuntimeError("token 端点没有返回 refresh_token，无法保存授权")
    expires_at = _utc_after(int(payload.get("expires_in") or _DEFAULT_EXPIRES_IN))
    char_id, char_name = _character_from_claims(_jwt_claims(access), fallback_id, fallback_name)
    save_token_row(char_id, char_name, refresh, access, expires_at)
    return access, char_id, char_name


async def _refresh_token(client: Any, row: dict[str, Any]) -> tuple[str, int, str]:
    payload = await _post_token(
        client,
        {
            "grant_type": "refresh_token",
            "refresh_token": str(row["refresh_token"]),
            "client_id": CLIENT_ID,
        },
    )
    return _persist_token_payload(
        payload,
        previous_refresh=str(row["refresh_token"]),
        fallback_id=int(row["character_id"]),
        fallback_name=str(row["character_name"]),
    )


async def _browser_authorize(client: Any) -> tuple[str, int, str]:
    verifier, challenge = _pkce_pair()
    state = secrets.token_urlsafe(16)
    try:
        server = _CallbackServer(("127.0.0.1", CALLBACK_PORT), _CallbackHandler)
    except OSError as exc:
        raise RuntimeError(f"回调端口 {CALLBACK_PORT} 被占用，请关掉占用它的程序后重试") from exc
    try:
        webbrowser.open(_authorize_url(challenge, state, _extra_scopes()))
        deadline = time.monotonic() + _AUTH_TIMEOUT_S
        while server.pending is None:
            if time.monotonic() > deadline:
                raise RuntimeError(f"授权超时（{_AUTH_TIMEOUT_S} 秒内没收到回调），请重试")
            server.handle_request()
        got = server.pending
        if got.get("error"):
            raise RuntimeError(f"授权被拒绝：{got.get('error_description') or got['error']}")
        if got.get("state") != state:
            raise RuntimeError("回调 state 不匹配，已中止（防止 CSRF）")
        code = got.get("code")
        if not code:
            raise RuntimeError("回调里没有授权码")
    finally:
        server.server_close()

    try:
        payload = await _post_token(
            client,
            {
                "grant_type": "authorization_code",
                "code": str(code),
                "client_id": CLIENT_ID,
                "code_verifier": verifier,
            },
        )
    except _TokenError as exc:
        raise RuntimeError(f"换取令牌失败：{exc}") from exc
    return _persist_token_payload(payload)


async def _obtain_token(
    client: Any,
    character_name: str | None,
    *,
    force_browser: bool,
    allow_browser: bool = True,
) -> tuple[str, int, str]:
    if character_name and not force_browser:
        row = load_token_row(character_name)
        if row:
            if _still_valid(row.get("access_expires_at")) and row.get("access_token"):
                return str(row["access_token"]), int(row["character_id"]), str(row["character_name"])
            char_id = int(row["character_id"])
            lock = _get_refresh_lock(char_id)
            await _acquire_refresh_lock(lock)
            try:
                latest = load_token_row_by_id(char_id) or load_token_row(character_name)
                if latest:
                    if _still_valid(latest.get("access_expires_at")) and latest.get("access_token"):
                        return (
                            str(latest["access_token"]),
                            int(latest["character_id"]),
                            str(latest["character_name"]),
                        )
                    used_refresh = str(latest.get("refresh_token") or "")
                    try:
                        return await _refresh_token(client, latest)
                    except _TokenError as exc:
                        if exc.status >= 500:
                            raise RuntimeError(
                                f"ESI 登录服务暂时不可用（HTTP {exc.status}），你的授权没有失效，请稍后重试"
                            ) from exc
                        if exc.code != "invalid_grant":
                            raise RuntimeError(f"刷新授权失败：{exc}") from exc
                        current = load_token_row_by_id(char_id)
                        if current is not None:
                            if _still_valid(current.get("access_expires_at")) and current.get("access_token"):
                                return (
                                    str(current["access_token"]),
                                    int(current["character_id"]),
                                    str(current["character_name"]),
                                )
                            if str(current.get("refresh_token") or "") == used_refresh:
                                log.info("ESI 授权已撤销，转入重新授权: %s", latest.get("character_name"))
                                delete_token_row(char_id)
            finally:
                lock.release()
    if not allow_browser:
        raise EsiAuthRevoked("授权已失效或未绑定，请在角色设置中重新授权")
    return await _browser_authorize(client)


def _resolve_skill_names(skill_ids: list[int]) -> dict[int, str]:
    if not skill_ids:
        return {}
    from services.infra.name_resolver import resolve_item_names_batch

    conn = get_db().direct_connect("ref")
    try:
        return resolve_item_names_batch(conn, skill_ids)
    finally:
        conn.close()


async def get_valid_access_token(character_id: int) -> tuple[str, int, str]:
    """按 character_id 静默获取有效 access_token（不弹浏览器）。

    返回 `(access_token, character_id, character_name)`。
    无绑定记录、token 已撤销时抛 `EsiAuthRevoked`。
    """
    from services.esi.client import APIClient

    row = load_token_row_by_id(int(character_id))
    if row is None:
        raise EsiAuthRevoked(f"角色 {character_id} 尚未绑定 ESI 授权")
    name = str(row.get("character_name") or "")
    async with APIClient(timeout=30) as client:
        return await _obtain_token(client, name, force_browser=False, allow_browser=False)


async def _import_async(character_name: str | None, *, force_browser: bool) -> dict[str, Any]:
    from services.esi.client import APIClient

    async with APIClient(timeout=30) as client:
        access, char_id, resolved_name = await _obtain_token(client, character_name, force_browser=force_browser)
        base = f"{ESI_BASE}/characters/{char_id}"
        skills_raw = await _get_json(client, f"{base}/skills/", access) or {}
        queue_raw = await _get_json(client, f"{base}/skillqueue/", access) or []
        implants_raw = await _get_json(client, f"{base}/implants/", access) or []

    levels: dict[int, int] = {}
    for entry in skills_raw.get("skills", []) if isinstance(skills_raw, dict) else []:
        skill_id = int(entry.get("skill_id") or 0)
        if skill_id:
            levels[skill_id] = int(entry.get("active_skill_level") or entry.get("trained_skill_level") or 0)

    if isinstance(queue_raw, list):
        levels = apply_skill_queue_finished(levels, queue_raw, _utc_now())

    names = _resolve_skill_names(list(levels))
    esi_skills = {name: levels[sid] for sid, name in names.items() if not name.isdigit()}
    implants = [int(t) for t in implants_raw if isinstance(t, int)] if isinstance(implants_raw, list) else []
    return {
        "character_id": char_id,
        "character_name": resolved_name,
        "skills": esi_skills,
        "implants": implants,
    }


def import_character_esi_payload(
    character_name: str | None = None,
    *,
    force_browser: bool = False,
) -> dict[str, Any]:
    """同步入口：从 ESI 获取单个角色的技能与增效体（有绑定且非强制浏览器则静默刷新）。

    返回 ``{character_id, character_name, skills: {中文技能名: 等级}, implants: [type_id]}``。
    """
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_import_async(character_name, force_browser=force_browser))
    finally:
        loop.close()
        try:
            get_db().close_thread_connections()
        except Exception:
            log.debug("ESI 导入回收线程 DB 连接失败", exc_info=True)


def _map_order(raw: dict[str, Any], char_id: int) -> dict[str, Any]:
    """ESI 订单对象映射为 `open_orders` 记录；`is_buy_order` 缺失代表卖单（0）。"""
    return {
        "order_id": int(raw.get("order_id") or 0),
        "is_buy": 1 if raw.get("is_buy_order") else 0,
        "price": float(raw.get("price") or 0.0),
        "volume_total": int(raw.get("volume_total") or 0),
        "volume_remain": int(raw.get("volume_remain") or 0),
        "location_id": int(raw.get("location_id") or 0),
        "location_name": "",
        "type_id": int(raw.get("type_id") or 0),
        "type_name": "",
        "issued": str(raw.get("issued") or ""),
        "duration": int(raw.get("duration") or 0),
        "char_id": int(char_id),
        "is_corp": 1 if raw.get("is_corporation") else 0,
    }


def _fill_order_names(records: list[dict[str, Any]]) -> None:
    """用本地 reference.db 批量补齐挂单的 `type_name` 与 NPC 空间站 `location_name`。"""
    if not records:
        return
    from services.infra.name_resolver import resolve_item_names_batch, resolve_stations_by_ids

    type_ids = sorted({int(r["type_id"]) for r in records if int(r.get("type_id") or 0) > 0})
    loc_ids = {int(r["location_id"]) for r in records if 0 < int(r.get("location_id") or 0) < 1_000_000_000_000}

    type_names: dict[int, str] = {}
    if type_ids:
        try:
            conn = get_db().direct_connect("ref")
            try:
                type_names = resolve_item_names_batch(conn, type_ids)
            finally:
                conn.close()
        except Exception:
            log.debug("ESI 挂单补齐物品名失败", exc_info=True)

    station_names: dict[int, tuple[str, str]] = {}
    if loc_ids:
        try:
            station_names = resolve_stations_by_ids(loc_ids)
        except Exception:
            log.debug("ESI 挂单补齐空间站名失败", exc_info=True)

    for rec in records:
        tid = int(rec.get("type_id") or 0)
        lid = int(rec.get("location_id") or 0)
        if tid in type_names and not str(type_names[tid]).isdigit():
            rec["type_name"] = str(type_names[tid])
        if lid in station_names:
            rec["location_name"] = str(station_names[lid][0] or "")


async def _sync_wallets_and_orders_async(
    include_corp: bool,
    progress_cb: Any = None,
    should_stop: Any = None,
) -> dict[str, Any]:
    from services.esi.client import APIClient

    def _stopped() -> bool:
        return bool(should_stop and should_stop())

    rows = list_token_rows()
    if not rows:
        raise RuntimeError("还没有绑定任何角色 —— 请先在人物设置里「从 ESI 添加角色」")

    corp_seen: set[int] = set()
    corp_total = 0.0
    orders: list[dict[str, Any]] = []
    groups: set[tuple[int, int]] = set()
    errors: list[str] = []
    wallet_total = 0.0
    ok_chars = 0
    total = len(rows)

    async with APIClient(timeout=30) as client:
        for idx, row in enumerate(rows, start=1):
            if _stopped():
                break
            name = str(row.get("character_name") or "")
            if callable(progress_cb):
                progress_cb(idx - 1, total, f"正在同步角色 ({idx}/{total}): {name}")
            try:
                access, char_id, _char_name = await _obtain_token(
                    client,
                    name,
                    force_browser=False,
                    allow_browser=False,
                )
                wallet = await _get_json(
                    client,
                    f"{ESI_BASE}/characters/{int(char_id)}/wallet/",
                    access,
                    scope_hint="钱包",
                )
                char_orders = await _get_json(
                    client,
                    f"{ESI_BASE}/characters/{int(char_id)}/orders/",
                    access,
                    scope_hint="挂单",
                )
            except (EsiAuthRevoked, EsiScopeMissing) as exc:
                errors.append(f"{name}：{exc}")
                continue
            except Exception as exc:
                log.exception("ESI 同步角色失败 name=%s", name)
                errors.append(f"{name}：{exc}")
                continue

            ok_chars += 1
            wallet_total += float(wallet or 0.0)
            orders.extend(_map_order(o, int(char_id)) for o in (char_orders or []) if isinstance(o, dict))
            groups.add((int(char_id), 0))
            groups.add((int(char_id), 1))

            if not include_corp or _stopped():
                continue
            try:
                detail = await _get_json(client, f"{ESI_BASE}/characters/{int(char_id)}/", access)
                corp_id = int((detail or {}).get("corporation_id") or 0)
                if corp_id and corp_id not in corp_seen:
                    corp_rows = await _get_json(
                        client,
                        f"{ESI_BASE}/corporations/{corp_id}/wallets/",
                        access,
                        scope_hint="军团钱包",
                    )
                    corp_total += float(sum(float(d.get("balance") or 0.0) for d in (corp_rows or [])))
                    corp_seen.add(corp_id)
            except EsiScopeMissing:
                errors.append(
                    f"{name} 的军团钱包：读不到（缺授权，或该角色没有军团会计权限）——"
                    f"先在人物设置里重新授权一次；仍失败就是角色权限不够"
                )
            except EsiAuthRevoked as exc:
                errors.append(f"{name} 的军团钱包：{exc}")
            except Exception as exc:
                log.exception("ESI 军团钱包拉取失败 name=%s", name)
                errors.append(f"{name} 的军团钱包：{exc}")

    if _stopped():
        return {
            "ok": False,
            "cancelled": True,
            "chars": ok_chars,
            "orders_count": 0,
            "wallet_total": None,
            "corp_total": None,
            "include_corp": include_corp,
            "errors": errors,
        }

    if not ok_chars:
        raise RuntimeError("；".join(errors) or "没有可同步的角色")

    return {
        "orders": orders,
        "groups": groups,
        "wallet_total": wallet_total + corp_total if not errors else None,
        "corp_total": corp_total if (include_corp and not errors) else None,
        "include_corp": include_corp,
        "chars": ok_chars,
        "errors": errors,
    }


def sync_all_characters_wallet_and_orders(
    include_corp: bool = True,
    progress_cb: Any = None,
    should_stop: Any = None,
) -> dict[str, Any]:
    """同步全部已绑定 ESI 角色的钱包余额（可选含军团钱包）与未结挂单并覆盖落库。

    返回 ``{ok, chars, orders_count, wallet_total, corp_total, include_corp, errors}``。
    当任一角色或军团钱包失败时，`wallet_total` 置为 None 且不覆写本地钱包余额，避免局部残缺值污染总数。
    """
    from services.infra import query_dashboard_service, user_settings
    from services.storage import asset_snapshot_service

    loop = asyncio.new_event_loop()
    try:
        payload = loop.run_until_complete(_sync_wallets_and_orders_async(include_corp, progress_cb, should_stop))
    finally:
        loop.close()

    if payload.get("cancelled"):
        return payload

    records = [r for r in (payload.get("orders") or []) if int(r.get("order_id") or 0) > 0]
    _fill_order_names(records)
    groups: set[tuple[int, int]] = set(payload.get("groups") or set())
    if groups:
        # 含 (0, 0) 以清理旧版无归属历史行
        query_dashboard_service.replace_order_groups(groups | {(0, 0)}, records)

    wallet_total = payload.get("wallet_total")
    if wallet_total is not None:
        asset_snapshot_service.set_wallet_balance(float(wallet_total))
        try:
            asset_snapshot_service.record_snapshot(wallet=float(wallet_total))
        except Exception:
            log.warning("ESI 钱包同步后记录资产快照失败", exc_info=True)

    user_settings.set_esi_orders_synced_at(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    if callable(progress_cb):
        total = int(payload.get("chars") or 0)
        progress_cb(total, total, f"已同步 {total} 个角色 / {len(records)} 条挂单")
    return {
        "ok": True,
        "cancelled": False,
        "chars": int(payload.get("chars") or 0),
        "orders_count": len(records),
        "wallet_total": wallet_total,
        "corp_total": payload.get("corp_total"),
        "include_corp": bool(include_corp),
        "errors": list(payload.get("errors") or []),
    }
