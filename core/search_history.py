"""查询页的搜索历史（纯文件 I/O，零 Qt）。

原先在 Widgets 查询页，QML 迁移时搬到 `core/`：它只依赖 `core.paths`，
放在 UI 层里没有道理，QML 侧也要用。
"""

import json
import os
import tempfile
import threading
import time as _time
from pathlib import Path

from core.logger import log
from core.paths import search_history_file

# 保留模块级覆盖入口供测试 monkeypatch；默认 None 时按当前 app root 动态解析
HISTORY_FILE: Path | None = None
MAX_HISTORY = 20
_HISTORY_LOCK = threading.Lock()


def _history_file() -> Path:
    return Path(HISTORY_FILE) if HISTORY_FILE is not None else Path(search_history_file())


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".search_history_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def add_search_history(query: str):
    """保存搜索历史到文件（加锁 + 原子替换）。"""
    try:
        target = _history_file()
        with _HISTORY_LOCK:
            history: list[dict] = []
            if target.exists():
                loaded = json.loads(target.read_text(encoding="utf-8"))
                if isinstance(loaded, list):
                    history = [h for h in loaded if isinstance(h, dict)]
            history = [h for h in history if h.get("query") != query]
            history.insert(0, {"query": query, "time": _time.time()})
            if len(history) > MAX_HISTORY:
                history = history[:MAX_HISTORY]
            _atomic_write_text(target, json.dumps(history, ensure_ascii=False))
    except Exception:
        # 吞的是搜索历史文件的读/写/编码异常：纯体验功能失败不应影响查询主流程
        log.debug("搜索历史写入失败（不阻断查询）", exc_info=True)


def load_search_history() -> list:
    """从文件加载搜索历史"""
    try:
        target = _history_file()
        with _HISTORY_LOCK:
            if target.exists():
                loaded = json.loads(target.read_text(encoding="utf-8"))
                if isinstance(loaded, list):
                    return [h for h in loaded if isinstance(h, dict)]
    except Exception:
        # 吞的是历史文件损坏/不可读异常：按空历史处理是既有行为，只影响下拉候选
        log.debug("搜索历史读取失败，按空历史处理", exc_info=True)
    return []


# ═══════════════════════════════════════
#  搜索结果格式化
# ═══════════════════════════════════════
