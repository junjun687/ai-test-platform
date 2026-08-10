from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext, get_session, require_roles
from ai_test_platform.api.schemas import EnvProfileCreate, EnvProfileRead, ExecutionExecutor
from ai_test_platform.application.services import (
    create_env_profile,
    delete_env_profile,
    get_env_profile,
    list_env_profiles,
    update_env_profile,
)


router = APIRouter()


@router.get("", response_model=list[EnvProfileRead])
def list_env_profiles_endpoint(
    app_type: str | None = Query(default=None),
    executor: ExecutionExecutor | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    session: Session = Depends(get_session),
) -> list[EnvProfileRead]:
    """响应 GET /，按查询参数分页返回环境变量配置档列表。"""
    return list_env_profiles(
        session,
        app_type=app_type,
        executor=executor.value if executor is not None else None,
        offset=offset,
        limit=limit,
    )


@router.post("", response_model=EnvProfileRead, status_code=status.HTTP_201_CREATED)
def create_env_profile_endpoint(
    payload: EnvProfileCreate,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("admin")),
) -> EnvProfileRead:
    """响应 POST /，校验请求体后创建或更新环境变量配置档并提交事务。"""
    result = create_env_profile(session, payload, actor)
    session.commit()
    return result


@router.get("/{env_id}", response_model=EnvProfileRead)
def get_env_profile_endpoint(
    env_id: str,
    session: Session = Depends(get_session),
) -> EnvProfileRead:
    """响应 GET /{env_id}，读取指定环境变量配置档并保持不存在时的 404 语义。"""
    return get_env_profile(session, env_id)


@router.put("/{env_id}", response_model=EnvProfileRead)
def update_env_profile_endpoint(
    env_id: str,
    payload: EnvProfileCreate,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("admin")),
) -> EnvProfileRead:
    """响应 PUT /{env_id}，应用请求体中的变更并返回更新后的环境变量配置档。"""
    result = update_env_profile(session, env_id, payload, actor)
    session.commit()
    return result


@router.delete("/{env_id}", response_model=EnvProfileRead)
def delete_env_profile_endpoint(
    env_id: str,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("admin")),
) -> EnvProfileRead:
    """响应 DELETE /{env_id}，执行环境变量配置档删除或失效并提交审计可追踪的事务。"""
    result = delete_env_profile(session, env_id, actor)
    session.commit()
    return result
