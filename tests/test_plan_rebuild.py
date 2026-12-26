"""服务层 plan_rebuild 测试 — 引用式需求 + 全量重放。

BOM（在 conftest bp 库之上扩展中间件 2003「聚变反应堆」）：
- bp3001 产渡鸦级 2001：材料 1001×1000、1002×500、2003×5
- bp3003 产聚变反应堆 2003：材料 1001×100、1002×50（每轮产 1 个）
- bp3002 产无人机 2002：材料 1001×100、1002×50、2003×10

两母项 2001/2002 共用中间件 2003 → 全局合并为一行、需求为两者之和。
"""

from types import SimpleNamespace

from services.industry import plan_execution, plan_rebuild
from services.repositories.plan_repository import PlanRepository
from services.storage import inventory_manager

_BP_BOM_EXTRA = [
    # 3003 制造蓝图产出中间件 2003
    (3003, "manufacturing", 3600, 2003, 1, ((1001, 100, 10), (1002, 50, 10))),
    # 3001 渡鸦级增加中间件材料 2003
    (3001, "manufacturing", 3600, 2001, 1, ((1001, 1000, 10), (1002, 500, 10), (2003, 5, 10))),
    # 3002 无人机增加中间件材料 2003
    (3002, "manufacturing", 3600, 2002, 1, ((1001, 100, 10), (1002, 50, 10), (2003, 10, 10))),
]


def _seed_bom(db):
    """在 bp 库注入中间件 2003 的 BOM（幂等删除重建）。"""
    with db.connect("bp") as conn:
        conn.execute("DELETE FROM blueprint_activities WHERE blueprint_type_id IN (3001,3002,3003)")
        conn.execute("DELETE FROM blueprint_products WHERE blueprint_type_id IN (3001,3002,3003)")
        conn.execute("DELETE FROM blueprint_materials WHERE blueprint_type_id IN (3001,3002,3003)")
        for bp_id, activity, time, prod_id, qty, mats in _BP_BOM_EXTRA:
            conn.execute("INSERT INTO blueprint_activities VALUES (?,?,?)", (bp_id, activity, time))
            conn.execute("INSERT INTO blueprint_products VALUES (?,?,?,?)", (bp_id, activity, prod_id, qty))
            for mat_id, mat_qty, waste in mats:
                conn.execute(
                    "INSERT INTO blueprint_materials VALUES (?,?,?,?,?)",
                    (bp_id, activity, mat_id, mat_qty, waste),
                )


def _seed_third_level(db) -> None:
    """在中间件 2003 下面再接一层：bp3003 额外吃 2004，bp3004 产 2004。

    于是链路是 母项 2001/2002 → 子项 2003 → 孙项 2004（bp3004 每轮产 1，
    要 1 个 2004 只需 10 单位 1001，够把「材料」这条路也走通）。
    """
    with db.connect("bp") as conn:
        conn.execute("DELETE FROM blueprint_activities WHERE blueprint_type_id IN (3003,3004)")
        conn.execute("DELETE FROM blueprint_products WHERE blueprint_type_id IN (3003,3004)")
        conn.execute("DELETE FROM blueprint_materials WHERE blueprint_type_id IN (3003,3004)")
        conn.execute("INSERT INTO blueprint_activities VALUES (?,?,?)", (3003, "manufacturing", 3600))
        conn.execute("INSERT INTO blueprint_activities VALUES (?,?,?)", (3004, "manufacturing", 600))
        conn.execute("INSERT INTO blueprint_products VALUES (?,?,?,?)", (3003, "manufacturing", 2003, 1))
        conn.execute("INSERT INTO blueprint_products VALUES (?,?,?,?)", (3004, "manufacturing", 2004, 1))
        for mat in (
            (3003, "manufacturing", 1001, 100, 10),
            (3003, "manufacturing", 2004, 2, 10),
            (3004, "manufacturing", 1001, 10, 10),
        ):
            conn.execute("INSERT INTO blueprint_materials VALUES (?,?,?,?,?)", mat)


def _seed_stock_covered_child_case(db) -> None:
    """复刻真实数据（plan 343 = 41484）：母项 bp3001 只吃 2010×1，子件每轮产 1 个。

    母项 6 轮 × 3 并行 = 18 个子件 2010；子件机库存 6 个 2010 → **净需求 12**。
    三种口径：旧写法 `ceil(18/(3×1)) - 6//1 = 0`（界面「3×0」）；毛需求写法无视库存，
    排 3×6 = 18 个（多产 6）；净口径扣库存 + 并行数寻优（断言在下面的用例里）。
    """
    with db.connect("bp") as conn:
        conn.execute("DELETE FROM blueprint_activities WHERE blueprint_type_id IN (3001, 3010)")
        conn.execute("DELETE FROM blueprint_products WHERE blueprint_type_id IN (3001, 3010)")
        conn.execute("DELETE FROM blueprint_materials WHERE blueprint_type_id IN (3001, 3010)")
        conn.execute("INSERT INTO blueprint_activities VALUES (3001, 'manufacturing', 3600)")
        conn.execute("INSERT INTO blueprint_activities VALUES (3010, 'manufacturing', 600)")
        conn.execute("INSERT INTO blueprint_products VALUES (3001, 'manufacturing', 2001, 1)")
        conn.execute("INSERT INTO blueprint_products VALUES (3010, 'manufacturing', 2010, 1)")
        conn.execute("INSERT INTO blueprint_materials VALUES (3001, 'manufacturing', 2010, 1, 10)")
        conn.execute("INSERT INTO blueprint_materials VALUES (3010, 'manufacturing', 1001, 10, 10)")


def _container(db):
    return SimpleNamespace(db=db, plan_repo=PlanRepository(db))


def _insert_mother(repo, product_type_id: int, *, runs=2, parallels=1, group=1, mat_hangar_id=None) -> int:
    pid = repo.save(
        {
            "product_type_id": product_type_id,
            "product_name": str(product_type_id),
            "blueprint_type_id": None,
            "runs": runs,
            "parallels": parallels,
            "me_level": 0,
            "status": "pending",
        }
    )
    repo.update(pid, group_number=group, sub_level=0, mat_hangar_id=mat_hangar_id)
    return int(pid)


def _child_rows(db):
    with db.connect("user") as conn:
        rows = conn.execute(
            "SELECT id, product_type_id, runs, parallels, demand, source_mother_ids, "
            "component_parent_type_id, sub_level, status, deposit_hangar_id "
            "FROM production_plans WHERE sub_level > 0"
        ).fetchall()
    return [dict(r) for r in rows]


def _test_setup(temp_db, monkeypatch):
    _seed_bom(temp_db)
    # temp_db 的 user 库是空库（PRAGMA=v12）但无表：手动建 user_blueprints 等与 production_plans
    monkeypatch.setattr(inventory_manager, "_default_db", lambda: temp_db)
    inventory_manager.init_db()  # user_blueprints / hangars / inventory_items
    with temp_db.connect("user") as conn:
        # plan_blueprint_bindings 由 schema v7 迁移创建，测试库也补齐，供自动绑定/释放断言
        conn.executescript(
            "CREATE TABLE IF NOT EXISTS plan_blueprint_bindings ("
            "plan_id INTEGER NOT NULL, blueprint_id INTEGER NOT NULL, runs_used INTEGER DEFAULT 0, "
            "PRIMARY KEY (plan_id, blueprint_id))"
        )
    PlanRepository(temp_db).ensure_table()  # production_plans (v12 结构)
    monkeypatch.setattr(plan_rebuild, "get_container", lambda: _container(temp_db))
    # 自动绑定/释放走 plan_execution._container，也指向临时库，防污染真实 user.db
    monkeypatch.setattr(plan_execution, "_container", lambda: _container(temp_db))
    return _container(temp_db)


def test_shared_child_merged_across_mothers(temp_db, monkeypatch):
    """两母项共用 2003 → 仅一行，demand 为两者之和，source 含两母项。"""
    c = _test_setup(temp_db, monkeypatch)
    m1 = _insert_mother(c.plan_repo, 2001, runs=2, group=1)
    m2 = _insert_mother(c.plan_repo, 2002, runs=2, group=2)

    res = plan_rebuild.rebuild_children(create=True, prune=True)
    assert res["created"] == 1, res

    kids = _child_rows(temp_db)
    assert len(kids) == 1
    k = kids[0]
    assert k["product_type_id"] == 2003
    # 2001 需 5×2=10；2002 需 10×2=20 → demand=30
    assert k["demand"] == 30
    assert k["runs"] == 30  # 每轮产 1
    assert sorted(int(x) for x in k["source_mother_ids"].split(",") if x) == sorted([m1, m2])
    assert k["sub_level"] == 1

    # 共享件设 5 条并行线后重放：并行数寻优看的是**全库累加的净需求 30**，
    # 不是单个母项那 10 / 20 —— 5×6=30 零多余；不会退化成 `1×30`，
    # 也不会因为「某个母项只要 10」就把并行数压到 1。
    c.plan_repo.update(k["id"], parallels=5)
    plan_rebuild.rebuild_children(create=True, prune=True)
    k2 = _child_rows(temp_db)[0]
    assert (k2["demand"], k2["parallels"], k2["runs"]) == (30, 5, 6), k2


def test_shared_intermediate_expands_to_its_own_children(temp_db, monkeypatch):
    """共享中间件的**下级**（level≥2）必须建出来，且需求不重复累加。

    回归 `compute_child_forest` 的两个坑，两个都只在「多母项共享中间件」时才现形：

    - 递归被 `changed or _propagate(...)` 短路 —— 中间件的 runs 每轮都在变（各母项轮流
      覆写同一个节点），于是往下走的递归一次都没发生，孙项 2004 根本进不了 `nodes`；
    - 每个母项各展开一遍中间件 —— 2004 的 demand 被算成 20 + 60 = 80（正确是 2×30 = 60）。

    现在：每轮先把需求累齐、再定稿 runs、最后才拿 runs 展开一级，且每个节点每轮只展开一次。
    """
    c = _test_setup(temp_db, monkeypatch)
    _seed_third_level(temp_db)
    _insert_mother(c.plan_repo, 2001, runs=2, group=1)
    _insert_mother(c.plan_repo, 2002, runs=2, group=2)

    res = plan_rebuild.rebuild_children(create=True, prune=True)
    assert res["created"] == 2, res

    kids = {k["product_type_id"]: k for k in _child_rows(temp_db)}
    assert set(kids) == {2003, 2004}, kids

    # 2001 需 5×2=10、2002 需 10×2=20 → 2003 demand=30（每轮产 1 → runs=30）
    assert kids[2003]["demand"] == 30
    assert kids[2003]["runs"] == 30

    # 2003 每轮吃 2 个 2004 → 2×30 = 60。**不是** 80（那是「每母项各展开一遍」的错值）
    assert kids[2004]["demand"] == 60
    assert kids[2004]["runs"] == 60
    assert kids[2004]["sub_level"] == 2
    assert kids[2004]["component_parent_type_id"] == 2003


def test_prune_keeps_grandchildren_when_a_second_mother_shows_up(temp_db, monkeypatch):
    """第二个母项加入后重算，不能把已存在的孙项当孤儿删掉。

    `prune` 的判据是「type 不在 `nodes` 里」—— 只要传播漏掉一层，孙项就会被当成
    没人引用而清掉（先单母项拆解出孙项、再加第二个母项、再拆解一次 → 孙项消失）。
    """
    c = _test_setup(temp_db, monkeypatch)
    _seed_third_level(temp_db)
    _insert_mother(c.plan_repo, 2001, runs=2, group=1)
    plan_rebuild.rebuild_children(create=True, prune=True)
    assert {k["product_type_id"] for k in _child_rows(temp_db)} == {2003, 2004}

    _insert_mother(c.plan_repo, 2002, runs=2, group=2)
    res = plan_rebuild.rebuild_children(create=True, prune=True)

    assert res["deleted"] == 0, res
    kids = {k["product_type_id"]: k for k in _child_rows(temp_db)}
    assert set(kids) == {2003, 2004}
    assert kids[2004]["demand"] == 60, "加了共享母项后孙项需求要收敛到 60，不是翻倍"


def test_rebuild_idempotent(temp_db, monkeypatch):
    """幂等：二次重放零新增/零删除、runs 不变。"""
    c = _test_setup(temp_db, monkeypatch)
    _insert_mother(c.plan_repo, 2001, runs=2, group=1)
    _insert_mother(c.plan_repo, 2002, runs=2, group=2)
    plan_rebuild.rebuild_children(create=True, prune=True)
    before = _child_rows(temp_db)
    res = plan_rebuild.rebuild_children(create=True, prune=True)
    assert res == {"created": 0, "updated": 0, "deleted": 0}
    after = _child_rows(temp_db)
    assert [(r["runs"], r["demand"]) for r in after] == [(r["runs"], r["demand"]) for r in before]


def test_mother_runs_change_recalc_children(temp_db, monkeypatch):
    """编辑母项 runs → 重放后子项 runs/demand 联动。"""
    c = _test_setup(temp_db, monkeypatch)
    m1 = _insert_mother(c.plan_repo, 2001, runs=1, group=1)
    c.plan_repo.update(m1, runs=5)
    plan_rebuild.rebuild_children(create=True, prune=True)
    k = _child_rows(temp_db)[0]
    assert k["demand"] == 5 * 5  # 仅 2001 引用，2002 未插入
    assert k["runs"] == 25


def test_add_mother_doubles_shared_demand(temp_db, monkeypatch):
    """新增共用组件母项 → 需求翻倍。"""
    c = _test_setup(temp_db, monkeypatch)
    _insert_mother(c.plan_repo, 2001, runs=2, group=1)
    plan_rebuild.rebuild_children(create=True, prune=True)
    k1 = _child_rows(temp_db)[0]
    assert k1["demand"] == 10

    _insert_mother(c.plan_repo, 2002, runs=2, group=2)
    plan_rebuild.rebuild_children(create=True, prune=True)
    k2 = _child_rows(temp_db)[0]
    assert k2["demand"] == 30
    assert len(_child_rows(temp_db)) == 1  # 仍是单行（合并）


def test_remove_mother_shrinks_demand(temp_db, monkeypatch):
    """删除一个母项 → 重放后需求收缩、source 只剩剩母项。"""
    c = _test_setup(temp_db, monkeypatch)
    m1 = _insert_mother(c.plan_repo, 2001, runs=2, group=1)
    m2 = _insert_mother(c.plan_repo, 2002, runs=2, group=2)
    plan_rebuild.rebuild_children(create=True, prune=True)
    assert _child_rows(temp_db)[0]["demand"] == 30

    c.plan_repo.delete(m1)
    plan_rebuild.rebuild_children(create=True, prune=True)
    kids = _child_rows(temp_db)
    assert len(kids) == 1
    k = kids[0]
    assert k["demand"] == 20  # 只剩 2002 的 10×2
    assert [int(x) for x in k["source_mother_ids"].split(",") if x] == [m2]


def test_remove_last_mother_deletes_child(temp_db, monkeypatch):
    """引用归零 → 子项被删除。"""
    c = _test_setup(temp_db, monkeypatch)
    m1 = _insert_mother(c.plan_repo, 2001, runs=2, group=1)
    plan_rebuild.rebuild_children(create=True, prune=True)
    assert len(_child_rows(temp_db)) == 1

    c.plan_repo.delete(m1)
    res = plan_rebuild.rebuild_children(create=True, prune=True)
    assert res["created"] == 0 and res["deleted"] == 1
    assert _child_rows(temp_db) == []


def test_child_runs_deducts_hangar_stock_by_output_batch(temp_db, monkeypatch):
    """扣成品库存 + 并行数寻优：既不多造，也不能扣成 `3×0`、更不能退化成 `1×13`。

    母项 6 轮 × 3 并行 = 18 个子件 2010（每轮产 1 个）；机库存 6 个 2010 → **净需求 12**。
    三种口径的差别就是这条用例守的东西：

    - 旧错法 `ceil(18/(3×1)) - 6//1 = 0` —— 先除再扣，把 6 **件**库存当成 6 个「线·轮」，
      界面显示「3×0」，把其实缺的 12 个当成不用生产（量纲混用）；
    - 毛需求法 `ceil(18/(3×1)) = 6` —— 无视库存，实产 3×6 = 18 个，比需求多 6 个；
    - 净口径 —— 先按整批扣库存（18 − 6 = 12 个净需求），再在既有并行数内寻优：
      既有 3 条线 → `3×4 = 12` 零多余；既有 5 条线 → `5×3 = 15` 多 3 个，降到 `4×3 = 12`。

    末尾几条直接调 `_finalize_runs` 守边界：`net<=0`、`parallels==1`、
    以及**净需求不能整除时不许退化成 `1×13`**（容忍度 = 一轮整批产量）。
    """
    c = _test_setup(temp_db, monkeypatch)
    _seed_stock_covered_child_case(temp_db)
    hangar = inventory_manager.create_hangar("母项制造机库")
    inventory_manager.add_item(hangar, 2010, 6)
    _insert_mother(c.plan_repo, 2001, runs=6, parallels=3, group=1, mat_hangar_id=hangar)

    plan_rebuild.rebuild_children(create=True, prune=True)
    kid = {k["product_type_id"]: k for k in _child_rows(temp_db)}[2010]
    c.plan_repo.update(kid["id"], parallels=3)  # 用户给子项排了 3 条并行线

    plan_rebuild.rebuild_children()

    kids = {k["product_type_id"]: k for k in _child_rows(temp_db)}
    assert set(kids) == {2010}, kids
    assert kids[2010]["demand"] == 18  # 毛需求：1×（6×3）
    assert (kids[2010]["parallels"], kids[2010]["runs"]) == (3, 4)  # 3×4=12 零多余（不是 6、更不是 0）

    # 用户把子项改成 5 条并行线：5×3=15 会多出 3 个 → 寻优降到 4×3=12（零多余）。
    # 同轮数（3）比超出件数：P=4 的 0 件赢 P=5 的 3 件；也赢 P=3/r=4 与 P=1/r=12（轮数更多）。
    c.plan_repo.update(kid["id"], parallels=5)
    plan_rebuild.rebuild_children()

    kids5 = {k["product_type_id"]: k for k in _child_rows(temp_db)}
    assert (kids5[2010]["demand"], kids5[2010]["parallels"], kids5[2010]["runs"]) == (18, 4, 3)
    assert kids5[2010]["parallels"] * kids5[2010]["runs"] == kids5[2010]["demand"] - 6  # 整批产出 = 净需求

    # 需求为 0 的节点必须保持 runs=0：兜成 1 就是凭空排一轮产出
    zero = {"demand": 0, "output_qty": 1, "parallels": 3}
    plan_rebuild._finalize_runs(zero, {})
    assert zero["runs"] == 0

    # 库存 ≥ 需求：covered 夹取生效，runs 兜底为 1（不是负数、也不是 0）；
    # 并行数是用户的选择，库存全顶住时原样保留（只钉 runs）。
    covered = {"demand": 10, "output_qty": 1, "parallels": 4, "product_type_id": 2010, "first_mother": {"id": 1}}
    plan_rebuild._finalize_runs(covered, {1: {2010: 100}})
    assert (covered["parallels"], covered["runs"]) == (4, 1)

    # parallels == 1（母项默认/单线）：不做寻优、直接按净需求排轮次
    single = {"demand": 2040, "output_qty": 1, "parallels": 1, "product_type_id": 11554, "first_mother": {"id": 1}}
    plan_rebuild._finalize_runs(single, {1: {11554: 680}})
    assert (single["parallels"], single["runs"]) == (1, 1360)

    # net=13（不能整除）、5 条线：容忍度 = 一轮整批 5 件 → 取工期最短的 `5×3 = 15`（多 2 ≤ 5）。
    # **不是** `1×13`（零多余但 13 轮压在一条线，工期 13 倍）。
    odd = {"demand": 13, "output_qty": 1, "parallels": 5, "product_type_id": 2010, "first_mother": {"id": 1}}
    plan_rebuild._finalize_runs(odd, {})
    assert (odd["parallels"], odd["runs"]) == (5, 3)


def test_rebuild_preserves_user_parallels(temp_db, monkeypatch):
    """已存在子项用户设的 parallels 保留，runs 按 parallels 重新摊。"""
    c = _test_setup(temp_db, monkeypatch)
    _insert_mother(c.plan_repo, 2001, runs=3, group=1)
    plan_rebuild.rebuild_children(create=True, prune=True)
    kid = _child_rows(temp_db)[0]
    assert kid["runs"] == 15  # demand 3×5=15，parallels=1

    c.plan_repo.update(kid["id"], parallels=3)
    plan_rebuild.rebuild_children(create=True, prune=True)
    k2 = _child_rows(temp_db)[0]
    assert k2["parallels"] == 3
    assert k2["runs"] == 5  # ceil(15 / (3×1))
    assert k2["demand"] == 15


def test_running_child_keeps_runs(temp_db, monkeypatch):
    """已投产子项（in_progress）重放时保留 runs、只更新需求/引用。"""
    c = _test_setup(temp_db, monkeypatch)
    m1 = _insert_mother(c.plan_repo, 2001, runs=2, group=1)
    plan_rebuild.rebuild_children(create=True, prune=True)
    kid = _child_rows(temp_db)[0]
    c.plan_repo.update(kid["id"], status="in_progress", runs=99)

    c.plan_repo.update(m1, runs=5)
    plan_rebuild.rebuild_children(create=True, prune=True)
    k2 = _child_rows(temp_db)[0]
    assert k2["runs"] == 99  # 已投产 runs 不砍
    assert k2["demand"] == 25  # 需求照常更新


def test_deleted_child_not_recreated_by_default(temp_db, monkeypatch):
    """删掉的子项产线不会因普通重放（create=False）被自动加回；
    但右键拆解（create=True）会重新生成。"""
    c = _test_setup(temp_db, monkeypatch)
    _insert_mother(c.plan_repo, 2001, runs=2, group=1)
    plan_rebuild.rebuild_children(create=True, prune=True)
    kid = _child_rows(temp_db)[0]
    c.plan_repo.delete(kid["id"])

    # 普通编辑母项 → 默认重放不重建已删子项
    plan_rebuild.rebuild_children()
    assert _child_rows(temp_db) == []

    # 显式拆解 → 重新生成
    plan_rebuild.rebuild_children(create=True, prune=True)
    assert len(_child_rows(temp_db)) == 1


def test_default_mode_updates_existing_but_no_create(temp_db, monkeypatch):
    """默认模式（create=False）只更新已存在子项，不创建新行。"""
    c = _test_setup(temp_db, monkeypatch)
    _insert_mother(c.plan_repo, 2001, runs=1, group=1)
    plan_rebuild.rebuild_children(create=True, prune=True)
    kid = _child_rows(temp_db)[0]
    c.plan_repo.update(kid["id"], demand=0)  # 抹掉旧需求
    c.plan_repo.update(_insert_mother(c.plan_repo, 2002, runs=2, group=2), runs=2)

    plan_rebuild.rebuild_children()  # 默认：不新建 2002 引出的缺口子项（此处仅 2003 已在）
    kids = _child_rows(temp_db)
    assert [k["product_type_id"] for k in kids] == [2003]  # 无新增


def test_prune_removes_orphan_child(temp_db, monkeypatch):
    """prune=True 时删除不再被任何母项引用的子项（删母项收缩）。"""
    c = _test_setup(temp_db, monkeypatch)
    m1 = _insert_mother(c.plan_repo, 2001, runs=2, group=1)
    plan_rebuild.rebuild_children(create=True, prune=True)
    assert len(_child_rows(temp_db)) == 1

    c.plan_repo.delete(m1)
    res = plan_rebuild.rebuild_children(create=False, prune=True)
    assert res["deleted"] == 1
    assert _child_rows(temp_db) == []


def test_delete_child_keeps_shared_child_for_other_mother(temp_db, monkeypatch):
    """共享子项删掉后，若仍被其他母项引用，prune 时不删除（仅更新引用）。"""
    c = _test_setup(temp_db, monkeypatch)
    m1 = _insert_mother(c.plan_repo, 2001, runs=2, group=1)
    m2 = _insert_mother(c.plan_repo, 2002, runs=2, group=2)
    plan_rebuild.rebuild_children(create=True, prune=True)
    kid = _child_rows(temp_db)[0]
    assert sorted(int(x) for x in kid["source_mother_ids"].split(",") if x) == sorted([m1, m2])

    # 删除一个母项 → 该母项退出引用；子项仍被 m2 引用 → 保留且 source 只剩 m2
    c.plan_repo.delete(m1)
    plan_rebuild.rebuild_children(create=False, prune=True)
    kids = _child_rows(temp_db)
    assert len(kids) == 1
    assert [int(x) for x in kids[0]["source_mother_ids"].split(",") if x] == [m2]


def test_prune_releases_child_binding(temp_db, monkeypatch):
    """prune 删除子项时其蓝图绑定被释放：关联表清空、蓝图归还不再占用（无孤儿行）。"""
    c = _test_setup(temp_db, monkeypatch)
    m1 = _insert_mother(c.plan_repo, 2001, runs=2, group=1)
    plan_rebuild.rebuild_children(create=True, prune=True)
    kid = _child_rows(temp_db)[0]
    # create 阶段库存为空未自动绑；这里手动绑给子项
    bp_id = inventory_manager.add_blueprint(1, 3003, is_bpo=False, me_level=0, te_level=0, runs=10, quantity=1)
    assert plan_execution.bind_blueprints(kid["id"], [bp_id])
    assert plan_execution.get_plan_blueprints(kid["id"]) == [bp_id]

    c.plan_repo.delete(m1)
    res = plan_rebuild.rebuild_children(create=False, prune=True)
    assert res["deleted"] == 1
    assert _child_rows(temp_db) == []
    with temp_db.connect("user") as conn:
        rows = conn.execute("SELECT * FROM plan_blueprint_bindings WHERE plan_id=?", (kid["id"],)).fetchall()
    assert rows == []  # 无孤儿绑定行
    assert bp_id not in plan_execution.get_occupied_blueprint_ids()  # 蓝图归还


def test_created_child_auto_binds_when_inventory_available(temp_db, monkeypatch):
    """新建子项时若库存有可用蓝图 → 自动绑定；无蓝图 → 保持未绑。"""
    c = _test_setup(temp_db, monkeypatch)
    inventory_manager.add_blueprint(1, 3003, is_bpo=False, me_level=5, te_level=0, runs=10, quantity=1)
    _insert_mother(c.plan_repo, 2001, runs=2, group=1)
    plan_rebuild.rebuild_children(create=True, prune=True)
    kid = _child_rows(temp_db)[0]
    assert kid["product_type_id"] == 2003
    assert plan_execution.get_plan_blueprints(kid["id"])  # 已自动绑定


def test_new_child_deposit_defaults_to_mother_mat_hangar(temp_db, monkeypatch):
    """新拆解子项输出机库默认=母项制造机库（随 insert_child_plan 落库）。"""
    c = _test_setup(temp_db, monkeypatch)
    _insert_mother(c.plan_repo, 2001, runs=2, group=1, mat_hangar_id=7)
    plan_rebuild.rebuild_children(create=True, prune=True)
    kid = _child_rows(temp_db)[0]
    assert kid["deposit_hangar_id"] == 7


def test_deposit_backfill_skips_locked_and_keeps_manual(temp_db, monkeypatch):
    """存量 NULL 子项回填母项制造机库：锁定行跳过、手动非空不覆盖。"""
    c = _test_setup(temp_db, monkeypatch)
    m1 = _insert_mother(c.plan_repo, 2001, runs=2, group=1, mat_hangar_id=None)
    plan_rebuild.rebuild_children(create=True, prune=True)
    kid = _child_rows(temp_db)[0]
    assert kid["deposit_hangar_id"] is None  # 母项无机库 → NULL

    # 锁定行（投产中）不回填
    c.plan_repo.update(m1, mat_hangar_id=7)
    c.plan_repo.update(kid["id"], status="in_progress")
    plan_rebuild.rebuild_children(create=True, prune=True)
    assert _child_rows(temp_db)[0]["deposit_hangar_id"] is None

    # 解锁后回填为母项制造机库
    c.plan_repo.update(kid["id"], status="pending")
    plan_rebuild.rebuild_children(create=True, prune=True)
    assert _child_rows(temp_db)[0]["deposit_hangar_id"] == 7

    # 手动已设置（非空）不被覆盖
    c.plan_repo.update(kid["id"], deposit_hangar_id=99)
    plan_rebuild.rebuild_children(create=True, prune=True)
    assert _child_rows(temp_db)[0]["deposit_hangar_id"] == 99


def test_new_child_inherits_mother_facility_and_char(temp_db, monkeypatch):
    """新拆解子项继承母项的 facility 与 char_name，避免工期按 0 技能基础时间计算。"""
    c = _test_setup(temp_db, monkeypatch)
    m1 = _insert_mother(c.plan_repo, 2001, runs=2, group=1, mat_hangar_id=7)
    c.plan_repo.update(m1, facility="通用仓库", char_name="Meyer Hermann")
    plan_rebuild.rebuild_children(create=True, prune=True)
    with temp_db.connect("user") as conn:
        row = conn.execute("SELECT facility, char_name FROM production_plans WHERE sub_level > 0").fetchone()
    assert row["facility"] == "通用仓库"
    assert row["char_name"] == "Meyer Hermann"
