from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext, get_session, require_roles
from ai_test_platform.api.schemas import DataBundleCreate, DataBundleRead
from ai_test_platform.application.services import (
    create_data_bundle,
    delete_data_bundle,
    get_data_bundle,
    list_data_bundles,
    update_data_bundle,
)


router = APIRouter()


@router.get("", response_model=list[DataBundleRead])
def list_data_bundles_endpoint(
    scope: str | None = Query(default=None),
    data_type: str | None = Query(default=None),
    status_value: str | None = Query(default=None, alias="status"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    session: Session = Depends(get_session),
) -> list[DataBundleRead]:
    """响应 GET /，按查询参数分页返回数据包列表。"""
    return list_data_bundles(
        session,
        scope=scope,
        data_type=data_type,
        status_value=status_value,
        offset=offset,
        limit=limit,
    )


@router.post("", response_model=DataBundleRead, status_code=status.HTTP_201_CREATED)
def create_data_bundle_endpoint(
    payload: DataBundleCreate,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("admin")),
) -> DataBundleRead:
    """响应 POST /，校验请求体后创建或更新数据包并提交事务。"""
    result = create_data_bundle(session, payload, actor)
    session.commit()
    return result


@router.get("/{data_bundle_id}", response_model=DataBundleRead)
def get_data_bundle_endpoint(
    data_bundle_id: str,
    session: Session = Depends(get_session),
) -> DataBundleRead:
    """响应 GET /{data_bundle_id}，读取指定数据包并保持不存在时的 404 语义。"""
    return get_data_bundle(session, data_bundle_id)


@router.put("/{data_bundle_id}", response_model=DataBundleRead)
def update_data_bundle_endpoint(
    data_bundle_id: str,
    payload: DataBundleCreate,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("admin")),
) -> DataBundleRead:
    """响应 PUT /{data_bundle_id}，应用请求体中的变更并返回更新后的数据包。"""
    result = update_data_bundle(session, data_bundle_id, payload, actor)
    session.commit()
    return result


@router.delete("/{data_bundle_id}", response_model=DataBundleRead)
def delete_data_bundle_endpoint(
    data_bundle_id: str,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("admin")),
) -> DataBundleRead:
    """响应 DELETE /{data_bundle_id}，执行数据包删除或失效并提交审计可追踪的事务。"""
    result = delete_data_bundle(session, data_bundle_id, actor)
    session.commit()
    return result
