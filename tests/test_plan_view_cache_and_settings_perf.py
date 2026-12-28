"""计划视图事件驱动缓存与 user_settings 只读缓存热路径回归测试。"""

from __future__ import annotations

import json
from pathlib import Path

from services.industry import plan_view_cache
from services.infra import user_settings
from services.infra.event_bus import EVENT_PLANS_CHANGED, EVENT_PRICES_UPDATED, get_event_bus


def test_plan_view_cache_hit_and_event_invalidation(monkeypatch) -> None:
    """命中缓存不重复计算，发布相关事件或 expired_count > 0 后自动失效。"""
    monkeypatch.setattr(plan_view_cache, "_user_db_sig", lambda: "fixed-sig")
    plan_view_cache.invalidate_plan_view_cache()
    calls = 0

    def compute() -> dict[str, object]:
        nonlocal calls
        calls += 1
        return {"items": [{"id": calls}], "total": calls}

    first = plan_view_cache.get_or_compute_plans("全部", "", compute)
    first["items"].append({"id": 999})  # 验证返回深拷贝不污染缓存
    second = plan_view_cache.get_or_compute_plans("全部", "", compute)
    assert calls == 1
    assert second == {"items": [{"id": 1}], "total": 1}

    get_event_bus().publish(EVENT_PLANS_CHANGED, {"action": "test"})
    third = plan_view_cache.get_or_compute_plans("全部", "", compute)
    assert calls == 2
    assert third["total"] == 2

    get_event_bus().publish(EVENT_PRICES_UPDATED, {})
    fourth = plan_view_cache.get_or_compute_plans("全部", "", compute)
    assert calls == 3
    assert fourth["total"] == 3

    fifth = plan_view_cache.get_or_compute_plans("全部", "", compute, expired_count=1)
    assert calls == 4
    assert fifth["total"] == 4


def test_gantt_cache_hit_and_invalidation(monkeypatch) -> None:
    """甘特图缓存命中并随事件失效。"""
    monkeypatch.setattr(plan_view_cache, "_user_db_sig", lambda: "fixed-sig")
    plan_view_cache.invalidate_plan_view_cache()
    calls = 0

    def compute() -> dict[str, object]:
        nonlocal calls
        calls += 1
        return {"rows": [], "version": calls}

    assert plan_view_cache.get_or_compute_gantt(compute)["version"] == 1
    assert plan_view_cache.get_or_compute_gantt(compute)["version"] == 1
    assert calls == 1

    get_event_bus().publish(EVENT_PLANS_CHANGED, {})
    assert plan_view_cache.get_or_compute_gantt(compute)["version"] == 2
    assert calls == 2


def test_user_settings_readonly_cache_reflects_updates_and_isolates_mutations(tmp_path: Path, monkeypatch) -> None:
    """修改临时 settings.json 后立即感知新语言，且 load_settings 返回值修改不污染缓存。"""
    cfg = tmp_path / "settings.json"
    cfg.write_text(
        json.dumps({"settings_version": user_settings.SETTINGS_SCHEMA_VERSION, "language": "zh-CN"}), encoding="utf-8"
    )
    monkeypatch.setattr(user_settings, "SETTINGS_PATH", str(cfg))
    user_settings._invalidate_settings_cache()

    assert user_settings.get_language_setting() == "zh-CN"
    snap = user_settings.load_settings()
    snap["language"] = "en-US"
    assert user_settings.get_language_setting() == "zh-CN"

    cfg.write_text(
        json.dumps({"settings_version": user_settings.SETTINGS_SCHEMA_VERSION, "language": "en-US", "extra": "longer"}),
        encoding="utf-8",
    )
    assert user_settings.get_language_setting() == "en-US"
    assert user_settings.get_language() == "en-US"


def test_startup_warmup_skipped_in_pytest_and_when_disabled(monkeypatch) -> None:
    """测试环境或显式设置 EVE_DISABLE_WARMUP=1 时不启动后台预热线程。"""
    from services.infra import startup_warmup

    assert startup_warmup.start_background_warmup() is None

    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("EVE_DISABLE_WARMUP", "1")
    assert startup_warmup.start_background_warmup() is None
