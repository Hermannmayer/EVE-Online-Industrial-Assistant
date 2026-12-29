"""ESI 资产、蓝图、工业产线、个人合同、技能队列与军团信息拉取服务。"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from typing import Any

import aiohttp

from core.logger import log

from .esi_oauth_scopes import _TIMEOUT, EsiAuthRevoked, EsiScopeMissing, _format_403_error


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


def _resolve_target_token_row(character_id: int | None = None) -> dict[str, Any] | None:
    from . import esi_oauth_service as _svc

    if character_id is not None and int(character_id) > 0:
        return _svc.load_token_row_by_id(int(character_id))
    rows = _svc.list_token_rows()
    return rows[0] if rows else None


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

    from services.esi.client import GLOBAL_ESI_LIMITER

    async def _fetch_page(page: int) -> tuple[int, list[dict[str, Any]], int, str]:
        page_url = f"{url}{sep}page={page}"
        for attempt in range(3):
            try:
                await GLOBAL_ESI_LIMITER.acquire()
                async with session.get(page_url, headers=headers) as resp:
                    err_rem = resp.headers.get("X-ESI-Error-Limit-Remain")
                    if err_rem and str(err_rem).isdigit() and int(err_rem) <= 5:
                        err_rst = resp.headers.get("X-ESI-Error-Limit-Reset")
                        try:
                            await asyncio.sleep(min(max(float(err_rst or 1.0), 0.5), 15.0))
                        except (TypeError, ValueError):
                            await asyncio.sleep(1.0)
                    if resp.status == 200:
                        try:
                            data = await resp.json(content_type=None)
                        except (ValueError, aiohttp.ContentTypeError) as exc:
                            return 0, [], 1, f"JSON 解码失败: {exc}"
                        pages = (
                            int(resp.headers.get("X-Pages") or "1")
                            if str(resp.headers.get("X-Pages") or "").isdigit()
                            else 1
                        )
                        items = [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []
                        return 200, items, pages, ""
                    if resp.status in (401, 403):
                        return resp.status, [], 1, await resp.text()
                    if resp.status in (420, 429, 500, 502, 503, 504) and attempt < 2:
                        retry_hdr = resp.headers.get("Retry-After") or resp.headers.get("X-ESI-Error-Limit-Reset")
                        try:
                            delay = min(max(float(retry_hdr), 0.5), 30.0) if retry_hdr else float(min(2**attempt, 4))
                        except (TypeError, ValueError):
                            delay = float(min(2**attempt, 4))
                        await asyncio.sleep(delay)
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
    from services.esi.client import GLOBAL_ESI_LIMITER

    from . import esi_oauth_service as _svc

    try:
        await GLOBAL_ESI_LIMITER.acquire()
        async with session.get(f"{_svc.ESI_BASE}/characters/{int(char_id)}/") as resp:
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
    from . import esi_oauth_service as _svc

    defaults = {f"CorpSAG{i}": f"分部 {i}" for i in range(1, 8)}
    if granted_scopes is not None and "esi-corporations.read_divisions.v1" not in granted_scopes:
        msg = "当前授权缺少 esi-corporations.read_divisions.v1 权限，军团分部使用默认名称"
        log.warning("军团 %s %s", corp_id, msg)
        if warnings_out is not None:
            warnings_out.append(msg)
        return defaults
    from services.esi.client import GLOBAL_ESI_LIMITER

    headers = {"Authorization": f"Bearer {access_token}"}
    try:
        await GLOBAL_ESI_LIMITER.acquire()
        async with session.get(f"{_svc.ESI_BASE}/corporations/{int(corp_id)}/divisions/", headers=headers) as resp:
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
    from . import esi_oauth_service as _svc

    row = _resolve_target_token_row(character_id)
    if row is None:
        return {
            "ok": False,
            "error_code": "not_authorized",
            "error": "尚未绑定任何 ESI 角色，请先在人物设置中完成授权。",
        }
    cid = int(row["character_id"])
    try:
        access_token, cid, char_name = await _svc.get_valid_access_token(cid)
    except EsiAuthRevoked:
        return {"ok": False, "error_code": "auth_revoked", "error": "ESI 授权已失效，请重新授权角色。"}
    except Exception as exc:
        log.debug("获取有效授权令牌失败 character_id=%s kind=%s: %s", cid, kind, exc)
        return {"ok": False, "error_code": "not_authorized", "error": f"获取有效授权令牌失败: {exc}"}

    granted = _svc._extract_granted_scopes(access_token)
    warnings: list[str] = []
    base = _svc.ESI_BASE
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
                url = f"{base}/corporations/{corp_id}/assets/"
                req_scope, req_role, label = "esi-assets.read_corporation_assets.v1", "Director", "军团资产"
            else:
                url = f"{base}/characters/{cid}/assets/"
                req_scope, req_role, label = "esi-assets.read_assets.v1", "", "个人资产"
        elif kind == "blueprints":
            if is_corp:
                url = f"{base}/corporations/{corp_id}/blueprints/"
                req_scope, req_role, label = "esi-corporations.read_blueprints.v1", "Director", "军团蓝图"
            else:
                url = f"{base}/characters/{cid}/blueprints/"
                req_scope, req_role, label = "esi-characters.read_blueprints.v1", "", "个人蓝图"
        elif kind == "jobs":
            if is_corp:
                url = f"{base}/corporations/{corp_id}/industry/jobs/?include_completed=false"
                req_scope, req_role, label = (
                    "esi-industry.read_corporation_jobs.v1",
                    "Factory Manager / Director",
                    "军团工业产线",
                )
            else:
                url = f"{base}/characters/{cid}/industry/jobs/?include_completed=false"
                req_scope, req_role, label = "esi-industry.read_character_jobs.v1", "", "个人工业产线"
        elif kind == "contracts":
            if is_corp:
                return {"ok": False, "error_code": "invalid_kind", "error": "暂不支持通过此入口拉取军团合同"}
            url = f"{base}/characters/{cid}/contracts/"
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
    from . import esi_oauth_service as _svc

    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_fetch_esi_resource_async(kind=kind, is_corp=is_corp, character_id=character_id))
    finally:
        loop.close()
        try:
            _svc.get_db().close_thread_connections()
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


_STRUCT_NAME_CACHE: dict[int, tuple[float, str]] = {}
_STRUCT_CACHE_TTL_OK = 3600.0
_STRUCT_CACHE_TTL_NEG = 600.0
_CORP_ROLES_CACHE: dict[int, tuple[float, list[str]]] = {}
_CORP_ROLES_TTL = 600.0


def invalidate_esi_meta_caches() -> None:
    """清理玩家建筑名缓存与角色军团职务缓存。"""
    _STRUCT_NAME_CACHE.clear()
    _CORP_ROLES_CACHE.clear()


def fetch_character_corp_roles(character_id: int | None = None) -> dict[str, Any]:
    """读取角色军团职务列表（带 10 分钟缓存），缺 Scope 或失败时返回 `roles=[]` 不阻断主流程。"""
    import time

    from . import esi_oauth_service as _svc

    row = _resolve_target_token_row(character_id)
    if row is None:
        return {"ok": False, "character_id": character_id, "roles": []}
    cid = int(row["character_id"])
    now = time.monotonic()
    cached = _CORP_ROLES_CACHE.get(cid)
    if cached and now - cached[0] < _CORP_ROLES_TTL:
        return {"ok": True, "character_id": cid, "roles": list(cached[1])}

    async def _run() -> list[str]:
        from services.esi.client import APIClient

        char_name = str(row.get("character_name") or cid)
        async with APIClient(timeout=15) as client:
            access, _resolved_cid, _resolved_name = await _svc._obtain_token(
                client, char_name, force_browser=False, allow_browser=False
            )
            data = await _get_json(
                client,
                f"{_svc.ESI_BASE.rstrip('/')}/characters/{cid}/roles/",
                access,
                scope_hint="军团职务",
            )
            if isinstance(data, dict):
                return [str(r) for r in (data.get("roles") or []) if r]
            return []

    loop = asyncio.new_event_loop()
    try:
        roles = loop.run_until_complete(_run())
        _CORP_ROLES_CACHE[cid] = (now, roles)
        return {"ok": True, "character_id": cid, "roles": list(roles)}
    except Exception:
        log.debug("读取角色军团职务失败（可能未授权 read_corporation_roles）cid=%s", cid, exc_info=True)
        return {"ok": False, "character_id": cid, "roles": []}
    finally:
        loop.close()


def resolve_structure_names(character_id: int | None, structure_ids: set[int]) -> dict[int, str]:
    """批量解析玩家建筑名称（带正缓存 1h / 负缓存 10m），无权限时静默跳过。"""
    import time

    from . import esi_oauth_service as _svc

    now = time.monotonic()
    out: dict[int, str] = {}
    pending: list[int] = []
    for raw_sid in sorted(structure_ids):
        sid = int(raw_sid)
        if sid < 1_000_000_000_000:
            continue
        cached = _STRUCT_NAME_CACHE.get(sid)
        if cached:
            ts, nm = cached
            ttl = _STRUCT_CACHE_TTL_OK if nm else _STRUCT_CACHE_TTL_NEG
            if now - ts < ttl:
                if nm:
                    out[sid] = nm
                continue
        pending.append(sid)
    if not pending:
        return out
    row = _resolve_target_token_row(character_id)
    if row is None:
        return out
    cid = int(row["character_id"])
    char_name = str(row.get("character_name") or cid)
    pending = pending[:20]

    async def _run() -> dict[int, str]:
        from services.esi.client import APIClient

        fetched: dict[int, str] = {}
        base = _svc.ESI_BASE.rstrip("/")
        async with APIClient(timeout=15) as client:
            access, _resolved_cid, _resolved_name = await _svc._obtain_token(
                client, char_name, force_browser=False, allow_browser=False
            )
            for sid in pending:
                try:
                    data = await _get_json(
                        client,
                        f"{base}/universe/structures/{sid}/",
                        access,
                        scope_hint="玩家建筑",
                    )
                    nm = str((data or {}).get("name") or "").strip() if isinstance(data, dict) else ""
                    if nm:
                        fetched[sid] = nm
                        _STRUCT_NAME_CACHE[sid] = (now, nm)
                    else:
                        _STRUCT_NAME_CACHE[sid] = (now, "")
                except Exception:
                    _STRUCT_NAME_CACHE[sid] = (now, "")
        return fetched

    loop = asyncio.new_event_loop()
    try:
        out.update(loop.run_until_complete(_run()))
    except Exception:
        log.debug("批量解析玩家建筑名称跳过 cid=%s", cid, exc_info=True)
    finally:
        loop.close()
    return out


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
    from . import esi_oauth_service as _svc

    row = _resolve_target_token_row(character_id)
    if row is None:
        return {
            "ok": False,
            "error_code": "not_authorized",
            "error": "尚未绑定任何 ESI 角色，请先在人物设置中完成授权。",
        }
    cid = int(row["character_id"])
    try:
        access_token, cid, char_name = await _svc.get_valid_access_token(cid)
    except EsiAuthRevoked:
        return {"ok": False, "error_code": "auth_revoked", "error": "ESI 授权已失效，请重新授权角色。"}
    except Exception as exc:
        log.debug("获取有效授权令牌失败 cid=%s: %s", cid, exc, exc_info=True)
        return {"ok": False, "error_code": "not_authorized", "error": f"获取有效授权令牌失败: {exc}"}

    granted = _svc._extract_granted_scopes(access_token)
    url = f"{_svc.ESI_BASE}/characters/{cid}/skillqueue/"
    from services.esi.client import GLOBAL_ESI_LIMITER

    async with aiohttp.ClientSession(timeout=_TIMEOUT) as session:
        headers = {"Authorization": f"Bearer {access_token}"}
        try:
            await GLOBAL_ESI_LIMITER.acquire()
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
    names = _svc._resolve_skill_names([skill_id]) if skill_id > 0 else {}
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
    from . import esi_oauth_service as _svc

    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_fetch_character_skillqueue_async(character_id))
    finally:
        loop.close()
        try:
            _svc.get_db().close_thread_connections()
        except Exception:
            log.debug("ESI 技能队列拉取回收线程 DB 连接失败", exc_info=True)
