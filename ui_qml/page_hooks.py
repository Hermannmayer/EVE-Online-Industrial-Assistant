"""Typed protocols and dispatch helpers for ShellWindow <-> Page / Bridge interactions."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from core.logger import log

#: 页面钩子名常量（与各页面控制器保持一致）
HOOK_REFRESH = "refresh_display"
HOOK_STATUS = "update_status_bar"
HOOK_SHOWN = "on_shown"
HOOK_HIDDEN = "on_hidden"
HOOK_SHUTDOWN = "shutdown"
HOOK_SET_ACTIVE = "set_active"
HOOK_SAVE_STATE = "save_state"
HOOK_RESTORE_STATE = "restore_state"


@runtime_checkable
class MarketPulseProvider(Protocol):
    """市场大盘桥对外暴露的最小契约。"""

    aiAskRequested: Any

    def refresh(self, force: bool = False) -> None: ...

    def shutdown(self) -> None: ...


@runtime_checkable
class PageHooks(Protocol):
    """页面控制器向 ShellWindow 暴露的可选生命周期与刷新钩子契约。"""

    def on_shown(self) -> None: ...

    def on_hidden(self) -> None: ...

    def set_active(self, active: bool) -> None: ...

    def refresh_display(self) -> None: ...

    def update_status_bar(self) -> None: ...

    def refresh(self) -> None: ...

    def refreshAll(self) -> None: ...

    def recalculate(self) -> None: ...

    def load_plans(self) -> None: ...

    def trigger_price_check(self) -> None: ...

    def save_state(self) -> Any: ...

    def restore_state(self, data: Any) -> None: ...

    def shutdown(self) -> None: ...


@runtime_checkable
class SettingsDialogHooks(Protocol):
    """系统设置对话框向 ShellWindow 暴露的最小复用契约。"""

    def prepare_show(self, initial_tab: int = 0) -> None: ...

    def select_tab(self, index: int) -> None: ...

    def reload_state(self) -> None: ...


@runtime_checkable
class AiBridgeHooks(Protocol):
    """全局 AI 桥向 ShellWindow 暴露的最小契约。"""

    chatOpened: bool
    askWithContext: Any

    def setPageContext(self, key: str, title: str) -> None: ...

    def mark_dirty(self) -> None: ...

    def refresh(self, force: bool = False) -> None: ...

    def shutdown(self) -> None: ...


def call_optional(target: Any, method_name: str, *args: Any, **kwargs: Any) -> tuple[bool, Any]:
    """若 target 上存在可调用的 method_name 则调用之；返回 (是否已调用, 返回值)。"""
    if target is None:
        return False, None
    fn = getattr(target, method_name, None)
    if callable(fn):
        return True, fn(*args, **kwargs)
    return False, None


def call_page_hook(hooks: Any, method_name: str, *args: Any, **kwargs: Any) -> tuple[bool, Any]:
    """安全调用页面钩子方法。"""
    return call_optional(hooks, method_name, *args, **kwargs)


def emit_optional_signal(target: Any, signal_name: str, *args: Any) -> bool:
    """若 target 上存在带 emit 的信号对象则触发之。"""
    if target is None:
        return False
    sig = getattr(target, signal_name, None)
    emit_fn = getattr(sig, "emit", None) if sig is not None else None
    if callable(emit_fn):
        emit_fn(*args)
        return True
    return False


def get_market_pulse(hooks: Any) -> Any:
    """从页面钩子提取 MarketPulseProvider（兼容 pulse / _pulse 属性）。"""
    if hooks is None:
        return None
    for attr in ("pulse", "_pulse"):
        cand = getattr(hooks, attr, None)
        if cand is not None:
            return cand
    return None


def find_market_pulse(window: Any) -> Any:
    """从外壳或已挂载页面中定位可用的 MarketPulseProvider。"""
    mp = getattr(window, "_market_pulse_bridge", None)
    if mp is not None and callable(getattr(mp, "refresh", None)):
        return mp
    for page in getattr(window, "_pages", {}).values():
        cand = get_market_pulse(getattr(page, "hooks", None))
        if cand is not None and callable(getattr(cand, "refresh", None)):
            return cand
    return None


def prepare_settings_dialog(dlg: Any, initial_tab: int) -> None:
    """复用缓存的系统设置对话框并切到指定标签页。"""
    called, _ = call_optional(dlg, "prepare_show", initial_tab)
    if called:
        return
    sb = getattr(dlg, "_settings_bridge", None)
    if sb is None:
        return
    selected, _ = call_optional(sb, "selectTab", initial_tab)
    if not selected:
        selected, _ = call_optional(sb, "select_tab", initial_tab)
    if not selected and hasattr(sb, "currentTab"):
        try:
            sb.currentTab = initial_tab
        except Exception:
            log.debug("设置 currentTab 失败", exc_info=True)
    call_optional(sb, "reload_state")


def refresh_page_after_price_update(key: str, page: Any) -> None:
    """价格更新完成后按页面键分派刷新钩子。"""
    hooks = getattr(page, "hooks", None)
    if hooks is None:
        return
    if key == "query":
        detail = getattr(hooks, "detail", None)
        call_optional(detail, "reload")
        dashboard = getattr(hooks, "dashboard", None)
        call_optional(dashboard, "refresh")
        return
    if key == "watchlist":
        call_optional(hooks, "refresh")
        pulse = get_market_pulse(hooks)
        call_optional(pulse, "refresh", force=True)
        return
    if key == "industry":
        call_optional(hooks, HOOK_REFRESH)
        return
    if key in ("estimate", "trade", "storage"):
        for attr in ("recalculate", "refreshAll", "refresh"):
            called, _ = call_optional(hooks, attr)
            if called:
                break


def refresh_page_after_char_change(hooks: Any) -> None:
    """人物配置变更后触发页面刷新与 characterChanged 信号。"""
    for attr in (HOOK_SHOWN, HOOK_REFRESH, "refresh", HOOK_STATUS):
        call_optional(hooks, attr)
    emit_optional_signal(hooks, "characterChanged")


__all__ = [
    "HOOK_HIDDEN",
    "HOOK_REFRESH",
    "HOOK_RESTORE_STATE",
    "HOOK_SAVE_STATE",
    "HOOK_SET_ACTIVE",
    "HOOK_SHOWN",
    "HOOK_SHUTDOWN",
    "HOOK_STATUS",
    "AiBridgeHooks",
    "MarketPulseProvider",
    "PageHooks",
    "SettingsDialogHooks",
    "call_optional",
    "call_page_hook",
    "emit_optional_signal",
    "find_market_pulse",
    "get_market_pulse",
    "prepare_settings_dialog",
    "refresh_page_after_char_change",
    "refresh_page_after_price_update",
]
