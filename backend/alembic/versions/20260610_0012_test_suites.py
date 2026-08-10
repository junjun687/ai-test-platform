from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision = "20260610_0012"
down_revision = "20260610_0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """在数据库迁移中完成upgrade这一步的输入整理、分支判断和返回值封装。"""
    inspector = inspect(op.get_bind())
    if "test_suites" in inspector.get_table_names():
        return

    op.create_table(
        "test_suites",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("suite_id", sa.String(length=128), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("owner", sa.String(length=128), nullable=True),
        sa.Column("spec_ids_json", sa.JSON(), nullable=False),
        sa.Column("default_env_id", sa.String(length=64), nullable=True),
        sa.Column("default_data_bundle_ids_json", sa.JSON(), nullable=False),
        sa.Column("tags_json", sa.JSON(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("row_version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_test_suites")),
        sa.UniqueConstraint("suite_id", name=op.f("uq_test_suites_suite_id")),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    op.create_index("ix_test_suites_status_created_at", "test_suites", ["status", "created_at"], unique=False)
    op.create_index("ix_test_suites_owner_created_at", "test_suites", ["owner", "created_at"], unique=False)


def downgrade() -> None:
    """在数据库迁移中完成downgrade这一步的输入整理、分支判断和返回值封装。"""
    inspector = inspect(op.get_bind())
    if "test_suites" not in inspector.get_table_names():
        return

    op.drop_index("ix_test_suites_owner_created_at", table_name="test_suites")
    op.drop_index("ix_test_suites_status_created_at", table_name="test_suites")
    op.drop_table("test_suites")
