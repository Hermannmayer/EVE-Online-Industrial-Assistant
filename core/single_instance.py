"""Single-instance lock using PID file.

默认锁文件为 `~/.eve-assistant/instance.lock`。可传入自定义 `lock_file`
加独立锁——需要共存的多个实例必须使用不同的锁文件。
"""

import ctypes
import hashlib
import os
from pathlib import Path

from core.logger import log

_LOCK_FILE = Path.home() / ".eve-assistant" / "instance.lock"

# 本进程持有的命名互斥体句柄（lock 名 → HANDLE）。进程退出时 OS 自动回收，
# 崩溃也无需清理残留——比文件锁更健壮。
_MUTEX_HANDLES: dict[str, int] = {}

# 本进程实际持有并拥有删除权的锁文件（force 模式不会写入/拥有）。
_OWNED_LOCKS: set[str] = set()

# 判定「同一个进程」时允许的创建时刻偏差（秒）：两次读数来自同一系统时钟，
# 正常应完全相等，留 1s 只是吸收 FILETIME→float 的舍入。
_PID_START_TOLERANCE = 1.0


def _resolve(lock_file: Path | str | None) -> Path:
    """None → 默认 instance.lock;str → Path 归一化(Path(Path) 幂等)。"""
    return Path(lock_file) if lock_file else _LOCK_FILE


def _mutex_name(target: Path) -> str:
    """锁文件路径 → 命名互斥体名。

    按路径 hash 区分：不同 lock_file（instance/dev/fresh）用不同互斥体，
    与文件锁语义一致；测试 monkeypatch _LOCK_FILE 后也自然隔离。
    """
    digest = hashlib.md5(str(target.resolve()).encode("utf-8")).hexdigest()[:24]
    return f"EVEAssistant_{digest}"


def _acquire_mutex(name: str) -> bool | None:
    """获取 Windows 命名互斥体。

    Returns:
        True = 本进程持有；False = 另一实例已持有；None = 非 Windows/创建失败（降级回退文件锁）。

    命名互斥体是内核对象，创建不需要文件写权限——受限沙箱 token 下
    （.eve-assistant 目录只读导致文件锁必然 PermissionError）仍能正常防双开。
    """
    if os.name != "nt":
        return None
    if name in _MUTEX_HANDLES:
        return True  # 本进程已持有（重入）
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = kernel32.CreateMutexW(None, False, name)
    except (AttributeError, OSError):
        return None
    if not handle:
        return None
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS → 另一实例持有
        kernel32.CloseHandle(ctypes.c_void_p(handle))
        return False
    _MUTEX_HANDLES[name] = handle
    return True


def _release_mutex(name: str) -> None:
    handle = _MUTEX_HANDLES.pop(name, None)
    if not handle:
        return
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.ReleaseMutex(ctypes.c_void_p(handle))
        kernel32.CloseHandle(ctypes.c_void_p(handle))
    except Exception:
        # 吞的是 Win32 句柄释放失败：进程即将退出，OS 会回收，无需阻断
        log.debug("释放单实例句柄失败（进程退出时 OS 回收）", exc_info=True)
        pass  # 句柄释放失败无碍：进程退出时 OS 会回收


def try_lock(force: bool = False, lock_file: Path | str | None = None) -> bool:
    """Attempt to acquire the single-instance lock.

    Args:
        force: 跳过锁检查直接返回 True。
        lock_file: 自定义锁文件路径;None 使用默认 instance.lock。

    Returns True if the lock is acquired (this instance may run).
    Returns False if another instance is already running.
    """
    if force:
        return True

    target = _resolve(lock_file)
    target.parent.mkdir(parents=True, exist_ok=True)
    own_pid = os.getpid()

    # 0) Windows 命名互斥体优先判定：不依赖文件权限，受限沙箱下文件锁必失败时
    #    仍能正常防双开。mutex_ok False = 另一实例持有 → 直接拒绝。
    mutex_name = _mutex_name(target)
    mutex_ok = _acquire_mutex(mutex_name)
    if mutex_ok is False:
        return False

    def _deny() -> bool:
        if mutex_ok is True:
            _release_mutex(mutex_name)
        return False

    # 1) 原子获取（O_CREAT|O_EXCL）：成功即拿到锁，无双开竞态
    got = _try_exclusive_acquire(own_pid, target)
    if got is True:
        _OWNED_LOCKS.add(str(target))
        return True
    if got is None:
        return True  # IO 失败降级为允许运行

    # 2) 文件已存在：读取 PID 判定是残留还是存活实例
    try:
        pid, stored_start = _parse_lock(target.read_text().strip())
    except (ValueError, OSError):
        # 锁文件损坏 → 清理后重试原子获取
        _safe_unlink(target)
        got = _try_exclusive_acquire(own_pid, target)
        if got is True:
            _OWNED_LOCKS.add(str(target))
            return True
        if got is None:
            return True
        return _deny()

    if pid == own_pid:
        _OWNED_LOCKS.add(str(target))
        return True  # 自身已持有（重入）
    if _is_pid_alive(pid) and not _is_reused_pid(pid, stored_start):
        return _deny()
    # 残留锁（进程已死，或 pid 被系统复用给了别的进程）→ 清理后原子重取
    _safe_unlink(target)
    got = _try_exclusive_acquire(own_pid, target)
    if got is True:
        _OWNED_LOCKS.add(str(target))
        return True
    if got is None:
        return True
    # 极窄窗口：清理后又被另一进程占住 → 按其是否存活判定
    try:
        race_pid, race_start = _parse_lock(target.read_text().strip())
        if _is_pid_alive(race_pid) and not _is_reused_pid(race_pid, race_start):
            return _deny()
        _safe_unlink(target)
        got2 = _try_exclusive_acquire(own_pid, target)
        if got2 is True:
            _OWNED_LOCKS.add(str(target))
            return True
        if got2 is None:
            return True
        # 二次原子获取仍失败：复查当前锁归属——若被存活实例抢占则拒绝；
        # 若仍为同一死亡残留（如 unlink 权限/句柄占用失败）则降级覆盖放行。
        recheck_pid, recheck_start = _parse_lock(target.read_text().strip())
        if recheck_pid != own_pid and _is_pid_alive(recheck_pid) and not _is_reused_pid(recheck_pid, recheck_start):
            return _deny()
        try:
            target.write_text(_lock_payload(own_pid))
            _OWNED_LOCKS.add(str(target))
        except OSError:
            pass
        return True
    except Exception:
        # 吞的是竞态复查阶段的锁文件读取/解析异常：保守拒绝以防双开
        log.warning("单实例锁竞态复查解析失败，保守拒绝启动", exc_info=True)
        return _deny()


def _try_exclusive_acquire(own_pid: int, target: Path) -> bool | None:
    """原子创建锁文件（O_EXCL），消除 check-then-act 竞态。

    Returns:
        True = 本次成功取得锁；False = 文件已存在（被占/残留）；
        None = IO 失败（调用方降级为允许运行，避免 Windows 瞬时锁冲突导致启动崩溃）。
    """
    try:
        fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        try:
            os.write(fd, _lock_payload(own_pid).encode())
        finally:
            os.close(fd)
        return True
    except FileExistsError:
        return False
    except OSError as e:
        log.warning("写入单实例锁文件失败 %s: %s — 降级运行", target, e)
        return None


def _safe_unlink(target: Path):
    """删除锁文件；删除失败（句柄被占用）时不抛出。"""
    try:
        target.unlink(missing_ok=True)
    except OSError as e:
        log.warning("删除单实例锁文件失败 %s: %s", target, e)


def _is_pid_alive(pid: int) -> bool:
    """探活：pid 对应的进程是否还在。

    ⚠️ **Windows 上不得用 `os.kill(pid, 0)`** —— 它在 Windows 不是「只探测」：
    CPython 文档写明任意非控制台信号都会走 `TerminateProcess`，实测这里还会把
    **整个控制台进程组**打断。两处真实后果（2026-09-26 实测）：
      1. `tests/test_single_instance.py::TestIsPidAlive::test_current_process_is_alive`
         调 `_is_pid_alive(os.getpid())` → 整轮 pytest 在那一行直接没了（无 traceback）；
      2. 应用侧 `try_lock` 在「残留锁文件 + 命名互斥体已释放」时会对**别人的 pid**
         调到这里 —— 那等于去终止一个无关进程。
    所以 Windows 走 Win32 API（`OpenProcess` + `GetExitCodeProcess`），`os.kill` 只留给 POSIX。
    """
    if os.name == "nt":
        return _win32_is_pid_alive(pid)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return True


def _win32_is_pid_alive(pid: int) -> bool:
    """Win32 探活：打不开句柄要区分「进程不存在」与「权限不足」。

    `OpenProcess` 返回 NULL 有两种原因：pid 不存在（ERROR_INVALID_PARAMETER）或
    对方保护级别更高（ERROR_ACCESS_DENIED）。后者**是活着的**，必须返回 True ——
    返回 False 会让调用方把别人的锁当残留删掉并启动第二个实例。
    """
    if os.name != "nt":
        return True
    try:
        import ctypes

        STILL_ACTIVE = 259
        ERROR_ACCESS_DENIED = 5
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = ctypes.c_void_p
        kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        kernel32.GetExitCodeProcess.restype = ctypes.c_int
        kernel32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        kernel32.CloseHandle.restype = ctypes.c_int
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return ctypes.get_last_error() == ERROR_ACCESS_DENIED
        try:
            code = ctypes.c_uint()
            if not kernel32.GetExitCodeProcess(ctypes.c_void_p(handle), ctypes.byref(code)):
                return True  # 查不到退出码 → 保守当作活着
            return code.value == STILL_ACTIVE
        finally:
            kernel32.CloseHandle(ctypes.c_void_p(handle))
    except Exception:
        # 吞的是 Win32 进程查询异常：查不到时按存活处理，宁可拦一次也不误双开
        log.warning("判断 PID 存活失败，按「存活」处理（避免双开）", exc_info=True)
        return True


def _win32_process_start_time(pid: int) -> float | None:
    """pid 对应进程的创建时刻（epoch 秒）；非 Windows 或查不到时返回 None。

    比存活更细的一层身份：同一个 pid 在旧实例退出后会被系统复用给**别的**进程，
    仅凭「活着」无法区分。句柄权限与 `_win32_is_pid_alive` 一致（受保护进程打不开
    → None，调用方按「不确定」保守处理）。
    """
    if os.name != "nt":
        return None
    try:
        import ctypes

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

        class _FILETIME(ctypes.Structure):
            _fields_ = [("dwLowDateTime", ctypes.c_uint32), ("dwHighDateTime", ctypes.c_uint32)]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = ctypes.c_void_p
        kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return None
        try:
            created = _FILETIME()
            exit_time = _FILETIME()
            kernel_time = _FILETIME()
            user_time = _FILETIME()
            kernel32.GetProcessTimes.argtypes = [
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_void_p,
            ]
            ok = kernel32.GetProcessTimes(
                handle,
                ctypes.byref(created),
                ctypes.byref(exit_time),
                ctypes.byref(kernel_time),
                ctypes.byref(user_time),
            )
            if not ok:
                return None
            # FILETIME：自 1601-01-01 起的 100ns 计数 → epoch 秒
            # （ctypes 结构字段是 Any，显式转 int 才能让 mypy 落到 float | None）
            ticks = (int(created.dwHighDateTime) << 32) | int(created.dwLowDateTime)
            return ticks / 10_000_000 - 11_644_473_600.0
        finally:
            kernel32.CloseHandle(ctypes.c_void_p(handle))
    except Exception:
        # 吞的是 Win32 调用异常：拿不到创建时刻 → 调用方保守按「真实例」处理，不阻断启动判定以外的事
        log.debug("读取进程创建时刻失败 pid=%s", pid, exc_info=True)
        return None


def _lock_payload(pid: int) -> str:
    """锁文件内容：`{pid}:{os.name}:{进程创建时刻}`（取不到创建时刻时第三段写 `-`）。"""
    start = _win32_process_start_time(pid)
    return f"{pid}:{os.name}:{'-' if start is None else f'{start:.6f}'}"


def _parse_lock(data: str) -> tuple[int, float | None]:
    """解析锁文件内容 → `(pid, 创建时刻或 None)`。

    第三段是 2026-11-12 补上的：只有它能区分「真·运行中的实例」与「pid 被系统
    复用给别的进程」。旧格式（两段）解析出 None，调用方按不确定保守处理。

    Raises:
        ValueError: 内容损坏 —— 调用方按残留锁清理后重取。
    """
    parts = data.split(":")
    if len(parts) < 2:
        raise ValueError(f"锁文件内容损坏: {data!r}")
    pid = int(parts[0])
    start = float(parts[2]) if len(parts) >= 3 and parts[2] not in ("", "-") else None
    return pid, start


def _is_reused_pid(pid: int, stored_start: float | None) -> bool:
    """锁里的 pid 虽然活着，但它**不是**写锁的那个进程吧？—— PID 复用判定。

    2026-11-12 真实故障：残留锁写着 pid 8480（10-19 强杀退出留下的），号码后来被
    `svchost.exe` 捡走 —— `_is_pid_alive` 于是永远为真，程序每次启动都判定「已在
    运行」并静默退出。存活与否区分不了，必须比对**进程创建时刻**：号码被复用 ⇒
    现持有者的创建时刻与锁里记下的必然不同。
    """
    if stored_start is None:
        return False  # 旧格式/创建时刻未知：保守当作真实例（宁可多拦一次也不误双开）
    live_start = _win32_process_start_time(pid)
    if live_start is None:
        return False  # 查不到（权限不足等）：同样保守
    return abs(live_start - stored_start) > _PID_START_TOLERANCE


def unlock(lock_file: Path | str | None = None):
    """Release the single-instance lock.

    Args:
        lock_file: 要释放的自定义锁文件;None 释放默认 instance.lock。
    """
    target = _resolve(lock_file)
    key = str(target)
    mutex_name = _mutex_name(target)
    if key not in _OWNED_LOCKS:
        if mutex_name in _MUTEX_HANDLES:
            _release_mutex(mutex_name)
        return
    _OWNED_LOCKS.discard(key)
    _release_mutex(mutex_name)
    try:
        target.unlink(missing_ok=True)
    except OSError as e:
        log.warning("释放单实例锁失败 %s: %s", target, e)


def show_message():
    """Print a notice to stderr that another instance is already running."""
    print("EVE 商人助手已在运行中。", flush=True)
    print("   如需强制启动新实例，请使用 --force 参数。", flush=True)
