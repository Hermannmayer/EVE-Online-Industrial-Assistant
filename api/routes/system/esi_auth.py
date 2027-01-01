"""ESI 认证角色导入路由。"""

from __future__ import annotations

import math
import threading
import time
import urllib.error
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException

from core.char_settings_common import ALL_SKILLS, merge_esi_skill_levels, union_skill_levels
from core.char_settings_common import (
    TRADE_HUBS as CHAR_TRADE_HUBS,
)
from core.logger import log
from services.ai.ai_settings import secret_storage_mode
from services.esi import char_config_resolver, esi_oauth_service
from services.esi.implant_loader import load_implants
from services.infra.event_bus import EVENT_CHAR_CONFIG_CHANGED, get_event_bus

from .._i18n_text import text as t
from .common import _CHAR_CONFIG_LOCK

router = APIRouter()
_ESI_EXPECTED_ERRORS = (RuntimeError, ValueError, OSError, urllib.error.URLError, TimeoutError)
_AUTH_JOBS_LOCK = threading.Lock()
_AUTH_JOBS: dict[str, dict[str, Any]] = {}
_AUTH_JOB_TTL_S = 600.0


def _prune_auth_jobs_locked() -> None:
    now = time.monotonic()
    stale = [
        jid
        for jid, job in _AUTH_JOBS.items()
        if job["state"] not in {"running"} and now - float(job.get("_updated_mono") or now) > _AUTH_JOB_TTL_S
    ]
    for jid in stale:
        _AUTH_JOBS.pop(jid, None)


def _format_esi_error(exc: Exception) -> str:
    msg = str(exc or "").strip()
    low = msg.lower()
    if "invalid_scope" in low:
        return t(
            f"授权失败：CCP 应用未开通所选权限（invalid_scope）。请仅勾选核心 5 项权限，或在自定义 Client ID 的 CCP 开发者后台勾选对应 Scope。详情：{msg}",
            f"Authorization failed: selected scope is not enabled in the CCP app (invalid_scope). Use the 5 core scopes or enable the scope in your custom CCP developer app. Details: {msg}",
        )
    if "8721" in msg or "被占用" in msg or "address already in use" in low:
        return t(
            "回调端口 8721 被占用，请先取消上一个授权任务或关闭占用 8721 端口的程序后重试。",
            "Callback port 8721 is already in use. Cancel any previous authorization job or close the process using port 8721 and retry.",
        )
    if "已取消" in msg or "cancel" in low:
        return t("已取消授权。", "Authorization cancelled.")
    if "超时" in msg or "timeout" in low:
        return t(
            "授权等待超时（未收到浏览器回调），请确认浏览器已完成登录并点击同意。",
            "Authorization timed out waiting for the browser callback. Please complete sign-in in your browser and try again.",
        )
    return msg or t("ESI 授权失败，请重试", "ESI authorization failed; please retry")


def _snapshot_auth_job(job: dict[str, Any]) -> dict[str, Any]:
    return {
        "job_id": job["job_id"],
        "state": job["state"],
        "stage": job["stage"],
        "character_name": job.get("character_name") or "",
        "character_id": job.get("character_id"),
        "token_saved": bool(job.get("token_saved", False)),
        "skills_synced": bool(job.get("skills_synced", False)),
        "skills_error": job.get("skills_error") or "",
        "error": job.get("error") or "",
        "note": job.get("note") or "",
        "account": job.get("account"),
    }


def _update_auth_job(job_id: str, **fields: Any) -> None:
    with _AUTH_JOBS_LOCK:
        job = _AUTH_JOBS.get(job_id)
        if job is not None:
            job.update(fields)
            job["_updated_mono"] = time.monotonic()


def _resolve_esi_lookup_name(target_name: str | None) -> str | None:
    """将本地显示昵称（如 `"1"`）解析为 `esi_tokens` 中对应的真实 ESI 角色名。"""
    raw = str(target_name or "").strip()
    if not raw:
        return None
    try:
        all_data = char_config_resolver.load_all_data() or {}
        chars = all_data.get("characters") or {}
        entry = chars.get(raw) if isinstance(chars, dict) else None
        if isinstance(entry, dict):
            esi_name = str(entry.get("esi_name") or "").strip()
            if esi_name:
                return esi_name
            raw_cid = entry.get("esi_character_id")
            if raw_cid not in (None, "", 0):
                target_cid = int(raw_cid)
                for row in esi_oauth_service.list_token_rows():
                    if int(row.get("character_id") or 0) == target_cid:
                        cname = str(row.get("character_name") or "").strip()
                        if cname:
                            return cname
    except Exception:
        log.debug("解析本地昵称到 ESI 角色名失败 target=%s", raw, exc_info=True)
    return raw


def _preserve_existing_scopes(lookup_name: str | None, scopes: list[str] | None) -> list[str] | None:
    """未显式传入 `scopes` 且角色已有扩展授权时，自动沿用现有权限并集，防止重授权静默降级。"""
    if scopes is not None or not lookup_name:
        return scopes
    try:
        target_low = lookup_name.strip().lower()
        for acc in esi_oauth_service.list_esi_auth_status():
            if str(acc.get("character_name") or "").strip().lower() == target_low:
                granted = [str(s).strip() for s in (acc.get("granted_scopes") or []) if str(s).strip()]
                if granted:
                    return list(dict.fromkeys([*esi_oauth_service.CORE_SCOPES, *granted]))
    except Exception:
        log.debug("读取角色既有 granted_scopes 失败 target=%s", lookup_name, exc_info=True)
    return None


def _run_authorize_job(
    job_id: str,
    target_name: str | None,
    scopes: list[str] | None,
    import_skills: bool,
    cancel_event: threading.Event,
) -> None:
    def _on_stage(stage: str) -> None:
        if not cancel_event.is_set():
            _update_auth_job(job_id, stage=stage)

    lookup_name = _resolve_esi_lookup_name(target_name)
    eff_scopes = _preserve_existing_scopes(lookup_name, scopes)
    try:
        if import_skills:
            esi_payload = esi_oauth_service.import_character_esi_payload(
                character_name=lookup_name,
                force_browser=True,
                requested_scopes=eff_scopes,
                cancel_event=cancel_event,
                on_stage=_on_stage,
                decouple_skills=True,
            )
            cid = int(esi_payload.get("character_id") or 0)
            esi_name = str(esi_payload.get("character_name") or target_name or "")
            accounts = esi_oauth_service.list_esi_auth_status()
            account = next((a for a in accounts if int(a["character_id"]) == cid), None)
            skills_synced = bool(esi_payload.get("skills_synced", True))
            skills_error = str(esi_payload.get("skills_error") or "")
            if not skills_synced:
                note = t(
                    f"已完成「{esi_name}」授权并保存令牌，但技能同步失败：{skills_error}（可稍后点击刷新重试）。",
                    f'Saved token for "{esi_name}", but syncing skills failed: {skills_error} (you can refresh later).',
                )
                _update_auth_job(
                    job_id,
                    state="partial",
                    stage="partial",
                    character_id=cid or None,
                    character_name=esi_name,
                    token_saved=True,
                    skills_synced=False,
                    skills_error=skills_error,
                    note=note,
                    account=account,
                )
                return
            result = _persist_esi_character(esi_payload, target_name)
            _update_auth_job(
                job_id,
                state="done",
                stage="done",
                character_id=cid or None,
                character_name=str(result.get("character_name") or esi_name),
                token_saved=True,
                skills_synced=True,
                skills_error="",
                note=str(result.get("note") or ""),
                account=account,
            )
            return

        account = esi_oauth_service.authorize_character_scopes(
            character_name=lookup_name,
            scopes=eff_scopes,
            force_browser=True,
            cancel_event=cancel_event,
            on_stage=_on_stage,
        )
        _update_auth_job(
            job_id,
            state="done",
            stage="done",
            character_id=int(account["character_id"]),
            character_name=str(account["character_name"]),
            token_saved=True,
            skills_synced=False,
            note=t(
                f"已完成「{account['character_name']}」授权并保存令牌。",
                f'Authorized "{account["character_name"]}" and saved token.',
            ),
            account=account,
        )
    except _ESI_EXPECTED_ERRORS as exc:
        if cancel_event.is_set() or "已取消" in str(exc):
            _update_auth_job(job_id, state="cancelled", stage="cancelled", error=_format_esi_error(exc))
        else:
            log.warning("异步 ESI 授权失败 job=%s target=%s scopes=%s: %s", job_id, target_name, scopes, exc)
            _update_auth_job(job_id, state="error", stage="error", error=_format_esi_error(exc))


def _new_character_dict() -> dict[str, Any]:
    default_market = {hub_key: {"faction_standing": 5.0, "corp_standing": 5.0} for hub_key, *_ in CHAR_TRADE_HUBS}
    return {
        "skills": {},
        "implants": [None, None, None],
        "market": {k: dict(v) for k, v in default_market.items()},
    }


def _implants_to_three_slots(type_ids: list[int]) -> tuple[list[int | None], list[int]]:
    catalog = {int(imp["type_id"]): str(imp["slot"]) for imp in load_implants()}
    by_slot: dict[str, int] = {}
    unknown: list[int] = []
    for tid in type_ids:
        slot = catalog.get(int(tid))
        if slot is None:
            unknown.append(int(tid))
        else:
            by_slot.setdefault(slot, int(tid))
    return [by_slot.get(key) for key in ("A", "B", "C")], unknown


def _parse_scopes(raw: Any) -> list[str] | None:
    if isinstance(raw, list | tuple):
        return [str(s) for s in raw if isinstance(s, str)]
    return None


def _parse_character_id(payload: dict[str, Any]) -> int:
    raw = payload.get("character_id")
    if isinstance(raw, bool):
        raise HTTPException(status_code=400, detail=t("character_id 无效", "Invalid character_id"))
    try:
        cid = int(raw or 0)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=t("character_id 无效", "Invalid character_id")) from exc
    if cid <= 0:
        raise HTTPException(status_code=400, detail=t("character_id 必须为正整数", "character_id must be positive"))
    return cid


def _persist_esi_character(esi_payload: dict[str, Any], target_name: str | None) -> dict[str, Any]:
    char_name = str(esi_payload.get("character_name") or "").strip()
    if not char_name:
        raise HTTPException(
            status_code=502, detail=t("ESI 未返回有效角色名称", "ESI did not return a valid character name")
        )
    raw_cid = esi_payload.get("character_id")
    esi_cid = 0
    if isinstance(raw_cid, int) and not isinstance(raw_cid, bool) and raw_cid > 0:
        esi_cid = raw_cid
    elif isinstance(raw_cid, float) and math.isfinite(raw_cid) and raw_cid > 0:
        esi_cid = int(raw_cid)

    esi_skills = {str(k): int(v or 0) for k, v in dict(esi_payload.get("skills") or {}).items()}
    with _CHAR_CONFIG_LOCK:
        all_data = dict(char_config_resolver.load_all_data() or {})
        characters = dict(all_data.get("characters") or {})

        # 优先按 esi_character_id 或 esi_name 匹配已有显示名，避免软件内改名后重复新建人物
        matched_key: str | None = None
        for key, val in characters.items():
            if not isinstance(val, dict):
                continue
            if esi_cid and int(val.get("esi_character_id") or 0) == esi_cid:
                matched_key = key
                break
            if str(val.get("esi_name") or "").strip() == char_name:
                matched_key = key
                break
        if matched_key is None and char_name in characters:
            matched_key = char_name
        if matched_key is None and target_name and target_name in characters:
            matched_key = target_name

        if matched_key is not None and isinstance(characters.get(matched_key), dict):
            display_key = matched_key
            entry = dict(characters[display_key])
            old_skills = dict(entry.get("skills") or {})
            merged = merge_esi_skill_levels(old_skills, esi_skills, ALL_SKILLS)
            entry["skills"] = merged
            matched = sum(1 for name in merged if name in esi_skills)
            note = t(
                f"已更新「{display_key}」：{matched}/{len(merged)} 个技能拿到等级",
                f'Updated "{display_key}": levels received for {matched}/{len(merged)} skills',
            )
        else:
            display_key = char_name
            entry = _new_character_dict()
            skills_map = union_skill_levels(characters, esi_skills, ALL_SKILLS)
            entry["skills"] = skills_map
            matched = sum(1 for name in skills_map if name in esi_skills)
            note = t(
                f"已添加角色「{display_key}」：{matched}/{len(skills_map)} 个技能拿到等级",
                f'Added character "{display_key}": levels received for {matched}/{len(skills_map)} skills',
            )

        entry["esi_name"] = char_name
        if esi_cid:
            entry["esi_character_id"] = esi_cid

        raw_implants = [int(t_id) for t_id in (esi_payload.get("implants") or [])]
        slots, unknown = _implants_to_three_slots(raw_implants)
        if any(slot is not None for slot in slots):
            entry["implants"] = slots
        implant_count = sum(1 for slot in slots if slot is not None)
        note += t(f"；{implant_count} 个增效体", f"; {implant_count} implants")
        if unknown:
            note += t(
                f"（{len(unknown)} 个不属于本应用可选的工业增效体，已忽略）",
                f" ({len(unknown)} industrial implants not offered by this app were ignored)",
            )

        characters[display_key] = entry
        all_data["characters"] = characters
        all_data["current"] = display_key
        char_config_resolver.save_all_data(all_data)
    get_event_bus().publish(EVENT_CHAR_CONFIG_CHANGED, {"source": "esi", "character_name": display_key})

    return {
        "ok": True,
        "character_id": esi_cid or None,
        "character_name": display_key,
        "esi_name": char_name,
        "note": note,
        "current": display_key,
        "names": list(characters.keys()),
        "data": all_data,
    }


@router.post("/characters/esi-import")
def import_character_from_esi(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """从 ESI OAuth 导入或刷新单个角色的技能与三槽增效体并持久化。"""
    body = payload if isinstance(payload, dict) else {}
    target_name = str(body.get("character_name") or "").strip() or None
    lookup_name = _resolve_esi_lookup_name(target_name)
    force_browser = bool(body.get("force_browser", False))
    raw_scopes = _parse_scopes(body.get("scopes"))
    scopes = _preserve_existing_scopes(lookup_name, raw_scopes) if force_browser else raw_scopes

    try:
        esi_payload = esi_oauth_service.import_character_esi_payload(
            character_name=lookup_name,
            force_browser=force_browser,
            requested_scopes=scopes,
        )
    except _ESI_EXPECTED_ERRORS as exc:
        log.warning("ESI 角色导入失败 target=%s force_browser=%s: %s", target_name, force_browser, exc)
        raise HTTPException(
            status_code=502,
            detail=t(
                "从 ESI 导入失败，请检查授权状态或网络连接",
                "Import from ESI failed; please check authorization or network",
            ),
        ) from exc

    return _persist_esi_character(esi_payload, target_name)


@router.get("/esi/status")
def get_esi_status() -> dict[str, Any]:
    """返回 ESI 应用信息、权限清单与全部已绑定角色的令牌生命周期状态。"""
    active_cid = esi_oauth_service.get_active_client_id()
    storage_mode = secret_storage_mode()
    storage_warning = (
        t(
            "当前环境无 Windows DPAPI 与系统钥匙串，ESI 令牌正以明文 base64 回退存储，存在本地泄露风险。",
            "No Windows DPAPI or OS keyring is available; ESI tokens fall back to plaintext base64 storage.",
        )
        if storage_mode == "plaintext_b64"
        else ""
    )
    privacy_notice = (
        storage_warning
        if storage_warning
        else t(
            "令牌仅使用本机加密存储（Windows DPAPI / 系统钥匙串），不会上传至任何第三方服务器；可随时撤销授权并清除本地记录。",
            "Tokens are encrypted locally (Windows DPAPI / OS keyring) and never uploaded to third parties; you can revoke authorization and delete local records at any time.",
        )
    )
    return {
        "client_id": active_cid,
        "default_client_id": esi_oauth_service.CLIENT_ID,
        "is_custom_client_id": active_cid != esi_oauth_service.CLIENT_ID,
        "callback_url": esi_oauth_service.CALLBACK_URL,
        "ccp_manage_url": esi_oauth_service.CCP_APPS_MANAGE_URL,
        "storage_mode": storage_mode,
        "storage_warning": storage_warning,
        "privacy_notice": privacy_notice,
        "scope_catalog": list(esi_oauth_service.SCOPE_CATALOG),
        "accounts": esi_oauth_service.list_esi_auth_status(),
    }


@router.patch("/esi/client-id")
def update_esi_client_id(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """保存或清除自定义 CCP OAuth Client ID（留空则恢复内置 Client ID）。"""
    from services.infra.user_settings import save_settings

    body = payload if isinstance(payload, dict) else {}
    raw_cid = str(body.get("client_id") or "").strip()
    save_settings({"esi_client_id": raw_cid})
    active_cid = esi_oauth_service.get_active_client_id()
    return {
        "ok": True,
        "client_id": active_cid,
        "default_client_id": esi_oauth_service.CLIENT_ID,
        "is_custom_client_id": active_cid != esi_oauth_service.CLIENT_ID,
    }


@router.post("/esi/authorize")
def authorize_esi_scopes(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """按所选 scope 发起或重新进行浏览器 PKCE 授权，可选顺带导入技能与增效体。"""
    body = payload if isinstance(payload, dict) else {}
    target_name = str(body.get("character_name") or "").strip() or None
    lookup_name = _resolve_esi_lookup_name(target_name)
    scopes = _preserve_existing_scopes(lookup_name, _parse_scopes(body.get("scopes")))
    import_skills = bool(body.get("import_skills", True))

    try:
        if import_skills:
            esi_payload = esi_oauth_service.import_character_esi_payload(
                character_name=lookup_name,
                force_browser=True,
                requested_scopes=scopes,
            )
            result = _persist_esi_character(esi_payload, target_name)
            cid = int(esi_payload.get("character_id") or 0)
            accounts = esi_oauth_service.list_esi_auth_status()
            account = next((a for a in accounts if int(a["character_id"]) == cid), None)
            result["account"] = account
            return result
        account = esi_oauth_service.authorize_character_scopes(
            character_name=lookup_name,
            scopes=scopes,
            force_browser=True,
        )
        return {
            "ok": True,
            "character_id": account["character_id"],
            "character_name": account["character_name"],
            "account": account,
        }
    except _ESI_EXPECTED_ERRORS as exc:
        log.warning("ESI 授权失败 target=%s scopes=%s: %s", target_name, scopes, exc)
        raise HTTPException(status_code=502, detail=_format_esi_error(exc)) from exc


@router.post("/esi/authorize/start")
def start_authorize_esi_job(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """异步发起浏览器 PKCE 授权任务，立即返回 job_id 供前端轮询与取消。"""
    body = payload if isinstance(payload, dict) else {}
    target_name = str(body.get("character_name") or "").strip() or None
    scopes = _parse_scopes(body.get("scopes"))
    import_skills = bool(body.get("import_skills", True))

    with _AUTH_JOBS_LOCK:
        _prune_auth_jobs_locked()
        for existing in _AUTH_JOBS.values():
            if existing["state"] == "running" and not existing["_cancel_event"].is_set():
                raise HTTPException(
                    status_code=409,
                    detail=t(
                        "已有进行中的授权任务，请先取消后再发起新授权。",
                        "An authorization job is already running; cancel it before starting a new one.",
                    ),
                )
        job_id = uuid.uuid4().hex[:12]
        cancel_event = threading.Event()
        job: dict[str, Any] = {
            "job_id": job_id,
            "state": "running",
            "stage": "waiting_browser",
            "character_name": target_name or "",
            "character_id": None,
            "token_saved": False,
            "skills_synced": False,
            "skills_error": "",
            "error": "",
            "note": "",
            "account": None,
            "_cancel_event": cancel_event,
            "_updated_mono": time.monotonic(),
        }
        _AUTH_JOBS[job_id] = job
        snap = _snapshot_auth_job(job)

    worker = threading.Thread(
        target=_run_authorize_job,
        args=(job_id, target_name, scopes, import_skills, cancel_event),
        name=f"esi-auth-{job_id}",
        daemon=True,
    )
    worker.start()
    return {"ok": True, **snap}


@router.get("/esi/authorize/status/{job_id}")
def get_authorize_esi_status(job_id: str) -> dict[str, Any]:
    """查询指定异步 ESI 授权任务的阶段、结果或错误详情。"""
    with _AUTH_JOBS_LOCK:
        _prune_auth_jobs_locked()
        job = _AUTH_JOBS.get(job_id)
        if job is None:
            raise HTTPException(
                status_code=404,
                detail=t("未找到该授权任务或任务已过期。", "Authorization job not found or expired."),
            )
        return {"ok": True, **_snapshot_auth_job(job)}


@router.post("/esi/authorize/cancel/{job_id}")
def cancel_authorize_esi_job(job_id: str) -> dict[str, Any]:
    """取消等待浏览器回调的授权任务并尽快释放 8721 端口。"""
    with _AUTH_JOBS_LOCK:
        job = _AUTH_JOBS.get(job_id)
        if job is None:
            raise HTTPException(
                status_code=404,
                detail=t("未找到该授权任务或任务已过期。", "Authorization job not found or expired."),
            )
        if job["state"] == "running":
            job["_cancel_event"].set()
            job["state"] = "cancelled"
            job["stage"] = "cancelled"
            job["error"] = t("已取消授权。", "Authorization cancelled.")
            job["_updated_mono"] = time.monotonic()
        return {"ok": True, **_snapshot_auth_job(job)}


@router.post("/esi/refresh")
def refresh_esi_token(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """使用 refresh_token 强制刷新指定角色的 access_token 并返回最新状态。"""
    body = payload if isinstance(payload, dict) else {}
    cid = _parse_character_id(body)
    try:
        account = esi_oauth_service.refresh_character_token(cid)
        return {"ok": True, "account": account}
    except esi_oauth_service.EsiAuthRevoked as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except _ESI_EXPECTED_ERRORS as exc:
        log.warning("ESI 令牌刷新失败 character_id=%s: %s", cid, exc)
        raise HTTPException(
            status_code=502,
            detail=t(
                "刷新 ESI 令牌失败，请稍后重试或重新授权", "ESI token refresh failed; please retry or re-authorize"
            ),
        ) from exc


@router.post("/esi/revoke")
def revoke_esi_token(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """向 CCP 撤销指定角色的 refresh_token 并清除本地令牌记录。"""
    body = payload if isinstance(payload, dict) else {}
    cid = _parse_character_id(body)
    result = esi_oauth_service.revoke_character_auth(cid)
    get_event_bus().publish(
        EVENT_CHAR_CONFIG_CHANGED,
        {"source": "esi_revoke", "character_id": cid, "character_name": result.get("character_name") or ""},
    )
    return result


@router.post("/esi/sync-all")
def run_unified_esi_sync_route(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """统一执行 ESI 全链路同步（钱包挂单 → 已绑定机库 → 工业产线 → 财务账本 → 资产快照）。"""
    from services.esi import unified_esi_sync

    body = payload if isinstance(payload, dict) else {}
    raw_steps = body.get("steps")
    steps = [str(s) for s in raw_steps] if isinstance(raw_steps, list) else None
    force = bool(body.get("force", False))
    include_corp_raw = body.get("include_corp")
    include_corp = bool(include_corp_raw) if include_corp_raw is not None else None
    return unified_esi_sync.run_unified_esi_sync(
        steps=steps,
        force=force,
        include_corp=include_corp,
    )


@router.get("/esi/reconcile/characters")
def get_character_alignment() -> dict[str, Any]:
    """检查本地老角色与已授权 ESI 角色之间的身份对齐状态。"""
    from services.esi import esi_reconcile_service

    return esi_reconcile_service.inspect_character_alignment()


@router.post("/esi/reconcile/align-characters")
def align_characters_route(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """自动补齐同名老角色 ESI 身份，或按 `mappings` 手动绑定自定义昵称角色。"""
    from services.esi import esi_reconcile_service

    body = payload if isinstance(payload, dict) else {}
    raw_mappings = body.get("mappings")
    mappings: dict[str, int] | None = None
    if isinstance(raw_mappings, dict):
        mappings = {str(k): int(v) for k, v in raw_mappings.items() if str(v).isdigit()}
    auto_match = bool(body.get("auto_match", True))
    return esi_reconcile_service.align_characters(mappings=mappings, auto_match=auto_match)


@router.get("/esi/reconcile/health")
def get_esi_local_health_report_route() -> dict[str, Any]:
    """返回本地数据与 ESI 实盘之间的 5 项衔接健康度只读诊断报告。"""
    from services.esi import esi_reconcile_service

    return esi_reconcile_service.get_esi_local_health_report()


@router.post("/esi/reconcile/import-opening-costs")
def import_opening_costs_route(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """显式将本地机库带成本存量物品导入长期财务账本期初成本池。"""
    from services.market import financial_cost_bridge

    body = payload if isinstance(payload, dict) else {}
    raw_hids = body.get("hangar_ids")
    hangar_ids = [int(h) for h in raw_hids if str(h).isdigit()] if isinstance(raw_hids, list) else None
    return financial_cost_bridge.import_local_inventory_opening_lots(hangar_ids=hangar_ids)


@router.delete("/esi/reconcile/opening-costs")
def clear_opening_costs_route() -> dict[str, Any]:
    """一键撤回所有已导入的本地期初成本批次。"""
    from services.market import financial_cost_bridge

    return financial_cost_bridge.clear_local_inventory_opening_lots()
