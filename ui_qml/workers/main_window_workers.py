"""主窗口后台 Worker — 价格更新与价格时效检查。

从 Widgets 版主窗口拆出，降低主窗口上帝类体积。
"""

from datetime import UTC, datetime

from PySide6.QtCore import Signal

from core.container import get_container
from core.logger import log

#: ⚠️ **必须在模块加载期（= 主线程）导入，不能挪进 `PriceUpdateWorker.run` 里。**
#:
#: `services/importers/__init__.py` 会一次性导入全部 10 个子模块。若这个包的**首次**
#: 导入发生在线程里，就会与主线程上其它惰性导入（`ui_qml/views/industry_view.py`
#: 的 `from services.importers.getindustry import …`、`contract_workers` 等）抢同一批
#: 模块锁，撞出 `_frozen_importlib._DeadlockError: deadlock detected by
#: _ModuleLock('services.importers.getindustry')` —— 实测「开始计算」触发价格刷新时
#: 偶发，价格没刷新但界面不报错，只留一行 traceback。
#:
#: 用**模块限定名**（`getprices.run_price_update`）而不是 `from … import run_price_update`：
#: 后者会把函数对象绑死在模块上，`monkeypatch.setattr(getprices, "run_price_update", …)`
#: （`tests/conftest.py` 的断网护栏）就再也拦不住它了。
from services.importers import getprices
from ui_qml.workers.managed_worker import ManagedWorker


def needs_price_update(diff_seconds: float, interval_minutes: int) -> bool:
    """价格是否过期需要更新（纯函数）。

    diff_seconds: 距上次成功更新的秒数；interval_minutes: 更新间隔（分钟）。
    带 60s 容差：旧实现用严格 `> interval`，更新后下一次 tick 的 diff≈interval 必然被跳过，
    导致实际 ~2×interval 才更新。加容差后固定网格定时器每次 tick 都能稳定触发。
    """
    return diff_seconds >= interval_minutes * 60 - 60


class PriceUpdateWorker(ManagedWorker):
    """后台线程执行价格更新"""

    finished_signal = Signal(bool, str)  # success, message
    progress = Signal(int, int, str)  # value, maximum, text（订单簿 + 市场历史两步共用）

    def __init__(self, regions: list[str] | None = None, parent=None):
        super().__init__(parent)
        self._regions = regions

    def _emit_progress(self, pct: int, message: str) -> None:
        """`run_price_update` 的进度回调 → 信号（信号签名带最大值，这里固定 100）。"""
        self.progress.emit(int(pct), 100, str(message))

    def run(self):
        try:
            getprices.run_price_update(self._regions, self._emit_progress)
            self.finished_signal.emit(True, "价格更新完成")
        except Exception as e:
            log.exception("价格更新数据一致性检查失败: %s", e)
            self.finished_signal.emit(False, str(e))


class PriceCheckWorker(ManagedWorker):
    """后台线程检查价格数据时效"""

    result = Signal(bool, str)  # needs_update, status_text

    def __init__(self, interval_minutes: int = 30, parent=None):
        super().__init__(parent)
        self._interval = interval_minutes * 60

    def run(self):
        try:
            latest = get_container().market_repo.get_latest_fetch_time()
            if latest:
                utc_str = latest
                dt = datetime.strptime(utc_str, "%Y-%m-%d %H:%M:%S")
                now_utc = datetime.now(UTC).replace(tzinfo=None)
                diff = (now_utc - dt).total_seconds()
                if needs_price_update(diff, self._interval // 60):
                    self.result.emit(True, f"价格数据已过期 {diff / 60:.0f} 分钟，需要更新")
                else:
                    self.result.emit(False, f"价格数据 {(diff / 60):.0f} 分钟前更新，无需更新")
            else:
                self.result.emit(True, "无价格数据，需要更新")
        except Exception as ex:
            log.exception("价格数据时效性检查失败: %s", ex)
            self.result.emit(False, f"价格检查失败: {ex}")
