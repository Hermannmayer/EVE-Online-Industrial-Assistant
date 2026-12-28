"""FastAPI 应用装配：注册 REST 路由、全局 SSE、后台调度器与静态 Web 前端托管。"""

from __future__ import annotations

import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from api import events
from api.routes import ai, contract_trade, estimate, industry, inventory, market, pulse, query, system
from api.scheduler import get_scheduler
from core.paths import ICON_DIR
from services.infra.user_settings import load_settings

_VALID_ACCENTS = {"orange", "green", "blue", "crimson"}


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


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    import anyio

    anyio.to_thread.current_default_thread_limiter().total_tokens = 40
    events.get_broadcaster().ensure_wired()
    get_scheduler().start()
    from services.infra.startup_warmup import start_background_warmup

    start_background_warmup()
    try:
        yield
    finally:
        get_scheduler().stop()
        events.get_broadcaster().shutdown()


def create_app(
    *,
    web_dist: str | Path | None = None,
    app_token: str | None = None,
) -> FastAPI:
    """创建并配置应用；传入 app_token 时保护本地 API，健康检查、图标与静态前端无需令牌。"""
    app = FastAPI(
        title="EVE Online 工业助手 API",
        version="2.0.0",
        description="面向 React 19 + Electron 桌面壳的极薄本地 Web API，直接复用纯 Python services/ 层。",
        lifespan=_lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"^https?://(127\.0\.0\.1|localhost)(:\d+)?$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    if app_token:

        @app.middleware("http")
        async def _require_app_token(request: Request, call_next: Any) -> Any:
            if request.method == "OPTIONS":
                return await call_next(request)
            path = request.url.path
            if path.startswith("/api/") and path not in {"/api/health"} and not path.startswith("/api/icons/"):
                supplied = request.headers.get("X-App-Token")
                if not supplied and path == "/api/events/stream":
                    supplied = request.query_params.get("token")
                if not supplied or not secrets.compare_digest(supplied, app_token):
                    return JSONResponse(status_code=403, content={"detail": "无效或缺少 X-App-Token"})
            return await call_next(request)

    app.include_router(events.router, prefix="/api/events", tags=["events"])
    app.include_router(system.router, prefix="/api/system", tags=["system"])
    app.include_router(query.router, prefix="/api/query", tags=["query"])
    app.include_router(estimate.router, prefix="/api/estimate", tags=["estimate"])
    app.include_router(inventory.router, prefix="/api/inventory", tags=["inventory"])
    app.include_router(industry.router, prefix="/api/industry", tags=["industry"])
    app.include_router(market.router, prefix="/api/market", tags=["market"])
    app.include_router(contract_trade.router, prefix="/api/commerce", tags=["commerce"])
    app.include_router(pulse.router, prefix="/api/pulse", tags=["pulse"])
    app.include_router(ai.router, prefix="/api/ai", tags=["ai"])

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


app = create_app()
