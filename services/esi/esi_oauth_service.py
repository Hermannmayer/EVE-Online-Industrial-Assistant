"""纯 Python ESI OAuth PKCE 与角色技能/增效体导入服务。

协议参数、scope 与 `esi_tokens` 加密存储供 FastAPI 路由直接调用，与桌面端调用方保持 1:1 一致。
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import re
import secrets
import threading
import time
import webbrowser
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

import aiohttp

from core.char_settings_common import apply_skill_queue_finished
from core.logger import log
from services.infra.database_manager import get_db

CLIENT_ID = "248d379a8723486bbc2a7d6d0c1718a1"


def get_active_client_id() -> str:
    """读取当前生效的 CCP OAuth Client ID：优先使用 settings.json 的 esi_client_id，空则回退内置值。"""
    try:
        from services.infra.user_settings import load_settings

        custom = str(load_settings().get("esi_client_id") or "").strip()
        if custom:
            return custom
    except Exception:
        log.debug("读取自定义 esi_client_id 失败，回退内置 CLIENT_ID", exc_info=True)
    return CLIENT_ID


CALLBACK_PORT = 8721
CALLBACK_URL = f"http://localhost:{CALLBACK_PORT}/callback"
AUTHORIZE_URL = "https://login.eveonline.com/v2/oauth/authorize"
TOKEN_URL = "https://login.eveonline.com/v2/oauth/token"
REVOKE_URL = "https://login.eveonline.com/v2/oauth/revoke"
CCP_APPS_MANAGE_URL = "https://community.eveonline.com/support/third-party-applications/"
ESI_BASE = "https://esi.evetech.net/latest"

CORE_SCOPES = (
    "esi-skills.read_skills.v1",
    "esi-skills.read_skillqueue.v1",
    "esi-clones.read_implants.v1",
    "esi-wallet.read_character_wallet.v1",
    "esi-markets.read_character_orders.v1",
)
SCOPES = CORE_SCOPES
CORP_WALLET_SCOPE = "esi-wallet.read_corporation_wallets.v1"

SCOPE_CATALOG: tuple[dict[str, Any], ...] = (
    {
        "scope": "esi-skills.read_skills.v1",
        "label": "读取角色技能",
        "description": "获取角色已训练技能与有效等级，用于制造/市场税率计算。",
        "access_type": "read_only",
        "privacy_note": "仅只读本地保存，不上传任何第三方。",
        "tier": "core",
        "group": "core",
        "required_role": "",
        "default_enabled": True,
    },
    {
        "scope": "esi-skills.read_skillqueue.v1",
        "label": "读取技能队列",
        "description": "检查已到时间完成的队列技能，自动合并进当前技能等级。",
        "access_type": "read_only",
        "privacy_note": "仅只读本地保存，不修改技能队列。",
        "tier": "core",
        "group": "core",
        "required_role": "",
        "default_enabled": True,
    },
    {
        "scope": "esi-clones.read_implants.v1",
        "label": "读取当前增效体",
        "description": "同步角色当前插槽中的工业/研究相关增效体。",
        "access_type": "read_only",
        "privacy_note": "仅只读本地匹配工业增效体。",
        "tier": "core",
        "group": "core",
        "required_role": "",
        "default_enabled": True,
    },
    {
        "scope": "esi-wallet.read_character_wallet.v1",
        "label": "读取角色钱包",
        "description": "同步角色 ISK 余额用于资产快照与资金监控。",
        "access_type": "read_only",
        "privacy_note": "仅只读本地记录，不发起任何转账或支出。",
        "tier": "core",
        "group": "core",
        "required_role": "",
        "default_enabled": True,
    },
    {
        "scope": "esi-markets.read_character_orders.v1",
        "label": "读取角色市场挂单",
        "description": "同步角色当前未结买单与卖单。",
        "access_type": "read_only",
        "privacy_note": "仅只读本地分析，不修改或撤销挂单。",
        "tier": "core",
        "group": "core",
        "required_role": "",
        "default_enabled": True,
    },
    {
        "scope": "esi-characters.read_standings.v1",
        "label": "读取角色声望",
        "description": "同步 NPC 军团/势力声望，用于估算交易税与中介费。",
        "access_type": "read_only",
        "privacy_note": "可选扩展；需在 CCP 开发者应用勾选对应 scope。",
        "tier": "optional",
        "default_enabled": False,
    },
    {
        "scope": "esi-contracts.read_character_contracts.v1",
        "label": "读取个人合同",
        "description": "读取角色相关个人合同信息以辅助快递与交易追踪。",
        "access_type": "read_only",
        "privacy_note": "可选扩展；需在 CCP 开发者应用勾选对应 scope。",
        "tier": "optional",
        "default_enabled": False,
    },
    {
        "scope": "esi-ui.open_window.v1",
        "label": "游戏内打开窗口",
        "description": "远程在 EVE 客户端打开合同或市场窗口。",
        "access_type": "ui_action",
        "privacy_note": "仅触发客户端窗口打开指令，不读取额外隐私数据。",
        "tier": "optional",
        "default_enabled": False,
    },
    {
        "scope": "esi-ui.write_waypoint.v1",
        "label": "游戏内设置自动驾驶航点",
        "description": "远程在 EVE 客户端设置自动驾驶目的地航点。",
        "access_type": "ui_action",
        "privacy_note": "仅设置游戏内航点，不读取角色其他数据。",
        "tier": "optional",
        "default_enabled": False,
    },
    {
        "scope": "esi-location.read_location.v1",
        "label": "读取当前所在星系位置",
        "description": "读取角色当前所在星系与停靠站点。",
        "access_type": "read_only",
        "privacy_note": "仅用于航线与跑商起点辅助，本地保存不外传。",
        "tier": "optional",
        "default_enabled": False,
    },
    {
        "scope": "esi-wallet.read_corporation_wallets.v1",
        "label": "读取军团钱包",
        "description": "在角色具备军团会计权限时同步军团钱包余额。",
        "access_type": "read_only",
        "privacy_note": "可选扩展；需在 CCP 开发者应用勾选对应 scope。",
        "tier": "optional",
        "group": "corp_industry",
        "required_role": "Accountant / Junior Accountant",
        "default_enabled": False,
    },
    {
        "scope": "esi-assets.read_assets.v1",
        "label": "读取个人仓库资产",
        "description": "读取角色在各空间站/建筑的个人物品资产用于同步预览。",
        "access_type": "read_only",
        "privacy_note": "可选扩展；需在 CCP 开发者应用勾选对应 Scope。",
        "tier": "optional",
        "group": "personal_industry",
        "required_role": "",
        "default_enabled": False,
    },
    {
        "scope": "esi-characters.read_blueprints.v1",
        "label": "读取个人蓝图库",
        "description": "读取角色名下的 BPO/BPC 蓝图列表及 ME/TE/剩余流程。",
        "access_type": "read_only",
        "privacy_note": "可选扩展；需在 CCP 开发者应用勾选对应 Scope。",
        "tier": "optional",
        "group": "personal_industry",
        "required_role": "",
        "default_enabled": False,
    },
    {
        "scope": "esi-industry.read_character_jobs.v1",
        "label": "读取个人工业产线",
        "description": "读取角色正在进行的制造、拷贝、发明与研究作业。",
        "access_type": "read_only",
        "privacy_note": "可选扩展；需在 CCP 开发者应用勾选对应 Scope。",
        "tier": "optional",
        "group": "personal_industry",
        "required_role": "",
        "default_enabled": False,
    },
    {
        "scope": "esi-assets.read_corporation_assets.v1",
        "label": "读取军团仓库资产",
        "description": "读取所属军团在各空间站/建筑及分部机库的共享资产。",
        "access_type": "read_only",
        "privacy_note": "可选扩展；需在 CCP 开发者应用勾选对应 Scope。",
        "tier": "optional",
        "group": "corp_industry",
        "required_role": "Director",
        "default_enabled": False,
    },
    {
        "scope": "esi-corporations.read_divisions.v1",
        "label": "读取军团机库分部名称",
        "description": "解析 CorpSAG1~CorpSAG7 军团机库分部的自定义名称。",
        "access_type": "read_only",
        "privacy_note": "可选扩展；需在 CCP 开发者应用勾选对应 Scope。",
        "tier": "optional",
        "group": "corp_industry",
        "required_role": "Director",
        "default_enabled": False,
    },
    {
        "scope": "esi-corporations.read_blueprints.v1",
        "label": "读取军团蓝图库",
        "description": "读取所属军团机库中的共享蓝图原图与拷贝。",
        "access_type": "read_only",
        "privacy_note": "可选扩展；需在 CCP 开发者应用勾选对应 Scope。",
        "tier": "optional",
        "group": "corp_industry",
        "required_role": "Director",
        "default_enabled": False,
    },
    {
        "scope": "esi-industry.read_corporation_jobs.v1",
        "label": "读取军团工业产线",
        "description": "读取所属军团的共享制造、拷贝、发明与研究作业。",
        "access_type": "read_only",
        "privacy_note": "可选扩展；需在 CCP 开发者应用勾选对应 Scope。",
        "tier": "optional",
        "group": "corp_industry",
        "required_role": "Factory Manager / Director",
        "default_enabled": False,
    },
)

_SCOPE_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")

_EXPIRY_MARGIN_S = 60
_DEFAULT_EXPIRES_IN = 1200
_AUTH_TIMEOUT_S = 600
_TIMEOUT = aiohttp.ClientTimeout(total=30)
_TOKEN_RETRIES = 3
_TOKEN_RETRY_BASE_S = 1.0
_TOKEN_COLUMNS = "character_id, character_name, refresh_token, access_token, access_expires_at"
_TOKEN_LIST_COLUMNS = f"{_TOKEN_COLUMNS}, updated_at"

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


def _resolve_requested_scopes(
    requested_scopes: Sequence[str] | None = None,
    extra_scopes: tuple[str, ...] = (),
) -> tuple[str, ...]:
    """规范化并去重 OAuth scope；为 None 时默认使用核心只读 scope 加可选扩展。"""
    source: Sequence[str] = (*CORE_SCOPES, *extra_scopes) if requested_scopes is None else requested_scopes
    result: list[str] = []
    seen: set[str] = set()
    for raw in source:
        if not isinstance(raw, str):
            continue
        item = raw.strip()
        if not item or item in seen or not _SCOPE_PATTERN.fullmatch(item):
            continue
        seen.add(item)
        result.append(item)
    return tuple(result) if result else CORE_SCOPES


def _authorize_url(
    code_challenge: str,
    state: str,
    extra_scopes: tuple[str, ...] = (),
    requested_scopes: Sequence[str] | None = None,
) -> str:
    scopes = _resolve_requested_scopes(requested_scopes, extra_scopes)
    params = {
        "response_type": "code",
        "client_id": get_active_client_id(),
        "redirect_uri": CALLBACK_URL,
        "scope": " ".join(scopes),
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
            "client_id": get_active_client_id(),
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
) -> tuple[str, int, str]:
    verifier, challenge = _pkce_pair()
    state = secrets.token_urlsafe(16)
    try:
        server = _CallbackServer(("127.0.0.1", CALLBACK_PORT), _CallbackHandler)
    except OSError as exc:
        raise RuntimeError(f"回调端口 {CALLBACK_PORT} 被占用，请关掉占用它的程序后重试") from exc
    try:
        extra = _extra_scopes() if requested_scopes is None else ()
        webbrowser.open(_authorize_url(challenge, state, extra, requested_scopes=requested_scopes))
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
                "client_id": get_active_client_id(),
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
    return await _authorize_via_browser(client, fallback_name=character_name, requested_scopes=requested_scopes)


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
    raw_dict = dict(raw_row)
    raw_refresh = str(raw_dict.get("refresh_token") or "")
    raw_access = str(raw_dict.get("access_token") or "")
    encryption = _detect_storage_encryption(raw_refresh or raw_access)
    refresh_token = _decode_token_field(raw_refresh)
    access_token = _decode_token_field(raw_access)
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
    _ensure_tokens_table()
    rows = get_db().query_all(
        "user",
        f"SELECT {_TOKEN_LIST_COLUMNS} FROM esi_tokens ORDER BY character_name",
    )
    return [_build_auth_status_row(r) for r in rows]


def _load_auth_status_by_id(character_id: int) -> dict[str, Any] | None:
    _ensure_tokens_table()
    row = get_db().query_one(
        "user",
        f"SELECT {_TOKEN_LIST_COLUMNS} FROM esi_tokens WHERE character_id = ?",
        (int(character_id),),
    )
    return _build_auth_status_row(row) if row is not None else None


async def _refresh_character_token_async(character_id: int) -> dict[str, Any]:
    from services.esi.client import APIClient

    cid = int(character_id)
    row = load_token_row_by_id(cid)
    if row is None or not row.get("refresh_token"):
        raise EsiAuthRevoked("未找到可用的 refresh_token，请重新授权")

    lock = _get_refresh_lock(cid)
    await _acquire_refresh_lock(lock)
    try:
        latest = load_token_row_by_id(cid)
        if latest is None or not latest.get("refresh_token"):
            raise EsiAuthRevoked("未找到可用的 refresh_token，请重新授权")
        async with APIClient(timeout=30) as client:
            try:
                await _refresh_token(client, latest)
            except _TokenError as exc:
                if exc.code == "invalid_grant":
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
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_refresh_character_token_async(character_id))
    finally:
        loop.close()
        try:
            get_db().close_thread_connections()
        except Exception:
            log.debug("ESI 刷新令牌回收线程 DB 连接失败", exc_info=True)


async def _revoke_character_auth_async(character_id: int) -> dict[str, Any]:
    cid = int(character_id)
    row = load_token_row_by_id(cid)
    char_name = str(row.get("character_name") or "") if row else ""
    refresh_token = str(row.get("refresh_token") or "") if row else ""
    remote_revoked = False

    if refresh_token:
        try:
            async with aiohttp.ClientSession(timeout=_TIMEOUT) as session:
                async with session.post(
                    REVOKE_URL,
                    data={
                        "client_id": get_active_client_id(),
                        "token_type_hint": "refresh_token",
                        "token": refresh_token,
                    },
                ) as resp:
                    remote_revoked = resp.status in (200, 204)
                    if not remote_revoked:
                        log.warning("ESI 远端撤销令牌返回 HTTP %s character_id=%s", resp.status, cid)
        except Exception as exc:
            log.warning("ESI 远端撤销令牌失败 character_id=%s: %s", cid, exc)

    delete_token_row(cid)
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
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_revoke_character_auth_async(character_id))
    finally:
        loop.close()
        try:
            get_db().close_thread_connections()
        except Exception:
            log.debug("ESI 撤销令牌回收线程 DB 连接失败", exc_info=True)


async def _authorize_character_scopes_async(
    *,
    character_name: str | None = None,
    scopes: Sequence[str] | None = None,
    force_browser: bool = True,
) -> dict[str, Any]:
    from services.esi.client import APIClient

    async with APIClient(timeout=30) as client:
        _access, char_id, _resolved_name = await _obtain_token(
            client,
            character_name,
            force_browser=force_browser,
            allow_browser=True,
            requested_scopes=scopes,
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
) -> dict[str, Any]:
    """同步入口：按指定 scope 发起或重新进行浏览器 PKCE 授权，返回最新授权状态。"""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(
            _authorize_character_scopes_async(
                character_name=character_name,
                scopes=scopes,
                force_browser=force_browser,
            )
        )
    finally:
        loop.close()
        try:
            get_db().close_thread_connections()
        except Exception:
            log.debug("ESI 授权回收线程 DB 连接失败", exc_info=True)


async def _import_async(
    character_name: str | None,
    *,
    force_browser: bool = False,
    requested_scopes: Sequence[str] | None = None,
) -> dict[str, Any]:
    from services.esi.client import APIClient

    async with APIClient(timeout=30) as client:
        access, char_id, resolved_name = await _obtain_token(
            client,
            character_name,
            force_browser=force_browser,
            requested_scopes=requested_scopes,
        )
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
    requested_scopes: Sequence[str] | None = None,
) -> dict[str, Any]:
    """同步入口：从 ESI 获取单个角色的技能与增效体（有绑定且非强制浏览器则静默刷新）。

    返回 ``{character_id, character_name, skills: {中文技能名: 等级}, implants: [type_id]}``。
    """
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(
            _import_async(
                character_name,
                force_browser=force_browser,
                requested_scopes=requested_scopes,
            )
        )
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


async def _open_contract_in_game_async(character_id: int, contract_id: int) -> dict[str, Any]:
    """调用 ESI `POST /ui/openwindow/contract/` 远程在游戏客户端弹出指定合同窗口。"""
    cid = int(contract_id)
    try:
        access_token, _, char_name = await get_valid_access_token(int(character_id))
    except EsiAuthRevoked:
        return {"ok": False, "code": "auth_revoked", "message": "ESI 授权已失效，请重新授权"}
    except Exception as exc:
        log.debug("获取角色授权令牌失败 character_id=%s: %s", character_id, exc)
        return {"ok": False, "code": "not_authorized", "message": f"未找到可用授权: {exc}"}

    url = f"{ESI_BASE}/ui/openwindow/contract/?contract_id={cid}"
    headers = {"Authorization": f"Bearer {access_token}"}
    try:
        async with aiohttp.ClientSession(timeout=_TIMEOUT) as session:
            async with session.post(url, headers=headers) as resp:
                if resp.status in (200, 204):
                    return {
                        "ok": True,
                        "code": "ok",
                        "contract_id": cid,
                        "character_id": int(character_id),
                        "character_name": char_name,
                        "message": f"已向角色 {char_name} 发送游戏内打开合同 #{cid} 指令",
                    }
                body = await resp.text()
                if resp.status == 403:
                    return {
                        "ok": False,
                        "code": "missing_scope",
                        "status": 403,
                        "message": "当前角色缺少 esi-ui.open_window.v1 权限，请在 CCP 开发者后台勾选后重新授权角色",
                    }
                if resp.status == 401:
                    return {
                        "ok": False,
                        "code": "auth_revoked",
                        "status": 401,
                        "message": "ESI 令牌已失效，请重新授权角色",
                    }
                return {
                    "ok": False,
                    "code": "esi_error",
                    "status": resp.status,
                    "message": f"ESI 返回 HTTP {resp.status}: {body[:200]}",
                }
    except Exception as exc:
        log.warning("请求游戏内打开合同失败 character_id=%s contract_id=%s: %s", character_id, contract_id, exc)
        return {"ok": False, "code": "network_error", "message": f"请求游戏内打开合同失败: {exc}"}


def open_contract_in_game(character_id: int, contract_id: int) -> dict[str, Any]:
    """同步入口：调用 ESI 远程在 EVE 客户端打开指定合同窗口。"""
    return asyncio.run(_open_contract_in_game_async(character_id, contract_id))


async def _open_market_in_game_async(character_id: int, type_id: int) -> dict[str, Any]:
    """调用 ESI `POST /ui/openwindow/marketdetails/` 远程在游戏客户端弹出指定物品市场窗口。"""
    tid = int(type_id)
    try:
        access_token, _, char_name = await get_valid_access_token(int(character_id))
    except EsiAuthRevoked:
        msg = "ESI 授权已失效，请重新授权"
        return {"ok": False, "code": "auth_revoked", "message": msg, "error": msg}
    except Exception as exc:
        log.debug("获取角色授权令牌失败（打开市场）character_id=%s: %s", character_id, exc)
        msg = f"未找到可用授权: {exc}"
        return {"ok": False, "code": "not_authorized", "message": msg, "error": msg}

    url = f"{ESI_BASE}/ui/openwindow/marketdetails/?type_id={tid}"
    headers = {"Authorization": f"Bearer {access_token}"}
    try:
        async with aiohttp.ClientSession(timeout=_TIMEOUT) as session:
            async with session.post(url, headers=headers) as resp:
                if resp.status in (200, 204):
                    return {
                        "ok": True,
                        "code": "ok",
                        "type_id": tid,
                        "character_id": int(character_id),
                        "character_name": char_name,
                        "message": f"已向角色 {char_name} 发送游戏内打开市场详情（#{tid}）指令",
                    }
                body = await resp.text()
                if resp.status == 403:
                    msg = "当前角色缺少 esi-ui.open_window.v1 权限，请在 CCP 开发者后台勾选后重新授权角色"
                    return {"ok": False, "code": "missing_scope", "status": 403, "message": msg, "error": msg}
                if resp.status == 401:
                    msg = "ESI 令牌已失效，请重新授权角色"
                    return {"ok": False, "code": "auth_revoked", "status": 401, "message": msg, "error": msg}
                msg = f"ESI 返回 HTTP {resp.status}: {body[:200]}"
                return {"ok": False, "code": "esi_error", "status": resp.status, "message": msg, "error": msg}
    except Exception as exc:
        log.warning("请求游戏内打开市场窗口失败 character_id=%s type_id=%s: %s", character_id, type_id, exc)
        msg = f"请求游戏内打开市场窗口失败: {exc}"
        return {"ok": False, "code": "network_error", "message": msg, "error": msg}


def open_market_in_game(character_id: int, type_id: int) -> dict[str, Any]:
    """同步入口：调用 ESI 远程在 EVE 客户端打开指定物品市场详情窗口。"""
    return asyncio.run(_open_market_in_game_async(character_id, type_id))


async def _set_autopilot_waypoint_async(
    character_id: int,
    destination_id: int,
    *,
    add_to_beginning: bool = False,
    clear_other_waypoints: bool = False,
) -> dict[str, Any]:
    """调用 ESI `POST /ui/autopilot/waypoint/` 远程设置角色自动驾驶航点。"""
    dst_id = int(destination_id)
    try:
        access_token, _, char_name = await get_valid_access_token(int(character_id))
    except EsiAuthRevoked:
        return {"ok": False, "code": "auth_revoked", "message": "ESI 授权已失效，请重新授权"}
    except Exception as exc:
        log.debug("获取角色授权令牌失败 character_id=%s: %s", character_id, exc)
        return {"ok": False, "code": "not_authorized", "message": f"未找到可用授权: {exc}"}

    url = f"{ESI_BASE}/ui/autopilot/waypoint/"
    params = {
        "destination_id": str(dst_id),
        "add_to_beginning": "true" if add_to_beginning else "false",
        "clear_other_waypoints": "true" if clear_other_waypoints else "false",
    }
    headers = {"Authorization": f"Bearer {access_token}"}
    try:
        async with aiohttp.ClientSession(timeout=_TIMEOUT) as session:
            async with session.post(url, params=params, headers=headers) as resp:
                if resp.status in (200, 204):
                    return {
                        "ok": True,
                        "code": "ok",
                        "destination_id": dst_id,
                        "character_id": int(character_id),
                        "character_name": char_name,
                        "message": f"已为角色 {char_name} 设置航点 {dst_id}",
                    }
                body = await resp.text()
                if resp.status == 403:
                    return {
                        "ok": False,
                        "code": "missing_scope",
                        "status": 403,
                        "message": "当前角色缺少 esi-ui.write_waypoint.v1 权限，请在开发者后台勾选后重新授权角色",
                    }
                if resp.status == 401:
                    return {
                        "ok": False,
                        "code": "auth_revoked",
                        "status": 401,
                        "message": "ESI 令牌已失效，请重新授权角色",
                    }
                return {
                    "ok": False,
                    "code": "esi_error",
                    "status": resp.status,
                    "message": f"ESI 返回 HTTP {resp.status}: {body[:200]}",
                }
    except Exception as exc:
        log.warning("设置航点失败 character_id=%s destination_id=%s: %s", character_id, destination_id, exc)
        return {"ok": False, "code": "network_error", "message": f"设置航点失败: {exc}"}


def set_autopilot_waypoint(
    character_id: int,
    destination_id: int,
    *,
    add_to_beginning: bool = False,
    clear_other_waypoints: bool = False,
) -> dict[str, Any]:
    """同步入口：调用 ESI 远程为 EVE 客户端设置自动驾驶航点。"""
    return asyncio.run(
        _set_autopilot_waypoint_async(
            character_id,
            destination_id,
            add_to_beginning=add_to_beginning,
            clear_other_waypoints=clear_other_waypoints,
        )
    )


async def _get_character_location_async(character_id: int) -> dict[str, Any]:
    """调用 ESI `GET /characters/{character_id}/location/` 获取角色当前所在星系并补全本地名称与安等。"""
    cid = int(character_id)
    try:
        access_token, _, char_name = await get_valid_access_token(cid)
    except EsiAuthRevoked:
        return {"ok": False, "code": "auth_revoked", "message": "ESI 授权已失效，请重新授权"}
    except Exception as exc:
        log.debug("获取角色授权令牌失败 character_id=%s: %s", character_id, exc)
        return {"ok": False, "code": "not_authorized", "message": f"未找到可用授权: {exc}"}

    url = f"{ESI_BASE}/characters/{cid}/location/"
    headers = {"Authorization": f"Bearer {access_token}"}
    try:
        async with aiohttp.ClientSession(timeout=_TIMEOUT) as session:
            async with session.get(url, headers=headers) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    sid = int((data or {}).get("solar_system_id") or 0)
                    sys_name = str(sid)
                    sec: float | None = None
                    if sid > 0:
                        row = get_db().query_one(
                            "ref",
                            "SELECT solar_system_name, security FROM solar_system WHERE solar_system_id = ?",
                            (sid,),
                        )
                        if row is not None:
                            sys_name = str(row["solar_system_name"] or sid)
                            sec = round(float(row["security"] or 0.0), 2)
                    return {
                        "ok": True,
                        "code": "ok",
                        "character_id": cid,
                        "character_name": char_name,
                        "solar_system_id": sid,
                        "solar_system_name": sys_name,
                        "security": sec,
                        "station_id": (data or {}).get("station_id"),
                        "structure_id": (data or {}).get("structure_id"),
                    }
                body = await resp.text()
                if resp.status == 403:
                    return {
                        "ok": False,
                        "code": "missing_scope",
                        "status": 403,
                        "message": "当前角色缺少 esi-location.read_location.v1 权限，请在开发者后台勾选后重新授权角色",
                    }
                if resp.status == 401:
                    return {
                        "ok": False,
                        "code": "auth_revoked",
                        "status": 401,
                        "message": "ESI 令牌已失效，请重新授权角色",
                    }
                return {
                    "ok": False,
                    "code": "esi_error",
                    "status": resp.status,
                    "message": f"ESI 返回 HTTP {resp.status}: {body[:200]}",
                }
    except Exception as exc:
        log.warning("获取角色位置失败 character_id=%s: %s", cid, exc)
        return {"ok": False, "code": "network_error", "message": f"获取角色位置失败: {exc}"}


def get_character_location(character_id: int) -> dict[str, Any]:
    """同步入口：获取角色当前所在星系 ID、名称与安全等级。"""
    return asyncio.run(_get_character_location_async(character_id))


def _resolve_target_token_row(character_id: int | None = None) -> dict[str, Any] | None:
    if character_id is not None and int(character_id) > 0:
        return load_token_row_by_id(int(character_id))
    rows = list_token_rows()
    return rows[0] if rows else None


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


def _format_403_error(
    *,
    required_scope: str,
    required_role: str,
    granted_scopes: set[str],
    label: str,
) -> tuple[str, str]:
    """区分缺少 OAuth Scope 与缺少游戏内军团角色（Director / Factory Manager）。"""
    if required_scope not in granted_scopes:
        return (
            "missing_scope",
            f"当前角色未授权 {required_scope}（{label}）。请在 CCP 开发者应用勾选该 Scope 后，前往人物设置重新授权。",
        )
    if required_role:
        return (
            "missing_role",
            f"已授权 {required_scope}，但 ESI 返回 403：该角色在游戏内缺少「{required_role}」军团权限，无法读取{label}。",
        )
    return (
        "forbidden",
        f"ESI 返回 403：无权读取{label}（请检查授权状态或 CCP 开发者应用配置）。",
    )


async def _get_paged_json_async(
    session: aiohttp.ClientSession,
    url: str,
    access_token: str,
    *,
    required_scope: str,
    required_role: str = "",
    label: str,
    granted_scopes: set[str],
    max_concurrency: int = 8,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """并发分页拉取 ESI 列表接口（依据 `X-Pages` 头，并发上限 8），403 时返回结构化错误。"""
    headers = {"Authorization": f"Bearer {access_token}"}
    sep = "&" if "?" in url else "?"

    async def _fetch_page(page: int) -> tuple[int, list[dict[str, Any]], int, str]:
        page_url = f"{url}{sep}page={page}"
        for attempt in range(3):
            try:
                async with session.get(page_url, headers=headers) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        pages = (
                            int(resp.headers.get("X-Pages") or "1")
                            if str(resp.headers.get("X-Pages") or "").isdigit()
                            else 1
                        )
                        items = [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []
                        return 200, items, pages, ""
                    if resp.status in (401, 403):
                        return resp.status, [], 1, await resp.text()
                    if resp.status in (429, 500, 502, 503, 504) and attempt < 2:
                        await asyncio.sleep(min(2**attempt, 4))
                        continue
                    return resp.status, [], 1, await resp.text()
            except (TimeoutError, aiohttp.ClientError) as exc:
                if attempt >= 2:
                    return 0, [], 1, str(exc)
                await asyncio.sleep(min(2**attempt, 4))
        return 0, [], 1, "重试耗尽"

    status, first_items, total_pages, body = await _fetch_page(1)
    if status == 401:
        return [], {"ok": False, "error_code": "auth_revoked", "status": 401, "error": "ESI 授权已失效，请重新授权"}
    if status == 403:
        code, msg = _format_403_error(
            required_scope=required_scope,
            required_role=required_role,
            granted_scopes=granted_scopes,
            label=label,
        )
        return [], {"ok": False, "error_code": code, "status": 403, "error": msg}
    if status != 200:
        return [], {
            "ok": False,
            "error_code": "esi_error",
            "status": status,
            "error": f"拉取{label}失败（HTTP {status}）: {body[:160]}",
        }

    all_items = list(first_items)
    if total_pages > 1:
        sem = asyncio.Semaphore(max(1, min(8, max_concurrency)))

        async def _guarded(p: int) -> tuple[int, list[dict[str, Any]], int, str]:
            async with sem:
                return await _fetch_page(p)

        results = await asyncio.gather(*(_guarded(p) for p in range(2, total_pages + 1)))
        for p_status, p_items, _p_total, p_body in results:
            if p_status == 200:
                all_items.extend(p_items)
            elif p_status == 401:
                return [], {
                    "ok": False,
                    "error_code": "auth_revoked",
                    "status": 401,
                    "error": "ESI 授权已失效，请重新授权",
                }
            elif p_status == 403:
                code, msg = _format_403_error(
                    required_scope=required_scope,
                    required_role=required_role,
                    granted_scopes=granted_scopes,
                    label=label,
                )
                return [], {"ok": False, "error_code": code, "status": 403, "error": msg}
            else:
                return [], {
                    "ok": False,
                    "error_code": "partial_failure",
                    "status": p_status,
                    "error": f"拉取{label}分页失败（HTTP {p_status}）: {p_body[:160]}",
                }
    return all_items, None


async def _fetch_character_corp_id_async(session: aiohttp.ClientSession, char_id: int) -> int:
    try:
        async with session.get(f"{ESI_BASE}/characters/{int(char_id)}/") as resp:
            if resp.status == 200:
                data = await resp.json()
                return int((data or {}).get("corporation_id") or 0)
    except Exception:
        log.debug("获取角色所属军团 ID 失败 char_id=%s", char_id, exc_info=True)
    return 0


def get_character_corporation_id(character_id: int) -> int:
    """同步查询角色所属军团 ID；失败返回 0。"""
    cid = int(character_id or 0)
    if cid <= 0:
        return 0
    loop = asyncio.new_event_loop()
    try:

        async def _run() -> int:
            async with aiohttp.ClientSession(timeout=_TIMEOUT) as session:
                return await _fetch_character_corp_id_async(session, cid)

        return loop.run_until_complete(_run())
    except Exception:
        log.debug("同步查询角色军团 ID 失败 char_id=%s", cid, exc_info=True)
        return 0
    finally:
        loop.close()


async def _fetch_corp_divisions_map_async(
    session: aiohttp.ClientSession,
    corp_id: int,
    access_token: str,
    *,
    granted_scopes: set[str] | None = None,
    warnings_out: list[str] | None = None,
) -> dict[str, str]:
    """解析军团 `CorpSAG1`~`CorpSAG7` 自定义分部名称；缺权限或失败时记录告警并返回默认中文名。"""
    defaults = {f"CorpSAG{i}": f"分部 {i}" for i in range(1, 8)}
    if granted_scopes is not None and "esi-corporations.read_divisions.v1" not in granted_scopes:
        msg = "当前授权缺少 esi-corporations.read_divisions.v1 权限，军团分部使用默认名称"
        log.warning("军团 %s %s", corp_id, msg)
        if warnings_out is not None:
            warnings_out.append(msg)
        return defaults
    headers = {"Authorization": f"Bearer {access_token}"}
    try:
        async with session.get(f"{ESI_BASE}/corporations/{int(corp_id)}/divisions/", headers=headers) as resp:
            if resp.status != 200:
                msg = f"读取军团分部名称失败（HTTP {resp.status}），已使用默认分部名称"
                log.warning("军团 %s %s", corp_id, msg)
                if warnings_out is not None:
                    warnings_out.append(msg)
                return defaults
            data = await resp.json()
            for entry in (data or {}).get("hangar") or []:
                div = int(entry.get("division") or 0)
                name = str(entry.get("name") or "").strip()
                if 1 <= div <= 7 and name:
                    defaults[f"CorpSAG{div}"] = name
    except Exception as exc:
        msg = f"读取军团分部名称异常（{exc}），已使用默认分部名称"
        log.warning("读取军团分部名称失败 corp_id=%s", corp_id, exc_info=True)
        if warnings_out is not None:
            warnings_out.append(msg)
    return defaults


async def _fetch_esi_resource_async(
    *,
    kind: str,
    is_corp: bool,
    character_id: int | None = None,
) -> dict[str, Any]:
    row = _resolve_target_token_row(character_id)
    if row is None:
        return {
            "ok": False,
            "error_code": "not_authorized",
            "error": "尚未绑定任何 ESI 角色，请先在人物设置中完成授权。",
        }
    cid = int(row["character_id"])
    try:
        access_token, cid, char_name = await get_valid_access_token(cid)
    except EsiAuthRevoked:
        return {"ok": False, "error_code": "auth_revoked", "error": "ESI 授权已失效，请重新授权角色。"}
    except Exception as exc:
        log.debug("获取有效授权令牌失败 character_id=%s kind=%s: %s", cid, kind, exc)
        return {"ok": False, "error_code": "not_authorized", "error": f"获取有效授权令牌失败: {exc}"}

    granted = _extract_granted_scopes(access_token)
    warnings: list[str] = []
    async with aiohttp.ClientSession(timeout=_TIMEOUT) as session:
        corp_id = 0
        divisions: dict[str, str] = {}
        if is_corp:
            corp_id = await _fetch_character_corp_id_async(session, cid)
            if corp_id <= 0:
                return {"ok": False, "error_code": "corp_not_found", "error": "无法解析角色所属军团 ID。"}
            divisions = await _fetch_corp_divisions_map_async(
                session,
                corp_id,
                access_token,
                granted_scopes=granted,
                warnings_out=warnings,
            )

        if kind == "assets":
            if is_corp:
                url = f"{ESI_BASE}/corporations/{corp_id}/assets/"
                req_scope, req_role, label = "esi-assets.read_corporation_assets.v1", "Director", "军团资产"
            else:
                url = f"{ESI_BASE}/characters/{cid}/assets/"
                req_scope, req_role, label = "esi-assets.read_assets.v1", "", "个人资产"
        elif kind == "blueprints":
            if is_corp:
                url = f"{ESI_BASE}/corporations/{corp_id}/blueprints/"
                req_scope, req_role, label = "esi-corporations.read_blueprints.v1", "Director", "军团蓝图"
            else:
                url = f"{ESI_BASE}/characters/{cid}/blueprints/"
                req_scope, req_role, label = "esi-characters.read_blueprints.v1", "", "个人蓝图"
        elif kind == "jobs":
            if is_corp:
                url = f"{ESI_BASE}/corporations/{corp_id}/industry/jobs/?include_completed=false"
                req_scope, req_role, label = (
                    "esi-industry.read_corporation_jobs.v1",
                    "Factory Manager / Director",
                    "军团工业产线",
                )
            else:
                url = f"{ESI_BASE}/characters/{cid}/industry/jobs/?include_completed=false"
                req_scope, req_role, label = "esi-industry.read_character_jobs.v1", "", "个人工业产线"
        elif kind == "contracts":
            if is_corp:
                return {"ok": False, "error_code": "invalid_kind", "error": "暂不支持通过此入口拉取军团合同"}
            url = f"{ESI_BASE}/characters/{cid}/contracts/"
            req_scope, req_role, label = "esi-contracts.read_character_contracts.v1", "", "个人合同"
        else:
            return {"ok": False, "error_code": "invalid_kind", "error": f"不支持的 ESI 资源类型: {kind}"}

        items, err = await _get_paged_json_async(
            session,
            url,
            access_token,
            required_scope=req_scope,
            required_role=req_role,
            label=label,
            granted_scopes=granted,
        )
        if err is not None:
            err["character_id"] = cid
            err["character_name"] = char_name
            if corp_id:
                err["corporation_id"] = corp_id
            return err

    result: dict[str, Any] = {
        "ok": True,
        "character_id": cid,
        "character_name": char_name,
        "corporation_id": corp_id or None,
        "divisions": divisions,
        "items": items,
        "count": len(items),
    }
    if warnings:
        result["warnings"] = warnings
        result["divisions_warning"] = warnings[0]
    return result


def _run_esi_fetch_sync(*, kind: str, is_corp: bool, character_id: int | None = None) -> dict[str, Any]:
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_fetch_esi_resource_async(kind=kind, is_corp=is_corp, character_id=character_id))
    finally:
        loop.close()
        try:
            get_db().close_thread_connections()
        except Exception:
            log.debug("ESI 拉取回收线程 DB 连接失败", exc_info=True)


def fetch_personal_assets(character_id: int | None = None) -> dict[str, Any]:
    """拉取个人仓库资产（并发分页），403 时返回结构化中文错误。"""
    return _run_esi_fetch_sync(kind="assets", is_corp=False, character_id=character_id)


def fetch_corp_assets(character_id: int | None = None) -> dict[str, Any]:
    """拉取军团仓库资产并解析 `CorpSAG1`~`CorpSAG7` 自定义分部名称。"""
    return _run_esi_fetch_sync(kind="assets", is_corp=True, character_id=character_id)


def fetch_personal_blueprints(character_id: int | None = None) -> dict[str, Any]:
    """拉取个人蓝图库（并发分页），403 时返回结构化中文错误。"""
    return _run_esi_fetch_sync(kind="blueprints", is_corp=False, character_id=character_id)


def fetch_corp_blueprints(character_id: int | None = None) -> dict[str, Any]:
    """拉取军团蓝图库并解析分部名称，403 时区分缺少 Scope 与缺少 Director 权限。"""
    return _run_esi_fetch_sync(kind="blueprints", is_corp=True, character_id=character_id)


def fetch_corp_industry_jobs(character_id: int | None = None) -> dict[str, Any]:
    """拉取军团工业产线作业，403 时区分缺少 Scope 与缺少 Factory Manager / Director 权限。"""
    return _run_esi_fetch_sync(kind="jobs", is_corp=True, character_id=character_id)


def fetch_personal_industry_jobs(character_id: int | None = None) -> dict[str, Any]:
    """拉取个人工业产线作业（`include_completed=false`），403 时返回结构化中文错误。"""
    return _run_esi_fetch_sync(kind="jobs", is_corp=False, character_id=character_id)


def fetch_character_contracts(character_id: int | None = None) -> dict[str, Any]:
    """拉取角色个人合同列表（并发分页），403 时返回结构化中文错误。"""
    return _run_esi_fetch_sync(kind="contracts", is_corp=False, character_id=character_id)


def _format_remaining_zh(seconds: int) -> str:
    sec = max(0, int(seconds))
    if sec <= 0:
        return "即将完成"
    days, rem = divmod(sec, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    parts: list[str] = []
    if days > 0:
        parts.append(f"{days}天")
    if hours > 0:
        parts.append(f"{hours}小时")
    if days == 0 and minutes > 0:
        parts.append(f"{minutes}分钟")
    return "".join(parts) if parts else "不足1分钟"


def _parse_iso_utc(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
    except ValueError:
        return None


async def _fetch_character_skillqueue_async(character_id: int | None = None) -> dict[str, Any]:
    row = _resolve_target_token_row(character_id)
    if row is None:
        return {
            "ok": False,
            "error_code": "not_authorized",
            "error": "尚未绑定任何 ESI 角色，请先在人物设置中完成授权。",
        }
    cid = int(row["character_id"])
    try:
        access_token, cid, char_name = await get_valid_access_token(cid)
    except EsiAuthRevoked:
        return {"ok": False, "error_code": "auth_revoked", "error": "ESI 授权已失效，请重新授权角色。"}
    except Exception as exc:
        log.debug("获取有效授权令牌失败 cid=%s: %s", cid, exc, exc_info=True)
        return {"ok": False, "error_code": "not_authorized", "error": f"获取有效授权令牌失败: {exc}"}

    granted = _extract_granted_scopes(access_token)
    url = f"{ESI_BASE}/characters/{cid}/skillqueue/"
    async with aiohttp.ClientSession(timeout=_TIMEOUT) as session:
        headers = {"Authorization": f"Bearer {access_token}"}
        try:
            async with session.get(url, headers=headers) as resp:
                if resp.status == 401:
                    return {
                        "ok": False,
                        "character_id": cid,
                        "character_name": char_name,
                        "error_code": "auth_revoked",
                        "error": "ESI 授权已失效，请重新授权角色。",
                    }
                if resp.status == 403:
                    code, msg = _format_403_error(
                        required_scope="esi-skills.read_skillqueue.v1",
                        required_role="",
                        granted_scopes=granted,
                        label="技能队列",
                    )
                    return {
                        "ok": False,
                        "character_id": cid,
                        "character_name": char_name,
                        "error_code": code,
                        "error": msg,
                    }
                if resp.status != 200:
                    body = await resp.text()
                    return {
                        "ok": False,
                        "character_id": cid,
                        "character_name": char_name,
                        "error_code": "esi_error",
                        "error": f"拉取技能队列失败（HTTP {resp.status}）: {body[:160]}",
                    }
                raw_data = await resp.json()
        except (TimeoutError, aiohttp.ClientError) as exc:
            return {
                "ok": False,
                "character_id": cid,
                "character_name": char_name,
                "error_code": "network_error",
                "error": f"拉取技能队列网络失败: {exc}",
            }

    queue = [e for e in (raw_data or []) if isinstance(e, dict)] if isinstance(raw_data, list) else []

    def _queue_pos(e: dict[str, Any]) -> int:
        qp = e.get("queue_position")
        return int(qp) if qp is not None else 999999

    queue.sort(key=_queue_pos)
    now_dt = datetime.now(UTC)

    active_entries: list[dict[str, Any]] = []
    for entry in queue:
        fin_dt = _parse_iso_utc(entry.get("finish_date"))
        if fin_dt is not None and fin_dt <= now_dt:
            continue
        active_entries.append(entry)

    queue_count = len(active_entries)
    current = next((e for e in active_entries if _parse_iso_utc(e.get("start_date")) is not None), None)
    if current is None and active_entries:
        current = active_entries[0]

    if current is None:
        return {
            "ok": True,
            "character_id": cid,
            "character_name": char_name,
            "training": False,
            "skill_id": 0,
            "skill_name": "",
            "finished_level": 0,
            "finish_date": None,
            "progress_pct": 0.0,
            "remaining_seconds": 0,
            "remaining_text": "队列空闲",
            "queue_count": 0,
        }

    skill_id = int(current.get("skill_id") or 0)
    names = _resolve_skill_names([skill_id]) if skill_id > 0 else {}
    skill_name = str(names.get(skill_id) or skill_id)
    finished_level = int(current.get("finished_level") or 0)
    start_dt = _parse_iso_utc(current.get("start_date"))
    finish_dt = _parse_iso_utc(current.get("finish_date"))
    finish_iso = str(current.get("finish_date") or "") or None

    progress_pct = 0.0
    remaining_seconds = 0
    if start_dt is not None and finish_dt is not None and finish_dt > start_dt:
        total_s = (finish_dt - start_dt).total_seconds()
        elapsed_s = max(0.0, (now_dt - start_dt).total_seconds())
        progress_pct = round(min(100.0, (elapsed_s / total_s) * 100.0), 1)
    if finish_dt is not None:
        remaining_seconds = max(0, int((finish_dt - now_dt).total_seconds()))

    return {
        "ok": True,
        "character_id": cid,
        "character_name": char_name,
        "training": True,
        "skill_id": skill_id,
        "skill_name": skill_name,
        "finished_level": finished_level,
        "finish_date": finish_iso,
        "progress_pct": progress_pct,
        "remaining_seconds": remaining_seconds,
        "remaining_text": _format_remaining_zh(remaining_seconds),
        "queue_count": queue_count,
    }


def fetch_character_skillqueue(character_id: int | None = None) -> dict[str, Any]:
    """拉取并解析角色当前技能训练队列（当前训练技能、进度百分比、剩余时间与队列数）。"""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_fetch_character_skillqueue_async(character_id))
    finally:
        loop.close()
        try:
            get_db().close_thread_connections()
        except Exception:
            log.debug("ESI 技能队列拉取回收线程 DB 连接失败", exc_info=True)
