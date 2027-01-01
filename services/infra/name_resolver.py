"""
统一物品名称解析服务。

将 type_id 转换为可读的中文/英文物品名称。

显示语言取用户设置 language：zh-CN 走 item.zh_name，en-US 走 item.en_name，
另一语言为空时互相回退；terminology.item_overrides 仅在 zh-CN 下优先于 item 表。
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable, Iterator
from typing import Any

from core.logger import log
from core.sql_utils import SQLITE_IN_CHUNK, chunked, in_placeholders
from services.infra import user_settings
from services.infra.item_kind import ensure_item_name_indexes
from services.infra.terminology import term

_BP_OLD_SUFFIX_RE = re.compile(r"^(.+)蓝图\s+(I{1,3}|S|M|L|XL)$")


def current_item_language() -> str:
    """当前物品显示名语言（读 settings.language，缺失或非法回落 zh-CN）。"""
    return user_settings.get_language()


def pick_item_name(zh: object, en: object, language: str | None = None) -> str:
    """按显示语言挑物品名：en-US 优先英文、空则回退中文；zh-CN 相反；两者皆空返回空串。"""
    lang = language or current_item_language()
    zh_text = str(zh or "")
    en_text = str(en or "")
    if lang == "en-US":
        return en_text or zh_text
    return zh_text or en_text


def normalize_blueprint_zh_name(name: str) -> str:
    """将旧顺序蓝图中文名（如「跃迁扰频器蓝图 I」「爆燃蓝图 S」）转为游戏内可搜索的名称。"""
    raw = (name or "").strip()
    m = _BP_OLD_SUFFIX_RE.match(raw)
    if m:
        return f"{m.group(1).rstrip()} {m.group(2)} 蓝图"
    return raw


def display_blueprint_name(zh: object, en: object, language: str | None = None) -> str:
    """蓝图显示名：zh-CN 保持中文后缀重排；en-US 优先英文名，不做中文后缀重排。"""
    lang = language or current_item_language()
    zh_text = str(zh or "")
    en_text = str(en or "")
    if lang == "en-US":
        return en_text or normalize_blueprint_zh_name(zh_text)
    return normalize_blueprint_zh_name(zh_text) or en_text


def localize_blueprint_name(name: object, language: str | None = None) -> str:
    """单个已选定语言的蓝图名收尾：zh-CN 做中文后缀重排，en-US 原样返回不做重排。"""
    text = str(name or "")
    lang = language or current_item_language()
    return text if lang == "en-US" else normalize_blueprint_zh_name(text)


def localize_item_row(row: dict[str, Any], *, language: str | None = None) -> dict[str, Any]:
    """把一行含 zh_name/en_name 的物品数据按当前语言改写显示字段（就地修改并返回）。

    改写 ``zh_name``（前端多处以该字段作显示列）以及行内已有的 ``name``/``display_name``；
    ``en_name`` 保持 SDE 英文原值，供双语展示与搜索使用。
    """
    lang = language or current_item_language()
    display = pick_item_name(row.get("zh_name"), row.get("en_name"), lang)
    if not display:
        return row
    if lang == "en-US":
        row["zh_name"] = display
    for key in ("name", "display_name"):
        if key in row:
            row[key] = display
    return row


def _item_name_rows(
    conn: sqlite3.Connection | sqlite3.Cursor,
    type_ids: Iterable[int],
) -> Iterator[tuple[int, str, str]]:
    """按 type_id 分块读取 item 表的 (type_id, zh_name, en_name)。"""
    ids = list(dict.fromkeys(int(tid) for tid in type_ids if tid))
    for chunk in chunked(ids, SQLITE_IN_CHUNK):
        placeholders = in_placeholders(len(chunk))
        rows = conn.execute(
            f"SELECT type_id, zh_name, en_name FROM item WHERE type_id IN ({placeholders})",
            chunk,
        ).fetchall()
        for tid, zh, en in rows:
            yield int(tid), str(zh or ""), str(en or "")


def resolve_item_display_names_batch(
    conn: sqlite3.Connection | sqlite3.Cursor,
    type_ids: Iterable[int],
    *,
    language: str | None = None,
) -> dict[int, str]:
    """按当前语言批量解析物品显示名；item 表无记录或中英文皆空回退 str(type_id)。"""
    ids = list(dict.fromkeys(int(tid) for tid in type_ids if tid))
    if not ids:
        return {}
    lang = language or current_item_language()
    result = {tid: name for tid, zh, en in _item_name_rows(conn, ids) if (name := pick_item_name(zh, en, lang))}
    for tid in ids:
        result.setdefault(tid, str(tid))
    return result


def resolve_blueprint_display_names_batch(
    conn: sqlite3.Connection | sqlite3.Cursor,
    type_ids: Iterable[int],
    *,
    language: str | None = None,
) -> dict[int, str]:
    """按当前语言批量解析蓝图显示名（en-US 不做中文后缀重排）；缺名回退 str(type_id)。"""
    ids = list(dict.fromkeys(int(tid) for tid in type_ids if tid))
    if not ids:
        return {}
    lang = language or current_item_language()
    result = {tid: name for tid, zh, en in _item_name_rows(conn, ids) if (name := display_blueprint_name(zh, en, lang))}
    for tid in ids:
        result.setdefault(tid, str(tid))
    return result


def localize_stored_item_names(
    conn: sqlite3.Connection | sqlite3.Cursor,
    rows: Iterable[dict[str, Any]],
    *,
    id_key: str,
    name_key: str,
    language: str | None = None,
) -> None:
    """把存库的 SDE 显示名按当前语言切换（就地修改）。

    仅当存储值等于该 type_id 的中文名、英文名或为空时才替换；用户自定义名称原样保留。
    """
    row_list = list(rows)
    ids = {int(r.get(id_key) or 0) for r in row_list if r.get(id_key)}
    if not ids:
        return
    lang = language or current_item_language()
    pairs = {tid: (zh, en) for tid, zh, en in _item_name_rows(conn, ids)}
    for row in row_list:
        pair = pairs.get(int(row.get(id_key) or 0))
        if pair is None:
            continue
        zh, en = pair
        stored = str(row.get(name_key) or "")
        if stored and stored not in (zh, en):
            continue
        chosen = pick_item_name(zh, en, lang)
        if chosen:
            row[name_key] = chosen


def localize_nested_item_names(
    conn: sqlite3.Connection | sqlite3.Cursor,
    data: object,
    *,
    language: str | None = None,
) -> None:
    """递归改写嵌套结构（dict/list）里带 type_id+name 或 product_type_id+product_name 的物品条目（就地修改）。"""
    lang = language or current_item_language()
    targets: dict[tuple[str, str], list[dict[str, Any]]] = {}
    stack: list[Any] = [data]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            if node.get("type_id") and isinstance(node.get("name"), str):
                targets.setdefault(("type_id", "name"), []).append(node)
            if node.get("product_type_id") and isinstance(node.get("product_name"), str):
                targets.setdefault(("product_type_id", "product_name"), []).append(node)
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    for (id_key, name_key), rows in targets.items():
        localize_stored_item_names(conn, rows, id_key=id_key, name_key=name_key, language=lang)


def _ensure_name_indexes(conn: sqlite3.Connection | sqlite3.Cursor) -> None:
    """模糊匹配前按需给 item 表补 zh_name / en_name 索引。

    LIKE 在无索引时是对 5 万行 item 表的**全表扫描**，整仓导入几百行就是秒级卡顿。
    两个 importer 的 ``initialize_database`` 建这两条索引（新库与重跑初始化即有），
    这里兜住**未重跑初始化步骤的已有库**：第一次用到时补建一次并 commit。

    索引已存在时只是一次 sqlite_master 查询，幂等。库只读 / 缺列 → 静默跳过，
    解析照旧走全表扫描（只是慢），绝不让加速手段变成导入的失败点。
    """
    if not isinstance(conn, sqlite3.Connection):
        return  # cursor 路径无 DDL 能力（测试替身），跳过
    try:
        if ensure_item_name_indexes(conn):
            conn.commit()
    except sqlite3.Error:
        log.debug("item 名称索引补建失败（库只读或结构异常），按名称查找将全表扫描")


def _terminology_reverse() -> dict[str, int]:
    """terminology.item_overrides 反向索引 {覆盖名: type_id}（基础矿物 34-40 等不在 item 表）。

    重名时保留注册顺序里**首个**出现的 type_id，与逐行遍历 overrides 的语义一致。
    """
    term._ensure()
    overrides = term._data.get("item_overrides") or {}
    reverse: dict[str, int] = {}
    for tid_str, override_name in overrides.items():
        reverse.setdefault(str(override_name), int(tid_str))
    return reverse


def _exact_type_id(conn: sqlite3.Connection | sqlite3.Cursor, name: str) -> int | None:
    """item 表精确匹配 zh_name / en_name，未命中返回 None。"""
    row = conn.execute("SELECT type_id FROM item WHERE zh_name = ? OR en_name = ? LIMIT 1", (name, name)).fetchone()
    return int(row[0]) if row else None


def _exact_type_ids_batch(
    conn: sqlite3.Connection | sqlite3.Cursor,
    names: list[str],
) -> dict[str, int]:
    """一次 IN 查询批量精确匹配 {名字: type_id}。

    与逐行 `_exact_type_id` 同语义：按 type_id 升序取每个名字的首个命中
    （无索引时 SQLite 走主键顺序，等价于逐行 ``LIMIT 1`` 拿到的行）。
    调用方须传入去重后的名字，且只对未命中者再走模糊回退。
    """
    uniq = list(dict.fromkeys(n for n in names if n))
    found: dict[str, int] = {}
    for chunk in chunked(uniq, SQLITE_IN_CHUNK):
        chunk_set = set(chunk)
        ph = in_placeholders(len(chunk))
        rows = conn.execute(
            f"SELECT zh_name, en_name, type_id FROM item WHERE zh_name IN ({ph}) OR en_name IN ({ph})",
            [*chunk, *chunk],
        ).fetchall()
        best: dict[str, int] = {}
        for zh, en, tid in rows:
            for key in (zh, en):
                if key in chunk_set and (key not in best or int(tid) < best[key]):
                    best[key] = int(tid)
        found.update(best)
    return found


def _like_type_id(conn: sqlite3.Connection | sqlite3.Cursor, name: str) -> int | None:
    """LIKE 模糊匹配（含引号归一化回退），未命中返回 None。

    item 表无 zh_name/en_name 索引时 LIKE 是全表扫描 —— 各调用方一律先跑精确匹配，
    只对未命中的少数行调用本函数。
    """
    _ensure_name_indexes(conn)
    like = f"%{name}%"
    row = conn.execute(
        "SELECT type_id FROM item WHERE zh_name LIKE ? OR en_name LIKE ? LIMIT 1", (like, like)
    ).fetchone()
    if row:
        return int(row[0])
    # 引号归一化（ASCII/弯引号 → % 通配）
    fuzzy = re.sub(r"[\"\"'']+", "%", name)
    if fuzzy != name:
        row = conn.execute(
            "SELECT type_id FROM item WHERE zh_name LIKE ? OR en_name LIKE ? LIMIT 1",
            (f"%{fuzzy}%", f"%{fuzzy}%"),
        ).fetchone()
        if row:
            return int(row[0])
    return None


def search_item_type_id(conn: sqlite3.Connection | sqlite3.Cursor, name: str) -> int | None:
    """名称→type_id：精确 → terminology 反向 → LIKE 模糊 → 引号归一化 LIKE。

    未命中返回 None。供剪贴板解析（库存修正 / 购买记录导入）使用。

    注意：基础矿物（type_id 34-40）不在 item 表，仅在 terminology.json 注册，
    因此 terminology 反向必须在 LIKE 之前，避免「三钛合金」被 LIKE 误匹配到
    「三钛合金条」等名称含子串的无关物品。

    批量场景（整仓剪贴板导入）改用 `search_item_type_ids_batch`：逐行 LIKE 是全表扫描，
    几百行就是秒级。
    """
    name = name.strip()
    if not name:
        return None
    hit = _exact_type_id(conn, name)
    if hit is not None:
        return hit
    reverse = _terminology_reverse().get(name)
    if reverse is not None:
        return reverse
    return _like_type_id(conn, name)


def search_item_type_ids_batch(
    conn: sqlite3.Connection | sqlite3.Cursor,
    names: list[str],
) -> dict[str, int | None]:
    """批量名称→type_id，键为原样传入的名字（含重复项与空串）。

    结果与逐行调用 `search_item_type_id` 完全一致（四级回退同序），
    但精确匹配合并成几次 IN 查询，LIKE 只对仍未命中的行执行。
    """
    stripped = [n.strip() for n in names]
    result: dict[str, int | None] = dict.fromkeys(set(names), None)
    exact = _exact_type_ids_batch(conn, stripped)
    reverse = _terminology_reverse()
    pending: list[str] = []
    for raw, name in zip(names, stripped, strict=True):
        if not name:
            continue
        hit = exact.get(name)
        if hit is None:
            hit = reverse.get(name)
        if hit is not None:
            result[raw] = hit
        else:
            pending.append(name)
    for name in pending:
        result.setdefault(name, None)
    # 模糊回退按去重后的名字跑一次，再回填到所有同名的原始键
    fallback: dict[str, int | None] = {}
    for name in dict.fromkeys(pending):
        fallback[name] = _like_type_id(conn, name)
    for raw, name in zip(names, stripped, strict=True):
        if name and result.get(raw) is None and fallback.get(name) is not None:
            result[raw] = fallback[name]
    return result


def resolve_item_name(conn: sqlite3.Connection | sqlite3.Cursor, type_id: int) -> str:
    """统一物品名称解析（当前显示语言）：term override（仅 zh-CN）→ item 表 → str(id)。

    Args:
        conn: reference.db 的数据库连接（Connection 或 Cursor，均支持 execute/fetchone）
        type_id: 物品 type_id

    Returns:
        物品名称（按当前语言优先中文或英文，另一语言为空时互相回退，最后回退到字符串 id）
    """
    lang = current_item_language()
    override = term.item_override(type_id)
    if lang != "en-US" and override is not None:
        return override
    cur = conn.execute(
        "SELECT zh_name, en_name FROM item WHERE type_id = ?",
        (type_id,),
    )
    row = cur.fetchone()
    if row:
        name = pick_item_name(row[0], row[1], lang)
        if name:
            return name
    return override or str(type_id)


def resolve_item_names_batch(
    conn: sqlite3.Connection,
    type_ids: list[int],
) -> dict[int, str]:
    """批量查询物品显示名（当前语言），减少数据库往返。

    Args:
        conn: reference.db 的连接
        type_ids: 需要查询的 type_id 列表

    Returns:
        {type_id: name, ...}；item 表无记录时用 terminology 覆盖名或 str(type_id)
    """
    if not type_ids:
        return {}

    lang = current_item_language()
    result: dict[int, str] = {}
    remaining: list[int] = []

    # 先查 terminology.json 覆盖
    for tid in type_ids:
        override = term.item_override(tid)
        if lang != "en-US" and override is not None:
            result[tid] = override
        else:
            remaining.append(tid)

    if not remaining:
        return result

    # 剩下的查数据库（按 SQLITE_IN_CHUNK 分块）
    for chunk in chunked(list(dict.fromkeys(remaining))):
        placeholders = in_placeholders(len(chunk))
        cur = conn.execute(
            f"SELECT type_id, zh_name, en_name FROM item WHERE type_id IN ({placeholders})",
            chunk,
        )
        for row in cur.fetchall():
            name = pick_item_name(row[1], row[2], lang)
            if name:
                result[int(row[0])] = name
    # 未查到或中英文皆空的用 terminology 覆盖名，再回退 str(id)
    for tid in remaining:
        if tid not in result:
            result[tid] = term.item_override(tid) or str(tid)
    return result


def mat_name(mat_id: int, conn: sqlite3.Connection) -> str:
    """查询材料名称，优先查 item 表，基础矿物走 terminology.json 覆盖。"""
    return resolve_item_name(conn, mat_id)


def resolve_system_name(conn: sqlite3.Connection, solar_system_id: int) -> str:
    """星系显示名：中文 (英文)。中文优先 terminology.system_names，fallback 英文 → str(id)。

    Args:
        conn: reference.db 的数据库连接
        solar_system_id: 星系 solar_system_id

    Returns:
        如 "吉他 (Jita)"；未注册中文且表无英文名时回退字符串 id。
    """
    row = conn.execute(
        "SELECT solar_system_name FROM solar_system WHERE solar_system_id = ?",
        (solar_system_id,),
    ).fetchone()
    en = row[0] if row and row[0] else ""
    zh = term.system_name(en) if en else None
    if zh:
        return f"{zh} ({en})"
    return en or str(solar_system_id)


def resolve_system_names_batch(
    conn: sqlite3.Connection,
    solar_system_ids: list[int],
    *,
    language: str | None = None,
) -> dict[int, str]:
    """批量查询星系显示名；默认中英对照，language='en-US' 时仅返回英文名。"""
    if not solar_system_ids:
        return {}
    en_only = language == "en-US"
    result: dict[int, str] = {}
    for chunk in chunked(list(dict.fromkeys(solar_system_ids))):
        placeholders = in_placeholders(len(chunk))
        rows = conn.execute(
            f"SELECT solar_system_id, solar_system_name FROM solar_system WHERE solar_system_id IN ({placeholders})",
            chunk,
        ).fetchall()
        for sid, en in rows:
            sid = int(sid)
            en = en or ""
            if en_only:
                result[sid] = en or str(sid)
            else:
                zh = term.system_name(en) if en else None
                result[sid] = f"{zh} ({en})" if zh else (en or str(sid))
    return result


def resolve_system_display_names_batch(solar_system_ids: list[int]) -> dict[int, str]:
    """批量查询星系显示名（按当前界面语言返回英文或中英对照）；异常返回空 dict。"""
    if not solar_system_ids:
        return {}
    try:
        from core.container import get_container

        with get_container().db.connect("ref") as conn:
            return resolve_system_names_batch(
                conn,
                solar_system_ids,
                language=current_item_language(),
            )
    except Exception:
        # 吞的是 reference.db 查询异常：调用方对空 dict 已有兜底
        log.warning("星系显示名批量解析失败，按空结果处理", exc_info=True)
        return {}


# ════════════════════════════════════════════════════════════
#  空间站地点名（订单详情 / 查询页的地点列）
# ════════════════════════════════════════════════════════════
#
# 原属于已删除的 NPC 卖家模块（2025-07 起 ESI 公开订单不再返回 corporation_id /
# is_corporation_order，该查询已整体删除，02-02）。订单详情与查询页的地点列仍在用
# 这里的解析，所以搬到这里——与「把 id 解析成可读名字」同职责。


def resolve_stations(conn: sqlite3.Connection, location_ids: set[int]) -> dict[int, tuple[str, str]]:
    """location_id → (空间站名, 星系名)。NPC 空间站的 location_id 即 `station.station_id`。"""
    location_ids = {lid for lid in location_ids if lid}
    if not location_ids:
        return {}
    result: dict[int, tuple[str, str]] = {}
    for chunk in chunked(sorted(location_ids)):
        placeholders = in_placeholders(len(chunk))
        rows = conn.execute(
            f"SELECT s.station_id, s.station_name, ss.solar_system_name "
            f"FROM station s LEFT JOIN solar_system ss ON ss.solar_system_id = s.solar_system_id "
            f"WHERE s.station_id IN ({placeholders})",
            tuple(chunk),
        ).fetchall()
        for r in rows:
            result[r[0]] = (r[1] or "", r[2] or "")
    return result


def resolve_stations_by_ids(location_ids: set[int]) -> dict[int, tuple[str, str]]:
    """打开 reference.db 并解析空间站名称（订单地点列兜底）。"""
    from core.container import get_container

    with get_container().db.connect("ref") as conn:
        return resolve_stations(conn, location_ids)
