from __future__ import annotations

from typing import Any

from sqlalchemy import Boolean, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, relationship, mapped_column

from ai_test_platform.infrastructure.db.base import Base, TimestampMixin


class TestCaseVersion(Base, TimestampMixin):
    __tablename__ = "test_case_versions"
    __table_args__ = (
        UniqueConstraint("case_id", "version"),
        Index("ix_test_case_versions_requirement_id_test_point_id", "requirement_id", "test_point_id"),
        Index("ix_test_case_versions_review_status_risk_level", "review_status", "risk_level"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    case_id: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    requirement_id: Mapped[str] = mapped_column(String(64), nullable=False)
    test_point_id: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    method: Mapped[str] = mapped_column(String(32), nullable=False, default="unknown")
    priority: Mapped[str] = mapped_column(String(4), nullable=False)
    automation_level: Mapped[str] = mapped_column(String(32), nullable=False, default="unknown")
    automation_candidate: Mapped[bool] = mapped_column(Boolean, nullable=False)
    executor_hint: Mapped[str] = mapped_column(String(32), nullable=False, default="auto_route")
    preconditions_json: Mapped[list[str]] = mapped_column("preconditions_json", JSON, nullable=False, default=list)
    steps_json: Mapped[list[str]] = mapped_column("steps_json", JSON, nullable=False, default=list)
    expected_results_json: Mapped[list[str]] = mapped_column("expected_results_json", JSON, nullable=False, default=list)
    data_requirements_json: Mapped[list[str]] = mapped_column("data_requirements_json", JSON, nullable=False, default=list)
    environment_requirements_json: Mapped[list[str]] = mapped_column("environment_requirements_json", JSON, nullable=False, default=list)
    risk_level: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")
    risk_flags_json: Mapped[list[str]] = mapped_column("risk_flags_json", JSON, nullable=False, default=list)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False)
    tags_json: Mapped[list[str]] = mapped_column("tags_json", JSON, nullable=False, default=list)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    assertions: Mapped[list["TestCaseAssertion"]] = relationship(
        back_populates="case_version",
        cascade="all, delete-orphan",
    )
    compilations: Mapped[list["BddCompilation"]] = relationship(
        back_populates="case_version",
        cascade="all, delete-orphan",
    )


class TestCaseAssertion(Base, TimestampMixin):
    __tablename__ = "test_case_assertions"
    __table_args__ = (
        Index("ix_test_case_assertions_case_version_id", "case_version_id"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    case_version_id: Mapped[int] = mapped_column(ForeignKey("test_case_versions.id", ondelete="CASCADE"), nullable=False)
    case_id: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    assertion_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    assertion_type: Mapped[str] = mapped_column(String(32), nullable=False)
    target: Mapped[str] = mapped_column(String(16), nullable=False)
    expected_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    required_evidence_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    case_version: Mapped["TestCaseVersion"] = relationship(back_populates="assertions")


class RequirementSource(Base, TimestampMixin):
    __tablename__ = "requirement_sources"
    __table_args__ = (
        UniqueConstraint("source_id"),
        Index("ix_requirement_sources_source_type_created_at", "source_type", "created_at"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    source_id: Mapped[str] = mapped_column(String(64), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    content_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    file_refs_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class FunctionalCaseGenerationRun(Base, TimestampMixin):
    __tablename__ = "functional_case_generation_runs"
    __table_args__ = (
        UniqueConstraint("generation_id"),
        Index("ix_functional_case_generation_runs_source_id_created_at", "source_id", "created_at"),
        Index("ix_functional_case_generation_runs_status_created_at", "status", "created_at"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    generation_id: Mapped[str] = mapped_column(String(64), nullable=False)
    source_id: Mapped[str] = mapped_column(
        ForeignKey("requirement_sources.source_id", ondelete="CASCADE"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    generation_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    llm_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    requested_by: Mapped[str] = mapped_column(String(128), nullable=False)
    case_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    request_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    raw_output_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    coverage_matrix_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    open_questions_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    result_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class FunctionalTestCase(Base, TimestampMixin):
    __tablename__ = "functional_test_cases"
    __table_args__ = (
        UniqueConstraint("functional_case_id", "version"),
        Index("ix_functional_test_cases_source_id_created_at", "source_id", "created_at"),
        Index("ix_functional_test_cases_requirement_status", "requirement_id", "review_status"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    functional_case_id: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    source_id: Mapped[str | None] = mapped_column(
        ForeignKey("requirement_sources.source_id", ondelete="SET NULL"),
        nullable=True,
    )
    requirement_id: Mapped[str] = mapped_column(String(64), nullable=False)
    test_point_id: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    scenario: Mapped[str | None] = mapped_column(Text, nullable=True)
    priority: Mapped[str] = mapped_column(String(4), nullable=False)
    risk_level: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="generated")
    preconditions_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    business_steps_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    expected_results_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    assertions_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    data_requirements_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    environment_requirements_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    tags_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class ExecutableSpec(Base, TimestampMixin):
    __tablename__ = "executable_specs"
    __table_args__ = (
        UniqueConstraint("spec_id"),
        Index("ix_executable_specs_functional_case_channel", "functional_case_id", "channel"),
        Index("ix_executable_specs_executor_status", "executor", "status"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    spec_id: Mapped[str] = mapped_column(String(64), nullable=False)
    functional_case_id: Mapped[str] = mapped_column(String(64), nullable=False)
    functional_case_version: Mapped[int] = mapped_column(Integer, nullable=False)
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    executor: Mapped[str] = mapped_column(String(32), nullable=False)
    format: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    env_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    data_bundle_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    compiled_artifact_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class TestSuite(Base, TimestampMixin):
    __tablename__ = "test_suites"
    __table_args__ = (
        UniqueConstraint("suite_id"),
        Index("ix_test_suites_status_created_at", "status", "created_at"),
        Index("ix_test_suites_owner_created_at", "owner", "created_at"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    suite_id: Mapped[str] = mapped_column(String(128), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    owner: Mapped[str | None] = mapped_column(String(128), nullable=True)
    spec_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    default_env_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    default_data_bundle_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    tags_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class BddCompilation(Base, TimestampMixin):
    __tablename__ = "bdd_compilations"
    __table_args__ = (
        UniqueConstraint("request_id"),
        Index("ix_bdd_compilations_case_version_id_status", "case_version_id", "status"),
        Index("ix_bdd_compilations_feature_hash", "feature_hash"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    request_id: Mapped[str] = mapped_column(String(64), nullable=False)
    case_version_id: Mapped[int] = mapped_column(ForeignKey("test_case_versions.id", ondelete="CASCADE"), nullable=False)
    case_id: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    env_id: Mapped[str] = mapped_column(String(64), nullable=False)
    data_bundle_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    feature_file_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    feature_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    warnings_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    blockers_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    feature_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    compiler_version: Mapped[str] = mapped_column(String(32), nullable=False, default="v1")
    request_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    result_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    case_version: Mapped["TestCaseVersion"] = relationship(back_populates="compilations")


class EnvProfile(Base, TimestampMixin):
    __tablename__ = "env_profiles"
    __table_args__ = (
        UniqueConstraint("env_id"),
        Index("ix_env_profiles_app_type_executor", "app_type", "executor"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    env_id: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    base_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    app_type: Mapped[str] = mapped_column(String(32), nullable=False)
    executor: Mapped[str] = mapped_column(String(32), nullable=False)
    browser_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    evidence_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    secrets_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    health_checks_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    risk_policy_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    allow_write: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    allow_delete: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    allow_payment: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    allow_production: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class DataBundle(Base, TimestampMixin):
    __tablename__ = "data_bundles"
    __table_args__ = (
        UniqueConstraint("data_bundle_id"),
        Index("ix_data_bundles_scope_data_type", "scope", "data_type"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    data_bundle_id: Mapped[str] = mapped_column(String(64), nullable=False)
    scope: Mapped[str] = mapped_column(String(32), nullable=False)
    data_type: Mapped[str] = mapped_column(String(64), nullable=False)
    values_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    files_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    setup_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    teardown_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    isolation_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ready")
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
