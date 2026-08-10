from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision = "20260609_0002"
down_revision = "20260609_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """在数据库迁移中完成upgrade这一步的输入整理、分支判断和返回值封装。"""
    inspector = inspect(op.get_bind())
    if "worker_commands" in inspector.get_table_names():
        return

    op.create_table(
        "worker_commands",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("command_id", sa.String(length=64), nullable=False),
        sa.Column("command_type", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("requested_by", sa.String(length=128), nullable=False),
        sa.Column("trace_id", sa.String(length=64), nullable=False),
        sa.Column("worker_id", sa.String(length=128), nullable=False),
        sa.Column("max_jobs", sa.Integer(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("result_json", sa.JSON(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("row_version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_worker_commands")),
        sa.UniqueConstraint("command_id", name=op.f("uq_worker_commands_command_id")),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    op.create_index(
        "ix_worker_commands_status_created_at",
        "worker_commands",
        ["status", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_worker_commands_command_type_created_at",
        "worker_commands",
        ["command_type", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_worker_commands_requested_by_created_at",
        "worker_commands",
        ["requested_by", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    """在数据库迁移中完成downgrade这一步的输入整理、分支判断和返回值封装。"""
    inspector = inspect(op.get_bind())
    if "worker_commands" not in inspector.get_table_names():
        return

    op.drop_index("ix_worker_commands_requested_by_created_at", table_name="worker_commands")
    op.drop_index("ix_worker_commands_command_type_created_at", table_name="worker_commands")
    op.drop_index("ix_worker_commands_status_created_at", table_name="worker_commands")
    op.drop_table("worker_commands")
