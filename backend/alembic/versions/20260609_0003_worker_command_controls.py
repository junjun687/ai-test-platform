from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect


revision = "20260609_0003"
down_revision = "20260609_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """在数据库迁移中完成upgrade这一步的输入整理、分支判断和返回值封装。"""
    bind = op.get_bind()
    inspector = inspect(bind)

    job_columns = _column_names(inspector, "job_queue")
    if "worker_command_id" not in job_columns:
        op.add_column("job_queue", sa.Column("worker_command_id", sa.String(length=64), nullable=True))
    _create_index_if_missing(inspector, "job_queue", "ix_job_queue_worker_command_id", ["worker_command_id"])

    command_columns = _column_names(inspector, "worker_commands")
    if "target_run_id" not in command_columns:
        op.add_column("worker_commands", sa.Column("target_run_id", sa.String(length=64), nullable=True))
    if "target_job_id" not in command_columns:
        op.add_column("worker_commands", sa.Column("target_job_id", sa.String(length=64), nullable=True))
    _create_index_if_missing(
        inspector,
        "worker_commands",
        "ix_worker_commands_target_run_id_created_at",
        ["target_run_id", "created_at"],
    )


def downgrade() -> None:
    """在数据库迁移中完成downgrade这一步的输入整理、分支判断和返回值封装。"""
    inspector = inspect(op.get_bind())

    _drop_index_if_present(inspector, "worker_commands", "ix_worker_commands_target_run_id_created_at")
    command_columns = _column_names(inspector, "worker_commands")
    if "target_job_id" in command_columns:
        op.drop_column("worker_commands", "target_job_id")
    if "target_run_id" in command_columns:
        op.drop_column("worker_commands", "target_run_id")

    _drop_index_if_present(inspector, "job_queue", "ix_job_queue_worker_command_id")
    job_columns = _column_names(inspector, "job_queue")
    if "worker_command_id" in job_columns:
        op.drop_column("job_queue", "worker_command_id")


def _column_names(inspector, table_name: str) -> set[str]:
    """生成列 names片段，供导出文件保持稳定结构和兼容格式。"""
    if table_name not in inspector.get_table_names():
        return set()
    return {column["name"] for column in inspector.get_columns(table_name)}


def _index_names(inspector, table_name: str) -> set[str]:
    """在数据库迁移中完成索引 names这一步的输入整理、分支判断和返回值封装。"""
    if table_name not in inspector.get_table_names():
        return set()
    return {index["name"] for index in inspector.get_indexes(table_name)}


def _create_index_if_missing(inspector, table_name: str, index_name: str, columns: list[str]) -> None:
    """校验输入和依赖关系后创建索引 ifmissing记录，并准备审计、后台命令或返回值。"""
    if index_name not in _index_names(inspector, table_name):
        op.create_index(index_name, table_name, columns, unique=False)


def _drop_index_if_present(inspector, table_name: str, index_name: str) -> None:
    """在数据库迁移中完成drop 索引 ifpresent这一步的输入整理、分支判断和返回值封装。"""
    if index_name in _index_names(inspector, table_name):
        op.drop_index(index_name, table_name=table_name)
