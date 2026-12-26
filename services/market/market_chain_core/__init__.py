"""市场产业链核心模块：链定义、资格筛选、篮子权重、K 线构建与动态产业链查询。

由 `services/market_chain_service.py` 拆分而来，供上层门面与兄弟服务复用。
"""

# ruff: noqa: F401

from __future__ import annotations

import threading
from collections.abc import Iterator
from datetime import date, timedelta
from typing import Any

from core.logger import log
from services.industry.bom_expander import expand_bom
from services.infra.database_manager import get_db
from services.infra.name_resolver import resolve_item_names_batch
from services.market.market_chain_core.analytics import (
    _batch_manufacturing_margins,
    _build_candles,
    _build_components,
    _cap_weights,
    _daily_chg_series,
    _pct_change_from_series,
)
from services.market.market_chain_core.catalog import search_chain_catalog
from services.market.market_chain_core.chain_builder import _compute_chain_data
from services.market.market_chain_core.constants import (
    _CAPITAL_SHIP_GROUP_IDS,
    _CHAIN_DEFS,
    _FACTION_NAME_MARKERS,
    _FACTION_SHIP_MARKET_GROUP_IDS,
    _MEMBER_WEIGHT_CAP,
    _SPECIAL_SHIP_MARKET_GROUP_IDS,
    _SQL_PARAM_CHUNK,
    _T1_REGULAR_SHIP_GROUP_IDS,
    _T2_SHIP_GROUP_IDS,
    ALPHA_INJECTOR_TYPE_ID,
    CHG_WINDOWS,
    JITA_RID,
    MARKET_CHAIN_DAILY_DDL,
    MARKET_CHAIN_MEMBERS_DDL,
    PLEX_REGION_ID,
    PLEX_TYPE_ID,
    SKILL_EXTRACTOR_TYPE_ID,
    SKILL_INJECTOR_TYPE_ID,
    SMALL_INJECTOR_TYPE_ID,
    _Point,
)
from services.market.market_chain_core.data_access import (
    _batch_blueprint_products,
    _chunks,
    _item_columns,
    _latest_history_date,
    _load_turnover_rows,
    _resolve_names_ref,
    _table_exists,
    _table_exists_in,
)
from services.market.market_chain_core.dynamic_chains import (
    get_dynamic_chains,
    refresh_chain_daily,
)
from services.market.market_chain_core.eligibility import (
    _ELIGIBLE_CACHE,
    _ELIGIBLE_CACHE_LOCK,
    _classify_chain_eligible,
    _eligible_cache_key,
    _select_basket,
)
from services.market.market_chain_core.kline import (
    get_item_industrial_anchors,
    get_item_kline,
)
from services.market.market_chain_core.transmission import (
    _change_pct,
    _fetch_series,
    _window_price,
    get_transmission_chain,
)
