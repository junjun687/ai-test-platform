from __future__ import annotations

from pathlib import Path
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext, get_session, require_roles
from ai_test_platform.api.schemas import (
    BddCompileResult,
    ExecutableSpecBddBatchCompileRequest,
    ExecutableSpecBddBatchCompileResult,
    ExecutableSpecBddCompileRequest,
    ExecutableSpecCreate,
    ExecutableSpecDeriveRequest,
    ExecutableSpecDeriveResult,
    ExecutableSpecRead,
    FunctionalCaseGenerationRunRead,
    FunctionalCaseGenerationRequest,
    FunctionalCaseReviewRequest,
    FunctionalTestCaseCreate,
    FunctionalTestCaseRead,
    RequirementSourceCreate,
    RequirementSourceRead,
    RequirementSourceUpdate,
    RequirementSourceUploadCreate,
    WorkerCommandRead,
)
from ai_test_platform.application.services import (
    compile_executable_spec,
    compile_executable_specs_bdd_batch,
    create_executable_spec,
    create_functional_case_generation_command,
    create_functional_test_case,
    create_requirement_source,
    create_requirement_source_from_upload,
    delete_executable_spec,
    delete_requirement_source,
    derive_executable_specs_from_functional_cases,
    functional_case_generation_export_path,
    functional_cases_export_path,
    get_executable_spec,
    get_functional_test_case,
    get_requirement_source,
    list_executable_specs,
    list_functional_case_generation_runs,
    list_functional_test_cases,
    list_requirement_sources,
    review_functional_test_case,
    update_requirement_source,
)
from ai_test_platform.infrastructure.storage.artifacts import build_artifact_response
from ai_test_platform.workers.execution import process_worker_command


router = APIRouter()


@router.get("/requirement-sources", response_model=list[RequirementSourceRead])
def list_requirement_sources_endpoint(
    source_type: str | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    session: Session = Depends(get_session),
) -> list[RequirementSourceRead]:
    """响应 GET /requirement-sources，按查询参数分页返回需求源列表。"""
    return list_requirement_sources(session, source_type=source_type, offset=offset, limit=limit)


@router.post("/requirement-sources", response_model=RequirementSourceRead, status_code=status.HTTP_201_CREATED)
def create_requirement_source_endpoint(
    payload: RequirementSourceCreate,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("qa_lead")),
) -> RequirementSourceRead:
    """响应 POST /requirement-sources，校验请求体后创建或更新需求源并提交事务。"""
    result = create_requirement_source(session, payload, actor)
    session.commit()
    return result


@router.post("/requirement-sources/upload", response_model=RequirementSourceRead, status_code=status.HTTP_201_CREATED)
def upload_requirement_source_endpoint(
    payload: RequirementSourceUploadCreate,
    request: Request,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("qa_lead")),
) -> RequirementSourceRead:
    """响应 POST /requirement-sources/upload，接收已编码文件内容并完成需求源归一化、证据索引和入库。"""
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="application settings are not configured",
        )
    result = create_requirement_source_from_upload(session, payload, actor, settings)
    session.commit()
    return result


@router.get("/requirement-sources/{source_id}", response_model=RequirementSourceRead)
def get_requirement_source_endpoint(
    source_id: str,
    session: Session = Depends(get_session),
) -> RequirementSourceRead:
    """响应 GET /requirement-sources/{source_id}，读取指定需求源并保持不存在时的 404 语义。"""
    return get_requirement_source(session, source_id)


@router.put("/requirement-sources/{source_id}", response_model=RequirementSourceRead)
def update_requirement_source_endpoint(
    source_id: str,
    payload: RequirementSourceUpdate,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("qa_lead")),
) -> RequirementSourceRead:
    """响应 PUT /requirement-sources/{source_id}，更新需求源内容并保留下游关联。"""
    result = update_requirement_source(session, source_id, payload, actor)
    session.commit()
    return result


@router.get("/requirement-sources/{source_id}/evidence-images/{image_id}/file")
def get_requirement_source_evidence_image_file_endpoint(
    source_id: str,
    image_id: str,
    request: Request,
    disposition: Literal["inline", "attachment"] = Query(default="inline"),
    session: Session = Depends(get_session),
) -> FileResponse:
    """响应 GET /requirement-sources/{source_id}/evidence-images/{image_id}/file，从需求源图片索引定位证据图片并返回原始文件。"""
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="application settings are not configured",
        )
    source = get_requirement_source(session, source_id)
    metadata = source.metadata or {}
    normalization = metadata.get("document_normalization") if isinstance(metadata, dict) else None
    image_index = normalization.get("image_index") if isinstance(normalization, dict) else None
    if not isinstance(image_index, list):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"evidence image {image_id!r} is not available")

    for item in image_index:
        if not isinstance(item, dict) or str(item.get("image_id") or "") != image_id:
            continue
        path = str(item.get("path") or "")
        if not path:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"evidence image {image_id!r} has no file path")
        filename = Path(str(item.get("filename") or Path(path).name)).name
        media_type = str(item.get("mime_type") or "") or None
        return build_artifact_response(
            settings,
            Path(path),
            disposition=disposition,
            filename=filename,
            media_type=media_type,
        )

    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"evidence image {image_id!r} is not available")


@router.delete("/requirement-sources/{source_id}", response_model=RequirementSourceRead)
def delete_requirement_source_endpoint(
    source_id: str,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("qa_lead")),
) -> RequirementSourceRead:
    """响应 DELETE /requirement-sources/{source_id}，执行需求源删除或失效并提交审计可追踪的事务。"""
    result = delete_requirement_source(session, source_id, actor)
    session.commit()
    return result


@router.get("/requirement-sources/{source_id}/generation-runs", response_model=list[FunctionalCaseGenerationRunRead])
def list_functional_case_generation_runs_endpoint(
    source_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    session: Session = Depends(get_session),
) -> list[FunctionalCaseGenerationRunRead]:
    """响应 GET /requirement-sources/{source_id}/generation-runs，返回指定需求源最近的功能用例生成记录。"""
    return list_functional_case_generation_runs(session, source_id=source_id, limit=limit)


@router.get("/requirement-sources/{source_id}/generation-runs/{generation_id}/export")
def export_functional_case_generation_run_endpoint(
    source_id: str,
    generation_id: str,
    request: Request,
    format: Literal["xlsx", "xmind"] = Query(default="xlsx"),
    disposition: Literal["inline", "attachment"] = Query(default="attachment"),
    session: Session = Depends(get_session),
) -> FileResponse:
    """响应 GET /requirement-sources/{source_id}/generation-runs/{generation_id}/export，按 xlsx 或 xmind 返回本次生成的用例资产。"""
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="application settings are not configured",
        )
    path = functional_case_generation_export_path(
        session,
        settings,
        source_id=source_id,
        generation_id=generation_id,
        export_format=format,
    )
    media_type = (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        if format == "xlsx"
        else "application/vnd.xmind.workbook"
    )
    return build_artifact_response(settings, Path(path), disposition=disposition, filename=path.name, media_type=media_type)


@router.post(
    "/requirement-sources/{source_id}/generate-functional-cases",
    response_model=WorkerCommandRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def generate_functional_cases_from_requirement_source_endpoint(
    source_id: str,
    payload: FunctionalCaseGenerationRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("qa_lead")),
) -> WorkerCommandRead:
    """响应 POST /requirement-sources/{source_id}/generate-functional-cases，创建功能用例生成后台命令并立即调度 worker。"""
    session_factory = getattr(request.app.state, "session_factory", None)
    settings = getattr(request.app.state, "settings", None)
    if session_factory is None or settings is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="worker dependencies are not configured",
        )

    command = create_functional_case_generation_command(session, source_id, payload, actor)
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
    return command


@router.get("/functional-cases", response_model=list[FunctionalTestCaseRead])
def list_functional_test_cases_endpoint(
    source_id: str | None = Query(default=None),
    requirement_id: str | None = Query(default=None),
    review_status: str | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    session: Session = Depends(get_session),
) -> list[FunctionalTestCaseRead]:
    """响应 GET /functional-cases，按查询参数分页返回功能测试用例列表。"""
    return list_functional_test_cases(
        session,
        source_id=source_id,
        requirement_id=requirement_id,
        review_status=review_status,
        offset=offset,
        limit=limit,
    )


@router.get("/functional-cases/export")
def export_functional_test_cases_endpoint(
    request: Request,
    source_id: str = Query(...),
    disposition: Literal["inline", "attachment"] = Query(default="attachment"),
    session: Session = Depends(get_session),
) -> FileResponse:
    """响应 GET /functional-cases/export，导出指定需求源下已落库的功能用例 Excel 模板。"""
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="application settings are not configured",
        )
    path = functional_cases_export_path(session, settings, source_id=source_id)
    return build_artifact_response(
        settings,
        Path(path),
        disposition=disposition,
        filename=path.name,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@router.post("/functional-cases", response_model=FunctionalTestCaseRead, status_code=status.HTTP_201_CREATED)
def create_functional_test_case_endpoint(
    payload: FunctionalTestCaseCreate,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("qa_lead")),
) -> FunctionalTestCaseRead:
    """响应 POST /functional-cases，校验请求体后创建或更新功能测试用例并提交事务。"""
    result = create_functional_test_case(session, payload, actor)
    session.commit()
    return result


@router.post("/functional-cases/derive-executable-specs", response_model=ExecutableSpecDeriveResult)
def derive_executable_specs_from_functional_cases_endpoint(
    payload: ExecutableSpecDeriveRequest,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("qa_lead")),
) -> ExecutableSpecDeriveResult:
    """响应 POST /functional-cases/derive-executable-specs，把请求参数交给服务层并返回可执行规格功能用例结果。"""
    result = derive_executable_specs_from_functional_cases(session, payload, actor)
    session.commit()
    return result


@router.post("/functional-cases/{functional_case_id}/review", response_model=FunctionalTestCaseRead)
def review_functional_test_case_endpoint(
    functional_case_id: str,
    payload: FunctionalCaseReviewRequest,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("reviewer", "qa_lead")),
) -> FunctionalTestCaseRead:
    """响应 POST /functional-cases/{functional_case_id}/review，把请求参数交给服务层并返回功能测试用例结果。"""
    result = review_functional_test_case(session, functional_case_id, payload, actor)
    session.commit()
    return result


@router.get("/functional-cases/{functional_case_id}", response_model=FunctionalTestCaseRead)
def get_functional_test_case_endpoint(
    functional_case_id: str,
    version: int | None = Query(default=None, ge=1),
    session: Session = Depends(get_session),
) -> FunctionalTestCaseRead:
    """响应 GET /functional-cases/{functional_case_id}，读取指定功能测试用例并保持不存在时的 404 语义。"""
    return get_functional_test_case(session, functional_case_id, version)


@router.get("/executable-specs", response_model=list[ExecutableSpecRead])
def list_executable_specs_endpoint(
    functional_case_id: str | None = Query(default=None),
    channel: str | None = Query(default=None),
    executor: str | None = Query(default=None),
    status_value: str | None = Query(default=None, alias="status"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    session: Session = Depends(get_session),
) -> list[ExecutableSpecRead]:
    """响应 GET /executable-specs，按查询参数分页返回可执行规格列表。"""
    return list_executable_specs(
        session,
        functional_case_id=functional_case_id,
        channel=channel,
        executor=executor,
        status_value=status_value,
        offset=offset,
        limit=limit,
    )


@router.post("/executable-specs", response_model=ExecutableSpecRead, status_code=status.HTTP_201_CREATED)
def create_executable_spec_endpoint(
    payload: ExecutableSpecCreate,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("qa_lead")),
) -> ExecutableSpecRead:
    """响应 POST /executable-specs，校验请求体后创建或更新可执行规格并提交事务。"""
    result = create_executable_spec(session, payload, actor)
    session.commit()
    return result


@router.post("/executable-specs/compile-bdd", response_model=ExecutableSpecBddBatchCompileResult)
def compile_executable_specs_bdd_batch_endpoint(
    payload: ExecutableSpecBddBatchCompileRequest,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("qa_lead")),
) -> ExecutableSpecBddBatchCompileResult:
    """响应 POST /executable-specs/compile-bdd，把请求参数交给服务层并返回可执行规格 BDD 批次结果。"""
    result = compile_executable_specs_bdd_batch(session, payload, actor)
    session.commit()
    return result


@router.post("/executable-specs/{spec_id}/compile", response_model=BddCompileResult)
def compile_executable_spec_endpoint(
    spec_id: str,
    payload: ExecutableSpecBddCompileRequest,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("qa_lead", "reviewer")),
) -> BddCompileResult:
    """响应 POST /executable-specs/{spec_id}/compile，把请求参数交给服务层并返回可执行规格结果。"""
    result = compile_executable_spec(session, spec_id, payload, actor)
    session.commit()
    return result


@router.delete("/executable-specs/{spec_id}", response_model=ExecutableSpecRead)
def delete_executable_spec_endpoint(
    spec_id: str,
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("qa_lead")),
) -> ExecutableSpecRead:
    """响应 DELETE /executable-specs/{spec_id}，执行可执行规格删除或失效并提交审计可追踪的事务。"""
    result = delete_executable_spec(session, spec_id, actor)
    session.commit()
    return result


@router.get("/executable-specs/{spec_id}", response_model=ExecutableSpecRead)
def get_executable_spec_endpoint(
    spec_id: str,
    session: Session = Depends(get_session),
) -> ExecutableSpecRead:
    """响应 GET /executable-specs/{spec_id}，读取指定可执行规格并保持不存在时的 404 语义。"""
    return get_executable_spec(session, spec_id)
