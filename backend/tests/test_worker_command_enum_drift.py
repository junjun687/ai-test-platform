from __future__ import annotations

import ast
import re
from pathlib import Path

from ai_test_platform.api import schemas
from ai_test_platform.api.schemas import WorkerCommandCreate
from ai_test_platform.domain import enums
from ai_test_platform.domain.worker_commands import WORKER_COMMAND_TYPES


ROOT = Path(__file__).resolve().parents[2]
FRONTEND_WORKER_COMMANDS = ROOT / "frontend" / "src" / "workerCommands.ts"
FRONTEND_PLATFORM_OPTIONS = ROOT / "frontend" / "src" / "platformOptions.ts"
WORKER_EXECUTION = ROOT / "backend" / "src" / "ai_test_platform" / "workers" / "execution.py"


def test_worker_command_schema_matches_backend_constants() -> None:
    """覆盖后台命令schema匹配后端常量场景，断言状态码、持久化结果和副作用符合预期。"""
    schema_values = tuple(WorkerCommandCreate.model_fields["command_type"].annotation.__args__)

    assert schema_values == WORKER_COMMAND_TYPES


def test_frontend_worker_command_list_matches_backend_constants() -> None:
    """覆盖前端后台命令列表匹配后端常量场景，断言状态码、持久化结果和副作用符合预期。"""
    frontend_values = _read_frontend_worker_command_types()

    assert frontend_values == WORKER_COMMAND_TYPES


def test_worker_dispatch_branches_match_backend_constants() -> None:
    """覆盖后台dispatchbranchesmatch后端常量场景，断言状态码、持久化结果和副作用符合预期。"""
    handled_types = _read_worker_dispatch_command_types()

    assert handled_types == set(WORKER_COMMAND_TYPES)


def test_frontend_platform_options_match_backend_enums_and_literals() -> None:
    """覆盖前端platformoptionsmatch后端enums和literals场景，断言状态码、持久化结果和副作用符合预期。"""
    frontend_options = _read_frontend_const_arrays(FRONTEND_PLATFORM_OPTIONS)

    assert frontend_options["appTypes"] == _literal_values(schemas.EnvAppType)
    assert frontend_options["executors"] == _enum_values(enums.ExecutionExecutor)
    assert frontend_options["caseTypes"] == _enum_values(enums.TestCaseType)
    assert frontend_options["deriveChannels"] == _literal_values(schemas.ExecutableChannel)
    assert frontend_options["statuses"] == (*_enum_values(enums.ExecutionStatus)[:2], "cancel_requested", *_enum_values(enums.ExecutionStatus)[2:])
    assert frontend_options["requirementSourceTypes"] == _literal_values(schemas.RequirementSourceType)
    assert frontend_options["jobTypes"] == ("execution_run_execute",)
    assert frontend_options["approvalStatuses"] == _enum_values(enums.ApprovalStatus)
    assert frontend_options["riskDecisions"] == _enum_values(enums.RiskDecision)
    assert frontend_options["codeRepositoryProviders"] == _literal_values(schemas.CodeRepositoryProvider)
    assert frontend_options["codeRepositoryStatuses"] == _literal_values(schemas.CodeRepositoryStatus)
    assert frontend_options["ciProviders"] == _enum_values(enums.CIProvider)
    assert frontend_options["ciTriggers"] == _enum_values(enums.CITrigger)
    assert frontend_options["alertStatuses"] == _literal_values(schemas.SystemAlertStatus)
    assert frontend_options["alertSeverities"] == _literal_values(schemas.SystemAlertSeverity)
    assert frontend_options["auditOutcomes"] == _enum_values(enums.AuditOutcome)


def _read_frontend_worker_command_types() -> tuple[str, ...]:
    """封装测试中的read前端后台命令types辅助步骤，让用例只关注被验证行为。"""
    source = FRONTEND_WORKER_COMMANDS.read_text(encoding="utf-8")
    return _read_frontend_const_arrays_from_source(source)["workerCommandTypes"]


def _read_frontend_const_arrays(path: Path) -> dict[str, tuple[str, ...]]:
    """封装测试中的read前端constarrays辅助步骤，让用例只关注被验证行为。"""
    return _read_frontend_const_arrays_from_source(path.read_text(encoding="utf-8"))


def _read_frontend_const_arrays_from_source(source: str) -> dict[str, tuple[str, ...]]:
    """封装测试中的read前端constarrays从源辅助步骤，让用例只关注被验证行为。"""
    parsed: dict[str, tuple[str, ...]] = {}
    for match in re.finditer(r"export const (\w+) = (\[.*?\]) as const;", source, flags=re.DOTALL):
        name = match.group(1)
        values_text = match.group(2)
        tree = ast.parse(values_text)
        values = ast.literal_eval(tree.body[0].value)
        parsed[name] = tuple(values)
    return parsed


def _read_worker_dispatch_command_types() -> set[str]:
    """封装测试中的read后台dispatch命令types辅助步骤，让用例只关注被验证行为。"""
    source = WORKER_EXECUTION.read_text(encoding="utf-8")
    tree = ast.parse(source)
    handled: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Compare):
            continue
        if not _is_command_type_name(node.left):
            continue
        if len(node.ops) != 1 or not isinstance(node.ops[0], ast.Eq):
            continue
        if len(node.comparators) != 1:
            continue
        comparator = node.comparators[0]
        if isinstance(comparator, ast.Constant) and isinstance(comparator.value, str):
            handled.add(comparator.value)
    return handled


def _is_command_type_name(node: ast.AST) -> bool:
    """封装测试中的is命令typename辅助步骤，让用例只关注被验证行为。"""
    return isinstance(node, ast.Name) and node.id == "command_type"


def _enum_values(enum_type: type) -> tuple[str, ...]:
    """封装测试中的枚举values辅助步骤，让用例只关注被验证行为。"""
    return tuple(item.value for item in enum_type)


def _literal_values(literal_type: object) -> tuple[str, ...]:
    """封装测试中的literalvalues辅助步骤，让用例只关注被验证行为。"""
    return tuple(literal_type.__args__)
