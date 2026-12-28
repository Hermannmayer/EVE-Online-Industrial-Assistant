"""Hot reload helper -- trigger/state file I/O"""

import json
import os
import tempfile
from pathlib import Path

from core.paths import data_dir

# 保留模块级覆盖入口供测试 monkeypatch；默认 None 时按当前 data_dir() 动态解析
_DATA_DIR: Path | None = None
TRIGGER_FILE: str | Path | None = None
STATE_FILE: str | Path | None = None


def _base_dir() -> Path:
    return Path(_DATA_DIR) if _DATA_DIR is not None else Path(data_dir())


def _trigger_file() -> str:
    return str(TRIGGER_FILE) if TRIGGER_FILE is not None else str(_base_dir() / ".hot_reload_trigger")


def _state_file() -> str:
    return str(STATE_FILE) if STATE_FILE is not None else str(_base_dir() / ".hot_reload_state")


def _ensure_dir(path: str):
    os.makedirs(os.path.dirname(path), exist_ok=True)


def _atomic_write(path: str, content: str) -> None:
    """原子写文件：临时文件 + os.replace，避免读到半写内容。"""
    _ensure_dir(path)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".hot_reload_", suffix=".tmp")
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


def is_triggered() -> bool:
    return os.path.exists(_trigger_file())


def write_trigger():
    _atomic_write(_trigger_file(), "")


def clear_trigger():
    try:
        os.remove(_trigger_file())
    except FileNotFoundError:
        pass


def write_state(data: dict):
    _atomic_write(_state_file(), json.dumps(data, ensure_ascii=False, indent=2))


def read_state():
    try:
        with open(_state_file(), encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def clear_state():
    try:
        os.remove(_state_file())
    except FileNotFoundError:
        pass


def clear_all():
    clear_trigger()
    clear_state()
