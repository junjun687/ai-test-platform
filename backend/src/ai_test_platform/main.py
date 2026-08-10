"""Application factory and ASGI entry point.

This module keeps startup wiring intentionally small: configuration is loaded
once, process-wide objects are attached to ``app.state``, and feature routers
are mounted below the configured API prefix.
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import FastAPI
from uvicorn import run as uvicorn_run

from ai_test_platform.api.auth import AuthMiddleware
from ai_test_platform.api.router import api_router
from ai_test_platform.api.v1.health import router as health_router
from ai_test_platform.infrastructure.db.base import PROJECT_FIXED_NOW_ENV
from ai_test_platform.infrastructure.db.session import create_db_engine, create_session_factory
from ai_test_platform.settings import Settings, get_settings
from ai_test_platform.workers.supervisor import EmbeddedWorkerSupervisor


def create_app(settings: Settings | None = None) -> FastAPI:
    """装配 FastAPI 应用、路由、中间件和运行态依赖，供真实服务和测试共同启动。"""
    settings = settings or get_settings()
    if settings.project_fixed_now:
        os.environ[PROJECT_FIXED_NOW_ENV] = settings.project_fixed_now

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        supervisor: EmbeddedWorkerSupervisor | None = None
        session_factory = getattr(application.state, "session_factory", None)
        if settings.embedded_worker_enabled and session_factory is not None:
            supervisor = EmbeddedWorkerSupervisor(session_factory, settings)
            application.state.worker_supervisor = supervisor
            supervisor.start()
        try:
            yield
        finally:
            if supervisor is not None:
                supervisor.stop()

    app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan)

    # FastAPI dependencies read these state values instead of reloading
    # settings or rebuilding database objects on every request.
    app.state.settings = settings
    app.state.engine = create_db_engine(settings.database_url)
    app.state.session_factory = create_session_factory(
        app.state.engine,
        default_tenant_id=settings.auth_default_tenant_id,
        settings=settings,
    )
    app.state.worker_supervisor = None

    # AuthMiddleware always attaches an ActorContext. When auth is disabled the
    # context falls back to an anonymous actor under the default tenant.
    app.add_middleware(AuthMiddleware, settings=settings)

    # Health endpoints are exposed both outside and inside the versioned prefix;
    # product APIs live under settings.api_prefix.
    app.include_router(health_router)
    app.include_router(api_router, prefix=settings.api_prefix)
    return app


app = create_app()


def main() -> None:
    """解析命令行参数并串联平台模块主流程，异常时以非零退出码暴露给调用方。"""
    settings = get_settings()
    # The CLI entry point is for local development. Production should run the
    # module-level ``app`` with the process manager of choice.
    uvicorn_run(
        "ai_test_platform.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
    )
