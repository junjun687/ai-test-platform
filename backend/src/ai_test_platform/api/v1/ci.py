from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext, get_session, require_roles
from ai_test_platform.api.schemas import (
    CiCdIntegrationCreate,
    CiCdIntegrationRead,
    CiCdIntegrationUpdate,
    ExecutionRunBatchCreateResult,
    CiGateEvaluationRead,
    CiStatusPayloadRead,
    TestSuiteDispatchRequest,
    WorkerCommandCreate,
)
from ai_test_platform.application.services import (
    attach_worker_command_to_execution_batch,
    build_ci_gate_evaluation_report_file,
    build_ci_status_payload,
    create_worker_command,
    create_ci_cd_integration,
    delete_ci_cd_integration,
    dispatch_ci_cd_integration,
    get_ci_gate_evaluation,
    evaluate_ci_gate_for_batch,
    publish_ci_gate_evaluation,
    list_ci_gate_evaluations,
    list_ci_cd_integrations,
    update_ci_cd_integration,
)
from ai_test_platform.infrastructure.storage.artifacts import build_artifact_response
from ai_test_platform.workers.execution import process_worker_command


router = APIRouter()


def _gate_report_url(request: Request, evaluation_id: str) -> str:
    """封装API 层中的门禁 reportURL辅助计算，统一空值、类型和返回结构。"""
    return (
        str(request.base_url).rstrip("/")
        + f"/api/v1/ci/gate-evaluations/{evaluation_id}/report?format=html&disposition=inline"
    )


@router.get("/integrations", response_model=list[CiCdIntegrationRead])
def list_ci_integrations_endpoint(
    session: Session = Depends(get_session),
) -> list[CiCdIntegrationRead]:
    """响应 GET /integrations，按查询参数分页返回CIintegrations列表。"""
    return list_ci_cd_integrations(session)


@router.post("/integrations", response_model=CiCdIntegrationRead, status_code=status.HTTP_201_CREATED)
def create_ci_integration_endpoint(
    payload: CiCdIntegrationCreate,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("qa_lead")),
) -> CiCdIntegrationRead:
    """响应 POST /integrations，校验请求体后创建或更新CIintegration并提交事务。"""
    return create_ci_cd_integration(session, payload, actor)


@router.put("/integrations/{integration_id}", response_model=CiCdIntegrationRead)
def update_ci_integration_endpoint(
    integration_id: str,
    payload: CiCdIntegrationUpdate,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("qa_lead")),
) -> CiCdIntegrationRead:
    """响应 PUT /integrations/{integration_id}，应用请求体中的变更并返回更新后的CIintegration。"""
    return update_ci_cd_integration(session, integration_id, payload, actor)


@router.delete("/integrations/{integration_id}", response_model=CiCdIntegrationRead)
def delete_ci_integration_endpoint(
    integration_id: str,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("qa_lead")),
) -> CiCdIntegrationRead:
    """响应 DELETE /integrations/{integration_id}，执行CIintegration删除或失效并提交审计可追踪的事务。"""
    return delete_ci_cd_integration(session, integration_id, actor)


@router.post("/integrations/{integration_id}/dispatch", response_model=ExecutionRunBatchCreateResult, status_code=status.HTTP_202_ACCEPTED)
def dispatch_ci_integration_endpoint(
    integration_id: str,
    payload: TestSuiteDispatchRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("qa_lead", "executor")),
) -> ExecutionRunBatchCreateResult:
    """响应 POST /integrations/{integration_id}/dispatch，触发CIintegration动作并返回可追踪结果。"""
    result = dispatch_ci_cd_integration(session, integration_id, payload, actor)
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
                worker_id=payload.worker_id or f"ci-worker:{actor.actor}",
                max_jobs=max_jobs,
                trace_id=result.trace_id,
                payload={
                    "source": "ci_cd_integration_dispatch",
                    "integration_id": integration_id,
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


@router.post("/integrations/{integration_id}/execution-batches/{batch_id}/gate", response_model=CiGateEvaluationRead)
def evaluate_ci_gate_for_batch_endpoint(
    integration_id: str,
    batch_id: str,
    request: Request,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("executor", "qa_lead")),
) -> CiGateEvaluationRead:
    """响应 POST /integrations/{integration_id}/execution-batches/{batch_id}/gate，触发CI 门禁批次动作并返回可追踪结果。"""
    evaluation = evaluate_ci_gate_for_batch(session, integration_id, batch_id, actor)
    return publish_ci_gate_evaluation(
        session,
        evaluation.evaluation_id,
        details_url=_gate_report_url(request, evaluation.evaluation_id),
        actor=actor,
    )


@router.get("/integrations/{integration_id}/execution-batches/{batch_id}/gates", response_model=list[CiGateEvaluationRead])
def list_ci_gate_evaluations_endpoint(
    integration_id: str,
    batch_id: str,
    status_value: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
) -> list[CiGateEvaluationRead]:
    """响应 GET /integrations/{integration_id}/execution-batches/{batch_id}/gates，按查询参数分页返回CI 门禁评估列表。"""
    return list_ci_gate_evaluations(
        session,
        integration_id=integration_id,
        batch_id=batch_id,
        status_value=status_value,
        limit=limit,
        offset=offset,
    )


@router.get("/gate-evaluations", response_model=list[CiGateEvaluationRead])
def list_all_ci_gate_evaluations_endpoint(
    integration_id: str | None = Query(default=None),
    batch_id: str | None = Query(default=None),
    status_value: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
) -> list[CiGateEvaluationRead]:
    """响应 GET /gate-evaluations，按查询参数分页返回allCI 门禁评估列表。"""
    return list_ci_gate_evaluations(
        session,
        integration_id=integration_id,
        batch_id=batch_id,
        status_value=status_value,
        limit=limit,
        offset=offset,
    )


@router.get("/gate-evaluations/{evaluation_id}", response_model=CiGateEvaluationRead)
def get_ci_gate_evaluation_endpoint(
    evaluation_id: str,
    session: Session = Depends(get_session),
) -> CiGateEvaluationRead:
    """响应 GET /gate-evaluations/{evaluation_id}，读取指定CI 门禁评估并保持不存在时的 404 语义。"""
    return get_ci_gate_evaluation(session, evaluation_id)


@router.get("/gate-evaluations/{evaluation_id}/status-payload", response_model=CiStatusPayloadRead)
def get_ci_gate_status_payload_endpoint(
    evaluation_id: str,
    request: Request,
    session: Session = Depends(get_session),
) -> CiStatusPayloadRead:
    """响应 GET /gate-evaluations/{evaluation_id}/status-payload，读取指定CI 门禁状态并保持不存在时的 404 语义。"""
    return build_ci_status_payload(session, evaluation_id, details_url=_gate_report_url(request, evaluation_id))


@router.get("/gate-evaluations/{evaluation_id}/report")
def get_ci_gate_report_endpoint(
    evaluation_id: str,
    request: Request,
    report_format: Literal["html", "json"] = Query(default="html", alias="format"),
    disposition: Literal["inline", "attachment"] = Query(default="attachment"),
    session: Session = Depends(get_session),
) -> FileResponse:
    """响应 GET /gate-evaluations/{evaluation_id}/report，读取指定CI 门禁报告并保持不存在时的 404 语义。"""
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="application settings are not configured",
        )
    path = build_ci_gate_evaluation_report_file(
        session,
        evaluation_id,
        settings,
        report_format=report_format,
        details_url=_gate_report_url(request, evaluation_id),
    )
    return build_artifact_response(
        settings,
        path,
        disposition=disposition,
        filename=path.name,
        media_type="application/json" if report_format == "json" else "text/html",
    )
