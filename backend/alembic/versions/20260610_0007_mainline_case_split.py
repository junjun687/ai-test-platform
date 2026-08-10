from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision = "20260610_0007"
down_revision = "20260610_0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """在数据库迁移中完成upgrade这一步的输入整理、分支判断和返回值封装。"""
    inspector = inspect(op.get_bind())
    table_names = inspector.get_table_names()
    if "requirement_sources" not in table_names:
        op.create_table(
            "requirement_sources",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("source_id", sa.String(length=64), nullable=False),
            sa.Column("source_type", sa.String(length=32), nullable=False),
            sa.Column("title", sa.String(length=255), nullable=False),
            sa.Column("content_text", sa.Text(), nullable=True),
            sa.Column("file_refs_json", sa.JSON(), nullable=False),
            sa.Column("metadata_json", sa.JSON(), nullable=False),
            sa.Column("payload_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("row_version", sa.Integer(), nullable=False),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_requirement_sources")),
            sa.UniqueConstraint("source_id", name=op.f("uq_requirement_sources_source_id")),
            mysql_engine="InnoDB",
            mysql_charset="utf8mb4",
        )
        op.create_index(
            "ix_requirement_sources_source_type_created_at",
            "requirement_sources",
            ["source_type", "created_at"],
            unique=False,
        )

    if "functional_test_cases" not in table_names:
        op.create_table(
            "functional_test_cases",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("functional_case_id", sa.String(length=64), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False),
            sa.Column("source_id", sa.String(length=64), nullable=True),
            sa.Column("requirement_id", sa.String(length=64), nullable=False),
            sa.Column("test_point_id", sa.String(length=64), nullable=False),
            sa.Column("title", sa.String(length=255), nullable=False),
            sa.Column("scenario", sa.Text(), nullable=True),
            sa.Column("priority", sa.String(length=4), nullable=False),
            sa.Column("risk_level", sa.String(length=16), nullable=False),
            sa.Column("review_status", sa.String(length=32), nullable=False),
            sa.Column("preconditions_json", sa.JSON(), nullable=False),
            sa.Column("business_steps_json", sa.JSON(), nullable=False),
            sa.Column("expected_results_json", sa.JSON(), nullable=False),
            sa.Column("assertions_json", sa.JSON(), nullable=False),
            sa.Column("data_requirements_json", sa.JSON(), nullable=False),
            sa.Column("environment_requirements_json", sa.JSON(), nullable=False),
            sa.Column("tags_json", sa.JSON(), nullable=False),
            sa.Column("payload_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("row_version", sa.Integer(), nullable=False),
            sa.ForeignKeyConstraint(["source_id"], ["requirement_sources.source_id"], name=op.f("fk_functional_test_cases_source_id_requirement_sources"), ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_functional_test_cases")),
            sa.UniqueConstraint("functional_case_id", "version", name=op.f("uq_functional_test_cases_functional_case_id")),
            mysql_engine="InnoDB",
            mysql_charset="utf8mb4",
        )
        op.create_index(
            "ix_functional_test_cases_source_id_created_at",
            "functional_test_cases",
            ["source_id", "created_at"],
            unique=False,
        )
        op.create_index(
            "ix_functional_test_cases_requirement_status",
            "functional_test_cases",
            ["requirement_id", "review_status"],
            unique=False,
        )

    if "executable_specs" not in table_names:
        op.create_table(
            "executable_specs",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("spec_id", sa.String(length=64), nullable=False),
            sa.Column("functional_case_id", sa.String(length=64), nullable=False),
            sa.Column("functional_case_version", sa.Integer(), nullable=False),
            sa.Column("channel", sa.String(length=32), nullable=False),
            sa.Column("executor", sa.String(length=32), nullable=False),
            sa.Column("format", sa.String(length=32), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("env_id", sa.String(length=64), nullable=True),
            sa.Column("data_bundle_ids_json", sa.JSON(), nullable=False),
            sa.Column("compiled_artifact_json", sa.JSON(), nullable=False),
            sa.Column("payload_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("row_version", sa.Integer(), nullable=False),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_executable_specs")),
            sa.UniqueConstraint("spec_id", name=op.f("uq_executable_specs_spec_id")),
            mysql_engine="InnoDB",
            mysql_charset="utf8mb4",
        )
        op.create_index(
            "ix_executable_specs_functional_case_channel",
            "executable_specs",
            ["functional_case_id", "channel"],
            unique=False,
        )
        op.create_index(
            "ix_executable_specs_executor_status",
            "executable_specs",
            ["executor", "status"],
            unique=False,
        )


def downgrade() -> None:
    """在数据库迁移中完成downgrade这一步的输入整理、分支判断和返回值封装。"""
    inspector = inspect(op.get_bind())
    table_names = inspector.get_table_names()
    if "executable_specs" in table_names:
        op.drop_index("ix_executable_specs_executor_status", table_name="executable_specs")
        op.drop_index("ix_executable_specs_functional_case_channel", table_name="executable_specs")
        op.drop_table("executable_specs")
    if "functional_test_cases" in table_names:
        op.drop_index("ix_functional_test_cases_requirement_status", table_name="functional_test_cases")
        op.drop_index("ix_functional_test_cases_source_id_created_at", table_name="functional_test_cases")
        op.drop_table("functional_test_cases")
    if "requirement_sources" in table_names:
        op.drop_index("ix_requirement_sources_source_type_created_at", table_name="requirement_sources")
        op.drop_table("requirement_sources")
