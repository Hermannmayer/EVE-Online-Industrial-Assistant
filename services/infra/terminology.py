"""
统一术语服务 — 加载 terminology.yaml 提供游戏术语查询。

职责:
  1. 蓝图活动名 (activity) 中文化
  2. 物品名/分组名覆盖 (SDE 翻译不对时手动修正)
  3. UI 标签统一
  4. 技能/属性别名

用法:
  from services.infra.terminology import term

  term.activity("manufacturing")        # → "制造"
  term.translate("材料", "ui_labels")    # → "材料" (自身)
  term.resolve_name(34)                  # → "三钛合金" (若在 item_overrides 中)
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import cast

from core.logger import log
from core.paths import data_dir as _data_dir_fn

_TERM_FILE = Path(_data_dir_fn()) / "terminology.json"


class Terminology:
    """单例术语表，线程安全（只读加载后不变）。"""

    def __init__(self) -> None:
        self._data: dict = {}
        self._loaded = False

    def _ensure(self) -> None:
        if self._loaded:
            return
        if _TERM_FILE.exists():
            with open(_TERM_FILE, encoding="utf-8") as f:
                self._data = json.load(f)
        else:
            self._data = {}
        self._loaded = True

    # ── 蓝图活动名 ──

    def activity(self, key: str) -> str:
        """蓝图活动名英译中，未知 key 返回原文。"""
        self._ensure()
        return cast(str, self._data.get("activities", {}).get(key, key))

    # ── 物品名覆盖 ──

    def item_override(self, type_id: int) -> str | None:
        self._ensure()
        overrides = self._data.get("item_overrides") or {}
        return overrides.get(str(type_id))

    # ── 分组名覆盖 ──

    def group_override(self, group_id: int) -> str | None:
        self._ensure()
        overrides = self._data.get("group_overrides") or {}
        return overrides.get(str(group_id))

    # ── UI 标签 ──

    def label(self, key: str) -> str:
        """UI 标签翻译。"""
        self._ensure()
        return cast(str, self._data.get("ui_labels", {}).get(key, key))

    # ── 市场分类 ──

    def market_category(self, key: str) -> str:
        self._ensure()
        return cast(str, self._data.get("market_categories", {}).get(key, key))

    # ── 技能别名 ──

    def skill_alias(self, en_name: str) -> str | None:
        self._ensure()
        return cast(str | None, self._data.get("skill_aliases", {}).get(en_name))

    # ── 技能名（正式注册表） ──

    def science_skills(self, conn=None) -> list[dict]:
        """科研技能全集（reference.db item.group_id=270）。

        这是「科研技能」列表的**唯一真源**——硬编码的名字会随游戏改版漂移
        （历史上 43 个 UI 技能名里有 17 个是 2014 改名前的老名，读出来全是 0 级）。
        conn 为空 / 查询失败 → 返回空列表（调用方回退静态表）。
        """
        if conn is None:
            try:
                from core.container import get_container

                with get_container().db.connect("ref") as conn:
                    return self._query_science_skills(conn)
            except Exception:
                log.debug("读取科研技能全集失败（无连接）", exc_info=True)
                return []
        return self._query_science_skills(conn)

    @staticmethod
    def _query_science_skills(conn) -> list[dict]:
        try:
            rows = conn.execute(
                "SELECT type_id, zh_name, en_name FROM item WHERE group_id = 270 ORDER BY type_id"
            ).fetchall()
        except Exception:
            log.debug("查询 group_id=270 技能失败", exc_info=True)
            return []
        return [{"type_id": int(r[0]), "zh_name": r[1] or "", "en_name": r[2] or ""} for r in rows if r[1] or r[2]]

    def skill_name(self, en_name: str) -> str | None:
        """获取技能官方中文名。

        优先查 skill_names 注册表，fallback 到 skill_aliases，再 fallback 到原文。
        """
        self._ensure()
        names = self._data.get("skill_names", {})
        if en_name in names:
            return cast(str, names[en_name])
        # fallback: skill_aliases 兼容旧引用
        aliases = self._data.get("skill_aliases", {})
        return cast(str | None, aliases.get(en_name))

    # ── 星系中文名（常用星系对照表） ──

    def system_name(self, en_name: str) -> str | None:
        """星系中文名（按英文名查表）。未知返回 None，显示层回退英文名。

        对照表仅内置常用星系（见 terminology.json system_names），其余回退英文。
        """
        self._ensure()
        return cast(str | None, self._data.get("system_names", {}).get(en_name))

    def search_system_names(self, keyword: str) -> list[str]:
        """按中文名关键词反查星系英文名（用于星系搜索对话框中文输入）。"""
        self._ensure()
        return [en for en, zh in self._data.get("system_names", {}).items() if keyword in zh]

    # ── 结构改件类别标签 ──

    def rig_category(self, key: str) -> str | None:
        """结构改件制造类别标签（me_research→材料效率研究 等）。未知返回 None。"""
        self._ensure()
        return cast(str | None, self._data.get("rig_categories", {}).get(key))

    # ── 重载 ──

    def reload(self) -> None:
        self._loaded = False


# 模块级单例
term = Terminology()
