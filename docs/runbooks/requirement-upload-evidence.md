# 需求上传文档证据与 OCR

本文说明需求上传后的文档规范化、图片证据索引、指标口径抽取和可选 OCR 行为。

## 支持范围

`POST /api/v1/requirement-sources/upload` 会在保存原始文件后生成 `metadata.document_normalization`，用于后续测试点、测试用例、XMind 和 Excel 导出。

当前会沉淀这些结构：

- `source_references`：从文档正文、OCR 文本或嵌入对象中抽取的可追溯来源片段。
- `image_index`：上传图片或 DOCX 内嵌图片的索引、存储路径、OCR 状态和 OCR 文本摘要。
- `metric_definitions`：从正文、OCR 文本和嵌入表格中识别到的指标、统计口径、公式和同比/环比等口径线索。
- `markdown_summary`：用于前端详情展示和后续生成上下文的规范化摘要。
- `warnings`：不阻断上传的规范化问题，例如 OCR 不可用、嵌入对象格式不支持等。

前端在需求详情页的“文档证据”面板会直接展示来源引用、图片索引、OCR 状态、指标口径和原始规范化元数据。

## DOCX 嵌入证据

DOCX 上传时会额外处理：

- `word/media/*` 图片会抽取到 `artifacts/requirement-sources/<source_id>/extracted-assets/<docx-stem>/`。
- `word/embeddings/*.xlsx` 会尝试解析文本，并追加到需求正文上下文。
- 其他不支持的嵌入对象会记录到 `document_normalization.warnings`，不会阻断上传。

## 可选 OCR

图片 OCR 使用本机 `tesseract` CLI。OCR 是增强能力，不是上传硬依赖：

- 已安装 `tesseract`：上传图片和 DOCX 内嵌图片时会尝试 OCR，并把结果写入 `image_index` 和 `source_references`。
- 未安装 `tesseract`：上传仍然成功，图片证据保留，OCR 字段显示不可用并记录 warning。

macOS 安装示例：

```bash
brew install tesseract tesseract-lang
```

默认 OCR 语言：

```bash
TESTCASE_OCR_LANG=chi_sim+eng
```

如果本机没有中文语言包，可以临时改为英文：

```bash
TESTCASE_OCR_LANG=eng
```

## 运行态检查

后端 `/runtimez` 和 `/api/v1/runtimez` 会返回 OCR 运行态：

```json
{
  "ocr": {
    "status": "ok",
    "enabled": true,
    "engine": "tesseract",
    "language": "chi_sim+eng",
    "binary_path": "/opt/homebrew/bin/tesseract",
    "warnings": []
  }
}
```

当 `enabled=false` 或 `status=warning` 时，前端总览会在“运行态”区域提示 OCR 图片识别不可用。此状态不影响需求上传，但会降低图片型需求材料的自动抽取质量。

## 生成与导出联动

需求生成流程会继承上传阶段的 `document_normalization`：

- 测试点和测试用例生成时可引用图片证据、OCR 文本和指标口径。
- Excel 导出会包含“需求分析”“测试点”“测试用例”“需求覆盖矩阵”“待确认项”。
- 当存在图片或指标证据时，Excel 会额外包含“图片索引”和“指标口径”工作表。

## 排障

- OCR 状态为 `warning`：先检查 `tesseract --version` 是否可执行，再检查 `TESTCASE_OCR_LANG` 对应语言包是否安装。
- OCR 文本为空：确认图片清晰度、文字方向和语言配置；上传不会失败，但建议人工补充说明。
- DOCX 嵌入表格未抽取：目前只解析嵌入的 `.xlsx`，其他嵌入对象会记录 warning。
- 前端看不到文档证据：确认需求源详情返回的 `metadata.document_normalization` 非空，并刷新需求详情页。
