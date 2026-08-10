from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext, get_session, require_roles
from ai_test_platform.api.schemas import ExecutionRunRetryRequest, WorkbenchExecutionRequest, WorkbenchRunCompareRequest
from ai_test_platform.application.workbench_execution import (
    cancel_workbench_run,
    compare_workbench_runs,
    create_workbench_executions,
    get_workbench_run_snapshot,
    list_workbench_catalog,
    list_workbench_runs,
)
from ai_test_platform.application.worker_commands import retry_execution_run
from ai_test_platform.workers.execution import process_pending_execution_jobs_once, process_worker_command


router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/catalog")
def get_workbench_catalog_endpoint(request: Request) -> dict:
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="application settings are not configured")
    return list_workbench_catalog(settings)


@router.get("/executions")
def list_workbench_executions_endpoint(
    limit: int = Query(default=100, ge=1, le=500),
    session: Session = Depends(get_session),
) -> list[dict]:
    return list_workbench_runs(session, limit=limit)


@router.post("/executions", status_code=status.HTTP_202_ACCEPTED)
def create_workbench_executions_endpoint(
    payload: WorkbenchExecutionRequest,
    request: Request,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("executor", "qa_lead")),
) -> dict:
    settings = getattr(request.app.state, "settings", None)
    session_factory = getattr(request.app.state, "session_factory", None)
    if settings is None or (payload.dispatch_worker and session_factory is None):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="worker dependencies are not configured")
    result = create_workbench_executions(session, settings, payload, actor)
    session.commit()
    command_id = result.get("workerCommandId")
    if payload.dispatch_worker and command_id:
        _dispatch_worker(
            request,
            f"workbench-{command_id}",
            process_worker_command,
            session_factory,
            settings,
            command_id=command_id,
        )
    return result


@router.get("/executions/{run_id}")
def get_workbench_execution_endpoint(
    run_id: str,
    request: Request,
    session: Session = Depends(get_session),
) -> dict:
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="application settings are not configured")
    return get_workbench_run_snapshot(session, settings, run_id)


@router.post("/executions/{run_id}/cancel")
def cancel_workbench_execution_endpoint(
    run_id: str,
    request: Request,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("executor")),
) -> dict:
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="application settings are not configured")
    return cancel_workbench_run(session, settings, run_id, actor)


@router.post("/executions/{run_id}/retry", status_code=status.HTTP_202_ACCEPTED)
def retry_workbench_execution_endpoint(
    run_id: str,
    request: Request,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("executor", "qa_lead")),
) -> dict:
    settings = getattr(request.app.state, "settings", None)
    session_factory = getattr(request.app.state, "session_factory", None)
    if settings is None or session_factory is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="worker dependencies are not configured")
    get_workbench_run_snapshot(session, settings, run_id)
    retry_execution_run(
        session,
        run_id,
        ExecutionRunRetryRequest(worker_id="desktop-workbench-retry", dispatch_worker=True, max_jobs=1),
        actor,
    )
    session.commit()
    _dispatch_worker(
        request,
        f"workbench-retry-{run_id}",
        process_pending_execution_jobs_once,
        session_factory,
        settings,
        worker_id="desktop-workbench-retry",
        max_jobs=1,
        target_run_id=run_id,
    )
    return get_workbench_run_snapshot(session, settings, run_id)


@router.post("/compare")
def compare_workbench_runs_endpoint(
    payload: WorkbenchRunCompareRequest,
    request: Request,
    session: Session = Depends(get_session),
) -> dict:
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="application settings are not configured")
    return compare_workbench_runs(session, settings, payload.run_ids[0], payload.run_ids[1])


def _dispatch_background(name: str, target: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
    def run() -> None:
        try:
            target(*args, **kwargs)
        except Exception:
            logger.exception("background workbench task %s failed", name)

    threading.Thread(target=run, name=name, daemon=True).start()


def _dispatch_worker(
    request: Request,
    name: str,
    target: Callable[..., Any],
    *args: Any,
    **kwargs: Any,
) -> None:
    supervisor = getattr(request.app.state, "worker_supervisor", None)
    if supervisor is not None and supervisor.running:
        supervisor.wake()
        return
    _dispatch_background(name, target, *args, **kwargs)
