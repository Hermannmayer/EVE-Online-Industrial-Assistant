"""UI 层常用数据库查询/写入的小型服务函数。

这些函数把 UI 文件中曾经直接通过 ``get_container().db.connect(...)`` 执行的
SQL/事务收敛到 services 层。UI 调用方仍可传入 ``db`` 以便测试注入和保持
原调用线程（不会把 DB 访问移到别的线程）。
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from core.container import get_container
from core.logger import log
from domain.blueprint_sync import normalize_clipboard_attr, plan_group_sync, target_units
from services.industry.plan_aggregator import aggregate_procurement
from services.industry.plan_job_kinds import ACTIVITY_MANUFACTURING, ACTIVITY_REACTION
from services.infra.item_kind import is_material_name
from services.infra.name_resolver import pick_item_name, resolve_item_name, resolve_system_name
from services.infra.terminology import term
from services.storage import inventory_manager


def _resolve_db(db):
    """返回调用方传入的 DatabaseManager；未传时使用容器中的全局实例。"""
    return db if db is not None else get_container().db


#: 查询页要排除的**无用类别**。判据是实测出来的，不是猜的：
#: `reference.db` 里 `category_id=11` 共 6857 条（全库 50219 条的 13.7%），其中
#: **0 条有市场价、0 条有蓝图产物** —— 既买不到也造不出，对工业/贸易助手纯属噪声。
#: 它还是「候选里冒出两条一模一样的 `♦ 毒蜥级`」的来源：同一艘船在 SDE 里以这个遗留
#: 类别重复发布（43624 与 46056 连 group、volume 都相同）。名字带 `♦` 的 166 条里
#: 165 条属于它。
#:
#: 只排这一类的理由：用户要求「只排造成重复的那一类」。其余无价无蓝图的类别
#: （如 350001 的 2528 条）这次不动。
_JUNK_CATEGORY_IDS: tuple[int, ...] = (11,)
#: 上面的类别id 展开成 `IN` 占位符（值来自模块常量，不拼用户输入）
_JUNK_MARKS = ",".join("?" * len(_JUNK_CATEGORY_IDS))
#: 追加在各查询 WHERE 后面的过滤片段（配合 `_JUNK_CATEGORY_IDS` 一起传参）。
#: 列名**不带表别名** —— 三条查询里有的用 `item i`、有的直接用 `item`，
#: 不带别名两边都能解析（`market_prices` 没有同名列）。
_NOT_JUNK = f" AND category_id NOT IN ({_JUNK_MARKS})"


# ── 物品搜索（估价 Worker）──────────────────────────────────────


def search_item_by_name(name: str, db=None) -> dict | None:
    """按中文/英文名搜索物品，返回 {type_id, zh_name, en_name, iconID, volume} 或 None。"""
    fuzzy_name = re.sub(r"[\"\"'']+", "%", name)
    with _resolve_db(db).connect("ref") as conn:
        c = conn.cursor()
        # 精确匹配（原始名）
        c.execute(
            "SELECT type_id, zh_name, en_name, iconID, volume FROM item WHERE zh_name = ? OR en_name = ? LIMIT 1",
            (name, name),
        )
        row = c.fetchone()
        if row:
            return {"type_id": row[0], "zh_name": row[1], "en_name": row[2], "iconID": row[3], "volume": row[4] or 0}
        # 模糊匹配（原始名）
        c.execute(
            "SELECT type_id, zh_name, en_name, iconID, volume FROM item WHERE zh_name LIKE ? OR en_name LIKE ? LIMIT 1",
            (f"%{name}%", f"%{name}%"),
        )
        row = c.fetchone()
        if row:
            return {"type_id": row[0], "zh_name": row[1], "en_name": row[2], "iconID": row[3], "volume": row[4] or 0}
        # 引号归一化模糊匹配（引号 → % 通配符）
        if fuzzy_name != name:
            c.execute(
                "SELECT type_id, zh_name, en_name, iconID, volume FROM item"
                " WHERE zh_name LIKE ? OR en_name LIKE ? LIMIT 1",
                (f"%{fuzzy_name}%", f"%{fuzzy_name}%"),
            )
            row = c.fetchone()
            if row:
                return {
                    "type_id": row[0],
                    "zh_name": row[1],
                    "en_name": row[2],
                    "iconID": row[3],
                    "volume": row[4] or 0,
                }
    return None


# ── 查询页候选 ────────────────────────────────────────────────
#
# 只有**候选**这一条口径（结果表已按用户要求删除：候选弹窗就是匹配清单，
# 点一条直接出详情，不再有按名字跑整表搜索的入口 —— 原先的
# `query_search_items` / `query_search_items_basic` 随之删除）。


def query_suggest_items(query: str, db=None) -> list[Any]:
    """候选搜索：返回 item 表原始行 (type_id, en_name, zh_name)。

    **不设条数上限**（原先 `LIMIT 10`）：候选列表就是用户唯一的匹配清单，
    截断会让「明明有这个东西却选不到」。弹窗侧有滚动条兜底。

    口径就是**唯一**口径：名字前缀匹配 + 排除无用类别（`_JUNK_CATEGORY_IDS`）。
    候选是通往详情的唯一入口，所以这里的过滤必须够干净 —— 候选里出现的东西
    点进去一定要有内容。
    """
    with _resolve_db(db).connect("ref") as conn:
        c = conn.cursor()
        q = query
        if q.isdigit():
            c.execute(
                f"SELECT type_id, en_name, zh_name FROM item "
                f"WHERE (type_id = ? OR en_name LIKE ? OR zh_name LIKE ?){_NOT_JUNK} "
                f"ORDER BY CASE WHEN type_id = ? THEN 0 ELSE 1 END, LENGTH(en_name), type_id",
                (int(q), f"{q}%", f"{q}%", *_JUNK_CATEGORY_IDS, int(q)),
            )
        else:
            c.execute(
                f"SELECT type_id, en_name, zh_name FROM item "
                f"WHERE (en_name LIKE ? OR zh_name LIKE ?){_NOT_JUNK} "
                f"ORDER BY CASE WHEN en_name LIKE ? THEN 0"
                f" WHEN zh_name LIKE ? THEN 1 ELSE 2 END,"
                f" LENGTH(en_name), type_id",
                (f"{q}%", f"{q}%", *_JUNK_CATEGORY_IDS, f"{q}%", f"{q}%"),
            )
        return list(c.fetchall())


# ── 星系搜索对话框 ─────────────────────────────────────────────


def has_solar_system_data(db=None) -> bool:
    """reference.solar_system 表是否已有数据。"""
    try:
        with _resolve_db(db).connect("ref") as conn:
            row = conn.execute("SELECT COUNT(*) FROM solar_system").fetchone()
            return bool(row and row[0] > 0)
    except Exception:
        # 吞的是 ref 库查询异常：返回 False 让调用方走无数据分支
        log.warning("检查 solar_system 数据失败，按「无数据」处理", exc_info=True)
        return False


def search_solar_systems(query: str, db=None) -> list[tuple[int, str, float]]:
    """按名称搜索星系，返回 [(solar_system_id, display_name, security), ...]。"""
    q = (query or "").strip()
    with _resolve_db(db).connect("ref") as conn:
        if q:
            zh_ens = term.search_system_names(q)
            en_sql = "solar_system_name LIKE ?"
            params: list[Any] = [f"%{q}%"]
            if zh_ens:
                placeholders = ",".join("?" * len(zh_ens))
                en_sql += f" OR solar_system_name IN ({placeholders})"
                params.extend(zh_ens)
            cur = conn.execute(
                "SELECT solar_system_id, solar_system_name, security FROM solar_system"
                f" WHERE {en_sql} ORDER BY solar_system_name LIMIT 30",
                params,
            )
        else:
            cur = conn.execute(
                "SELECT solar_system_id, solar_system_name, security FROM solar_system "
                "ORDER BY solar_system_name LIMIT 30"
            )
        result: list[tuple[int, str, float]] = []
        for sid, _en, sec in cur.fetchall():
            display = resolve_system_name(conn, int(sid))
            result.append((int(sid), display, float(sec or 0)))
        return result


# ── 产线小助手 ─────────────────────────────────────────────────


def get_item_names_batch(type_ids: list[int], db=None) -> dict[int, str]:
    """批量查询 item 名称，按当前显示语言返回 {type_id: 显示名 or str(type_id)}。"""
    ids = list(dict.fromkeys(type_ids))
    if not ids:
        return {}
    placeholders = ",".join("?" * len(ids))
    with _resolve_db(db).connect("ref") as conn:
        rows = conn.execute(
            f"SELECT type_id, zh_name, en_name FROM item WHERE type_id IN ({placeholders})",
            tuple(ids),
        ).fetchall()
    return {int(tid): pick_item_name(zh, en) or str(tid) for tid, zh, en in rows}


def resolve_plan_blueprint_name(plan: dict, db=None) -> str:
    """计划行 → **这次作业要用的那张蓝图**的名字（供产线小助手 / 计划表点击复制）。

    口径与「绑定库存蓝图」弹窗、自动绑定同一处取数
    （`plan_aggregator.plan_input_blueprint_type_id`）：
      制造/反应 → 该产物的制造蓝图；拷贝/研究 → 被操作的那张 BPO；
      **发明 → 输入 T1 蓝图**（游戏里发明作业选的是 T1 拷贝，把产物那张 T2 复制过去
      根本开不了工 —— 用户 2026-10-06 报）。
    无蓝图（不可制造的共享材料子行）→ 回退 ``plan.product_name`` 保留旧行为。
    """
    db = _resolve_db(db)
    with db.connect("user", "bp", "ref") as conn:
        from services.industry.plan_aggregator import plan_input_blueprint_type_id

        bpid = plan_input_blueprint_type_id(conn, plan)
        if not bpid:
            return plan.get("product_name") or ""
        return resolve_item_name(conn, int(bpid))


# ── 蓝图导入 Worker ────────────────────────────────────────────


def parse_blueprint_clipboard(raw: str, conn) -> tuple[list[dict], int, int]:
    """解析 EVE 蓝图剪贴板 → (蓝图行, 被过滤材料行数, 未识别蓝图行数)

    纯函数（依赖传入的 ref/bp 连接做名称→蓝图 ID 解析）。
    行格式（Tab 分隔，与游戏全选复制一致）:
        <蓝图名或产物名>\t<ME>\t<TE>\t<流程数>\t<原图/拷贝>
    亦兼容工业窗口 8 列格式：第 5 列为正整数数量（此时按该数量累加，原图由
    ``流程数 < 0`` 识别）。

    蓝图仓库只导入蓝图：可解析出 ME/TE/流程且精确命中非蓝图物品的行（如「碳纤维」
    「渡鸦级」）按材料过滤并计数，见 ``services.infra.item_kind.is_material_name``。
    第三项 ``unresolved`` 是「结构完整、不是材料，但名字对不上任何蓝图」的行数
    （如未收录的反应公式、异体译名）——它们既没进结果也没被过滤，全量同步下
    对应的库中蓝图会被判成「不在剪贴板里」而默认待删，故必须让用户看得见。

    属性归一：原图判词认「原图/原本/Original」，且 `流程数 < 0` 一律判为原图
    （游戏里原图的流程数列就是 -1），归一后 runs 恒为非负——见
    ``domain.blueprint_sync.normalize_clipboard_attr``。
    """
    lines = [ln for ln in raw.split("\n") if ln.strip()]
    seen: Counter = Counter()  # (bpid, is_bpo, me, te, runs) → 数量（同属性多张）
    names: dict[int, str] = {}
    filtered = 0
    unresolved = 0
    for line in lines:
        cols = line.split("\t")
        if len(cols) < 5:
            continue
        name_part = cols[0].strip().rstrip("*")
        if not name_part:
            continue
        try:
            me = int(cols[1].strip())
            te = int(cols[2].strip())
            runs_raw = int(cols[3].strip())
        except ValueError:
            continue
        if is_material_name(conn, name_part):
            filtered += 1
            continue
        col4_text = cols[4].strip()
        col4_num = col4_text.replace(",", "")
        qty = int(col4_num) if col4_num.isdigit() and int(col4_num) > 0 else 1
        is_bpo, runs = normalize_clipboard_attr(col4_text, runs_raw)
        bpid = _lookup_bpid(conn, name_part)
        if not bpid:
            unresolved += 1
            continue
        key = (bpid, is_bpo, me, te, runs)
        seen[key] += qty
        if bpid not in names:
            names[bpid] = _lookup_name(conn, bpid, name_part)
    rows = [
        {
            "blueprint_type_id": k[0],
            "is_bpo": k[1],
            "me": k[2],
            "te": k[3],
            "runs": k[4],
            "qty": q,
            "name": names.get(k[0], ""),
        }
        for k, q in seen.items()
    ]
    return rows, filtered, unresolved


def parse_blueprint_clipboard_text(raw: str, db=None) -> tuple[list[dict], int, int]:
    """打开 ref/bp 连接并解析剪贴板蓝图 → (蓝图行, 被过滤材料行数, 未识别蓝图行数)。"""
    with _resolve_db(db).connect("ref", "bp") as conn:
        return parse_blueprint_clipboard(raw, conn.cursor())


def _lookup_bpid_by_product(c, prod_name: str, acts: tuple[str, ...]) -> int | None:
    """按产物中英文名反查对应的制造/反应蓝图 type_id。"""
    c.execute("SELECT type_id FROM item WHERE zh_name = ? OR en_name = ? LIMIT 1", (prod_name, prod_name))
    r = c.fetchone()
    if not r:
        return None
    c.execute(
        "SELECT blueprint_type_id FROM blueprint_products WHERE product_type_id = ? AND activity IN (?, ?) LIMIT 1",
        (r[0], *acts),
    )
    r2 = c.fetchone()
    return r2[0] if r2 else None


def _lookup_bpid(c, name_part):
    """蓝图名 → blueprint_type_id（精确匹配蓝图，未命中时按产物反查）。"""
    acts = (ACTIVITY_MANUFACTURING, ACTIVITY_REACTION)
    c.execute("SELECT type_id FROM item WHERE zh_name = ? OR en_name = ? LIMIT 1", (name_part, name_part))
    r = c.fetchone()
    if r:
        tid = r[0]
        c.execute(
            "SELECT 1 FROM blueprint_products WHERE blueprint_type_id = ? AND activity IN (?, ?) LIMIT 1",
            (tid, *acts),
        )
        if c.fetchone():
            return tid
        return None
    if name_part.endswith("蓝图"):
        bpid = _lookup_bpid_by_product(c, name_part[:-2].strip(), acts)
        if bpid:
            return bpid
    if name_part.lower().endswith(" blueprint"):
        bpid = _lookup_bpid_by_product(c, name_part[:-10].strip(), acts)
        if bpid:
            return bpid
    for suffix in ("蓝图 II", "蓝图 I", "蓝图 III"):
        if suffix in name_part:
            prod_name = name_part.replace(suffix, suffix.replace("蓝图", ""))
            bpid = _lookup_bpid_by_product(c, prod_name, acts)
            if bpid:
                return bpid
            break
    return None


def _lookup_name(c, bpid: int, fallback: str) -> str:
    """蓝图类型 ID → 显示名（找不到用剪贴板名兜底）"""
    c.execute("SELECT zh_name FROM item WHERE type_id = ?", (bpid,))
    r = c.fetchone()
    return (r[0] or fallback) if r else fallback


def _apply_group_ops(
    uc,
    ops: list[dict],
    hangar_id: int,
    bpid: int,
    is_bpo: bool,
    me: int,
    te: int,
    running_locked: set[int],
) -> tuple[int, int, int]:
    """执行单个规格组计划出的 update/delete/insert 操作，返回 (added, removed, blocked)。"""
    added = 0
    removed = 0
    blocked = 0
    for op in ops:
        kind = op["op"]
        if kind == "update":
            inventory_manager.update_blueprint(op["id"], runs=op["runs"], quantity=op["quantity"], conn=uc)
        elif kind == "delete":
            if op["id"] in running_locked:
                blocked += 1
                continue
            if inventory_manager.delete_blueprint(op["id"], conn=uc):
                removed += 1
        else:
            inventory_manager.add_blueprint(
                hangar_id,
                bpid,
                is_bpo=is_bpo,
                me_level=me,
                te_level=te,
                runs=op["runs"],
                quantity=1,
                conn=uc,
            )
            added += 1
    return added, removed, blocked


def apply_blueprint_diff(
    diff_rows: list[dict],
    hangar_id: int,
    mode: str = "full",
    *,
    db=None,
) -> tuple[int, int, int]:
    """按勾选组应用增删，返回 (added, removed, blocked)。

    仅拦截被已运行或待下线产线（in_progress/running/ready）占用的蓝图；
    未运行（pending）产线绑定的蓝图可正常覆盖删除并自动清理绑定。
    同一规格组内同时存在运行中与未运行时，优先保留运行中行、对其余行执行同步。

    Args:
        diff_rows: [{
            blueprint_type_id, is_bpo, me, te,
            clip_runs: [int, ...],                  # 剪贴板该组每张的流程数
            existing_rows: [{id, runs, quantity, notes}],
            target_qty: int,                        # 全量：最终张数（用户可改）；增量忽略
        }]
        mode: "full" 全量同步（target_qty 为最终目标，增删按差额）
              "incremental" 增量累加（目标 = 现有张数 + 剪贴板张数，只增不减）
        blocked: 因被运行中产线占用而跳过删除的张数
    """
    from services.industry import plan_execution

    added = 0
    removed = 0
    blocked = 0
    running_locked = plan_execution.get_running_occupied_blueprint_ids(db)
    with _resolve_db(db).connect("user") as uc:
        for row in diff_rows:
            bpid = int(row["blueprint_type_id"])
            is_bpo = bool(row["is_bpo"])
            me = int(row["me"])
            te = int(row["te"])
            existing = list(row.get("existing_rows") or [])
            clip = [int(u) for u in row.get("clip_runs") or []]
            if mode == "incremental":
                units = [
                    int(r.get("runs") or 0) for r in existing for _ in range(max(int(r.get("quantity") or 1), 1))
                ] + clip
            else:
                units = target_units(clip, int(row.get("target_qty", len(clip))))

            locked_rows = [r for r in existing if int(r["id"]) in running_locked]
            free_rows = [r for r in existing if int(r["id"]) not in running_locked]
            if not locked_rows:
                a, rem, b = _apply_group_ops(
                    uc, plan_group_sync(existing, units), hangar_id, bpid, is_bpo, me, te, running_locked
                )
                added += a
                removed += rem
                blocked += b
                continue

            locked_qty = sum(max(int(r.get("quantity") or 1), 0) for r in locked_rows)
            if len(units) <= locked_qty:
                a, rem, b = _apply_group_ops(
                    uc, plan_group_sync(free_rows, []), hangar_id, bpid, is_bpo, me, te, running_locked
                )
                added += a
                removed += rem
                blocked += b + (locked_qty - len(units))
            else:
                pool = list(units)
                locked_units: list[int] = []
                for lr in locked_rows:
                    want = int(lr.get("runs") or 0)
                    cap = max(int(lr.get("quantity") or 1), 0)
                    for _ in range(cap):
                        if want in pool:
                            pool.remove(want)
                            locked_units.append(want)
                while len(locked_units) < locked_qty and pool:
                    locked_units.append(pool.pop(0))
                a1, r1, b1 = _apply_group_ops(
                    uc, plan_group_sync(locked_rows, locked_units), hangar_id, bpid, is_bpo, me, te, running_locked
                )
                a2, r2, b2 = _apply_group_ops(
                    uc, plan_group_sync(free_rows, pool), hangar_id, bpid, is_bpo, me, te, running_locked
                )
                added += a1 + a2
                removed += r1 + r2
                blocked += b1 + b2
        uc.commit()
    return added, removed, blocked


# ── 工业制造 Worker 搜索/排名 ─────────────────────────────────


def search_manufacturable_items(query: str, db=None) -> list[dict]:
    """搜索可制造物品（item 表），返回 [{type_id, zh_name, en_name}, ...]。"""
    with _resolve_db(db).connect("ref") as conn:
        c = conn.cursor()
        like = f"%{query}%"
        c.execute(
            """
            SELECT type_id, zh_name, en_name FROM item
            WHERE en_name LIKE ? OR zh_name LIKE ?
            ORDER BY CASE WHEN en_name LIKE ? THEN 0 WHEN zh_name LIKE ? THEN 1 ELSE 2 END,
                     LENGTH(en_name), type_id
            LIMIT 30
        """,
            (like, like, f"{query}%", f"{query}%"),
        )
        return [{"type_id": r[0], "zh_name": r[1] or "", "en_name": r[2] or ""} for r in c.fetchall()]


def get_all_manufacturable_product_ids(db=None) -> list[int]:
    """获取所有制造活动蓝图的产品 type_id。"""
    with _resolve_db(db).connect("bp") as conn:
        rows = conn.execute(
            "SELECT DISTINCT product_type_id FROM blueprint_products WHERE activity = 'manufacturing'"
        ).fetchall()
        return [r[0] for r in rows]


# ── 备料中采购汇总 Worker ─────────────────────────────────────


def aggregate_procurement_summary(
    plans: list[dict],
    *,
    default_mat_hangar_id: int | None = None,
    region_id: int = 10000002,
    price_type: str = "sell",
    price_mult: float = 1.0,
    self_made: set[int] | None = None,
    db=None,
) -> tuple[float, float]:
    """按统计条模式聚合备料中计划的采购金额/体积。"""
    with _resolve_db(db).connect("user", "ref", "bp", "mkt") as conn:
        _rows, cost, vol = aggregate_procurement(
            conn,
            plans,
            hangar_id=None,
            default_hangar_id=default_mat_hangar_id,
            region_id=region_id,
            price_type=price_type,
            price_mult=price_mult,
            self_made=self_made,
        )
    return cost, vol
