"""Functional case export file writers."""

from __future__ import annotations

import json
from hashlib import sha256
from html import escape
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

from ai_test_platform.infrastructure.db.models.test_case import (
    FunctionalCaseGenerationRun,
    FunctionalTestCase,
    RequirementSource,
)


def _write_functional_cases_template_xlsx(path: Path, source: RequirementSource, cases: list[FunctionalTestCase]) -> None:
    """写出平台兼容的功能用例导入模板，包含字段说明、前置条件、步骤和预期结果。"""
    headers = [
        "用例目录",
        "需求ID",
        "用例编号",
        "用例名称",
        "前置条件",
        "用例步骤",
        "预期结果",
        "用例类型",
        "是否冒烟用例",
        "用例状态",
        "用例等级",
    ]
    instructions = [
        "[字段填写说明]“用例目录”请填写完整路径，用“-”分隔。如果目录为空，默认导入为“未规划目录”中；如果用例目录不存在，请在预览页面选择是否要自动创建目录。",
        "“需求ID”请填写需求ID，多个需求ID以英文;号隔开。需求必须是本项目下的需求。",
        "系统简称_迭代（按发版日期）功能名称_00001\neg：OCMS_20260210（按发版日期）_委托加工_00001\n\n\n若ai生成的用例\nAI_系统简称_迭代（按发版日期）功能名称_00001\neg：AI_OCMS_20260210（按发版日期）_委托加工_00001",
        "“用例名称”为必填项。",
        "“前置条件”请填写合法文本。",
        "“用例步骤”请填写合法文本。",
        "“预期结果”请填写合法文本。",
        "“用例类型”请填写：功能测试、接口测试、性能测试、安全性测试、其他。",
        "是/否",
        "“用例状态”请填写：正常、待更新、已废弃。",
        "“用例等级”请填写：高、中、低。",
    ]
    rows = [
        [
            source.title or source.source_id,
            item.requirement_id,
            _template_case_code(item.functional_case_id),
            item.title,
            _join_cell_lines(item.preconditions_json),
            _numbered_cell_lines(item.business_steps_json),
            _numbered_cell_lines(item.expected_results_json),
            "功能测试",
            _case_smoke_flag(item),
            _template_case_status(item.review_status),
            _template_case_priority(item.priority),
        ]
        for item in cases
    ]
    if not rows:
        rows = [["", "", "", "", "", "", "", "", "", "", ""]]
    _write_template_xlsx(path, "测试用例导入模板", headers, instructions, rows)


def _template_case_code(functional_case_id: str) -> str:
    """给导出模板中的用例编号补齐 AI_ 前缀，保证外部导入能识别生成用例。"""
    return functional_case_id if functional_case_id.startswith("AI_") else f"AI_{functional_case_id}"


def _template_case_status(review_status: str) -> str:
    """把平台复核状态映射为外部导入模板要求的用例状态。"""
    if review_status == "archived":
        return "已废弃"
    if review_status in {"generated", "draft"}:
        return "待更新"
    return "正常"


def _template_case_priority(priority: str) -> str:
    """把平台优先级枚举映射为导入模板中的高、中、低。"""
    return {"high": "高", "medium": "中", "low": "低"}.get(priority, priority or "中")


def _case_smoke_flag(functional_case: FunctionalTestCase) -> str:
    """根据标签和优先级判断导出模板中的“是否冒烟用例”。"""
    tags = {str(item).lower() for item in _string_list_from_any(functional_case.tags_json)}
    return "是" if {"smoke", "冒烟", "p0", "critical"} & tags or functional_case.priority == "high" else "否"


def _numbered_cell_lines(value: Any) -> str:
    """把步骤或预期结果列表转成 Excel 单元格内的编号多行文本。"""
    items = _string_list_from_any(value)
    return "\n".join(f"{index}. {item}" for index, item in enumerate(items, start=1))


def _write_generation_cases_xlsx(path: Path, run: FunctionalCaseGenerationRun) -> None:
    """把本次生成的需求、测试点、用例、覆盖矩阵、待确认项和证据索引写入 Excel。"""
    requirements = _dict_list_from_any(run.raw_output_json.get("requirements"))
    test_points = _dict_list_from_any(run.raw_output_json.get("test_points"))
    test_cases = _dict_list_from_any(run.raw_output_json.get("test_cases"))
    coverage = _dict_list_from_any(run.coverage_matrix_json)
    questions = _dict_list_from_any(run.open_questions_json)
    image_index = _dict_list_from_any(run.raw_output_json.get("image_index"))
    metric_definitions = _dict_list_from_any(run.raw_output_json.get("metric_definitions"))
    sheets = [
        (
            "需求分析",
            ["需求ID", "需求标题", "需求描述", "验收标准", "业务规则", "来源位置", "风险"],
            [
                [
                    item.get("requirement_id"),
                    item.get("title") or item.get("name"),
                    item.get("description") or item.get("content"),
                    _join_cell_lines(item.get("acceptance_criteria") or item.get("acceptanceCriteria")),
                    _join_cell_lines(item.get("business_rules") or item.get("rules")),
                    item.get("source_reference") or item.get("evidence_location") or item.get("section"),
                    item.get("risk") or item.get("risk_level"),
                ]
                for item in requirements
            ],
        ),
        (
            "测试点",
            ["测试点ID", "需求ID", "测试点", "设计方法", "风险等级", "优先级", "来源位置"],
            [
                [
                    item.get("test_point_id"),
                    item.get("requirement_id"),
                    item.get("title") or item.get("name"),
                    item.get("method") or item.get("design_method"),
                    item.get("risk") or item.get("risk_level"),
                    item.get("priority"),
                    item.get("source_reference") or item.get("evidence_location"),
                ]
                for item in test_points
            ],
        ),
        (
            "测试用例",
            [
                "用例编号",
                "需求ID",
                "测试点ID",
                "用例名称",
                "前置条件",
                "用例步骤",
                "预期结果",
                "用例类型",
                "优先级",
                "风险等级",
                "自动化候选",
                "自动化层级",
                "标签",
            ],
            [
                [
                    case.get("case_id"),
                    case.get("requirement_id"),
                    case.get("test_point_id"),
                    case.get("title"),
                    _join_cell_lines(case.get("preconditions")),
                    _join_cell_lines(case.get("steps") or case.get("business_steps")),
                    _join_cell_lines(case.get("expected_results")),
                    case.get("type"),
                    case.get("priority"),
                    case.get("risk_level"),
                    "是" if bool(case.get("automation_candidate")) else "否",
                    case.get("automation_level"),
                    _join_cell_lines(case.get("tags")),
                ]
                for case in test_cases
            ],
        ),
        (
            "需求覆盖矩阵",
            ["需求ID", "测试点ID", "用例编号", "覆盖状态"],
            [
                [
                    item.get("requirement_id"),
                    item.get("test_point_id"),
                    item.get("case_id"),
                    item.get("coverage_status"),
                ]
                for item in coverage
            ],
        ),
        (
            "待确认项",
            [
                "问题",
                "影响",
                "建议",
                "证据类型",
                "证据位置",
                "关联图片",
                "关联需求ID",
                "关联测试点ID",
                "关联用例编号",
            ],
            [
                [
                    item.get("question") or item.get("title"),
                    item.get("impact"),
                    item.get("recommendation") or item.get("suggestion"),
                    item.get("evidence_type"),
                    item.get("evidence_location") or item.get("evidence"),
                    item.get("related_image") or item.get("image_ref"),
                    item.get("related_requirement_id") or item.get("requirement_id"),
                    item.get("related_test_point_id") or item.get("test_point_id"),
                    item.get("related_case_id") or item.get("case_id"),
                ]
                for item in questions
            ],
        ),
    ]
    if image_index:
        sheets.append(
            (
                "图片索引",
                ["图片ID", "文件名", "路径", "尺寸", "关联模块", "关联嵌入表格", "内容说明"],
                [
                    [
                        item.get("image_id"),
                        item.get("filename") or item.get("name"),
                        item.get("path") or item.get("file_path"),
                        item.get("size") or item.get("dimensions"),
                        item.get("module") or item.get("related_module"),
                        item.get("embedded_table") or item.get("related_embedded_table"),
                        item.get("description") or item.get("content_summary"),
                    ]
                    for item in image_index
                ],
            )
        )
    if metric_definitions:
        sheets.append(
            (
                "指标口径",
                ["指标名称", "数据来源", "统计口径/计算逻辑", "格式", "单位", "备注", "关联图片或嵌入表"],
                [
                    [
                        item.get("metric_name") or item.get("name"),
                        item.get("data_source"),
                        item.get("definition") or item.get("calculation") or item.get("formula"),
                        item.get("format"),
                        item.get("unit"),
                        item.get("notes") or item.get("remark"),
                        item.get("related_image") or item.get("related_embedded_table"),
                    ]
                    for item in metric_definitions
                ],
            )
        )
    _write_xlsx(path, sheets)


def _write_generation_test_points_xmind(path: Path, run: FunctionalCaseGenerationRun) -> None:
    """把生成的测试点和用例组织成 XMind 主题树，方便评审测试覆盖。"""
    test_points = _dict_list_from_any(run.raw_output_json.get("test_points"))
    test_cases = _dict_list_from_any(run.raw_output_json.get("test_cases"))
    cases_by_point: dict[str, list[dict[str, Any]]] = {}
    for case in test_cases:
        cases_by_point.setdefault(str(case.get("test_point_id") or "未归类"), []).append(case)

    root_children = [
        _xmind_topic(
            "生成信息",
            [
                _xmind_topic(f"生成记录：{run.generation_id}"),
                _xmind_topic(f"生成模式：{run.generation_mode}"),
                _xmind_topic(f"模型：{run.llm_model or '-'}"),
            ],
        )
    ]
    test_point_topics: list[dict[str, Any]] = []
    if test_points:
        for point in test_points:
            point_id = str(point.get("test_point_id") or "TP-UNKNOWN")
            point_title = str(point.get("title") or point.get("name") or point_id)
            requirement_id = str(point.get("requirement_id") or "-")
            risk = str(point.get("risk") or point.get("risk_level") or "-")
            children = [
                _xmind_topic(f"需求ID：{requirement_id}"),
                _xmind_topic(f"风险：{risk}"),
            ]
            children.extend(_xmind_case_topic(case) for case in cases_by_point.get(point_id, []))
            test_point_topics.append(_xmind_topic(f"{point_id} {point_title}", children))
    else:
        for point_id, cases in cases_by_point.items():
            test_point_topics.append(
                _xmind_topic(str(point_id), [_xmind_case_topic(case) for case in cases])
            )
    root_children.append(_xmind_topic("测试点", test_point_topics or [_xmind_topic("暂无测试点")]))

    if run.open_questions_json:
        root_children.append(
            _xmind_topic(
                "待确认项",
                [
                    _xmind_topic(str(item.get("question") or item.get("title") or item))
                    for item in _dict_list_from_any(run.open_questions_json)
                ],
            )
        )

    content = [
        {
            "id": _xmind_id("sheet", run.generation_id),
            "class": "sheet",
            "title": f"{run.source_id} 测试点",
            "rootTopic": _xmind_topic(f"{run.source_id} 测试点", root_children),
        }
    ]
    metadata = {
        "creator": {"name": "AI Test Platform"},
        "source_id": run.source_id,
        "generation_id": run.generation_id,
        "generation_mode": run.generation_mode,
    }
    manifest = {
        "file-entries": {
            "content.json": {},
            "metadata.json": {},
        }
    }
    with ZipFile(path, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("content.json", json.dumps(content, ensure_ascii=False, indent=2))
        archive.writestr("metadata.json", json.dumps(metadata, ensure_ascii=False, indent=2))
        archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))


def _xmind_topic(title: str, children: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """创建 XMind topic 节点，并在有子节点时挂接到 attached children。"""
    topic = {
        "id": _xmind_id("topic", title),
        "class": "topic",
        "title": title,
    }
    if children:
        topic["children"] = {"attached": children}
    return topic


def _xmind_case_topic(case: dict[str, Any]) -> dict[str, Any]:
    """把单条测试用例转换为 XMind 节点，附带优先级、步骤和预期结果。"""
    case_id = str(case.get("case_id") or "TC-UNKNOWN")
    title = str(case.get("title") or case_id)
    priority = str(case.get("priority") or "-")
    children = [_xmind_topic(f"优先级：{priority}")]
    steps = _string_list_from_any(case.get("steps") or case.get("business_steps"))
    expected = _string_list_from_any(case.get("expected_results"))
    if steps:
        children.append(_xmind_topic("步骤", [_xmind_topic(step) for step in steps]))
    if expected:
        children.append(_xmind_topic("预期", [_xmind_topic(item) for item in expected]))
    return _xmind_topic(f"{case_id} {title}", children)


def _xmind_id(prefix: str, value: str) -> str:
    """根据标题生成稳定的 XMind 节点 ID，避免导出结构每次随机变化。"""
    return f"{prefix}-{sha256(value.encode('utf-8')).hexdigest()[:16]}"


def _xmind_case_lines(case: dict[str, Any], *, indent: str) -> list[str]:
    """把测试用例展开为缩进文本行，保留给调试或备用导出路径使用。"""
    case_id = str(case.get("case_id") or "TC-UNKNOWN")
    title = str(case.get("title") or case_id)
    priority = str(case.get("priority") or "-")
    lines = [f"{indent}- {case_id} {title}", f"{indent}  - 优先级：{priority}"]
    steps = _string_list_from_any(case.get("steps") or case.get("business_steps"))
    expected = _string_list_from_any(case.get("expected_results"))
    if steps:
        lines.append(f"{indent}  - 步骤")
        lines.extend(f"{indent}    - {step}" for step in steps)
    if expected:
        lines.append(f"{indent}  - 预期")
        lines.extend(f"{indent}    - {item}" for item in expected)
    return lines


def _write_xlsx(path: Path, sheets: list[tuple[str, list[str], list[list[Any]]]]) -> None:
    """用最小 OpenXML 结构写出多工作表 xlsx 文件，避免引入重型运行时依赖。"""
    with ZipFile(path, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml",
            """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
  <Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>
""" + "".join(
                f'  <Override PartName="/xl/worksheets/sheet{index}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>\n'
                for index, _sheet in enumerate(sheets, start=1)
            ) + "</Types>\n",
        )
        archive.writestr(
            "_rels/.rels",
            """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>
""",
        )
        archive.writestr("xl/workbook.xml", _xlsx_workbook_xml([sheet[0] for sheet in sheets]))
        archive.writestr("xl/_rels/workbook.xml.rels", _xlsx_workbook_rels_xml(len(sheets)))
        archive.writestr("xl/styles.xml", _xlsx_styles_xml())
        for index, (_name, headers, rows) in enumerate(sheets, start=1):
            archive.writestr(f"xl/worksheets/sheet{index}.xml", _xlsx_sheet_xml(headers, rows))


def _write_template_xlsx(path: Path, sheet_name: str, headers: list[str], instructions: list[str], rows: list[list[Any]]) -> None:
    """写出带字段说明行、样式和列宽的用例导入模板 xlsx。"""
    display_rows = [headers, instructions, *rows]
    column_widths = [23.83, 20.0, 22.01, 20.0, 42.84, 64.32, 51.55, 20.0, 20.0, 20.0, 20.0]
    with ZipFile(path, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml",
            """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
  <Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>
  <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
</Types>
""",
        )
        archive.writestr(
            "_rels/.rels",
            """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>
""",
        )
        archive.writestr("xl/workbook.xml", _xlsx_workbook_xml([sheet_name]))
        archive.writestr("xl/_rels/workbook.xml.rels", _xlsx_workbook_rels_xml(1))
        archive.writestr("xl/styles.xml", _xlsx_template_styles_xml())
        archive.writestr("xl/worksheets/sheet1.xml", _xlsx_template_sheet_xml(display_rows, column_widths))


def _xlsx_workbook_xml(sheet_names: list[str]) -> str:
    """生成 xlsx 工作簿 XML，声明每个工作表名称和关系 ID。"""
    sheets = "\n".join(
        f'    <sheet name="{_xml_text(name[:31])}" sheetId="{index}" r:id="rId{index}"/>'
        for index, name in enumerate(sheet_names, start=1)
    )
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets>
{sheets}
  </sheets>
</workbook>
"""


def _xlsx_workbook_rels_xml(sheet_count: int) -> str:
    """生成 xlsx 工作簿关系 XML，把 sheet 和 styles 文件连接起来。"""
    relationships = "\n".join(
        f'  <Relationship Id="rId{index}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{index}.xml"/>'
        for index in range(1, sheet_count + 1)
    )
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
{relationships}
  <Relationship Id="rId{sheet_count + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>
"""


def _xlsx_styles_xml() -> str:
    """生成普通导出 xlsx 使用的基础字体、边框和表头样式。"""
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>
  <fills count="1"><fill><patternFill patternType="none"/></fill></fills>
  <borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
  <cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
  <cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0"/></cellXfs>
</styleSheet>
"""


def _xlsx_template_styles_xml() -> str:
    """生成导入模板 xlsx 使用的表头、说明行和正文单元格样式。"""
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <fonts count="3">
    <font><sz val="11"/><name val="Calibri"/></font>
    <font><b/><sz val="11"/><name val="Calibri"/></font>
    <font><sz val="10"/><name val="Calibri"/><color rgb="FF666666"/></font>
  </fonts>
  <fills count="3">
    <fill><patternFill patternType="none"/></fill>
    <fill><patternFill patternType="gray125"/></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FFD9EAF7"/><bgColor indexed="64"/></patternFill></fill>
  </fills>
  <borders count="2">
    <border><left/><right/><top/><bottom/><diagonal/></border>
    <border>
      <left style="thin"><color rgb="FFBFBFBF"/></left>
      <right style="thin"><color rgb="FFBFBFBF"/></right>
      <top style="thin"><color rgb="FFBFBFBF"/></top>
      <bottom style="thin"><color rgb="FFBFBFBF"/></bottom>
      <diagonal/>
    </border>
  </borders>
  <cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
  <cellXfs count="4">
    <xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1"><alignment vertical="top" wrapText="1"/></xf>
    <xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1"><alignment horizontal="center" vertical="center" wrapText="1"/></xf>
    <xf numFmtId="0" fontId="2" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1"><alignment vertical="top" wrapText="1"/></xf>
    <xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1"><alignment vertical="top" wrapText="1"/></xf>
  </cellXfs>
</styleSheet>
"""


def _xlsx_template_sheet_xml(rows: list[list[Any]], column_widths: list[float]) -> str:
    """生成导入模板工作表 XML，包含固定列宽、行高和单元格内容。"""
    columns_xml = "\n".join(
        f'    <col min="{index}" max="{index}" width="{width:.2f}" customWidth="1"/>'
        for index, width in enumerate(column_widths, start=1)
    )
    row_xml = "\n".join(
        f'    <row r="{row_index}" ht="{_xlsx_template_row_height(row_index)}" customHeight="1">' + "".join(
            _xlsx_cell_xml(row_index, column_index, value, style=_xlsx_template_cell_style(row_index))
            for column_index, value in enumerate(row, start=1)
        ) + "</row>"
        for row_index, row in enumerate(rows, start=1)
    )
    dimension = f"A1:{_column_letter(max((len(row) for row in rows), default=1))}{len(rows)}"
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <dimension ref="{dimension}"/>
  <cols>
{columns_xml}
  </cols>
  <sheetData>
{row_xml}
  </sheetData>
</worksheet>
"""


def _xlsx_template_row_height(row_index: int) -> int:
    """按模板行号返回行高，让表头、说明行和正文保持可读。"""
    if row_index == 1:
        return 24
    if row_index == 2:
        return 88
    return 52


def _xlsx_template_cell_style(row_index: int) -> str:
    """按模板行号选择单元格样式，区分表头、说明和数据区。"""
    if row_index == 1:
        return "1"
    if row_index == 2:
        return "2"
    return "3"


def _xlsx_sheet_xml(headers: list[str], rows: list[list[Any]]) -> str:
    """生成普通导出工作表 XML，把表头和数据行写入 sheetData。"""
    all_rows = [headers, *rows]
    row_xml = "\n".join(
        f'    <row r="{row_index}">' + "".join(
            _xlsx_cell_xml(row_index, column_index, value, style="1" if row_index == 1 else None)
            for column_index, value in enumerate(row, start=1)
        ) + "</row>"
        for row_index, row in enumerate(all_rows, start=1)
    )
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>
{row_xml}
  </sheetData>
</worksheet>
"""


def _xlsx_cell_xml(row_index: int, column_index: int, value: Any, *, style: str | None = None) -> str:
    """把单元格值转义后包装成 inlineStr XML 节点。"""
    ref = f"{_column_letter(column_index)}{row_index}"
    style_attr = f' s="{style}"' if style else ""
    return f'<c r="{ref}" t="inlineStr"{style_attr}><is><t>{_xml_text(_cell_text(value))}</t></is></c>'


def _column_letter(index: int) -> str:
    """把一基列序号转换成 Excel 列字母。"""
    letters = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def _xml_text(value: str) -> str:
    """转义 XML 文本中的特殊字符，避免导出文件损坏。"""
    return escape(value, quote=True)


def _cell_text(value: Any) -> str:
    """把 None、字典、列表和普通值转换成可写入单元格的文本。"""
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def _join_cell_lines(value: Any) -> str:
    """把任意输入规范化为字符串列表后合并成 Excel 单元格多行文本。"""
    return "\n".join(_string_list_from_any(value))


def _string_list_from_any(value: Any) -> list[str]:
    """把 None、单值或列表统一转换为字符串列表。"""
    if isinstance(value, list):
        return [str(item) for item in value if item is not None]
    if value is None:
        return []
    return [str(value)]


def _dict_list_from_any(value: Any) -> list[dict[str, Any]]:
    """从任意输入中筛出字典列表，过滤模型输出中的非对象项。"""
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]
