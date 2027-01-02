"""用户设置集中读写 — settings.json。

现有各调用方（TopToolbar 等）各自 json 读改写同一文件，本模块提供集中读写，
不强迁既有调用方；新增的默认机库设置等统一走这里。
"""

import copy
import locale
import os
import threading
from collections.abc import Callable
from datetime import datetime

from core.logger import log
from core.paths import data_dir
from services.infra.json_store import read_json_strict, write_json

_INITIAL_SETTINGS_PATH = os.path.join(data_dir(), "settings.json")
SETTINGS_PATH = _INITIAL_SETTINGS_PATH
_SETTINGS_LOCK = threading.RLock()
_SETTINGS_CACHE: tuple[tuple[str, int, int], dict] | None = None


def _settings_path() -> str:
    """运行期解析 `settings.json` 路径（兼容测试 monkeypatch `SETTINGS_PATH` 与 `EVE_ASSISTANT_APP_ROOT`）。"""
    if SETTINGS_PATH != _INITIAL_SETTINGS_PATH:
        return SETTINGS_PATH
    return os.path.join(data_dir(), "settings.json")


# settings.json 结构版本：键结构变更时 +1，并在 _SETTINGS_MIGRATIONS 注册升级函数。
# v0→v1：无实际结构变更，仅落 settings_version 键，为后续迁移留版本基准。
SETTINGS_SCHEMA_VERSION = 1
_SETTINGS_MIGRATIONS: dict[int, Callable[[dict], dict]] = {}

#: 界面/物品显示名支持的实际语言代码。
SUPPORTED_LANGUAGES: tuple[str, ...] = ("zh-CN", "en-US")
#: settings.json 中 language 字段允许的值（含自动跟随系统语言）。
SUPPORTED_LANGUAGE_SETTINGS: tuple[str, ...] = ("auto", "zh-CN", "en-US")
DEFAULT_LANGUAGE = "zh-CN"
DEFAULT_LANGUAGE_SETTING = "auto"


def detect_system_language() -> str:
    """探测操作系统语言环境，含 zh 或 chinese 返回 zh-CN，否则返回 en-US。"""
    candidates: list[str] = []
    for getter in (locale.getlocale, locale.getdefaultlocale):
        try:
            loc = getter()
        except Exception:
            loc = None
        if isinstance(loc, tuple) and loc:
            if loc[0]:
                candidates.append(str(loc[0]))
        elif isinstance(loc, str) and loc:
            candidates.append(loc)
    for env_key in ("LC_ALL", "LANG", "LANGUAGE"):
        val = os.environ.get(env_key)
        if val:
            candidates.append(val)
    for raw in candidates:
        low = raw.strip().lower()
        if "zh" in low or "chinese" in low:
            return "zh-CN"
    return "en-US"


def normalize_language_setting(value: object) -> str:
    """把任意设置值归一为 `auto` / `zh-CN` / `en-US`；缺失或非法回落 `auto`。"""
    text = str(value or "").strip()
    if text in SUPPORTED_LANGUAGE_SETTINGS:
        return text
    return DEFAULT_LANGUAGE_SETTING


def get_language_setting() -> str:
    """读取 settings.language 原始设置值（`auto` | `zh-CN` | `en-US`）。"""
    return normalize_language_setting(_load_settings_readonly().get("language"))


def normalize_language(value: object) -> str:
    """把任意设置值解析为实际受支持的语言代码；`auto` 或缺失时跟随系统语言。"""
    text = str(value or "").strip()
    if text in SUPPORTED_LANGUAGES:
        return text
    if text == "auto" or not text:
        return detect_system_language()
    return DEFAULT_LANGUAGE


def get_language() -> str:
    """读取界面/物品显示名实际生效语言（`auto` 会解析为 `zh-CN` 或 `en-US`）。"""
    return normalize_language(get_language_setting())


def _migrate_settings(data: dict) -> dict:
    """惰性升级 settings 结构：版本 < CURRENT 时逐级迁移并落盘。

    迁移函数只做键名映射/结构调整，保留所有未知键，绝不丢弃用户数据。
    """
    version = int(data.get("settings_version", 0) or 0)
    if version >= SETTINGS_SCHEMA_VERSION:
        return data
    for v in range(version, SETTINGS_SCHEMA_VERSION):
        mig = _SETTINGS_MIGRATIONS.get(v)
        if mig:
            data = mig(data) or data
    data["settings_version"] = SETTINGS_SCHEMA_VERSION
    _write_all(data)
    return data


def _read_raw() -> dict | None:
    """读原始 JSON：文件不存在 → {}；存在但读不出来（损坏/被占用）→ None。

    区分这两种情况很重要：写入前的 read-modify-write 只有在「文件不存在」时
    才可以从空字典起步；「读失败」时若也当作空，就会把用户其余设置全部抹掉。
    """
    data, failed = read_json_strict(_settings_path())
    if failed:
        return None
    if data is None:
        return {}
    return data if isinstance(data, dict) else None


def _backup_corrupt() -> None:
    """settings.json 读不出来时先另存现场，再让调用方重建。"""
    settings_file = _settings_path()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = f"{settings_file}.corrupt-{stamp}"
    try:
        os.replace(settings_file, backup)
        log.warning("settings.json 无法解析，已备份为 %s 后重建", backup)
    except OSError:
        log.exception("备份损坏的 settings.json 失败")


def _settings_cache_key() -> tuple[str, int, int] | None:
    """settings.json 的缓存键 `(path, mtime_ns, size)`；文件不存在或不可 stat 返回 None。"""
    settings_file = _settings_path()
    try:
        st = os.stat(settings_file)
    except OSError:
        return None
    return (str(settings_file), st.st_mtime_ns, st.st_size)


def _invalidate_settings_cache() -> None:
    """清空进程内 settings 缓存。"""
    global _SETTINGS_CACHE
    _SETTINGS_CACHE = None


def _refresh_settings_cache(data: dict) -> None:
    """以当前文件 stat 为键刷新缓存；data 须与刚落盘的内容一致。"""
    global _SETTINGS_CACHE
    key = _settings_cache_key()
    _SETTINGS_CACHE = (key, copy.deepcopy(data)) if key is not None else None


def _load_settings_readonly() -> dict:
    """内部只读访问缓存的 settings 字典（禁止调用方修改返回值）。"""
    with _SETTINGS_LOCK:
        key = _settings_cache_key()
        if key is None:
            _invalidate_settings_cache()
            return {}
        cached = _SETTINGS_CACHE
        if cached is not None and cached[0] == key:
            return cached[1]
        data = _read_raw()
        if data is None:
            _invalidate_settings_cache()
            return {}
        data = _migrate_settings(data)
        _refresh_settings_cache(data)
        return _SETTINGS_CACHE[1] if _SETTINGS_CACHE is not None else data


def load_settings() -> dict:
    """读取 settings.json，文件不存在或损坏时返回 {}；结构过期时先升级再返回。

    以 `(path, mtime_ns, size)` 为键做进程内缓存，命中时返回深拷贝，
    调用方修改返回值不会污染缓存；读失败的结果不缓存。
    """
    return copy.deepcopy(_load_settings_readonly())


def _write_all(data: dict) -> None:
    """全量写盘（含删除键），通过临时文件 + fsync + os.replace 原子替换。"""
    with _SETTINGS_LOCK:
        write_json(_settings_path(), data, indent=2, fsync=True)
        _invalidate_settings_cache()


def save_settings(data: dict) -> None:
    """read-modify-write：把传入键合并进现有 settings.json（保留其它键）。

    读取失败（文件损坏/被占用）时先备份现场再重建，绝不用空字典静默覆盖——
    否则一次读失败就会丢掉用户全部设置。
    """
    with _SETTINGS_LOCK:
        merged = _read_raw()
        if merged is None:
            _backup_corrupt()
            merged = {}
        merged.update(data or {})
        _write_all(merged)
        _refresh_settings_cache(merged)


def update_settings(mutator: Callable[[dict], dict | None]) -> dict:
    """在 `_SETTINGS_LOCK` 内原子执行读-改-写，避免并发请求互相覆盖丢失更新。"""
    with _SETTINGS_LOCK:
        current = _read_raw()
        if current is None:
            _backup_corrupt()
            current = {}
        current = _migrate_settings(current)
        result = mutator(current)
        if isinstance(result, dict):
            current = result
        _write_all(current)
        _refresh_settings_cache(current)
        return copy.deepcopy(current)


def get_default_hangar_id(key: str) -> int | None:
    """读取默认机库设置（default_*_hangar_id 键）。"""
    value = _load_settings_readonly().get(key)
    return int(value) if value is not None else None


def set_default_hangar_id(key: str, hangar_id: int | None) -> None:
    """写默认机库设置；None 时删除该键（对齐 TopToolbar -1 pop 语义）。

    注意：删除键必须全量写盘，不能走 save_settings 的 read-modify-write
    （后者会重新读盘，把待删除的键又合并回来）。
    """
    with _SETTINGS_LOCK:
        data = _read_raw()
        if data is None:
            _backup_corrupt()
            data = {}
        if hangar_id is None:
            data.pop(key, None)
        else:
            data[key] = int(hangar_id)
        _write_all(data)


# ════════════════════════════════════════════════════════════════
#  价格来源设置（与生产规划页工具栏「双行价格设置」共用同一份 settings.json）
# ════════════════════════════════════════════════════════════════


def _price_setting_defaults() -> dict:
    """价格设置的默认值（hub 取贸易中心列表首项）。"""
    from core.constants import TRADE_HUBS

    hub = TRADE_HUBS[0] if TRADE_HUBS else "Jita"
    return {
        "mat_hub": hub,
        "mat_price_type": "sell",
        "mat_mult": 1.0,
        "prod_hub": hub,
        "prod_price_type": "sell",
        "prod_mult": 1.0,
    }


def get_price_settings() -> dict:
    """价格来源设置 {mat_hub, mat_price_type, mat_mult, prod_hub, prod_price_type, prod_mult}。

    **必须补齐缺失键**，不能只回吐 settings.json 里存了什么：调用方普遍写成
    `ps["mat_hub"]`（旧实现由工具栏控件保证全量键），没存过设置的用户会拿到空
    dict，那些下标访问立刻 KeyError —— 实测会让工业页**整页加载失败**（报 'mat_hub'）。
    """
    raw_stored = _load_settings_readonly().get("price_settings")
    stored = raw_stored if isinstance(raw_stored, dict) else {}
    merged = _price_setting_defaults()
    merged.update({k: v for k, v in stored.items() if k in merged})
    return merged


def get_material_price_mult() -> float:
    """材料价格调整系数（默认 1.0）。

    仓库页的成本定价控件与生产规划页工具栏共用**同一个**值：一处改，另一处跟着变。
    非数值 / 缺失 / 非正数一律回落 1.0（settings.json 可手改，不能信）。
    """
    raw = get_price_settings().get("mat_mult")
    try:
        value = float(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 1.0
    return value if value > 0 else 1.0


def set_material_price_mult(value: float) -> None:
    """写回材料价格调整系数（读-改-写，只动 price_settings.mat_mult，保留其它键）。"""
    with _SETTINGS_LOCK:
        settings = load_settings()
        price_settings = dict(settings.get("price_settings") or {})
        price_settings["mat_mult"] = float(value)
        save_settings({"price_settings": price_settings})


_MATERIAL_PRICE_OVERRIDES_KEY = "material_price_overrides"


def get_material_price_overrides() -> dict[int, str]:
    """读取单品采购定价方向覆写 `{type_id: 'buy'|'sell'}`。"""
    raw = _load_settings_readonly().get(_MATERIAL_PRICE_OVERRIDES_KEY) or {}
    if not isinstance(raw, dict):
        return {}
    out: dict[int, str] = {}
    for k, v in raw.items():
        try:
            tid = int(k)
        except (TypeError, ValueError):
            continue
        direction = str(v or "").strip().lower()
        if tid > 0 and direction in ("buy", "sell"):
            out[tid] = direction
    return out


def set_material_price_override(type_id: int, order_type: str | None) -> dict[int, str]:
    """写入或清除单品采购定价方向覆写；传入 None/''/'auto' 时恢复分级默认。"""
    tid = int(type_id)
    direction = str(order_type or "").strip().lower()
    with _SETTINGS_LOCK:
        raw = dict(load_settings().get(_MATERIAL_PRICE_OVERRIDES_KEY) or {})
        if direction in ("buy", "sell"):
            raw[str(tid)] = direction
        else:
            raw.pop(str(tid), None)
        save_settings({_MATERIAL_PRICE_OVERRIDES_KEY: raw})
    return get_material_price_overrides()


_MIN_MAKE_SAVE_PCT_KEY = "min_make_save_pct"


def get_min_make_save_pct() -> float:
    """读取自制推荐的最小省钱率门槛（百分比，默认 5.0，范围 0.0~50.0）。"""
    raw = _load_settings_readonly().get(_MIN_MAKE_SAVE_PCT_KEY)
    try:
        val = float(raw) if raw is not None else 5.0
    except (TypeError, ValueError):
        return 5.0
    return max(0.0, min(50.0, val))


def set_min_make_save_pct(value: float) -> float:
    """写入自制推荐的最小省钱率门槛（百分比，自动钳制在 0.0~50.0）。"""
    clamped = max(0.0, min(50.0, float(value)))
    with _SETTINGS_LOCK:
        save_settings({_MIN_MAKE_SAVE_PCT_KEY: round(clamped, 2)})
    return clamped


_MIN_MAKE_SAVE_ISK_KEY = "min_make_save_isk"
_BUY_ORDER_BROKER_PCT_KEY = "buy_order_broker_pct"
_MIN_BUY_NET_SAVE_PCT_KEY = "min_buy_net_save_pct"
_MIN_BUY_NET_SAVE_ISK_KEY = "min_buy_net_save_isk"


def get_min_make_save_isk() -> float:
    """读取自制推荐的最小绝对省钱额门槛（ISK，默认 5,000,000）。"""
    raw = _load_settings_readonly().get(_MIN_MAKE_SAVE_ISK_KEY)
    try:
        val = float(raw) if raw is not None else 5_000_000.0
    except (TypeError, ValueError):
        return 5_000_000.0
    return max(0.0, min(1_000_000_000.0, val))


def set_min_make_save_isk(value: float) -> float:
    """写入自制推荐的最小绝对省钱额门槛（ISK，范围 0~1e9）。"""
    clamped = max(0.0, min(1_000_000_000.0, float(value)))
    with _SETTINGS_LOCK:
        save_settings({_MIN_MAKE_SAVE_ISK_KEY: round(clamped, 2)})
    return clamped


def resolve_char_buy_broker_pct(hub: str = "Jita") -> tuple[float, str]:
    """按首个角色的技能与市场声望计算买单中介费率(%)，返回 (费率, 来源名)。"""
    try:
        from core.eve_formulas import calc_broker_rate
        from services.esi.char_config_resolver import get_character_list, resolve_char_config

        chars = get_character_list()
        if not chars:
            return 3.0, "默认基础"
        ch = chars[0]
        cfg = resolve_char_config(char_name=ch) or {}
        skills = cfg.get("skills") or {}
        market_data = (cfg.get("market") or {}).get(str(hub or "Jita").lower(), {})
        rate = calc_broker_rate(skills, market_data)
        return round(max(0.0, float(rate)), 2), ch
    except Exception:
        log.debug("解析角色买单中介费率失败，使用默认基础费率", exc_info=True)
        return 3.0, "默认基础"


def get_buy_order_broker_info(hub: str = "Jita") -> tuple[float, str, bool]:
    """返回挂买单中介费率详情：(生效费率%, 来源角色名或'手动设定', 是否手动覆盖)。"""
    raw = _load_settings_readonly().get(_BUY_ORDER_BROKER_PCT_KEY)
    if raw is not None:
        try:
            return max(0.0, min(10.0, float(raw))), "手动设定", True
        except (TypeError, ValueError):
            pass
    rate, source = resolve_char_buy_broker_pct(hub)
    return rate, source, False


def get_buy_order_broker_pct(hub: str = "Jita") -> float:
    """读取挂买单评估时计入的中介费率（未手动设定时自动按角色技能与声望计算）。"""
    return get_buy_order_broker_info(hub)[0]


def set_buy_order_broker_pct(value: float | None) -> float | None:
    """写入或清除挂买单中介费率（传入 None 恢复自动读取角色技能）。"""
    if value is None:
        with _SETTINGS_LOCK:
            save_settings({_BUY_ORDER_BROKER_PCT_KEY: None})
        return None
    clamped = max(0.0, min(10.0, float(value)))
    with _SETTINGS_LOCK:
        save_settings({_BUY_ORDER_BROKER_PCT_KEY: round(clamped, 2)})
    return clamped


def get_min_buy_net_save_pct() -> float:
    """读取挂买单的最低净省钱率门槛（百分比，默认 2.0，范围 0.0~50.0）。"""
    raw = _load_settings_readonly().get(_MIN_BUY_NET_SAVE_PCT_KEY)
    try:
        val = float(raw) if raw is not None else 2.0
    except (TypeError, ValueError):
        return 2.0
    return max(0.0, min(50.0, val))


def set_min_buy_net_save_pct(value: float) -> float:
    """写入挂买单最低净省钱率门槛（百分比，自动钳制在 0.0~50.0）。"""
    clamped = max(0.0, min(50.0, float(value)))
    with _SETTINGS_LOCK:
        save_settings({_MIN_BUY_NET_SAVE_PCT_KEY: round(clamped, 2)})
    return clamped


def get_min_buy_net_save_isk() -> float:
    """读取挂买单的单品最低净省钱额门槛（ISK，默认 5,000,000）。"""
    raw = _load_settings_readonly().get(_MIN_BUY_NET_SAVE_ISK_KEY)
    try:
        val = float(raw) if raw is not None else 5_000_000.0
    except (TypeError, ValueError):
        return 5_000_000.0
    return max(0.0, min(1_000_000_000.0, val))


def set_min_buy_net_save_isk(value: float) -> float:
    """写入挂买单单品最低净省钱额门槛（ISK，范围 0~1e9）。"""
    clamped = max(0.0, min(1_000_000_000.0, float(value)))
    with _SETTINGS_LOCK:
        save_settings({_MIN_BUY_NET_SAVE_ISK_KEY: round(clamped, 2)})
    return clamped


_MANUAL_DECISION_PLAN_IDS_KEY = "manual_decision_plan_ids"


def get_manual_decision_plan_ids() -> set[int]:
    """读取用户已手动配置过拆解方案的母项计划 ID 集合（全表一键最优时跳过）。"""
    raw = _load_settings_readonly().get(_MANUAL_DECISION_PLAN_IDS_KEY) or []
    if not isinstance(raw, list):
        return set()
    out: set[int] = set()
    for item in raw:
        try:
            pid = int(item)
        except (TypeError, ValueError):
            continue
        if pid > 0:
            out.add(pid)
    return out


def set_plan_manual_decision(plan_id: int, is_manual: bool) -> set[int]:
    """标记或解除某条母项计划的手动拆解锁定。"""
    pid = int(plan_id)
    if pid <= 0:
        return get_manual_decision_plan_ids()
    with _SETTINGS_LOCK:
        cur = get_manual_decision_plan_ids()
        if is_manual:
            cur.add(pid)
        else:
            cur.discard(pid)
        save_settings({_MANUAL_DECISION_PLAN_IDS_KEY: sorted(cur)})
    return cur


_TARGET_CHILD_HOURS_KEY = "target_child_hours"


def get_target_child_hours() -> float:
    """读取拆解子项自动拆分并行的目标单线工期（小时，默认 24.0，0 表示不自动拆）。"""
    raw = _load_settings_readonly().get(_TARGET_CHILD_HOURS_KEY)
    try:
        val = float(raw) if raw is not None else 24.0
    except (TypeError, ValueError):
        return 24.0
    return max(0.0, min(720.0, val))


def set_target_child_hours(value: float) -> float:
    """写入拆解子项自动拆分并行的目标单线工期（小时，0~720）。"""
    clamped = max(0.0, min(720.0, float(value)))
    with _SETTINGS_LOCK:
        save_settings({_TARGET_CHILD_HOURS_KEY: round(clamped, 1)})
    return clamped


_BP_REUSE_STRATEGY_KEY = "bp_reuse_strategy"
_VALID_BP_REUSE_STRATEGIES = frozenset({"slot_saver", "speed", "clear_scraps"})
_IGNORE_TINY_SCRAPS_KEY = "ignore_tiny_scraps"


def get_bp_reuse_strategy() -> str:
    """读取蓝图复用与排线策略（slot_saver / speed / clear_scraps，默认 slot_saver）。"""
    raw = str(_load_settings_readonly().get(_BP_REUSE_STRATEGY_KEY) or "slot_saver")
    return raw if raw in _VALID_BP_REUSE_STRATEGIES else "slot_saver"


def set_bp_reuse_strategy(value: str) -> str:
    """持久化蓝图复用与排线策略。"""
    norm = str(value or "slot_saver")
    if norm not in _VALID_BP_REUSE_STRATEGIES:
        norm = "slot_saver"
    with _SETTINGS_LOCK:
        save_settings({_BP_REUSE_STRATEGY_KEY: norm})
    return norm


def get_ignore_tiny_scraps() -> bool:
    """读取是否默认跳过极小残图避免白占角色槽位（默认 True）。"""
    raw = _load_settings_readonly().get(_IGNORE_TINY_SCRAPS_KEY)
    return True if raw is None else bool(raw)


def set_ignore_tiny_scraps(value: bool) -> bool:
    """持久化是否默认跳过极小残图开关。"""
    flag = bool(value)
    with _SETTINGS_LOCK:
        save_settings({_IGNORE_TINY_SCRAPS_KEY: flag})
    return flag


#: ESI 同步是否把军团钱包计入总资产。**默认关**：军团钱包是共享账户，不是个人净资产；
#: 而且读它需要 `esi-wallet.read_corporation_wallets.v1`，角色还得有军团会计类角色。
_INCLUDE_CORP_WALLET_KEY = "esi_include_corp_wallet"


def get_include_corp_wallet() -> bool:
    """ESI 同步是否合计军团钱包（默认 False）。settings.json 可手改，只认真值。"""
    return _load_settings_readonly().get(_INCLUDE_CORP_WALLET_KEY) is True


def set_include_corp_wallet(value: bool) -> None:
    """写回「含军团钱包」开关（读-改-写，保留其它键）。"""
    save_settings({_INCLUDE_CORP_WALLET_KEY: bool(value)})


#: 上次 ESI 同步挂单的时刻（`YYYY-MM-DD HH:MM:SS` 本地时间）。
#: 日志导入拿它挡「比 ESI 还旧」的导出文件 —— 用旧的盖新的会把挂单和成交判断一起弄错。
_ESI_ORDERS_SYNCED_AT_KEY = "esi_orders_synced_at"


def get_esi_orders_synced_at() -> str:
    """上次 ESI 同步挂单的时刻；从没同步过返回空串（空串不挡任何导入）。

    固定宽度格式 → **字典序即时间序**，调用方直接字符串比较即可。
    """
    raw = _load_settings_readonly().get(_ESI_ORDERS_SYNCED_AT_KEY)
    return str(raw) if isinstance(raw, str) else ""


def set_esi_orders_synced_at(value: str) -> None:
    """记下 ESI 同步挂单的时刻（读-改-写，保留其它键）。"""
    save_settings({_ESI_ORDERS_SYNCED_AT_KEY: str(value)})


# ── 用户数据备份（设置页「备份」标签）─────────────────────────────
# 只备份 user.db（生产计划/机库/库存/蓝图绑定/ESI 令牌…）：
# reference.db 与 blueprint.db 是可重下发的 SDE 缓存、market.db 是行情缓存，重建即可。

_BACKUP_ENABLED_KEY = "backup_enabled"
_BACKUP_KEEP_KEY = "backup_keep"
_LAST_BACKUP_DATE_KEY = "last_backup_date"

#: 保留份数的白名单（设置页只给这几个选项）。手改 settings.json 写成别的值一律回落默认。
BACKUP_KEEP_ALLOWED: tuple[int, ...] = (3, 5, 10, 20)
BACKUP_KEEP_DEFAULT = 5


def get_backup_enabled() -> bool:
    """是否每天自动备份用户数据。**默认开**：这是保护性功能，默认关掉就没人受益。"""
    raw = _load_settings_readonly().get(_BACKUP_ENABLED_KEY)
    return True if raw is None else raw is True


def set_backup_enabled(value: bool) -> None:
    """写回「每天自动备份」开关（读-改-写，保留其它键）。"""
    save_settings({_BACKUP_ENABLED_KEY: bool(value)})


def get_backup_keep() -> int:
    """最大保留备份份数。非数值 / 不在白名单 → 回落 ``BACKUP_KEEP_DEFAULT``。"""
    try:
        value = int(_load_settings_readonly().get(_BACKUP_KEEP_KEY))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return BACKUP_KEEP_DEFAULT
    return value if value in BACKUP_KEEP_ALLOWED else BACKUP_KEEP_DEFAULT


def set_backup_keep(value: int) -> None:
    """写回保留份数；不在白名单内按默认值落盘（UI 只给白名单选项，这里兜住手改）。"""
    keep = int(value)
    save_settings({_BACKUP_KEEP_KEY: keep if keep in BACKUP_KEEP_ALLOWED else BACKUP_KEEP_DEFAULT})


def get_last_backup_date() -> str:
    """上次自动备份的日期（``YYYY-MM-DD``）；从没备过返回空串。

    固定宽度格式 → **字典序即时间序**，调用方直接字符串相等比较即可。
    """
    raw = _load_settings_readonly().get(_LAST_BACKUP_DATE_KEY)
    return str(raw) if isinstance(raw, str) else ""


def set_last_backup_date(value: str) -> None:
    """记下本次自动备份的日期（读-改-写，保留其它键）。"""
    save_settings({_LAST_BACKUP_DATE_KEY: str(value)})


_DEFAULT_MARKET_SOURCE_KEY = "default_market_source"


def get_default_market_source() -> str:
    """读取全局默认市场源（内置五大星域返回短名如 'Jita'，自定义源返回 source_id）。"""
    raw = str(_load_settings_readonly().get(_DEFAULT_MARKET_SOURCE_KEY) or "").strip()
    if not raw:
        return "Jita"
    from services.market import market_source_registry as _ms_reg

    norm = _ms_reg.resolve_source_id(raw)
    return _ms_reg.source_id_to_hub_name(norm) or norm


def set_default_market_source(source_id: str) -> str:
    """保存全局默认市场源并返回规范化后的值。"""
    from services.market import market_source_registry as _ms_reg

    norm = _ms_reg.resolve_source_id(source_id)
    stored = _ms_reg.source_id_to_hub_name(norm) or norm
    save_settings({_DEFAULT_MARKET_SOURCE_KEY: stored})
    return stored
