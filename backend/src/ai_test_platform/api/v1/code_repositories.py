from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext, get_session, require_roles
from ai_test_platform.api.schemas import CodeRepositoryCreate, CodeRepositoryProvider, CodeRepositoryRead, CodeRepositoryUpdate
from ai_test_platform.application.services import (
    create_code_repository,
    delete_code_repository,
    get_code_repository,
    list_code_repositories,
    update_code_repository,
)


router = APIRouter()


@router.get("", response_model=list[CodeRepositoryRead])
def list_code_repositories_endpoint(
    provider: CodeRepositoryProvider | None = Query(default=None),
    status_value: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=500),
    session: Session = Depends(get_session),
) -> list[CodeRepositoryRead]:
    """响应代码仓库列表查询，按 provider、状态和分页参数返回脱敏后的仓库信息。"""
    return list_code_repositories(
        session,
        provider=provider,
        status_value=status_value,
        limit=limit,
    )


@router.post("", response_model=CodeRepositoryRead, status_code=status.HTTP_201_CREATED)
def create_code_repository_endpoint(
    payload: CodeRepositoryCreate,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("admin")),
) -> CodeRepositoryRead:
    """响应代码仓库创建请求，校验远端地址脱敏规则后写入仓库配置。"""
    return create_code_repository(session, payload, actor)


@router.get("/{repo_id}", response_model=CodeRepositoryRead)
def get_code_repository_endpoint(
    repo_id: str,
    session: Session = Depends(get_session),
) -> CodeRepositoryRead:
    """响应代码仓库详情查询，返回指定仓库的脱敏远端地址和集成配置。"""
    return get_code_repository(session, repo_id)


@router.patch("/{repo_id}", response_model=CodeRepositoryRead)
def update_code_repository_endpoint(
    repo_id: str,
    payload: CodeRepositoryUpdate,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("admin")),
) -> CodeRepositoryRead:
    """响应代码仓库更新请求，局部修改 provider、远端地址、分支或凭据引用。"""
    return update_code_repository(session, repo_id, payload, actor)


@router.delete("/{repo_id}", response_model=CodeRepositoryRead)
def delete_code_repository_endpoint(
    repo_id: str,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("admin")),
) -> CodeRepositoryRead:
    """响应代码仓库删除请求，将仓库配置标记失效并保留审计记录。"""
    return delete_code_repository(session, repo_id, actor)
