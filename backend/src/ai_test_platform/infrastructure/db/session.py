"""Database engine/session helpers.

Tenant scoping is enforced at the SQLAlchemy session layer: reads are filtered
by the actor tenant, and new tenant-aware rows are stamped before flush.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker, with_loader_criteria
from sqlalchemy.pool import StaticPool

from ai_test_platform.infrastructure.db.base import TenantScopedMixin


def create_db_engine(database_url: str | None) -> Engine | None:
    """校验输入和依赖关系后创建数据库引擎记录，并准备审计、后台命令或返回值。"""
    if not database_url:
        return None

    engine_kwargs: dict[str, object] = {"future": True, "pool_pre_ping": True}
    if database_url.startswith("sqlite://"):
        # SQLite is used heavily in local development and tests; these options
        # keep in-memory databases shared across sessions and threads.
        engine_kwargs["connect_args"] = {"check_same_thread": False}
        if database_url.endswith(":memory:") or database_url.endswith("memory:"):
            engine_kwargs["poolclass"] = StaticPool

    return create_engine(database_url, **engine_kwargs)


def create_session_factory(
    engine: Engine | None,
    *,
    default_tenant_id: str = "default",
    settings: Any | None = None,
) -> sessionmaker[Session] | None:
    """校验输入和依赖关系后创建会话 factory记录，并准备审计、后台命令或返回值。"""
    if engine is None:
        return None
    session_info: dict[str, object] = {"default_tenant_id": default_tenant_id}
    if settings is not None:
        session_info["settings"] = settings
    return sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
        future=True,
        info=session_info,
    )


def set_session_tenant(session: Session, tenant_id: str | None) -> None:
    """封装平台模块中的集合 session 租户辅助计算，统一空值、类型和返回结构。"""
    if tenant_id:
        session.info["tenant_id"] = tenant_id
    else:
        session.info.pop("tenant_id", None)


def _session_tenant_id(session: Session) -> str | None:
    """从上下文中提取或生成session 租户 ID，用于记录关联、去重或外部回写。"""
    tenant_id = session.info.get("tenant_id")
    if tenant_id:
        return str(tenant_id)
    return None


def _effective_tenant_id(session: Session) -> str | None:
    """从上下文中提取或生成effective 租户 ID，用于记录关联、去重或外部回写。"""
    tenant_id = _session_tenant_id(session)
    if tenant_id:
        return tenant_id
    default_tenant_id = session.info.get("default_tenant_id")
    return str(default_tenant_id) if default_tenant_id else None


@event.listens_for(Session, "do_orm_execute")
def _apply_tenant_criteria(execute_state: Any) -> None:
    # Apply tenant filters to all ORM SELECTs that involve TenantScopedMixin.
    # This keeps service functions from having to repeat tenant predicates.
    """把租户 criteria应用到目标记录、工作树或配置文件，并返回执行结果。"""
    if not execute_state.is_select:
        return
    tenant_id = _session_tenant_id(execute_state.session)
    if not tenant_id:
        return
    execute_state.statement = execute_state.statement.options(
        with_loader_criteria(
            TenantScopedMixin,
            lambda cls: cls.tenant_id == tenant_id,
            include_aliases=True,
        )
    )


@event.listens_for(Session, "before_flush")
def _stamp_tenant_id(session: Session, flush_context: Any, instances: Any) -> None:
    # New tenant-scoped rows inherit the effective tenant. Explicit mismatches
    # are rejected to avoid cross-tenant writes through crafted payloads.
    """从上下文中提取或生成stamp 租户 ID，用于记录关联、去重或外部回写。"""
    tenant_id = _effective_tenant_id(session)
    if not tenant_id:
        return
    for obj in session.new:
        if not hasattr(obj, "tenant_id"):
            continue
        current = getattr(obj, "tenant_id", None)
        if current in (None, ""):
            setattr(obj, "tenant_id", tenant_id)
        elif str(current) != tenant_id:
            raise ValueError(f"tenant mismatch for {type(obj).__name__}: {current!r} != {tenant_id!r}")


def session_scope(factory: sessionmaker[Session] | None) -> Iterator[Session]:
    """封装平台模块中的sessionscope辅助计算，统一空值、类型和返回结构。"""
    if factory is None:
        raise RuntimeError("database session factory is not configured")
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
