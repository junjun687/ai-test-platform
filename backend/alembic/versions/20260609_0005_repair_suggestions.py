from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision = "20260609_0005"
down_revision = "20260609_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """在数据库迁移中完成upgrade这一步的输入整理、分支判断和返回值封装。"""
    inspector = inspect(op.get_bind())
    if "repair_suggestions" not in inspector.get_table_names():
        op.create_table(
            "repair_suggestions",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("suggestion_id", sa.String(length=64), nullable=False),
            sa.Column("run_id", sa.String(length=64), nullable=False),
            sa.Column("case_id", sa.String(length=64), nullable=False),
            sa.Column("classification_id", sa.String(length=64), nullable=True),
            sa.Column("type", sa.String(length=64), nullable=False),
            sa.Column("summary", sa.Text(), nullable=False),
            sa.Column("proposed_changes_json", sa.JSON(), nullable=False),
            sa.Column("risk", sa.String(length=16), nullable=False),
            sa.Column("requires_review", sa.Boolean(), nullable=False),
            sa.Column("dry_run_allowed", sa.Boolean(), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("payload_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("row_version", sa.Integer(), nullable=False),
            sa.ForeignKeyConstraint(["run_id"], ["execution_runs.run_id"], name=op.f("fk_repair_suggestions_run_id_execution_runs"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["classification_id"], ["failure_classifications.classification_id"], name=op.f("fk_repair_suggestions_classification_id_failure_classifications"), ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_repair_suggestions")),
            sa.UniqueConstraint("suggestion_id", name=op.f("uq_repair_suggestions_suggestion_id")),
            mysql_engine="InnoDB",
            mysql_charset="utf8mb4",
        )
        op.create_index(
            "ix_repair_suggestions_run_id_case_id_status",
            "repair_suggestions",
            ["run_id", "case_id", "status"],
            unique=False,
        )
        op.create_index(
            "ix_repair_suggestions_classification_id_created_at",
            "repair_suggestions",
            ["classification_id", "created_at"],
            unique=False,
        )


def downgrade() -> None:
    """在数据库迁移中完成downgrade这一步的输入整理、分支判断和返回值封装。"""
    inspector = inspect(op.get_bind())
    if "repair_suggestions" in inspector.get_table_names():
        op.drop_index("ix_repair_suggestions_classification_id_created_at", table_name="repair_suggestions")
        op.drop_index("ix_repair_suggestions_run_id_case_id_status", table_name="repair_suggestions")
        op.drop_table("repair_suggestions")
