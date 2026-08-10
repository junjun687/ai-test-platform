from __future__ import annotations

from pathlib import Path
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext, get_session, require_roles
from ai_test_platform.api.schemas import (
    AssertionReviewCreate,
    AssertionReviewRead,
    CodeRepairChangeCreateResult,
    CodeRepairChangeRead,
    CodeRepairMergeCommandRequest,
    CodeRepairMergeRequest,
    CodeRepairOpenPullRequestCommandRequest,
    CodeRepairOpenPullRequestRequest,
    CodeRepairChangeRequest,
    CodeRepairRegressionRequest,
    CodeRepairStatusSyncRequest,
    DryRunCreate,
    DryRunRead,
    ExecutionRunBatchCreateRequest,
    ExecutionRunBatchCreateResult,
    ExecutionRunArtifactRead,
    ExecutionRunCreate,
    ExecutionRunRead,
    ExecutionRunTraceRead,
    ExecutionRunRetryRequest,
    FailureClassificationCreate,
    FailureClassificationRead,
    RepairApplicationDraftSpecRequest,
    RepairApplicationDraftSpecResult,
    RepairApplicationRead,
    RepairApplicationValidateDraftRequest,
    RepairApplicationValidateDraftResult,
    RepairSuggestionApplyRequest,
    RepairSuggestionArchiveRequest,
    RepairSuggestionCreate,
    RepairSuggestionRead,
    WorkerCommandCreate,
    WorkerCommandRead,
)
from ai_test_platform.application.services import (
    archive_repair_suggestion,
    attach_worker_command_to_code_repair_regression,
    attach_worker_command_to_execution_batch,
    create_assertion_review,
    create_code_repair_change_for_application,
    create_execution_runs_from_executable_specs,
    create_execution_run,
    create_dry_run,
    create_failure_classification,
    create_repair_application_draft_executable_spec,
    create_repair_suggestion,
    create_worker_command,
    get_execution_artifact_record,
    get_execution_run,
    get_execution_run_trace_events,
    get_latest_auto_healing_command_for_run,
    get_code_repair_change,
    list_assertion_reviews,
    list_code_repair_changes,
    list_dry_runs,
    list_execution_runs,
    list_execution_artifacts,
    list_failure_classifications,
    list_repair_applications,
    list_repair_suggestions,
    merge_code_repair_change,
    open_code_repair_pull_request,
    request_code_repair_merge,
    request_code_repair_pull_request_open,
    request_repair_suggestion_apply,
    request_code_repair_pre_merge_regression,
    request_code_repair_status_sync,
    retry_execution_run,
    sync_code_repair_change_status,
    validate_repair_application_draft,
)
from ai_test_platform.application.execution_control import execution_run_harness_file_path
from ai_test_platform.infrastructure.storage.artifacts import build_artifact_response
from ai_test_platform.workers.execution import process_pending_execution_jobs_once, process_worker_command


router = APIRouter()


def _harness_file_media_type(path: Path) -> str | None:
    """解析harness 文件 mediatype并限制在平台受控目录或白名单范围内。"""
    if path.suffix == ".md":
        return "text/markdown; charset=utf-8"
    if path.suffix == ".json":
        return "application/json"
    if path.suffix == ".jsonl":
        return "text/plain; charset=utf-8"
    return None


@router.get("", response_model=list[ExecutionRunRead])
def list_execution_runs_endpoint(
    executable_spec_id: str | None = Query(default=None),
    functional_case_id: str | None = Query(default=None),
    case_id: str | None = Query(default=None),
    env_id: str | None = Query(default=None),
    executor: str | None = Query(default=None),
    status_value: str | None = Query(default=None, alias="status"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    session: Session = Depends(get_session),
) -> list[ExecutionRunRead]:
    """响应 GET /，按查询参数分页返回执行运行列表。"""
    return list_execution_runs(
        session,
        executable_spec_id=executable_spec_id,
        functional_case_id=functional_case_id,
        case_id=case_id,
        env_id=env_id,
        executor=executor,
        status_value=status_value,
        offset=offset,
        limit=limit,
    )


@router.post("", response_model=ExecutionRunRead, status_code=status.HTTP_201_CREATED)
def create_execution_run_endpoint(
    payload: ExecutionRunCreate,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("qa_lead", "executor")),
) -> ExecutionRunRead:
    """响应 POST /，校验请求体后创建或更新执行运行并提交事务。"""
    run, _route = create_execution_run(session, payload, actor)
    return run


@router.post("/from-executable-specs", response_model=ExecutionRunBatchCreateResult, status_code=status.HTTP_201_CREATED)
def create_execution_runs_from_executable_specs_endpoint(
    payload: ExecutionRunBatchCreateRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("qa_lead", "executor")),
) -> ExecutionRunBatchCreateResult:
    """响应 POST /from-executable-specs，校验请求体后创建或更新执行运行可执行规格并提交事务。"""
    result = create_execution_runs_from_executable_specs(session, payload, actor)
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
                worker_id=payload.worker_id or f"batch-worker:{actor.actor}",
                max_jobs=max_jobs,
                trace_id=result.trace_id,
                payload={
                    "source": "execution_run_batch_create",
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
        supervisor = getattr(request.app.state, "worker_supervisor", None)
        if supervisor is not None and supervisor.running:
            supervisor.wake()
        else:
            background_tasks.add_task(
                process_worker_command,
                session_factory,
                settings,
                command_id=command.command_id,
            )
    return result


@router.get("/{run_id}", response_model=ExecutionRunRead)
def get_execution_run_endpoint(
    run_id: str,
    session: Session = Depends(get_session),
) -> ExecutionRunRead:
    """响应 GET /{run_id}，读取指定执行运行并保持不存在时的 404 语义。"""
    return get_execution_run(session, run_id)


@router.get("/{run_id}/auto-healing/latest", response_model=WorkerCommandRead)
def get_latest_auto_healing_command_endpoint(
    run_id: str,
    session: Session = Depends(get_session),
) -> WorkerCommandRead:
    """响应 GET /{run_id}/auto-healing/latest，读取指定autohealing 命令并保持不存在时的 404 语义。"""
    return get_latest_auto_healing_command_for_run(session, run_id)


@router.get("/{run_id}/trace-events", response_model=ExecutionRunTraceRead)
def get_execution_run_trace_events_endpoint(
    run_id: str,
    request: Request,
    session: Session = Depends(get_session),
) -> ExecutionRunTraceRead:
    """响应 GET /{run_id}/trace-events，读取指定执行运行 Trace 事件并保持不存在时的 404 语义。"""
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="application settings are not configured",
        )
    return get_execution_run_trace_events(session, settings, run_id)


@router.post("/{run_id}/retry", response_model=ExecutionRunRead, status_code=status.HTTP_202_ACCEPTED)
def retry_execution_run_endpoint(
    run_id: str,
    payload: ExecutionRunRetryRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("qa_lead", "executor")),
) -> ExecutionRunRead:
    """响应 POST /{run_id}/retry，触发执行运行动作并返回可追踪结果。"""
    session_factory = getattr(request.app.state, "session_factory", None)
    settings = getattr(request.app.state, "settings", None)
    if payload.dispatch_worker and (session_factory is None or settings is None):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="worker dependencies are not configured",
        )

    run = retry_execution_run(session, run_id, payload, actor)
    session.commit()
    if payload.dispatch_worker and session_factory is not None and settings is not None:
        background_tasks.add_task(
            process_pending_execution_jobs_once,
            session_factory,
            settings,
            worker_id=payload.worker_id or f"retry:{actor.actor}",
            max_jobs=payload.max_jobs or 1,
            target_run_id=run_id,
        )
    return run


@router.get("/{run_id}/artifacts", response_model=list[ExecutionRunArtifactRead])
def list_execution_run_artifacts_endpoint(
    run_id: str,
    session: Session = Depends(get_session),
) -> list[ExecutionRunArtifactRead]:
    """响应 GET /{run_id}/artifacts，按查询参数分页返回执行运行产物列表。"""
    return list_execution_artifacts(session, run_id)


@router.get("/{run_id}/artifacts/{artifact_id}/file")
def get_execution_run_artifact_file_endpoint(
    run_id: str,
    artifact_id: int,
    request: Request,
    disposition: Literal["inline", "attachment"] = Query(default="inline"),
    session: Session = Depends(get_session),
) -> FileResponse:
    """响应 GET /{run_id}/artifacts/{artifact_id}/file，校验产物归属后以文件响应返回执行证据内容。"""
    artifact = get_execution_artifact_record(session, run_id, artifact_id)
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="application settings are not configured",
        )
    path = Path(artifact.path).expanduser()
    return build_artifact_response(settings, path, disposition=disposition, filename=path.name)


@router.get("/{run_id}/harness-files/{file_key}/file")
def get_execution_run_harness_file_endpoint(
    run_id: str,
    file_key: str,
    request: Request,
    disposition: Literal["inline", "attachment"] = Query(default="inline"),
    session: Session = Depends(get_session),
) -> FileResponse:
    """响应 GET /{run_id}/harness-files/{file_key}/file，按文件键返回执行 harness 快照中的计划、状态或校验文件。"""
    get_execution_run(session, run_id)
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="application settings are not configured",
        )
    try:
        path = execution_run_harness_file_path(settings, run_id, file_key)
    except KeyError as exc:
        detail = exc.args[0] if exc.args else f"unsupported harness file key: {file_key!r}"
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail) from exc
    return build_artifact_response(
        settings,
        path,
        disposition=disposition,
        filename=path.name,
        media_type=_harness_file_media_type(path),
    )


@router.get("/{run_id}/assertion-reviews", response_model=list[AssertionReviewRead])
def list_assertion_reviews_endpoint(
    run_id: str,
    session: Session = Depends(get_session),
) -> list[AssertionReviewRead]:
    """响应 GET /{run_id}/assertion-reviews，按查询参数分页返回断言复核列表。"""
    return list_assertion_reviews(session, run_id)


@router.post("/{run_id}/assertion-reviews", response_model=AssertionReviewRead, status_code=status.HTTP_201_CREATED)
def create_assertion_review_endpoint(
    run_id: str,
    payload: AssertionReviewCreate,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("reviewer", "qa_lead")),
) -> AssertionReviewRead:
    """响应 POST /{run_id}/assertion-reviews，校验请求体后创建或更新断言复核并提交事务。"""
    return create_assertion_review(session, run_id, payload, actor)


@router.get("/{run_id}/failure-classifications", response_model=list[FailureClassificationRead])
def list_failure_classifications_endpoint(
    run_id: str,
    session: Session = Depends(get_session),
) -> list[FailureClassificationRead]:
    """响应 GET /{run_id}/failure-classifications，按查询参数分页返回失败分类列表。"""
    return list_failure_classifications(session, run_id)


@router.post("/{run_id}/failure-classifications", response_model=FailureClassificationRead, status_code=status.HTTP_201_CREATED)
def create_failure_classification_endpoint(
    run_id: str,
    payload: FailureClassificationCreate,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("reviewer", "qa_lead")),
) -> FailureClassificationRead:
    """响应 POST /{run_id}/failure-classifications，校验请求体后创建或更新失败分类并提交事务。"""
    return create_failure_classification(session, run_id, payload, actor)


@router.get("/{run_id}/repair-suggestions", response_model=list[RepairSuggestionRead])
def list_repair_suggestions_endpoint(
    run_id: str,
    session: Session = Depends(get_session),
) -> list[RepairSuggestionRead]:
    """响应 GET /{run_id}/repair-suggestions，按查询参数分页返回修复建议列表。"""
    return list_repair_suggestions(session, run_id)


@router.post("/{run_id}/repair-suggestions", response_model=RepairSuggestionRead, status_code=status.HTTP_201_CREATED)
def create_repair_suggestion_endpoint(
    run_id: str,
    payload: RepairSuggestionCreate,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("repair_advisor", "qa_lead", "reviewer")),
) -> RepairSuggestionRead:
    """响应 POST /{run_id}/repair-suggestions，校验请求体后创建或更新修复建议并提交事务。"""
    return create_repair_suggestion(session, run_id, payload, actor)


@router.post("/{run_id}/repair-suggestions/{suggestion_id}/archive", response_model=RepairSuggestionRead)
def archive_repair_suggestion_endpoint(
    run_id: str,
    suggestion_id: str,
    payload: RepairSuggestionArchiveRequest,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("repair_advisor", "qa_lead", "reviewer")),
) -> RepairSuggestionRead:
    """响应 POST /{run_id}/repair-suggestions/{suggestion_id}/archive，触发修复建议动作并返回可追踪结果。"""
    return archive_repair_suggestion(session, run_id, suggestion_id, payload, actor)


@router.post(
    "/{run_id}/repair-suggestions/{suggestion_id}/apply",
    response_model=WorkerCommandRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def apply_repair_suggestion_endpoint(
    run_id: str,
    suggestion_id: str,
    payload: RepairSuggestionApplyRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("executor", "qa_lead")),
) -> WorkerCommandRead:
    """响应 POST /{run_id}/repair-suggestions/{suggestion_id}/apply，触发修复建议动作并返回可追踪结果。"""
    if payload.suggestion_id != suggestion_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="path suggestion_id does not match payload suggestion_id",
        )
    session_factory = getattr(request.app.state, "session_factory", None)
    settings = getattr(request.app.state, "settings", None)
    if session_factory is None or settings is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="worker dependencies are not configured",
        )

    command = request_repair_suggestion_apply(session, run_id, payload, actor)
    session.commit()
    background_tasks.add_task(
        process_worker_command,
        session_factory,
        settings,
        command_id=command.command_id,
    )
    return command


@router.get("/{run_id}/dry-runs", response_model=list[DryRunRead])
def list_dry_runs_endpoint(
    run_id: str,
    session: Session = Depends(get_session),
) -> list[DryRunRead]:
    """响应 GET /{run_id}/dry-runs，按查询参数分页返回dry-run 运行列表。"""
    return list_dry_runs(session, run_id)


@router.get("/{run_id}/repair-applications", response_model=list[RepairApplicationRead])
def list_repair_applications_endpoint(
    run_id: str,
    suggestion_id: str | None = Query(default=None),
    session: Session = Depends(get_session),
) -> list[RepairApplicationRead]:
    """响应 GET /{run_id}/repair-applications，按查询参数分页返回修复申请列表。"""
    return list_repair_applications(session, run_id, suggestion_id=suggestion_id)


@router.post(
    "/{run_id}/repair-applications/{application_id}/draft-executable-spec",
    response_model=RepairApplicationDraftSpecResult,
    status_code=status.HTTP_201_CREATED,
)
def create_repair_application_draft_executable_spec_endpoint(
    run_id: str,
    application_id: str,
    payload: RepairApplicationDraftSpecRequest,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("qa_lead", "reviewer")),
) -> RepairApplicationDraftSpecResult:
    """响应 POST /{run_id}/repair-applications/{application_id}/draft-executable-spec，校验请求体后创建或更新修复申请 draft 可执行规格并提交事务。"""
    return create_repair_application_draft_executable_spec(session, run_id, application_id, payload, actor)


@router.post(
    "/{run_id}/repair-applications/{application_id}/validate-draft",
    response_model=RepairApplicationValidateDraftResult,
)
def validate_repair_application_draft_endpoint(
    run_id: str,
    application_id: str,
    payload: RepairApplicationValidateDraftRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("executor", "qa_lead", "reviewer")),
) -> RepairApplicationValidateDraftResult:
    """响应 POST /{run_id}/repair-applications/{application_id}/validate-draft，把请求参数交给服务层并返回修复申请 draft结果。"""
    result = validate_repair_application_draft(session, run_id, application_id, payload, actor)
    if payload.dispatch_worker and result.execution_batch is not None and result.execution_batch.created_count > 0:
        session_factory = getattr(request.app.state, "session_factory", None)
        settings = getattr(request.app.state, "settings", None)
        if session_factory is None or settings is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="worker dependencies are not configured",
            )
        max_jobs = payload.max_jobs or min(result.execution_batch.created_count, 50)
        command = create_worker_command(
            session,
            WorkerCommandCreate(
                command_type="run_once",
                worker_id=payload.worker_id or f"repair-validation:{actor.actor}",
                max_jobs=max_jobs,
                trace_id=result.execution_batch.trace_id,
                payload={
                    "source": "repair_application_validate_draft",
                    "repair_application_id": application_id,
                    "batch_id": result.execution_batch.batch_id,
                    "run_ids": [run.run_id for run in result.execution_batch.runs],
                    "spec_ids": [run.executable_spec_id for run in result.execution_batch.runs if run.executable_spec_id],
                },
            ),
            actor,
        )
        updated_batch = result.execution_batch.model_copy(update={"worker_command": command})
        attach_worker_command_to_execution_batch(session, updated_batch.batch_id, command)
        result = result.model_copy(update={"execution_batch": updated_batch})
        session.commit()
        background_tasks.add_task(
            process_worker_command,
            session_factory,
            settings,
            command_id=command.command_id,
        )
    return result


@router.get(
    "/{run_id}/repair-applications/{application_id}/code-changes",
    response_model=list[CodeRepairChangeRead],
)
def list_repair_application_code_changes_endpoint(
    run_id: str,
    application_id: str,
    repo_id: str | None = Query(default=None),
    status_value: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=500),
    session: Session = Depends(get_session),
) -> list[CodeRepairChangeRead]:
    """响应代码修复变更列表查询，返回指定修复申请下的 PR、回归和合并状态。"""
    return list_code_repair_changes(
        session,
        run_id=run_id,
        application_id=application_id,
        repo_id=repo_id,
        status_value=status_value,
        limit=limit,
    )


@router.post(
    "/{run_id}/repair-applications/{application_id}/code-changes",
    response_model=CodeRepairChangeCreateResult,
    status_code=status.HTTP_202_ACCEPTED,
)
def create_repair_application_code_change_endpoint(
    run_id: str,
    application_id: str,
    payload: CodeRepairChangeRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("executor", "qa_lead")),
) -> CodeRepairChangeCreateResult:
    """响应代码修复变更创建请求，根据修复申请生成补丁预览和仓库绑定。"""
    session_factory = getattr(request.app.state, "session_factory", None)
    settings = getattr(request.app.state, "settings", None)
    if payload.dispatch_worker and (session_factory is None or settings is None):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="worker dependencies are not configured",
        )

    result = create_code_repair_change_for_application(session, run_id, application_id, payload, actor)
    if payload.dispatch_worker and result.worker_command is not None:
        session.commit()
        background_tasks.add_task(
            process_worker_command,
            session_factory,
            settings,
            command_id=result.worker_command.command_id,
        )
    return result


@router.get("/{run_id}/repair-applications/{application_id}/code-changes/{change_id}", response_model=CodeRepairChangeRead)
def get_repair_application_code_change_endpoint(
    run_id: str,
    application_id: str,
    change_id: str,
    session: Session = Depends(get_session),
) -> CodeRepairChangeRead:
    """响应代码修复变更详情查询，返回 PR、回归、合并和远端门禁信息。"""
    change = get_code_repair_change(session, change_id)
    if change.run_id != run_id or change.application_id != application_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"code repair change {change_id!r} not found")
    return change


@router.post(
    "/{run_id}/repair-applications/{application_id}/code-changes/{change_id}/open-pr",
    response_model=CodeRepairChangeRead,
)
def open_repair_application_code_change_pr_endpoint(
    run_id: str,
    application_id: str,
    change_id: str,
    payload: CodeRepairOpenPullRequestRequest,
    request: Request,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("executor", "qa_lead")),
) -> CodeRepairChangeRead:
    """响应打开代码修复 PR 请求，同步调用服务层创建远端 PR/MR。"""
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="application settings are not configured",
        )
    change = get_code_repair_change(session, change_id)
    if change.run_id != run_id or change.application_id != application_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"code repair change {change_id!r} not found")
    return open_code_repair_pull_request(session, run_id, change_id, payload, actor, settings)


@router.post(
    "/{run_id}/repair-applications/{application_id}/code-changes/{change_id}/open-pr/commands",
    response_model=WorkerCommandRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def request_repair_application_code_change_pr_command_endpoint(
    run_id: str,
    application_id: str,
    change_id: str,
    payload: CodeRepairOpenPullRequestCommandRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("executor", "qa_lead")),
) -> WorkerCommandRead:
    """响应打开代码修复 PR 命令请求，投递后台命令并返回可轮询记录。"""
    session_factory = getattr(request.app.state, "session_factory", None)
    settings = getattr(request.app.state, "settings", None)
    if session_factory is None or settings is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="worker dependencies are not configured",
        )
    change = get_code_repair_change(session, change_id)
    if change.run_id != run_id or change.application_id != application_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"code repair change {change_id!r} not found")
    command = request_code_repair_pull_request_open(session, run_id, change_id, payload, actor)
    session.commit()
    background_tasks.add_task(
        process_worker_command,
        session_factory,
        settings,
        command_id=command.command_id,
    )
    return command


@router.post(
    "/{run_id}/repair-applications/{application_id}/code-changes/{change_id}/pre-merge-regression",
    response_model=ExecutionRunBatchCreateResult,
    status_code=status.HTTP_202_ACCEPTED,
)
def request_repair_application_code_change_regression_endpoint(
    run_id: str,
    application_id: str,
    change_id: str,
    payload: CodeRepairRegressionRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("executor", "qa_lead")),
) -> ExecutionRunBatchCreateResult:
    """响应代码修复合并前回归请求，创建回归执行并绑定到变更记录。"""
    change = get_code_repair_change(session, change_id)
    if change.run_id != run_id or change.application_id != application_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"code repair change {change_id!r} not found")
    result = request_code_repair_pre_merge_regression(session, run_id, change_id, payload, actor)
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
                worker_id=payload.worker_id or f"code-repair-regression:{actor.actor}",
                max_jobs=max_jobs,
                trace_id=result.trace_id,
                payload={
                    "source": "code_repair_pre_merge_regression",
                    "code_change_id": change_id,
                    "application_id": application_id,
                    "batch_id": result.batch_id,
                    "run_ids": [run.run_id for run in result.runs],
                    "spec_ids": [run.executable_spec_id for run in result.runs if run.executable_spec_id],
                },
            ),
            actor,
        )
        result = result.model_copy(update={"worker_command": command})
        attach_worker_command_to_execution_batch(session, result.batch_id, command)
        attach_worker_command_to_code_repair_regression(session, change_id, command)
        session.commit()
        background_tasks.add_task(
            process_worker_command,
            session_factory,
            settings,
            command_id=command.command_id,
        )
    return result


@router.post(
    "/{run_id}/repair-applications/{application_id}/code-changes/{change_id}/merge",
    response_model=CodeRepairChangeRead,
)
def merge_repair_application_code_change_endpoint(
    run_id: str,
    application_id: str,
    change_id: str,
    payload: CodeRepairMergeRequest,
    request: Request,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("executor", "qa_lead")),
) -> CodeRepairChangeRead:
    """响应代码修复合并请求，在门禁满足时同步合并远端 PR/MR。"""
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="application settings are not configured",
        )
    change = get_code_repair_change(session, change_id)
    if change.run_id != run_id or change.application_id != application_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"code repair change {change_id!r} not found")
    return merge_code_repair_change(session, run_id, change_id, payload, actor, settings)


@router.post(
    "/{run_id}/repair-applications/{application_id}/code-changes/{change_id}/merge/commands",
    response_model=WorkerCommandRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def request_repair_application_code_change_merge_command_endpoint(
    run_id: str,
    application_id: str,
    change_id: str,
    payload: CodeRepairMergeCommandRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("executor", "qa_lead")),
) -> WorkerCommandRead:
    """响应代码修复合并命令请求，投递后台命令并保留人工可追踪的门禁。"""
    session_factory = getattr(request.app.state, "session_factory", None)
    settings = getattr(request.app.state, "settings", None)
    if session_factory is None or settings is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="worker dependencies are not configured",
        )
    change = get_code_repair_change(session, change_id)
    if change.run_id != run_id or change.application_id != application_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"code repair change {change_id!r} not found")
    command = request_code_repair_merge(session, run_id, change_id, payload, actor)
    session.commit()
    background_tasks.add_task(
        process_worker_command,
        session_factory,
        settings,
        command_id=command.command_id,
    )
    return command


@router.post(
    "/{run_id}/repair-applications/{application_id}/code-changes/{change_id}/sync-status",
    response_model=CodeRepairChangeRead,
)
def sync_repair_application_code_change_status_endpoint(
    run_id: str,
    application_id: str,
    change_id: str,
    request: Request,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("executor", "qa_lead", "reviewer")),
) -> CodeRepairChangeRead:
    """响应代码修复状态同步请求，立即拉取远端 PR/MR 状态并更新平台记录。"""
    settings = getattr(request.app.state, "settings", None)
    change = get_code_repair_change(session, change_id)
    if change.run_id != run_id or change.application_id != application_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"code repair change {change_id!r} not found")
    return sync_code_repair_change_status(session, run_id, change_id, actor, settings=settings)


@router.post(
    "/{run_id}/repair-applications/{application_id}/code-changes/{change_id}/sync-status/commands",
    response_model=WorkerCommandRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def request_repair_application_code_change_status_sync_command_endpoint(
    run_id: str,
    application_id: str,
    change_id: str,
    payload: CodeRepairStatusSyncRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("executor", "qa_lead", "reviewer")),
) -> WorkerCommandRead:
    """响应代码修复状态同步命令请求，投递后台命令异步刷新远端状态。"""
    session_factory = getattr(request.app.state, "session_factory", None)
    settings = getattr(request.app.state, "settings", None)
    if session_factory is None or settings is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="worker dependencies are not configured",
        )
    change = get_code_repair_change(session, change_id)
    if change.run_id != run_id or change.application_id != application_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"code repair change {change_id!r} not found")
    command = request_code_repair_status_sync(session, run_id, change_id, payload, actor)
    session.commit()
    background_tasks.add_task(
        process_worker_command,
        session_factory,
        settings,
        command_id=command.command_id,
    )
    return command


@router.post("/{run_id}/dry-runs", response_model=DryRunRead, status_code=status.HTTP_201_CREATED)
def create_dry_run_endpoint(
    run_id: str,
    payload: DryRunCreate,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("repair_advisor", "qa_lead", "reviewer")),
) -> DryRunRead:
    """响应 POST /{run_id}/dry-runs，校验请求体后创建或更新dry-run 运行并提交事务。"""
    return create_dry_run(session, run_id, payload, actor)
