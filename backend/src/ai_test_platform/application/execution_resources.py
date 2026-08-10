"""Execution environment and data bundle application services."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext
from ai_test_platform.api.schemas import (
    DataBundleCreate,
    DataBundleRead,
    EnvProfileCreate,
    EnvProfileRead,
)
from ai_test_platform.application.audit import record_audit_event
from ai_test_platform.domain.enums import AuditOutcome
from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.infrastructure.db.models.test_case import DataBundle, EnvProfile


def _make_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12].upper()}"


def _apply_pagination(query: Any, *, offset: int = 0, limit: int = 100) -> Any:
    if offset:
        query = query.offset(max(offset, 0))
    return query.limit(limit)


def serialize_env_profile(env_profile: EnvProfile) -> EnvProfileRead:
    """把数据库中的环境变量配置档记录转换为 API 响应结构，并补齐派生字段、脱敏字段和时间字段。"""
    return EnvProfileRead(
        id=env_profile.id,
        env_id=env_profile.env_id,
        name=env_profile.name,
        base_url=env_profile.base_url,
        app_type=env_profile.app_type,
        executor=env_profile.executor,
        browser=env_profile.browser_json,
        evidence=env_profile.evidence_json,
        secrets=env_profile.secrets_json,
        health_checks=env_profile.health_checks_json,
        risk_policy=env_profile.risk_policy_json,
        created_at=env_profile.created_at,
        updated_at=env_profile.updated_at,
        deleted_at=env_profile.deleted_at,
        row_version=env_profile.row_version,
    )


def serialize_data_bundle(data_bundle: DataBundle) -> DataBundleRead:
    """把数据库中的数据包记录转换为 API 响应结构，并补齐派生字段、脱敏字段和时间字段。"""
    return DataBundleRead(
        id=data_bundle.id,
        data_bundle_id=data_bundle.data_bundle_id,
        scope=data_bundle.scope,
        data_type=data_bundle.data_type,
        values=data_bundle.values_json,
        files=data_bundle.files_json,
        setup=data_bundle.setup_json,
        teardown=data_bundle.teardown_json,
        isolation=data_bundle.isolation_json,
        status=data_bundle.status,
        created_at=data_bundle.created_at,
        updated_at=data_bundle.updated_at,
        deleted_at=data_bundle.deleted_at,
        row_version=data_bundle.row_version,
    )


def _env_profile_columns(payload: EnvProfileCreate) -> dict[str, Any]:
    """列出环境配置档允许搜索和排序的数据库列。"""
    return {
        "name": payload.name,
        "base_url": payload.base_url,
        "app_type": payload.app_type,
        "executor": payload.executor.value,
        "browser_json": payload.browser.model_dump(mode="json"),
        "evidence_json": payload.evidence.model_dump(mode="json"),
        "secrets_json": payload.secrets,
        "health_checks_json": [health_check.model_dump(mode="json") for health_check in payload.health_checks],
        "risk_policy_json": payload.risk_policy.model_dump(mode="json"),
        "allow_write": payload.risk_policy.allow_write,
        "allow_delete": payload.risk_policy.allow_delete,
        "allow_payment": payload.risk_policy.allow_payment,
        "allow_production": payload.risk_policy.allow_production,
        "payload_json": payload.model_dump(mode="json"),
    }


def _data_bundle_columns(payload: DataBundleCreate) -> dict[str, Any]:
    """列出数据包允许搜索和排序的数据库列。"""
    return {
        "scope": payload.scope,
        "data_type": payload.data_type,
        "values_json": payload.values,
        "files_json": payload.files,
        "setup_json": payload.setup.model_dump(mode="json"),
        "teardown_json": payload.teardown.model_dump(mode="json"),
        "isolation_json": payload.isolation.model_dump(mode="json"),
        "status": payload.status,
        "payload_json": payload.model_dump(mode="json"),
    }


def load_env_profile(session: Session, env_id: str, *, include_deleted: bool = False) -> EnvProfile:
    """从数据库、配置或文件中加载环境变量配置档，并把缺失情况转换成调用方可处理的结果。"""
    query = select(EnvProfile).where(EnvProfile.env_id == env_id)
    if not include_deleted:
        query = query.where(EnvProfile.deleted_at.is_(None))
    record = session.scalar(query)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"env profile {env_id!r} not found")
    return record


def load_data_bundle(session: Session, data_bundle_id: str, *, include_deleted: bool = False) -> DataBundle:
    """从数据库、配置或文件中加载数据包，并把缺失情况转换成调用方可处理的结果。"""
    query = select(DataBundle).where(DataBundle.data_bundle_id == data_bundle_id)
    if not include_deleted:
        query = query.where(DataBundle.deleted_at.is_(None))
    record = session.scalar(query)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"data bundle {data_bundle_id!r} not found")
    return record


def list_env_profiles(
    session: Session,
    *,
    app_type: str | None = None,
    executor: str | None = None,
    include_deleted: bool = False,
    offset: int = 0,
    limit: int = 100,
) -> list[EnvProfileRead]:
    """按筛选条件和分页参数查询环境变量配置档列表，返回给 API 层或前端列表页使用。"""
    query = select(EnvProfile)
    if not include_deleted:
        query = query.where(EnvProfile.deleted_at.is_(None))
    if app_type is not None:
        query = query.where(EnvProfile.app_type == app_type)
    if executor is not None:
        query = query.where(EnvProfile.executor == executor)
    query = _apply_pagination(query.order_by(EnvProfile.created_at.desc(), EnvProfile.env_id.asc()), offset=offset, limit=limit)
    return [serialize_env_profile(env_profile) for env_profile in session.scalars(query)]


def create_env_profile(session: Session, payload: EnvProfileCreate, actor: ActorContext) -> EnvProfileRead:
    """校验输入和依赖关系后创建环境变量配置档记录，并准备审计、后台命令或返回值。"""
    env_id = (payload.env_id or _make_id("ENV")).strip()
    if not env_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="env_id cannot be empty")
    existing = session.scalar(select(EnvProfile.id).where(EnvProfile.env_id == env_id))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"env profile {env_id!r} already exists")

    record = EnvProfile(
        env_id=env_id,
        **_env_profile_columns(payload),
    )
    session.add(record)
    session.flush()

    record_audit_event(
        session,
        trace_id=_make_id("TRACE"),
        actor=actor.actor,
        action="env_profile_created",
        resource_type="env_profile",
        resource_id=record.env_id,
        outcome=AuditOutcome.SUCCESS,
        details={"env_id": record.env_id, "app_type": record.app_type, "executor": record.executor},
    )
    return serialize_env_profile(record)


def get_env_profile(session: Session, env_id: str) -> EnvProfileRead:
    """按标识读取环境变量配置档记录；缺失时保持调用方约定的错误或空值语义。"""
    return serialize_env_profile(load_env_profile(session, env_id))


def update_env_profile(session: Session, env_id: str, payload: EnvProfileCreate, actor: ActorContext) -> EnvProfileRead:
    """把请求中的变更应用到环境变量配置档记录，保留未传字段并返回最新状态。"""
    if payload.env_id is not None and payload.env_id != env_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="path env_id does not match payload env_id")
    record = load_env_profile(session, env_id)
    for key, value in _env_profile_columns(payload).items():
        setattr(record, key, value)
    record.row_version += 1
    session.flush()

    record_audit_event(
        session,
        trace_id=_make_id("TRACE"),
        actor=actor.actor,
        action="env_profile_updated",
        resource_type="env_profile",
        resource_id=record.env_id,
        outcome=AuditOutcome.SUCCESS,
        details={"env_id": record.env_id, "row_version": record.row_version},
    )
    return serialize_env_profile(record)


def delete_env_profile(session: Session, env_id: str, actor: ActorContext) -> EnvProfileRead:
    """将环境变量配置档标记为删除、归档或失效，并保留审计可追踪的状态变化。"""
    record = load_env_profile(session, env_id)
    record.deleted_at = utcnow()
    record.row_version += 1
    session.flush()

    record_audit_event(
        session,
        trace_id=_make_id("TRACE"),
        actor=actor.actor,
        action="env_profile_deleted",
        resource_type="env_profile",
        resource_id=record.env_id,
        outcome=AuditOutcome.SUCCESS,
        details={"env_id": record.env_id, "row_version": record.row_version},
    )
    return serialize_env_profile(record)


def list_data_bundles(
    session: Session,
    *,
    scope: str | None = None,
    data_type: str | None = None,
    status_value: str | None = None,
    include_deleted: bool = False,
    offset: int = 0,
    limit: int = 100,
) -> list[DataBundleRead]:
    """按筛选条件和分页参数查询数据包列表，返回给 API 层或前端列表页使用。"""
    query = select(DataBundle)
    if not include_deleted:
        query = query.where(DataBundle.deleted_at.is_(None))
    if scope is not None:
        query = query.where(DataBundle.scope == scope)
    if data_type is not None:
        query = query.where(DataBundle.data_type == data_type)
    if status_value is not None:
        query = query.where(DataBundle.status == status_value)
    query = _apply_pagination(query.order_by(DataBundle.created_at.desc(), DataBundle.data_bundle_id.asc()), offset=offset, limit=limit)
    return [serialize_data_bundle(data_bundle) for data_bundle in session.scalars(query)]


def create_data_bundle(session: Session, payload: DataBundleCreate, actor: ActorContext) -> DataBundleRead:
    """校验输入和依赖关系后创建数据包记录，并准备审计、后台命令或返回值。"""
    data_bundle_id = (payload.data_bundle_id or _make_id("DATA")).strip()
    if not data_bundle_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="data_bundle_id cannot be empty")
    existing = session.scalar(select(DataBundle.id).where(DataBundle.data_bundle_id == data_bundle_id))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"data bundle {data_bundle_id!r} already exists",
        )

    record = DataBundle(
        data_bundle_id=data_bundle_id,
        **_data_bundle_columns(payload),
    )
    session.add(record)
    session.flush()

    record_audit_event(
        session,
        trace_id=_make_id("TRACE"),
        actor=actor.actor,
        action="data_bundle_created",
        resource_type="data_bundle",
        resource_id=record.data_bundle_id,
        outcome=AuditOutcome.SUCCESS,
        details={"data_bundle_id": record.data_bundle_id, "scope": record.scope, "data_type": record.data_type},
    )
    return serialize_data_bundle(record)


def get_data_bundle(session: Session, data_bundle_id: str) -> DataBundleRead:
    """按标识读取数据包记录；缺失时保持调用方约定的错误或空值语义。"""
    return serialize_data_bundle(load_data_bundle(session, data_bundle_id))


def update_data_bundle(session: Session, data_bundle_id: str, payload: DataBundleCreate, actor: ActorContext) -> DataBundleRead:
    """把请求中的变更应用到数据包记录，保留未传字段并返回最新状态。"""
    if payload.data_bundle_id is not None and payload.data_bundle_id != data_bundle_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="path data_bundle_id does not match payload data_bundle_id",
        )
    record = load_data_bundle(session, data_bundle_id)
    for key, value in _data_bundle_columns(payload).items():
        setattr(record, key, value)
    record.row_version += 1
    session.flush()

    record_audit_event(
        session,
        trace_id=_make_id("TRACE"),
        actor=actor.actor,
        action="data_bundle_updated",
        resource_type="data_bundle",
        resource_id=record.data_bundle_id,
        outcome=AuditOutcome.SUCCESS,
        details={"data_bundle_id": record.data_bundle_id, "row_version": record.row_version},
    )
    return serialize_data_bundle(record)


def delete_data_bundle(session: Session, data_bundle_id: str, actor: ActorContext) -> DataBundleRead:
    """将数据包标记为删除、归档或失效，并保留审计可追踪的状态变化。"""
    record = load_data_bundle(session, data_bundle_id)
    record.deleted_at = utcnow()
    record.row_version += 1
    session.flush()

    record_audit_event(
        session,
        trace_id=_make_id("TRACE"),
        actor=actor.actor,
        action="data_bundle_deleted",
        resource_type="data_bundle",
        resource_id=record.data_bundle_id,
        outcome=AuditOutcome.SUCCESS,
        details={"data_bundle_id": record.data_bundle_id, "row_version": record.row_version},
    )
    return serialize_data_bundle(record)
