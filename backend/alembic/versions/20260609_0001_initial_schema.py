from __future__ import annotations

from alembic import op

from ai_test_platform.infrastructure.db.base import Base
from ai_test_platform.infrastructure.db import models as _models  # noqa: F401

revision = "20260609_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """在数据库迁移中完成upgrade这一步的输入整理、分支判断和返回值封装。"""
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    """在数据库迁移中完成downgrade这一步的输入整理、分支判断和返回值封装。"""
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
