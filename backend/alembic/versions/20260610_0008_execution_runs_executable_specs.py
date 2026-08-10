from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision = "20260610_0008"
down_revision = "20260610_0007"
branch_labels = None
depends_on = None


def _columns(table_name: str) -> set[str]:
    """在数据库迁移中完成columns这一步的输入整理、分支判断和返回值封装。"""
    return {column["name"] for column in inspect(op.get_bind()).get_columns(table_name)}


def _indexes(table_name: str) -> set[str]:
    """在数据库迁移中完成indexes这一步的输入整理、分支判断和返回值封装。"""
    return {index["name"] for index in inspect(op.get_bind()).get_indexes(table_name)}


def upgrade() -> None:
    """在数据库迁移中完成upgrade这一步的输入整理、分支判断和返回值封装。"""
    columns = _columns("execution_runs")
    with op.batch_alter_table("execution_runs") as batch_op:
        if "executable_spec_id" not in columns:
            batch_op.add_column(sa.Column("executable_spec_id", sa.String(length=64), nullable=True))
        if "functional_case_id" not in columns:
            batch_op.add_column(sa.Column("functional_case_id", sa.String(length=64), nullable=True))
        if "functional_case_version" not in columns:
            batch_op.add_column(sa.Column("functional_case_version", sa.Integer(), nullable=True))

    indexes = _indexes("execution_runs")
    if "ix_execution_runs_executable_spec_status_created_at" not in indexes:
        op.create_index(
            "ix_execution_runs_executable_spec_status_created_at",
            "execution_runs",
            ["executable_spec_id", "status", "created_at"],
            unique=False,
        )
    if "ix_execution_runs_functional_case_status_created_at" not in indexes:
        op.create_index(
            "ix_execution_runs_functional_case_status_created_at",
            "execution_runs",
            ["functional_case_id", "status", "created_at"],
            unique=False,
        )


def downgrade() -> None:
    """在数据库迁移中完成downgrade这一步的输入整理、分支判断和返回值封装。"""
    indexes = _indexes("execution_runs")
    if "ix_execution_runs_functional_case_status_created_at" in indexes:
        op.drop_index("ix_execution_runs_functional_case_status_created_at", table_name="execution_runs")
    if "ix_execution_runs_executable_spec_status_created_at" in indexes:
        op.drop_index("ix_execution_runs_executable_spec_status_created_at", table_name="execution_runs")

    columns = _columns("execution_runs")
    with op.batch_alter_table("execution_runs") as batch_op:
        if "functional_case_version" in columns:
            batch_op.drop_column("functional_case_version")
        if "functional_case_id" in columns:
            batch_op.drop_column("functional_case_id")
        if "executable_spec_id" in columns:
            batch_op.drop_column("executable_spec_id")
