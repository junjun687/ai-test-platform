"""Code repository application services."""

from __future__ import annotations

from urllib.parse import urlparse
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext
from ai_test_platform.api.schemas import CodeRepositoryCreate, CodeRepositoryRead, CodeRepositoryUpdate
from ai_test_platform.application.audit import record_audit_event
from ai_test_platform.domain.enums import AuditOutcome
from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.infrastructure.db.models.code import CodeRepository


def _make_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12].upper()}"


def serialize_code_repository(repository: CodeRepository) -> CodeRepositoryRead:
    """把代码仓库记录转换为 API 响应，并对 remote_url 做脱敏展示。"""
    remote_url_display = redact_repository_remote_url(repository.remote_url)
    return CodeRepositoryRead(
        repo_id=repository.repo_id,
        name=repository.name,
        provider=repository.provider,
        default_branch=repository.default_branch,
        local_path=repository.local_path,
        remote_url=remote_url_display,
        remote_url_display=remote_url_display,
        remote_url_redacted=bool(repository.remote_url and remote_url_display != repository.remote_url),
        auth_secret_ref=repository.auth_secret_ref,
        status=repository.status,
        metadata=repository.metadata_json,
        created_at=repository.created_at,
        updated_at=repository.updated_at,
    )


def redact_repository_remote_url(remote_url: str | None) -> str | None:
    """脱敏仓库远端地址中的账号、token 和密码，避免前端展示泄露凭据。"""
    if not remote_url:
        return remote_url
    parsed = urlparse(remote_url)
    if parsed.username or parsed.password:
        host = parsed.hostname or ""
        if parsed.port:
            host = f"{host}:{parsed.port}"
        return parsed._replace(netloc=host).geturl()
    return remote_url


def validate_repository_remote_url(remote_url: str | None) -> None:
    """拒绝携带明文凭据或非法协议的仓库远端地址，防止误填 token 泄露。"""
    if not remote_url:
        return
    parsed = urlparse(remote_url)
    if parsed.username or parsed.password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="remote_url must not include credentials; configure auth_secret_ref instead",
        )


def load_code_repository(session: Session, repo_id: str, *, include_deleted: bool = False) -> CodeRepository:
    """按仓库 ID 读取未删除的代码仓库；不存在时抛出 404。"""
    query = select(CodeRepository).where(CodeRepository.repo_id == repo_id)
    if not include_deleted:
        query = query.where(CodeRepository.deleted_at.is_(None))
    repository = session.scalar(query)
    if repository is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"code repository {repo_id!r} not found")
    return repository


def list_code_repositories(
    session: Session,
    *,
    provider: str | None = None,
    status_value: str | None = None,
    include_deleted: bool = False,
    limit: int = 100,
) -> list[CodeRepositoryRead]:
    """按 provider、状态和分页条件查询代码仓库列表，并统一脱敏远端地址。"""
    query = select(CodeRepository)
    if not include_deleted:
        query = query.where(CodeRepository.deleted_at.is_(None))
    if provider is not None:
        query = query.where(CodeRepository.provider == provider)
    if status_value is not None:
        query = query.where(CodeRepository.status == status_value)
    query = query.order_by(CodeRepository.created_at.desc(), CodeRepository.repo_id.desc()).limit(limit)
    return [serialize_code_repository(repository) for repository in session.scalars(query)]


def create_code_repository(
    session: Session,
    payload: CodeRepositoryCreate,
    actor: ActorContext,
) -> CodeRepositoryRead:
    """校验代码仓库远端地址和 provider 后落库，并记录创建审计事件。"""
    repo_id = (payload.repo_id or _make_id("REPO")).strip()
    if not repo_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="repo_id cannot be empty")
    validate_repository_remote_url(payload.remote_url)
    existing = session.scalar(select(CodeRepository.id).where(CodeRepository.repo_id == repo_id))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"code repository {repo_id!r} already exists")

    repository = CodeRepository(
        repo_id=repo_id,
        name=payload.name,
        provider=payload.provider,
        default_branch=payload.default_branch,
        local_path=payload.local_path,
        remote_url=payload.remote_url,
        auth_secret_ref=payload.auth_secret_ref,
        status=payload.status,
        metadata_json=payload.metadata,
        payload_json={**payload.model_dump(mode="json"), "repo_id": repo_id},
    )
    session.add(repository)
    session.flush()
    record_audit_event(
        session,
        trace_id=_make_id("TRACE"),
        actor=actor.actor,
        action="code_repository_created",
        resource_type="code_repository",
        resource_id=repository.repo_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "repo_id": repository.repo_id,
            "provider": repository.provider,
            "status": repository.status,
            "has_local_path": bool(repository.local_path),
            "has_remote_url": bool(repository.remote_url),
            "has_auth_secret_ref": bool(repository.auth_secret_ref),
        },
    )
    return serialize_code_repository(repository)


def get_code_repository(session: Session, repo_id: str) -> CodeRepositoryRead:
    """读取指定代码仓库并返回脱敏后的 API 结构。"""
    return serialize_code_repository(load_code_repository(session, repo_id))


def update_code_repository(
    session: Session,
    repo_id: str,
    payload: CodeRepositoryUpdate,
    actor: ActorContext,
) -> CodeRepositoryRead:
    """更新代码仓库配置；远端地址变更时重新执行凭据泄露校验。"""
    repository = load_code_repository(session, repo_id)
    updates = payload.model_dump(mode="json", exclude_unset=True)
    if "remote_url" in updates:
        validate_repository_remote_url(updates["remote_url"])
    for field_name, value in updates.items():
        if field_name == "metadata":
            repository.metadata_json = value
        else:
            setattr(repository, field_name, value)
    repository.row_version += 1
    repository.payload_json = {
        **(repository.payload_json or {}),
        "last_update": updates,
        "updated_by": actor.actor,
        "row_version": repository.row_version,
    }
    session.flush()
    record_audit_event(
        session,
        trace_id=_make_id("TRACE"),
        actor=actor.actor,
        action="code_repository_updated",
        resource_type="code_repository",
        resource_id=repository.repo_id,
        outcome=AuditOutcome.SUCCESS,
        details={"repo_id": repository.repo_id, "updated_fields": sorted(updates), "row_version": repository.row_version},
    )
    return serialize_code_repository(repository)


def delete_code_repository(session: Session, repo_id: str, actor: ActorContext) -> CodeRepositoryRead:
    """软删除代码仓库配置，并记录操作者审计信息。"""
    repository = load_code_repository(session, repo_id)
    repository.deleted_at = utcnow()
    repository.status = "archived"
    repository.row_version += 1
    session.flush()
    record_audit_event(
        session,
        trace_id=_make_id("TRACE"),
        actor=actor.actor,
        action="code_repository_deleted",
        resource_type="code_repository",
        resource_id=repository.repo_id,
        outcome=AuditOutcome.SUCCESS,
        details={"repo_id": repository.repo_id, "row_version": repository.row_version},
    )
    return serialize_code_repository(repository)
