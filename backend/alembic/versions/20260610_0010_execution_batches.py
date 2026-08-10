from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision = "20260610_0010"
down_revision = "20260610_0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """在数据库迁移中完成upgrade这一步的输入整理、分支判断和返回值封装。"""
    inspector = inspect(op.get_bind())
    if "execution_batches" in inspector.get_table_names():
        return

    op.create_table(
        "execution_batches",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("batch_id", sa.String(length=64), nullable=False),
        sa.Column("trace_id", sa.String(length=64), nullable=False),
        sa.Column("suite_id", sa.String(length=128), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("requested_by", sa.String(length=128), nullable=False),
        sa.Column("worker_command_id", sa.String(length=64), nullable=True),
        sa.Column("requested_spec_ids_json", sa.JSON(), nullable=False),
        sa.Column("run_ids_json", sa.JSON(), nullable=False),
        sa.Column("skipped_json", sa.JSON(), nullable=False),
        sa.Column("summary_json", sa.JSON(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("row_version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_execution_batches")),
        sa.UniqueConstraint("batch_id", name=op.f("uq_execution_batches_batch_id")),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    op.create_index(
        "ix_execution_batches_status_created_at",
        "execution_batches",
        ["status", "created_at"],
        unique=False,
    )
    op.create_index("ix_execution_batches_trace_id", "execution_batches", ["trace_id"], unique=False)
    op.create_index(
        "ix_execution_batches_worker_command_id",
        "execution_batches",
        ["worker_command_id"],
        unique=False,
    )


def downgrade() -> None:
    """在数据库迁移中完成downgrade这一步的输入整理、分支判断和返回值封装。"""
    inspector = inspect(op.get_bind())
    if "execution_batches" not in inspector.get_table_names():
        return

    op.drop_index("ix_execution_batches_worker_command_id", table_name="execution_batches")
    op.drop_index("ix_execution_batches_trace_id", table_name="execution_batches")
    op.drop_index("ix_execution_batches_status_created_at", table_name="execution_batches")
    op.drop_table("execution_batches")
