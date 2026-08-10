from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext, get_session, require_roles
from ai_test_platform.api.schemas import (
    ExecutionBatchDetailRead,
    ExecutionBatchRead,
    ExecutionBatchRetryRequest,
    ExecutionRunBatchCreateResult,
    WorkerCommandCreate,
)
from ai_test_platform.application.services import (
    attach_worker_command_to_execution_batch,
    build_execution_batch_report_file,
    cancel_execution_batch,
    create_worker_command,
    get_execution_batch_detail,
    list_execution_batches,
    retry_execution_batch,
)
from ai_test_platform.infrastructure.storage.artifacts import build_artifact_response
from ai_test_platform.workers.execution import process_worker_command


router = APIRouter()


@router.get("", response_model=list[ExecutionBatchRead])
def list_execution_batches_endpoint(
    status_value: str | None = Query(default=None, alias="status"),
    suite_id: str | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    session: Session = Depends(get_session),
) -> list[ExecutionBatchRead]:
    """响应 GET /，按查询参数分页返回执行批次列表。"""
    return list_execution_batches(session, status_value=status_value, suite_id=suite_id, offset=offset, limit=limit)


@router.get("/{batch_id}", response_model=ExecutionBatchDetailRead)
def get_execution_batch_detail_endpoint(
    batch_id: str,
    session: Session = Depends(get_session),
) -> ExecutionBatchDetailRead:
    """响应 GET /{batch_id}，读取指定执行批次 detail并保持不存在时的 404 语义。"""
    return get_execution_batch_detail(session, batch_id)


@router.post("/{batch_id}/cancel", response_model=ExecutionBatchDetailRead)
def cancel_execution_batch_endpoint(
    batch_id: str,
    request: Request,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("executor")),
) -> ExecutionBatchDetailRead:
    """响应 POST /{batch_id}/cancel，触发执行批次动作并返回可追踪结果。"""
    settings = getattr(request.app.state, "settings", None)
    return cancel_execution_batch(session, batch_id, actor, settings=settings)


@router.post("/{batch_id}/retry", response_model=ExecutionRunBatchCreateResult, status_code=status.HTTP_202_ACCEPTED)
def retry_execution_batch_endpoint(
    batch_id: str,
    payload: ExecutionBatchRetryRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("executor", "qa_lead")),
) -> ExecutionRunBatchCreateResult:
    """响应 POST /{batch_id}/retry，触发执行批次动作并返回可追踪结果。"""
    result = retry_execution_batch(session, batch_id, payload, actor)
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
                worker_id=payload.worker_id or f"batch-retry-worker:{actor.actor}",
                max_jobs=max_jobs,
                trace_id=result.trace_id,
                payload={
                    "source": "execution_batch_retry",
                    "batch_id": result.batch_id,
                    "retry_of_batch_id": batch_id,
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


@router.get("/{batch_id}/report")
def get_execution_batch_report_endpoint(
    batch_id: str,
    request: Request,
    report_format: Literal["html", "json"] = Query(default="html", alias="format"),
    disposition: Literal["inline", "attachment"] = Query(default="attachment"),
    session: Session = Depends(get_session),
) -> FileResponse:
    """响应 GET /{batch_id}/report，读取指定执行批次报告并保持不存在时的 404 语义。"""
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="application settings are not configured",
        )
    path = build_execution_batch_report_file(session, batch_id, settings, report_format=report_format)
    return build_artifact_response(
        settings,
        path,
        disposition=disposition,
        filename=path.name,
        media_type="application/json" if report_format == "json" else "text/html",
    )
