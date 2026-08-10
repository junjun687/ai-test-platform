from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision = "20260615_0014"
down_revision = "20260615_0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """在数据库迁移中完成upgrade这一步的输入整理、分支判断和返回值封装。"""
    inspector = inspect(op.get_bind())
    table_names = set(inspector.get_table_names())

    if "code_repositories" not in table_names:
        op.create_table(
            "code_repositories",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("repo_id", sa.String(length=64), nullable=False),
            sa.Column("name", sa.String(length=255), nullable=False),
            sa.Column("provider", sa.String(length=32), nullable=False),
            sa.Column("default_branch", sa.String(length=128), nullable=False),
            sa.Column("local_path", sa.String(length=1024), nullable=True),
            sa.Column("remote_url", sa.String(length=1024), nullable=True),
            sa.Column("auth_secret_ref", sa.String(length=255), nullable=True),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("metadata_json", sa.JSON(), nullable=False),
            sa.Column("payload_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("row_version", sa.Integer(), nullable=False),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_code_repositories")),
            sa.UniqueConstraint("repo_id", name=op.f("uq_code_repositories_repo_id")),
            mysql_engine="InnoDB",
            mysql_charset="utf8mb4",
        )
        op.create_index(
            "ix_code_repositories_provider_status",
            "code_repositories",
            ["provider", "status"],
            unique=False,
        )
        op.create_index("ix_code_repositories_name", "code_repositories", ["name"], unique=False)

    table_names = set(inspector.get_table_names())
    if "code_repair_changes" not in table_names:
        op.create_table(
            "code_repair_changes",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("change_id", sa.String(length=64), nullable=False),
            sa.Column("application_id", sa.String(length=64), nullable=False),
            sa.Column("run_id", sa.String(length=64), nullable=False),
            sa.Column("suggestion_id", sa.String(length=64), nullable=False),
            sa.Column("repo_id", sa.String(length=64), nullable=False),
            sa.Column("branch_name", sa.String(length=255), nullable=False),
            sa.Column("base_branch", sa.String(length=128), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("patch_json", sa.JSON(), nullable=False),
            sa.Column("changed_files_json", sa.JSON(), nullable=False),
            sa.Column("diff_path", sa.String(length=1024), nullable=True),
            sa.Column("validation_json", sa.JSON(), nullable=False),
            sa.Column("pr_url", sa.String(length=1024), nullable=True),
            sa.Column("merge_result_json", sa.JSON(), nullable=False),
            sa.Column("worker_command_id", sa.String(length=64), nullable=True),
            sa.Column("approval_id", sa.String(length=64), nullable=True),
            sa.Column("created_by", sa.String(length=128), nullable=False),
            sa.Column("evidence_refs_json", sa.JSON(), nullable=False),
            sa.Column("payload_json", sa.JSON(), nullable=False),
            sa.Column("error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("row_version", sa.Integer(), nullable=False),
            sa.ForeignKeyConstraint(
                ["application_id"],
                ["repair_applications.application_id"],
                name=op.f("fk_code_repair_changes_application_id_repair_applications"),
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["approval_id"],
                ["approval_requests.approval_id"],
                name=op.f("fk_code_repair_changes_approval_id_approval_requests"),
                ondelete="SET NULL",
            ),
            sa.ForeignKeyConstraint(
                ["repo_id"],
                ["code_repositories.repo_id"],
                name=op.f("fk_code_repair_changes_repo_id_code_repositories"),
                ondelete="RESTRICT",
            ),
            sa.ForeignKeyConstraint(
                ["run_id"],
                ["execution_runs.run_id"],
                name=op.f("fk_code_repair_changes_run_id_execution_runs"),
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["suggestion_id"],
                ["repair_suggestions.suggestion_id"],
                name=op.f("fk_code_repair_changes_suggestion_id_repair_suggestions"),
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_code_repair_changes")),
            sa.UniqueConstraint("change_id", name=op.f("uq_code_repair_changes_change_id")),
            mysql_engine="InnoDB",
            mysql_charset="utf8mb4",
        )
        op.create_index(
            "ix_code_repair_changes_application_status",
            "code_repair_changes",
            ["application_id", "status"],
            unique=False,
        )
        op.create_index(
            "ix_code_repair_changes_run_id_created_at",
            "code_repair_changes",
            ["run_id", "created_at"],
            unique=False,
        )
        op.create_index(
            "ix_code_repair_changes_repo_status",
            "code_repair_changes",
            ["repo_id", "status"],
            unique=False,
        )
        op.create_index(
            "ix_code_repair_changes_worker_command_id",
            "code_repair_changes",
            ["worker_command_id"],
            unique=False,
        )


def downgrade() -> None:
    """在数据库迁移中完成downgrade这一步的输入整理、分支判断和返回值封装。"""
    inspector = inspect(op.get_bind())
    table_names = set(inspector.get_table_names())

    if "code_repair_changes" in table_names:
        op.drop_index("ix_code_repair_changes_worker_command_id", table_name="code_repair_changes")
        op.drop_index("ix_code_repair_changes_repo_status", table_name="code_repair_changes")
        op.drop_index("ix_code_repair_changes_run_id_created_at", table_name="code_repair_changes")
        op.drop_index("ix_code_repair_changes_application_status", table_name="code_repair_changes")
        op.drop_table("code_repair_changes")

    if "code_repositories" in table_names:
        op.drop_index("ix_code_repositories_name", table_name="code_repositories")
        op.drop_index("ix_code_repositories_provider_status", table_name="code_repositories")
        op.drop_table("code_repositories")
