"""纯 Python ESI OAuth PKCE 与角色技能/增效体导入服务。

协议参数、scope 与 `esi_tokens` 加密存储供 FastAPI 路由直接调用，与桌面端调用方保持 1:1 一致。
"""
# ruff: noqa: E402

from __future__ import annotations

import threading

from services.esi.esi_oauth_state import ENSURED_PATHS as _ENSURED_PATHS  # noqa: F401
from services.infra.database_manager import get_db  # noqa: F401

_ENSURED_GUARD = threading.Lock()

_REFRESH_LOCKS_GUARD = threading.Lock()

_REFRESH_LOCKS: dict[int, threading.Lock] = {}

# 显式 re-export 原有公开与半公开符号，保持 Facade 与 monkeypatch 兼容
from .esi_oauth_actions import (  # noqa: E402
    _fill_order_names as _fill_order_names,
)
from .esi_oauth_actions import (
    _get_character_location_async as _get_character_location_async,
)
from .esi_oauth_actions import (
    _import_async as _import_async,
)
from .esi_oauth_actions import (
    _map_order as _map_order,
)
from .esi_oauth_actions import (
    _open_contract_in_game_async as _open_contract_in_game_async,
)
from .esi_oauth_actions import (
    _open_market_in_game_async as _open_market_in_game_async,
)
from .esi_oauth_actions import (
    _resolve_skill_names as _resolve_skill_names,
)
from .esi_oauth_actions import (
    _set_autopilot_waypoint_async as _set_autopilot_waypoint_async,
)
from .esi_oauth_actions import (
    _sync_wallets_and_orders_async as _sync_wallets_and_orders_async,
)
from .esi_oauth_actions import (
    get_character_location as get_character_location,
)
from .esi_oauth_actions import (
    import_character_esi_payload as import_character_esi_payload,
)
from .esi_oauth_actions import (
    open_contract_in_game as open_contract_in_game,
)
from .esi_oauth_actions import (
    open_market_in_game as open_market_in_game,
)
from .esi_oauth_actions import (
    set_autopilot_waypoint as set_autopilot_waypoint,
)
from .esi_oauth_actions import (
    sync_all_characters_wallet_and_orders as sync_all_characters_wallet_and_orders,
)
from .esi_oauth_resources import (  # noqa: E402
    _fetch_character_corp_id_async as _fetch_character_corp_id_async,
)
from .esi_oauth_resources import (
    _fetch_character_skillqueue_async as _fetch_character_skillqueue_async,
)
from .esi_oauth_resources import (
    _fetch_corp_divisions_map_async as _fetch_corp_divisions_map_async,
)
from .esi_oauth_resources import (
    _fetch_esi_resource_async as _fetch_esi_resource_async,
)
from .esi_oauth_resources import (
    _format_remaining_zh as _format_remaining_zh,
)
from .esi_oauth_resources import (
    _get_json as _get_json,
)
from .esi_oauth_resources import (
    _get_paged_json_async as _get_paged_json_async,
)
from .esi_oauth_resources import (
    _parse_iso_utc as _parse_iso_utc,
)
from .esi_oauth_resources import (
    _resolve_target_token_row as _resolve_target_token_row,
)
from .esi_oauth_resources import (
    _run_esi_fetch_sync as _run_esi_fetch_sync,
)
from .esi_oauth_resources import (
    fetch_character_contracts as fetch_character_contracts,
)
from .esi_oauth_resources import (
    fetch_character_skillqueue as fetch_character_skillqueue,
)
from .esi_oauth_resources import (
    fetch_corp_assets as fetch_corp_assets,
)
from .esi_oauth_resources import (
    fetch_corp_blueprints as fetch_corp_blueprints,
)
from .esi_oauth_resources import (
    fetch_corp_industry_jobs as fetch_corp_industry_jobs,
)
from .esi_oauth_resources import (
    fetch_personal_assets as fetch_personal_assets,
)
from .esi_oauth_resources import (
    fetch_personal_blueprints as fetch_personal_blueprints,
)
from .esi_oauth_resources import (
    fetch_personal_industry_jobs as fetch_personal_industry_jobs,
)
from .esi_oauth_resources import (
    get_character_corporation_id as get_character_corporation_id,
)
from .esi_oauth_scopes import (
    _AUTH_TIMEOUT_S as _AUTH_TIMEOUT_S,
)
from .esi_oauth_scopes import (
    _DEFAULT_EXPIRES_IN as _DEFAULT_EXPIRES_IN,
)
from .esi_oauth_scopes import (
    _EXPIRY_MARGIN_S as _EXPIRY_MARGIN_S,
)
from .esi_oauth_scopes import (
    _SCOPE_PATTERN as _SCOPE_PATTERN,
)
from .esi_oauth_scopes import (
    _TIMEOUT as _TIMEOUT,
)
from .esi_oauth_scopes import (
    _TOKEN_COLUMNS as _TOKEN_COLUMNS,
)
from .esi_oauth_scopes import (
    _TOKEN_LIST_COLUMNS as _TOKEN_LIST_COLUMNS,
)
from .esi_oauth_scopes import (
    _TOKEN_RETRIES as _TOKEN_RETRIES,
)
from .esi_oauth_scopes import (
    _TOKEN_RETRY_BASE_S as _TOKEN_RETRY_BASE_S,
)
from .esi_oauth_scopes import (  # noqa: E402
    AUTHORIZE_URL as AUTHORIZE_URL,
)
from .esi_oauth_scopes import (
    CALLBACK_PORT as CALLBACK_PORT,
)
from .esi_oauth_scopes import (
    CALLBACK_URL as CALLBACK_URL,
)
from .esi_oauth_scopes import (
    CCP_APPS_MANAGE_URL as CCP_APPS_MANAGE_URL,
)
from .esi_oauth_scopes import (
    CLIENT_ID as CLIENT_ID,
)
from .esi_oauth_scopes import (
    CORE_SCOPES as CORE_SCOPES,
)
from .esi_oauth_scopes import (
    CORP_WALLET_SCOPE as CORP_WALLET_SCOPE,
)
from .esi_oauth_scopes import (
    ESI_BASE as ESI_BASE,
)
from .esi_oauth_scopes import (
    REVOKE_URL as REVOKE_URL,
)
from .esi_oauth_scopes import (
    SCOPE_CATALOG as SCOPE_CATALOG,
)
from .esi_oauth_scopes import (
    SCOPES as SCOPES,
)
from .esi_oauth_scopes import (
    TOKEN_URL as TOKEN_URL,
)
from .esi_oauth_scopes import (
    EsiAuthRevoked as EsiAuthRevoked,
)
from .esi_oauth_scopes import (
    EsiScopeMissing as EsiScopeMissing,
)
from .esi_oauth_scopes import (
    _authorize_url as _authorize_url,
)
from .esi_oauth_scopes import (
    _extra_scopes as _extra_scopes,
)
from .esi_oauth_scopes import (
    _format_403_error as _format_403_error,
)
from .esi_oauth_scopes import (
    _resolve_requested_scopes as _resolve_requested_scopes,
)
from .esi_oauth_scopes import (
    _still_valid as _still_valid,
)
from .esi_oauth_scopes import (
    _TokenError as _TokenError,
)
from .esi_oauth_scopes import (
    _utc_after as _utc_after,
)
from .esi_oauth_scopes import (
    _utc_now as _utc_now,
)
from .esi_oauth_scopes import (
    get_active_client_id as get_active_client_id,
)
from .esi_oauth_tokens import (
    _acquire_refresh_lock as _acquire_refresh_lock,
)
from .esi_oauth_tokens import (
    _authorize_character_scopes_async as _authorize_character_scopes_async,
)
from .esi_oauth_tokens import (
    _authorize_via_browser as _authorize_via_browser,
)
from .esi_oauth_tokens import (
    _build_auth_status_row as _build_auth_status_row,
)
from .esi_oauth_tokens import (  # noqa: E402
    _CallbackHandler as _CallbackHandler,
)
from .esi_oauth_tokens import (
    _CallbackServer as _CallbackServer,
)
from .esi_oauth_tokens import (
    _character_from_claims as _character_from_claims,
)
from .esi_oauth_tokens import (
    _decode_token_field as _decode_token_field,
)
from .esi_oauth_tokens import (
    _decrypt_row as _decrypt_row,
)
from .esi_oauth_tokens import (
    _detect_storage_encryption as _detect_storage_encryption,
)
from .esi_oauth_tokens import (
    _ensure_tokens_table as _ensure_tokens_table,
)
from .esi_oauth_tokens import (
    _extract_granted_scopes as _extract_granted_scopes,
)
from .esi_oauth_tokens import (
    _get_refresh_lock as _get_refresh_lock,
)
from .esi_oauth_tokens import (
    _jwt_claims as _jwt_claims,
)
from .esi_oauth_tokens import (
    _load_auth_status_by_id as _load_auth_status_by_id,
)
from .esi_oauth_tokens import (
    _obtain_token as _obtain_token,
)
from .esi_oauth_tokens import (
    _persist_token_payload as _persist_token_payload,
)
from .esi_oauth_tokens import (
    _pkce_pair as _pkce_pair,
)
from .esi_oauth_tokens import (
    _post_token as _post_token,
)
from .esi_oauth_tokens import (
    _refresh_character_token_async as _refresh_character_token_async,
)
from .esi_oauth_tokens import (
    _refresh_token as _refresh_token,
)
from .esi_oauth_tokens import (
    _revoke_character_auth_async as _revoke_character_auth_async,
)
from .esi_oauth_tokens import (
    authorize_character_scopes as authorize_character_scopes,
)
from .esi_oauth_tokens import (
    delete_token_row as delete_token_row,
)
from .esi_oauth_tokens import (
    get_valid_access_token as get_valid_access_token,
)
from .esi_oauth_tokens import (
    list_esi_auth_status as list_esi_auth_status,
)
from .esi_oauth_tokens import (
    list_token_rows as list_token_rows,
)
from .esi_oauth_tokens import (
    load_token_row as load_token_row,
)
from .esi_oauth_tokens import (
    load_token_row_by_id as load_token_row_by_id,
)
from .esi_oauth_tokens import (
    refresh_character_token as refresh_character_token,
)
from .esi_oauth_tokens import (
    revoke_character_auth as revoke_character_auth,
)
from .esi_oauth_tokens import (
    save_token_row as save_token_row,
)
