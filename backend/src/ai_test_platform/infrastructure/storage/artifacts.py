"""Artifact storage abstraction.

The platform stores artifact paths in the database, but serving/downloading may
come from local disk or S3-compatible storage. Every public helper validates
paths against artifact_root to prevent path traversal.
"""

from __future__ import annotations

import mimetypes
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import HTTPException, status
from starlette.background import BackgroundTask
from starlette.responses import FileResponse

from ai_test_platform.settings import Settings


class ArtifactStorageError(RuntimeError):
    pass


@dataclass(frozen=True)
class ArtifactMaterialization:
    """Local file path ready for FileResponse, with optional cleanup."""

    path: Path
    cleanup: BackgroundTask | None = None


class ArtifactStorageBackend(Protocol):
    """Storage operations required by the application service layer."""

    name: str

    def sync_path(self, path: Path) -> None:
        """从外部提供方或后台任务同步路径状态，让平台记录反映最新结果。"""
        ...

    def delete_path(self, path: Path) -> None:
        """将路径标记为删除、归档或失效，并保留审计可追踪的状态变化。"""
        ...

    def materialize_path(self, path: Path) -> ArtifactMaterialization:
        """解析materialize 路径并限制在平台受控目录或白名单范围内。"""
        ...


def artifact_root_path(settings: Settings) -> Path:
    """解析产物根目录路径并限制在平台受控目录或白名单范围内。"""
    return Path(settings.artifact_root).expanduser().resolve()


def _normalized_path(path: Path | str) -> Path:
    """解析normalized 路径并限制在平台受控目录或白名单范围内。"""
    return Path(path).expanduser().resolve()


def _is_within_root(path: Path, root: Path) -> bool:
    """判断within 根目录条件是否成立，供分支选择、门禁或输入校验使用。"""
    try:
        return path.is_relative_to(root)
    except ValueError:
        return False


def _validated_artifact_path(settings: Settings, path: Path | str) -> Path:
    # Never serve or delete paths outside artifact_root, even if the database
    # contains a malformed or malicious path.
    """解析已校验产物路径并限制在平台受控目录或白名单范围内。"""
    root = artifact_root_path(settings)
    resolved = _normalized_path(path)
    if not _is_within_root(resolved, root):
        raise ArtifactStorageError(f"artifact path {resolved} is outside artifact_root {root}")
    return resolved


def _relative_artifact_key(settings: Settings, path: Path) -> str:
    """封装平台模块中的relative 产物 key辅助计算，统一空值、类型和返回结构。"""
    root = artifact_root_path(settings)
    resolved = _validated_artifact_path(settings, path)
    return resolved.relative_to(root).as_posix()


def _guess_media_type(path: Path) -> str:
    """封装平台模块中的guessmediatype辅助计算，统一空值、类型和返回结构。"""
    return mimetypes.guess_type(path.name)[0] or "application/octet-stream"


def get_artifact_storage_backend(settings: Settings) -> ArtifactStorageBackend:
    """按标识读取产物 storagebackend记录；缺失时保持调用方约定的错误或空值语义。"""

    if settings.artifact_storage_backend == "s3":
        if not settings.artifact_storage_bucket:
            raise ArtifactStorageError("ARTIFACT_STORAGE_BUCKET is required when ARTIFACT_STORAGE_BACKEND=s3")
        return S3ArtifactStorageBackend(settings)
    return LocalFilesystemArtifactStorageBackend(settings)


def sync_artifact_path(settings: Settings, path: Path | str) -> None:
    """从外部提供方或后台任务同步产物路径状态，让平台记录反映最新结果。"""
    get_artifact_storage_backend(settings).sync_path(_validated_artifact_path(settings, path))


def delete_artifact_path(settings: Settings, path: Path | str) -> None:
    """将产物路径标记为删除、归档或失效，并保留审计可追踪的状态变化。"""
    get_artifact_storage_backend(settings).delete_path(_validated_artifact_path(settings, path))


def materialize_artifact_path(settings: Settings, path: Path | str) -> ArtifactMaterialization:
    """解析materialize 产物路径并限制在平台受控目录或白名单范围内。"""
    return get_artifact_storage_backend(settings).materialize_path(_validated_artifact_path(settings, path))


def build_artifact_response(
    settings: Settings,
    path: Path | str,
    *,
    disposition: str = "inline",
    filename: str | None = None,
    media_type: str | None = None,
) -> FileResponse:
    """根据当前记录和输入参数生成产物响应，供后续校验、导出、回写或执行使用。"""
    backend = get_artifact_storage_backend(settings)
    try:
        # S3-backed artifacts are downloaded to a temporary file before
        # returning FileResponse; local artifacts are returned directly.
        materialized = backend.materialize_path(_validated_artifact_path(settings, path))
    except ArtifactStorageError as exc:
        detail = str(exc)
        http_status = status.HTTP_404_NOT_FOUND if "not available" in detail or "outside artifact_root" in detail else status.HTTP_503_SERVICE_UNAVAILABLE
        raise HTTPException(status_code=http_status, detail=detail) from exc
    if not materialized.path.exists() or not materialized.path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"artifact file for {path!r} is not available",
        )
    response_filename = filename or materialized.path.name
    response_media_type = media_type or _guess_media_type(materialized.path)
    return FileResponse(
        materialized.path,
        filename=response_filename,
        media_type=response_media_type,
        content_disposition_type=disposition,
        background=materialized.cleanup,
    )


class LocalFilesystemArtifactStorageBackend:
    """No-op sync backend for local artifact directories."""

    name = "filesystem"

    def __init__(self, settings: Settings) -> None:
        """保存LocalFilesystemArtifactStorageBackend运行所需的依赖和配置，供后续方法复用。"""
        self.settings = settings

    def sync_path(self, path: Path) -> None:
        """从外部提供方或后台任务同步路径状态，让平台记录反映最新结果。"""
        _validated_artifact_path(self.settings, path)

    def delete_path(self, path: Path) -> None:
        """将路径标记为删除、归档或失效，并保留审计可追踪的状态变化。"""
        path = _validated_artifact_path(self.settings, path)
        if not path.exists():
            return
        if path.is_dir():
            for child in sorted(path.iterdir(), reverse=True):
                if child.is_dir():
                    self.delete_path(child)
                else:
                    child.unlink(missing_ok=True)
            path.rmdir()
            return
        path.unlink(missing_ok=True)

    def materialize_path(self, path: Path) -> ArtifactMaterialization:
        """解析materialize 路径并限制在平台受控目录或白名单范围内。"""
        path = _validated_artifact_path(self.settings, path)
        return ArtifactMaterialization(path=path, cleanup=None)


class S3ArtifactStorageBackend:
    """S3-compatible backend used for shared artifact storage."""

    name = "s3"

    def __init__(self, settings: Settings) -> None:
        """保存S3ArtifactStorageBackend运行所需的依赖和配置，供后续方法复用。"""
        self.settings = settings
        client_kwargs: dict[str, str] = {}
        if settings.artifact_storage_endpoint_url:
            client_kwargs["endpoint_url"] = settings.artifact_storage_endpoint_url
        if settings.artifact_storage_region:
            client_kwargs["region_name"] = settings.artifact_storage_region
        if settings.artifact_storage_access_key_id:
            client_kwargs["aws_access_key_id"] = settings.artifact_storage_access_key_id
        if settings.artifact_storage_secret_access_key:
            client_kwargs["aws_secret_access_key"] = settings.artifact_storage_secret_access_key
        if settings.artifact_storage_session_token:
            client_kwargs["aws_session_token"] = settings.artifact_storage_session_token
        self._client = boto3.client("s3", **client_kwargs)

    def sync_path(self, path: Path) -> None:
        """从外部提供方或后台任务同步路径状态，让平台记录反映最新结果。"""
        if not path.exists():
            return
        if path.is_dir():
            for file_path in path.rglob("*"):
                if file_path.is_file():
                    self._upload_file(file_path)
            return
        self._upload_file(path)

    def delete_path(self, path: Path) -> None:
        """将路径标记为删除、归档或失效，并保留审计可追踪的状态变化。"""
        key_prefix = _relative_artifact_key(self.settings, path)
        bucket = self.settings.artifact_storage_bucket
        if bucket is None:
            raise ArtifactStorageError("artifact storage bucket is not configured")
        try:
            self._client.delete_object(Bucket=bucket, Key=key_prefix)
        except (BotoCoreError, ClientError) as exc:  # pragma: no cover - network-dependent
            raise ArtifactStorageError(str(exc)) from exc

        should_delete_prefix = (path.exists() and path.is_dir()) or (not path.exists() and not path.suffix)
        if not should_delete_prefix:
            return

        paginator = self._client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=bucket, Prefix=key_prefix.rstrip("/") + "/"):
            keys = [obj["Key"] for obj in page.get("Contents", []) if obj.get("Key")]
            if not keys:
                continue
            delete_payload = {"Objects": [{"Key": key} for key in keys], "Quiet": True}
            self._client.delete_objects(Bucket=bucket, Delete=delete_payload)

    def materialize_path(self, path: Path) -> ArtifactMaterialization:
        """解析materialize 路径并限制在平台受控目录或白名单范围内。"""
        if path.exists() and path.is_file():
            return ArtifactMaterialization(path=path, cleanup=None)

        bucket = self.settings.artifact_storage_bucket
        if bucket is None:
            raise ArtifactStorageError("artifact storage bucket is not configured")
        key = _relative_artifact_key(self.settings, path)
        if not self._object_exists(bucket, key):
            raise ArtifactStorageError(f"artifact object {key!r} is not available in bucket {bucket!r}")

        suffix = path.suffix or ""
        # FileResponse requires a local path, so remote objects are streamed into
        # a temp file and removed after the response is sent.
        temp_file = tempfile.NamedTemporaryFile(prefix="artifact-", suffix=suffix, delete=False)
        temp_file.close()
        temp_path = Path(temp_file.name)
        try:
            self._client.download_file(bucket, key, str(temp_path))
        except (BotoCoreError, ClientError) as exc:  # pragma: no cover - network-dependent
            temp_path.unlink(missing_ok=True)
            raise ArtifactStorageError(str(exc)) from exc
        return ArtifactMaterialization(
            path=temp_path,
            cleanup=BackgroundTask(temp_path.unlink, missing_ok=True),
        )

    def _upload_file(self, path: Path) -> None:
        """解析上传文件并限制在平台受控目录或白名单范围内。"""
        bucket = self.settings.artifact_storage_bucket
        if bucket is None:
            raise ArtifactStorageError("artifact storage bucket is not configured")
        key = _relative_artifact_key(self.settings, path)
        content_type = _guess_media_type(path)
        extra_args = {"ContentType": content_type}
        try:
            self._client.upload_file(str(path), bucket, key, ExtraArgs=extra_args)
        except (BotoCoreError, ClientError) as exc:  # pragma: no cover - network-dependent
            raise ArtifactStorageError(str(exc)) from exc

    def _object_exists(self, bucket: str, key: str) -> bool:
        """封装平台模块中的objectexists辅助计算，统一空值、类型和返回结构。"""
        try:
            self._client.head_object(Bucket=bucket, Key=key)
            return True
        except ClientError as exc:
            response = getattr(exc, "response", {})
            error_code = str(response.get("Error", {}).get("Code", ""))
            if error_code in {"404", "NoSuchKey", "NotFound"}:
                return False
            raise ArtifactStorageError(str(exc)) from exc
