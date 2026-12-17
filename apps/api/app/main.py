from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.core.auth import CurrentUser, require_user
from app.core.config import get_settings
from app.core.db import create_db_pool
from app.core.redis_client import create_arq_pool, create_redis_client
from app.routers import campaigns, contacts, settings as settings_router, templates, webhooks
from app.services.meta_client import MetaCloudClient


@asynccontextmanager
async def lifespan(app: FastAPI):
    cfg = get_settings()
    app.state.settings = cfg
    app.state.db_pool = await create_db_pool(cfg.database_url)
    app.state.redis_client = await create_redis_client(cfg.redis_url)
    app.state.arq_pool = await create_arq_pool(cfg.redis_url)
    app.state.meta_client = MetaCloudClient(cfg)

    try:
        yield
    finally:
        if app.state.meta_client:
            await app.state.meta_client.close()
        if app.state.arq_pool:
            await app.state.arq_pool.aclose()
        if app.state.redis_client:
            await app.state.redis_client.aclose()
        if app.state.db_pool:
            await app.state.db_pool.close()


def create_app() -> FastAPI:
    cfg = get_settings()
    app = FastAPI(
        title="Kachan CRM Mandato API",
        version="1.0.0",
        description="Motor de importação 50k, disparo cadenciado e webhooks WhatsApp Cloud API",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list or ["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health", tags=["Saúde"])
    async def health(request: Request):
        redis_ok = False
        redis_client = getattr(request.app.state, "redis_client", None)
        if redis_client is not None:
            try:
                await redis_client.ping()
                redis_ok = True
            except Exception:
                redis_ok = False

        db_ok = False
        db_pool = getattr(request.app.state, "db_pool", None)
        if db_pool is not None:
            try:
                async with db_pool.acquire() as conn:
                    await conn.fetchval("SELECT 1")
                db_ok = True
            except Exception:
                db_ok = False

        return {
            "status": "ok",
            "redis": "connected" if redis_ok else "disconnected",
            "database": "connected" if db_ok else "disconnected",
            "dry_run_mode": cfg.dry_run_mode,
        }

    @app.get("/me", tags=["Auth"])
    async def me(user: CurrentUser = Depends(require_user)):
        return {"id": user.id, "role": user.role, "email": user.email}

    app.include_router(contacts.router)
    app.include_router(templates.router)
    app.include_router(campaigns.router)
    app.include_router(webhooks.router)
    app.include_router(settings_router.router)
    return app


app = create_app()
