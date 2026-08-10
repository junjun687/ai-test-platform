from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision = "20260617_0016"
down_revision = "20260616_0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """在数据库迁移中完成upgrade这一步的输入整理、分支判断和返回值封装。"""
    inspector = inspect(op.get_bind())
    if "execution_runs" not in inspector.get_table_names():
        return

    columns = {column["name"] for column in inspector.get_columns("execution_runs")}
    if "harness_json" in columns:
        return

    op.add_column("execution_runs", sa.Column("harness_json", sa.JSON(), nullable=True))
    op.execute(sa.text("UPDATE execution_runs SET harness_json = '{}' WHERE harness_json IS NULL"))
    op.alter_column("execution_runs", "harness_json", existing_type=sa.JSON(), nullable=False)


def downgrade() -> None:
    """在数据库迁移中完成downgrade这一步的输入整理、分支判断和返回值封装。"""
    inspector = inspect(op.get_bind())
    if "execution_runs" not in inspector.get_table_names():
        return

    columns = {column["name"] for column in inspector.get_columns("execution_runs")}
    if "harness_json" not in columns:
        return

    op.drop_column("execution_runs", "harness_json")
