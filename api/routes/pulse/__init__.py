"""市场监测与脉搏路由包，聚合子路由并保留原模块级导出。"""

from __future__ import annotations

import sys
import types

from fastapi import APIRouter

from . import _mer_helpers, _watchlist_helpers, chains, lp_store, macro_mer, plex_sp, schemas, watchlist
from ._mer_helpers import (
    _mer_diagnosis,
    _range_stats_from_points,
)
from ._watchlist_helpers import (
    _enrich_watchlist_row,
    _find_watchlist_row,
    _resolve_added_price,
    _watchlist_table_name,
)
from .chains import (
    item_kline,
    pulse_item_detail,
    pulse_movers,
    pulse_overview,
    pulse_single_chain,
)
from .lp_store import (
    pulse_lp,
    pulse_lp_bpc_gaps,
)
from .macro_mer import (
    ai_brief_alerts,
    ai_brief_preview,
    generate_ai_brief,
    get_ai_brief_history,
    get_ai_brief_profile,
    pulse_macro,
    pulse_mer,
    update_ai_brief_profile,
)
from .plex_sp import (
    _build_sp_holdings_view,
    _load_sp_holdings_disk,
    _save_sp_holdings_disk,
    _sp_holdings_path,
    pulse_plex,
    save_plex_holdings,
)
from .schemas import (
    _ALERT_SOURCE_LABELS,
    _BOM_MAX_DEPTH,
    _BOM_MAX_SERIES,
    _DEFAULT_REGION_ID,
    _DETAIL_OFFSETS,
    _DIVERGENCE_CHG_PCT,
    _DIVERGENCE_TURNOVER_PCT,
    _HUB_LIST,
    _HUB_MIN_DAYS,
    _MER_MEMBER_CAP,
    _MOVER_CAP,
    _PLEX_REGION_ID,
    _PLEX_TYPE_ID,
    _PULSE_CHAIN_CACHE,
    _PULSE_MER_CACHE,
    _PULSE_MOVERS_CACHE,
    _PULSE_PLEX_CACHE,
    _REGION_ID_BY_NAME,
    _REGION_NAME_BY_ID,
    _SERIES_COLORS,
    _SKILL_EXTRACTOR_TYPE_ID,
    _SKILL_INJECTOR_TYPE_ID,
    _bom_nodes_flatten,
    _build_candles_with_ma,
    _calc_tax_rates,
    _compute_ma,
    _latest_prices_map,
    _nearest_price,
    _overview_cache,
    _parse_float_opt,
    _parse_pos_float_opt,
    _pulse_cache_gen,
    _read_item_history,
    _read_price_snapshots,
    _resolve_corp_names,
    _resolve_region_id,
    _resolve_type_names,
    _strip_multibuy_text,
    _table_exists,
)
from .watchlist import (
    add_watchlist_item,
    delete_watchlist_item,
    list_watchlist,
    update_watchlist_item,
    watchlist_alerts,
    watchlist_item_detail,
)

router = APIRouter()
router.include_router(watchlist.router)
router.include_router(chains.router)
router.include_router(plex_sp.router)
router.include_router(lp_store.router)
router.include_router(macro_mer.router)

_SUBMODULES = (_mer_helpers, _watchlist_helpers, chains, lp_store, macro_mer, plex_sp, schemas, watchlist)


class _PulsePackage(types.ModuleType):
    """兼容旧单模块命名空间：包级重新赋值同步到持有同名符号的子模块。"""

    def __setattr__(self, name: str, value: object) -> None:
        super().__setattr__(name, value)
        if name.startswith("__") or name == "router":
            return
        for module in _SUBMODULES:
            if hasattr(module, name):
                setattr(module, name, value)


__all__ = [
    "_REGION_ID_BY_NAME",
    "_REGION_NAME_BY_ID",
    "_HUB_LIST",
    "_DEFAULT_REGION_ID",
    "_PLEX_TYPE_ID",
    "_PLEX_REGION_ID",
    "_SKILL_INJECTOR_TYPE_ID",
    "_SKILL_EXTRACTOR_TYPE_ID",
    "_DETAIL_OFFSETS",
    "_BOM_MAX_DEPTH",
    "_BOM_MAX_SERIES",
    "_SERIES_COLORS",
    "_ALERT_SOURCE_LABELS",
    "_DIVERGENCE_CHG_PCT",
    "_DIVERGENCE_TURNOVER_PCT",
    "_HUB_MIN_DAYS",
    "_MER_MEMBER_CAP",
    "_MOVER_CAP",
    "_PULSE_CHAIN_CACHE",
    "_PULSE_MOVERS_CACHE",
    "_PULSE_PLEX_CACHE",
    "_PULSE_MER_CACHE",
    "_pulse_cache_gen",
    "_strip_multibuy_text",
    "_table_exists",
    "_resolve_region_id",
    "_calc_tax_rates",
    "_parse_float_opt",
    "_parse_pos_float_opt",
    "_resolve_type_names",
    "_resolve_corp_names",
    "_latest_prices_map",
    "_compute_ma",
    "_read_item_history",
    "_read_price_snapshots",
    "_nearest_price",
    "_build_candles_with_ma",
    "_bom_nodes_flatten",
    "_range_stats_from_points",
    "_mer_diagnosis",
    "_overview_cache",
    "_watchlist_table_name",
    "_resolve_added_price",
    "_find_watchlist_row",
    "_enrich_watchlist_row",
    "list_watchlist",
    "watchlist_alerts",
    "watchlist_item_detail",
    "add_watchlist_item",
    "update_watchlist_item",
    "delete_watchlist_item",
    "pulse_overview",
    "pulse_single_chain",
    "pulse_movers",
    "pulse_item_detail",
    "item_kline",
    "_sp_holdings_path",
    "_load_sp_holdings_disk",
    "_save_sp_holdings_disk",
    "_build_sp_holdings_view",
    "pulse_plex",
    "save_plex_holdings",
    "pulse_lp",
    "pulse_lp_bpc_gaps",
    "pulse_macro",
    "pulse_mer",
    "ai_brief_alerts",
    "ai_brief_preview",
    "get_ai_brief_profile",
    "update_ai_brief_profile",
    "generate_ai_brief",
    "get_ai_brief_history",
]

sys.modules[__name__].__class__ = _PulsePackage
