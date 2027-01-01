"""ESI OAuth PKCE 协议常量、Scope 目录、异常类型与时间/权限辅助函数。"""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import aiohttp

from core.logger import log

CLIENT_ID = "248d379a8723486bbc2a7d6d0c1718a1"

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
        "privacy_note": "可选扩展权限；可在下方按需勾选授权。",
        "tier": "optional",
        "group": "other_extensions",
        "default_enabled": False,
    },
    {
        "scope": "esi-contracts.read_character_contracts.v1",
        "label": "读取个人合同",
        "description": "读取角色相关个人合同信息以辅助快递与交易追踪。",
        "access_type": "read_only",
        "privacy_note": "可选扩展权限；可在下方按需勾选授权。",
        "tier": "optional",
        "group": "other_extensions",
        "default_enabled": False,
    },
    {
        "scope": "esi-contracts.read_corporation_contracts.v1",
        "label": "读取军团合同",
        "description": "读取所属军团已完成或进行中的物品交换合同用于财务入账。",
        "access_type": "read_only",
        "privacy_note": "可选扩展权限；可在下方按需勾选授权。",
        "tier": "optional",
        "group": "corp_industry",
        "required_role": "Accountant / Director",
        "default_enabled": False,
    },
    {
        "scope": "esi-ui.open_window.v1",
        "label": "游戏内打开窗口",
        "description": "远程在 EVE 客户端打开合同或市场窗口。",
        "access_type": "ui_action",
        "privacy_note": "仅触发客户端窗口打开指令，不读取额外隐私数据。",
        "tier": "optional",
        "group": "other_extensions",
        "default_enabled": False,
    },
    {
        "scope": "esi-markets.structure_markets.v1",
        "label": "读取玩家堡垒市场",
        "description": "拉取绑定角色拥有停靠权限的 00/低安玩家建筑市场挂单摘要。",
        "access_type": "read_only",
        "privacy_note": "可选增量权限；仅用于自定义市场源，不影响基础高安功能。",
        "tier": "optional",
        "group": "other_extensions",
        "default_enabled": False,
    },
    {
        "scope": "esi-ui.write_waypoint.v1",
        "label": "游戏内设置自动驾驶航点",
        "description": "远程在 EVE 客户端设置自动驾驶目的地航点。",
        "access_type": "ui_action",
        "privacy_note": "仅设置游戏内航点，不读取角色其他数据。",
        "tier": "optional",
        "group": "other_extensions",
        "default_enabled": False,
    },
    {
        "scope": "esi-location.read_location.v1",
        "label": "读取当前所在星系位置",
        "description": "读取角色当前所在星系与停靠站点。",
        "access_type": "read_only",
        "privacy_note": "仅用于航线与跑商起点辅助，本地保存不外传。",
        "tier": "optional",
        "group": "other_extensions",
        "default_enabled": False,
    },
    {
        "scope": "esi-wallet.read_corporation_wallets.v1",
        "label": "读取军团钱包",
        "description": "在角色具备军团会计权限时同步军团钱包余额。",
        "access_type": "read_only",
        "privacy_note": "可选扩展权限；可在下方按需勾选授权。",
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
        "privacy_note": "可选扩展权限；可在下方按需勾选授权。",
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
        "privacy_note": "可选扩展权限；可在下方按需勾选授权。",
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
        "privacy_note": "可选扩展权限；可在下方按需勾选授权。",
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
        "privacy_note": "可选扩展权限；可在下方按需勾选授权。",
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
        "privacy_note": "可选扩展权限；可在下方按需勾选授权。",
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
        "privacy_note": "可选扩展权限；可在下方按需勾选授权。",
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
        "privacy_note": "可选扩展权限；可在下方按需勾选授权。",
        "tier": "optional",
        "group": "corp_industry",
        "required_role": "Factory Manager / Director",
        "default_enabled": False,
    },
    {
        "scope": "esi-characters.read_corporation_roles.v1",
        "label": "读取军团职务权限",
        "description": "前置检测角色是否具备 Director / Factory Manager 等职务，减少军团接口 403。",
        "access_type": "read_only",
        "privacy_note": "可选扩展权限；可在下方按需勾选授权。",
        "tier": "optional",
        "group": "corp_industry",
        "required_role": "",
        "default_enabled": False,
    },
    {
        "scope": "esi-universe.read_structures.v1",
        "label": "解析玩家建筑名称",
        "description": "将 Raitaru/Azbel/Sotiyo 等玩家建筑 ID 解析为真实建筑名称（无权访问时自动降级）。",
        "access_type": "read_only",
        "privacy_note": "可选扩展权限；可在下方按需勾选授权。",
        "tier": "optional",
        "group": "other_extensions",
        "required_role": "",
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


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _utc_after(seconds: int) -> str:
    return (datetime.now(UTC) + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _still_valid(expires_at: str | None) -> bool:
    if not expires_at:
        return False
    deadline = datetime.now(UTC) + timedelta(seconds=_EXPIRY_MARGIN_S)
    return expires_at > deadline.strftime("%Y-%m-%dT%H:%M:%SZ")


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
