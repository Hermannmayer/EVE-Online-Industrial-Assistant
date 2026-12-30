"""人物产线容量、角色配置校验、ESI 技能合并与物流跳数/并发建图测试。"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

import services.esi.char_capacity as cc
import services.market.logistics as logistics
from core.char_settings_common import (
    apply_skill_queue_finished,
    merge_esi_skill_levels,
    union_skill_levels,
)
from core.constants import TRADE_HUB_SYSTEM_IDS
from core.paths import reference_db_path
from services.esi.char_config_validator import (
    DEFAULT_CHAR_CONFIG,
    load_char_config,
    migrate_char_config,
    validate_char_config,
)
from services.market.logistics import (
    TRADE_HUB_DISTANCES,
    compute_jumps,
    get_distance_jumps,
    list_trade_hub_distances,
)


def _has_real_reference_db() -> bool:
    db_file = Path(reference_db_path())
    if not db_file.is_file():
        return False
    import sqlite3

    try:
        with sqlite3.connect(f"file:{db_file}?mode=ro", uri=True) as conn:
            row = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='solar_system'").fetchone()
            if not row:
                return False
            return conn.execute("SELECT 1 FROM solar_system LIMIT 1").fetchone() is not None
    except sqlite3.Error:
        return False


_HAS_REFERENCE_DB = _has_real_reference_db()
_SKIP_NO_REF_DB = pytest.mark.skipif(
    not _HAS_REFERENCE_DB,
    reason="需要真实 database/reference.db（星门图）；CI 上不生成这些库",
)

_NOW = "2026-09-20T00:00:00Z"
_PANEL = ["工业理论", "批量生产学", "冶金学"]

_JITA = TRADE_HUB_SYSTEM_IDS["Jita"]

HUB_JUMPS = [
    ("Jita", "Amarr", 11, 45),
    ("Jita", "Dodixie", 12, 15),
    ("Jita", "Rens", 15, 25),
    ("Jita", "Hek", 9, 19),
    ("Amarr", "Dodixie", 14, 34),
    ("Amarr", "Rens", 11, 20),
    ("Amarr", "Hek", 15, 26),
    ("Dodixie", "Rens", 10, 14),
    ("Dodixie", "Hek", 8, 8),
    ("Rens", "Hek", 6, 6),
]

UNKNOWN_PAIRS = [
    ("Jita", "Unknown"),
    ("Unknown", "Amarr"),
    ("Unknown", "Unknown"),
    ("Foo", "Bar"),
]

_GRAPH_ROWS = [(1, 2), (2, 3), (3, 4)]
_SECURITY_ROWS = [(1, 0.9), (2, 0.9), (3, 0.9), (4, 0.9)]
_EXPECTED_CONCURRENT = {
    (1, 4, "shortest"): 3,
    (1, 4, "highsec"): 3,
    (4, 1, "highsec"): 3,
    (1, 3, "shortest"): 2,
    (2, 4, "shortest"): 2,
    (9, 1, "shortest"): None,
}


# ── 辅助函数与替身 ──


def _patch_container(db_manager, monkeypatch):
    monkeypatch.setattr(cc, "get_container", lambda: SimpleNamespace(db=db_manager))


def _init_plans(db_manager):
    with db_manager.connect("user") as conn:
        conn.execute(
            "CREATE TABLE production_plans (id INTEGER PRIMARY KEY, parallels INTEGER DEFAULT 1, "
            "char_name TEXT, status TEXT)"
        )
        for pid, par, char, status in [
            (1, 3, "人物A", "in_progress"),
            (2, 2, "人物A", "running"),
            (3, 1, "人物A", "pending"),
            (4, 5, "人物B", "in_progress"),
            (5, 4, None, "in_progress"),
            (6, 2, None, "completed"),
        ]:
            conn.execute(
                "INSERT INTO production_plans (id, parallels, char_name, status) VALUES (?,?,?,?)",
                (pid, par, char, status),
            )


def _make_valid_config() -> dict:
    return {
        "current": "main",
        "characters": {
            "main": {
                "skills": {"工业理论": 5, "会计学": 5},
                "market": {"jita": {"faction_standing": 6.7, "corp_standing": 5.0}},
                "implants": [None, None, None],
            }
        },
    }


def _pair(hub_a: str, hub_b: str) -> tuple[int, int]:
    return TRADE_HUB_SYSTEM_IDS[hub_a], TRADE_HUB_SYSTEM_IDS[hub_b]


class _FakeConn:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql: str):
        if "FROM solar_system" in sql:
            return list(_SECURITY_ROWS)
        return list(_GRAPH_ROWS)


class _FakeDb:
    def __init__(self) -> None:
        self.connects = 0

    def connect(self, *aliases: str):
        self.connects += 1
        return _FakeConn()


class _BlockingSecurity(dict):
    def __init__(self) -> None:
        super().__init__()
        self.clearing = threading.Event()
        self.release = threading.Event()

    def clear(self) -> None:
        super().clear()
        self.clearing.set()
        self.release.wait(2.0)


def _reset_logistics(monkeypatch: pytest.MonkeyPatch, db: _FakeDb) -> None:
    from services.market import logistics_routing as lr

    monkeypatch.setattr(lr, "_default_db", lambda: db)
    monkeypatch.setattr(lr, "_GATE_GRAPH", None)
    monkeypatch.setattr(lr, "_GATE_SECURITY", {})
    monkeypatch.setattr(lr, "_JUMP_CACHE", {})


# ════════════════════════════════════════════════════════════════
#  1. 人物产线容量（services/char_capacity.py）
# ════════════════════════════════════════════════════════════════


class TestMaxProductionLines:
    def test_no_character(self):
        assert cc.max_production_lines(None) == 1

    def test_skill_level(self, monkeypatch):
        monkeypatch.setattr(cc, "resolve_char_config", lambda char_name=None: {"skills": {"高级量产技术": 4}})
        assert cc.max_production_lines("人物A") == 5

    def test_no_skill_in_config(self, monkeypatch):
        monkeypatch.setattr(cc, "resolve_char_config", lambda char_name=None: {"skills": {"工业理论": 5}})
        assert cc.max_production_lines("人物A") == 1

    def test_empty_character_name(self, monkeypatch):
        monkeypatch.setattr(cc, "resolve_char_config", lambda char_name=None: {"skills": {"高级量产技术": 3}})
        assert cc.max_production_lines("") == 1


class TestActiveProductionLines:
    def test_sums_parallels_and_filters(self, db_manager, monkeypatch):
        _patch_container(db_manager, monkeypatch)
        _init_plans(db_manager)
        assert cc.active_production_lines("人物A") == 5
        assert cc.active_production_lines("人物B") == 5
        assert cc.active_production_lines("不存在") == 0

    def test_none_char_unassigned(self, db_manager, monkeypatch):
        _patch_container(db_manager, monkeypatch)
        _init_plans(db_manager)
        assert cc.active_production_lines(None) == 4

    def test_active_lines_per_character(self, db_manager, monkeypatch):
        _patch_container(db_manager, monkeypatch)
        _init_plans(db_manager)
        usage = cc.active_lines_per_character()
        assert usage["人物A"] == 5
        assert usage["人物B"] == 5
        assert usage[""] == 4

    def test_character_line_usage(self, db_manager, monkeypatch):
        _patch_container(db_manager, monkeypatch)
        _init_plans(db_manager)
        monkeypatch.setattr(cc, "resolve_char_config", lambda char_name=None: {"skills": {"高级量产技术": 3}})
        assert cc.character_line_usage("人物A") == (5, 4)


class TestMaxLinesForCategory:
    @pytest.mark.parametrize(
        ("line", "skills", "expected"),
        [
            (cc.CAPACITY_LINE_MANUFACTURING, {"高级量产技术": 5, "批量生产学": 5}, 11),
            (cc.CAPACITY_LINE_RESEARCH, {"实验室运作理论": 5, "高级实验室运作理论": 5}, 11),
            (cc.CAPACITY_LINE_REACTION, {"大规模反应理论": 5, "高级大规模反应理论": 5}, 11),
            (cc.CAPACITY_LINE_RESEARCH, {"实验室运作理论": 5, "高级实验室运作理论": 4}, 10),
            (cc.CAPACITY_LINE_RESEARCH, {"科学网络学": 5}, 1),
            (cc.CAPACITY_LINE_MANUFACTURING, {"高级量产技术": 3, "批量生产学": 2}, 6),
            (cc.CAPACITY_LINE_MANUFACTURING, {}, 1),
            (cc.CAPACITY_LINE_MANUFACTURING, {"高级量产技术": 5}, 6),
        ],
    )
    def test_skill_levels(self, line, skills, expected):
        assert cc.max_lines_for_category("X", line, skills=skills) == expected

    def test_resolves_config_when_no_skills(self, monkeypatch):
        monkeypatch.setattr(
            cc,
            "resolve_char_config",
            lambda char_name=None: {"skills": {"实验室运作理论": 5, "高级实验室运作理论": 5}},
        )
        assert cc.max_lines_for_category("X", cc.CAPACITY_LINE_RESEARCH) == 11

    def test_empty_char_defaults(self, monkeypatch):
        monkeypatch.setattr(cc, "resolve_char_config", lambda char_name=None: {"skills": {}})
        assert cc.max_lines_for_category("", cc.CAPACITY_LINE_MANUFACTURING) == 1


class TestCapacityLineForCategory:
    def test_mapping_and_default(self):
        assert cc.capacity_line_for_category("manufacturing") == cc.CAPACITY_LINE_MANUFACTURING
        assert cc.capacity_line_for_category("copying") == cc.CAPACITY_LINE_RESEARCH
        assert cc.capacity_line_for_category("invention") == cc.CAPACITY_LINE_RESEARCH
        assert cc.capacity_line_for_category("reaction") == cc.CAPACITY_LINE_REACTION
        assert cc.capacity_line_for_category("unknown") == cc.CAPACITY_LINE_MANUFACTURING


class TestActiveLinesByCategory:
    def test_aggregates_by_char_and_line(self):
        plans = [
            {"char_name": "A", "category": "manufacturing", "parallels": 3, "status": "in_progress"},
            {"char_name": "A", "category": "reaction", "parallels": 2, "status": "running"},
            {"char_name": "", "category": "copying", "parallels": 4, "status": "in_progress"},
            {"char_name": "A", "category": "manufacturing", "parallels": 9, "status": "pending"},
            {"char_name": "A", "category": "manufacturing", "parallels": 1, "status": "completed"},
        ]
        usage = cc.active_lines_by_category(plans)
        assert usage["A"] == {"manufacturing": 3, "reaction": 2}
        assert usage[""] == {"research": 4}

    def test_empty_plans(self):
        assert cc.active_lines_by_category([]) == {}

    def test_pending_excluded(self):
        plans = [{"char_name": "A", "category": "manufacturing", "parallels": 5, "status": "pending"}]
        assert cc.active_lines_by_category(plans) == {}

    def test_null_char_grouped_as_empty(self):
        plans = [{"char_name": None, "category": "reaction", "parallels": 2, "status": "in_progress"}]
        assert cc.active_lines_by_category(plans) == {"": {"reaction": 2}}


class TestLineLabel:
    def test_unknown_falls_back(self):
        assert cc.line_label("bogus") == "bogus"


# ════════════════════════════════════════════════════════════════
#  2. 角色配置校验器（services/char_config_validator.py）
# ════════════════════════════════════════════════════════════════


@pytest.mark.fast
class TestCharConfigValidator:
    def test_valid_config(self):
        result = validate_char_config(_make_valid_config())
        assert result["valid"] is True
        assert result["errors"] == []

    def test_missing_skills_warning(self):
        config = _make_valid_config()
        del config["characters"]["main"]["skills"]
        result = validate_char_config(config)
        assert result["valid"] is True
        warnings = [w for w in result["warnings"] if "缺少字段" in w and "skills" in w]
        assert len(warnings) == 1

    def test_invalid_skill_level_warning(self):
        config = _make_valid_config()
        config["characters"]["main"]["skills"]["会计学"] = 99
        result = validate_char_config(config)
        assert result["valid"] is True
        warnings = [w for w in result["warnings"] if "等级无效" in w]
        assert len(warnings) == 1
        assert "99" in warnings[0]

    def test_missing_top_level_current_error(self):
        config = _make_valid_config()
        del config["current"]
        result = validate_char_config(config)
        assert result["valid"] is False
        errors = [e for e in result["errors"] if "current" in e]
        assert len(errors) >= 1

    def test_wrong_top_level_type_error(self):
        config = _make_valid_config()
        config["characters"] = "not_a_dict"
        result = validate_char_config(config)
        assert result["valid"] is False
        errors = [e for e in result["errors"] if "characters" in e and "类型错误" in e]
        assert len(errors) >= 1

    def test_invalid_standing_range_warning(self):
        config = _make_valid_config()
        config["characters"]["main"]["market"]["jita"]["faction_standing"] = 99.9
        result = validate_char_config(config)
        assert result["valid"] is True
        warnings = [w for w in result["warnings"] if "值超出范围" in w]
        assert len(warnings) == 1
        assert "99.9" in warnings[0]

    def test_current_char_not_found_warning(self):
        config = _make_valid_config()
        config["current"] = "nonexistent"
        result = validate_char_config(config)
        assert result["valid"] is True
        warnings = [w for w in result["warnings"] if "不存在" in w and "nonexistent" in w]
        assert len(warnings) == 1

    def test_implants_too_many_warning(self):
        config = _make_valid_config()
        config["characters"]["main"]["implants"] = [1, 2, 3, 4]
        result = validate_char_config(config)
        assert result["valid"] is True
        warnings = [w for w in result["warnings"] if "增效体数量超过" in w]
        assert len(warnings) == 1

    def test_standing_type_error(self):
        config = _make_valid_config()
        config["characters"]["main"]["market"]["jita"]["faction_standing"] = "not_a_number"
        result = validate_char_config(config)
        assert result["valid"] is False
        errors = [e for e in result["errors"] if "类型错误" in e]
        assert len(errors) >= 1

    def test_validate_non_dict_input(self):
        result = validate_char_config("not a dict")
        assert result["valid"] is False
        assert len(result["errors"]) > 0

    def test_migrate_adds_missing_fields(self):
        result = migrate_char_config({"current": "main", "characters": {"alt": {"skills": {}}}})
        assert "implants" in result["characters"]["alt"]
        assert result["characters"]["alt"]["implants"] == [None, None, None]
        assert "market" in result["characters"]["alt"]
        assert "jita" in result["characters"]["alt"]["market"]
        assert result["characters"]["alt"]["market"]["jita"]["faction_standing"] == 6.7

    def test_migrate_preserves_existing_values(self):
        config = {
            "current": "miner",
            "characters": {
                "miner": {
                    "skills": {"采矿技术": 4},
                    "implants": [None],
                    "market": {"jita": {"faction_standing": 5.0, "corp_standing": 3.0}},
                }
            },
        }
        result = migrate_char_config(config)
        assert result["current"] == "miner"
        assert result["characters"]["miner"]["skills"]["采矿技术"] == 4

    def test_migrate_truncates_implants(self):
        config = {
            "current": "main",
            "characters": {
                "main": {
                    "skills": {},
                    "implants": [1, 2, 3, 4],
                }
            },
        }
        result = migrate_char_config(config)
        assert len(result["characters"]["main"]["implants"]) == 3

    def test_migrate_non_dict_returns_default(self):
        result = migrate_char_config("not a dict")
        assert result["current"] == DEFAULT_CHAR_CONFIG["current"]
        assert "main" in result["characters"]

    def test_load_config_file_not_found(self):
        result = load_char_config("/nonexistent/path/config.json")
        assert result["current"] == DEFAULT_CHAR_CONFIG["current"]
        assert "main" in result["characters"]

    def test_load_config_invalid_json(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            f.write("not valid json{")
            tmp_path = f.name
        try:
            result = load_char_config(tmp_path)
            assert result["current"] == DEFAULT_CHAR_CONFIG["current"]
            assert "main" in result["characters"]
        finally:
            os.unlink(tmp_path)

    def test_load_config_migrates_on_load(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump({"current": "main", "characters": {"pilot": {"skills": {}}}}, f)
            tmp_path = f.name
        try:
            result = load_char_config(tmp_path)
            assert "implants" in result["characters"]["pilot"]
            assert "market" in result["characters"]["pilot"]
        finally:
            os.unlink(tmp_path)


# ════════════════════════════════════════════════════════════════
#  3. ESI 技能合并策略（core/char_settings_common.py）
# ════════════════════════════════════════════════════════════════


@pytest.mark.fast
class TestCharSettingsEsiMerge:
    @pytest.mark.parametrize(
        ("levels", "queue", "expected"),
        [
            ({3387: 3}, [{"skill_id": 3387, "finished_level": 5, "finish_date": "2999-01-01T00:00:00Z"}], {3387: 3}),
            ({3387: 3}, [{"skill_id": 3387, "finished_level": 5, "finish_date": "2026-09-19T00:00:00Z"}], {3387: 5}),
            ({3387: 3}, [{"skill_id": 3387, "finished_level": 4, "finish_date": _NOW}], {3387: 4}),
            ({}, [{"skill_id": 3443, "finished_level": 2, "finish_date": "2026-09-19T00:00:00Z"}], {3443: 2}),
            ({3387: 5}, [{"skill_id": 3387, "finished_level": 1, "finish_date": "2026-09-19T00:00:00Z"}], {3387: 5}),
            (
                {3387: 3},
                [
                    {"skill_id": 3387, "finished_level": 5},
                    {"finished_level": 5, "finish_date": "2020-01-01T00:00:00Z"},
                    {},
                ],
                {3387: 3},
            ),
            ({}, [], {}),
        ],
    )
    def test_apply_skill_queue_finished(self, levels, queue, expected):
        original = dict(levels)
        assert apply_skill_queue_finished(levels, queue, _NOW) == expected
        assert levels == original, "不得就地修改入参（调用方会复用同一个 levels）"

    @pytest.mark.parametrize(
        ("existing", "esi", "expected"),
        [
            ({}, {"冶金学": 4}, {"工业理论": 0, "批量生产学": 0, "冶金学": 4}),
            ({"批量生产学": 3}, {"批量生产学": 5}, {"工业理论": 0, "批量生产学": 5, "冶金学": 0}),
            ({"自建技能": 2}, {}, {"工业理论": 0, "批量生产学": 0, "冶金学": 0, "自建技能": 2}),
            ({}, {"贸易学": 5, "某冷门技能": 3}, {"工业理论": 0, "批量生产学": 0, "冶金学": 0}),
        ],
    )
    def test_merge_covers_whole_panel_and_keeps_custom_names(self, existing, esi, expected):
        original = dict(existing)
        assert merge_esi_skill_levels(existing, esi, _PANEL) == expected
        assert existing == original, "不得就地修改入参"

    @pytest.mark.parametrize(
        ("characters", "esi", "expected"),
        [
            (
                {"甲": {"skills": {"自建技能": 5}}},
                {"批量生产学": 3},
                {"工业理论": 0, "批量生产学": 3, "冶金学": 0, "自建技能": 0},
            ),
            ({}, {"工业理论": 5}, {"工业理论": 5, "批量生产学": 0, "冶金学": 0}),
            ({"甲": {}}, {}, {"工业理论": 0, "批量生产学": 0, "冶金学": 0}),
        ],
    )
    def test_union_skill_levels_fills_panel(self, characters, esi, expected):
        assert union_skill_levels(characters, esi, _PANEL) == expected


# ════════════════════════════════════════════════════════════════
#  4. 物流距离计算（services/logistics.py）
# ════════════════════════════════════════════════════════════════


@pytest.mark.fast
@_SKIP_NO_REF_DB
class TestComputeJumps:
    @pytest.mark.parametrize("hub_a, hub_b, shortest, highsec", HUB_JUMPS)
    def test_hub_pairs_match_game(self, hub_a, hub_b, shortest, highsec):
        src, dst = _pair(hub_a, hub_b)
        assert compute_jumps(src, dst, "shortest") == shortest
        assert compute_jumps(src, dst, "highsec") == highsec

    @pytest.mark.parametrize("hub_a, hub_b, shortest, highsec", HUB_JUMPS)
    def test_symmetric(self, hub_a, hub_b, shortest, highsec):
        src, dst = _pair(hub_a, hub_b)
        assert compute_jumps(dst, src, "shortest") == shortest
        assert compute_jumps(dst, src, "highsec") == highsec

    def test_same_system_is_zero(self):
        assert compute_jumps(_JITA, _JITA) == 0

    @pytest.mark.parametrize("missing", [0, None, 999999999])
    def test_missing_system_returns_none(self, missing):
        assert compute_jumps(_JITA, missing) is None  # type: ignore[arg-type]
        assert compute_jumps(missing, _JITA) is None  # type: ignore[arg-type]

    def test_unreachable_returns_none(self):
        assert compute_jumps(_JITA, 31000001, "shortest") is None

    def test_highsec_never_shorter_than_shortest(self):
        for _hub_a, _hub_b, shortest, highsec in HUB_JUMPS:
            assert highsec >= shortest

    def test_custom_mode_respects_floor(self):
        src, dst = _pair("Jita", "Amarr")
        assert compute_jumps(src, dst, "custom", 0.45) == compute_jumps(src, dst, "highsec")
        assert compute_jumps(src, dst, "custom", 0.0) == compute_jumps(src, dst, "shortest")


@pytest.mark.fast
@_SKIP_NO_REF_DB
class TestGetDistanceJumps:
    @pytest.mark.parametrize("hub_a, hub_b, _shortest, highsec", HUB_JUMPS)
    def test_known_distances(self, hub_a, hub_b, _shortest, highsec):
        assert get_distance_jumps(hub_a, hub_b) == highsec

    @pytest.mark.parametrize("hub_a, hub_b", [("Jita", "Amarr"), ("Dodixie", "Rens"), ("Hek", "Jita")])
    def test_symmetry(self, hub_a, hub_b):
        assert get_distance_jumps(hub_a, hub_b) == get_distance_jumps(hub_b, hub_a)

    def test_same_hub_is_zero(self):
        assert get_distance_jumps("Jita", "Jita") == 0

    @pytest.mark.parametrize("hub_a, hub_b", UNKNOWN_PAIRS)
    def test_unknown_pair_returns_none(self, hub_a, hub_b):
        assert get_distance_jumps(hub_a, hub_b) is None


@pytest.mark.fast
@_SKIP_NO_REF_DB
class TestFallbackTable:
    def test_all_pairs_symmetric(self):
        for (a, b), d in list(TRADE_HUB_DISTANCES.items()):
            assert TRADE_HUB_DISTANCES.get((b, a)) == d

    def test_covers_every_hub_pair(self):
        hubs = list(TRADE_HUB_SYSTEM_IDS)
        for a in hubs:
            for b in hubs:
                if a != b:
                    assert (a, b) in TRADE_HUB_DISTANCES


@pytest.mark.fast
@_SKIP_NO_REF_DB
class TestListTradeHubDistances:
    def test_returns_unique_pairs(self):
        result = list_trade_hub_distances()
        assert len(result) == 10

    def test_values_match_get_distance_jumps(self):
        for entry in list_trade_hub_distances():
            assert entry["jumps"] == get_distance_jumps(entry["from"], entry["to"])
            assert entry["jumps"] > 0


# ════════════════════════════════════════════════════════════════
#  5. 星门图并发首建回归（services/logistics.py）
# ════════════════════════════════════════════════════════════════


@pytest.mark.fast
def test_concurrent_first_build_publishes_complete_graph(monkeypatch):
    db = _FakeDb()
    _reset_logistics(monkeypatch, db)
    slow = _BlockingSecurity()
    from services.market import logistics_routing as lr

    monkeypatch.setattr(lr, "_GATE_SECURITY", slow)
    builder_result: dict[str, int | None] = {}

    def build() -> None:
        builder_result["shortest"] = logistics.compute_jumps(1, 4, "shortest")

    builder = threading.Thread(target=build)
    builder.start()
    window_hit = slow.clearing.wait(0.05)
    during_build: int | None = None
    if window_hit:
        during_build = logistics.compute_jumps(1, 4, "highsec")
        slow.release.set()
    builder.join(timeout=10)
    assert not builder.is_alive()
    if window_hit:
        assert during_build == 3, "建图发布窗口内并发读不得看到半成品安全等级表（旧实现返回 None）"
    assert logistics.compute_jumps(1, 4, "highsec") == 3, "窗口期读到的错误不得被 _JUMP_CACHE 固化"

    db = _FakeDb()
    _reset_logistics(monkeypatch, db)
    barrier = threading.Barrier(8)
    results: list[tuple[tuple[int, int, str], int | None]] = []
    errors: list[BaseException] = []
    pairs = list(_EXPECTED_CONCURRENT)

    def call(pair: tuple[int, int, str]) -> None:
        barrier.wait()
        try:
            results.append((pair, logistics.compute_jumps(*pair)))
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=call, args=(pairs[i % len(pairs)],)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    assert not errors, f"并发首建抛异常：{errors!r}"
    assert not any(t.is_alive() for t in threads), "并发首建线程未在 30s 内结束（疑似死锁）"
    assert db.connects >= 1, "星门图缓存没有真正构建"
    assert len(results) == 8
    for pair, got in results:
        assert got == _EXPECTED_CONCURRENT[pair], f"{pair}: 期望 {_EXPECTED_CONCURRENT[pair]}，并发调用得到 {got}"
