"""系统路由共享常量、状态与无状态辅助函数。"""

from __future__ import annotations

import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from core.container import get_container
from core.logger import log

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

_DEFAULT_HANGAR_KEY_MAP = {
    "research": "default_research_hangar_id",
    "mat": "default_mat_hangar_id",
    "output": "default_deposit_hangar_id",
    "trade": "default_trade_hangar_id",
}

_REFINING_BASE_SKILLS = frozenset({"提炼学概论", "提炼效率理论"})

_ESI_PROBE_CACHE: dict[str, Any] = {"ts": 0.0, "ok": False, "detail": "未探测"}


def _size_mb(path_str: str) -> float:
    p = Path(path_str)
    if not p.exists():
        return 0.0
    return round(p.stat().st_size / (1024 * 1024), 2)


def _format_sync_domain(item: dict[str, Any]) -> dict[str, Any]:
    age_text = item.get("ageText")
    is_fresh = bool(item.get("isFresh", False))
    return {
        "domain": item.get("key", ""),
        "key": item.get("key", ""),
        "label": item.get("label", ""),
        "source": item.get("source", ""),
        "ageText": age_text,
        "last_updated": age_text,
        "isFresh": is_fresh,
        "stale": not is_fresh,
        "status": item.get("status", ""),
        "summary": item.get("summary", ""),
    }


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
    req = urllib.request.Request(
        "https://esi.evetech.net/status/",
        headers={"User-Agent": "EVE-Industrial-Assistant/init-probe"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            if resp.status == 200:
                return True, "ESI 连接正常"
            return False, f"ESI 返回 HTTP {resp.status}"
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        log.debug("ESI 连通探测失败", exc_info=True)
        return False, f"ESI 不可达：{exc}"


def _format_init_step_detail(step_key: str, done: bool) -> str:
    if done:
        return "已就绪"
    hints = {
        "schema": "待建表或迁移",
        "items": "物品表或市场树未就绪",
        "price_baseline": "market_prices 为空",
        "blueprints": "蓝图数据未就绪",
        "implants": "植入体 dogma 数据未就绪",
        "icons": "图标缓存未达 80%",
        "industry": "工业系统成本指数未就绪",
        "rigs": "结构改装件数据未就绪",
        "sde_core": "SDE 星系/空间站/精炼数据未就绪",
        "sde_data": "SDE 分类或蓝图名未就绪",
    }
    return hints.get(step_key, "待初始化")
