from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision = "20260615_0013"
down_revision = "20260610_0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """在数据库迁移中完成upgrade这一步的输入整理、分支判断和返回值封装。"""
    inspector = inspect(op.get_bind())
    if "repair_applications" in inspector.get_table_names():
        return

    op.create_table(
        "repair_applications",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("application_id", sa.String(length=64), nullable=False),
        sa.Column("suggestion_id", sa.String(length=64), nullable=False),
        sa.Column("run_id", sa.String(length=64), nullable=False),
        sa.Column("case_id", sa.String(length=64), nullable=False),
        sa.Column("worker_command_id", sa.String(length=64), nullable=True),
        sa.Column("approval_id", sa.String(length=64), nullable=True),
        sa.Column("dry_run_id", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("applied", sa.Boolean(), nullable=False),
        sa.Column("patch_preview_json", sa.JSON(), nullable=False),
        sa.Column("evidence_refs_json", sa.JSON(), nullable=False),
        sa.Column("result_json", sa.JSON(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("row_version", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["approval_id"],
            ["approval_requests.approval_id"],
            name=op.f("fk_repair_applications_approval_id_approval_requests"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["dry_run_id"],
            ["dry_runs.dry_run_id"],
            name=op.f("fk_repair_applications_dry_run_id_dry_runs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["execution_runs.run_id"],
            name=op.f("fk_repair_applications_run_id_execution_runs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["suggestion_id"],
            ["repair_suggestions.suggestion_id"],
            name=op.f("fk_repair_applications_suggestion_id_repair_suggestions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_repair_applications")),
        sa.UniqueConstraint("application_id", name=op.f("uq_repair_applications_application_id")),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    op.create_index(
        "ix_repair_applications_run_id_status_created_at",
        "repair_applications",
        ["run_id", "status", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_repair_applications_suggestion_id_created_at",
        "repair_applications",
        ["suggestion_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_repair_applications_worker_command_id",
        "repair_applications",
        ["worker_command_id"],
        unique=False,
    )


def downgrade() -> None:
    """在数据库迁移中完成downgrade这一步的输入整理、分支判断和返回值封装。"""
    inspector = inspect(op.get_bind())
    if "repair_applications" not in inspector.get_table_names():
        return

    op.drop_index("ix_repair_applications_worker_command_id", table_name="repair_applications")
    op.drop_index("ix_repair_applications_suggestion_id_created_at", table_name="repair_applications")
    op.drop_index("ix_repair_applications_run_id_status_created_at", table_name="repair_applications")
    op.drop_table("repair_applications")
