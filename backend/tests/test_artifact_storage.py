from __future__ import annotations

from fastapi import HTTPException
import pytest

from ai_test_platform.infrastructure.storage.artifacts import (
    ArtifactStorageError,
    build_artifact_response,
    delete_artifact_path,
    sync_artifact_path,
)
from ai_test_platform.settings import Settings


def test_artifact_storage_rejects_paths_outside_artifact_root(tmp_path):
    """覆盖产物存储拒绝paths越界产物根目录场景，断言状态码、持久化结果和副作用符合预期。"""
    settings = Settings(artifact_root=str(tmp_path / "artifacts"))
    outside_file = tmp_path / "outside.txt"
    outside_file.write_text("secret", encoding="utf-8")

    with pytest.raises(ArtifactStorageError):
        sync_artifact_path(settings, outside_file)

    with pytest.raises(ArtifactStorageError):
        delete_artifact_path(settings, outside_file)

    with pytest.raises(HTTPException) as exc_info:
        build_artifact_response(settings, outside_file)

    assert exc_info.value.status_code == 404
    assert "outside artifact_root" in str(exc_info.value.detail)
