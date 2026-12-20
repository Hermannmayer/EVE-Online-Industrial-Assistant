"""工业页专用后台 Worker 与初始化辅助。"""

from __future__ import annotations

import asyncio

from PySide6.QtCore import Signal

from core.container import get_container
from core.logger import log
from domain.market_depth import BUY, SELL, depth_price
from ui_qml.workers.managed_worker import ManagedWorker


class IndustryDataWorker(ManagedWorker):
    """后台线程拉取工业系统成本指数 + 设施数据"""

    finished_signal = Signal(bool, str)  # success, message

    def run(self):
        try:
            from services.importers.getindustry import run_industry_update

            asyncio.run(run_industry_update())
            self.finished_signal.emit(True, "工业数据拉取完成")
        except Exception as e:
            log.exception("工业数据拉取失败: %s", e)
            self.finished_signal.emit(False, str(e))


def init_plan_db():
    """初始化 production_plans 表。

    production_plans 的 schema 单一来源是 PlanRepository.SCHEMA；
    price_snapshots 已由 schema_migrations user v10→v11 统一管理，不再在 UI 层建表。
    """
    try:
        get_container().plan_repo.ensure_table()
    except Exception:
        log.exception("初始化生产计划数据库失败")


class PlanPriceRefreshWorker(ManagedWorker):
    """定向拉取计划涉及物品的 ESI 市场价格——带 5 分钟缓存"""

    finished_signal = Signal(bool, str)  # success, message

    def __init__(self, type_ids: set[int], region_id: int = 10000002, parent=None):
        super().__init__(parent)
        self._type_ids = type_ids
        self._region_id = int(region_id or 10000002)
        self._failed_count = 0

    def run(self):
        try:
            count = asyncio.run(self._fetch_and_save())
            if count == 0 and not self._failed_count:
                self.finished_signal.emit(True, "价格数据在缓存有效期内（5分钟），直接使用缓存数据")
            elif self._failed_count:
                # 02-08：部分物品拉取失败必须可见，不能把失败混成「已刷新 N 个」的绿色状态
                self.finished_signal.emit(
                    False, f"已刷新 {count} 个物品；{self._failed_count} 个拉取失败（网络/限流），稍后重试"
                )
            else:
                self.finished_signal.emit(True, f"已刷新 {count} 个物品的价格")
        except Exception as e:
            log.exception("定向价格刷新失败")
            self.finished_signal.emit(False, str(e))

    async def _fetch_and_save(self) -> int:
        """异步拉取 ESI + 写入 market.db（仅拉取缓存过期的物品）"""
        from services.client import APIClient
        from services.price_refresh_service import check_stale_type_ids, save_refreshed_prices

        stale_ids = await check_stale_type_ids(self._type_ids)

        if not stale_ids:
            log.info("定向价格: 所有物品均在缓存有效期内，跳过刷新")
            return 0
        if self.isInterruptionRequested():
            return 0

        ESI_BASE = "https://esi.evetech.net/latest"
        region_id = self._region_id
        orders_url = f"{ESI_BASE}/markets/{region_id}/orders/"

        type_orders: dict[int, dict] = {}
        failed: list[int] = []

        async with APIClient(timeout=180, concurrency=50) as client:

            async def fetch_all_orders(tid: int) -> list[dict] | None:
                """单次 order_type=all 拉取全部页；None = 拉取失败，[] = 合法空。"""
                base = f"{orders_url}?type_id={tid}&order_type=all"
                status, first, headers = await client.fetch_state(f"{base}&page=1")
                if status is None:
                    log.warning("拉取 order_type=all type_id=%s 失败（网络/限流）", tid)
                    return None
                if status == 404:
                    return []
                try:
                    pages = min(int(headers.get("X-Pages", 1)), 20)
                except (TypeError, ValueError):
                    pages = 1
                rows = list(first or [])
                for page in range(2, pages + 1):
                    st, chunk, _ = await client.fetch_state(f"{base}&page={page}")
                    if st is None:
                        log.warning("拉取 order_type=all type_id=%s 第 %s 页失败", tid, page)
                        return None
                    rows.extend(chunk or [])
                return rows

            async def fetch_item_orders(tid: int) -> tuple[int, dict] | None:
                if self.isInterruptionRequested():
                    return None
                all_orders = await fetch_all_orders(tid)
                if all_orders is None:
                    return None
                buy_levels = [(o["price"], o.get("volume_remain", 0)) for o in all_orders if o.get("is_buy_order")]
                sell_levels = [(o["price"], o.get("volume_remain", 0)) for o in all_orders if not o.get("is_buy_order")]
                return tid, {
                    "buy_price": depth_price(buy_levels, BUY) or 0.0,
                    "sell_price": depth_price(sell_levels, SELL) or 0.0,
                    "buy_volume": sum(v for _, v in buy_levels),
                    "sell_volume": sum(v for _, v in sell_levels),
                }

            ordered_ids = sorted(stale_ids)
            tasks = [fetch_item_orders(tid) for tid in ordered_ids]
            gathered = await asyncio.gather(*tasks, return_exceptions=True)

            for tid, g in zip(ordered_ids, gathered, strict=True):
                if isinstance(g, Exception):
                    log.warning("物品订单拉取异常: %s", g)
                    failed.append(tid)
                    continue
                if g is None:
                    failed.append(tid)
                    continue
                _tid, result = g  # type: ignore[misc]
                type_orders[_tid] = result

        self._failed_count = len(failed)
        count = await save_refreshed_prices(type_orders, region_id)
        log.info(
            "定向价格刷新完成: %s 个物品（缓存跳过 %s 个，失败 %s 个）",
            count,
            len(self._type_ids) - len(stale_ids),
            len(failed),
        )
        return count
