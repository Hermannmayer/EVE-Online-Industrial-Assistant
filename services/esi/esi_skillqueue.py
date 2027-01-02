"""ESI 角色技能队列拉取与剩余时长格式化服务（自 esi_oauth_resources.py 拆分）。"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

import aiohttp

from core.logger import log
from core.time_utils import parse_iso_utc
from services.esi import esi_oauth_scopes as _sc
from services.esi import esi_oauth_tokens as _tk
from services.esi.esi_oauth_scopes import _TIMEOUT, EsiAuthRevoked, _format_403_error
from services.infra.database_manager import get_db


def _format_remaining_zh(seconds: int) -> str:
    """将剩余秒数格式化为可读中文文案。"""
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


async def _fetch_character_skillqueue_async(
    character_id: int | None = None,
    *,
    resolve_target_fn: Any = None,
) -> dict[str, Any]:
    """异步拉取并解析角色当前技能训练队列。"""
    row = (
        resolve_target_fn(character_id)
        if resolve_target_fn is not None
        else (
            _tk.load_token_row_by_id(int(character_id)) if character_id else (next(iter(_tk.list_token_rows()), None))
        )
    )
    if row is None:
        return {
            "ok": False,
            "error_code": "not_authorized",
            "error": "尚未绑定任何 ESI 角色，请先在人物设置中完成授权。",
        }
    cid = int(row["character_id"])
    try:
        access_token, cid, char_name = await _tk.get_valid_access_token(cid)
    except EsiAuthRevoked:
        return {"ok": False, "error_code": "auth_revoked", "error": "ESI 授权已失效，请重新授权角色。"}
    except Exception as exc:
        log.debug("获取有效授权令牌失败 cid=%s: %s", cid, exc, exc_info=True)
        return {"ok": False, "error_code": "not_authorized", "error": f"获取有效授权令牌失败: {exc}"}

    granted = _tk._extract_granted_scopes(access_token)
    url = f"{_sc.ESI_BASE}/characters/{cid}/skillqueue/"
    from services.esi.client import GLOBAL_ESI_LIMITER

    async with aiohttp.ClientSession(trust_env=True, timeout=_TIMEOUT) as session:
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
    queue.sort(key=lambda e: int(e["queue_position"]) if e.get("queue_position") is not None else 999999)
    now_dt = datetime.now(UTC)

    active_entries = [
        entry
        for entry in queue
        if not ((fin_dt := parse_iso_utc(entry.get("finish_date"))) is not None and fin_dt <= now_dt)
    ]
    queue_count = len(active_entries)
    current = next((e for e in active_entries if parse_iso_utc(e.get("start_date")) is not None), None)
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
    if skill_id > 0:
        item_row = get_db().query_one("ref", "SELECT zh_name, en_name FROM item WHERE type_id = ?", (skill_id,))
        skill_name = str((item_row["zh_name"] or item_row["en_name"] or skill_id) if item_row else skill_id)
    else:
        skill_name = str(skill_id)
    finished_level = int(current.get("finished_level") or 0)
    start_dt = parse_iso_utc(current.get("start_date"))
    finish_dt = parse_iso_utc(current.get("finish_date"))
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


def fetch_character_skillqueue(character_id: int | None = None, *, resolve_target_fn: Any = None) -> dict[str, Any]:
    """同步包装：拉取并解析角色当前技能训练队列。"""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(
            _fetch_character_skillqueue_async(character_id, resolve_target_fn=resolve_target_fn)
        )
    finally:
        loop.close()
        try:
            get_db().close_thread_connections()
        except Exception:
            log.debug("ESI 技能队列拉取回收线程 DB 连接失败", exc_info=True)


__all__ = [
    "_fetch_character_skillqueue_async",
    "_format_remaining_zh",
    "fetch_character_skillqueue",
]
