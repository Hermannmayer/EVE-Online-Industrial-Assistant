"""库存与蓝图路由共享的常量与辅助函数。"""

from __future__ import annotations

from typing import Any

from core.constants import TRADE_HUB_IDS
from core.container import get_container
from core.logger import log
from domain.blueprint_sync import group_key
from services.industry import plan_execution
from services.infra import name_resolver, user_settings
from services.infra.database_manager import get_db
from services.storage import inventory_manager

from .._i18n_text import is_english, text

_PRICE_UNRELIABLE_TIP = (
    "该物品的市场深度立不住价：卖侧挂单量极小（或根本没有买盘），"
    "「最低卖单价」不代表能卖到的价；本行按卖单价的估值已不计入总额。"
)

_PRICE_UNRELIABLE_TIP_EN = (
    "This item's market depth cannot support its price: sell-side volume is tiny (or there are no buyers at all), "
    "so the lowest sell price is not a price you can actually achieve; this row's sell-price valuation is excluded "
    "from the total."
)


_DEFAULT_HANGAR_NAME = "默认机库"


def _ensure_tables() -> None:
    inventory_manager.init_db()


def _hub_region(hub: object) -> int:
    return TRADE_HUB_IDS.get(str(hub or ""), TRADE_HUB_IDS["Jita"])


def _positive_mult(raw: object, default: float = 1.0) -> float:
    try:
        value = float(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


def _normalize_import_mode(raw: object, default: str = "full") -> str:
    mode = str(raw or default).strip().lower()
    if mode in ("full", "overwrite", "sync"):
        return "full"
    return "incremental"


def _extract_ids(payload: dict[str, Any], *keys: str) -> list[int]:
    raw: Any = None
    for key in keys:
        if payload.get(key) is not None:
            raw = payload[key]
            break
    if not isinstance(raw, list):
        return []
    out: list[int] = []
    for item in raw:
        try:
            if item is not None:
                out.append(int(item))
        except (TypeError, ValueError):
            continue
    return list(dict.fromkeys(out))


def _format_mfg_time(secs: int | float | None) -> str:
    total = int(secs or 0)
    if total <= 0:
        return "-"
    h, m = divmod(total // 60, 60)
    d, h = divmod(h, 24)
    if d:
        return f"{d}d {h}h {m}m"
    return f"{h}h {m}m"


def _tech_label(level_num: int) -> str:
    if level_num == 3:
        return "T3"
    if level_num == 2:
        return "T2"
    return "T1"


def _parse_tech_filter(raw: str | None) -> int | None:
    text = str(raw or "all").strip().upper()
    if text in ("", "ALL", "全部"):
        return None
    if text in ("T1", "1"):
        return 1
    if text in ("T2", "2"):
        return 2
    if text in ("T3", "3"):
        return 3
    return None


def _item_display_name(item: dict[str, Any], language: str | None = None) -> str:
    """物品显示名：en-US 优先 en_name，zh-CN 沿用 display_name → zh_name → en_name → type_id。"""
    lang = language or name_resolver.current_item_language()
    if lang == "en-US":
        return str(item.get("en_name") or item.get("display_name") or item.get("zh_name") or item.get("type_id", ""))
    return str(item.get("display_name") or item.get("zh_name") or item.get("en_name") or item.get("type_id", ""))


def _load_hangars_enriched() -> tuple[list[dict[str, Any]], dict[int, str], dict[int, str]]:
    """读取全部机库并补全星系名与展示标签；空库时自动创建默认机库。"""
    _ensure_tables()
    raw_hangars = inventory_manager.get_hangars()
    default_name = text(_DEFAULT_HANGAR_NAME, "Default Hangar")
    if not raw_hangars:
        created_id = inventory_manager.create_hangar(default_name)
        if created_id > 0:
            raw_hangars = inventory_manager.get_hangars()
    system_ids = [int(h["solar_system_id"]) for h in raw_hangars if h.get("solar_system_id")]
    system_map: dict[int, str] = {}
    if system_ids:
        try:
            system_map = name_resolver.resolve_system_display_names_batch(system_ids)
        except Exception:
            log.warning("解析机库星系显示名失败，降级使用纯机库名", exc_info=True)
            system_map = {}

    from services.storage import hangar_service

    bindings_map = hangar_service.get_all_hangar_esi_bindings()
    enriched: list[dict[str, Any]] = []
    name_map: dict[int, str] = {}
    label_map: dict[int, str] = {}
    for h in raw_hangars:
        hid = int(h["id"])
        name = str(h.get("name") or "")
        sid = h.get("solar_system_id")
        sys_name = system_map.get(int(sid), "") if sid is not None else ""
        display_name = default_name if name == _DEFAULT_HANGAR_NAME else name
        display_label = f"{display_name} ({sys_name})" if sys_name else display_name
        row = {
            **h,
            "system_name": sys_name,
            "display_label": display_label,
            "label": display_label,
            "esi_binding": bindings_map.get(str(hid), {"mode": "manual"}),
        }
        enriched.append(row)
        name_map[hid] = name
        label_map[hid] = display_label
    return enriched, name_map, label_map


def _fetch_item_volumes(type_ids: list[int]) -> dict[int, float]:
    import sqlite3

    if not type_ids:
        return {}
    db = get_db()
    try:
        rows = db.query_by_ids(
            "ref",
            "SELECT type_id, volume FROM item WHERE type_id IN ({placeholders})",
            list(dict.fromkeys(type_ids)),
        )
    except sqlite3.OperationalError as exc:
        if "no such table" in str(exc).lower():
            log.debug("item 表尚未初始化，体积查询降级为空", exc_info=True)
            return {}
        raise
    return {int(r["type_id"]): float(r["volume"] or 0.0) for r in rows}


def _snapshot_hangar(hangar_id: int) -> tuple[dict[int, tuple[int, float]], dict[int, str]]:
    items = inventory_manager.get_items(hangar_id, include_derived=False)
    qty_cost = {int(it["type_id"]): (int(it["quantity"]), float(it.get("cost_price") or 0.0)) for it in items}
    lang = name_resolver.current_item_language()
    names = {int(it["type_id"]): _item_display_name(it, lang) for it in items}
    return qty_cost, names


def _snapshot_blueprints(hangar_id: int) -> tuple[dict[tuple[Any, ...], tuple[int, tuple[int, ...]]], dict[int, str]]:
    acc: dict[tuple[Any, ...], list[int]] = {}
    names: dict[int, str] = {}
    lang = name_resolver.current_item_language()
    for bp in inventory_manager.get_blueprints(hangar_id):
        bpid = int(bp["blueprint_type_id"])
        key = group_key(bpid, bool(bp["is_bpo"]), int(bp.get("me_level") or 0), int(bp.get("te_level") or 0))
        qty = max(int(bp.get("quantity") or 1), 0)
        acc.setdefault(key, []).extend([int(bp.get("runs") or 0)] * qty)
        if bp.get("zh_name") or bp.get("en_name"):
            names.setdefault(bpid, name_resolver.display_blueprint_name(bp.get("zh_name"), bp.get("en_name"), lang))
    return {k: (len(v), tuple(sorted(v))) for k, v in acc.items()}, names


def _build_blueprint_changes(
    before: dict[tuple[Any, ...], tuple[int, tuple[int, ...]]],
    after: dict[tuple[Any, ...], tuple[int, tuple[int, ...]]],
    names: dict[int, str],
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    lang = name_resolver.current_item_language()
    for key in sorted(set(before) | set(after)):
        b = before.get(key)
        a = after.get(key)
        if b == a:
            continue
        b_cnt, b_runs = b or (0, ())
        a_cnt, a_runs = a or (0, ())
        kind = text("原图", "BPO") if key[1] else text("拷贝", "BPC")
        attr = f"{kind}  ME{key[2]}  TE{key[3]}"
        values = sorted(set(a_runs or b_runs))
        if not key[1] and values:
            span = f"{values[0]}" if len(values) == 1 else f"{values[0]}~{values[-1]}"
            attr += text(f"  流程{span}", f"  Runs {span}")
        name = names.get(int(key[0]), f"ID:{key[0]}")
        if lang != "en-US":
            name = name_resolver.normalize_blueprint_zh_name(name)
        result.append(
            {
                "blueprint_type_id": int(key[0]),
                "is_bpo": bool(key[1]),
                "me_level": int(key[2]),
                "te_level": int(key[3]),
                "name": name,
                "attr": attr,
                "qty_before": b_cnt,
                "qty_after": a_cnt,
                "qty_delta": a_cnt - b_cnt,
                "runs_before": list(b_runs),
                "runs_after": list(a_runs),
            }
        )
    return result


def _bp_runs_differ(existing_rows: list[dict[str, Any]], clip_runs: list[int]) -> bool:
    old = sorted(int(r.get("runs") or 0) for r in existing_rows for _ in range(max(int(r.get("quantity") or 1), 0)))
    return old != sorted(int(u) for u in clip_runs)


def _bp_default_checked(existing_rows: list[dict[str, Any]], clip_runs: list[int], delta: int) -> bool:
    if delta < 0:
        return False
    if delta > 0:
        return True
    return _bp_runs_differ(existing_rows, clip_runs)


def _get_occupied_bp_ids() -> set[int]:
    try:
        return plan_execution.get_occupied_blueprint_ids(get_container().db)
    except Exception:
        log.warning("读取已占用蓝图集合失败，按空集合降级", exc_info=True)
        return set()


def _get_running_occupied_bp_ids() -> set[int]:
    try:
        return plan_execution.get_running_occupied_blueprint_ids(get_container().db)
    except Exception:
        log.warning("读取运行中产线占用蓝图集合失败，按空集合降级", exc_info=True)
        return set()


def _load_market_categories() -> list[dict[str, Any]]:
    categories: list[dict[str, Any]] = [{"id": None, "name": text("全部", "All")}]
    try:
        if is_english():
            rows = get_db().query_all(
                "ref",
                "SELECT market_group_id, COALESCE(NULLIF(en_name, ''), zh_name) AS name "
                "FROM market_tree WHERE parent_group_id IS NULL ORDER BY name",
            )
            for row in rows:
                if row["name"]:
                    categories.append({"id": int(row["market_group_id"]), "name": str(row["name"])})
        else:
            for mgid, name in get_container().item_repo.get_root_market_categories():
                if name:
                    categories.append({"id": int(mgid), "name": str(name)})
    except Exception:
        log.warning("加载市场分类根列表失败", exc_info=True)
    return categories


def _enrich_blueprints(
    blueprints: list[dict[str, Any]],
    hangar_names: dict[int, str],
) -> list[dict[str, Any]]:
    """为蓝图行批量补全产物信息、科技等级、状态与经济指标（14 列）。"""
    if not blueprints:
        return []
    tech_levels = inventory_manager.get_blueprint_tech_levels()
    reaction_ids = inventory_manager.get_blueprint_reaction_ids()
    occupied = _get_occupied_bp_ids()
    bp_type_ids = list(dict.fromkeys(int(bp["blueprint_type_id"]) for bp in blueprints))
    product_info = inventory_manager.get_blueprint_product_info_batch(bp_type_ids)

    product_ids = list(
        dict.fromkeys(int(info["product_type_id"]) for info in product_info.values() if info.get("product_type_id"))
    )
    market_groups: dict[int, int] = {}
    if product_ids:
        try:
            market_groups = get_container().blueprint_repo.get_product_market_groups(product_ids)
        except Exception:
            log.warning("读取蓝图产物市场分类失败", exc_info=True)
            market_groups = {}

    rows: list[dict[str, Any]] = []
    lang = name_resolver.current_item_language()
    for bp in blueprints:
        bpid = int(bp["blueprint_type_id"])
        hid = int(bp["hangar_id"])
        is_bpo = bool(bp.get("is_bpo"))
        info = product_info.get(bpid)
        prod_id = int(info["product_type_id"]) if info and info.get("product_type_id") else None
        prod_name = str(info["product_name"]) if info and info.get("product_name") else "-"
        prod_qty = int(info.get("product_quantity") or 1) if info else 1
        base_time = int(info.get("base_time") or 0) if info else 0

        zh_name = name_resolver.normalize_blueprint_zh_name(str(bp.get("zh_name") or ""))
        en_name = str(bp.get("en_name") or "")
        display_name = name_resolver.display_blueprint_name(bp.get("zh_name"), en_name, lang)
        if not display_name and prod_name and prod_name != "-":
            display_name = (
                prod_name
                if lang == "en-US"
                else name_resolver.normalize_blueprint_zh_name(
                    prod_name.replace(" II", "蓝图 II").replace(" I", "蓝图 I")
                )
            )
        if not display_name:
            display_name = f"ID:{bpid}"

        level_num = int(tech_levels.get(bpid, 1))
        runs_val = int(bp.get("runs") or 0)
        cost_per_run = float(bp.get("cost_per_run") or 0.0)
        if level_num not in (2, 3) or is_bpo:
            cost_per_run_text = "—"
        elif cost_per_run > 0:
            cost_per_run_text = f"{cost_per_run:,.0f} ISK"
        else:
            cost_per_run_text = "—"

        rows.append(
            {
                "id": int(bp["id"]),
                "blueprint_type_id": bpid,
                "type_id": bpid,
                "name": display_name,
                "display_name": display_name,
                "zh_name": display_name if lang == "en-US" else zh_name,
                "en_name": en_name,
                "hangar_id": hid,
                "hangar_name": hangar_names.get(hid, ""),
                "product_type_id": prod_id,
                "product_name": prod_name,
                "product_quantity": prod_qty,
                "is_bpo": is_bpo,
                "is_copy": not is_bpo,
                "occupied": int(bp["id"]) in occupied,
                "me_level": int(bp.get("me_level") or 0),
                "te_level": int(bp.get("te_level") or 0),
                "me": int(bp.get("me_level") or 0),
                "te": int(bp.get("te_level") or 0),
                "runs": runs_val,
                "runs_text": text("无限", "Infinite") if is_bpo else str(runs_val),
                "quantity": int(bp.get("quantity") or 1),
                "notes": str(bp.get("notes") or ""),
                "tech_level": _tech_label(level_num),
                "tech_level_num": level_num,
                "is_reaction": bpid in reaction_ids,
                "market_group_id": market_groups.get(prod_id) if prod_id is not None else None,
                "base_time": base_time,
                "mfg_time_text": _format_mfg_time(base_time),
                "cost_per_run": cost_per_run,
                "cost_per_run_text": cost_per_run_text,
            }
        )

    status_map = inventory_manager.get_blueprint_status_map(rows)
    settings = user_settings.get_price_settings()
    mat_region = _hub_region(settings.get("mat_hub"))
    prod_region = _hub_region(settings.get("prod_hub"))
    mat_price_type = str(settings.get("mat_price_type") or "sell")
    prod_price_type = str(settings.get("prod_price_type") or "sell")
    mat_mult = _positive_mult(settings.get("mat_mult"))
    prod_mult = _positive_mult(settings.get("prod_mult"))

    bp_materials = inventory_manager.get_blueprint_materials_batch(bp_type_ids)
    material_ids = sorted({int(mid) for mats in bp_materials.values() for mid, _qty in mats})
    c = get_container()
    repo = c.market_repo
    if mat_price_type == "tiered" and material_ids:
        from services.market import tiered_pricing

        tmap = tiered_pricing.get_tiered_prices(
            c.db,
            c.pricing_service,
            material_ids,
            hub=str(settings.get("mat_hub") or "Jita"),
            global_mode="tiered",
            overrides=user_settings.get_material_price_overrides(),
            mat_mult=mat_mult,
        )
        mat_prices = {tid: float(info["unit_price"]) for tid, info in tmap.items()}
        eff_mat_mult = 1.0
    else:
        mat_prices = dict(repo.get_prices_by_region(material_ids, mat_region, mat_price_type)) if material_ids else {}
        eff_mat_mult = mat_mult
    prod_prices = dict(repo.get_prices_by_region(product_ids, prod_region, prod_price_type)) if product_ids else {}

    for row in rows:
        status_text = status_map.get(row["id"], "-")
        row["status_text"] = status_text
        row["status"] = status_text

        materials = bp_materials.get(row["blueprint_type_id"], [])
        total_cost = sum(qty * mat_prices[mid] * eff_mat_mult for mid, qty in materials if mat_prices.get(mid))
        pid = row["product_type_id"]
        prod_price = prod_prices.get(pid) if pid is not None else None

        mat_cost: float | None = round(total_cost, 2) if total_cost > 0 else None
        revenue: float | None = (
            round(prod_price * prod_mult * row["product_quantity"], 2) if prod_price is not None else None
        )
        profit_per_run: float | None = (
            round(revenue - mat_cost, 2) if (revenue is not None and mat_cost is not None) else None
        )
        margin_pct: float | None = (
            round((revenue - mat_cost) / mat_cost * 100.0, 2) if (mat_cost and revenue is not None) else None
        )
        row["material_cost"] = mat_cost
        row["revenue"] = revenue
        row["profit_per_run"] = profit_per_run
        row["margin_pct"] = margin_pct
        row["margin"] = margin_pct
    return rows


def _normalize_bpc_runs_and_copies(bp: dict[str, Any], max_limit: int) -> tuple[int, int]:
    """将蓝图库存行归一化为 (单张流程数, 份数)。

    契约语义：
    - 原图 (is_bpo=True) 无单张流程概念，返回 (0, max(1, quantity))；
    - 拷贝 (is_bpo=False) 若 copies>1 且 raw_runs 远超单张上限 (max_limit + 9) 并能被 copies 整除，
      视为历史把总流程写入 runs 的堆叠数据，按 raw_runs // copies 还原单张流程。
    """
    copies = max(1, int(bp.get("quantity") or 1))
    if bool(bp.get("is_bpo")):
        return 0, copies
    raw_runs = max(1, int(bp.get("runs") or 1))
    if copies > 1 and max_limit > 0 and raw_runs > max_limit + 9 and raw_runs % copies == 0:
        return raw_runs // copies, copies
    return raw_runs, copies
