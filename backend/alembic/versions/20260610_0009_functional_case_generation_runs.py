from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision = "20260610_0009"
down_revision = "20260610_0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """在数据库迁移中完成upgrade这一步的输入整理、分支判断和返回值封装。"""
    inspector = inspect(op.get_bind())
    table_names = inspector.get_table_names()
    if "functional_case_generation_runs" in table_names:
        return

    op.create_table(
        "functional_case_generation_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("generation_id", sa.String(length=64), nullable=False),
        sa.Column("source_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("generation_mode", sa.String(length=32), nullable=False),
        sa.Column("llm_model", sa.String(length=128), nullable=True),
        sa.Column("requested_by", sa.String(length=128), nullable=False),
        sa.Column("case_count", sa.Integer(), nullable=False),
        sa.Column("request_json", sa.JSON(), nullable=False),
        sa.Column("raw_output_json", sa.JSON(), nullable=False),
        sa.Column("coverage_matrix_json", sa.JSON(), nullable=False),
        sa.Column("open_questions_json", sa.JSON(), nullable=False),
        sa.Column("result_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("row_version", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["requirement_sources.source_id"],
            name=op.f("fk_functional_case_generation_runs_source_id_requirement_sources"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_functional_case_generation_runs")),
        sa.UniqueConstraint("generation_id", name=op.f("uq_functional_case_generation_runs_generation_id")),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    op.create_index(
        "ix_functional_case_generation_runs_source_id_created_at",
        "functional_case_generation_runs",
        ["source_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_functional_case_generation_runs_status_created_at",
        "functional_case_generation_runs",
        ["status", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    """在数据库迁移中完成downgrade这一步的输入整理、分支判断和返回值封装。"""
    inspector = inspect(op.get_bind())
    table_names = inspector.get_table_names()
    if "functional_case_generation_runs" not in table_names:
        return
    op.drop_index("ix_functional_case_generation_runs_status_created_at", table_name="functional_case_generation_runs")
    op.drop_index("ix_functional_case_generation_runs_source_id_created_at", table_name="functional_case_generation_runs")
    op.drop_table("functional_case_generation_runs")
