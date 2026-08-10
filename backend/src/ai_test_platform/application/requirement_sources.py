"""Requirement source application services."""

from __future__ import annotations

from base64 import b64decode
from binascii import Error as Base64DecodeError
from hashlib import sha256
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_test_platform.api.deps import ActorContext
from ai_test_platform.api.schemas import (
    FunctionalCaseGenerationRunRead,
    RequirementSourceCreate,
    RequirementSourceRead,
    RequirementSourceUpdate,
    RequirementSourceUploadCreate,
)
from ai_test_platform.application.audit import record_audit_event
from ai_test_platform.application.common import _apply_pagination, make_id
from ai_test_platform.application.functional_case_exports import (
    _write_functional_cases_template_xlsx,
    _write_generation_cases_xlsx,
    _write_generation_test_points_xmind,
)
from ai_test_platform.application.requirement_source_files import (
    _docx_embedded_assets,
    _extract_uploaded_text,
    _ocr_image_file,
    _requirement_source_root,
    _unique_upload_path,
    _uploaded_file_kind,
    _uploaded_metric_definitions,
    _uploaded_source_reference,
)
from ai_test_platform.application.serializers import (
    serialize_functional_case_generation_run,
    serialize_requirement_source,
)
from ai_test_platform.domain.enums import AuditOutcome
from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.infrastructure.db.models.test_case import (
    FunctionalCaseGenerationRun,
    FunctionalTestCase,
    RequirementSource,
)
from ai_test_platform.infrastructure.storage.artifacts import sync_artifact_path
from ai_test_platform.settings import Settings


def _make_unique_requirement_source_id(session: Session, source_id: str | None) -> str:
    """根据标题生成需求源 ID，并在冲突时追加序号保证唯一。"""
    requested = (source_id or "").strip()
    if requested:
        return requested

    for _ in range(10):
        generated = make_id("SRC")
        existing = session.scalar(select(RequirementSource.id).where(RequirementSource.source_id == generated))
        if existing is None:
            return generated
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="unable to allocate a unique requirement source id",
    )


def list_requirement_sources(
    session: Session,
    *,
    source_type: str | None = None,
    offset: int = 0,
    limit: int = 100,
) -> list[RequirementSourceRead]:
    """按筛选条件和分页参数查询需求源列表，返回给 API 层或前端列表页使用。"""
    query = select(RequirementSource).where(RequirementSource.deleted_at.is_(None))
    if source_type is not None:
        query = query.where(RequirementSource.source_type == source_type)
    query = _apply_pagination(query.order_by(RequirementSource.created_at.desc(), RequirementSource.source_id.desc()), offset=offset, limit=limit)
    return [serialize_requirement_source(source) for source in session.scalars(query)]


def create_requirement_source(
    session: Session,
    payload: RequirementSourceCreate,
    actor: ActorContext,
) -> RequirementSourceRead:
    """校验输入和依赖关系后创建需求源记录，并准备审计、后台命令或返回值。"""
    source_id = _make_unique_requirement_source_id(session, payload.source_id)
    existing = session.scalar(select(RequirementSource.id).where(RequirementSource.source_id == source_id))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"requirement source {source_id!r} already exists")
    source = RequirementSource(
        source_id=source_id,
        source_type=payload.source_type,
        title=payload.title,
        content_text=payload.content_text,
        file_refs_json=payload.file_refs,
        metadata_json=payload.metadata,
        payload_json={**payload.model_dump(mode="json"), "source_id": source_id},
    )
    session.add(source)
    session.flush()
    record_audit_event(
        session,
        trace_id=make_id("TRACE"),
        actor=actor.actor,
        action="requirement_source_created",
        resource_type="requirement_source",
        resource_id=source.source_id,
        outcome=AuditOutcome.SUCCESS,
        details={"source_type": source.source_type, "title": source.title},
    )
    return serialize_requirement_source(source)


def get_requirement_source(session: Session, source_id: str) -> RequirementSourceRead:
    """按标识读取需求源记录；缺失时保持调用方约定的错误或空值语义。"""
    source = session.scalar(select(RequirementSource).where(RequirementSource.source_id == source_id, RequirementSource.deleted_at.is_(None)))
    if source is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"requirement source {source_id!r} not found")
    return serialize_requirement_source(source)


def update_requirement_source(
    session: Session,
    source_id: str,
    payload: RequirementSourceUpdate,
    actor: ActorContext,
) -> RequirementSourceRead:
    """更新需求源正文、标题和元数据；source_id 保持不变以免破坏下游用例关联。"""
    source = session.scalar(select(RequirementSource).where(RequirementSource.source_id == source_id, RequirementSource.deleted_at.is_(None)))
    if source is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"requirement source {source_id!r} not found")

    source.source_type = payload.source_type
    source.title = payload.title
    source.content_text = payload.content_text
    source.file_refs_json = list(payload.file_refs)
    source.metadata_json = payload.metadata
    source.row_version += 1
    source.payload_json = {
        **(source.payload_json or {}),
        **payload.model_dump(mode="json"),
        "source_id": source.source_id,
        "updated_by": actor.actor,
        "row_version": source.row_version,
    }
    session.flush()
    record_audit_event(
        session,
        trace_id=make_id("TRACE"),
        actor=actor.actor,
        action="requirement_source_updated",
        resource_type="requirement_source",
        resource_id=source.source_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "source_id": source.source_id,
            "source_type": source.source_type,
            "title": source.title,
            "row_version": source.row_version,
        },
    )
    return serialize_requirement_source(source)


def delete_requirement_source(session: Session, source_id: str, actor: ActorContext) -> RequirementSourceRead:
    """将需求源标记为删除、归档或失效，并保留审计可追踪的状态变化。"""
    source = session.scalar(select(RequirementSource).where(RequirementSource.source_id == source_id, RequirementSource.deleted_at.is_(None)))
    if source is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"requirement source {source_id!r} not found")

    now = utcnow()
    source.deleted_at = now
    source.row_version += 1
    generation_runs = list(
        session.scalars(
            select(FunctionalCaseGenerationRun).where(
                FunctionalCaseGenerationRun.source_id == source_id,
                FunctionalCaseGenerationRun.deleted_at.is_(None),
            )
        )
    )
    functional_cases = list(
        session.scalars(
            select(FunctionalTestCase).where(
                FunctionalTestCase.source_id == source_id,
                FunctionalTestCase.deleted_at.is_(None),
            )
        )
    )
    for run in generation_runs:
        run.deleted_at = now
        run.row_version += 1
    for functional_case in functional_cases:
        functional_case.deleted_at = now
        functional_case.row_version += 1
    session.flush()
    record_audit_event(
        session,
        trace_id=make_id("TRACE"),
        actor=actor.actor,
        action="requirement_source_deleted",
        resource_type="requirement_source",
        resource_id=source.source_id,
        outcome=AuditOutcome.SUCCESS,
        details={
            "source_id": source.source_id,
            "row_version": source.row_version,
            "generation_runs_deleted": len(generation_runs),
            "functional_cases_deleted": len(functional_cases),
        },
    )
    return serialize_requirement_source(source)


def list_functional_case_generation_runs(
    session: Session,
    *,
    source_id: str,
    limit: int = 50,
) -> list[FunctionalCaseGenerationRunRead]:
    """按需求源查询最近的功能用例生成运行，供前端展示生成历史和导出入口。"""
    source_exists = session.scalar(select(RequirementSource.id).where(RequirementSource.source_id == source_id, RequirementSource.deleted_at.is_(None)))
    if source_exists is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"requirement source {source_id!r} not found")
    query = (
        select(FunctionalCaseGenerationRun)
        .where(FunctionalCaseGenerationRun.source_id == source_id, FunctionalCaseGenerationRun.deleted_at.is_(None))
        .order_by(FunctionalCaseGenerationRun.created_at.desc(), FunctionalCaseGenerationRun.generation_id.desc())
        .limit(limit)
    )
    return [serialize_functional_case_generation_run(run) for run in session.scalars(query)]


def functional_case_generation_export_path(
    session: Session,
    settings: Settings,
    *,
    source_id: str,
    generation_id: str,
    export_format: str,
) -> Path:
    """为已完成的功能用例生成记录创建 xlsx/xmind 导出文件，并同步到产物根目录。"""
    run = session.scalar(
        select(FunctionalCaseGenerationRun).where(
            FunctionalCaseGenerationRun.source_id == source_id,
            FunctionalCaseGenerationRun.generation_id == generation_id,
            FunctionalCaseGenerationRun.deleted_at.is_(None),
        )
    )
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"functional case generation run {generation_id!r} not found",
        )
    if run.status != "completed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"functional case generation run {generation_id!r} is not completed",
        )

    export_root = _requirement_source_root(settings, source_id) / "generation-runs" / generation_id
    export_root.mkdir(parents=True, exist_ok=True)
    if export_format == "xlsx":
        path = export_root / f"{generation_id}-test-cases.xlsx"
        _write_generation_cases_xlsx(path, run)
    elif export_format == "xmind":
        path = export_root / f"{generation_id}-test-points.xmind"
        _write_generation_test_points_xmind(path, run)
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"unsupported export format: {export_format!r}",
        )
    sync_artifact_path(settings, path)
    return path


def functional_cases_export_path(
    session: Session,
    settings: Settings,
    *,
    source_id: str,
) -> Path:
    """把指定需求源下已落库的功能用例导出为导入模板 Excel。"""
    source = session.scalar(
        select(RequirementSource).where(
            RequirementSource.source_id == source_id,
            RequirementSource.deleted_at.is_(None),
        )
    )
    if source is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"requirement source {source_id!r} not found")

    rows = list(
        session.scalars(
            select(FunctionalTestCase)
            .where(
                FunctionalTestCase.source_id == source_id,
                FunctionalTestCase.deleted_at.is_(None),
            )
            .order_by(FunctionalTestCase.created_at.asc(), FunctionalTestCase.functional_case_id.asc())
        )
    )
    export_root = _requirement_source_root(settings, source_id) / "functional-cases"
    export_root.mkdir(parents=True, exist_ok=True)
    path = export_root / f"{source_id}-test-cases.xlsx"
    _write_functional_cases_template_xlsx(path, source, rows)
    sync_artifact_path(settings, path)
    return path


def create_requirement_source_from_upload(
    session: Session,
    payload: RequirementSourceUploadCreate,
    actor: ActorContext,
    settings: Settings,
) -> RequirementSourceRead:
    """校验输入和依赖关系后创建需求源上传记录，并准备审计、后台命令或返回值。"""
    source_id = _make_unique_requirement_source_id(session, payload.source_id)
    existing = session.scalar(select(RequirementSource.id).where(RequirementSource.source_id == source_id))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"requirement source {source_id!r} already exists")
    if not payload.files:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="at least one uploaded file is required")

    source_root = _requirement_source_root(settings, source_id)
    source_root.mkdir(parents=True, exist_ok=True)
    stored_refs: list[str] = []
    extracted_blocks: list[str] = []
    upload_manifest: list[dict[str, Any]] = []
    normalization_warnings: list[str] = []
    source_references: list[dict[str, Any]] = []
    image_index: list[dict[str, Any]] = []
    metric_definitions: list[dict[str, Any]] = []

    for file in payload.files:
        try:
            raw = b64decode(file.content_base64, validate=True)
        except (Base64DecodeError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"uploaded file {file.filename!r} content_base64 is invalid",
            ) from exc
        safe_name = Path(file.filename).name or "uploaded"
        stored_path = _unique_upload_path(source_root, safe_name)
        safe_name = stored_path.name
        stored_path.write_bytes(raw)
        stored_refs.append(str(stored_path))
        text = _extract_uploaded_text(safe_name, file.mime_type, raw)
        file_kind = _uploaded_file_kind(safe_name, file.mime_type)
        docx_assets = (
            _docx_embedded_assets(filename=safe_name, content=raw, target_root=source_root)
            if file_kind == "docx"
            else {"images": [], "embeddings": []}
        )
        if text:
            extracted_blocks.append(f"### {safe_name}\n{text}")
            source_references.append(_uploaded_source_reference(safe_name, text))
            metric_definitions.extend(_uploaded_metric_definitions(safe_name, text))
        elif file_kind != "image":
            normalization_warnings.append(f"{safe_name}: 未能抽取可读文本")
        if file_kind == "image":
            ocr = _ocr_image_file(stored_path)
            ocr_text = str(ocr.get("text") or "")
            if ocr_text:
                extracted_blocks.append(f"### {safe_name} / OCR\n{ocr_text}")
                source_references.append(_uploaded_source_reference(f"{safe_name}/ocr", ocr_text))
                metric_definitions.extend(_uploaded_metric_definitions(safe_name, ocr_text))
            elif ocr.get("warning"):
                normalization_warnings.append(f"{safe_name}: {ocr['warning']}")
            image_index.append(
                {
                    "image_id": f"IMG-{len(image_index) + 1:03d}",
                    "filename": safe_name,
                    "path": str(stored_path),
                    "mime_type": file.mime_type,
                    "size_bytes": len(raw),
                    "description": "上传图片，已尝试 OCR；如无文本需人工标注后用于需求证据",
                    "ocr_status": ocr.get("status"),
                    "ocr_engine": ocr.get("engine"),
                    "ocr_language": ocr.get("language"),
                    "ocr_text": ocr_text,
                    "ocr_warning": ocr.get("warning") or "",
                }
            )
        for image in docx_assets["images"]:
            image_path = Path(str(image.get("path") or ""))
            ocr = _ocr_image_file(image_path) if image_path.exists() else {"status": "unavailable", "text": "", "engine": "tesseract", "warning": "extracted image file not found; OCR skipped"}
            ocr_text = str(ocr.get("text") or "")
            if ocr_text:
                extracted_blocks.append(f"### {safe_name} / {image['filename']} / OCR\n{ocr_text}")
                source_references.append(_uploaded_source_reference(f"{safe_name}/{image['filename']}/ocr", ocr_text))
                metric_definitions.extend(_uploaded_metric_definitions(str(image["filename"]), ocr_text))
            elif ocr.get("warning"):
                normalization_warnings.append(f"{safe_name}/{image['filename']}: {ocr['warning']}")
            image_index.append(
                {
                    "image_id": f"IMG-{len(image_index) + 1:03d}",
                    **image,
                    "ocr_status": ocr.get("status"),
                    "ocr_engine": ocr.get("engine"),
                    "ocr_language": ocr.get("language"),
                    "ocr_text": ocr_text,
                    "ocr_warning": ocr.get("warning") or "",
                }
            )
        for embedding in docx_assets["embeddings"]:
            extracted_text = str(embedding.get("extracted_text") or "")
            if extracted_text:
                extracted_blocks.append(f"### {safe_name} / {embedding['filename']}\n{extracted_text}")
                source_references.append(_uploaded_source_reference(f"{safe_name}/{embedding['filename']}", extracted_text))
                metric_definitions.extend(_uploaded_metric_definitions(str(embedding["filename"]), extracted_text))
            else:
                normalization_warnings.append(f"{safe_name}: 内嵌对象 {embedding['filename']} 暂不支持自动解析")
        upload_manifest.append(
            {
                "filename": safe_name,
                "mime_type": file.mime_type,
                "bytes": len(raw),
                "path": str(stored_path),
                "sha256": f"sha256:{sha256(raw).hexdigest()}",
                "file_kind": file_kind,
                "text_extracted": bool(text),
                "embedded_images": len(docx_assets["images"]),
                "embedded_objects": len(docx_assets["embeddings"]),
            }
        )

    sync_artifact_path(settings, source_root)
    title = payload.title or payload.files[0].filename
    content_text = "\n\n".join(extracted_blocks) if extracted_blocks else None
    document_normalization = {
        "format": "markdown",
        "status": "needs_work" if normalization_warnings else "ready",
        "warnings": normalization_warnings,
        "source_references": source_references,
        "image_index": image_index,
        "metric_definitions": metric_definitions,
        "markdown_summary": {
            "block_count": len(extracted_blocks),
            "char_count": len(content_text or ""),
            "has_images": bool(image_index),
            "has_metric_hints": bool(metric_definitions),
        },
    }
    metadata_json = {
        **payload.metadata,
        "upload_files": upload_manifest,
        "document_normalization": document_normalization,
    }
    source = RequirementSource(
        source_id=source_id,
        source_type=payload.source_type,
        title=title,
        content_text=content_text,
        file_refs_json=stored_refs,
        metadata_json=metadata_json,
        payload_json={
            "source_id": source_id,
            "source_type": payload.source_type,
            "title": title,
            "metadata": payload.metadata,
            "upload_files": upload_manifest,
            "document_normalization": document_normalization,
        },
    )
    session.add(source)
    session.flush()
    record_audit_event(
        session,
        trace_id=make_id("TRACE"),
        actor=actor.actor,
        action="requirement_source_uploaded",
        resource_type="requirement_source",
        resource_id=source.source_id,
        outcome=AuditOutcome.SUCCESS,
        details={"source_type": source.source_type, "title": source.title, "file_count": len(payload.files)},
    )
    return serialize_requirement_source(source)
