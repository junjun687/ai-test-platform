from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

from ai_test_platform.infrastructure.db.base import Base
from ai_test_platform.infrastructure.db import models as _models  # noqa: F401


revision = "20260616_0015"
down_revision = "20260615_0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """在数据库迁移中完成upgrade这一步的输入整理、分支判断和返回值封装。"""
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())

    for table_name in sorted(Base.metadata.tables):
        if table_name == "system_alerts" or table_name not in existing_tables:
            continue
        columns = {column["name"] for column in inspector.get_columns(table_name)}
        if "tenant_id" not in columns:
            op.add_column(
                table_name,
                sa.Column(
                    "tenant_id",
                    sa.String(length=128),
                    nullable=False,
                    server_default=sa.text("'default'"),
                ),
            )
        indexes = {index["name"] for index in inspector.get_indexes(table_name)}
        tenant_index_name = f"ix_{table_name}_tenant_id"
        if tenant_index_name not in indexes:
            op.create_index(tenant_index_name, table_name, ["tenant_id"], unique=False)

    if "system_alerts" not in existing_tables:
        op.create_table(
            "system_alerts",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("alert_id", sa.String(length=64), nullable=False),
            sa.Column("trace_id", sa.String(length=64), nullable=False),
            sa.Column("severity", sa.String(length=16), nullable=False),
            sa.Column("category", sa.String(length=64), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("source", sa.String(length=64), nullable=False),
            sa.Column("resource_type", sa.String(length=64), nullable=False),
            sa.Column("resource_id", sa.String(length=128), nullable=False),
            sa.Column("message", sa.Text(), nullable=False),
            sa.Column("details_json", sa.JSON(), nullable=False),
            sa.Column("created_by", sa.String(length=128), nullable=False),
            sa.Column("acknowledged_by", sa.String(length=128), nullable=True),
            sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("resolved_by", sa.String(length=128), nullable=True),
            sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("tenant_id", sa.String(length=128), nullable=False, server_default=sa.text("'default'")),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("row_version", sa.Integer(), nullable=False),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_system_alerts")),
            sa.UniqueConstraint("alert_id", name=op.f("uq_system_alerts_alert_id")),
            mysql_engine="InnoDB",
            mysql_charset="utf8mb4",
        )
        op.create_index("ix_system_alerts_status_created_at", "system_alerts", ["status", "created_at"], unique=False)
        op.create_index("ix_system_alerts_severity_created_at", "system_alerts", ["severity", "created_at"], unique=False)
        op.create_index("ix_system_alerts_category_created_at", "system_alerts", ["category", "created_at"], unique=False)
        op.create_index("ix_system_alerts_trace_id", "system_alerts", ["trace_id"], unique=False)
        op.create_index("ix_system_alerts_tenant_id", "system_alerts", ["tenant_id"], unique=False)


def downgrade() -> None:
    """在数据库迁移中完成downgrade这一步的输入整理、分支判断和返回值封装。"""
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "system_alerts" in existing_tables:
        op.drop_index("ix_system_alerts_tenant_id", table_name="system_alerts")
        op.drop_index("ix_system_alerts_trace_id", table_name="system_alerts")
        op.drop_index("ix_system_alerts_category_created_at", table_name="system_alerts")
        op.drop_index("ix_system_alerts_severity_created_at", table_name="system_alerts")
        op.drop_index("ix_system_alerts_status_created_at", table_name="system_alerts")
        op.drop_table("system_alerts")

    for table_name in sorted(Base.metadata.tables):
        if table_name == "system_alerts" or table_name not in existing_tables:
            continue
        columns = {column["name"] for column in inspector.get_columns(table_name)}
        if "tenant_id" not in columns:
            continue
        tenant_index_name = f"ix_{table_name}_tenant_id"
        indexes = {index["name"] for index in inspector.get_indexes(table_name)}
        if tenant_index_name in indexes:
            op.drop_index(tenant_index_name, table_name=table_name)
        op.drop_column(table_name, "tenant_id")
