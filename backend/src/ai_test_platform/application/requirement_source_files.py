"""Requirement source upload file handling helpers."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from io import BytesIO
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from fastapi import HTTPException, status

from ai_test_platform.settings import Settings


def _requirement_source_root(settings: Settings, source_id: str) -> Path:
    """返回指定需求源的受控文件根目录，并确保目录存在。"""
    return Path(settings.artifact_root).expanduser().resolve() / "requirement-sources" / source_id


def _unique_upload_path(root: Path, filename: str) -> Path:
    """为上传文件生成不冲突的落盘路径。"""
    candidate = root / filename
    if not candidate.exists():
        return candidate
    stem = candidate.stem or "uploaded"
    suffix = candidate.suffix
    for index in range(2, 10_000):
        indexed = root / f"{stem}-{index}{suffix}"
        if not indexed.exists():
            return indexed
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"too many duplicate files named {filename!r}")


def _extract_xlsx_text(content: bytes) -> str:
    """读取 xlsx 工作簿中的共享字符串和单元格文本，合并为可检索正文。"""
    namespace = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    try:
        with ZipFile(BytesIO(content)) as archive:
            shared_strings: list[str] = []
            if "xl/sharedStrings.xml" in archive.namelist():
                root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
                for item in root.findall(f".//{namespace}si"):
                    shared_strings.append("".join(text.text or "" for text in item.findall(f".//{namespace}t")))

            rows: list[str] = []
            sheet_paths = sorted(
                name
                for name in archive.namelist()
                if name.startswith("xl/worksheets/sheet") and name.endswith(".xml")
            )
            for sheet_path in sheet_paths:
                root = ET.fromstring(archive.read(sheet_path))
                for row in root.findall(f".//{namespace}row"):
                    values: list[str] = []
                    for cell in row.findall(f"{namespace}c"):
                        inline = "".join(text.text or "" for text in cell.findall(f".//{namespace}t"))
                        value_node = cell.find(f"{namespace}v")
                        if inline:
                            value = inline
                        elif value_node is None or value_node.text is None:
                            value = ""
                        elif cell.attrib.get("t") == "s":
                            value = shared_strings[int(value_node.text)]
                        else:
                            value = value_node.text
                        if value:
                            values.append(value)
                    if values:
                        rows.append("\t".join(values))
            return "\n".join(rows).strip()
    except (BadZipFile, ET.ParseError, IndexError, KeyError, ValueError):
        return ""


def _docx_embedded_assets(
    *,
    filename: str,
    content: bytes,
    target_root: Path,
) -> dict[str, list[dict[str, Any]]]:
    """从 docx 压缩包中提取内嵌图片和表格资产索引。"""
    images: list[dict[str, Any]] = []
    embeddings: list[dict[str, Any]] = []
    safe_stem = Path(filename).stem or "docx"
    asset_root = target_root / "extracted-assets" / safe_stem
    try:
        with ZipFile(BytesIO(content)) as archive:
            for member in sorted(archive.namelist()):
                if member.endswith("/"):
                    continue
                member_path = Path(member)
                if member.startswith("word/media/"):
                    raw = archive.read(member)
                    asset_path = _unique_upload_path(asset_root, member_path.name)
                    asset_path.parent.mkdir(parents=True, exist_ok=True)
                    asset_path.write_bytes(raw)
                    images.append(
                        {
                            "filename": asset_path.name,
                            "path": str(asset_path),
                            "source_file": filename,
                            "docx_member": member,
                            "mime_type": _image_mime_type(asset_path.name),
                            "size_bytes": len(raw),
                            "description": "DOCX 内嵌图片，已从 word/media 抽取",
                        }
                    )
                elif member.startswith("word/embeddings/"):
                    raw = archive.read(member)
                    asset_path = _unique_upload_path(asset_root, member_path.name)
                    asset_path.parent.mkdir(parents=True, exist_ok=True)
                    asset_path.write_bytes(raw)
                    extracted_text = _extract_xlsx_text(raw) if member_path.suffix.lower() == ".xlsx" else ""
                    embeddings.append(
                        {
                            "filename": asset_path.name,
                            "path": str(asset_path),
                            "source_file": filename,
                            "docx_member": member,
                            "file_kind": "xlsx" if extracted_text else "embedded_object",
                            "text_extracted": bool(extracted_text),
                            "extracted_text": extracted_text,
                        }
                    )
    except (BadZipFile, OSError):
        return {"images": [], "embeddings": []}
    return {"images": images, "embeddings": embeddings}


def _image_mime_type(filename: str) -> str | None:
    """根据图片文件扩展名推断 MIME 类型。"""
    suffix = Path(filename).suffix.lower()
    return {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".gif": "image/gif",
        ".webp": "image/webp",
        ".bmp": "image/bmp",
        ".svg": "image/svg+xml",
        ".tif": "image/tiff",
        ".tiff": "image/tiff",
    }.get(suffix)


def _ocr_image_file(path: Path) -> dict[str, Any]:
    """调用可用 OCR 引擎识别图片文本，并返回识别内容和来源说明。"""
    tesseract = shutil.which("tesseract")
    if not tesseract:
        return {
            "status": "unavailable",
            "text": "",
            "engine": "tesseract",
            "warning": "tesseract CLI not found; OCR skipped",
        }

    language = os.getenv("TESTCASE_OCR_LANG", "chi_sim+eng").strip() or "chi_sim+eng"
    commands = [
        [tesseract, str(path), "stdout", "-l", language],
        [tesseract, str(path), "stdout"],
    ]
    last_error = ""
    for index, command in enumerate(commands):
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                check=False,
                text=True,
                timeout=30,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            last_error = str(exc)
            continue
        if completed.returncode == 0:
            text = completed.stdout.strip()
            return {
                "status": "extracted" if text else "empty",
                "text": text,
                "engine": "tesseract",
                "language": language if index == 0 else "default",
                "warning": "" if text else "tesseract produced no OCR text",
            }
        last_error = (completed.stderr or completed.stdout or "").strip()
    return {
        "status": "failed",
        "text": "",
        "engine": "tesseract",
        "language": language,
        "warning": last_error or "tesseract OCR failed",
    }


def _extract_uploaded_text(filename: str, mime_type: str | None, content: bytes) -> str:
    """根据上传文件类型抽取文本、图片索引、OCR 内容和指标线索。"""
    lower = filename.lower()
    if lower.endswith((".txt", ".md", ".markdown", ".csv", ".json", ".yaml", ".yml", ".xml", ".html", ".htm")):
        return content.decode("utf-8", errors="ignore").strip()
    if lower.endswith(".pdf") or mime_type == "application/pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="PDF upload parsing requires the 'pypdf' package to be installed",
            ) from exc

        reader = PdfReader(BytesIO(content))
        return "\n".join((page.extract_text() or "").strip() for page in reader.pages).strip()
    if lower.endswith(".docx") or mime_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
        try:
            from docx import Document
        except ImportError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="DOCX upload parsing requires the 'python-docx' package to be installed",
            ) from exc

        document = Document(BytesIO(content))
        return "\n".join(paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()).strip()
    if lower.endswith(".xlsx") or mime_type == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet":
        return _extract_xlsx_text(content)
    try:
        return content.decode("utf-8").strip()
    except UnicodeDecodeError:
        return ""


def _uploaded_file_kind(filename: str, mime_type: str | None) -> str:
    """根据上传文件名和 MIME 类型识别文档、图片、表格或纯文本类型。"""
    lower = filename.lower()
    mime = (mime_type or "").lower()
    if lower.endswith((".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".svg")) or mime.startswith("image/"):
        return "image"
    if lower.endswith(".pdf") or mime == "application/pdf":
        return "pdf"
    if lower.endswith(".docx") or "wordprocessingml" in mime:
        return "docx"
    if lower.endswith((".xlsx", ".xls")) or "spreadsheetml" in mime:
        return "xlsx"
    if lower.endswith((".md", ".markdown")):
        return "markdown"
    if lower.endswith((".txt", ".csv", ".json", ".yaml", ".yml", ".xml", ".html", ".htm")):
        return "text"
    return "binary"


def _uploaded_source_reference(filename: str, text: str) -> dict[str, Any]:
    """生成上传需求源的来源引用，记录文件名、大小、类型和哈希。"""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return {
        "source_file": filename,
        "section": lines[0][:120] if lines else filename,
        "line_count": len(lines),
        "char_count": len(text),
    }


def _uploaded_metric_definitions(filename: str, text: str) -> list[dict[str, Any]]:
    """从文档归一化结果中提取指标口径，供生成用例和导出文件引用。"""
    if not text:
        return []
    metric_terms = ("指标", "口径", "同比", "环比", "分子", "分母", "统计", "dashboard", "metric", "kpi", "formula")
    if not any(term in text.lower() for term in metric_terms):
        return []
    candidates: list[dict[str, Any]] = []
    for line in text.splitlines():
        clean = re.sub(r"\s+", " ", line).strip()
        if not clean:
            continue
        if any(term in clean.lower() for term in metric_terms):
            candidates.append(
                {
                    "metric_name": clean[:80],
                    "data_source": filename,
                    "definition": clean,
                    "notes": "上传解析自动识别的指标/口径线索，需人工确认",
                }
            )
        if len(candidates) >= 20:
            break
    return candidates
