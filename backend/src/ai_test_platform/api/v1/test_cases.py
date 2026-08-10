from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext, get_session, require_roles
from ai_test_platform.api.schemas import BddCompileResult, TestCaseBddCompileRequest, TestCaseCreate, TestCaseRead
from ai_test_platform.application.services import compile_test_case, create_test_case, get_test_case, list_test_cases


router = APIRouter()


@router.get("", response_model=list[TestCaseRead])
def list_test_cases_endpoint(
    case_type: str | None = Query(default=None, alias="type"),
    executor_hint: str | None = Query(default=None),
    review_status: str | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    session: Session = Depends(get_session),
) -> list[TestCaseRead]:
    """响应 GET /，按查询参数分页返回测试用例列表。"""
    return list_test_cases(
        session,
        case_type=case_type,
        executor_hint=executor_hint,
        review_status=review_status,
        offset=offset,
        limit=limit,
    )


@router.post("", response_model=TestCaseRead, status_code=status.HTTP_201_CREATED)
def create_test_case_endpoint(
    payload: TestCaseCreate,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("qa_lead")),
) -> TestCaseRead:
    """响应 POST /，校验请求体后创建或更新测试用例并提交事务。"""
    return create_test_case(session, payload, actor)


@router.get("/{case_id}", response_model=TestCaseRead)
def get_test_case_endpoint(
    case_id: str,
    version: int | None = Query(default=None, ge=1),
    session: Session = Depends(get_session),
) -> TestCaseRead:
    """响应 GET /{case_id}，读取指定测试用例并保持不存在时的 404 语义。"""
    return get_test_case(session, case_id, version)


@router.post("/{case_id}/compile", response_model=BddCompileResult)
def compile_test_case_endpoint(
    case_id: str,
    payload: TestCaseBddCompileRequest,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("qa_lead", "reviewer")),
) -> BddCompileResult:
    """响应 POST /{case_id}/compile，把请求参数交给服务层并返回测试用例结果。"""
    return compile_test_case(session, case_id, payload, actor)
