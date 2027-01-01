"""机库管理数据层 — 机库 CRUD、默认机库解析、工业配置与删除前引用改指。"""

import json
import os
import sqlite3
import threading

from core.container import get_container
from core.logger import log
from core.paths import data_dir
from services.infra.database_manager import DatabaseManager
from services.infra.json_store import read_json_strict, write_json

DEFAULT_HANGARS = ["矿仓", "组件仓", "产品仓", "通用仓库"]

# 保留模块级覆盖入口供测试 monkeypatch；默认 None 时按当前 data_dir() 动态解析
HANGAR_CONFIG_PATH: str | None = None


def _hangar_config_path() -> str:
    return HANGAR_CONFIG_PATH if HANGAR_CONFIG_PATH is not None else os.path.join(data_dir(), "hangar_config.json")


_ESI_BINDING_LOCK = threading.RLock()
_VALID_ESI_BINDING_MODES = ("manual", "personal", "corp")

_DEFAULT_HANGAR_SETTING_KEYS: dict[str, str] = {
    "default_research_hangar_id": "默认科研机库",
    "default_mat_hangar_id": "默认材料机库",
    "default_deposit_hangar_id": "默认产出机库",
    "default_trade_hangar_id": "默认商业机库",
}


def _default_db() -> DatabaseManager:
    """惰性获取 DatabaseManager（经容器，消除模块级单例双轨）。"""
    return get_container().db


def get_hangars(*, _db: DatabaseManager | None = None) -> list[dict]:
    """获取全部机库列表，按 id 升序返回；空库无表时降级返回空列表。"""
    try:
        with (_db or _default_db()).connect("user") as conn:
            c = conn.cursor()
            c.execute(
                "SELECT id, name, notes, solar_system_id, facility_type, facility_tax, rigs FROM hangars ORDER BY id"
            )
            return [
                {
                    "id": r[0],
                    "name": r[1],
                    "notes": r[2],
                    "solar_system_id": r[3],
                    "facility_type": r[4],
                    "facility_tax": r[5],
                    "rigs": r[6],
                }
                for r in c.fetchall()
            ]
    except sqlite3.OperationalError as exc:
        if "no such table" in str(exc).lower():
            log.debug("hangars 表尚未初始化，返回空列表", exc_info=True)
            return []
        raise


def create_hangar(name: str, solar_system_id: int | None = None, *, _db: DatabaseManager | None = None) -> int:
    """新建机库，返回新 id；写库失败时记录异常并返回 -1。"""
    try:
        with (_db or _default_db()).connect("user") as conn:
            c = conn.cursor()
            c.execute("INSERT INTO hangars (name, solar_system_id) VALUES (?, ?)", (name, solar_system_id))
            return c.lastrowid or 0
    except Exception:
        # 吞的是写库异常（INSERT hangars 失败）：返回 -1 是既有错误码，但写库失败必须留堆栈
        log.exception("创建机库失败 name=%s", name)
        return -1


def rename_hangar(hangar_id: int, name: str, *, _db: DatabaseManager | None = None) -> bool:
    """重命名机库，返回是否命中更新。"""
    with (_db or _default_db()).connect("user") as conn:
        c = conn.cursor()
        c.execute("UPDATE hangars SET name = ? WHERE id = ?", (name, hangar_id))
        return c.rowcount > 0


def update_hangar_system(hangar_id: int, solar_system_id: int | None, *, _db: DatabaseManager | None = None) -> bool:
    """设置机库所在星系（None 清除）。"""
    with (_db or _default_db()).connect("user") as conn:
        c = conn.cursor()
        c.execute("UPDATE hangars SET solar_system_id = ? WHERE id = ?", (solar_system_id, hangar_id))
        return c.rowcount > 0


def get_hangar_system_id(hangar_id: int | None, *, _db: DatabaseManager | None = None) -> int | None:
    """读取机库所在星系的 solar_system_id（无机库/未设置返回 None）。"""
    if not hangar_id:
        return None
    conn_mgr = _db or _default_db()
    with conn_mgr.connect("user") as conn:
        row = conn.execute("SELECT solar_system_id FROM hangars WHERE id = ?", (hangar_id,)).fetchone()
        return row[0] if row and row[0] is not None else None


def get_hangar_name(hangar_id: int | None, *, _db: DatabaseManager | None = None) -> str:
    """读取机库名称（无机库/未设置返回空串）。"""
    if not hangar_id:
        return ""
    try:
        with (_db or _default_db()).connect("user") as conn:
            row = conn.execute("SELECT name FROM hangars WHERE id = ?", (hangar_id,)).fetchone()
            return row[0] if row else ""
    except Exception:
        # 吞的是 sqlite 查询异常：返回空串是展示层降级，不阻断调用方
        log.warning("读取机库名失败 id=%s", hangar_id, exc_info=True)
        return ""


def get_default_mat_hangar_and_system(*, _db: DatabaseManager | None = None) -> tuple[int | None, int | None]:
    """返回 (默认材料机库 id, 其所在星系 id)。settings 未配置/读取失败 → (None, None)。

    供新建计划/加单写路径同时写 mat_hangar_id + solar_system_id 使用。
    星系查询失败（如 hangars 表未就绪）时降级返回 (机库 id, None)，不抛异常。
    """
    from services.infra import user_settings

    try:
        settings = user_settings.load_settings()
    except Exception:
        # 吞的是用户设置读取/解析异常：返回 (None, None) 是既有降级（按未设置处理）
        log.warning("读取默认材料机库设置失败，按未设置处理", exc_info=True)
        return None, None
    hid = settings.get("default_mat_hangar_id")
    try:
        return hid, get_hangar_system_id(hid, _db=_db)
    except Exception:
        # 吞的是机库星系查询异常（如 hangars/solar_system 表未就绪）：降级返回 (机库 id, None)
        log.warning("读取机库星系失败 hid=%s", hid, exc_info=True)
        return hid, None


def get_default_mat_hangar_system_id(*, _db: DatabaseManager | None = None) -> int | None:
    """从 settings.json 默认材料机库带出星系（无计划上下文的 SCI 依据）。"""
    return get_default_mat_hangar_and_system(_db=_db)[1]


def get_default_finished_hangar_id() -> int | None:
    """返回成品下产线默认入库机库 id：优先 `default_trade_hangar_id`，未配置回退 `default_deposit_hangar_id`。"""
    from services.infra import user_settings

    try:
        trade_hid = user_settings.get_default_hangar_id("default_trade_hangar_id")
        if trade_hid:
            return int(trade_hid)
        deposit_hid = user_settings.get_default_hangar_id("default_deposit_hangar_id")
        return int(deposit_hid) if deposit_hid else None
    except Exception:
        log.warning("读取默认成品入库机库设置失败，按未设置处理", exc_info=True)
        return None


def update_hangar_config(
    hangar_id: int,
    facility_type: str | None,
    facility_tax: float | None,
    rigs: list[int] | None,
    *,
    _db: DatabaseManager | None = None,
) -> bool:
    """更新机库工业配置（设施类型/设施税/改件）。rigs 存 JSON 数组。"""
    with (_db or _default_db()).connect("user") as conn:
        c = conn.cursor()
        c.execute(
            "UPDATE hangars SET facility_type=?, facility_tax=?, rigs=? WHERE id=?",
            (facility_type, facility_tax, json.dumps(rigs or []) if rigs is not None else None, hangar_id),
        )
        return c.rowcount > 0


def get_hangar_config(hangar_id: int | None, *, _db: DatabaseManager | None = None) -> dict:
    """读取机库工业配置 {facility_type, facility_tax, rigs: list[int]}；无机库/未配置返回默认。"""
    default: dict = {"facility_type": None, "facility_tax": None, "rigs": []}
    if not hangar_id:
        return default
    with (_db or _default_db()).connect("user") as conn:
        row = conn.execute(
            "SELECT facility_type, facility_tax, rigs FROM hangars WHERE id = ?",
            (hangar_id,),
        ).fetchone()
    if not row:
        return default
    try:
        rigs = json.loads(row[2]) if row[2] else []
        rigs = [int(r) for r in rigs] if isinstance(rigs, list) else []
    except (ValueError, TypeError):
        rigs = []
    return {"facility_type": row[0], "facility_tax": row[1], "rigs": rigs}


def hangar_references(hangar_id: int, *, _db: DatabaseManager | None = None) -> list[str]:
    """返回引用该机库的位置描述，如 ['默认材料机库', '3 条计划的材料机库']。

    用于删除机库前提示用户——删除会留下悬空引用（物品/蓝图由
    ON DELETE CASCADE 连带删除，但 settings 与计划的机库列不会）。
    """
    from services.infra import user_settings

    refs: list[str] = []
    settings = user_settings.load_settings()
    for key, label in _DEFAULT_HANGAR_SETTING_KEYS.items():
        val = settings.get(key)
        if val is not None and int(val) == hangar_id:
            refs.append(label)

    with (_db or _default_db()).connect("user") as conn:
        mat_plans = conn.execute(
            "SELECT COUNT(*) FROM production_plans WHERE mat_hangar_id = ?", (hangar_id,)
        ).fetchone()[0]
        dep_plans = conn.execute(
            "SELECT COUNT(*) FROM production_plans WHERE deposit_hangar_id = ?", (hangar_id,)
        ).fetchone()[0]
    if mat_plans:
        refs.append(f"{mat_plans} 条计划的材料机库")
    if dep_plans:
        refs.append(f"{dep_plans} 条计划的产出机库")
    return refs


def _is_missing_table_error(exc: sqlite3.OperationalError) -> bool:
    return "no such table" in str(exc).lower()


def _repoint_default_hangar_settings(old_id: int, new_id: int) -> int:
    from services.infra import user_settings

    changed = 0
    settings = user_settings.load_settings()
    for key in _DEFAULT_HANGAR_SETTING_KEYS:
        val = settings.get(key)
        if val is not None and int(val) == old_id:
            user_settings.set_default_hangar_id(key, new_id)
            changed += 1
    return changed


def repoint_hangar_references(old_id: int, new_id: int, *, _db: DatabaseManager | None = None) -> int:
    """把指向 old_id 的引用改指到 new_id，返回改动处数。

    先完成 SQLite 事务再更新 settings.json，避免数据库失败时留下配置与计划分裂。
    """
    changed = 0
    new_system = get_hangar_system_id(new_id, _db=_db)
    with (_db or _default_db()).connect("user") as conn:
        c = conn.cursor()
        c.execute(
            "UPDATE production_plans SET mat_hangar_id = ?, solar_system_id = ? WHERE mat_hangar_id = ?",
            (new_id, new_system, old_id),
        )
        changed += c.rowcount
        c.execute(
            "UPDATE production_plans SET deposit_hangar_id = ? WHERE deposit_hangar_id = ?",
            (new_id, old_id),
        )
        changed += c.rowcount
    changed += _repoint_default_hangar_settings(old_id, new_id)
    return changed


def delete_hangar(hangar_id: int, *, repoint_to: int | None = None, _db: DatabaseManager | None = None) -> bool:
    """删除机库及其物品（蓝图/物品由 ON DELETE CASCADE 连带删除）。

    repoint_to 非空时在同一 SQLite 事务内改指计划引用并删除机库，提交后再同步更新
    settings.json 与 hangar_config.json，避免中途失败造成引用分裂。
    """
    new_system = get_hangar_system_id(repoint_to, _db=_db) if repoint_to is not None else None
    with (_db or _default_db()).connect("user") as conn:
        c = conn.cursor()
        try:
            c.execute(
                "DELETE FROM plan_blueprint_bindings WHERE blueprint_id IN "
                "(SELECT id FROM user_blueprints WHERE hangar_id = ?)",
                (hangar_id,),
            )
            c.execute(
                "UPDATE production_plans SET assigned_blueprint_id = NULL "
                "WHERE assigned_blueprint_id IN (SELECT id FROM user_blueprints WHERE hangar_id = ?)",
                (hangar_id,),
            )
        except sqlite3.OperationalError as exc:
            if not _is_missing_table_error(exc):
                raise
            log.debug("清理机库蓝图绑定跳过（旧表不存在）", exc_info=True)
        try:
            if repoint_to is not None:
                c.execute(
                    "UPDATE production_plans SET mat_hangar_id = ?, solar_system_id = ? WHERE mat_hangar_id = ?",
                    (repoint_to, new_system, hangar_id),
                )
                c.execute(
                    "UPDATE production_plans SET deposit_hangar_id = ? WHERE deposit_hangar_id = ?",
                    (repoint_to, hangar_id),
                )
            else:
                c.execute("UPDATE production_plans SET mat_hangar_id = NULL WHERE mat_hangar_id = ?", (hangar_id,))
                c.execute(
                    "UPDATE production_plans SET deposit_hangar_id = NULL WHERE deposit_hangar_id = ?",
                    (hangar_id,),
                )
        except sqlite3.OperationalError as exc:
            if not _is_missing_table_error(exc):
                raise
            log.debug("清理机库悬空引用跳过（旧表不存在）", exc_info=True)
        c.execute("DELETE FROM inventory_items WHERE hangar_id = ?", (hangar_id,))
        c.execute("DELETE FROM hangars WHERE id = ?", (hangar_id,))
        deleted = c.rowcount > 0
    if repoint_to is not None:
        _repoint_default_hangar_settings(hangar_id, repoint_to)
    if deleted:
        delete_hangar_esi_binding(hangar_id)
    return deleted


def normalize_esi_binding(raw: object) -> dict:
    """规范化机库 ESI 绑定对象，保证 `mode` 合法且只保留约定字段。"""
    if not isinstance(raw, dict):
        return {"mode": "manual"}
    mode = str(raw.get("mode") or "manual").strip().lower()
    if mode not in _VALID_ESI_BINDING_MODES:
        mode = "manual"
    if mode == "manual":
        return {"mode": "manual"}
    binding: dict = {"mode": mode}
    for key in ("char_id", "corporation_id", "location_id"):
        val = raw.get(key)
        if val not in (None, "", 0):
            try:
                binding[key] = int(val)
            except (TypeError, ValueError):
                pass
    for key in ("char_name", "location_name", "location_flag", "division", "division_label", "last_synced_at"):
        val = raw.get(key)
        if val is not None:
            text = str(val).strip()
            if text:
                binding[key] = text
    for key in ("include_containers", "sync_blueprints"):
        if key in raw and raw.get(key) is not None:
            binding[key] = bool(raw.get(key))
    return binding


def _binding_source_key(binding: dict) -> tuple[str, int, int, str] | None:
    mode = str(binding.get("mode") or "manual").strip().lower()
    if mode not in ("personal", "corp"):
        return None
    owner = (
        int(binding.get("corporation_id") or binding.get("char_id") or 0)
        if mode == "corp"
        else int(binding.get("char_id") or 0)
    )
    loc = int(binding.get("location_id") or 0)
    flag = str(
        binding.get("location_flag") or binding.get("division") or ("CorpSAG1" if mode == "corp" else "Hangar")
    ).strip()
    if owner <= 0 or loc <= 0:
        return None
    return (mode, owner, loc, flag)


def get_all_hangar_esi_bindings() -> dict[str, dict]:
    """从 `hangar_config.json` 读取全部机库的 ESI 绑定映射（key 为机库 ID 字符串）。"""
    with _ESI_BINDING_LOCK:
        data, failed = read_json_strict(_hangar_config_path())
        if failed or not isinstance(data, dict):
            return {}
        raw_bindings = data.get("esi_bindings")
        if not isinstance(raw_bindings, dict):
            return {}
        return {str(k): normalize_esi_binding(v) for k, v in raw_bindings.items()}


def get_hangar_esi_binding(hangar_id: int | None) -> dict:
    """读取指定机库的 ESI 绑定配置；未配置时默认返回 `{\"mode\": \"manual\"}`。"""
    if not hangar_id:
        return {"mode": "manual"}
    return get_all_hangar_esi_bindings().get(str(int(hangar_id)), {"mode": "manual"})


def save_hangar_esi_binding(hangar_id: int, binding: object) -> dict:
    """将指定机库的 ESI 绑定持久化写入 `hangar_config.json`（不改 `user.db` schema）。"""
    normalized = normalize_esi_binding(binding)
    key = str(int(hangar_id))
    with _ESI_BINDING_LOCK:
        data, failed = read_json_strict(_hangar_config_path())
        merged = dict(data) if (not failed and isinstance(data, dict)) else {}
        bindings = dict(merged.get("esi_bindings") or {}) if isinstance(merged.get("esi_bindings"), dict) else {}
        if normalized["mode"] == "manual":
            bindings.pop(key, None)
        else:
            src_key = _binding_source_key(normalized)
            if src_key is not None:
                for other_hid, other_val in bindings.items():
                    if other_hid == key:
                        continue
                    if _binding_source_key(normalize_esi_binding(other_val)) == src_key:
                        raise ValueError(f"该 ESI 仓库/分部已被机库 #{other_hid} 绑定，请先解绑避免总净资产重复计算")
            bindings[key] = normalized
        merged["esi_bindings"] = bindings
        write_json(_hangar_config_path(), merged, indent=2, fsync=True)
    return normalized


def delete_hangar_esi_binding(hangar_id: int) -> None:
    """删除指定机库在 `hangar_config.json` 中的 ESI 绑定记录。"""
    key = str(int(hangar_id))
    with _ESI_BINDING_LOCK:
        data, failed = read_json_strict(_hangar_config_path())
        if failed or not isinstance(data, dict):
            return
        bindings = data.get("esi_bindings")
        if not isinstance(bindings, dict) or key not in bindings:
            return
        next_bindings = dict(bindings)
        next_bindings.pop(key, None)
        data = dict(data)
        data["esi_bindings"] = next_bindings
        write_json(_hangar_config_path(), data, indent=2, fsync=True)


def get_all_location_profiles() -> dict[str, dict]:
    """从 `hangar_config.json` 读取全部建筑级设施档案（key 为 `location_id` 字符串）。"""
    with _ESI_BINDING_LOCK:
        data, failed = read_json_strict(_hangar_config_path())
        if failed or not isinstance(data, dict):
            return {}
        raw = data.get("location_profiles")
        if not isinstance(raw, dict):
            return {}
        return {str(k): dict(v) for k, v in raw.items() if isinstance(v, dict)}


def get_location_profile(location_id: int | None) -> dict | None:
    """读取指定 `location_id` 的共享设施档案，不存在则返回 None。"""
    if not location_id or int(location_id) <= 0:
        return None
    return get_all_location_profiles().get(str(int(location_id)))


def save_location_profile_and_sync_hangars(
    location_id: int,
    *,
    location_name: str = "",
    solar_system_id: int | None = None,
    facility_type: str | None = None,
    facility_tax: float | None = None,
    rigs: list[int] | None = None,
    _db: DatabaseManager | None = None,
) -> dict:
    """持久化建筑级共享设施档案，并自动同步到该建筑下绑定的全部机库。"""
    loc_id = int(location_id or 0)
    if loc_id <= 0:
        return {"ok": False, "location_id": loc_id, "synced_hangar_ids": [], "profile": None}
    key = str(loc_id)
    with _ESI_BINDING_LOCK:
        data, failed = read_json_strict(_hangar_config_path())
        merged = dict(data) if (not failed and isinstance(data, dict)) else {}
        profiles = (
            dict(merged.get("location_profiles") or {}) if isinstance(merged.get("location_profiles"), dict) else {}
        )
        prev = dict(profiles.get(key) or {})
        profile: dict = {
            "location_id": loc_id,
            "location_name": location_name or str(prev.get("location_name") or ""),
            "solar_system_id": solar_system_id if solar_system_id is not None else prev.get("solar_system_id"),
            "facility_type": facility_type if facility_type is not None else (prev.get("facility_type") or "npc"),
            "facility_tax": facility_tax if facility_tax is not None else prev.get("facility_tax"),
            "rigs": list(rigs) if rigs is not None else list(prev.get("rigs") or []),
        }
        profiles[key] = profile
        merged["location_profiles"] = profiles
        write_json(_hangar_config_path(), merged, indent=2, fsync=True)

    bindings = get_all_hangar_esi_bindings()
    synced_ids: list[int] = []
    for hid_str, b in bindings.items():
        if int(b.get("location_id") or 0) != loc_id:
            continue
        try:
            hid = int(hid_str)
        except (TypeError, ValueError):
            continue
        update_hangar_config(
            hid,
            str(profile["facility_type"] or "npc"),
            profile["facility_tax"],
            list(profile["rigs"] or []),
            _db=_db,
        )
        if profile.get("solar_system_id") is not None:
            update_hangar_system(hid, int(profile["solar_system_id"]), _db=_db)
        synced_ids.append(hid)

    return {"ok": True, "location_id": loc_id, "synced_hangar_ids": sorted(synced_ids), "profile": profile}
