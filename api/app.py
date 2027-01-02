"""FastAPI 应用装配：注册 REST 路由、全局 SSE、后台调度器与静态 Web 前端托管。"""

from __future__ import annotations

import asyncio
import importlib
import secrets
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from api import events
from api.routes import pulse, system
from api.scheduler import get_scheduler
from core.paths import ICON_DIR
from core.version import __version__
from services.infra.user_settings import load_settings

_VALID_ACCENTS = {"orange", "green", "blue", "crimson"}
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_EAGER_API_PREFIXES = ("/api/health", "/api/events", "/api/system", "/api/pulse", "/api/icons/")
_DEFERRED_ROUTERS: tuple[tuple[str, str, str], ...] = (
    ("api.routes.query", "/api/query", "query"),
    ("api.routes.estimate", "/api/estimate", "estimate"),
    ("api.routes.inventory", "/api/inventory", "inventory"),
    ("api.routes.industry", "/api/industry", "industry"),
    ("api.routes.market", "/api/market", "market"),
    ("api.routes.contract_trade", "/api/commerce", "commerce"),
    ("api.routes.ai", "/api/ai", "ai"),
)


def _render_themed_index_html(index_path: Path) -> str:
    """读取 SPA index.html 并按当前持久化主题注入首帧属性与背景样式，异常时回退暗色。"""
    html = index_path.read_text(encoding="utf-8")
    theme_id = "rhine-lab-dark"
    accent = "orange"
    try:
        settings = load_settings()
        raw_theme = str(settings.get("theme", "rhine-lab-dark"))
        theme_id = "rhine-lab-light" if "light" in raw_theme else "rhine-lab-dark"
        raw_rhine = settings.get("rhine")
        if isinstance(raw_rhine, dict):
            raw_accent = str(raw_rhine.get("accent", "orange"))
            if raw_accent in _VALID_ACCENTS:
                accent = raw_accent
    except Exception:
        theme_id = "rhine-lab-dark"
        accent = "orange"
    bg = "#f3f0e8" if theme_id == "rhine-lab-light" else "#0d1015"
    html = html.replace('data-theme="rhine-lab-dark"', f'data-theme="{theme_id}"', 1)
    html = html.replace('data-accent="orange"', f'data-accent="{accent}"', 1)
    boot_style = f'<style id="rhine-boot-bg">html,body,#root{{background-color:{bg};}}</style>'
    if "</head>" in html:
        html = html.replace("</head>", f"{boot_style}</head>", 1)
    return html


_REPO_ROOT = Path(__file__).resolve().parent.parent
_DEFAULT_WEB_DIST = _REPO_ROOT / "web" / "dist"


def _attach_deferred_loader(app: FastAPI) -> Any:
    """为 FastAPI 实例绑定线程安全、幂等的延迟路由挂载函数，并确保 spa_fallback 始终位于末尾。"""
    lock = threading.Lock()
    state = {"loaded": False}

    def ensure_deferred_routes() -> None:
        if state["loaded"]:
            return
        with lock:
            if state["loaded"]:
                return
            for mod_name, prefix, tag in _DEFERRED_ROUTERS:
                mod = importlib.import_module(mod_name)
                app.include_router(mod.router, prefix=prefix, tags=[tag])
            fallback_routes = [r for r in app.router.routes if getattr(r, "name", "") == "spa_fallback"]
            if fallback_routes:
                app.router.routes = [r for r in app.router.routes if getattr(r, "name", "") != "spa_fallback"]
                app.router.routes.extend(fallback_routes)
            app.openapi_schema = None
            state["loaded"] = True

    app.state.ensure_deferred_routes = ensure_deferred_routes
    app.state.deferred_routes_loaded = lambda: state["loaded"]
    orig_openapi = app.openapi

    def _openapi_with_all_routes() -> dict[str, Any]:
        ensure_deferred_routes()
        return dict(orig_openapi())

    app.openapi = _openapi_with_all_routes  # type: ignore[method-assign]
    return ensure_deferred_routes


def _build_default_warmup_tasks() -> list[tuple[str, Any]]:
    """构建冷启动后台错峰预热任务清单（由 api 装配层注入给 startup_warmup）。"""

    def _warm_plans() -> object:
        from api.routes.industry.plans import list_plans

        return list_plans(status="全部", category="")

    def _warm_query_dashboard() -> object:
        from api.routes.query.dashboard import get_dashboard

        return get_dashboard(range_key="month", corp_wallet=None)

    def _warm_pulse_macro() -> object:
        from api.routes.pulse.macro_mer import pulse_macro

        return pulse_macro(
            region_id=10000002,
            include_components=False,
            sort_by="chg_7d",
            sort_desc=True,
        )

    def _warm_pulse_plex() -> object:
        from api.routes.pulse.plex_sp import pulse_plex

        return pulse_plex(
            region_id=10000002,
            days=365,
            remap_mode="mapped",
            implant_bonus=4,
            biology_level=5,
            sp_tier="5to50m",
            accounting_level=5,
            broker_level=5,
            monthly_plex=500.0,
            use_accounting_tax=True,
        )

    def _warm_pulse_lp() -> object:
        from api.routes.pulse.lp_store import pulse_lp

        return pulse_lp(
            region_id=10000002,
            limit=200,
            faction="",
            corp_id=0,
            q="",
            price_basis="sell",
            offer_type="all",
            min_daily_isk=0.0,
            min_liquidity=0.0,
            min_profit=-1e18,
            sort_by="isk_per_lp",
            fav_only=False,
            favorite_corps="",
            accounting_level=5,
            broker_level=5,
            solar_system_id=None,
        )

    return [
        ("/api/industry/plans", _warm_plans),
        ("/api/query/dashboard", _warm_query_dashboard),
        ("/api/pulse/macro", _warm_pulse_macro),
        ("/api/pulse/plex", _warm_pulse_plex),
        ("/api/pulse/lp", _warm_pulse_lp),
    ]


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    import anyio

    anyio.to_thread.current_default_thread_limiter().total_tokens = 40
    events.get_broadcaster().ensure_wired()
    get_scheduler().start()
    ensure_deferred = getattr(app.state, "ensure_deferred_routes", None)
    if callable(ensure_deferred):
        threading.Thread(target=ensure_deferred, daemon=True, name="eve-deferred-routes").start()
    from services.infra.startup_warmup import register_warmup_tasks, start_background_warmup

    register_warmup_tasks(_build_default_warmup_tasks())
    start_background_warmup()
    try:
        yield
    finally:
        events.get_broadcaster().shutdown()
        get_scheduler().stop(timeout=0.5)


def create_app(
    *,
    web_dist: str | Path | None = None,
    app_token: str | None = None,
) -> FastAPI:
    """创建并配置应用；传入 app_token 时保护本地 API，健康检查、图标与静态前端无需令牌。"""
    app = FastAPI(
        title="EVE Online 商人助手 API",
        version=__version__,
        description="面向 React 19 + Electron 桌面壳的极薄本地 Web API，直接复用纯 Python services/ 层。",
        lifespan=_lifespan,
    )
    ensure_deferred = _attach_deferred_loader(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"^(https?://(127\.0\.0\.1|localhost)(:\d+)?|app://eve)$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def _guard_and_load_routes(request: Request, call_next: Any) -> Any:
        if request.method == "OPTIONS":
            return await call_next(request)
        path = request.url.path
        if app_token and path.startswith("/api/"):
            raw_host = (request.headers.get("host") or "").strip().lower()
            if raw_host:
                if raw_host.startswith("["):
                    host_name = raw_host[1:].split("]", 1)[0]
                elif ":" in raw_host:
                    host_name = raw_host.rsplit(":", 1)[0]
                else:
                    host_name = raw_host
                is_testclient_host = (
                    host_name == "testserver" and request.client is not None and request.client.host == "testclient"
                )
                if host_name not in _LOOPBACK_HOSTS and not is_testclient_host:
                    return JSONResponse(status_code=403, content={"detail": "非法的 Host 请求头"})
        if (
            app_token
            and path.startswith("/api/")
            and path not in {"/api/health"}
            and not path.startswith("/api/icons/")
        ):
            supplied = request.headers.get("X-App-Token")
            if not supplied and path == "/api/events/stream":
                supplied = request.query_params.get("token")
            if not supplied or not secrets.compare_digest(supplied, app_token):
                return JSONResponse(status_code=403, content={"detail": "无效或缺少 X-App-Token"})
        if (
            path.startswith("/api/")
            and path not in {"/api/health", "/api/system/shutdown"}
            and not path.startswith("/api/icons/")
        ):
            from services.infra.startup_warmup import mark_foreground_activity

            mark_foreground_activity()
        if (
            not app.state.deferred_routes_loaded()
            and path.startswith("/api/")
            and not any(path == p or path.startswith(p) for p in _EAGER_API_PREFIXES)
        ):
            await asyncio.to_thread(ensure_deferred)
        return await call_next(request)

    app.include_router(events.router, prefix="/api/events", tags=["events"])
    app.include_router(system.router, prefix="/api/system", tags=["system"])
    app.include_router(pulse.router, prefix="/api/pulse", tags=["pulse"])
    from api.routes import financial_ledger, market_sources

    app.include_router(market_sources.router, prefix="/api/market-sources", tags=["market-sources"])
    app.include_router(financial_ledger.router, prefix="/api/financial", tags=["financial"])

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "service": "eve-industrial-assistant"}

    icon_root = Path(ICON_DIR).resolve()

    @app.get("/api/icons/{type_id}.png")
    def get_item_icon(type_id: str) -> FileResponse:
        if not type_id.isdigit() or int(type_id) <= 0:
            raise HTTPException(status_code=404, detail="无效的物品 type_id")
        from core.paths import icon_cache_dir
        from services.infra.icon_seed_bootstrap import resolve_cached_icon_path

        cur_root = Path(icon_cache_dir()).resolve()
        icon_path = resolve_cached_icon_path(int(type_id), icon_root=cur_root)
        if icon_path is None and cur_root != icon_root:
            icon_path = resolve_cached_icon_path(int(type_id), icon_root=icon_root)
        if icon_path is None:
            raise HTTPException(status_code=404, detail="图标不存在")
        return FileResponse(
            path=str(icon_path),
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    dist_dir = Path(web_dist) if web_dist is not None else _DEFAULT_WEB_DIST
    if dist_dir.exists() and (dist_dir / "index.html").exists():
        dist_root = dist_dir.resolve()
        assets_dir = dist_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        def spa_fallback(full_path: str) -> Any:
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail=f"API 路径不存在: /{full_path}")
            target = (dist_dir / full_path).resolve()
            if not target.is_relative_to(dist_root):
                raise HTTPException(status_code=404, detail=f"资源不存在: /{full_path}")
            if full_path and target.is_file() and target != dist_root / "index.html":
                return FileResponse(str(target))
            return HTMLResponse(
                content=_render_themed_index_html(dist_root / "index.html"),
                headers={"Cache-Control": "no-store"},
            )

    return app


_cached_app: FastAPI | None = None


def __getattr__(name: str) -> Any:
    """按需创建并缓存默认 FastAPI 实例，避免 api/server.py 导入期重复实例化。"""
    global _cached_app
    if name == "app":
        if _cached_app is None:
            _cached_app = create_app()
        return _cached_app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
