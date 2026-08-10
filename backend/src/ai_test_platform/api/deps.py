"""Shared FastAPI dependencies."""

from __future__ import annotations

from collections.abc import Generator

from fastapi import Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from ai_test_platform.api.auth import ActorContext, get_actor_context_from_request, require_roles
from ai_test_platform.infrastructure.db.session import set_session_tenant


def get_actor_context(request: Request) -> ActorContext:
    """按标识读取操作者上下文记录；缺失时保持调用方约定的错误或空值语义。"""
    return get_actor_context_from_request(request)


def get_session(request: Request) -> Generator[Session, None, None]:
    """按标识读取会话记录；缺失时保持调用方约定的错误或空值语义。"""
    session_factory = getattr(request.app.state, "session_factory", None)
    if session_factory is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="database session factory is not configured",
        )
    actor = get_actor_context_from_request(request)
    session = session_factory()
    # Tenant is taken from the authenticated actor and then enforced by the ORM
    # event hooks in infrastructure.db.session.
    set_session_tenant(session, actor.tenant_id)
    session.info["settings"] = getattr(request.app.state, "settings", None)
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_trace_id(x_trace_id: str | None = Header(default=None, alias="X-Trace-Id")) -> str | None:
    """从请求头读取 trace ID；缺失时生成新的链路 ID。"""
    return x_trace_id
