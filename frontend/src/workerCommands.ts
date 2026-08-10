export const workerCommandTypes = [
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
  "reconcile_stale_executions"
] as const;

export type WorkerCommandType = (typeof workerCommandTypes)[number];

export type WorkerCommandCreatePayload = {
  command_type?: WorkerCommandType;
  worker_id?: string;
  target_run_id?: string;
  max_jobs?: number;
  payload?: Record<string, unknown>;
};
