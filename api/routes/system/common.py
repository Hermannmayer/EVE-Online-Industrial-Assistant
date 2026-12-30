"""系统路由共享常量、状态与无状态辅助函数。"""

from __future__ import annotations

import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from core.container import get_container
from core.logger import log

from .._i18n_text import is_english
from .._i18n_text import text as t

_RHINE_DEFAULTS: dict[str, Any] = {
    "accent": "orange",
    "bg_mode": "horizon",
    "transition": "iris",
    "logo_style": "cell",
    "splash_enabled": True,
    "toast_enabled": True,
}

_TRADE_HUBS = [
    {"name": "Jita", "label": "吉他 (Jita)", "region_id": 10000002},
    {"name": "Amarr", "label": "艾玛 (Amarr)", "region_id": 10000043},
    {"name": "Dodixie", "label": "多迪谢 (Dodixie)", "region_id": 10000032},
    {"name": "Rens", "label": "伦斯 (Rens)", "region_id": 10000030},
    {"name": "Hek", "label": "赫克 (Hek)", "region_id": 10000042},
]

_IMPLANT_SLOT_TITLES: dict[str, str] = {
    "A": "插槽 A — 生产与研究",
    "B": "插槽 B — 精炼与采矿",
    "C": "插槽 C — 通用",
}

_IMPLANT_SLOT_TITLES_EN: dict[str, str] = {
    "A": "Slot A — production & research",
    "B": "Slot B — refining & mining",
    "C": "Slot C — general",
}

_DEFAULT_HANGAR_KEY_MAP = {
    "research": "default_research_hangar_id",
    "mat": "default_mat_hangar_id",
    "output": "default_deposit_hangar_id",
    "trade": "default_trade_hangar_id",
}

_REFINING_BASE_SKILLS = frozenset({"提炼学概论", "提炼效率理论"})

_ESI_PROBE_CACHE: dict[str, Any] = {"ts": 0.0, "ok": False, "detail": "未探测"}
_ESI_PROBE_LOCK = threading.Lock()
_CHAR_CONFIG_LOCK = threading.RLock()

_SYNC_DOMAIN_LABELS_EN: dict[str, str] = {
    "prices": "Live prices & global PLEX",
    "history": "Daily history backfill",
    "industry": "Solar system industry cost indices",
    "lp_store": "NPC corporation LP store catalog",
    "assets": "Character hangars & blueprint assets",
}

_SYNC_STATUS_LABELS_EN: dict[str, str] = {
    "fresh": "Up to date",
    "stale": "Stale",
    "never": "Never synced",
    "ok": "OK",
    "partial": "Partial",
    "error": "Failed",
    "skipped": "Skipped",
    "triggered": "Triggered",
    "cancelled": "Cancelled",
}


def _size_mb(path_str: str) -> float:
    p = Path(path_str)
    if not p.exists():
        return 0.0
    return round(p.stat().st_size / (1024 * 1024), 2)


def _format_sync_domain(item: dict[str, Any]) -> dict[str, Any]:
    age_text = item.get("ageText")
    if is_english():
        age_text = _english_age_text(item.get("lastSyncTs")) or age_text
    is_fresh = bool(item.get("isFresh", False))
    key = item.get("key", "")
    label = item.get("label", "")
    status = item.get("status", "")
    if is_english():
        label = _SYNC_DOMAIN_LABELS_EN.get(str(key), label)
        status = _SYNC_STATUS_LABELS_EN.get(str(status), status)
    return {
        "domain": key,
        "key": key,
        "label": label,
        "source": item.get("source", ""),
        "ageText": age_text,
        "last_updated": age_text,
        "isFresh": is_fresh,
        "stale": not is_fresh,
        "status": status,
        "summary": item.get("summary", ""),
    }


def _format_status_row(item: dict[str, Any]) -> dict[str, Any]:
    row = _format_sync_domain(item)
    row["ttlSeconds"] = item.get("ttlSeconds", 0)
    row["autoEnabled"] = bool(item.get("autoEnabled", False))
    row["nextDueSeconds"] = item.get("nextDueSeconds", 0)
    row["options"] = item.get("options") if isinstance(item.get("options"), dict) else {}
    row["description"] = item.get("description", "")
    row["lastSyncTs"] = item.get("lastSyncTs", 0.0)
    return row


def _english_age_text(last_sync_ts: Any) -> str:
    """把最后同步时间戳渲染成英文相对时间；无时间戳返回空串（调用方回退原 ageText）。"""
    if last_sync_ts is None:
        return ""
    try:
        ts = float(last_sync_ts)
    except (TypeError, ValueError):
        return ""
    if ts <= 0:
        return "Never synced"
    delta = max(0, int(time.time() - ts))
    if delta < 60:
        return "Just now"
    if delta < 3600:
        return f"{delta // 60} min ago"
    if delta < 86400:
        return f"{delta // 3600} h ago"
    return f"{delta // 86400} d ago"


def _localized_trade_hubs() -> list[dict[str, Any]]:
    """贸易中心常量：en-US 的 label 用英文名，其余字段与顺序不变。"""
    if not is_english():
        return _TRADE_HUBS
    return [{**hub, "label": str(hub["name"])} for hub in _TRADE_HUBS]


def _implant_slot_titles() -> dict[str, str]:
    """植入体插槽标题：en-US 返回英文标题。"""
    return _IMPLANT_SLOT_TITLES_EN if is_english() else _IMPLANT_SLOT_TITLES


def _remove_temp_file(path_str: str) -> None:
    try:
        Path(path_str).unlink(missing_ok=True)
    except OSError:
        log.debug("清理临时导出备份文件失败: %s", path_str, exc_info=True)


def _invalidate_scoring_caches() -> None:
    try:
        from services.market.scoring_service import invalidate_cache

        invalidate_cache()
        get_container().scoring_service().invalidate_cache()
    except Exception:
        log.warning("价格更新后清理 scoring_service 缓存失败", exc_info=True)


def _probe_esi_status(timeout_s: float = 3.0) -> tuple[bool, str]:
    from core.outbound_http import OutboundPolicy, open_url

    req = urllib.request.Request(
        "https://esi.evetech.net/status/",
        headers={"User-Agent": "EVE-Industrial-Assistant/init-probe"},
        method="GET",
    )
    try:
        with open_url(req, policy=OutboundPolicy.TRUSTED_API, timeout=timeout_s, max_retries=0) as resp:
            if resp.status == 200:
                return True, t("ESI 连接正常", "ESI connection OK")
            return False, t(f"ESI 返回 HTTP {resp.status}", f"ESI returned HTTP {resp.status}")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        log.debug("ESI 连通探测失败", exc_info=True)
        return False, t(f"ESI 不可达：{exc}", f"ESI unreachable: {exc}")


def _format_init_step_detail(step_key: str, done: bool) -> str:
    if done:
        return t("已就绪", "Ready")
    hints = {
        "schema": t("待建表或迁移", "Tables or migrations pending"),
        "items": t("物品表或市场树未就绪", "Item table or market tree not ready"),
        "price_baseline": t("market_prices 为空", "market_prices is empty"),
        "blueprints": t("蓝图数据未就绪", "Blueprint data not ready"),
        "implants": t("植入体 dogma 数据未就绪", "Implant dogma data not ready"),
        "icons": t("图标缓存未达 80%", "Icon cache below 80%"),
        "industry": t("工业系统成本指数未就绪", "Industry system cost indices not ready"),
        "rigs": t("结构改装件数据未就绪", "Structure rig data not ready"),
        "sde_core": t("SDE 星系/空间站/精炼数据未就绪", "SDE solar system/station/refining data not ready"),
        "sde_data": t("SDE 分类或蓝图名未就绪", "SDE categories or blueprint names not ready"),
    }
    return hints.get(step_key, t("待初始化", "Pending initialization"))
