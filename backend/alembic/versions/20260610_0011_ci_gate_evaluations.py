from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision = "20260610_0011"
down_revision = "20260610_0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """在数据库迁移中完成upgrade这一步的输入整理、分支判断和返回值封装。"""
    inspector = inspect(op.get_bind())
    if "ci_gate_evaluations" in inspector.get_table_names():
        return

    op.create_table(
        "ci_gate_evaluations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("evaluation_id", sa.String(length=64), nullable=False),
        sa.Column("integration_id", sa.String(length=64), nullable=False),
        sa.Column("batch_id", sa.String(length=64), nullable=False),
        sa.Column("trace_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("evaluated_by", sa.String(length=128), nullable=False),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("checks_json", sa.JSON(), nullable=False),
        sa.Column("summary_json", sa.JSON(), nullable=False),
        sa.Column("gates_json", sa.JSON(), nullable=False),
        sa.Column("reporting_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("row_version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ci_gate_evaluations")),
        sa.UniqueConstraint("evaluation_id", name=op.f("uq_ci_gate_evaluations_evaluation_id")),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    op.create_index(
        "ix_ci_gate_evaluations_integration_batch_created_at",
        "ci_gate_evaluations",
        ["integration_id", "batch_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_ci_gate_evaluations_batch_status_created_at",
        "ci_gate_evaluations",
        ["batch_id", "status", "created_at"],
        unique=False,
    )
    op.create_index("ix_ci_gate_evaluations_trace_id", "ci_gate_evaluations", ["trace_id"], unique=False)


def downgrade() -> None:
    """在数据库迁移中完成downgrade这一步的输入整理、分支判断和返回值封装。"""
    inspector = inspect(op.get_bind())
    if "ci_gate_evaluations" not in inspector.get_table_names():
        return

    op.drop_index("ix_ci_gate_evaluations_trace_id", table_name="ci_gate_evaluations")
    op.drop_index("ix_ci_gate_evaluations_batch_status_created_at", table_name="ci_gate_evaluations")
    op.drop_index("ix_ci_gate_evaluations_integration_batch_created_at", table_name="ci_gate_evaluations")
    op.drop_table("ci_gate_evaluations")
