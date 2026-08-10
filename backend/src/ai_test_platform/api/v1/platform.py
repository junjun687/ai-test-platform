from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import Field
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ai_test_platform.api.auth import KNOWN_ACTOR_ROLES
from ai_test_platform.api.deps import ActorContext, get_session, require_roles
from ai_test_platform.api.schemas import APIModel, FunctionalTestCaseRead
from ai_test_platform.application.services import make_id, serialize_functional_test_case
from ai_test_platform.infrastructure.db.base import utcnow
from ai_test_platform.infrastructure.db.models.execution import ExecutionRun
from ai_test_platform.infrastructure.db.models.test_case import (
    ExecutableSpec,
    FunctionalCaseGenerationRun,
    FunctionalTestCase,
    RequirementSource,
)
from ai_test_platform.infrastructure.runtime_env import default_secrets_env_path, write_secrets_env
from ai_test_platform.settings import Settings, is_configured_secret

router = APIRouter()


class AccessRoleRead(APIModel):
    role: str
    label: str


class AccessPrincipalRead(APIModel):
    token_hint: str
    actor: str
    roles: list[str] = Field(default_factory=list)
    tenant_id: str = "default"


class AccessPrincipalUpdate(APIModel):
    token: str = Field(min_length=1)
    actor: str = Field(min_length=1)
    roles: list[str] = Field(default_factory=list)
    tenant_id: str = "default"


class AccessControlRead(APIModel):
    auth_required: bool
    dev_headers_enabled: bool
    restart_required: bool = True
    secrets_env_path: str
    roles: list[AccessRoleRead]
    principals: list[AccessPrincipalRead]


class AccessControlUpdate(APIModel):
    principals: list[AccessPrincipalUpdate] = Field(default_factory=list)


class AccessPrincipalDelete(APIModel):
    token: str = Field(min_length=1)


TemplateType = Literal["prompt", "agent", "skill", "excel"]
TemplateStatus = Literal["draft", "active", "archived"]


class GenerationTemplateCreate(APIModel):
    template_id: str | None = None
    name: str = Field(min_length=1)
    template_type: TemplateType
    content: str = ""
    notes: str | None = None
    status: TemplateStatus = "draft"


class GenerationTemplateVersionCreate(APIModel):
    content: str
    notes: str | None = None
    status: TemplateStatus = "draft"


class GenerationTemplateRead(APIModel):
    template_id: str
    name: str
    template_type: TemplateType
    version: int
    status: TemplateStatus
    content: str
    notes: str | None = None
    created_at: str
    updated_at: str


class EnvironmentHealthCheckRead(APIModel):
    component: str
    status: Literal["ok", "warning", "error"]
    detail: str
    checked_at: str


class EnvironmentHealthRead(APIModel):
    status: Literal["ok", "warning", "error"]
    checked_at: str
    checks: list[EnvironmentHealthCheckRead]


class RequirementLineageRead(APIModel):
    source: dict[str, Any]
    generation_runs: list[dict[str, Any]] = Field(default_factory=list)
    functional_cases: list[dict[str, Any]] = Field(default_factory=list)
    executable_specs: list[dict[str, Any]] = Field(default_factory=list)
    execution_runs: list[dict[str, Any]] = Field(default_factory=list)
    summary: dict[str, Any] = Field(default_factory=dict)


class FunctionalCaseReviewCommentCreate(APIModel):
    comment: str = Field(min_length=1)
    decision: Literal["comment", "request_changes", "approve"] = "comment"
    new_review_status: Literal["generated", "reviewed", "approved", "archived"] | None = None
    return_reason: str | None = None


class FunctionalCaseReviewCommentRead(APIModel):
    comment_id: str
    actor: str
    roles: list[str] = Field(default_factory=list)
    comment: str
    decision: str
    return_reason: str | None = None
    previous_review_status: str | None = None
    new_review_status: str | None = None
    created_at: str


class FunctionalCaseReviewThreadRead(APIModel):
    functional_case: FunctionalTestCaseRead
    comments: list[FunctionalCaseReviewCommentRead] = Field(default_factory=list)
    history: list[dict[str, Any]] = Field(default_factory=list)


@router.get("/access-control", response_model=AccessControlRead)
def get_access_control(request: Request, _actor: ActorContext = Depends(require_roles("admin"))) -> AccessControlRead:
    """响应 GET /access-control，读取指定访问控制控制并保持不存在时的 404 语义。"""
    return _read_access_control(_settings(request))


@router.put("/access-control", response_model=AccessControlRead)
def update_access_control(
    payload: AccessControlUpdate,
    request: Request,
    _actor: ActorContext = Depends(require_roles("admin")),
) -> AccessControlRead:
    """响应 PUT /access-control，应用请求体中的变更并返回更新后的访问控制控制。"""
    settings = _settings(request)
    token_map = {
        principal.token: {
            "actor": principal.actor,
            "roles": _clean_roles(principal.roles),
            "tenant_id": principal.tenant_id or settings.auth_default_tenant_id,
        }
        for principal in payload.principals
    }
    raw = json.dumps(token_map, ensure_ascii=False, sort_keys=True) if token_map else None
    settings.auth_token_map_json = raw
    try:
        write_secrets_env({"AUTH_TOKEN_MAP_JSON": raw})
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc
    return _read_access_control(settings)


@router.post("/access-control/principals", response_model=AccessControlRead, status_code=status.HTTP_201_CREATED)
def upsert_access_principal(
    payload: AccessPrincipalUpdate,
    request: Request,
    _actor: ActorContext = Depends(require_roles("admin")),
) -> AccessControlRead:
    """响应 POST /access-control/principals，校验请求体后创建或更新upsert 访问控制主体并提交事务。"""
    settings = _settings(request)
    token_map = _token_map(settings.auth_token_map_json)
    token_map[payload.token] = {
        "actor": payload.actor,
        "roles": _clean_roles(payload.roles),
        "tenant_id": payload.tenant_id or settings.auth_default_tenant_id,
    }
    _write_token_map(settings, token_map)
    return _read_access_control(settings)


@router.post("/access-control/principals/delete", response_model=AccessControlRead)
def delete_access_principal(
    payload: AccessPrincipalDelete,
    request: Request,
    _actor: ActorContext = Depends(require_roles("admin")),
) -> AccessControlRead:
    """响应 POST /access-control/principals/delete，执行访问控制主体删除或失效并提交审计可追踪的事务。"""
    settings = _settings(request)
    token_map = _token_map(settings.auth_token_map_json)
    token_map.pop(payload.token, None)
    _write_token_map(settings, token_map)
    return _read_access_control(settings)


@router.get("/generation-templates", response_model=list[GenerationTemplateRead])
def list_generation_templates(
    latest_only: bool = Query(default=True),
    _actor: ActorContext = Depends(require_roles("admin", "qa_lead")),
) -> list[GenerationTemplateRead]:
    """返回测试用例生成模板列表，让前端管理不同来源的生成策略。"""
    rows = _load_templates()
    if latest_only:
        latest: dict[str, dict[str, Any]] = {}
        for row in rows:
            current = latest.get(row["template_id"])
            if current is None or int(row["version"]) > int(current["version"]):
                latest[row["template_id"]] = row
        rows = list(latest.values())
    return [_template_read(row) for row in sorted(rows, key=lambda item: (item["template_type"], item["template_id"], -int(item["version"])))]


@router.post("/generation-templates", response_model=GenerationTemplateRead, status_code=status.HTTP_201_CREATED)
def create_generation_template(
    payload: GenerationTemplateCreate,
    _actor: ActorContext = Depends(require_roles("admin", "qa_lead")),
) -> GenerationTemplateRead:
    """创建新的生成模板，并写入模板适用范围、提示词和启用状态。"""
    rows = _load_templates()
    template_id = (payload.template_id or make_id("TPL")).strip()
    if any(row["template_id"] == template_id and int(row["version"]) == 1 for row in rows):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"template {template_id!r} already exists")
    now = utcnow().isoformat()
    row = {
        "template_id": template_id,
        "name": payload.name,
        "template_type": payload.template_type,
        "version": 1,
        "status": payload.status,
        "content": payload.content,
        "notes": payload.notes,
        "created_at": now,
        "updated_at": now,
    }
    rows.append(row)
    _save_templates(rows)
    return _template_read(row)


@router.post("/generation-templates/{template_id}/versions", response_model=GenerationTemplateRead, status_code=status.HTTP_201_CREATED)
def create_generation_template_version(
    template_id: str,
    payload: GenerationTemplateVersionCreate,
    _actor: ActorContext = Depends(require_roles("admin", "qa_lead")),
) -> GenerationTemplateRead:
    """给既有生成模板追加版本，保留历史模板并启用新的生成规则。"""
    rows = _load_templates()
    versions = [row for row in rows if row["template_id"] == template_id]
    if not versions:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"template {template_id!r} not found")
    base = max(versions, key=lambda row: int(row["version"]))
    now = utcnow().isoformat()
    row = {
        **base,
        "version": int(base["version"]) + 1,
        "status": payload.status,
        "content": payload.content,
        "notes": payload.notes,
        "created_at": now,
        "updated_at": now,
    }
    rows.append(row)
    _save_templates(rows)
    return _template_read(row)


@router.post("/environment-health/checks", response_model=EnvironmentHealthRead)
def run_environment_health_checks(
    request: Request,
    session: Session = Depends(get_session),
    _actor: ActorContext = Depends(require_roles("admin", "qa_lead", "executor")),
) -> EnvironmentHealthRead:
    """响应 POST /environment-health/checks，触发environmenthealth 检查动作并返回可追踪结果。"""
    settings = _settings(request)
    checked_at = utcnow().isoformat()
    checks = [
        _database_health(session, checked_at),
        _llm_health(settings, checked_at),
        _hercules_health(settings, checked_at),
        _appium_health(checked_at),
        _api_executor_health(checked_at),
    ]
    rank = {"ok": 0, "warning": 1, "error": 2}
    overall = max((check.status for check in checks), key=lambda value: rank[value])
    return EnvironmentHealthRead(status=overall, checked_at=checked_at, checks=checks)


@router.get("/requirement-sources/{source_id}/lineage", response_model=RequirementLineageRead)
def get_requirement_lineage(
    source_id: str,
    session: Session = Depends(get_session),
    _actor: ActorContext = Depends(require_roles("qa_lead", "reviewer", "executor")),
) -> RequirementLineageRead:
    """响应 GET /requirement-sources/{source_id}/lineage，读取指定需求血缘并保持不存在时的 404 语义。"""
    source = session.scalar(select(RequirementSource).where(RequirementSource.source_id == source_id, RequirementSource.deleted_at.is_(None)))
    if source is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"requirement source {source_id!r} not found")
    generation_runs = list(session.scalars(select(FunctionalCaseGenerationRun).where(FunctionalCaseGenerationRun.source_id == source_id).order_by(FunctionalCaseGenerationRun.created_at.desc())))
    functional_cases = list(session.scalars(select(FunctionalTestCase).where(FunctionalTestCase.source_id == source_id, FunctionalTestCase.deleted_at.is_(None)).order_by(FunctionalTestCase.created_at.desc())))
    functional_case_ids = [case.functional_case_id for case in functional_cases]
    specs = list(session.scalars(select(ExecutableSpec).where(ExecutableSpec.functional_case_id.in_(functional_case_ids), ExecutableSpec.deleted_at.is_(None)).order_by(ExecutableSpec.created_at.desc()))) if functional_case_ids else []
    spec_ids = [spec.spec_id for spec in specs]
    run_query = select(ExecutionRun).order_by(ExecutionRun.created_at.desc())
    if functional_case_ids or spec_ids:
        run_query = run_query.where((ExecutionRun.functional_case_id.in_(functional_case_ids)) | (ExecutionRun.executable_spec_id.in_(spec_ids)))
        runs = list(session.scalars(run_query))
    else:
        runs = []
    return RequirementLineageRead(
        source={"source_id": source.source_id, "title": source.title, "source_type": source.source_type, "created_at": _iso(source.created_at)},
        generation_runs=[_generation_row(row) for row in generation_runs],
        functional_cases=[_functional_case_row(row) for row in functional_cases],
        executable_specs=[_spec_row(row) for row in specs],
        execution_runs=[_run_row(row) for row in runs],
        summary={
            "generation_runs": len(generation_runs),
            "functional_cases": len(functional_cases),
            "executable_specs": len(specs),
            "execution_runs": len(runs),
            "run_statuses": dict(Counter(run.status for run in runs)),
        },
    )


@router.get("/functional-cases/{functional_case_id}/review-comments", response_model=FunctionalCaseReviewThreadRead)
def list_functional_case_review_comments(
    functional_case_id: str,
    version: int | None = Query(default=None, ge=1),
    session: Session = Depends(get_session),
    _actor: ActorContext = Depends(require_roles("qa_lead", "reviewer")),
) -> FunctionalCaseReviewThreadRead:
    """响应 GET /functional-cases/{functional_case_id}/review-comments，按查询参数分页返回功能用例复核 comments列表。"""
    functional_case = _load_functional_case(session, functional_case_id, version)
    return _review_thread(functional_case)


@router.post("/functional-cases/{functional_case_id}/review-comments", response_model=FunctionalCaseReviewThreadRead, status_code=status.HTTP_201_CREATED)
def create_functional_case_review_comment(
    functional_case_id: str,
    payload: FunctionalCaseReviewCommentCreate,
    version: int | None = Query(default=None, ge=1),
    session: Session = Depends(get_session),
    actor: ActorContext = Depends(require_roles("qa_lead", "reviewer")),
) -> FunctionalCaseReviewThreadRead:
    """响应 POST /functional-cases/{functional_case_id}/review-comments，校验请求体后创建或更新功能用例复核 comment并提交事务。"""
    functional_case = _load_functional_case(session, functional_case_id, version)
    previous_status = functional_case.review_status
    if payload.new_review_status:
        functional_case.review_status = payload.new_review_status
    now = utcnow().isoformat()
    data = dict(functional_case.payload_json or {})
    comments = list(data.get("review_comments") or [])
    comment = {
        "comment_id": make_id("COMMENT"),
        "actor": actor.actor,
        "roles": list(actor.roles),
        "comment": payload.comment,
        "decision": payload.decision,
        "return_reason": payload.return_reason,
        "previous_review_status": previous_status,
        "new_review_status": functional_case.review_status,
        "created_at": now,
    }
    comments.append(comment)
    history = list(data.get("review_history") or [])
    history.append({
        "changed_at": now,
        "actor": actor.actor,
        "decision": payload.decision,
        "previous_review_status": previous_status,
        "new_review_status": functional_case.review_status,
        "return_reason": payload.return_reason,
    })
    data["review_comments"] = comments
    data["review_history"] = history
    data["latest_review"] = comment
    functional_case.payload_json = data
    session.flush()
    session.commit()
    return _review_thread(functional_case)


def _settings(request: Request) -> Settings:
    """封装API 层中的settings辅助计算，统一空值、类型和返回结构。"""
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="settings are not configured")
    return settings


def _read_access_control(settings: Settings) -> AccessControlRead:
    """读取访问控制控制内容并做空值、编码或格式兼容处理，供后续解析步骤使用。"""
    return AccessControlRead(
        auth_required=settings.auth_required,
        dev_headers_enabled=settings.auth_dev_headers_enabled,
        secrets_env_path=str(default_secrets_env_path()),
        roles=[AccessRoleRead(role=role, label=role) for role in sorted(KNOWN_ACTOR_ROLES | {"admin"})],
        principals=_principal_rows(settings.auth_token_map_json),
    )


def _token_map(raw: str | None) -> dict[str, dict[str, Any]]:
    """整理令牌映射表候选集合，供密钥解析、仓库匹配或状态同步使用。"""
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if not isinstance(parsed, dict):
        return {}
    token_map: dict[str, dict[str, Any]] = {}
    for token, value in parsed.items():
        if isinstance(value, list):
            token_map[str(token)] = {"actor": f"token:{str(token)[:8]}", "roles": [str(role) for role in value], "tenant_id": "default"}
        elif isinstance(value, dict):
            token_map[str(token)] = {
                "actor": str(value.get("actor") or f"token:{str(token)[:8]}"),
                "roles": [str(role) for role in value.get("roles") or []],
                "tenant_id": str(value.get("tenant_id") or "default"),
            }
    return token_map


def _write_token_map(settings: Settings, token_map: dict[str, dict[str, Any]]) -> None:
    """把令牌 map写入受控文件、产物目录或数据库记录，并返回后续可追踪的信息。"""
    raw = json.dumps(token_map, ensure_ascii=False, sort_keys=True) if token_map else None
    settings.auth_token_map_json = raw
    try:
        write_secrets_env({"AUTH_TOKEN_MAP_JSON": raw})
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc


def _principal_rows(raw: str | None) -> list[AccessPrincipalRead]:
    """把主体行记录压缩为前端表格、血缘图或报告使用的行结构。"""
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return []
    rows: list[AccessPrincipalRead] = []
    if not isinstance(parsed, dict):
        return rows
    for token, value in parsed.items():
        if isinstance(value, list):
            actor = f"token:{str(token)[:8]}"
            roles = [str(role) for role in value]
            tenant_id = "default"
        elif isinstance(value, dict):
            actor = str(value.get("actor") or f"token:{str(token)[:8]}")
            roles = [str(role) for role in value.get("roles") or []]
            tenant_id = str(value.get("tenant_id") or "default")
        else:
            continue
        rows.append(AccessPrincipalRead(token_hint=_token_hint(str(token)), actor=actor, roles=_clean_roles(roles), tenant_id=tenant_id))
    return rows


def _clean_roles(roles: list[str]) -> list[str]:
    """封装API 层中的clean 角色辅助计算，统一空值、类型和返回结构。"""
    allowed = KNOWN_ACTOR_ROLES | {"admin"}
    cleaned: list[str] = []
    for role in roles:
        normalized = role.strip()
        if normalized in allowed and normalized not in cleaned:
            cleaned.append(normalized)
    return cleaned


def _token_hint(token: str) -> str:
    """封装API 层中的令牌提示辅助计算，统一空值、类型和返回结构。"""
    return f"{token[:4]}...{token[-4:]}" if len(token) > 10 else "****"


def _templates_path() -> Path:
    """解析templates 路径并限制在平台受控目录或白名单范围内。"""
    return default_secrets_env_path().parent / "generation_templates.json"


def _load_templates() -> list[dict[str, Any]]:
    """从数据库、配置或文件中加载模板，并把缺失情况转换成调用方可处理的结果。"""
    path = _templates_path()
    if not path.exists():
        return []
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"failed to read generation templates: {path}") from exc
    return parsed if isinstance(parsed, list) else []


def _save_templates(rows: list[dict[str, Any]]) -> None:
    """封装API 层中的savetemplates辅助计算，统一空值、类型和返回结构。"""
    path = _templates_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _template_read(row: dict[str, Any]) -> GenerationTemplateRead:
    """封装API 层中的templateread辅助计算，统一空值、类型和返回结构。"""
    return GenerationTemplateRead(**row)


def _database_health(session: Session, checked_at: str) -> EnvironmentHealthCheckRead:
    """封装API 层中的databasehealth辅助计算，统一空值、类型和返回结构。"""
    try:
        session.execute(text("SELECT 1"))
        return EnvironmentHealthCheckRead(component="database", status="ok", detail="database reachable", checked_at=checked_at)
    except SQLAlchemyError as exc:
        return EnvironmentHealthCheckRead(component="database", status="error", detail=str(exc), checked_at=checked_at)


def _llm_health(settings: Settings, checked_at: str) -> EnvironmentHealthCheckRead:
    """封装API 层中的LLMhealth辅助计算，统一空值、类型和返回结构。"""
    if is_configured_secret(settings.testcase_llm_api_key):
        return EnvironmentHealthCheckRead(component="llm", status="ok", detail=f"{settings.testcase_llm_model or 'model'} configured", checked_at=checked_at)
    return EnvironmentHealthCheckRead(component="llm", status="warning", detail="TESTCASE_LLM_API_KEY is not configured", checked_at=checked_at)


def _hercules_health(settings: Settings, checked_at: str) -> EnvironmentHealthCheckRead:
    """封装API 层中的Herculeshealth辅助计算，统一空值、类型和返回结构。"""
    if settings.hercules_enabled and settings.hercules_command:
        return EnvironmentHealthCheckRead(component="hercules", status="ok", detail=settings.hercules_command, checked_at=checked_at)
    return EnvironmentHealthCheckRead(component="hercules", status="warning", detail="Hercules real mode is disabled; stub adapter is active", checked_at=checked_at)


def _appium_health(checked_at: str) -> EnvironmentHealthCheckRead:
    """封装API 层中的Appiumhealth辅助计算，统一空值、类型和返回结构。"""
    return EnvironmentHealthCheckRead(component="appium", status="ok", detail="Appium simulated adapter is available", checked_at=checked_at)


def _api_executor_health(checked_at: str) -> EnvironmentHealthCheckRead:
    """封装API 层中的API 执行器 health辅助计算，统一空值、类型和返回结构。"""
    return EnvironmentHealthCheckRead(component="api_direct", status="ok", detail="API direct executor is available when compiled artifact has api_request", checked_at=checked_at)


def _load_functional_case(session: Session, functional_case_id: str, version: int | None = None) -> FunctionalTestCase:
    """从数据库、配置或文件中加载功能用例，并把缺失情况转换成调用方可处理的结果。"""
    query = select(FunctionalTestCase).where(FunctionalTestCase.functional_case_id == functional_case_id, FunctionalTestCase.deleted_at.is_(None))
    if version is not None:
        query = query.where(FunctionalTestCase.version == version)
    else:
        query = query.order_by(FunctionalTestCase.version.desc())
    functional_case = session.scalar(query)
    if functional_case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"functional case {functional_case_id!r} not found")
    return functional_case


def _review_thread(functional_case: FunctionalTestCase) -> FunctionalCaseReviewThreadRead:
    """封装API 层中的复核 thread辅助计算，统一空值、类型和返回结构。"""
    data = functional_case.payload_json or {}
    return FunctionalCaseReviewThreadRead(
        functional_case=serialize_functional_test_case(functional_case),
        comments=[FunctionalCaseReviewCommentRead(**row) for row in data.get("review_comments") or []],
        history=list(data.get("review_history") or []),
    )


def _iso(value: Any) -> str | None:
    """封装API 层中的iso辅助计算，统一空值、类型和返回结构。"""
    return value.isoformat() if value is not None and hasattr(value, "isoformat") else None


def _generation_row(row: FunctionalCaseGenerationRun) -> dict[str, Any]:
    """把生成记录压缩为血缘页面使用的时间线节点。"""
    return {"generation_id": row.generation_id, "status": row.status, "mode": row.generation_mode, "case_count": row.case_count, "created_at": _iso(row.created_at)}


def _functional_case_row(row: FunctionalTestCase) -> dict[str, Any]:
    """把功能用例行记录压缩为前端表格、血缘图或报告使用的行结构。"""
    return {"functional_case_id": row.functional_case_id, "version": row.version, "title": row.title, "review_status": row.review_status, "risk_level": row.risk_level, "created_at": _iso(row.created_at)}


def _spec_row(row: ExecutableSpec) -> dict[str, Any]:
    """把规格行记录压缩为前端表格、血缘图或报告使用的行结构。"""
    return {"spec_id": row.spec_id, "functional_case_id": row.functional_case_id, "channel": row.channel, "executor": row.executor, "status": row.status, "created_at": _iso(row.created_at)}


def _run_row(row: ExecutionRun) -> dict[str, Any]:
    """串联行主流程中的准备、调用、等待和结果检查步骤。"""
    return {"run_id": row.run_id, "functional_case_id": row.functional_case_id, "executable_spec_id": row.executable_spec_id, "executor": row.executor, "status": row.status, "failure_count": row.failure_count, "created_at": _iso(row.created_at)}
