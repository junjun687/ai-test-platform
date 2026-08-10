from __future__ import annotations

from typing import Literal


WORKER_COMMAND_TYPES = (
    "run_once",
    "auto_healing",
    "result_governance",
    "repair_suggestion",
    "apply_repair_suggestion",
    "apply_code_repair",
    "open_code_repair_pr",
    "merge_code_repair",
    "sync_code_repair_status",
    "sync_code_repair_statuses",
    "cleanup_artifacts",
    "dry_run",
    "generate_functional_cases",
    "reconcile_stale_executions",
)

WorkerCommandType = Literal[
    "run_once",
    "auto_healing",
    "result_governance",
    "repair_suggestion",
    "apply_repair_suggestion",
    "apply_code_repair",
    "open_code_repair_pr",
    "merge_code_repair",
    "sync_code_repair_status",
    "sync_code_repair_statuses",
    "cleanup_artifacts",
    "dry_run",
    "generate_functional_cases",
    "reconcile_stale_executions",
]

WORKER_COMMAND_TYPES_SET = frozenset(WORKER_COMMAND_TYPES)
