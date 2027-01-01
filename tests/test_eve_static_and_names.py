"""EVE 静态数据与名称解析测试：技能键、技能/星系/蓝图名称解析、物品种类、脑插、仓储与术语一致性。"""

from __future__ import annotations

import ast
import importlib.util
import json
import sqlite3
from pathlib import Path
from typing import cast

import pytest

from core import skill_keys
from core.skill_keys import ALL_SKILL_KEYS
from domain.formulas import DEFAULT_WASTEFACTOR
from repositories.blueprint_repository import BlueprintRepository
from repositories.item_repository import ItemRepository
from services.esi.char_config_validator import _LEGACY_SKILL_KEYS, _migrate_legacy_skill_keys
from services.esi.implant_loader import _implant_slot, _parse_implant_bonus
from services.infra import name_resolver
from services.infra.database_manager import DB_PATH_MAP
from services.infra.item_kind import (
    blueprint_type_ids,
    ensure_item_name_indexes,
    is_material_name,
    looks_like_blueprint_name,
)
from services.infra.name_resolver import search_item_type_id, search_item_type_ids_batch
from services.infra.terminology import term
from services.infra.ui_data_service import resolve_plan_blueprint_name
from services.storage.blueprint_reader import (
    get_blueprint_materials,
    get_blueprint_products,
    get_blueprint_type_for_product,
)
from services.storage.inventory_clipboard_service import parse_clipboard_rows

pytestmark = pytest.mark.fast

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_TERM_FILE = _PROJECT_ROOT / "data" / "terminology.json"


def _load_terminology() -> dict:
    if not _TERM_FILE.exists():
        return {}
    return cast("dict", json.loads(_TERM_FILE.read_text(encoding="utf-8")))


def _skill_categories() -> list[tuple[str, list[str]]]:
    """从 char_settings_common 读出 SKILL_CATEGORIES（不 import，避免拉起 Qt）。"""
    src = (_PROJECT_ROOT / "core" / "char_settings_common.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    for node in tree.body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", None) == "SKILL_CATEGORIES":
            return [(name, list(skills)) for name, _icon, skills in ast.literal_eval(node.value)]
    raise AssertionError("SKILL_CATEGORIES 未找到")


# ── core.skill_keys ──────────────────────────────────────────────


def test_skill_keys_are_non_empty_and_unique():
    assert ALL_SKILL_KEYS, "core/skill_keys.py 的 ALL_SKILL_KEYS 不应为空"
    assert all(key.strip() for key in ALL_SKILL_KEYS), "技能键不应为空串"
    assert len(set(ALL_SKILL_KEYS)) == len(ALL_SKILL_KEYS), "技能键不应重复"


def test_every_skill_key_registered_in_terminology_json():
    skill_names = cast("dict[str, str]", _load_terminology()["skill_names"])
    registered = set(skill_names.values())
    missing = [key for key in ALL_SKILL_KEYS if key not in registered]
    assert not missing, f"以下技能键未在 data/terminology.json 的 skill_names 注册：{missing}"


def test_terminology_service_returns_same_chinese_name():
    skill_names = cast("dict[str, str]", _load_terminology()["skill_names"])
    english_by_chinese = {zh: en for en, zh in skill_names.items()}
    for key in ALL_SKILL_KEYS:
        assert term.skill_name(english_by_chinese[key]) == key, f"术语服务反查不一致：{key}"


# ── 技能名防漂移与旧键迁移 ───────────────────────────────────────


@pytest.fixture
def sde_ref_conn():
    """用真实 reference.db（含 SDE 技能表）只读连接；不可用则跳过。"""
    from core.paths import REF_DB_PATH

    if not Path(REF_DB_PATH).exists():
        pytest.skip("reference.db 不存在")
    conn = sqlite3.connect(f"file:{Path(REF_DB_PATH).as_posix()}?mode=ro", uri=True)
    try:
        try:
            has_data = bool(conn.execute("SELECT 1 FROM item WHERE group_id = 270 LIMIT 1").fetchone())
        except sqlite3.OperationalError:
            has_data = False
        if not has_data:
            pytest.skip("测试库无 SDE 技能数据（reference.db 未初始化）")
        yield conn
    finally:
        conn.close()


def _resolves_in_sde(conn: sqlite3.Connection, name: str) -> bool:
    return bool(conn.execute("SELECT 1 FROM item WHERE zh_name = ? OR en_name = ? LIMIT 1", (name, name)).fetchone())


class TestUiSkillNames:
    def test_every_ui_skill_name_exists_in_sde(self, sde_ref_conn):
        missing: list[str] = []
        for _category, skills in _skill_categories():
            for name in skills:
                if not _resolves_in_sde(sde_ref_conn, name):
                    missing.append(name)
        assert not missing, (
            f"以下技能名在 SDE 中不存在（改名了或已移除），会导致等级静默读成 0：{missing}；"
            f"若是改名，请同时更新 services/char_config_validator._LEGACY_SKILL_KEYS"
        )

    def test_legacy_rename_source_is_gone(self, sde_ref_conn):
        still_valid = [old for old in _LEGACY_SKILL_KEYS if _resolves_in_sde(sde_ref_conn, old)]
        assert not still_valid, f"这些旧名在 SDE 里仍然有效，不该列为历史名：{still_valid}"

    def test_legacy_rename_target_exists(self, sde_ref_conn):
        broken = [new for new in _LEGACY_SKILL_KEYS.values() if not _resolves_in_sde(sde_ref_conn, new)]
        assert not broken, f"这些新名在 SDE 中不存在：{broken}"


class TestTerminologyRegistry:
    def test_registered_chinese_names_resolve(self, sde_ref_conn):
        data = _load_terminology()
        names = {v for v in (data.get("skill_names") or {}).values() if v}
        assert names, "skill_names 不应为空"
        broken = [n for n in names if not _resolves_in_sde(sde_ref_conn, n)]
        assert not broken, f"terminology.skill_names 中这些中文名在 SDE 找不到：{broken}"


class TestLegacyKeyMigration:
    def test_migrate_moves_level_to_current_name(self):
        skills = {"电子技术": 5}
        _migrate_legacy_skill_keys(skills)
        assert skills["电子工程学"] == 5
        assert skills["电子技术"] == 5

    def test_migrate_does_not_clobber_existing_new_value(self):
        skills = {"机械工程": 2, "机械工程学": 5}
        _migrate_legacy_skill_keys(skills)
        assert skills["机械工程学"] == 5

    def test_migrate_is_idempotent(self):
        skills = {"量子物理": 3}
        _migrate_legacy_skill_keys(skills)
        _migrate_legacy_skill_keys(skills)
        assert skills["量子物理学"] == 3

    def test_migrate_noop_without_legacy_keys(self):
        skills = {"工业理论": 5}
        _migrate_legacy_skill_keys(skills)
        assert skills == {"工业理论": 5}


# ── 星系名与科研改件术语解析 ─────────────────────────────────────


def _add_solar_systems(db_manager):
    with db_manager.connect("ref") as conn:
        conn.execute(
            "CREATE TABLE solar_system (solar_system_id INTEGER PRIMARY KEY, solar_system_name TEXT, security REAL)"
        )
        conn.execute(
            "INSERT INTO solar_system (solar_system_id, solar_system_name, security) VALUES (?, ?, ?)",
            (30000142, "Jita", 0.9),
        )
        conn.execute(
            "INSERT INTO solar_system (solar_system_id, solar_system_name, security) VALUES (?, ?, ?)",
            (30000143, "Maire", 0.6),
        )
    return db_manager


class TestTerminologySystemName:
    def test_known_system(self):
        assert term.system_name("Jita") == "吉他"

    def test_unknown_returns_none(self):
        assert term.system_name("Maire") is None

    def test_search_by_zh(self):
        assert "Jita" in term.search_system_names("吉他")

    def test_search_no_match(self):
        assert term.search_system_names("不存在星系XYZ") == []


class TestTerminologyRigCategory:
    def test_me_research_standard_term(self):
        assert term.rig_category("me_research") == "材料效率研究"

    def test_te_research_standard_term(self):
        assert term.rig_category("te_research") == "生产效率研究"

    def test_invention_term(self):
        assert term.rig_category("invention") == "发明"

    def test_unknown_returns_none(self):
        assert term.rig_category("nope") is None


class TestResolveSystemName:
    def test_zh_en_pair(self, db_manager):
        _add_solar_systems(db_manager)
        with db_manager.connect("ref") as conn:
            assert name_resolver.resolve_system_name(conn, 30000142) == "吉他 (Jita)"

    def test_en_only_fallback(self, db_manager):
        _add_solar_systems(db_manager)
        with db_manager.connect("ref") as conn:
            assert name_resolver.resolve_system_name(conn, 30000143) == "Maire"

    def test_unknown_id_fallback(self, db_manager):
        _add_solar_systems(db_manager)
        with db_manager.connect("ref") as conn:
            assert name_resolver.resolve_system_name(conn, 99999999) == "99999999"


class TestResolveSystemNamesBatch:
    def test_batch_zh_en(self, db_manager):
        _add_solar_systems(db_manager)
        with db_manager.connect("ref") as conn:
            result = name_resolver.resolve_system_names_batch(conn, [30000142, 30000143])
        assert result == {30000142: "吉他 (Jita)", 30000143: "Maire"}

    def test_batch_en_only(self, db_manager):
        _add_solar_systems(db_manager)
        with db_manager.connect("ref") as conn:
            result = name_resolver.resolve_system_names_batch(conn, [30000142, 30000143], language="en-US")
        assert result == {30000142: "Jita", 30000143: "Maire"}

    def test_empty(self, db_manager):
        with db_manager.connect("ref") as conn:
            assert name_resolver.resolve_system_names_batch(conn, []) == {}


# ── services.infra.item_kind 与剪贴板蓝图过滤 ──────────────────────────

_ITEM_DDL = """
CREATE TABLE item (
    type_id INTEGER PRIMARY KEY,
    zh_name TEXT,
    en_name TEXT,
    zh_group_name TEXT,
    en_group_name TEXT
)
"""

_ITEMS = [
    (1001, "三钛合金", "Tritanium", "矿物", "Mineral"),
    (3001, "渡鸦级蓝图", "Raven Blueprint", "战列舰蓝图", "Battleship Blueprint"),
    (
        57495,
        "神经链接增强器反应配方",
        "Neuro-Link Formula",
        "分子熔铸反应配方",
        "Molecular-Forged Reaction Formulas",
    ),
    (
        43729,
        "屹立大型蓝图拷贝优化 I",
        "Standup L-Set Blueprint Copy Optimization I",
        "建筑工程大型改装件 - 蓝图拷贝优化",
        "Structure Engineering Rig L - Blueprint Copy Optimization",
    ),
    (28734, "莫德团雷达ECM", "Mordus Radar ECM", "ECM发生器蓝图", "ECM Blueprint"),
    (9001, "无组名物品", "No Group Item", None, None),
]


@pytest.fixture
def mem_item_conn():
    conn = sqlite3.connect(":memory:")
    conn.execute(_ITEM_DDL)
    conn.executemany("INSERT INTO item VALUES (?, ?, ?, ?, ?)", _ITEMS)
    conn.commit()
    yield conn
    conn.close()


class TestLooksLikeBlueprintName:
    def test_markers(self):
        assert looks_like_blueprint_name("渡鸦级蓝图") is True
        assert looks_like_blueprint_name("Raven Blueprint") is True
        assert looks_like_blueprint_name("BLUEPRINT II") is True
        assert looks_like_blueprint_name("神经链接增强器反应配方") is True

    def test_non_blueprint(self):
        assert looks_like_blueprint_name("碳纤维") is False
        assert looks_like_blueprint_name("") is False
        assert looks_like_blueprint_name(None) is False


class TestBlueprintTypeIds:
    def test_group_suffix_predicate(self, mem_item_conn):
        ids = blueprint_type_ids(mem_item_conn, [1001, 3001, 57495, 43729, 28734, 9001])
        assert ids == {3001, 57495, 28734}

    def test_empty_input(self, mem_item_conn):
        assert blueprint_type_ids(mem_item_conn, []) == set()
        assert blueprint_type_ids(mem_item_conn, [None, 0]) == set()

    def test_fail_open_on_missing_column(self):
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE item (type_id INTEGER PRIMARY KEY, zh_name TEXT, en_name TEXT)")
        conn.execute("INSERT INTO item VALUES (1001, '三钛合金', 'Tritanium')")
        assert blueprint_type_ids(conn, [1001]) == set()
        conn.close()


class TestIsMaterialName:
    def test_material(self, mem_item_conn):
        assert is_material_name(mem_item_conn, "三钛合金") is True

    def test_blueprint_marker_short_circuits(self, mem_item_conn):
        assert is_material_name(mem_item_conn, "渡鸦级蓝图") is False
        assert is_material_name(mem_item_conn, "屹立大型蓝图拷贝优化 I") is False

    def test_markerless_blueprint(self, mem_item_conn):
        assert is_material_name(mem_item_conn, "莫德团雷达ECM") is False

    def test_unknown_name(self, mem_item_conn):
        assert is_material_name(mem_item_conn, "完全不存在的东西") is False
        assert is_material_name(mem_item_conn, "") is False


class TestParseClipboardRowsFiltersBlueprints:
    def test_mixed_clipboard(self, mem_item_conn):
        raw = "三钛合金\t1,000\n渡鸦级蓝图\t10\t20\t3\t原图\n"
        rows, filtered = parse_clipboard_rows(mem_item_conn, raw)
        assert filtered == 1
        assert [r["type_id"] for r in rows] == [1001]
        assert rows[0]["qty"] == 1000

    def test_unmatched_blueprint_name_filtered(self, mem_item_conn):
        rows, filtered = parse_clipboard_rows(mem_item_conn, "未知蓝图甲\t5\n")
        assert rows == []
        assert filtered == 1

    def test_unmatched_unknown_name_kept(self, mem_item_conn):
        rows, filtered = parse_clipboard_rows(mem_item_conn, "完全不存在的东西\t5\n")
        assert filtered == 0
        assert len(rows) == 1
        assert rows[0]["type_id"] is None

    def test_rig_name_kept_as_material(self, mem_item_conn):
        rows, filtered = parse_clipboard_rows(mem_item_conn, "屹立大型蓝图拷贝优化 I\t2\n")
        assert filtered == 0
        assert [r["type_id"] for r in rows] == [43729]


class TestEnsureItemNameIndexes:
    def test_creates_both_indexes_once(self, mem_item_conn):
        assert ensure_item_name_indexes(mem_item_conn) == 2
        names = {r[0] for r in mem_item_conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()}
        assert {"idx_item_zh_name", "idx_item_en_name"} <= names
        assert ensure_item_name_indexes(mem_item_conn) == 0

    def test_missing_columns_skipped(self):
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE item (type_id INTEGER PRIMARY KEY, zh_name TEXT)")
        assert ensure_item_name_indexes(conn) == 1
        conn.close()


# ── ItemRepository ───────────────────────────────────────────────


@pytest.fixture
def item_repo(db_manager) -> ItemRepository:
    with db_manager.connect("ref") as conn:
        conn.executescript(
            """
            CREATE TABLE item (type_id INTEGER PRIMARY KEY, zh_name TEXT, en_name TEXT, volume REAL,
                               group_id INTEGER, market_group_id INTEGER);
            CREATE TABLE market_tree (market_group_id INTEGER PRIMARY KEY, parent_group_id INTEGER,
                                      zh_name TEXT, en_name TEXT);
            INSERT INTO item VALUES
                (101,'渡鸦级','Raven',1.0,25,9001), (102,'渡鸦级海军型','Raven Navy Issue',2.5,25,9003),
                (103,'乌鸦级','Caldari Raven',1.0,25,9004), (104,NULL,'Basilisk',1.0,25,9002),
                (105,'行星指挥中心','Planetary Command Center',1.0,46,9101);
            INSERT INTO market_tree VALUES
                (9001,NULL,'舰船','Ships'), (9002,NULL,'装备','Modules'), (9003,9001,'战列舰','Battleships'),
                (9004,9003,'海军型','Navy Issue'), (9100,NULL,'行星开发','Planetary Industry'),
                (9101,9100,'指挥中心','Command Centers');
            """
        )
    return ItemRepository(db_manager)


def test_names_search_and_volume(item_repo):
    assert item_repo.get_by_id(101)["zh_name"] == "渡鸦级"
    assert item_repo.get_by_name("Raven")["type_id"] == 101
    assert item_repo.get_name(104) == "Basilisk"
    assert item_repo.get_name(999999) == "999999"
    assert item_repo.get_volume(102) == 2.5 and item_repo.get_volume(999999) == 1.0
    assert [r["type_id"] for r in item_repo.search_by_name("Raven")] == [101, 102, 103]
    assert [r["type_id"] for r in item_repo.search_by_name("Raven", limit=2)] == [101, 102]


def test_market_tree_queries(item_repo):
    got = item_repo.get_root_market_categories()
    assert set(got) == {(9001, "舰船"), (9002, "装备"), (9100, "行星开发")}
    assert [name for _gid, name in got] == sorted(name for _gid, name in got)
    assert item_repo.get_market_descendants(9001) == {101, 102, 103}
    assert item_repo.get_market_descendants(999999) == set()
    assert item_repo.get_planetary_product_ids() == {105}
    assert item_repo.count() == 5


# ── services.esi.implant_loader ──────────────────────────────────────


@pytest.mark.parametrize(
    ("attrs", "expected"),
    [
        ([{"attribute_id": 440, "value": -5}], "制造时间 -5%"),
        ([{"attribute_id": 379, "value": 10}], "精炼产出 +10%"),
        ([{"attribute_id": 440, "value": 0}, {"attribute_id": 999, "value": 5}], ""),
        ([{"attribute_id": 440, "value": -5}, {"attribute_id": 434, "value": 3}], "制造时间 -5%, 采矿量 +3%"),
    ],
)
def test_parse_implant_bonus(attrs, expected):
    assert _parse_implant_bonus(attrs) == expected


@pytest.mark.parametrize(
    ("attrs", "expected"),
    [
        ([{"attribute_id": 440}], "A"),
        ([{"attribute_id": 379}], "B"),
        ([{"attribute_id": 440}, {"attribute_id": 379}], "A"),
        ([{"attribute_id": 999}], "C"),
    ],
)
def test_implant_slot(attrs, expected):
    assert _implant_slot(attrs) == expected


# ── services.storage.blueprint_reader ────────────────────────────────────


def _bp_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE blueprint_products (
            blueprint_type_id INTEGER, activity TEXT, product_type_id INTEGER, quantity INTEGER);
        CREATE TABLE blueprint_activities (blueprint_type_id INTEGER, activity TEXT, time INTEGER);
        CREATE TABLE blueprint_materials (
            blueprint_type_id INTEGER, activity TEXT, material_type_id INTEGER, quantity INTEGER, wastefactor INTEGER);
        CREATE TABLE item (type_id INTEGER PRIMARY KEY, en_name TEXT, zh_name TEXT);
        INSERT INTO blueprint_products VALUES
            (45732, 'reaction', 16672, 20), (46207, 'reaction', 16672, 10000), (26843, 'manufacturing', 26842, 1);
        INSERT INTO blueprint_activities VALUES
            (45732, 'reaction', 100), (46207, 'reaction', 200), (26843, 'manufacturing', 3600);
        INSERT INTO blueprint_materials VALUES (46207, 'reaction', 34, 100, NULL), (46207, 'reaction', 35, 50, 5);
        INSERT INTO item VALUES
            (45732, 'Test Reaction Blueprint', '测试反应堆蓝图'),
            (46207, 'Tungsten Carbide Reaction Formula', '碳化钨反应配方'),
            (26843, '…TEST Blueprint', '…测试蓝图');
        """
    )
    return conn


def test_test_blueprint_never_beats_real_recipe():
    assert get_blueprint_products(_bp_conn(), 16672, "reaction") == (46207, 10000, 200)


def test_product_with_only_a_test_blueprint_is_still_returned():
    assert get_blueprint_type_for_product(_bp_conn(), 26842) == 26843


def test_materials_default_wastefactor_and_activity_filter():
    conn = _bp_conn()
    assert get_blueprint_materials(conn, 46207, "reaction") == [(34, 100, DEFAULT_WASTEFACTOR), (35, 50, 5)]
    assert get_blueprint_materials(conn, 46207) == []


# ── BlueprintRepository 市场分类树 & 蓝图名称复制 ────────────────


def test_market_tree_includes_reaction_product_group(temp_db):
    repo = BlueprintRepository(temp_db)
    before = {r["id"] for r in repo.get_manufacturable_market_tree()}
    assert 19 not in before, "夹具前提：贸易货物本不在制造树里"

    with temp_db.connect("bp") as conn:
        conn.execute("INSERT INTO blueprint_products VALUES (4001, 'reaction', 1001, 1)")

    rows = repo.get_manufacturable_market_tree()
    assert {r["id"] for r in rows} == before | {19}
    assert {"id", "p", "n"} == set(rows[0])
    node = next(r for r in rows if r["id"] == 19)
    assert (node["p"], node["n"]) == (None, "贸易货物")


def test_product_market_groups_skips_empty_unknown_and_null_group(temp_db):
    repo = BlueprintRepository(temp_db)
    assert repo.get_product_market_groups([]) == {}

    with temp_db.connect("ref") as conn:
        conn.execute("INSERT INTO item (type_id, zh_name, market_group_id) VALUES (9999, '无分类物品', NULL)")

    assert repo.get_product_market_groups([2001, 9999, 123456]) == {2001: 100}


@pytest.mark.parametrize(
    ("product_type_id", "expected"),
    [
        (2001, "渡鸦级蓝图"),
        (2002, None),
        (99999, None),
    ],
)
def test_manufacturing_blueprint_name(temp_db, product_type_id, expected):
    with temp_db.connect("ref") as conn:
        conn.execute(
            "INSERT INTO item (type_id, zh_name, en_name, market_group_id)"
            " VALUES (3001, '渡鸦级蓝图', 'Raven Blueprint', NULL)"
        )

    assert BlueprintRepository(temp_db).get_manufacturing_blueprint_name(product_type_id) == expected


def _seed_blueprint_item_names():
    conn = sqlite3.connect(DB_PATH_MAP["ref"])
    conn.executescript(
        """
        INSERT INTO item (type_id, zh_name, en_name) VALUES
            (3001, '渡鸦级蓝图', 'Raven Blueprint'),
            (3002, '无人机蓝图', 'Drone Blueprint');
        """
    )
    conn.commit()
    conn.close()


class TestResolvePlanBlueprintName:
    def test_direct_blueprint_type_id(self, temp_db):
        _seed_blueprint_item_names()
        plan = {"blueprint_type_id": 3002, "product_type_id": 2002, "product_name": "无人机"}
        assert resolve_plan_blueprint_name(plan, db=temp_db) == "无人机蓝图"

    def test_invention_copies_the_t1_input_blueprint(self, temp_db):
        _seed_blueprint_item_names()
        with sqlite3.connect(DB_PATH_MAP["bp"]) as conn:
            conn.execute("ALTER TABLE blueprint_products ADD COLUMN probability REAL")
            conn.execute("ALTER TABLE blueprint_activities ADD COLUMN max_production_limit INTEGER")
            conn.execute("INSERT INTO blueprint_products VALUES (3001, 'invention', 3009, 10, 0.34)")
            conn.execute("INSERT INTO blueprint_activities VALUES (3001, 'invention', 3600, NULL)")
        with sqlite3.connect(DB_PATH_MAP["ref"]) as conn:
            conn.execute(
                "INSERT INTO item (type_id, zh_name, en_name) VALUES (3009, '渡鸦级蓝图 II', 'Raven II Blueprint')"
            )
        plan = {
            "product_type_id": 3009,
            "blueprint_type_id": 3009,
            "product_name": "渡鸦级蓝图 II",
            "activity": "invention",
        }
        assert resolve_plan_blueprint_name(plan, db=temp_db) == "渡鸦级蓝图"

    def test_reverse_map_when_bpid_missing(self, temp_db):
        _seed_blueprint_item_names()
        plan = {"blueprint_type_id": None, "product_type_id": 2001, "product_name": "渡鸦级"}
        assert resolve_plan_blueprint_name(plan, db=temp_db) == "渡鸦级蓝图"

    def test_non_manufacturable_falls_back_to_product(self, temp_db):
        plan = {"product_type_id": 1001, "product_name": "三钛合金"}
        assert resolve_plan_blueprint_name(plan, db=temp_db) == "三钛合金"

    def test_empty_plan(self, temp_db):
        assert resolve_plan_blueprint_name({}, db=temp_db) == ""


# ── 术语一致性 ───────────────────────────────────────────────────


@pytest.fixture(scope="module")
def sde_skills() -> dict[str, str]:
    """返回 SDE 中所有技能的 {zh_name: en_name} 映射。"""
    from core.paths import REF_DB_PATH

    try:
        conn = sqlite3.connect(str(REF_DB_PATH))
        cur = conn.cursor()
        cur.execute("SELECT en_name, zh_name FROM item WHERE category_id=16")
        sde = {r[1]: r[0] for r in cur.fetchall() if r[1]}
        conn.close()
    except sqlite3.Error:
        sde = {}
    if not sde:
        pytest.skip("reference.db 未填充技能分类数据（item.category_id），跳过 SDE 技能一致性检查")
    return sde


@pytest.fixture(scope="module")
def terminology_data() -> dict:
    return _load_terminology()


def _get_skills_from_charsettings() -> list[str]:
    target = _PROJECT_ROOT / "core" / "char_settings_common.py"
    spec = importlib.util.spec_from_file_location("char_settings_common", target)
    if spec is None or spec.loader is None:
        return []
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except Exception:
        pass
    if hasattr(mod, "ALL_SKILLS"):
        return mod.ALL_SKILLS  # type: ignore[no-any-return]

    skills: list[str] = []
    tree = ast.parse(target.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.List):
            strs = [elt.value for elt in node.elts if isinstance(elt, ast.Constant) and isinstance(elt.value, str)]
            if len(strs) > 5:
                skills.extend(strs)
    return skills


def test_charsettings_skills_match_sde(sde_skills):
    code_skills = _get_skills_from_charsettings()
    assert code_skills, "未能加载 char_settings_view 中的技能名"

    KNOWN_NON_SDE = {
        "血袭者改造技术研究",
        "天蛇改造技术研究",
        "天使改造技术研究",
        "古斯塔斯改造技术研究",
        "电子子系统技术",
        "电子技术",
        "核物理",
        "高频激发物理学",
        "生化反应学",
    }
    sde_zh = set(sde_skills)
    sde_en = set(sde_skills.values())
    not_found = []
    for s in code_skills:
        if s in KNOWN_NON_SDE or s in sde_zh or s in sde_en:
            continue
        if not any(s[:4] in zh or zh[:4] in s for zh in sde_zh):
            not_found.append(s)

    assert not not_found, (
        f"SDE 中找不到以下技能名（{len(not_found)} 个）:\n"
        + "\n".join(f"  - {s}" for s in not_found)
        + "\n提示: 查 SDE: SELECT en_name, zh_name FROM item WHERE category_id=16"
    )


def _extract_skill_keys_from_eve_formulas() -> set[str]:
    src = _PROJECT_ROOT / "core" / "eve_formulas.py"
    tree = ast.parse(src.read_text(encoding="utf-8"))
    keys: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr == "get" and node.args and isinstance(node.args[0], ast.Constant):
                keys.add(str(node.args[0].value))
    return keys


def test_eve_formulas_skill_keys_match_terminology(terminology_data):
    formula_keys = _extract_skill_keys_from_eve_formulas()
    skill_names_data = terminology_data.get("skill_names", {})
    skill_aliases_data = terminology_data.get("skill_aliases", {})

    registered_names: set[str] = set(skill_names_data.values())
    registered_names.update(skill_aliases_data.values())

    NON_SKILL_KEYS = {"faction_standing", "corp_standing", "skills", "market", "jita", "amarr", "dodixie", "rens"}
    skill_keys_found = {k for k in formula_keys if k not in NON_SKILL_KEYS and len(k) > 2 and not k.isascii()}

    not_found = [key for key in sorted(skill_keys_found) if key not in registered_names]
    assert not not_found, (
        "以下技能名在 terminology.json 的 skill_names/skill_aliases 中缺失:\n"
        + "\n".join(f"  - {s}" for s in not_found)
        + "\n提示: 在 terminology.json 的 skill_names 中添加，如 "
        f'  "Reprocessing": "{not_found[0]}"'
        if not_found
        else ""
    )


def test_mineral_names_covered_by_terminology(terminology_data):
    KNOWN_MINERALS = {34, 35, 36, 37, 38, 39, 40, 4247, 4312}
    overrides = {int(k): v for k, v in terminology_data.get("item_overrides", {}).items()}
    missing = [tid for tid in sorted(KNOWN_MINERALS) if tid not in overrides]
    assert not missing, "以下矿物 type_id 未在 terminology.json 的 item_overrides 中定义:\n" + "\n".join(
        f"  - {tid}" for tid in missing
    )


def test_refining_skill_name_consistency(sde_skills, terminology_data):
    sde_zh_names = set(sde_skills.keys())
    assert "提炼学概论" in sde_zh_names, 'SDE 中缺少"提炼学概论"，检查 SDE 数据'
    assert "提炼效率理论" in sde_zh_names, 'SDE 中缺少"提炼效率理论"，检查 SDE 数据'

    registered_zh = set(terminology_data.get("skill_names", {}).values())
    registered_zh.update(terminology_data.get("skill_aliases", {}).values())

    assert "提炼学概论" in registered_zh, '"提炼学概论" 不在 terminology.json 的 skill_names 中'
    assert "提炼效率理论" in registered_zh, '"提炼效率理论" 不在 terminology.json 的 skill_names 中'

    assert skill_keys.REPROCESSING == "提炼学概论", "core/skill_keys.REPROCESSING 常量值必须等于 SDE 官方名"
    assert skill_keys.REPROCESSING_EFFICIENCY == "提炼效率理论", (
        "core/skill_keys.REPROCESSING_EFFICIENCY 常量值必须等于 SDE 官方名"
    )
    formula_src = (_PROJECT_ROOT / "core" / "eve_formulas.py").read_text(encoding="utf-8")
    assert "REPROCESSING" in formula_src, "eve_formulas.py 应引用 core.skill_keys.REPROCESSING 常量"
    assert "REPROCESSING_EFFICIENCY" in formula_src, (
        "eve_formulas.py 应引用 core.skill_keys.REPROCESSING_EFFICIENCY 常量"
    )


def test_blueprint_group_suffix_matches_ccp_category():
    from core.paths import REF_DB_PATH

    try:
        conn = sqlite3.connect(str(REF_DB_PATH))
    except sqlite3.Error as exc:
        pytest.skip(f"需要本地 database/reference.db（CI 不生成这些库，不可打开）：{exc}")
    try:
        try:
            cat9 = {r[0] for r in conn.execute("SELECT type_id FROM item WHERE category_id = 9")}
        except sqlite3.OperationalError as exc:
            pytest.skip(f"需要本地 database/reference.db（item 表）；CI 不生成这些库，无可比对的权威来源（{exc}）")
        if not cat9:
            pytest.skip("reference.db 的 item.category_id 为空（老库），无可比对的权威来源")

        suffix = {
            r[0]
            for r in conn.execute(
                """SELECT type_id FROM item WHERE
                   en_group_name LIKE '%Blueprint' OR en_group_name LIKE '%Blueprints'
                   OR en_group_name LIKE '%Formula' OR en_group_name LIKE '%Formulas'
                   OR zh_group_name LIKE '%蓝图' OR zh_group_name LIKE '%公式'
                   OR zh_group_name LIKE '%配方'"""
            )
        }
    finally:
        conn.close()

    false_positive = suffix - cat9
    false_negative = cat9 - suffix

    assert not false_positive, (
        f"{len(false_positive)} 件被 group 名后缀误判为蓝图（CCP 分类不是 9）：{sorted(false_positive)[:10]}"
    )
    assert not false_negative, (
        f"{len(false_negative)} 件蓝图被 group 名后缀漏判（CCP 分类 9）：{sorted(false_negative)[:10]}"
    )


# ════════════════════════════════════════════════════════════════
#  名称→type_id 四级回退与批量等价（原 test_name_resolver.py）
# ════════════════════════════════════════════════════════════════


def _build_item_db(db_manager):
    """在空 reference.db 建 item 表，模拟「三钛合金条」等真实场景"""
    with db_manager.connect("ref") as conn:
        conn.execute("CREATE TABLE item (type_id INTEGER PRIMARY KEY, zh_name TEXT, en_name TEXT)")
        conn.execute(
            "INSERT INTO item (type_id, zh_name, en_name) VALUES (?, ?, ?)",
            (25595, "三钛合金条", "Alloyed Tritanium Bar"),
        )
        conn.execute(
            "INSERT INTO item (type_id, zh_name, en_name) VALUES (?, ?, ?)",
            (2001, "渡鸦级", "Raven"),
        )
    return db_manager


def test_exact_match_zh(db_manager):
    """中文名精确匹配"""
    db = _build_item_db(db_manager)
    with db.connect("ref") as conn:
        assert search_item_type_id(conn, "渡鸦级") == 2001


def test_exact_match_en(db_manager):
    """英文名精确匹配"""
    db = _build_item_db(db_manager)
    with db.connect("ref") as conn:
        assert search_item_type_id(conn, "Raven") == 2001


def test_terminology_override_priority_over_like(db_manager):
    """「三钛合金」(基础矿物 34) 不在 item 表，优先 terminology，不能被 LIKE 误命中"""
    db = _build_item_db(db_manager)
    with db.connect("ref") as conn:
        # 若无优先排序，LIKE '%三钛合金%' 会命中「三钛合金条」(25595)
        assert search_item_type_id(conn, "三钛合金") == 34


def test_like_fallback_substring(db_manager):
    """子串名仍可精确命中 item 表"""
    db = _build_item_db(db_manager)
    with db.connect("ref") as conn:
        assert search_item_type_id(conn, "三钛合金条") == 25595


def test_unknown_returns_none(db_manager):
    """未知名称返回 None"""
    db = _build_item_db(db_manager)
    with db.connect("ref") as conn:
        assert search_item_type_id(conn, "不存在物品XYZ") is None


def test_blank_name_returns_none(db_manager):
    """空名/纯空白返回 None"""
    db = _build_item_db(db_manager)
    with db.connect("ref") as conn:
        assert search_item_type_id(conn, "") is None
        assert search_item_type_id(conn, "   ") is None


# ════════════════════════════════════════════════════════════════
#  批量匹配（整仓剪贴板导入）—— 必须与逐行调用逐项等价
# ════════════════════════════════════════════════════════════════


class TestBatchSearch:
    def test_batch_matches_row_by_row(self, db_manager):
        """命中/术语反向/模糊/未命中的四类名字，批量结果与逐行 search_item_type_id 完全一致"""
        db = _build_item_db(db_manager)
        with db.connect("ref") as conn:
            conn.execute(
                "INSERT INTO item (type_id, zh_name, en_name) VALUES (?, ?, ?)",
                (34, None, None),  # 基础矿物只在 terminology 注册
            )
            conn.commit()
            names = ["渡鸦级", "Raven", "三钛合金", "三钛合金条", "不存在物品XYZ", ""]
            batch = search_item_type_ids_batch(conn, names)
            assert batch == {n: search_item_type_id(conn, n) for n in names}
            assert batch["渡鸦级"] == 2001
            assert batch["三钛合金"] == 34
            assert batch["不存在物品XYZ"] is None

    def test_batch_dedups_and_keeps_original_keys(self, db_manager):
        """同名重复行只查一次，且原样键（含空串）都在返回里"""
        db = _build_item_db(db_manager)
        with db.connect("ref") as conn:
            batch = search_item_type_ids_batch(conn, ["渡鸦级", "渡鸦级", "", "渡鸦级"])
            assert batch == {"渡鸦级": 2001, "": None}
