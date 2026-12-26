"""
IOC 容器 — 持有所有依赖，由 Main.py 组装
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

from core.cache import TtlLRUCache
from core.logger import log

if TYPE_CHECKING:
    from services.infra.database_manager import DatabaseManager


class AppContainer:
    def __init__(self):
        self._lock = threading.RLock()
        self._db: DatabaseManager | None = None

        self._scoring_service = None
        self._scoring_cache: TtlLRUCache | None = None

        self._pricing_service = None
        self._item_repo = None
        self._market_repo = None
        self._blueprint_repo = None
        self._plan_repo = None
        self._char_config_resolver = None
        self._refining_service = None

    @property
    def event_bus(self):
        from services.infra.event_bus import get_event_bus

        return get_event_bus()

    @property
    def db(self) -> DatabaseManager:
        if self._db is None:
            with self._lock:
                if self._db is None:
                    from services.infra.database_manager import get_db

                    self._db = get_db()
        return self._db

    @property
    def scoring_cache(self) -> TtlLRUCache:
        if self._scoring_cache is None:
            with self._lock:
                if self._scoring_cache is None:
                    self._scoring_cache = TtlLRUCache(max_size=500, ttl_seconds=1800)
        return self._scoring_cache

    @property
    def item_repo(self):
        if self._item_repo is None:
            with self._lock:
                if self._item_repo is None:
                    from services.repositories.item_repository import ItemRepository

                    self._item_repo = ItemRepository(self.db)
        return self._item_repo

    @property
    def market_repo(self):
        if self._market_repo is None:
            with self._lock:
                if self._market_repo is None:
                    from services.repositories.market_repository import MarketRepository

                    self._market_repo = MarketRepository(self.db)
        return self._market_repo

    @property
    def blueprint_repo(self):
        if self._blueprint_repo is None:
            with self._lock:
                if self._blueprint_repo is None:
                    from services.repositories.blueprint_repository import BlueprintRepository

                    self._blueprint_repo = BlueprintRepository(self.db)
        return self._blueprint_repo

    @property
    def plan_repo(self):
        if self._plan_repo is None:
            with self._lock:
                if self._plan_repo is None:
                    from services.repositories.plan_repository import PlanRepository

                    self._plan_repo = PlanRepository(self.db)
        return self._plan_repo

    @property
    def pricing_service(self):
        if self._pricing_service is None:
            with self._lock:
                if self._pricing_service is None:
                    from services.market.pricing_service import PricingService

                    self._pricing_service = PricingService(self.db)
        return self._pricing_service

    def scoring_service(self):
        if self._scoring_service is None:
            with self._lock:
                if self._scoring_service is None:
                    from services.market.scoring_service import ScoringService

                    self._scoring_service = ScoringService(self.db, self.scoring_cache)
        return self._scoring_service

    @property
    def char_config_resolver(self):
        if self._char_config_resolver is None:
            with self._lock:
                if self._char_config_resolver is None:
                    from services.esi.char_config_resolver import CharConfigResolver

                    def _char_data_provider(char_name: str) -> dict | None:
                        # 只依赖 services 层（不 import UI，消除反向依赖）
                        from services.esi.char_config_resolver import char_config_path, get_character
                        from services.esi.char_config_validator import load_char_config

                        try:
                            return get_character(char_name)
                        except Exception:
                            # 吞的是单条角色配置的读取/解析异常：下面还有 char_config 文件兜底，
                            # 角色查询不应因此整个失败
                            log.debug("读取角色配置失败，尝试 char_config 兜底: %s", char_name, exc_info=True)
                        try:
                            data = load_char_config(char_config_path())
                            chars = data.get("characters", {})
                            if char_name in chars:
                                return dict(chars[char_name])
                            current = data.get("current", "main")
                            if current in chars:
                                return dict(chars[current])
                        except Exception:
                            # 吞的是 char_config 文件读取/解析异常：无配置时返回 None 是既有降级行为
                            log.debug("char_config 兜底读取失败，按无角色配置处理", exc_info=True)
                        return None

                    self._char_config_resolver = CharConfigResolver(char_data_provider=_char_data_provider)
        return self._char_config_resolver

    @property
    def refining_service(self):
        if self._refining_service is None:
            with self._lock:
                if self._refining_service is None:
                    from services.industry.refining_service import RefiningService

                    self._refining_service = RefiningService(self.db, self.pricing_service)
        return self._refining_service


# 全局容器（仅在 Main.py 中初始化一次）
_container: AppContainer | None = None
_lock = threading.Lock()


def get_container() -> AppContainer:
    global _container
    if _container is None:
        with _lock:
            if _container is None:
                _container = AppContainer()
    return _container
