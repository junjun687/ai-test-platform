from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext, get_session, require_roles
from ai_test_platform.api.schemas import (
    ExecutionRunBatchCreateResult,
    TestSuiteCreate,
    TestSuiteDispatchRequest,
    TestSuitePreflightRead,
    TestSuiteRead,
    TestSuiteUpdate,
    WorkerCommandCreate,
)
from ai_test_platform.application.services import (
    attach_worker_command_to_execution_batch,
    create_test_suite,
    create_worker_command,
    delete_test_suite,
    dispatch_test_suite,
    get_test_suite,
    list_test_suites,
    preflight_test_suite,
    update_test_suite,
)
from ai_test_platform.workers.execution import process_worker_command


router = APIRouter()


@router.get("", response_model=list[TestSuiteRead])
def list_test_suites_endpoint(
    status_value: str | None = Query(default=None, alias="status"),
    owner: str | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    session: Session = Depends(get_session),
) -> list[TestSuiteRead]:
    """响应 GET /，按查询参数分页返回测试套件列表。"""
    return list_test_suites(session, status_value=status_value, owner=owner, offset=offset, limit=limit)


@router.post("", response_model=TestSuiteRead, status_code=status.HTTP_201_CREATED)
def create_test_suite_endpoint(
    payload: TestSuiteCreate,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("qa_lead")),
) -> TestSuiteRead:
    """响应 POST /，校验请求体后创建或更新测试套件并提交事务。"""
    return create_test_suite(session, payload, actor)


@router.get("/{suite_id}", response_model=TestSuiteRead)
def get_test_suite_endpoint(
    suite_id: str,
    session: Session = Depends(get_session),
) -> TestSuiteRead:
    """响应 GET /{suite_id}，读取指定测试套件并保持不存在时的 404 语义。"""
    return get_test_suite(session, suite_id)


@router.put("/{suite_id}", response_model=TestSuiteRead)
def update_test_suite_endpoint(
    suite_id: str,
    payload: TestSuiteUpdate,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("qa_lead")),
) -> TestSuiteRead:
    """响应 PUT /{suite_id}，应用请求体中的变更并返回更新后的测试套件。"""
    return update_test_suite(session, suite_id, payload, actor)


@router.delete("/{suite_id}", response_model=TestSuiteRead)
def delete_test_suite_endpoint(
    suite_id: str,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("qa_lead")),
) -> TestSuiteRead:
    """响应 DELETE /{suite_id}，执行测试套件删除或失效并提交审计可追踪的事务。"""
    return delete_test_suite(session, suite_id, actor)


@router.post("/{suite_id}/preflight", response_model=TestSuitePreflightRead)
def preflight_test_suite_endpoint(
    suite_id: str,
    payload: TestSuiteDispatchRequest,
    session: Session = Depends(get_session),
    _actor: ActorContext = Depends(require_roles("qa_lead", "executor", "reviewer")),
) -> TestSuitePreflightRead:
    """响应 POST /{suite_id}/preflight，把请求参数交给服务层并返回测试套件结果。"""
    return preflight_test_suite(session, suite_id, payload)


@router.post("/{suite_id}/dispatch", response_model=ExecutionRunBatchCreateResult, status_code=status.HTTP_202_ACCEPTED)
def dispatch_test_suite_endpoint(
    suite_id: str,
    payload: TestSuiteDispatchRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("qa_lead", "executor")),
) -> ExecutionRunBatchCreateResult:
    """响应 POST /{suite_id}/dispatch，触发测试套件动作并返回可追踪结果。"""
    result = dispatch_test_suite(session, suite_id, payload, actor)
    if payload.dispatch_worker and result.created_count > 0:
        session_factory = getattr(request.app.state, "session_factory", None)
        settings = getattr(request.app.state, "settings", None)
        if session_factory is None or settings is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="worker dependencies are not configured",
            )
        max_jobs = payload.max_jobs or min(result.created_count, 50)
        command = create_worker_command(
            session,
            WorkerCommandCreate(
                command_type="run_once",
                worker_id=payload.worker_id or f"suite-worker:{actor.actor}",
                max_jobs=max_jobs,
                trace_id=result.trace_id,
                payload={
                    "source": "test_suite_dispatch",
                    "suite_id": suite_id,
                    "batch_id": result.batch_id,
                    "run_ids": [run.run_id for run in result.runs],
                    "spec_ids": [run.executable_spec_id for run in result.runs if run.executable_spec_id],
                },
            ),
            actor,
        )
        result = result.model_copy(update={"worker_command": command})
        attach_worker_command_to_execution_batch(session, result.batch_id, command)
        session.commit()
        background_tasks.add_task(
            process_worker_command,
            session_factory,
            settings,
            command_id=command.command_id,
        )
    return result
