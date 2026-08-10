from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext, get_session, require_roles
from ai_test_platform.api.schemas import JobQueueRead, WorkerCommandActionResponse, WorkerCommandCreate, WorkerCommandRead
from ai_test_platform.application.services import (
    cancel_worker_command,
    create_worker_command,
    get_worker_command,
    list_job_queue,
    list_worker_commands,
    retry_worker_command,
)
from ai_test_platform.workers.execution import process_worker_command


router = APIRouter()


@router.get("", response_model=list[JobQueueRead])
def list_jobs_endpoint(
    run_id: str | None = Query(default=None),
    job_type: str | None = Query(default=None),
    status_value: str | None = Query(default=None, alias="status"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    session: Session = Depends(get_session),
) -> list[JobQueueRead]:
    """响应 GET /，按查询参数分页返回作业列表。"""
    return list_job_queue(
        session,
        run_id=run_id,
        job_type=job_type,
        status_value=status_value,
        offset=offset,
        limit=limit,
    )


@router.get("/worker-commands", response_model=list[WorkerCommandRead])
def list_worker_commands_endpoint(
    status_value: str | None = Query(default=None, alias="status"),
    command_type: str | None = Query(default=None),
    target_run_id: str | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    session: Session = Depends(get_session),
) -> list[WorkerCommandRead]:
    """响应 GET /worker-commands，按查询参数分页返回后台命令列表。"""
    return list_worker_commands(
        session,
        status_value=status_value,
        command_type=command_type,
        target_run_id=target_run_id,
        offset=offset,
        limit=limit,
    )


@router.get("/worker-commands/{command_id}", response_model=WorkerCommandRead)
def get_worker_command_endpoint(
    command_id: str,
    session: Session = Depends(get_session),
) -> WorkerCommandRead:
    """响应 GET /worker-commands/{command_id}，读取指定后台命令并保持不存在时的 404 语义。"""
    return get_worker_command(session, command_id)


@router.post("/worker-commands", response_model=WorkerCommandRead, status_code=status.HTTP_202_ACCEPTED)
def create_worker_command_endpoint(
    payload: WorkerCommandCreate,
    background_tasks: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("executor")),
) -> WorkerCommandRead:
    """响应 POST /worker-commands，校验请求体后创建或更新后台命令并提交事务。"""
    session_factory = getattr(request.app.state, "session_factory", None)
    settings = getattr(request.app.state, "settings", None)
    if session_factory is None or settings is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="worker dependencies are not configured",
        )

    command = create_worker_command(session, payload, actor)
    session.commit()
    background_tasks.add_task(
        process_worker_command,
        session_factory,
        settings,
        command_id=command.command_id,
    )
    return command


@router.post("/worker-commands/{command_id}/cancel", response_model=WorkerCommandActionResponse)
def cancel_worker_command_endpoint(
    command_id: str,
    request: Request,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("executor")),
) -> WorkerCommandActionResponse:
    """响应 POST /worker-commands/{command_id}/cancel，触发后台命令动作并返回可追踪结果。"""
    settings = getattr(request.app.state, "settings", None)
    return cancel_worker_command(session, command_id, actor, settings=settings)


@router.post("/worker-commands/{command_id}/retry", response_model=WorkerCommandActionResponse, status_code=status.HTTP_202_ACCEPTED)
def retry_worker_command_endpoint(
    command_id: str,
    background_tasks: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("executor")),
) -> WorkerCommandActionResponse:
    """响应 POST /worker-commands/{command_id}/retry，触发后台命令动作并返回可追踪结果。"""
    session_factory = getattr(request.app.state, "session_factory", None)
    settings = getattr(request.app.state, "settings", None)
    if session_factory is None or settings is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="worker dependencies are not configured",
        )

    response = retry_worker_command(session, command_id, actor)
    session.commit()
    if response.replacement_command is not None:
        background_tasks.add_task(
            process_worker_command,
            session_factory,
            settings,
            command_id=response.replacement_command.command_id,
        )
    return response
