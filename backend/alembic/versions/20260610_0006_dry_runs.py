from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision = "20260610_0006"
down_revision = "20260609_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """在数据库迁移中完成upgrade这一步的输入整理、分支判断和返回值封装。"""
    inspector = inspect(op.get_bind())
    if "dry_runs" not in inspector.get_table_names():
        op.create_table(
            "dry_runs",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("dry_run_id", sa.String(length=64), nullable=False),
            sa.Column("suggestion_id", sa.String(length=64), nullable=False),
            sa.Column("run_id", sa.String(length=64), nullable=False),
            sa.Column("case_id", sa.String(length=64), nullable=False),
            sa.Column("mode", sa.String(length=32), nullable=False),
            sa.Column("targets_json", sa.JSON(), nullable=False),
            sa.Column("requires_approval_before_execute", sa.Boolean(), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("checks_json", sa.JSON(), nullable=False),
            sa.Column("evidence_refs_json", sa.JSON(), nullable=False),
            sa.Column("next_action", sa.String(length=32), nullable=True),
            sa.Column("request_json", sa.JSON(), nullable=False),
            sa.Column("result_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("row_version", sa.Integer(), nullable=False),
            sa.ForeignKeyConstraint(["run_id"], ["execution_runs.run_id"], name=op.f("fk_dry_runs_run_id_execution_runs"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["suggestion_id"], ["repair_suggestions.suggestion_id"], name=op.f("fk_dry_runs_suggestion_id_repair_suggestions"), ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_dry_runs")),
            sa.UniqueConstraint("dry_run_id", name=op.f("uq_dry_runs_dry_run_id")),
            mysql_engine="InnoDB",
            mysql_charset="utf8mb4",
        )
        op.create_index(
            "ix_dry_runs_run_id_case_id_status",
            "dry_runs",
            ["run_id", "case_id", "status"],
            unique=False,
        )
        op.create_index(
            "ix_dry_runs_suggestion_id_created_at",
            "dry_runs",
            ["suggestion_id", "created_at"],
            unique=False,
        )


def downgrade() -> None:
    """在数据库迁移中完成downgrade这一步的输入整理、分支判断和返回值封装。"""
    inspector = inspect(op.get_bind())
    if "dry_runs" in inspector.get_table_names():
        op.drop_index("ix_dry_runs_suggestion_id_created_at", table_name="dry_runs")
        op.drop_index("ix_dry_runs_run_id_case_id_status", table_name="dry_runs")
        op.drop_table("dry_runs")
