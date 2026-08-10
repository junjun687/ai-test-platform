from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision = "20260609_0004"
down_revision = "20260609_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """在数据库迁移中完成upgrade这一步的输入整理、分支判断和返回值封装。"""
    inspector = inspect(op.get_bind())
    if "assertion_reviews" not in inspector.get_table_names():
        op.create_table(
            "assertion_reviews",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("review_id", sa.String(length=64), nullable=False),
            sa.Column("run_id", sa.String(length=64), nullable=False),
            sa.Column("case_id", sa.String(length=64), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("assertions_json", sa.JSON(), nullable=False),
            sa.Column("evidence_gaps_json", sa.JSON(), nullable=False),
            sa.Column("payload_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("row_version", sa.Integer(), nullable=False),
            sa.ForeignKeyConstraint(["run_id"], ["execution_runs.run_id"], name=op.f("fk_assertion_reviews_run_id_execution_runs"), ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_assertion_reviews")),
            sa.UniqueConstraint("review_id", name=op.f("uq_assertion_reviews_review_id")),
            mysql_engine="InnoDB",
            mysql_charset="utf8mb4",
        )
        op.create_index("ix_assertion_reviews_run_id_status_created_at", "assertion_reviews", ["run_id", "status", "created_at"], unique=False)
        op.create_index("ix_assertion_reviews_case_id_created_at", "assertion_reviews", ["case_id", "created_at"], unique=False)

    if "failure_classifications" not in inspector.get_table_names():
        op.create_table(
            "failure_classifications",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("classification_id", sa.String(length=64), nullable=False),
            sa.Column("run_id", sa.String(length=64), nullable=False),
            sa.Column("case_id", sa.String(length=64), nullable=False),
            sa.Column("primary_category", sa.String(length=64), nullable=False),
            sa.Column("confidence", sa.Float(), nullable=False),
            sa.Column("evidence_refs_json", sa.JSON(), nullable=False),
            sa.Column("rationale", sa.Text(), nullable=False),
            sa.Column("requires_human_review", sa.Boolean(), nullable=False),
            sa.Column("payload_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("row_version", sa.Integer(), nullable=False),
            sa.ForeignKeyConstraint(["run_id"], ["execution_runs.run_id"], name=op.f("fk_failure_classifications_run_id_execution_runs"), ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_failure_classifications")),
            sa.UniqueConstraint("classification_id", name=op.f("uq_failure_classifications_classification_id")),
            mysql_engine="InnoDB",
            mysql_charset="utf8mb4",
        )
        op.create_index("ix_failure_classifications_run_id_category_created_at", "failure_classifications", ["run_id", "primary_category", "created_at"], unique=False)
        op.create_index("ix_failure_classifications_case_id_created_at", "failure_classifications", ["case_id", "created_at"], unique=False)


def downgrade() -> None:
    """在数据库迁移中完成downgrade这一步的输入整理、分支判断和返回值封装。"""
    inspector = inspect(op.get_bind())
    if "failure_classifications" in inspector.get_table_names():
        op.drop_index("ix_failure_classifications_case_id_created_at", table_name="failure_classifications")
        op.drop_index("ix_failure_classifications_run_id_category_created_at", table_name="failure_classifications")
        op.drop_table("failure_classifications")
    if "assertion_reviews" in inspector.get_table_names():
        op.drop_index("ix_assertion_reviews_case_id_created_at", table_name="assertion_reviews")
        op.drop_index("ix_assertion_reviews_run_id_status_created_at", table_name="assertion_reviews")
        op.drop_table("assertion_reviews")
