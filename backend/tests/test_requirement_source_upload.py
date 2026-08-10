from __future__ import annotations

from base64 import b64encode
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from ai_test_platform.application import services


def test_requirement_source_upload_extracts_text_and_stores_files(client):
    """覆盖需求源上传抽取文本和存储文件场景，断言状态码、持久化结果和副作用符合预期。"""
    response = client.post(
        "/api/v1/requirement-sources/upload",
        json={
            "source_id": "SRC-UPLOAD-001",
            "source_type": "prd",
            "title": "登录能力 PRD 上传",
            "files": [
                {
                    "filename": "login-prd.md",
                    "content_base64": b64encode("用户可以使用正确账号密码登录系统。".encode("utf-8")).decode("ascii"),
                    "mime_type": "text/markdown",
                }
            ],
            "metadata": {"origin": "upload"},
        },
        headers={"X-Actor": "user:qa_lead"},
    )
    assert response.status_code == 201
    source = response.json()
    assert source["source_id"] == "SRC-UPLOAD-001"
    assert source["title"] == "登录能力 PRD 上传"
    assert "用户可以使用正确账号密码登录系统。" in source["content_text"]
    assert len(source["file_refs"]) == 1
    assert Path(source["file_refs"][0]).exists()
    normalization = source["metadata"]["document_normalization"]
    assert normalization["status"] == "ready"
    assert normalization["markdown_summary"]["block_count"] == 1
    assert normalization["source_references"][0]["source_file"] == "login-prd.md"
    assert source["metadata"]["upload_files"][0]["file_kind"] == "markdown"
    assert source["metadata"]["upload_files"][0]["text_extracted"] is True

    list_response = client.get("/api/v1/requirement-sources?source_type=prd")
    assert list_response.status_code == 200
    assert any(item["source_id"] == "SRC-UPLOAD-001" for item in list_response.json())

    audit_response = client.get("/api/v1/audit-events?resource_type=requirement_source&resource_id=SRC-UPLOAD-001")
    assert audit_response.status_code == 200
    actions = {item["action"] for item in audit_response.json()}
    assert "requirement_source_uploaded" in actions


def test_requirement_source_upload_extracts_xlsx_text(client):
    """覆盖需求源上传抽取xlsx文本场景，断言状态码、持久化结果和副作用符合预期。"""
    content = build_minimal_xlsx(["登录规则", "支持密码登录"])
    response = client.post(
        "/api/v1/requirement-sources/upload",
        json={
            "source_id": "SRC-UPLOAD-XLSX-001",
            "source_type": "requirement_doc",
            "files": [
                {
                    "filename": "login-requirements.xlsx",
                    "content_base64": b64encode(content).decode("ascii"),
                    "mime_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                }
            ],
            "metadata": {},
        },
        headers={"X-Actor": "user:qa_lead"},
    )

    assert response.status_code == 201
    source = response.json()
    assert "登录规则" in source["content_text"]
    assert "支持密码登录" in source["content_text"]
    assert source["metadata"]["document_normalization"]["status"] == "ready"


def test_requirement_source_upload_records_image_and_metric_hints(client, monkeypatch):
    """覆盖需求源上传记录图片和指标提示场景，断言状态码、持久化结果和副作用符合预期。"""
    monkeypatch.setattr(
        services,
        "_ocr_image_file",
        lambda path: {
            "status": "unavailable",
            "text": "",
            "engine": "tesseract",
            "warning": "tesseract CLI not found; OCR skipped",
        },
    )
    metric_text = "登录成功率指标口径：分子为登录成功次数，分母为登录请求次数。"
    response = client.post(
        "/api/v1/requirement-sources/upload",
        json={
            "source_id": "SRC-UPLOAD-NORMALIZED-001",
            "source_type": "requirement_doc",
            "title": "登录看板需求",
            "files": [
                {
                    "filename": "login-dashboard.md",
                    "content_base64": b64encode(metric_text.encode("utf-8")).decode("ascii"),
                    "mime_type": "text/markdown",
                },
                {
                    "filename": "login-prototype.png",
                    "content_base64": b64encode(b"\x89PNG\r\n\x1a\n").decode("ascii"),
                    "mime_type": "image/png",
                },
            ],
            "metadata": {},
        },
        headers={"X-Actor": "user:qa_lead"},
    )

    assert response.status_code == 201
    source = response.json()
    normalization = source["metadata"]["document_normalization"]
    assert normalization["status"] == "needs_work"
    assert normalization["markdown_summary"]["has_images"] is True
    assert normalization["markdown_summary"]["has_metric_hints"] is True
    assert normalization["image_index"][0]["filename"] == "login-prototype.png"
    assert normalization["image_index"][0]["ocr_status"] == "unavailable"
    assert normalization["metric_definitions"][0]["data_source"] == "login-dashboard.md"
    assert "tesseract CLI not found" in normalization["warnings"][0]


def test_requirement_source_evidence_image_file_can_be_opened(client, monkeypatch):
    """覆盖需求源证据图片file可以beopened场景，断言状态码、持久化结果和副作用符合预期。"""
    monkeypatch.setattr(
        services,
        "_ocr_image_file",
        lambda path: {
            "status": "unavailable",
            "text": "",
            "engine": "tesseract",
            "warning": "tesseract CLI not found; OCR skipped",
        },
    )
    upload_response = client.post(
        "/api/v1/requirement-sources/upload",
        json={
            "source_id": "SRC-UPLOAD-IMAGE-FILE-001",
            "source_type": "requirement_doc",
            "title": "图片证据需求",
            "files": [
                {
                    "filename": "prototype.png",
                    "content_base64": b64encode(b"\x89PNG\r\n\x1a\nimage-bytes").decode("ascii"),
                    "mime_type": "image/png",
                },
            ],
            "metadata": {},
        },
        headers={"X-Actor": "user:qa_lead"},
    )

    assert upload_response.status_code == 201
    source = upload_response.json()
    image_id = source["metadata"]["document_normalization"]["image_index"][0]["image_id"]

    file_response = client.get(
        f"/api/v1/requirement-sources/SRC-UPLOAD-IMAGE-FILE-001/evidence-images/{image_id}/file"
    )

    assert file_response.status_code == 200
    assert file_response.headers["content-type"] == "image/png"
    assert file_response.content == b"\x89PNG\r\n\x1a\nimage-bytes"


def test_requirement_source_evidence_image_rejects_unknown_image_id(client, monkeypatch):
    """覆盖需求源证据图片拒绝未知图片id场景，断言状态码、持久化结果和副作用符合预期。"""
    monkeypatch.setattr(
        services,
        "_ocr_image_file",
        lambda path: {
            "status": "unavailable",
            "text": "",
            "engine": "tesseract",
            "warning": "tesseract CLI not found; OCR skipped",
        },
    )
    upload_response = client.post(
        "/api/v1/requirement-sources/upload",
        json={
            "source_id": "SRC-UPLOAD-IMAGE-FILE-404",
            "source_type": "requirement_doc",
            "files": [
                {
                    "filename": "prototype.png",
                    "content_base64": b64encode(b"\x89PNG\r\n\x1a\nimage-bytes").decode("ascii"),
                    "mime_type": "image/png",
                },
            ],
            "metadata": {},
        },
        headers={"X-Actor": "user:qa_lead"},
    )

    assert upload_response.status_code == 201

    file_response = client.get(
        "/api/v1/requirement-sources/SRC-UPLOAD-IMAGE-FILE-404/evidence-images/IMG-999/file"
    )

    assert file_response.status_code == 404
    assert "IMG-999" in file_response.json()["detail"]


def test_requirement_source_upload_uses_optional_ocr_text(client, monkeypatch):
    """覆盖需求源上传使用可选OCR文本场景，断言状态码、持久化结果和副作用符合预期。"""
    monkeypatch.setattr(
        services,
        "_ocr_image_file",
        lambda path: {
            "status": "extracted",
            "text": "登录成功率指标口径：OCR 提取文本。",
            "engine": "tesseract",
            "language": "chi_sim+eng",
            "warning": "",
        },
    )
    response = client.post(
        "/api/v1/requirement-sources/upload",
        json={
            "source_id": "SRC-UPLOAD-OCR-001",
            "source_type": "requirement_doc",
            "title": "OCR 图片需求",
            "files": [
                {
                    "filename": "login-ocr.png",
                    "content_base64": b64encode(b"\x89PNG\r\n\x1a\n").decode("ascii"),
                    "mime_type": "image/png",
                },
            ],
            "metadata": {},
        },
        headers={"X-Actor": "user:qa_lead"},
    )

    assert response.status_code == 201
    source = response.json()
    assert "OCR 提取文本" in source["content_text"]
    normalization = source["metadata"]["document_normalization"]
    assert normalization["status"] == "ready"
    assert normalization["image_index"][0]["ocr_status"] == "extracted"
    assert "OCR 提取文本" in normalization["image_index"][0]["ocr_text"]
    assert normalization["metric_definitions"][0]["data_source"] == "login-ocr.png"


def test_requirement_source_upload_extracts_docx_embedded_assets(client, monkeypatch):
    """覆盖需求源上传抽取docxembeddedassets场景，断言状态码、持久化结果和副作用符合预期。"""
    monkeypatch.setattr(
        services,
        "_ocr_image_file",
        lambda path: {
            "status": "empty",
            "text": "",
            "engine": "tesseract",
            "warning": "",
        },
    )
    docx_content = build_minimal_docx_with_assets(
        paragraphs=["登录看板需求说明"],
        image_name="prototype.png",
        image_content=b"\x89PNG\r\n\x1a\n",
        embedded_xlsx_name="metrics.xlsx",
        embedded_xlsx_content=build_minimal_xlsx(["登录成功率指标口径", "分子为登录成功次数"]),
    )
    response = client.post(
        "/api/v1/requirement-sources/upload",
        json={
            "source_id": "SRC-UPLOAD-DOCX-ASSETS-001",
            "source_type": "requirement_doc",
            "title": "DOCX 复合需求",
            "files": [
                {
                    "filename": "login-dashboard.docx",
                    "content_base64": b64encode(docx_content).decode("ascii"),
                    "mime_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                }
            ],
            "metadata": {},
        },
        headers={"X-Actor": "user:qa_lead"},
    )

    assert response.status_code == 201
    source = response.json()
    assert "登录看板需求说明" in source["content_text"]
    assert "登录成功率指标口径" in source["content_text"]
    normalization = source["metadata"]["document_normalization"]
    assert normalization["status"] == "ready"
    assert normalization["markdown_summary"]["has_images"] is True
    assert normalization["markdown_summary"]["has_metric_hints"] is True
    assert normalization["image_index"][0]["source_file"] == "login-dashboard.docx"
    assert normalization["image_index"][0]["docx_member"] == "word/media/prototype.png"
    assert Path(normalization["image_index"][0]["path"]).exists()
    assert normalization["metric_definitions"][0]["data_source"] == "metrics.xlsx"
    upload_file = source["metadata"]["upload_files"][0]
    assert upload_file["embedded_images"] == 1
    assert upload_file["embedded_objects"] == 1


def test_requirement_source_upload_reports_missing_docx_parser(client, monkeypatch):
    """覆盖需求源上传reports缺失docxparser场景，断言状态码、持久化结果和副作用符合预期。"""
    def missing_docx_parser(filename: str, mime_type: str | None, content: bytes) -> str:
        """支撑测试中的缺失docxparser路径，提供稳定夹具或断言辅助。"""
        raise services.HTTPException(
            status_code=services.status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="DOCX upload parsing requires the 'python-docx' package to be installed",
        )

    monkeypatch.setattr(services, "_extract_uploaded_text", missing_docx_parser)
    response = client.post(
        "/api/v1/requirement-sources/upload",
        json={
            "source_id": "SRC-UPLOAD-DOCX-MISSING-001",
            "source_type": "requirement_doc",
            "files": [
                {
                    "filename": "login-requirements.docx",
                    "content_base64": b64encode(b"not-a-real-docx").decode("ascii"),
                    "mime_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                }
            ],
            "metadata": {},
        },
        headers={"X-Actor": "user:qa_lead"},
    )

    assert response.status_code == 422
    assert "python-docx" in response.json()["detail"]


def test_requirement_source_upload_rejects_invalid_base64(client):
    """覆盖需求源上传拒绝无效Base64场景，断言状态码、持久化结果和副作用符合预期。"""
    response = client.post(
        "/api/v1/requirement-sources/upload",
        json={
            "source_id": "SRC-UPLOAD-BAD64-001",
            "source_type": "prd",
            "files": [
                {
                    "filename": "bad.md",
                    "content_base64": "not-base64%%",
                    "mime_type": "text/markdown",
                }
            ],
            "metadata": {},
        },
        headers={"X-Actor": "user:qa_lead"},
    )

    assert response.status_code == 400
    assert "content_base64 is invalid" in response.json()["detail"]


def build_minimal_xlsx(values: list[str]) -> bytes:
    """支撑测试中的buildminimalxlsx路径，提供稳定夹具或断言辅助。"""
    namespace = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    shared_strings = "".join(f"<si><t>{value}</t></si>" for value in values)
    cells = "".join(
        f'<c r="{chr(65 + index)}1" t="s"><v>{index}</v></c>'
        for index, _value in enumerate(values)
    )
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr(
            "xl/sharedStrings.xml",
            f'<sst xmlns="{namespace}" count="{len(values)}" uniqueCount="{len(values)}">{shared_strings}</sst>',
        )
        archive.writestr(
            "xl/worksheets/sheet1.xml",
            f'<worksheet xmlns="{namespace}"><sheetData><row r="1">{cells}</row></sheetData></worksheet>',
        )
    return buffer.getvalue()


def build_minimal_docx_with_assets(
    *,
    paragraphs: list[str],
    image_name: str,
    image_content: bytes,
    embedded_xlsx_name: str,
    embedded_xlsx_content: bytes,
) -> bytes:
    """支撑测试中的buildminimaldocx带有assets路径，提供稳定夹具或断言辅助。"""
    namespace = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    paragraph_xml = "".join(
        f"<w:p><w:r><w:t>{value}</w:t></w:r></w:p>"
        for value in paragraphs
    )
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Default Extension="png" ContentType="image/png"/>
  <Default Extension="xlsx" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>
""",
        )
        archive.writestr(
            "_rels/.rels",
            """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>
""",
        )
        archive.writestr(
            "word/document.xml",
            f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{namespace}"><w:body>{paragraph_xml}</w:body></w:document>',
        )
        archive.writestr(f"word/media/{image_name}", image_content)
        archive.writestr(f"word/embeddings/{embedded_xlsx_name}", embedded_xlsx_content)
    return buffer.getvalue()
