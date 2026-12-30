"""SDE zip 缓存共享工具门面（实现已按职责拆入 sde_constants / sde_download / sde_universe）。"""
# ruff: noqa: E402, F401

from __future__ import annotations

from services.importers.sde_constants import *  # noqa: F403

# 显式 re-export 原有公开与半公开符号，保持 Facade 与 monkeypatch 兼容
from .sde_download import (  # noqa: E402
    _all_cached as _all_cached,
)
from .sde_download import (
    _backfill_manifest_from_zip as _backfill_manifest_from_zip,
)
from .sde_download import (
    _cached_zip_matches_source as _cached_zip_matches_source,
)
from .sde_download import (
    _download_and_extract as _download_and_extract,
)
from .sde_download import (
    _download_zip as _download_zip,
)
from .sde_download import (
    _drop_stale_zip as _drop_stale_zip,
)
from .sde_download import (
    _read_manifest as _read_manifest,
)
from .sde_download import (
    _resolve_sde_zip_url_sync as _resolve_sde_zip_url_sync,
)
from .sde_download import (
    _retry_after_seconds as _retry_after_seconds,
)
from .sde_download import (
    _sync_ensure_sde_cache as _sync_ensure_sde_cache,
)
from .sde_download import (
    _sync_ensure_zip as _sync_ensure_zip,
)
from .sde_download import (
    _validate_and_finalize as _validate_and_finalize,
)
from .sde_download import (
    _write_manifest as _write_manifest,
)
from .sde_download import (
    _write_yaml_atomic as _write_yaml_atomic,
)
from .sde_download import (
    _zip_build_number as _zip_build_number,
)
from .sde_download import (
    _zip_is_usable as _zip_is_usable,
)
from .sde_download import (
    _zip_layout_source as _zip_layout_source,
)
from .sde_download import (
    _zip_layout_source_quiet as _zip_layout_source_quiet,
)
from .sde_download import (
    _zip_member_name as _zip_member_name,
)
from .sde_download import (
    cached_sde_build as cached_sde_build,
)
from .sde_download import (
    ensure_sde_cache as ensure_sde_cache,
)
from .sde_download import (
    ensure_sde_zip as ensure_sde_zip,
)
from .sde_download import (
    extract_zip_member_atomic as extract_zip_member_atomic,
)
from .sde_download import (
    fetch_latest_sde_build as fetch_latest_sde_build,
)
from .sde_download import (
    get_sde_freshness as get_sde_freshness,
)
from .sde_download import (
    is_sde_stale as is_sde_stale,
)
from .sde_download import (
    sde_source as sde_source,
)
from .sde_download import (
    validate_zip_member as validate_zip_member,
)
from .sde_download import (
    warn_if_sde_stale as warn_if_sde_stale,
)
from .sde_download import (
    yaml_files_for as yaml_files_for,
)
from .sde_universe import (  # noqa: E402
    _attach_universe_geo as _attach_universe_geo,
)
from .sde_universe import (
    _build_name_map as _build_name_map,
)
from .sde_universe import (
    _flat_name_map as _flat_name_map,
)
from .sde_universe import (
    _flat_zip_systems as _flat_zip_systems,
)
from .sde_universe import (
    _localized_name as _localized_name,
)
from .sde_universe import (
    _normalize_system_dir as _normalize_system_dir,
)
from .sde_universe import (
    _parse_universe_chunk as _parse_universe_chunk,
)
from .sde_universe import (
    _parse_universe_chunk_with_names as _parse_universe_chunk_with_names,
)
from .sde_universe import (
    _universe_cache_has_names as _universe_cache_has_names,
)
from .sde_universe import (
    _universe_geo_maps as _universe_geo_maps,
)
from .sde_universe import (
    _universe_path_geo as _universe_path_geo,
)
from .sde_universe import (
    ensure_universe_cache as ensure_universe_cache,
)
from .sde_universe import (
    load_universe_geo as load_universe_geo,
)
from .sde_universe import (
    load_universe_geo_maps as load_universe_geo_maps,
)
from .sde_universe_parser import (
    _fast_parse_solarsystem_yaml as _fast_parse_solarsystem_yaml,
)
