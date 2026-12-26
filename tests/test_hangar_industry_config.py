"""机库工业配置解析测试 — 结构基数/改件映射/加成解析/校验"""

import asyncio
import sqlite3
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

import pytest

from domain.rigs import rig_category_applies, rig_category_for_product
from services.importers import getrigdata
from services.industry import hangar_industry_config as hic


@pytest.fixture
def rig_db(temp_db):
    """temp_db + ref 建 structure_rigs（2 个 M 改件）+ user 建 hangars(v6)"""
    with temp_db.connect("ref") as conn:
        conn.executescript(
            """
            CREATE TABLE structure_rigs (
                type_id INTEGER PRIMARY KEY,
                mat_bonus REAL DEFAULT 0.0,
                time_bonus REAL DEFAULT 0.0
            );
            INSERT INTO structure_rigs VALUES (43920, -2.0, 0.0);   -- M 材料效率 I
            INSERT INTO structure_rigs VALUES (37160, 0.0, -20.0);  -- M 时间效率 I
            """
        )
    with temp_db.connect("user") as conn:
        conn.executescript(
            """
            CREATE TABLE hangars (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                notes TEXT DEFAULT '',
                solar_system_id INTEGER DEFAULT NULL,
                facility_type TEXT DEFAULT NULL,
                facility_tax REAL DEFAULT NULL,
                rigs TEXT DEFAULT NULL
            );
            INSERT INTO hangars (id, name, facility_type, facility_tax, rigs)
            VALUES (1, '制造仓', 'raitaru', 0.5, '[43920, 37160]');
            INSERT INTO hangars (id, name, facility_type) VALUES (2, 'NPC仓', 'npc');
            """
        )
    return temp_db


class TestParseRigs:
    def test_none(self):
        assert hic.parse_rigs(None) == []
        assert hic.parse_rigs("") == []

    def test_invalid_json(self):
        assert hic.parse_rigs("{bad json") == []

    def test_non_list(self):
        assert hic.parse_rigs('"str"') == []
        assert hic.parse_rigs("42") == []

    def test_int_list(self):
        assert hic.parse_rigs("[43920, 37160]") == [43920, 37160]

    def test_mixed(self):
        assert hic.parse_rigs('[43920, "x", 37160]') == [43920, 37160]


class TestStructureBase:
    def test_all_structures_present(self):
        for key in ("npc", "raitaru", "azbel", "sotiyo"):
            assert key in hic.STRUCTURE_BASE
            base = hic.STRUCTURE_BASE[key]
            assert base["mat"] > 0 and base["cost"] > 0 and base["time"] > 0

    def test_rig_group_map_structure(self):
        # 53 个制造改件组，映射为 (size, category, effect)
        assert len(hic.RIG_GROUP_MAP) == 60
        for _gid, (size, cat, effect) in hic.RIG_GROUP_MAP.items():
            assert size in ("M", "L", "XL")
            assert cat
            assert effect in ("mat", "time", "both", "cost")


class TestResolveRigMultipliers:
    def test_empty_returns_one(self, rig_db):
        assert hic.resolve_rig_multipliers([], _db=rig_db) == (1.0, 1.0)

    def test_table_missing_degrades(self, temp_db):
        """structure_rigs 表未初始化 → 不崩，加成按 1.0"""
        assert hic.resolve_rig_multipliers([43920], _db=temp_db) == (1.0, 1.0)

    def test_unknown_rig_ignored(self, rig_db):
        """structure_rigs 缺行 → 加成按 0，倍率不变"""
        assert hic.resolve_rig_multipliers([99999], _db=rig_db) == (1.0, 1.0)

    def test_both_effect_rig_contributes_mat_and_time(self, rig_db):
        """both 效果改件（L/XL Efficiency）同时贡献材料与时间"""
        assert [g for g, (_, _, effect) in hic.RIG_GROUP_MAP.items() if effect == "both"], (
            "改件映射里应存在 both 效果组"
        )
        with rig_db.connect("ref") as conn:
            conn.execute(
                "INSERT OR REPLACE INTO structure_rigs (type_id, mat_bonus, time_bonus) VALUES (?, ?, ?)",
                (43924, -4.0, -20.0),
            )
        mat, tm = hic.resolve_rig_multipliers([43924], _db=rig_db)
        assert mat == pytest.approx(0.96)
        assert tm == pytest.approx(0.80)

    def test_single_mat_rig(self, rig_db):
        """材料效率 I (-2%) → 材料倍率 0.98"""
        assert hic.resolve_rig_multipliers([43920], _db=rig_db) == (0.98, 1.0)

    def test_multi_rigs_multiply(self, rig_db):
        """材料 -2% 与时间 -20% 乘算叠加"""
        mat, tm = hic.resolve_rig_multipliers([43920, 37160], _db=rig_db)
        assert mat == pytest.approx(0.98)
        assert tm == pytest.approx(0.80)


class TestResolveHangarIndustryConfig:
    def test_no_hangar_default(self, rig_db):
        cfg = hic.resolve_hangar_industry_config(None, _db=rig_db)
        assert cfg["structure_mat_saving"] == 1.0
        assert cfg["structure_time_mod"] == 1.0
        assert cfg["structure_cost_mult"] == 1.0
        assert cfg["facility_tax"] is None

    def test_npc(self, rig_db):
        cfg = hic.resolve_hangar_industry_config(2, _db=rig_db)
        assert cfg["structure_mat_saving"] == 1.0
        assert cfg["structure_time_mod"] == 1.0
        assert cfg["structure_cost_mult"] == 1.0
        assert cfg["facility_type"] == "npc"

    def test_raitaru_with_rigs(self, rig_db):
        """莱塔卢基数(0.99/0.97/0.85) × 改件(-2% 材料, -20% 时间)"""
        cfg = hic.resolve_hangar_industry_config(1, _db=rig_db)
        assert cfg["facility_type"] == "raitaru"
        assert cfg["facility_tax"] == 0.5
        assert cfg["structure_mat_saving"] == pytest.approx(0.99 * 0.98, abs=1e-6)
        assert cfg["structure_time_mod"] == pytest.approx(0.85 * 0.80, abs=1e-6)
        assert cfg["structure_cost_mult"] == pytest.approx(0.97)
        assert cfg["rig_ids"] == [43920, 37160]


class TestValidateRigSet:
    def test_npc_rejects_rigs(self, rig_db):
        problems = hic.validate_rig_set([43920], "npc", _db=rig_db)
        assert problems and "NPC 站" in problems[0]

    def test_unknown_rig(self, rig_db):
        """未知改件 → 报「不属于该设施可装配目录」"""
        with patch.object(hic, "get_rig_catalog", return_value=[]):
            problems = hic.validate_rig_set([99999], "raitaru", _db=rig_db)
        assert problems and "不属于" in problems[0]

    def test_category_conflict(self, rig_db):
        """同制造类别（equipment）两个改件互斥"""
        catalog = [
            {
                "type_id": 43920,
                "category_key": "equipment",
                "category_label": "装备制造",
                "zh_name": "材料效率I",
                "en_name": "",
                "group_id": 1816,
                "effect": "mat",
                "mat_bonus": -2.0,
                "time_bonus": 0.0,
            },
            {
                "type_id": 37160,
                "category_key": "equipment",
                "category_label": "装备制造",
                "zh_name": "时间效率I",
                "en_name": "",
                "group_id": 1819,
                "effect": "time",
                "mat_bonus": 0.0,
                "time_bonus": -20.0,
            },
        ]
        with patch.object(hic, "get_rig_catalog", return_value=catalog):
            problems = hic.validate_rig_set([43920, 37160], "raitaru", _db=rig_db)
        assert any("最多装配 1 个" in p for p in problems)

    def test_valid_empty(self, rig_db):
        assert hic.validate_rig_set([], "raitaru", _db=rig_db) == []


class TestGetRigCatalog:
    def test_npc_empty(self, rig_db):
        assert hic.get_rig_catalog("npc", _db=rig_db) == []

    def test_table_missing_degrades(self, monkeypatch):
        """structure_rigs 表不存在 → 主查询失败 → 降级仅列 item（加成 0），不崩"""
        import sqlite3

        def fake_execute(sql, *args, **kwargs):
            if "structure_rigs" in sql:
                raise sqlite3.OperationalError("no such table: structure_rigs")
            cur = MagicMock()
            cur.fetchall.return_value = [(43920, "材料效率I", "Rig", 1816, 0, 0)]
            return cur

        mock_conn = MagicMock()
        mock_conn.execute.side_effect = fake_execute
        cm = MagicMock()
        cm.__enter__.return_value = mock_conn
        mock_db = MagicMock()
        mock_db.connect.return_value = cm
        monkeypatch.setattr(hic, "_default_db", lambda: mock_db)

        catalog = hic.get_rig_catalog("raitaru")
        assert len(catalog) == 1
        assert catalog[0]["mat_bonus"] == 0.0  # 表未就绪 → 加成 0

    def test_unknown_facility_empty(self, rig_db):
        assert hic.get_rig_catalog("unknown", _db=rig_db) == []

    def test_parses_rows(self, rig_db, monkeypatch):
        """mock DB 返回改件行 → 解析为带加成/类别的目录"""
        rows = [
            (43920, "材料效率I", "Rig", 1816, -2.0, 0.0),
            (37160, "时间效率I", "Rig", 1819, 0.0, -20.0),
        ]
        mock_conn = MagicMock()
        mock_conn.execute.return_value.fetchall.return_value = rows
        cm = MagicMock()
        cm.__enter__.return_value = mock_conn
        mock_db = MagicMock()
        mock_db.connect.return_value = cm
        monkeypatch.setattr(hic, "_default_db", lambda: mock_db)

        catalog = hic.get_rig_catalog("raitaru")
        assert len(catalog) == 2
        assert catalog[0]["category_key"] == "equipment"
        assert catalog[0]["category_label"] == "装备制造"
        assert catalog[0]["mat_bonus"] == -2.0
        assert catalog[1]["time_bonus"] == -20.0


class TestRigCategoryLabel:
    """改件类别标签必须使用标准术语（terminology 权威）"""

    def test_me_research_standard(self):
        assert hic.rig_category_label("me_research") == "材料效率研究"

    def test_te_research_standard(self):
        assert hic.rig_category_label("te_research") == "生产效率研究"

    def test_equipment(self):
        assert hic.rig_category_label("equipment") == "装备制造"

    def test_unknown_fallback(self):
        assert hic.rig_category_label("nope") == "nope"

    def test_catalog_me_research_label_from_terminology(self, rig_db, monkeypatch):
        """get_rig_catalog 对科研改件（组 1844 me_research）类别标签走 terminology"""
        rows = [(43920, "材料效率I", "Rig", 1844, -2.0, 0.0)]
        mock_conn = MagicMock()
        mock_conn.execute.return_value.fetchall.return_value = rows
        cm = MagicMock()
        cm.__enter__.return_value = mock_conn
        mock_db = MagicMock()
        mock_db.connect.return_value = cm
        monkeypatch.setattr(hic, "_default_db", lambda: mock_db)

        catalog = hic.get_rig_catalog("raitaru")
        assert catalog[0]["category_key"] == "me_research"
        assert catalog[0]["category_label"] == "材料效率研究"


# ════════════════════════════════════════════════════════════════
#  结构改件成本属性与蓝图类别 → rig 映射（原 test_rig_multipliers.py）
# ════════════════════════════════════════════════════════════════


class _RigFakeDb:
    """最小 DatabaseManager 替身：`connect()` 返回同一个 sqlite 连接的上下文。"""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def connect(self, *aliases: str):
        @contextmanager
        def _cm():
            yield self._conn

        return _cm()


class _FakeClient:
    def __init__(self, payloads: dict[int, dict | None]) -> None:
        self._payloads = payloads

    async def fetch(self, url: str):
        type_id = int(url.split("/universe/types/")[1].split("/")[0])
        return self._payloads.get(type_id)


def _attrs(**kwargs: float) -> dict:
    return {"dogma_attributes": [{"attribute_id": int(k), "value": v} for k, v in kwargs.items()]}


def test_rig_cost_attr_parsing_and_old_cache_degradation(tmp_path):
    # ── 1) ESI 解析：有 2595 取成本；没有该属性 = 真实 0；请求失败 = None ──
    client = _FakeClient(
        {
            43884: _attrs(**{"2594": 0, "2593": 0, "2595": -12}),
            37154: _attrs(**{"2594": -2, "2593": 0}),
            99999: None,
        }
    )
    cost_rig = asyncio.run(getrigdata.fetch_rig_bonuses(client, 43884))
    mat_rig = asyncio.run(getrigdata.fetch_rig_bonuses(client, 37154))
    failed = asyncio.run(getrigdata.fetch_rig_bonuses(client, 99999))
    assert cost_rig == {
        "type_id": 43884,
        "mat_bonus": 0.0,
        "time_bonus": 0.0,
        "cost_bonus": -12.0,
        "sec_high_mult": 1.0,
        "sec_low_mult": 1.9,
        "sec_null_mult": 2.1,
    }
    assert mat_rig is not None and mat_rig["cost_bonus"] == 0.0  # 无该属性 ≠ 未拉取
    assert failed is None

    # ── 2) 旧缓存库（没 cost_bonus 列）：init_db 补列；补列后旧行为零漂移 ──
    db_path = tmp_path / "reference.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE structure_rigs (
            type_id INTEGER PRIMARY KEY,
            mat_bonus REAL DEFAULT 0.0,
            time_bonus REAL DEFAULT 0.0,
            fetch_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE item (type_id INTEGER PRIMARY KEY, group_id INTEGER, category_id INTEGER);
        CREATE TABLE hangars (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            facility_type TEXT DEFAULT NULL,
            facility_tax REAL DEFAULT NULL,
            rigs TEXT DEFAULT NULL
        );
        INSERT INTO structure_rigs (type_id, mat_bonus, time_bonus) VALUES (43920, -2.0, -20.0);
        INSERT INTO hangars (id, name, facility_type, facility_tax, rigs)
        VALUES (1, '制造仓', 'raitaru', 0.5, '[43920]');
        """
    )
    conn.commit()
    getrigdata.init_db(str(db_path))
    cols = {r[1] for r in conn.execute("PRAGMA table_info(structure_rigs)")}
    assert "cost_bonus" in cols
    assert (
        conn.execute("SELECT cost_bonus FROM structure_rigs WHERE type_id=43920").fetchone()[0] is None
    )  # NULL=待重拉

    fake_db = _RigFakeDb(conn)
    assert hic.resolve_rig_multipliers([43920], _db=fake_db) == (0.98, 0.8)  # 原有 mat/time 不变
    assert hic.resolve_rig_cost_multiplier([43920], _db=fake_db) == 1.0  # 缺失列 → 成本零漂移

    # ── 3) 补列拉取后：成本 -12% → 0.88，且只对匹配类别的改件生效 ──
    conn.execute("UPDATE structure_rigs SET cost_bonus = -12.0 WHERE type_id = 43920")
    conn.execute(
        "INSERT INTO item (type_id, group_id, category_id) VALUES (43920, 1816, 66)"  # 组 1816 equipment
    )
    conn.commit()
    assert hic.resolve_rig_cost_multiplier([43920], activity="manufacturing", _db=fake_db) == 0.88
    # 科研活动不该吃到 manufacturing 类别改件的加成（类别不匹配）
    assert hic.resolve_rig_cost_multiplier([43920], activity="invention", _db=fake_db) == 1.0

    # ── 3b) 生产入口按蓝图产物类别细分改件（01-13 剩余缺口）──
    conn.executescript(
        """
        INSERT INTO item (type_id, group_id, category_id) VALUES (587, 25, 6);      -- 裂谷级（舰船）
        INSERT INTO item (type_id, group_id, category_id) VALUES (22542, 546, 7);   -- 采矿激光器提升器（装备）
        """
    )
    conn.commit()
    # 舰船产品：equipment 类改件不适用 → 只有结构本体基数
    ship_cfg = hic.resolve_hangar_industry_config(1, activity="manufacturing", product_type_id=587, _db=fake_db)
    assert ship_cfg["structure_mat_saving"] == 0.99
    # 装备产品：equipment 类改件适用 → 0.99 × 0.98
    module_cfg = hic.resolve_hangar_industry_config(1, activity="manufacturing", product_type_id=22542, _db=fake_db)
    assert module_cfg["structure_mat_saving"] == pytest.approx(0.99 * 0.98, abs=1e-6)
    # 不给产物（旧调用方）：退回旧行为（不按类别筛，改件全算）
    legacy_cfg = hic.resolve_hangar_industry_config(1, activity="manufacturing", _db=fake_db)
    assert legacy_cfg["structure_mat_saving"] == pytest.approx(0.99 * 0.98, abs=1e-6)

    # ── 4) XL 实验室优化改件（组 1870 laboratory）：发明/拷贝/ME/TE 都该吃到时间+成本 ──
    conn.execute(
        "INSERT INTO structure_rigs (type_id, mat_bonus, time_bonus, cost_bonus) VALUES (37182, 0.0, -20.0, -10.0)"
    )
    conn.execute("INSERT INTO item (type_id, group_id) VALUES (37182, 1870)")
    conn.commit()
    assert hic.resolve_rig_cost_multiplier([37182], activity="invention", _db=fake_db) == 0.9
    assert hic.resolve_rig_multipliers([37182], activity="copying", _db=fake_db) == (1.0, 0.8)
    assert hic.resolve_rig_cost_multiplier([37182], activity="manufacturing", _db=fake_db) == 1.0


@pytest.mark.parametrize(
    ("category_id", "group_id", "expected", "broad_rigs"),
    [
        (6, 25, "basic_small_ship", ("ship",)),  # Frigate
        (6, 324, "advanced_small_ship", ("ship",)),  # Assault Frigate
        (6, 485, "capital_ship", ("ship",)),  # Dreadnought
        (6, 963, "advanced_medium_ship", ("ship",)),  # Strategic Cruiser
        (6, 1972, None, ()),  # Flag Cruiser：tech 口径不确定 → 不猜
        (7, 587, "equipment", ("equipment_consumable",)),
        (8, 648, "ammunition", ("equipment_consumable",)),
        (18, 100, "drone_fighter", ()),
        (17, 873, "basic_capital_component", ("structure_component",)),
        (17, 913, "advanced_component", ("structure_component",)),
        (17, 334, None, ()),  # T1 Construction Components：rig 描述未提及
        (65, 1657, "structure", ("structure_component",)),
        (32, 954, "advanced_medium_ship", ("ship",)),  # Subsystem
        (4, 1136, "structure", ("structure_component",)),  # Fuel Block
        (4, 18, None, ()),  # Mineral（非 rig 覆盖的材料产物）
    ],
)
def test_rig_category_for_product(category_id, group_id, expected, broad_rigs):
    got = rig_category_for_product(category_id=category_id, group_id=group_id)
    assert got == expected
    if expected:
        assert rig_category_applies(expected, expected) is True
        for rig in broad_rigs:
            assert rig_category_applies(rig, expected) is True, f"{rig} 应覆盖 {expected}"
        # 非宽口径/非同类 rig 不得误匹配
        assert rig_category_applies("equipment", expected) is (expected == "equipment")
    else:
        assert rig_category_applies("equipment", None) is False


# ── Merged from test_adversarial_audit_fixes.py (rig security multipliers) ──


def test_f4_rig_security_multipliers():
    from services.industry.hangar_industry_config import rig_security_multiplier

    assert rig_security_multiplier(0.9) == pytest.approx(1.0)
    assert rig_security_multiplier(0.45) == pytest.approx(1.0)
    assert rig_security_multiplier(0.3) == pytest.approx(1.9)
    assert rig_security_multiplier(0.0) == pytest.approx(2.1)
    assert rig_security_multiplier(-0.5) == pytest.approx(2.1)
