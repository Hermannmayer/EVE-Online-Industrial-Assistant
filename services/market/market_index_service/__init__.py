"""大盘指数计算服务：五个指数（MPI/PPPI/SPPI/CPI/PLEX）的计算与官方篮子映射（完整口径见 docs/dev/market-index.md）。"""

from __future__ import annotations

import copy as copy
import logging as logging
import threading as threading
import time as time
from collections.abc import Hashable as Hashable
from collections.abc import Iterable as Iterable
from collections.abc import Mapping as Mapping
from collections.abc import Sequence as Sequence
from datetime import date as date
from datetime import timedelta as timedelta
from typing import Any as Any
from typing import NamedTuple as NamedTuple
from typing import cast as cast

from services.infra.database_manager import get_db as get_db

from .basket import (
    MER_MARKET_GROUP_INDEX as MER_MARKET_GROUP_INDEX,
)
from .basket import (
    MER_MARKET_GROUP_RANGES as MER_MARKET_GROUP_RANGES,
)
from .basket import (
    MER_TYPE_EXCLUDED as MER_TYPE_EXCLUDED,
)
from .basket import (
    MER_TYPE_OVERRIDES as MER_TYPE_OVERRIDES,
)
from .basket import (
    classify_official_basket as classify_official_basket,
)
from .breadth import (
    get_breadth as get_breadth,
)
from .constants import (
    _ANCHOR_LOOKBACK_DAYS as _ANCHOR_LOOKBACK_DAYS,
)
from .constants import (
    _HISTORY_PK_INDEX as _HISTORY_PK_INDEX,
)
from .constants import (
    _SQL_CHUNK as _SQL_CHUNK,
)
from .constants import (
    _UNSET_ANCHOR as _UNSET_ANCHOR,
)
from .constants import (
    BASE_VALUE as BASE_VALUE,
)
from .constants import (
    CHG_WINDOWS as CHG_WINDOWS,
)
from .constants import (
    COVERAGE_RATIO as COVERAGE_RATIO,
)
from .constants import (
    INDEX_KEYS as INDEX_KEYS,
)
from .constants import (
    INDEX_LABELS as INDEX_LABELS,
)
from .constants import (
    INDEX_MEMO_TTL_S as INDEX_MEMO_TTL_S,
)
from .constants import (
    INDEX_TYPE_IDS as INDEX_TYPE_IDS,
)
from .constants import (
    JITA_RID as JITA_RID,
)
from .constants import (
    LOAD_WINDOW_DAYS as LOAD_WINDOW_DAYS,
)
from .constants import (
    MARKET_INDEX_DDL as MARKET_INDEX_DDL,
)
from .constants import (
    MEMBER_SOURCES as MEMBER_SOURCES,
)
from .constants import (
    MER_BASKET_CHECKED_AT as MER_BASKET_CHECKED_AT,
)
from .constants import (
    MER_BASKET_SOURCE as MER_BASKET_SOURCE,
)
from .constants import (
    MER_BASKET_URL as MER_BASKET_URL,
)
from .constants import (
    MIN_COVERED_DAYS as MIN_COVERED_DAYS,
)
from .constants import (
    MIN_TURNOVER_ISK as MIN_TURNOVER_ISK,
)
from .constants import (
    MPI_TYPES as MPI_TYPES,
)
from .constants import (
    PLEX_REGION_ID as PLEX_REGION_ID,
)
from .constants import (
    PLEX_TYPE_ID as PLEX_TYPE_ID,
)
from .constants import (
    REBALANCE_DAYS as REBALANCE_DAYS,
)
from .constants import (
    RETURN_CLAMP as RETURN_CLAMP,
)
from .constants import (
    RETURN_GAP_DAYS as RETURN_GAP_DAYS,
)
from .constants import (
    WEIGHT_CAP as WEIGHT_CAP,
)
from .data_access import (
    _active_history_ids as _active_history_ids,
)
from .data_access import (
    _global_price_type_ids as _global_price_type_ids,
)
from .data_access import (
    _last_day as _last_day,
)
from .data_access import (
    _last_history_day as _last_history_day,
)
from .data_access import (
    _last_plex_day as _last_plex_day,
)
from .data_access import (
    _load_global_observations as _load_global_observations,
)
from .data_access import (
    _load_names as _load_names,
)
from .data_access import (
    _load_observations as _load_observations,
)
from .data_access import (
    _member_sets as _member_sets,
)
from .data_access import (
    _official_classes as _official_classes,
)
from .data_access import (
    _read_region_history as _read_region_history,
)
from .data_access import (
    _split_anchors as _split_anchors,
)
from .data_access import (
    _table_exists as _table_exists,
)
from .data_access import (
    _table_has_column as _table_has_column,
)
from .data_access import (
    latest_price_day as latest_price_day,
)
from .data_access import (
    official_index_members as official_index_members,
)
from .data_access import (
    production_input_classes as production_input_classes,
)
from .data_access import (
    production_inputs as production_inputs,
)
from .index_math import (
    _append_missing_days as _append_missing_days,
)
from .index_math import (
    _build_index as _build_index,
)
from .index_math import (
    _IndexPoints as _IndexPoints,
)
from .index_math import (
    _last_price as _last_price,
)
from .index_math import (
    _price_change as _price_change,
)
from .index_math import (
    _weights_at as _weights_at,
)
from .index_math import (
    cap_weights as cap_weights,
)
from .index_math import (
    clamp_return as clamp_return,
)
from .index_math import (
    weighted_median as weighted_median,
)
from .materialization import (
    _INDEX_MEMO as _INDEX_MEMO,
)
from .materialization import (
    _INDEX_MEMO_LOCK as _INDEX_MEMO_LOCK,
)
from .materialization import (
    _MEMO_MISS as _MEMO_MISS,
)
from .materialization import (
    _anchor_key as _anchor_key,
)
from .materialization import (
    _build_for as _build_for,
)
from .materialization import (
    _cached_anchor as _cached_anchor,
)
from .materialization import (
    _cached_anchors as _cached_anchors,
)
from .materialization import (
    _memo_lookup as _memo_lookup,
)
from .materialization import (
    _memo_store as _memo_store,
)
from .materialization import (
    _persist_points as _persist_points,
)
from .materialization import (
    _read_materialized as _read_materialized,
)
from .materialization import (
    _resolve_points as _resolve_points,
)
from .materialization import (
    _resolve_split_anchors as _resolve_split_anchors,
)
from .materialization import (
    clear_index_memory_cache as clear_index_memory_cache,
)
from .materialization import (
    read_materialized_index_daily as read_materialized_index_daily,
)
from .materialization import (
    rebuild_market_index_daily as rebuild_market_index_daily,
)
from .materialization import (
    refresh_index_daily as refresh_index_daily,
)
from .materialization import (
    upsert_materialized_index_daily as upsert_materialized_index_daily,
)
from .views import (
    _cards_from_points as _cards_from_points,
)
from .views import (
    _member_row as _member_row,
)
from .views import (
    _pct as _pct,
)
from .views import (
    _series_from_points as _series_from_points,
)
from .views import (
    _value_before as _value_before,
)
from .views import (
    get_dashboard as get_dashboard,
)
from .views import (
    get_index_cards as get_index_cards,
)
from .views import (
    get_index_series as get_index_series,
)

log = logging.getLogger(__name__)

__all__ = [
    "copy",
    "logging",
    "threading",
    "time",
    "Hashable",
    "Iterable",
    "Mapping",
    "Sequence",
    "date",
    "timedelta",
    "Any",
    "NamedTuple",
    "cast",
    "get_db",
    "log",
    "JITA_RID",
    "INDEX_MEMO_TTL_S",
    "INDEX_KEYS",
    "INDEX_LABELS",
    "INDEX_TYPE_IDS",
    "MPI_TYPES",
    "PLEX_TYPE_ID",
    "PLEX_REGION_ID",
    "MER_BASKET_SOURCE",
    "MER_BASKET_URL",
    "MER_BASKET_CHECKED_AT",
    "MER_MARKET_GROUP_RANGES",
    "MER_MARKET_GROUP_INDEX",
    "MER_TYPE_OVERRIDES",
    "MER_TYPE_EXCLUDED",
    "MEMBER_SOURCES",
    "BASE_VALUE",
    "REBALANCE_DAYS",
    "MIN_TURNOVER_ISK",
    "MIN_COVERED_DAYS",
    "WEIGHT_CAP",
    "RETURN_CLAMP",
    "RETURN_GAP_DAYS",
    "LOAD_WINDOW_DAYS",
    "_SQL_CHUNK",
    "CHG_WINDOWS",
    "MARKET_INDEX_DDL",
    "_IndexPoints",
    "clamp_return",
    "weighted_median",
    "cap_weights",
    "classify_official_basket",
    "_build_index",
    "_price_change",
    "_last_price",
    "_weights_at",
    "_append_missing_days",
    "_table_has_column",
    "_table_exists",
    "COVERAGE_RATIO",
    "_ANCHOR_LOOKBACK_DAYS",
    "_last_history_day",
    "latest_price_day",
    "_last_plex_day",
    "_split_anchors",
    "_last_day",
    "_HISTORY_PK_INDEX",
    "_active_history_ids",
    "_global_price_type_ids",
    "_read_region_history",
    "_UNSET_ANCHOR",
    "_load_observations",
    "_load_global_observations",
    "_load_names",
    "official_index_members",
    "_official_classes",
    "production_input_classes",
    "production_inputs",
    "_member_sets",
    "_resolve_split_anchors",
    "_build_for",
    "_read_materialized",
    "_persist_points",
    "read_materialized_index_daily",
    "upsert_materialized_index_daily",
    "_resolve_points",
    "_INDEX_MEMO",
    "_INDEX_MEMO_LOCK",
    "_MEMO_MISS",
    "_anchor_key",
    "_cached_anchors",
    "_cached_anchor",
    "_memo_lookup",
    "_memo_store",
    "clear_index_memory_cache",
    "refresh_index_daily",
    "rebuild_market_index_daily",
    "_pct",
    "_value_before",
    "_cards_from_points",
    "_series_from_points",
    "get_index_cards",
    "get_index_series",
    "get_dashboard",
    "_member_row",
    "get_breadth",
]
