import {
  Activity,
  AlertTriangle,
  Archive,
  Bell,
  Boxes,
  CheckCircle2,
  ClipboardList,
  ChevronLeft,
  ChevronRight,
  Clock3,
  Database,
  Download,
  Eye,
  FileCode2,
  FileText,
  FlaskConical,
  GitMerge,
  GitPullRequest,
  KeyRound,
  Layers3,
  Loader2,
  MonitorCog,
  Play,
  Plus,
  RefreshCw,
  Save,
  Search,
  ServerCog,
  ShieldCheck,
  Trash2,
  Upload,
  Wrench,
  X
} from "lucide-react";
import {
  ChangeEvent,
  createContext,
  FormEvent,
  ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState
} from "react";
import { Link, NavLink, Route, Routes, useSearchParams } from "react-router-dom";
import { ApiError, api, errorMessage } from "./api";
import { buildAppiumRunSummary, type AppiumRunSummary } from "./appiumRunSummary";
import {
  alertSeverities,
  alertStatuses,
  appTypes,
  approvalStatuses,
  auditOutcomes,
  caseTypes,
  ciProviders,
  ciTriggers,
  codeRepositoryProviders,
  codeRepositoryStatuses,
  deriveChannels,
  executors,
  jobTypes,
  requirementSourceTypes,
  riskDecisions,
  statuses
} from "./platformOptions";
import { workerCommandTypes } from "./workerCommands";
import { isSafeExternalUrl, objectValue, parseJsonField, parseJsonObjectField } from "./uiGuards";
import type {
  AccessControlRead,
  AccessPrincipalUpdate,
  ApprovalDecisionCreate,
  ApprovalInboxView,
  ApprovalRuleCreate,
  ApprovalRuleRead,
  ApprovalRequestRead,
  ApprovalTimelineEventRead,
  AssertionReviewRead,
  AuditEventRead,
  BddCompileResult,
  CiCdIntegrationRead,
  CiGateEvaluationRead,
  CodeRepositoryRead,
  CodeRepairChangeRead,
  DashboardSnapshot,
  DataBundleRead,
  DryRunRead,
  EnvProfileRead,
  EnvironmentHealthRead,
  ExecutableSpecBddBatchCompileResult,
  ExecutableSpecDeriveResult,
  ExecutableSpecRead,
  ExecutionBatchDetailRead,
  ExecutionBatchRead,
  ExecutionRunArtifactRead,
  ExecutionRunBatchCreateResult,
  ExecutionRunRead,
  ExecutionRunTraceRead,
  FailureClassificationRead,
  FailureMemoryIndexRead,
  FailureMemoryPatternRead,
  FunctionalCaseGenerationRunRead,
  FunctionalCaseReviewThreadRead,
  FunctionalTestCaseRead,
  GenerationTemplateRead,
  JobQueueRead,
  LlmConfigRead,
  LlmConfigUpdate,
  RepairApplicationRead,
  RepairSuggestionRead,
  RequirementLineageRead,
  RequirementSourceRead,
  RequirementSourceUpdate,
  RequirementSourceUploadFile,
  RiskEvaluationRead,
  RuntimeStatusRead,
  SystemAlertRead,
  SystemMetricsRead,
  TestCaseRead,
  TestSuiteDispatchRequest,
  TestSuitePreflightRead,
  TestSuiteRead,
  WorkerCommandRead
} from "./types";

type LoadState = "idle" | "loading" | "ready" | "error";
type JsonRecord = Record<string, unknown>;
type ToastTone = "success" | "error" | "info";
type ToastMessage = {
  id: number;
  tone: ToastTone;
  text: string;
};
type ToastContextValue = {
  pushToast: (text: string, tone?: ToastTone) => void;
};
type TraceEventRow = {
  line_no: number;
  timestamp: string;
  run_id: string;
  trace_id: string;
  event_type: string;
  step_id?: string | null;
  actor: string;
  message: string;
  payload: JsonRecord;
};
type RequirementSourceEditForm = {
  source_type: string;
  title: string;
  content_text: string;
  file_refs_text: string;
  metadata_json: string;
};

const ToastContext = createContext<ToastContextValue | null>(null);

const DISPLAY_LABELS: Record<string, string> = {
  active: "启用",
  acknowledged: "已确认",
  allow: "允许",
  allowed: "允许",
  api: "接口",
  api_direct: "接口直连",
  api_doc: "接口文档",
  appium: "Appium",
  applied: "已应用",
  archived: "已归档",
  auto_healing: "自动自愈",
  auto_route: "自动路由",
  blocked: "已阻断",
  cancel_requested: "取消中",
  cancelled: "已取消",
  case: "用例",
  cleanup_artifacts: "清理产物",
  compiled: "已编译",
  configured: "已配置",
  critical: "严重",
  database: "数据库",
  denied: "已拒绝",
  disabled: "已禁用",
  draft: "草稿",
  dry_run: "Dry-run",
  enabled: "已启用",
  environment: "环境",
  error: "错误",
  expired: "已过期",
  failed: "失败",
  fixed: "固定时间",
  generated: "已生成",
  generate_functional_cases: "生成功能用例",
  github: "GitHub",
  github_actions: "GitHub Actions",
  gitlab: "GitLab",
  gitlab_ci: "GitLab CI",
  hercules: "Hercules",
  info: "信息",
  integration: "集成",
  idle: "空闲",
  jenkins: "Jenkins",
  local: "本地",
  manual: "手工",
  manual_dispatch: "手动派发",
  merge_main: "合并主干",
  merge_code_repair: "合并代码修复",
  missing: "未配置",
  mobile_native: "移动原生",
  mobile_web: "移动 Web",
  nightly: "夜间",
  no: "否",
  not_required: "不需要",
  open: "未处理",
  open_code_repair_pr: "打开修复 PR",
  optional: "可选",
  other: "其他",
  passed: "通过",
  pending: "待处理",
  performance: "性能",
  preview: "预览",
  playwright_agent: "Playwright Agent",
  prd: "PRD",
  prototype: "原型",
  published: "已发布",
  pull_request: "Pull Request",
  queued: "排队中",
  real: "真实",
  reconcile_stale_executions: "回收过期执行",
  redacted: "已脱敏",
  release_candidate: "候选发布",
  repaired: "已修复",
  repair_suggestion: "修复建议",
  require_approval: "需要审核",
  required: "必需",
  requirement_doc: "需求文档",
  requested: "已请求",
  resolved: "已解决",
  reviewed: "已评审",
  rejected: "已拒绝",
  running: "运行中",
  runnable: "可运行",
  run: "执行",
  run_once: "执行一次",
  security: "安全",
  service: "服务",
  simulated: "模拟",
  skipped: "已跳过",
  sql: "SQL",
  success: "成功",
  system: "系统时间",
  sync_code_repair_status: "同步代码修复状态",
  sync_code_repair_statuses: "批量同步代码修复状态",
  ui: "UI",
  unit: "单元",
  unit_runner: "单元执行器",
  unknown: "未知",
  unsafe_url_hidden: "不安全链接已隐藏",
  user_story: "用户故事",
  warning: "警告",
  web: "Web",
  yes: "是",
  apply_repair_suggestion: "应用修复建议",
  apply_code_repair: "应用代码修复",
  result_governance: "结果治理",
  execution_run_execute: "执行用例运行",
  failed_assertion: "断言失败",
  environment_issue: "环境问题",
  product_defect: "产品缺陷",
  test_issue: "测试问题",
  "All integrations": "全部集成",
  "All outcomes": "全部结果",
  "All statuses": "全部状态",
  "All types": "全部类型",
  "App Ref": "App 引用",
  "App Type": "应用类型",
  "Appium Server": "Appium 服务",
  "Assertion Reviews": "断言复核",
  Assertions: "断言",
  Artifacts: "产物",
  Actor: "操作者",
  Action: "动作",
  Operations: "操作",
  Adapter: "适配器",
  Attempts: "尝试次数",
  Auth: "认证",
  "Auth Secret Ref": "认证密钥引用",
  Auto: "自动",
  "Auto Status": "自愈状态",
  "Auto-Heal": "自动自愈",
  "Auto-Healing Result": "自动自愈结果",
  "Base URL": "基础 URL",
  Base: "基准分支",
  Batch: "批次",
  "Batch ID": "批次 ID",
  "Block on Failure": "失败时阻断",
  Branch: "分支",
  Browser: "浏览器",
  "Bundle ID": "数据包 ID",
  By: "执行人",
  Case: "用例",
  "Case ID": "用例 ID",
  "Case Version": "用例版本",
  Category: "分类",
  Channel: "通道",
  Classification: "分类",
  "CI Gate": "CI 门禁",
  "CI Integration": "CI 集成",
  Command: "命令",
  "Code Change": "代码变更",
  "Code Repair Changes": "代码修复变更",
  "Code Status": "代码状态",
  Count: "数量",
  Confidence: "置信度",
  Context: "上下文",
  Created: "创建时间",
  Updated: "更新时间",
  "Created Runs": "已创建执行",
  Data: "数据",
  "Data Bundles": "数据包",
  Decision: "决策",
  Description: "描述",
  Device: "设备",
  "Device Profile": "设备画像",
  Diff: "差异",
  "Draft Spec": "草稿规格",
  "Dry Run": "Dry-run",
  "Dry Runs": "Dry-run",
  "Dry-run": "Dry-run",
  Env: "环境",
  "Env ID": "环境 ID",
  Error: "错误",
  Errors: "错误",
  Event: "事件",
  "Event ID": "事件 ID",
  Evidence: "证据",
  "Evidence Gaps": "证据缺口",
  "Evidence Manifest": "证据清单",
  Evaluation: "评估",
  Evaluated: "评估时间",
  "Evaluated At": "评估时间",
  "Evaluated By": "评估人",
  Executor: "执行器",
  Fallback: "回退",
  Failures: "失败数",
  "Failure Classifications": "失败分类",
  "Failure Memory": "失败记忆",
  "Feature File": "Feature 文件",
  "Feature Hash": "Feature 哈希",
  "Feature file": "Feature 文件",
  "Feature hash": "Feature 哈希",
  File: "文件",
  Files: "文件",
  Finished: "完成时间",
  Functional: "功能用例",
  Gate: "门禁",
  Hash: "哈希",
  Headless: "无头模式",
  "Human Review": "人工复核",
  Integration: "集成",
  "Integration ID": "集成 ID",
  "Integration Suite": "集成套件",
  Job: "任务",
  Key: "密钥",
  "Known Repos": "已知仓库",
  "Known Suites": "已知套件",
  "Latest Dry Run": "最近 Dry-run",
  "Local Path": "本地路径",
  "Locked At": "锁定时间",
  "Locked By": "锁定者",
  "Max Failure Count": "最大失败数",
  "Max Jobs": "最大任务数",
  "Merge Dispatch": "合并派发",
  Metadata: "元数据",
  "Metadata JSON": "元数据 JSON",
  Metric: "指标",
  Mode: "模式",
  Model: "模型",
  Name: "名称",
  Namespace: "命名空间",
  Network: "网络",
  Next: "下一步",
  "Next Action": "下一步动作",
  Outcome: "结果",
  Owner: "负责人",
  Path: "路径",
  Payment: "支付",
  Pick: "选择",
  Platform: "平台",
  Policy: "策略",
  PR: "PR",
  "PR Number": "PR 编号",
  "PR Provider": "PR Provider",
  Preflight: "执行前校验",
  Priority: "优先级",
  Processed: "已处理",
  Production: "生产环境",
  Provider: "Provider",
  Published: "已发布",
  Reason: "原因",
  "Recent runs": "最近执行",
  "Regression": "回归",
  "Regression Status": "回归状态",
  "Remote URL": "远程 URL",
  Repository: "仓库",
  "Required Artifacts": "必需产物",
  "Required Role": "必需角色",
  "Require High Risk Approval": "高风险需审批",
  Resolution: "分辨率",
  Resource: "资源",
  "Resource ID": "资源 ID",
  "Resource Type": "资源类型",
  Result: "结果",
  Review: "复核",
  Role: "角色",
  Run: "执行",
  "Run At": "执行时间",
  "Run ID": "执行 ID",
  Runnable: "可运行",
  Runs: "执行数",
  "Runs & Artifacts": "执行与产物",
  Sandbox: "沙箱",
  "Sandbox Tenant": "沙箱租户",
  Screenshots: "截图",
  Search: "搜索",
  "Secret Ref": "密钥引用",
  "Selected Executor": "选中执行器",
  "Setup": "准备",
  Severity: "级别",
  Simulation: "模拟",
  Skill: "Skill",
  Skipped: "跳过数",
  Source: "来源",
  "Source ID": "来源 ID",
  Spec: "规格",
  Specs: "规格数",
  "Spec ID": "规格 ID",
  "Spec IDs": "规格 ID",
  "Spec Status": "规格状态",
  "Spec / Case": "规格 / 用例",
  "Spec / Functional": "规格 / 功能用例",
  State: "状态",
  Status: "状态",
  "Status Check": "状态检查",
  "Status Context": "状态上下文",
  Suite: "套件",
  "Suite ID": "套件 ID",
  Suggestion: "建议",
  "Suggestion Risk": "建议风险",
  Tags: "标签",
  Targets: "目标",
  "Target Run": "目标执行",
  "Target URL": "目标 URL",
  Teardown: "清理",
  Title: "标题",
  Trace: "Trace",
  "Trace ID": "Trace ID",
  Trigger: "触发器",
  Type: "类型",
  Validation: "校验",
  Video: "视频",
  Warnings: "告警",
  Worker: "Worker",
  "Worker Command": "Worker 命令",
  "Worker Commands": "Worker 命令",
  Write: "写入",
  Writeback: "回写",
  Req: "需求",
  "API direct": "接口直连",
  "Unit runner": "单元执行器",
  "Dev Headers": "开发请求头",
  "Risk tenant": "风险租户",
  "Alert ID": "告警 ID",
  Pattern: "模式",
  Profile: "画像",
  Latest: "最近",
  Line: "行号",
  Time: "时间",
  Step: "步骤",
  Message: "消息",
  "Review Status": "复核状态",
  "Matched Executor": "匹配执行器",
  "Non-empty Artifacts": "非空产物",
  "Verify Profile": "验证画像",
  "Junit Parsed": "JUnit 已解析",
  "Executable Spec ID": "执行规格 ID",
  "Tool Calls": "工具调用",
  AGENTS: "AGENTS",
  "Raw Trace": "原始 Trace",
  "Open gate report": "打开门禁报告",
  "Open status payload": "打开状态载荷",
  Preview: "预览",
  Progress: "进度",
  Download: "下载",
  Cancel: "取消",
  Retry: "重试",
  "Apply repair suggestion": "应用修复建议",
  "Archive repair suggestion": "归档修复建议",
  "Request approval": "发起审批",
  "Create executable spec draft": "创建执行规格草稿",
  "Validate executable spec draft": "校验执行规格草稿",
  "Create pre-merge regression batch": "创建合并前回归批次",
  "Open pull request command": "打开 PR 命令",
  "Sync code repair status": "同步代码修复状态",
  "Merge code repair command": "合并代码修复命令",
  "Allow Skipped Specs": "允许跳过规格",
  Allowed: "允许状态",
  Blocked: "已阻断",
  "Commit SHA": "Commit SHA",
  "Control plane": "控制平面",
  "Current Step": "当前步骤",
  Delete: "删除",
  "Default Branch": "默认分支",
  "Default Data Bundles": "默认数据包",
  "Default Env": "默认环境",
  "Default Env ID": "默认环境 ID",
  Generated: "生成时间",
  "HTML Report": "HTML 报告",
  "JUnit Artifact": "JUnit 产物",
  "No message": "暂无消息",
  "not required": "不需要",
  Plan: "计划",
  "Provider State": "Provider 状态",
  ready: "就绪",
  "Repair App": "修复应用",
  "Repairable BDD": "可修复 BDD",
  "Repo ID": "仓库 ID",
  "Requested By": "请求人",
  "Resolved Repo": "解析仓库",
  "Resolved Suite": "解析套件",
  Scope: "范围",
  "State File": "状态文件",
  "Task Status": "任务状态",
  "Trace Events": "Trace 事件",
  "Trace File": "Trace 文件",
  "Unique suffix": "唯一后缀",
  "Verify Status": "验证状态",
  "Execution Status": "执行状态",
  "Ack At": "确认时间",
  "Ack By": "确认人",
  Approval: "审批",
  "Approval ID": "审批 ID",
  "Approval Required": "需要审批",
  "Audit Trail": "审计轨迹",
  "CI Context": "CI 上下文",
  "CI Repository": "CI 仓库",
  Cases: "用例数",
  "Command ID": "命令 ID",
  Conditions: "条件",
  "Created By": "创建人",
  Expires: "过期时间",
  "Functional ID": "功能用例 ID",
  "Harness Events": "Harness 事件",
  "Parsed Events": "已解析事件",
  "Repair Applications": "修复应用",
  "Repair Suggestions": "修复建议",
  "Required Roles": "必需角色",
  "Resolved At": "解决时间",
  "Resolved By": "解决人",
  Redacted: "已脱敏",
  "Risk Evaluation": "风险评估",
  "Risk Flags": "风险标记",
  Started: "开始时间",
  "Target Job": "目标任务",
  Tenant: "租户",
  "No approval requests": "暂无审批请求",
  "No approval selected": "未选择审批",
  "No failure memory selected": "未选择失败记忆",
  "消息 / payload": "消息 / 载荷",
  "暂无消息": "暂无消息",
  changed: "已变更",
  "No alert": "暂无告警",
  "No alerts": "暂无告警",
  "No artifacts": "暂无产物",
  "No assertion reviews": "暂无断言复核",
  "No audit event selected": "未选择审计事件",
  "No audit events": "暂无审计事件",
  "No auto-healing result": "暂无自动自愈结果",
  "No batch": "暂无批次",
  "No cases": "暂无用例",
  "No CI integrations": "暂无 CI 集成",
  "No code repair changes": "暂无代码修复变更",
  "No data bundles": "暂无数据包",
  "No dry runs": "暂无 Dry-run",
  "No environments": "暂无环境",
  "No executable specs": "暂无执行规格",
  "No failure classifications": "暂无失败分类",
  "No failure memory": "暂无失败记忆",
  "No failure memory patterns": "暂无失败记忆模式",
  "No functional cases": "暂无功能用例",
  "No gate evaluation selected": "未选择门禁评估",
  "No gate evaluations": "暂无门禁评估",
  "No generation runs": "暂无生成记录",
  "No job record": "暂无任务记录",
  "No matched risk evaluation": "暂无匹配风险评估",
  "No metrics": "暂无指标",
  "No next action": "暂无下一步动作",
  "No preflight result": "暂无执行前校验结果",
  "No repair applications": "暂无修复应用",
  "No repair suggestions": "暂无修复建议",
  "No requirement sources": "暂无需求来源",
  "No repositories": "暂无代码仓库",
  "No run": "暂无执行",
  "No runs": "暂无执行",
  "No runtime status": "暂无运行态",
  "No selection": "未选择",
  "No suite batches": "暂无套件批次",
  "No test suites": "暂无测试套件",
  "No trace event selected": "未选择 Trace 事件",
  "No trace events": "暂无 Trace 事件",
  "No verify profile": "暂无验证画像",
  "No worker command": "暂无 Worker 命令",
  "No worker commands": "暂无 Worker 命令"
};

function displayText(value: string | null | undefined) {
  if (!value) return "";
  return DISPLAY_LABELS[value] ?? value;
}

function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastMessage[]>([]);

  const dismissToast = useCallback((id: number) => {
    setToasts((current) => current.filter((toast) => toast.id !== id));
  }, []);

  const pushToast = useCallback((text: string, tone: ToastTone = "info") => {
    const id = Date.now() + Math.floor(Math.random() * 1000);
    setToasts((current) => [...current.slice(-3), { id, text, tone }]);
    window.setTimeout(() => dismissToast(id), 4200);
  }, [dismissToast]);

  const value = useMemo(() => ({ pushToast }), [pushToast]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      <ToastViewport toasts={toasts} onDismiss={dismissToast} />
    </ToastContext.Provider>
  );
}

function useToast() {
  const context = useContext(ToastContext);
  if (!context) {
    return { pushToast: () => undefined };
  }
  return context;
}

function ToastViewport({ toasts, onDismiss }: { toasts: ToastMessage[]; onDismiss: (id: number) => void }) {
  if (!toasts.length) return null;
  return (
    <div className="toast-viewport" role="status" aria-live="polite">
      {toasts.map((toast) => (
        <div className={`toast toast-${toast.tone}`} key={toast.id}>
          {toast.tone === "error" ? <AlertTriangle size={16} /> : <CheckCircle2 size={16} />}
          <span>{toast.text}</span>
          <button className="icon-only" title="关闭" onClick={() => onDismiss(toast.id)}><X size={15} /></button>
        </div>
      ))}
    </div>
  );
}

function asJsonRecord(value: unknown): JsonRecord {
  return value && typeof value === "object" && !Array.isArray(value) ? (value as JsonRecord) : {};
}

function isMobileExecutionContext(run: Pick<ExecutionRunRead, "executor" | "env_id"> | null | undefined) {
  if (!run) return false;
  const executor = String(run.executor ?? "").toLowerCase();
  const envId = String(run.env_id ?? "").toLowerCase();
  return executor === "appium" || envId.includes("mobile") || envId.includes("appium");
}

function autoHealingRepositoryId(changes: CodeRepairChangeRead[]) {
  return changes.find((change) => change.repo_id)?.repo_id ?? "";
}

function autoHealingPayload(run: ExecutionRunRead, repoId: string) {
  return {
    selected_run_id: run.run_id,
    repo_id: repoId,
    confidence_threshold: 0.7,
    dry_run_mode: "lint_only",
    auto_open_pr: true,
    draft_pr: true
  };
}

function expectedResultDisplay(
  expectedResults: string[],
  assertions: Array<{ expected?: Record<string, unknown> }> = []
) {
  const concreteResults = expectedResults.filter((item) => {
    const value = item.trim();
    return value && value !== "业务结果符合需求说明";
  });
  if (concreteResults.length) return concreteResults.join(" / ");

  const assertionExpected = assertions
    .map((assertion) => assertion.expected)
    .filter((expected): expected is Record<string, unknown> => Boolean(expected && Object.keys(expected).length));
  if (!assertionExpected.length) return "-";

  return assertionExpected
    .map((expected) => JSON.stringify(expected))
    .join(" / ");
}

async function getLatestAutoHealingCommandOrNull(runId: string) {
  try {
    return await api.getLatestAutoHealingCommand(runId);
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) {
      return null;
    }
    throw err;
  }
}

const navSections = [
  {
    label: "配置",
    items: [
      { to: "/", label: "总览", icon: Activity },
      { to: "/project-time", label: "项目时间", icon: Clock3 },
      { to: "/llm-config", label: "LLM 配置", icon: KeyRound },
      { to: "/access-control", label: "用户角色", icon: ShieldCheck },
      { to: "/generation-templates", label: "生成模板", icon: FileText }
    ]
  },
  {
    label: "需求到规格",
    items: [
      { to: "/requirements", label: "需求", icon: FileText },
      { to: "/requirement-lineage", label: "链路图", icon: GitMerge },
      { to: "/functional-cases", label: "功能用例", icon: ClipboardList },
      { to: "/executable-specs", label: "执行规格", icon: FileCode2 }
    ]
  },
  {
    label: "执行准备",
    items: [
      { to: "/envs", label: "环境", icon: ServerCog },
      { to: "/environment-health", label: "健康检查", icon: MonitorCog },
      { to: "/data", label: "数据", icon: Database },
      { to: "/test-suites", label: "测试套件", icon: Boxes }
    ]
  },
  {
    label: "执行与证据",
    items: [
      { to: "/execution-batches", label: "执行批次", icon: Layers3 },
      { to: "/runs", label: "执行", icon: Play },
      { to: "/trace-events", label: "Trace", icon: Search },
      { to: "/jobs", label: "任务", icon: Wrench },
      { to: "/approvals", label: "审核", icon: CheckCircle2 },
      { to: "/repair", label: "修复", icon: Wrench },
      { to: "/observability", label: "观测", icon: MonitorCog },
      { to: "/audit-events", label: "审计", icon: Archive }
    ]
  },
  {
    label: "集成管理",
    items: [
      { to: "/code-repositories", label: "代码仓库", icon: GitMerge },
      { to: "/ci", label: "CI 集成", icon: GitPullRequest },
      { to: "/ci-gates", label: "CI 门禁", icon: ShieldCheck }
    ]
  },
  {
    label: "历史入口",
    items: [{ to: "/cases", label: "执行用例", icon: ClipboardList }]
  }
];

const PAGE_SIZE = 20;

export default function App() {
  return (
    <ToastProvider>
      <div className="app-shell">
      <aside className="sidebar">
        <Link className="brand" to="/">
          <ShieldCheck size={22} />
          <span>AI 测试平台</span>
        </Link>
        <nav className="nav-list">
          {navSections.map((section) => (
            <section className="nav-section" key={section.label}>
              <div className="nav-section-title">{section.label}</div>
              <div className="nav-section-items">
                {section.items.map((item) => (
                  <NavLink className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`} key={item.to} to={item.to}>
                    <item.icon size={18} />
                    <span>{item.label}</span>
                  </NavLink>
                ))}
              </div>
            </section>
          ))}
        </nav>
      </aside>
      <main className="workspace">
        <Routes>
          <Route path="/" element={<DashboardPage />} />
          <Route path="/requirements" element={<RequirementSourcesPage />} />
          <Route path="/functional-cases" element={<FunctionalCasesPage />} />
          <Route path="/executable-specs" element={<ExecutableSpecsPage />} />
          <Route path="/test-suites" element={<TestSuitesPage />} />
          <Route path="/cases" element={<CasesPage />} />
          <Route path="/envs" element={<EnvProfilesPage />} />
          <Route path="/data" element={<DataBundlesPage />} />
          <Route path="/project-time" element={<ProjectTimePage />} />
          <Route path="/llm-config" element={<LlmConfigPage />} />
          <Route path="/access-control" element={<AccessControlPage />} />
          <Route path="/generation-templates" element={<GenerationTemplatesPage />} />
          <Route path="/requirement-lineage" element={<RequirementLineagePage />} />
          <Route path="/environment-health" element={<EnvironmentHealthPage />} />
          <Route path="/code-repositories" element={<CodeRepositoriesPage />} />
          <Route path="/ci" element={<CiIntegrationsPage />} />
          <Route path="/ci-gates" element={<CiGateEvaluationsPage />} />
          <Route path="/execution-batches" element={<ExecutionBatchesPage />} />
          <Route path="/trace-events" element={<TraceEventsPage />} />
          <Route path="/jobs" element={<JobsPage />} />
          <Route path="/approvals" element={<ApprovalsPage />} />
          <Route path="/audit-events" element={<AuditEventsPage />} />
          <Route path="/observability" element={<ObservabilityPage />} />
          <Route path="/repair" element={<CodeRepairPage />} />
          <Route path="/runs" element={<RunsPage />} />
        </Routes>
      </main>
      </div>
    </ToastProvider>
  );
}

function DashboardPage() {
  const [snapshot, setSnapshot] = useState<DashboardSnapshot>({
    runtime: null,
    requirementSources: [],
    functionalCases: [],
    executableSpecs: [],
    cases: [],
    envs: [],
    bundles: [],
    runs: [],
    audits: []
  });
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setState("loading");
    setError("");
    try {
      const [runtime, requirementSources, functionalCases, executableSpecs, cases, envs, bundles, runs, audits] = await Promise.all([
        api.runtime(),
        api.listRequirementSources({ limit: 20 }),
        api.listFunctionalCases({ limit: 20 }),
        api.listExecutableSpecs({ limit: 20 }),
        api.listTestCases({ limit: 20 }),
        api.listEnvProfiles(),
        api.listDataBundles(),
        api.listExecutionRuns({ limit: 20 }),
        api.listAuditEvents({ limit: 20 })
      ]);
      setSnapshot({ runtime, requirementSources, functionalCases, executableSpecs, cases, envs, bundles, runs, audits });
      setState("ready");
    } catch (err) {
      setError(errorMessage(err));
      setState("error");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const passed = snapshot.runs.filter((run) => run.status === "passed").length;
  const failed = snapshot.runs.filter((run) => run.status === "failed" || run.status === "error").length;

  return (
    <Page>
      <PageHeader
        title="控制台"
        subtitle="控制平面"
        actions={
          <>
            <IconButton icon={<RefreshCw size={16} />} label="刷新" onClick={load} />
          </>
        }
      />
      <LoadBanner state={state} error={error} />
      <section className="metric-grid">
        <Metric icon={<FileText size={18} />} label="需求" value={snapshot.requirementSources.length} />
        <Metric icon={<ClipboardList size={18} />} label="功能用例" value={snapshot.functionalCases.length} />
        <Metric icon={<FileCode2 size={18} />} label="执行规格" value={snapshot.executableSpecs.length} />
        <Metric icon={<ClipboardList size={18} />} label="执行用例" value={snapshot.cases.length} />
        <Metric icon={<ServerCog size={18} />} label="环境" value={snapshot.envs.length} />
        <Metric icon={<Database size={18} />} label="数据包" value={snapshot.bundles.length} />
        <Metric icon={<CheckCircle2 size={18} />} label="通过" value={passed} tone="success" />
        <Metric icon={<AlertTriangle size={18} />} label="失败/错误" value={failed} tone="danger" />
      </section>
      <section className="split-grid">
        <RuntimeStatusPanel runtime={snapshot.runtime ?? null} />
        <Panel title="最近执行" icon={<Play size={17} />}>
          <RunTable rows={snapshot.runs.slice(0, 8)} compact />
        </Panel>
      </section>
      <section className="split-grid">
        <Panel title="审计" icon={<Archive size={17} />}>
          <AuditList rows={snapshot.audits.slice(0, 8)} />
        </Panel>
        <Panel title="真实执行入口" icon={<MonitorCog size={17} />}>
          <RuntimeChecklist runtime={snapshot.runtime ?? null} />
        </Panel>
      </section>
    </Page>
  );
}

function RuntimeStatusPanel({ runtime }: { runtime: RuntimeStatusRead | null }) {
  const apiDirect = runtime?.execution_adapters?.api_direct;
  const unitRunner = runtime?.execution_adapters?.unit_runner;
  const playwrightAgent = runtime?.execution_adapters?.playwright_agent;
  const security = runtime?.security;
  const ocr = runtime?.ocr;

  return (
    <Panel title="运行态" icon={<ServerCog size={17} />}>
      {runtime ? (
        <div className="runtime-panel">
          <div className={`runtime-card ${security?.status === "warning" ? "security-warning" : ""}`}>
            <div className="runtime-card-head">
              <span>安全</span>
              <Badge value={security?.status ?? "unknown"} />
            </div>
            <KeyValue label="Mode" value={<Badge value={security?.mode ?? "unknown"} />} />
            <KeyValue label="Auth" value={security?.auth_required ? <Badge value="enabled" /> : <Badge value="disabled" />} />
            <KeyValue label="Dev Headers" value={security?.dev_headers_enabled ? <Badge value="enabled" /> : <Badge value="disabled" />} />
            <KeyValue label="Warnings" value={security?.warnings.length ? security.warnings.join(" / ") : "-"} />
          </div>
          <div className="runtime-card">
            <div className="runtime-card-head">
              <span>测试用例生成</span>
              <Badge value={runtime.testcase_generation.generation_mode} />
            </div>
            <KeyValue label="模型" value={runtime.testcase_generation.model ?? "-"} />
            <KeyValue label="Base URL" value={runtime.testcase_generation.base_url ?? "-"} />
            <KeyValue label="Key" value={runtime.testcase_generation.api_key_configured ? <Badge value="configured" /> : <Badge value="missing" />} />
            <KeyValue label="Agent" value={runtime.testcase_generation.agent_path ?? "-"} />
            <KeyValue label="Skill" value={runtime.testcase_generation.skill_path ?? "-"} />
          </div>
          <div className={`runtime-card ${ocr?.status === "warning" ? "security-warning" : ""}`}>
            <div className="runtime-card-head">
              <span>OCR 图片识别</span>
              <Badge value={ocr?.status ?? "unknown"} />
            </div>
            <KeyValue label="Engine" value={ocr?.engine ?? "tesseract"} />
            <KeyValue label="Enabled" value={ocr?.enabled ? <Badge value="enabled" /> : <Badge value="missing" />} />
            <KeyValue label="Language" value={ocr?.language ?? "-"} />
            <KeyValue label="Binary" value={ocr?.binary_path ?? "-"} />
            <KeyValue label="Warnings" value={ocr?.warnings.length ? ocr.warnings.join(" / ") : "-"} />
          </div>
          <div className="runtime-card">
            <div className="runtime-card-head">
              <span>项目时间</span>
              <Badge value={runtime.project_time?.mode ?? "unknown"} />
            </div>
            <KeyValue label="生效时间" value={formatFullDateTime(runtime.project_time?.effective_now)} />
            <KeyValue label="固定时间" value={runtime.project_time?.fixed_now ? <span className="mono">{runtime.project_time.fixed_now}</span> : "-"} />
            <KeyValue label="配置" value={<Link to="/project-time">项目时间配置</Link>} />
          </div>
          <div className="runtime-card">
            <div className="runtime-card-head">
              <span>Hercules</span>
              <Badge value={runtime.hercules.adapter_mode} />
            </div>
            <KeyValue label="Adapter" value={runtime.hercules.adapter_name} />
            <KeyValue label="模型" value={runtime.hercules.llm_model ?? "-"} />
            <KeyValue label="Base URL" value={runtime.hercules.llm_base_url ?? "-"} />
            <KeyValue label="Key" value={runtime.hercules.llm_api_key_configured ? <Badge value="configured" /> : <Badge value="missing" />} />
          </div>
          <div className="runtime-card">
            <div className="runtime-card-head">
              <span>Playwright Agent</span>
              <Badge value={playwrightAgent?.adapter_mode ?? runtime.playwright_agent?.adapter_mode ?? "stub"} />
            </div>
            <KeyValue label="Adapter" value={playwrightAgent?.adapter_name ?? runtime.playwright_agent?.adapter_name ?? "-"} />
            <KeyValue label="Command" value={runtime.playwright_agent?.command_configured ? <Badge value="configured" /> : <Badge value="missing" />} />
            <KeyValue label="MCP" value={runtime.playwright_agent?.mcp_config_enabled ? [runtime.playwright_agent.mcp_command ?? "npx", runtime.playwright_agent.mcp_args ?? ""].join(" ") : "-"} />
          </div>
          <div className="runtime-card">
            <div className="runtime-card-head">
              <span>非移动执行器</span>
              <Badge value={apiDirect?.real_mode || unitRunner?.real_mode ? "real" : "missing"} />
            </div>
            <KeyValue label="API direct" value={runtimeAdapterSummary(apiDirect)} />
            <KeyValue label="Unit runner" value={runtimeAdapterSummary(unitRunner)} />
            <KeyValue label="Fallback" value={apiDirect?.fallback_adapter_name || unitRunner?.fallback_adapter_name || "-"} />
          </div>
        </div>
      ) : (
        <EmptyState icon={<ServerCog size={20} />} text="No runtime status" />
      )}
    </Panel>
  );
}

function runtimeAdapterSummary(adapter?: NonNullable<RuntimeStatusRead["execution_adapters"]>[string]) {
  if (!adapter) return "-";
  const realMode = adapter.real_mode ? "real" : "stub";
  return `${adapter.adapter_name} / ${adapter.adapter_mode} / ${realMode}`;
}

function rowsStillContain<T extends Record<string, unknown>>(rows: T[], current: T | null, key: keyof T): T | null {
  if (!current) return null;
  return rows.find((item) => item[key] === current[key]) ?? null;
}

function RuntimeChecklist({ runtime }: { runtime: RuntimeStatusRead | null }) {
  const apiDirect = runtime?.execution_adapters?.api_direct;
  const unitRunner = runtime?.execution_adapters?.unit_runner;
  const playwrightAgent = runtime?.execution_adapters?.playwright_agent;
  const security = runtime?.security;
  const ocr = runtime?.ocr;
  const rows = runtime ? [
    {
      label: "运行态认证已启用",
      ok: Boolean(security?.auth_required && security.status === "ok"),
      detail: security?.warnings.length ? security.warnings.join(" / ") : `${security?.mode ?? "unknown"}; dev_headers=${String(security?.dev_headers_enabled ?? false)}`
    },
    {
      label: "需求生成已启用 LLM",
      ok: runtime.testcase_generation.generation_mode !== "deterministic_stub" && runtime.testcase_generation.api_key_configured,
      detail: runtime.testcase_generation.generation_mode
    },
    {
      label: "图片 OCR 可用",
      ok: Boolean(ocr?.enabled && ocr.status === "ok"),
      detail: ocr?.warnings.length ? ocr.warnings.join(" / ") : `${ocr?.engine ?? "tesseract"}; lang=${ocr?.language ?? "-"}`
    },
    {
      label: "Playwright Agent CLI adapter",
      ok: playwrightAgent?.adapter_name === "playwright_agent_cli" && playwrightAgent?.adapter_mode === "cli",
      detail: runtimeAdapterSummary(playwrightAgent)
    },
    {
      label: "Playwright MCP config",
      ok: Boolean(runtime.playwright_agent?.mcp_config_enabled),
      detail: runtime.playwright_agent?.mcp_args ?? "-"
    },
    {
      label: "Hercules CLI adapter",
      ok: runtime.hercules.adapter_name === "hercules_cli" && runtime.hercules.adapter_mode === "cli",
      detail: runtime.hercules.adapter_name
    },
    {
      label: "Hercules LLM key",
      ok: runtime.hercules.llm_api_key_configured,
      detail: runtime.hercules.llm_model ?? "-"
    },
    {
      label: "Hercules cwd",
      ok: Boolean(runtime.hercules.cli_cwd),
      detail: runtime.hercules.cli_cwd ?? "-"
    },
    {
      label: "API direct HTTP adapter",
      ok: apiDirect?.adapter_name === "api_direct_http" && apiDirect?.adapter_mode === "http",
      detail: runtimeAdapterSummary(apiDirect)
    },
    {
      label: "Unit runner subprocess adapter",
      ok: unitRunner?.adapter_name === "unit_runner_subprocess" && unitRunner?.adapter_mode === "subprocess",
      detail: runtimeAdapterSummary(unitRunner)
    }
  ] : [];

  return (
    <div className="runtime-checklist">
      {rows.map((row) => (
        <div className={`runtime-check ${row.ok ? "ok" : "warn"}`} key={row.label}>
          {row.ok ? <CheckCircle2 size={16} /> : <AlertTriangle size={16} />}
          <div>
            <strong>{row.label}</strong>
            <span>{row.detail}</span>
          </div>
        </div>
      ))}
      {!rows.length && <EmptyState icon={<MonitorCog size={20} />} text="No runtime status" />}
    </div>
  );
}

function RequirementSourcesPage() {
  const { pushToast } = useToast();
  const [rows, setRows] = useState<RequirementSourceRead[]>([]);
  const [selected, setSelected] = useState<RequirementSourceRead | null>(null);
  const [runtime, setRuntime] = useState<RuntimeStatusRead | null>(null);
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState("");
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [createOpen, setCreateOpen] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [sourceJson, setSourceJson] = useState(defaultRequirementSourceJson());
  const [uploadForm, setUploadForm] = useState(defaultRequirementSourceUploadForm());
  const [uploadFiles, setUploadFiles] = useState<RequirementSourceUploadFile[]>([]);
  const [editingSource, setEditingSource] = useState<RequirementSourceRead | null>(null);
  const [editForm, setEditForm] = useState<RequirementSourceEditForm>(defaultRequirementSourceEditForm);
  const [generationCommand, setGenerationCommand] = useState<WorkerCommandRead | null>(null);
  const [generatingSourceId, setGeneratingSourceId] = useState<string | null>(null);
  const [generationRuns, setGenerationRuns] = useState<FunctionalCaseGenerationRunRead[]>([]);
  const [pendingDeleteSource, setPendingDeleteSource] = useState<RequirementSourceRead | null>(null);
  const [busyAction, setBusyAction] = useState("");

  const load = useCallback(async () => {
    setState("loading");
    setError("");
    try {
      const [data, runtimeStatus] = await Promise.all([
        api.listRequirementSources({ limit: PAGE_SIZE + 1, offset: (page - 1) * PAGE_SIZE }),
        api.runtime()
      ]);
      const pageData = paginateRows(data);
      setRows(pageData.rows);
      setRuntime(runtimeStatus);
      setHasNext(pageData.hasNext);
      setSelected((current) => rowsStillContain(pageData.rows, current, "source_id"));
      setState("ready");
    } catch (err) {
      setError(errorMessage(err));
      setState("error");
    }
  }, [page]);

  useEffect(() => {
    void load();
  }, [load]);

  const loadGenerationRuns = useCallback(async (sourceId: string) => {
    try {
      const data = await api.listFunctionalCaseGenerationRuns(sourceId, { limit: 5 });
      setGenerationRuns(data);
    } catch (err) {
      setGenerationRuns([]);
      setError(errorMessage(err));
    }
  }, []);

  useEffect(() => {
    if (!selected?.source_id) {
      setGenerationRuns([]);
      return;
    }
    void loadGenerationRuns(selected.source_id);
  }, [loadGenerationRuns, selected?.source_id]);

  const selectedGenerationCommand = useMemo(() => {
    if (!selected || !generationCommand) return null;
    return generationCommand.payload.source_id === selected.source_id ? generationCommand : null;
  }, [generationCommand, selected]);
  const testcaseGenerationReady = Boolean(
    runtime &&
    runtime.testcase_generation.api_key_configured &&
    runtime.testcase_generation.generation_mode !== "deterministic_stub"
  );

  async function createSource(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      await api.createRequirementSource(parseJsonObjectField(sourceJson, "需求来源"));
      setCreateOpen(false);
      await load();
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function uploadSource(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      const metadata = parseJsonObjectField(uploadForm.metadata_json, "metadata");
      const source = await api.uploadRequirementSource({
        source_type: uploadForm.source_type,
        title: uploadForm.title || null,
        files: uploadFiles,
        metadata
      });
      setSelected(source);
      const shouldGenerateAfterUpload = uploadForm.generate_after_upload;
      const maxCases = normalizePositiveInt(uploadForm.max_cases, 20);
      setUploadOpen(false);
      setUploadForm(defaultRequirementSourceUploadForm());
      setUploadFiles([]);
      await load();
      if (shouldGenerateAfterUpload) {
        const command = await api.generateFunctionalCases(source.source_id, {
          max_cases: maxCases,
          language: "zh-CN",
          regenerate_existing: false
        });
        setGenerationCommand(command);
      }
      await loadGenerationRuns(source.source_id);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function generateCasesForSource(sourceId: string) {
    setError("");
    setGeneratingSourceId(sourceId);
    try {
      const command = await api.generateFunctionalCases(sourceId, {
        max_cases: 20,
        language: "zh-CN",
        regenerate_existing: false
      });
      setGenerationCommand(command);
      await load();
      await loadGenerationRuns(sourceId);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setGeneratingSourceId(null);
    }
  }

  function openEditSource(source: RequirementSourceRead) {
    setEditingSource(source);
    setEditForm(requirementSourceEditForm(source));
  }

  async function saveRequirementSourceEdit(event: FormEvent) {
    event.preventDefault();
    if (!editingSource) return;
    const sourceId = editingSource.source_id;
    setError("");
    setBusyAction(`edit-source:${sourceId}`);
    try {
      const updated = await api.updateRequirementSource(sourceId, requirementSourceUpdatePayload(editForm));
      setRows((current) => current.map((item) => item.source_id === sourceId ? updated : item));
      setSelected((current) => current?.source_id === sourceId ? updated : current);
      setEditingSource(null);
      pushToast("需求来源已更新", "success");
      await load();
    } catch (err) {
      const message = errorMessage(err);
      setError(message);
      pushToast(message, "error");
    } finally {
      setBusyAction("");
    }
  }

  async function removeRequirementSource(sourceId: string) {
    setError("");
    setBusyAction(`delete-source:${sourceId}`);
    try {
      await api.deleteRequirementSource(sourceId);
      setPendingDeleteSource(null);
      if (selected?.source_id === sourceId) {
        setSelected(null);
        setGenerationRuns([]);
      }
      if (page === 1) {
        await load();
      } else {
        setPage(1);
      }
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyAction("");
    }
  }

  async function onUploadFilesChange(event: ChangeEvent<HTMLInputElement>) {
    const fileList = Array.from(event.currentTarget.files ?? []);
    const items = await Promise.all(fileList.map(async (file) => ({
      filename: file.name,
      content_base64: await readFileAsBase64(file),
      mime_type: file.type || null
    })));
    setUploadFiles(items);
  }

  return (
    <Page>
      <PageHeader
        title="需求来源"
        subtitle={`${rows.length} sources · 第 ${page} 页`}
        actions={
          <>
            {selected && <IconButton icon={<ChevronLeft size={16} />} label="返回列表" onClick={() => setSelected(null)} />}
            {selected && <IconButton icon={<MonitorCog size={16} />} label="修改" onClick={() => openEditSource(selected)} />}
            <IconButton icon={<RefreshCw size={16} />} label="刷新" onClick={() => void load()} />
            <IconButton icon={<Plus size={16} />} label="新建" onClick={() => setCreateOpen(true)} primary />
            <IconButton
              icon={<Upload size={16} />}
              label="上传"
              onClick={() => {
                setUploadForm(defaultRequirementSourceUploadForm());
                setUploadFiles([]);
                setUploadOpen(true);
              }}
            />
          </>
        }
      />
      <LoadBanner state={state} error={error} />
      {runtime && !testcaseGenerationReady && (
        <div className="load-banner warning">
          <AlertTriangle size={16} />
          <span>
            当前测试用例生成仍是本地 stub 模式，覆盖率会受限。{" "}
            <Link to="/llm-config">去配置 LLM</Link>
          </span>
        </div>
      )}
      {!selected ? (
        <Panel title="需求说明" icon={<FileText size={17} />}>
          <table className="data-table requirement-list-table">
            <thead>
              <tr>
                <th>{displayText("Source ID")}</th>
                <th>{displayText("Type")}</th>
                <th>{displayText("Title")}</th>
                <th>{displayText("Created")}</th>
                <th>{displayText("Operations")}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((source) => (
                <tr key={source.source_id} onClick={() => setSelected(source)}>
                  <td className="mono">{source.source_id}</td>
                  <td>{source.source_type}</td>
                  <td>{source.title}</td>
                  <td>{formatDate(source.created_at)}</td>
                  <td className="row-actions">
                    <button
                      className="icon-only"
                      title="编辑"
                      onClick={(event) => {
                        event.stopPropagation();
                        openEditSource(source);
                      }}
                    >
                      <MonitorCog size={15} />
                    </button>
                    <button
                      className="icon-only danger"
                      title="删除"
                      onClick={(event) => {
                        event.stopPropagation();
                        setPendingDeleteSource(source);
                      }}
                      disabled={busyAction === `delete-source:${source.source_id}`}
                    >
                      {busyAction === `delete-source:${source.source_id}` ? <Loader2 className="spin" size={15} /> : <Trash2 size={15} />}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <PaginationBar page={page} hasNext={hasNext} onPrev={() => setPage((current) => Math.max(1, current - 1))} onNext={() => setPage((current) => current + 1)} />
          {!rows.length && <EmptyState icon={<FileText size={20} />} text="No requirement sources" />}
                </Panel>
      ) : (
        <DetailPanel title="详情" icon={<Eye size={17} />}>
            <>
              {(() => {
                const normalization = asJsonRecord(selected.metadata.document_normalization);
                const normalizationSummary = asJsonRecord(normalization.markdown_summary);
                const normalizationWarnings = stringList(normalization.warnings);
                return (
                  <>
              <KeyValue label="Source ID" value={selected.source_id} />
              <KeyValue label="类型" value={selected.source_type} />
              <KeyValue label="标题" value={selected.title} />
              <KeyValue label="文件" value={selected.file_refs.length} />
              {Object.keys(normalization).length > 0 && (
                <div className={`runtime-check ${normalization.status === "ready" ? "ok" : "warn"}`}>
                  {normalization.status === "ready" ? <CheckCircle2 size={16} /> : <AlertTriangle size={16} />}
                  <div>
                    <strong>文档解析：{normalization.status === "ready" ? "已规范化" : "需补充确认"}</strong>
                    <span>
                      Markdown 块 {stringValue(normalizationSummary.block_count) || "0"} ·
                      图片 {normalizationSummary.has_images ? "有" : "无"} ·
                      指标线索 {normalizationSummary.has_metric_hints ? "有" : "无"}
                    </span>
                  </div>
                </div>
              )}
              {normalizationWarnings.length > 0 && (
                <div className="load-banner warning">
                  <AlertTriangle size={16} />
                  <span>{normalizationWarnings.join(" / ")}</span>
                </div>
              )}
              <div className="stack">
                <IconButton
                  icon={generatingSourceId === selected.source_id ? <Loader2 className="spin" size={16} /> : <FlaskConical size={16} />}
                  label={generatingSourceId === selected.source_id ? "生成中" : "生成用例"}
                  onClick={() => void generateCasesForSource(selected.source_id)}
                  disabled={generatingSourceId === selected.source_id}
                  primary
                />
                <Link className="button" to={`/requirement-lineage?source_id=${encodeURIComponent(selected.source_id)}`}>
                  <GitMerge size={16} />
                  <span>查看链路图</span>
                </Link>
                {runtime && (
                  <div className={`runtime-check ${testcaseGenerationReady ? "ok" : "warn"}`}>
                    {testcaseGenerationReady ? <CheckCircle2 size={16} /> : <AlertTriangle size={16} />}
                    <div>
                      <strong>{testcaseGenerationReady ? "LLM 生成已启用" : "当前会使用本地 stub 生成"}</strong>
                      <span>{runtime.testcase_generation.generation_mode} · {runtime.testcase_generation.model ?? "-"}</span>
                    </div>
                  </div>
                )}
                <IconButton
                  icon={<RefreshCw size={16} />}
                  label="刷新记录"
                  onClick={() => void loadGenerationRuns(selected.source_id)}
                />
                {selectedGenerationCommand && (
                  <div className="job-card">
                    <div className="job-card-head">
                      <span className="mono">{selectedGenerationCommand.command_id}</span>
                      <Badge value={selectedGenerationCommand.status} />
                    </div>
                    <KeyValue label="命令" value={selectedGenerationCommand.command_type} />
                    <KeyValue label="Trace" value={selectedGenerationCommand.trace_id ?? "-"} />
                  </div>
                )}
                <GenerationRunsView rows={generationRuns} />
                <DocumentEvidencePanel source={selected} />
              </div>
              <details className="disclosure">
                <summary>原始需求来源</summary>
                <JsonView data={selected} compact />
              </details>
                  </>
                );
              })()}
            </>
        </DetailPanel>
      )}
      <Modal open={createOpen} title="新建需求来源" onClose={() => setCreateOpen(false)} wide>
        <form className="modal-form" onSubmit={createSource}>
          <textarea className="json-editor" value={sourceJson} onChange={(event) => setSourceJson(event.currentTarget.value)} />
          <FormActions>
            <IconButton icon={<X size={16} />} label="取消" onClick={() => setCreateOpen(false)} />
            <IconButton icon={<Save size={16} />} label="保存" type="submit" primary />
          </FormActions>
        </form>
      </Modal>
      <Modal open={uploadOpen} title="上传需求资料" onClose={() => setUploadOpen(false)} wide>
        <form className="modal-form" onSubmit={uploadSource}>
          <Select label="来源类型" value={uploadForm.source_type} onChange={(value) => setUploadForm({ ...uploadForm, source_type: value })} options={requirementSourceTypes} />
          <Input label="标题" value={uploadForm.title} onChange={(value) => setUploadForm({ ...uploadForm, title: value })} />
          <Input
            label="Metadata JSON"
            value={uploadForm.metadata_json}
            onChange={(value) => setUploadForm({ ...uploadForm, metadata_json: value })}
          />
          <label className="check-row">
            <input
              checked={uploadForm.generate_after_upload}
              type="checkbox"
              onChange={(event) => setUploadForm({ ...uploadForm, generate_after_upload: event.currentTarget.checked })}
            />
            <span>上传后生成用例</span>
          </label>
          {uploadForm.generate_after_upload && (
            <Input
              label="最大用例数"
              value={uploadForm.max_cases}
              onChange={(value) => setUploadForm({ ...uploadForm, max_cases: value })}
            />
          )}
          <label className="file-picker">
            <span>文件</span>
            <input multiple type="file" onChange={(event) => void onUploadFilesChange(event)} />
          </label>
          {uploadFiles.length > 0 && <pre className="code-block">{uploadFiles.map((file) => file.filename).join("\n")}</pre>}
          <FormActions>
            <IconButton icon={<X size={16} />} label="取消" onClick={() => setUploadOpen(false)} />
            <IconButton icon={<Save size={16} />} label="上传" type="submit" primary />
          </FormActions>
        </form>
      </Modal>
      <RequirementSourceEditModal
        busy={busyAction === `edit-source:${editingSource?.source_id ?? ""}`}
        form={editForm}
        onChange={setEditForm}
        onClose={() => setEditingSource(null)}
        onSubmit={(event) => void saveRequirementSourceEdit(event)}
        source={editingSource}
      />
      <Modal open={Boolean(pendingDeleteSource)} title="删除需求来源" onClose={() => setPendingDeleteSource(null)}>
        {pendingDeleteSource && (
          <div className="modal-form">
            <div className="delete-confirm-body">
              <AlertTriangle size={20} />
              <div>
                <strong>确认删除 {pendingDeleteSource.title}？</strong>
                <span>
                  来源 ID：<span className="mono">{pendingDeleteSource.source_id}</span>。该需求来源及其生成记录、功能用例会从列表中移除。
                </span>
              </div>
            </div>
            <FormActions>
              <IconButton icon={<X size={16} />} label="取消" onClick={() => setPendingDeleteSource(null)} />
              <IconButton
                icon={busyAction === `delete-source:${pendingDeleteSource.source_id}` ? <Loader2 className="spin" size={16} /> : <Trash2 size={16} />}
                label="确认删除"
                onClick={() => void removeRequirementSource(pendingDeleteSource.source_id)}
                disabled={Boolean(busyAction)}
                primary
              />
            </FormActions>
          </div>
        )}
      </Modal>
    </Page>
  );
}

function FunctionalCasesPage() {
  const { pushToast } = useToast();
  const [sources, setSources] = useState<RequirementSourceRead[]>([]);
  const [selectedSource, setSelectedSource] = useState<RequirementSourceRead | null>(null);
  const [rows, setRows] = useState<FunctionalTestCaseRead[]>([]);
  const [selected, setSelected] = useState<FunctionalTestCaseRead | null>(null);
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState("");
  const [sourcePage, setSourcePage] = useState(1);
  const [sourceHasNext, setSourceHasNext] = useState(false);
  const [casePage, setCasePage] = useState(1);
  const [caseHasNext, setCaseHasNext] = useState(false);
  const [createOpen, setCreateOpen] = useState(false);
  const [pendingDeleteSource, setPendingDeleteSource] = useState<RequirementSourceRead | null>(null);
  const [editingSource, setEditingSource] = useState<RequirementSourceRead | null>(null);
  const [editForm, setEditForm] = useState<RequirementSourceEditForm>(defaultRequirementSourceEditForm);
  const [caseJson, setCaseJson] = useState(defaultFunctionalCaseJson());
  const [deriveForm, setDeriveForm] = useState(defaultExecutableSpecDeriveForm());
  const [deriveResult, setDeriveResult] = useState<ExecutableSpecDeriveResult | null>(null);
  const [reviewThread, setReviewThread] = useState<FunctionalCaseReviewThreadRead | null>(null);
  const [commentForm, setCommentForm] = useState({ comment: "", decision: "comment", new_review_status: "", return_reason: "" });
  const [busyAction, setBusyAction] = useState("");

  const loadSources = useCallback(async () => {
    setState("loading");
    setError("");
    try {
      const data = await api.listRequirementSources({ limit: PAGE_SIZE + 1, offset: (sourcePage - 1) * PAGE_SIZE });
      const pageData = paginateRows(data);
      setSources(pageData.rows);
      setSourceHasNext(pageData.hasNext);
      setSelectedSource((current) => {
        if (!current) return null;
        return pageData.rows.find((item) => item.source_id === current.source_id) ?? null;
      });
      setState("ready");
    } catch (err) {
      setError(errorMessage(err));
      setState("error");
    }
  }, [sourcePage]);

  const loadCasesForSource = useCallback(async (sourceId: string) => {
    setState("loading");
    setError("");
    try {
      const data = await api.listFunctionalCases({
        source_id: sourceId,
        limit: PAGE_SIZE + 1,
        offset: (casePage - 1) * PAGE_SIZE
      });
      const pageData = paginateRows(data);
      setRows(pageData.rows);
      setCaseHasNext(pageData.hasNext);
      setSelected((current) => {
        if (!current) return null;
        return pageData.rows.find((item) => item.functional_case_id === current.functional_case_id) ?? null;
      });
      setState("ready");
    } catch (err) {
      setError(errorMessage(err));
      setState("error");
    }
  }, [casePage]);

  useEffect(() => {
    void loadSources();
  }, [loadSources]);

  useEffect(() => {
    setRows([]);
    setSelected(null);
    setDeriveResult(null);
    setCasePage(1);
  }, [selectedSource?.source_id]);

  useEffect(() => {
    if (!selectedSource) {
      setRows([]);
      setCaseHasNext(false);
      return;
    }
    void loadCasesForSource(selectedSource.source_id);
  }, [loadCasesForSource, selectedSource]);

  useEffect(() => {
    if (!selected) {
      setReviewThread(null);
      setCommentForm({ comment: "", decision: "comment", new_review_status: "", return_reason: "" });
      return;
    }
    let cancelled = false;
    api.listFunctionalCaseReviewComments(selected.functional_case_id, selected.version)
      .then((thread) => { if (!cancelled) setReviewThread(thread); })
      .catch((err) => { if (!cancelled) setError(errorMessage(err)); });
    return () => { cancelled = true; };
  }, [selected?.functional_case_id, selected?.version]);

  async function createFunctionalCase(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      await api.createFunctionalCase(parseJsonObjectField(caseJson, "功能用例"));
      setCreateOpen(false);
      setSelected(null);
      if (selectedSource) {
        if (casePage === 1) {
          await loadCasesForSource(selectedSource.source_id);
        } else {
          setCasePage(1);
        }
      } else if (sourcePage === 1) {
        await loadSources();
      } else {
        setSourcePage(1);
      }
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function reviewSelectedFunctionalCase(reviewStatus: "reviewed" | "approved" | "archived") {
    if (!selected) return;
    setError("");
    setBusyAction(`review:${reviewStatus}`);
    try {
      const updated = await api.reviewFunctionalCase(selected.functional_case_id, {
        version: selected.version,
        review_status: reviewStatus
      });
      setSelected(updated);
      if (selectedSource) {
        await loadCasesForSource(selectedSource.source_id);
      }
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyAction("");
    }
  }

  async function submitReviewComment(event: FormEvent) {
    event.preventDefault();
    if (!selected || !commentForm.comment.trim()) return;
    setBusyAction("review-comment");
    setError("");
    try {
      const thread = await api.createFunctionalCaseReviewComment(selected.functional_case_id, {
        comment: commentForm.comment.trim(),
        decision: commentForm.decision,
        new_review_status: commentForm.new_review_status || null,
        return_reason: commentForm.return_reason.trim() || null
      }, selected.version);
      setReviewThread(thread);
      setSelected(thread.functional_case);
      setRows((current) => current.map((item) => item.functional_case_id === thread.functional_case.functional_case_id && item.version === thread.functional_case.version ? thread.functional_case : item));
      setCommentForm({ comment: "", decision: "comment", new_review_status: "", return_reason: "" });
      pushToast("评审意见已保存", "success");
    } catch (err) {
      const message = errorMessage(err);
      setError(message);
      pushToast(message, "error");
    } finally {
      setBusyAction("");
    }
  }

  async function deriveExecutableSpecs(functionalCaseIds: string[]) {
    const channels = selectedDeriveChannels(deriveForm);
    if (!channels.length) {
      setError("至少选择一个执行规格类型");
      return;
    }
    if (!functionalCaseIds.length) {
      setError("没有可派生的功能用例");
      return;
    }
    setError("");
    setBusyAction("derive");
    setDeriveResult(null);
    try {
      const result = await api.deriveExecutableSpecs({
        functional_case_ids: functionalCaseIds,
        channels,
        env_id: deriveForm.env_id || null,
        data_bundle_ids: splitCsv(deriveForm.data_bundle_ids),
        allowed_review_statuses: ["reviewed", "approved"]
      });
      setDeriveResult(result);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyAction("");
    }
  }

  function openEditSource(source: RequirementSourceRead) {
    setEditingSource(source);
    setEditForm(requirementSourceEditForm(source));
  }

  async function saveRequirementSourceEdit(event: FormEvent) {
    event.preventDefault();
    if (!editingSource) return;
    const sourceId = editingSource.source_id;
    setError("");
    setBusyAction(`edit-source:${sourceId}`);
    try {
      const updated = await api.updateRequirementSource(sourceId, requirementSourceUpdatePayload(editForm));
      setSources((current) => current.map((item) => item.source_id === sourceId ? updated : item));
      setSelectedSource((current) => current?.source_id === sourceId ? updated : current);
      setEditingSource(null);
      pushToast("需求文档已更新", "success");
      await loadSources();
    } catch (err) {
      const message = errorMessage(err);
      setError(message);
      pushToast(message, "error");
    } finally {
      setBusyAction("");
    }
  }

  async function removeRequirementSource(sourceId: string) {
    setError("");
    setBusyAction(`delete-source:${sourceId}`);
    try {
      await api.deleteRequirementSource(sourceId);
      setPendingDeleteSource(null);
      if (selectedSource?.source_id === sourceId) {
        setSelectedSource(null);
        setRows([]);
        setSelected(null);
        setDeriveResult(null);
      }
      if (sourcePage === 1) {
        await loadSources();
      } else {
        setSourcePage(1);
      }
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyAction("");
    }
  }

  async function downloadSelectedSourceCases() {
    if (!selectedSource) return;
    setError("");
    setBusyAction(`download-source:${selectedSource.source_id}`);
    try {
      await api.downloadFunctionalCasesExport(selectedSource.source_id);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyAction("");
    }
  }

  const reviewedCaseIds = rows
    .filter((item) => item.review_status === "reviewed" || item.review_status === "approved")
    .map((item) => item.functional_case_id);
  const selectedCaseIndex = selected
    ? rows.findIndex((item) => item.functional_case_id === selected.functional_case_id && item.version === selected.version)
    : -1;
  const previousFunctionalCase = selectedCaseIndex > 0 ? rows[selectedCaseIndex - 1] : null;
  const nextFunctionalCase = selectedCaseIndex >= 0 && selectedCaseIndex < rows.length - 1 ? rows[selectedCaseIndex + 1] : null;
  const subtitle = selected
    ? `${selected.functional_case_id} · ${selected.title}`
    : selectedSource
      ? `${selectedSource.title} · ${rows.length} functional cases · 第 ${casePage} 页`
      : `${sources.length} requirement sources · 第 ${sourcePage} 页`;

  return (
    <Page>
      <PageHeader
        title="功能用例库"
        subtitle={subtitle}
        actions={
          <>
            {selected && <IconButton icon={<ChevronLeft size={16} />} label="返回用例列表" onClick={() => setSelected(null)} />}
            {!selected && selectedSource && <IconButton icon={<ChevronLeft size={16} />} label="返回需求列表" onClick={() => setSelectedSource(null)} />}
            {!selected && selectedSource && <IconButton icon={<MonitorCog size={16} />} label="修改需求" onClick={() => openEditSource(selectedSource)} />}
            {selected && (
              <IconButton
                icon={<ChevronLeft size={16} />}
                label="上一条"
                onClick={() => previousFunctionalCase && setSelected(previousFunctionalCase)}
                disabled={!previousFunctionalCase}
              />
            )}
            {selected && (
              <IconButton
                icon={<ChevronRight size={16} />}
                label="下一条"
                onClick={() => nextFunctionalCase && setSelected(nextFunctionalCase)}
                disabled={!nextFunctionalCase}
              />
            )}
            {!selected && selectedSource && (
              <IconButton
                icon={busyAction === `download-source:${selectedSource.source_id}` ? <Loader2 className="spin" size={16} /> : <Download size={16} />}
                label="下载 Excel"
                onClick={() => void downloadSelectedSourceCases()}
                disabled={Boolean(busyAction)}
              />
            )}
            <IconButton
              icon={<RefreshCw size={16} />}
              label="刷新"
              onClick={() => selectedSource ? void loadCasesForSource(selectedSource.source_id) : void loadSources()}
            />
            <IconButton icon={<Plus size={16} />} label="新建" onClick={() => setCreateOpen(true)} primary />
          </>
        }
      />
      <LoadBanner state={state} error={error} />
      {selected ? (
        <section className="functional-case-detail-view">
          <Panel title="功能用例详情" icon={<Eye size={17} />}>
            <div className="detail-body functional-case-detail-body">
              <div className="spec-summary">
                <div className="spec-summary-head">
                  <div>
                    <strong>{selected.title}</strong>
                    <div className="spec-summary-note">
                      <span className="mono">{selected.functional_case_id}</span> · {selected.requirement_id} · v{selected.version}
                    </div>
                  </div>
                  <div className="spec-summary-badges">
                    <Badge value={selected.review_status} />
                    <Badge value={selected.priority} />
                  </div>
                </div>
              </div>
              <div className="spec-summary-grid">
                <KeyValue label="功能用例 ID" value={selected.functional_case_id} />
                <KeyValue label="需求" value={selected.requirement_id} />
                <KeyValue label="测试点" value={selected.test_point_id} />
                <KeyValue label="风险等级" value={selected.risk_level} />
                <KeyValue label="创建时间" value={formatDate(selected.created_at)} />
                <KeyValue label="更新时间" value={formatDate(selected.updated_at)} />
              </div>
              <KeyValue label="前置条件" value={selected.preconditions.join(" / ") || "-"} />
              <KeyValue label="步骤" value={selected.business_steps.join(" / ")} />
              <KeyValue label="预期结果" value={expectedResultDisplay(selected.expected_results, selected.assertions)} />
              <div className="stack">
                <div className="command-actions">
                  <IconButton
                    icon={busyAction === "review:reviewed" ? <Loader2 className="spin" size={16} /> : <CheckCircle2 size={16} />}
                    label="已审核"
                    onClick={() => void reviewSelectedFunctionalCase("reviewed")}
                    disabled={Boolean(busyAction)}
                  />
                  <IconButton
                    icon={busyAction === "review:approved" ? <Loader2 className="spin" size={16} /> : <ShieldCheck size={16} />}
                    label="批准"
                    onClick={() => void reviewSelectedFunctionalCase("approved")}
                    disabled={Boolean(busyAction)}
                    primary
                  />
                  <IconButton
                    icon={busyAction === "review:archived" ? <Loader2 className="spin" size={16} /> : <Archive size={16} />}
                    label="归档"
                    onClick={() => void reviewSelectedFunctionalCase("archived")}
                    disabled={Boolean(busyAction)}
                  />
                </div>
                <CheckGrid>
                  {deriveChannels.map((channel) => (
                    <label className="check-row" key={channel}>
                      <input
                        checked={deriveForm.channels[channel]}
                        type="checkbox"
                        onChange={(event) => setDeriveForm({
                          ...deriveForm,
                          channels: { ...deriveForm.channels, [channel]: event.currentTarget.checked }
                        })}
                      />
                      <span>{channel}</span>
                    </label>
                  ))}
                </CheckGrid>
                <Input label="Env ID" value={deriveForm.env_id} onChange={(value) => setDeriveForm({ ...deriveForm, env_id: value })} />
                <Input
                  label="Data Bundles"
                  value={deriveForm.data_bundle_ids}
                  onChange={(value) => setDeriveForm({ ...deriveForm, data_bundle_ids: value })}
                />
                <div className="command-actions">
                  <IconButton
                    icon={busyAction === "derive" ? <Loader2 className="spin" size={16} /> : <FileCode2 size={16} />}
                    label="派生当前"
                    onClick={() => void deriveExecutableSpecs([selected.functional_case_id])}
                    disabled={Boolean(busyAction)}
                    primary
                  />
                  <IconButton
                    icon={<Layers3 size={16} />}
                    label="派生已确认"
                    onClick={() => void deriveExecutableSpecs(reviewedCaseIds)}
                    disabled={Boolean(busyAction)}
                  />
                </div>
                {deriveResult && (
                  <details className="disclosure">
                    <summary>派生结果</summary>
                    <JsonView data={deriveResult} compact />
                  </details>
                )}
              </div>
              <details className="disclosure">
                <summary>原始功能用例</summary>
                <JsonView data={selected} compact />
              </details>
            </div>
          </Panel>
          <Panel title="评审意见 / 修改记录" icon={<CheckCircle2 size={17} />}>
            <div className="review-thread">
              <form className="review-comment-form" onSubmit={(event) => void submitReviewComment(event)}>
                <Select value={commentForm.decision} onChange={(value) => setCommentForm({ ...commentForm, decision: value })} options={["comment", "request_changes", "approve"]} placeholder="评审动作" />
                <Select value={commentForm.new_review_status} onChange={(value) => setCommentForm({ ...commentForm, new_review_status: value })} options={["generated", "reviewed", "approved", "archived"]} placeholder="状态调整" />
                <Input value={commentForm.return_reason} onChange={(value) => setCommentForm({ ...commentForm, return_reason: value })} placeholder="退回原因（可选）" />
                <textarea className="json-editor review-comment-editor" value={commentForm.comment} onChange={(event) => setCommentForm({ ...commentForm, comment: event.currentTarget.value })} placeholder="填写评审意见、修改建议或通过说明" />
                <IconButton icon={busyAction === "review-comment" ? <Loader2 className="spin" size={16} /> : <Save size={16} />} label="保存评审意见" type="submit" disabled={busyAction === "review-comment" || !commentForm.comment.trim()} primary />
              </form>
              <div className="review-comment-list">
                {reviewThread?.comments.map((comment) => (
                  <div className="review-comment-card" key={comment.comment_id}>
                    <div className="job-card-head"><strong>{comment.actor}</strong><Badge value={comment.decision} /></div>
                    <p>{comment.comment}</p>
                    {comment.return_reason && <span>退回原因：{comment.return_reason}</span>}
                    <small>{formatFullDateTime(comment.created_at)} · {comment.previous_review_status ?? "-"} → {comment.new_review_status ?? "-"}</small>
                  </div>
                ))}
                {!reviewThread?.comments.length && <EmptyState icon={<CheckCircle2 size={20} />} text="No assertion reviews" />}
              </div>
            </div>
          </Panel>
        </section>
      ) : selectedSource ? (
        <section className="functional-case-list-view">
          <Panel title="文档下的功能用例" icon={<ClipboardList size={17} />}>
            <div className="source-context-bar">
              <div>
                <strong>{selectedSource.title}</strong>
                <span><span className="mono">{selectedSource.source_id}</span> · {selectedSource.source_type} · {formatDate(selectedSource.created_at)}</span>
              </div>
              <Badge value={`${rows.length} cases`} />
            </div>
            <table className="data-table functional-case-table">
              <thead>
                <tr>
                  <th>{displayText("Functional ID")}</th>
                  <th>{displayText("Title")}</th>
                  <th>{displayText("Req")}</th>
                  <th>{displayText("Status")}</th>
                  <th>{displayText("Priority")}</th>
                  <th>{displayText("Updated")}</th>
                  <th>{displayText("Operations")}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((item) => (
                  <tr key={`${item.functional_case_id}-${item.version}`} onClick={() => setSelected(item)}>
                    <td className="mono">{item.functional_case_id}</td>
                    <td>
                      <div className="case-title-cell">
                        <strong>{item.title}</strong>
                        <span>{item.scenario || item.test_point_id}</span>
                      </div>
                    </td>
                    <td className="mono">{item.requirement_id}</td>
                    <td><Badge value={item.review_status} /></td>
                    <td>{item.priority}</td>
                    <td>{formatDate(item.updated_at ?? item.created_at)}</td>
                    <td className="row-actions"><ChevronRight size={16} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
            <PaginationBar page={casePage} hasNext={caseHasNext} onPrev={() => setCasePage((current) => Math.max(1, current - 1))} onNext={() => setCasePage((current) => current + 1)} />
            {!rows.length && <EmptyState icon={<ClipboardList size={20} />} text="No functional cases" />}
          </Panel>
        </section>
      ) : (
        <section className="functional-case-list-view">
          <Panel title="需求文档列表" icon={<FileText size={17} />}>
            <table className="data-table requirement-source-table">
              <thead>
                <tr>
                  <th>{displayText("Source ID")}</th>
                  <th>{displayText("Title")}</th>
                  <th>{displayText("Type")}</th>
                  <th>{displayText("Files")}</th>
                  <th>{displayText("Created")}</th>
                  <th>{displayText("Updated")}</th>
                  <th>{displayText("Operations")}</th>
                </tr>
              </thead>
              <tbody>
                {sources.map((source) => (
                  <tr key={source.source_id} onClick={() => setSelectedSource(source)}>
                    <td className="mono">{source.source_id}</td>
                    <td>
                      <div className="case-title-cell">
                        <strong>{source.title}</strong>
                        <span>{source.content_text || source.file_refs.join(" / ") || "点击查看生成的功能用例"}</span>
                      </div>
                    </td>
                    <td>{displayText(source.source_type)}</td>
                    <td>{source.file_refs.length}</td>
                    <td>{formatDate(source.created_at)}</td>
                    <td>{formatDate(source.updated_at)}</td>
                    <td className="row-actions delete-action-cell">
                      <button
                        className="icon-only"
                        title="编辑"
                        onClick={(event) => {
                          event.stopPropagation();
                          openEditSource(source);
                        }}
                      >
                        <MonitorCog size={15} />
                      </button>
                      <button
                        className="icon-only danger"
                        title="删除"
                        onClick={(event) => {
                          event.stopPropagation();
                          setPendingDeleteSource(source);
                        }}
                        disabled={busyAction === `delete-source:${source.source_id}`}
                      >
                        {busyAction === `delete-source:${source.source_id}` ? <Loader2 className="spin" size={15} /> : <Trash2 size={15} />}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <PaginationBar page={sourcePage} hasNext={sourceHasNext} onPrev={() => setSourcePage((current) => Math.max(1, current - 1))} onNext={() => setSourcePage((current) => current + 1)} />
            {!sources.length && <EmptyState icon={<FileText size={20} />} text="No requirement sources" />}
          </Panel>
        </section>
      )}
      <Modal open={createOpen} title="新建功能用例" onClose={() => setCreateOpen(false)} wide>
        <form className="modal-form" onSubmit={createFunctionalCase}>
          <textarea className="json-editor" value={caseJson} onChange={(event) => setCaseJson(event.currentTarget.value)} />
          <FormActions>
            <IconButton icon={<X size={16} />} label="取消" onClick={() => setCreateOpen(false)} />
            <IconButton icon={<Save size={16} />} label="保存" type="submit" primary />
          </FormActions>
        </form>
      </Modal>
      <RequirementSourceEditModal
        busy={busyAction === `edit-source:${editingSource?.source_id ?? ""}`}
        form={editForm}
        onChange={setEditForm}
        onClose={() => setEditingSource(null)}
        onSubmit={(event) => void saveRequirementSourceEdit(event)}
        source={editingSource}
      />
      <Modal open={Boolean(pendingDeleteSource)} title="删除需求文档" onClose={() => setPendingDeleteSource(null)}>
        {pendingDeleteSource && (
          <div className="modal-form">
            <div className="delete-confirm-body">
              <AlertTriangle size={20} />
              <div>
                <strong>确认删除 {pendingDeleteSource.title}？</strong>
                <span>
                  来源 ID：<span className="mono">{pendingDeleteSource.source_id}</span>。该需求文档及其生成记录、功能用例会从列表中移除。
                </span>
              </div>
            </div>
            <FormActions>
              <IconButton icon={<X size={16} />} label="取消" onClick={() => setPendingDeleteSource(null)} />
              <IconButton
                icon={busyAction === `delete-source:${pendingDeleteSource.source_id}` ? <Loader2 className="spin" size={16} /> : <Trash2 size={16} />}
                label="确认删除"
                onClick={() => void removeRequirementSource(pendingDeleteSource.source_id)}
                disabled={Boolean(busyAction)}
                primary
              />
            </FormActions>
          </div>
        )}
      </Modal>
    </Page>
  );
}

function ExecutableSpecsPage() {
  const [rows, setRows] = useState<ExecutableSpecRead[]>([]);
  const [selected, setSelected] = useState<ExecutableSpecRead | null>(null);
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState("");
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [createOpen, setCreateOpen] = useState(false);
  const [specJson, setSpecJson] = useState(defaultExecutableSpecJson());
  const [pendingDeleteSpec, setPendingDeleteSpec] = useState<ExecutableSpecRead | null>(null);
  const [compileResult, setCompileResult] = useState<BddCompileResult | null>(null);
  const [compileForm, setCompileForm] = useState({ env_id: "", data_bundle_ids: "", commit_sha: "", strict_assertions: true });
  const [batchCompileResult, setBatchCompileResult] = useState<ExecutableSpecBddBatchCompileResult | null>(null);
  const [runResult, setRunResult] = useState<ExecutionRunRead | null>(null);
  const [batchRunResult, setBatchRunResult] = useState<ExecutionRunBatchCreateResult | null>(null);
  const [busyAction, setBusyAction] = useState("");

  useEffect(() => {
    setCompileForm((current) => ({ ...current, commit_sha: "" }));
  }, [selected?.spec_id]);

  const load = useCallback(async () => {
    setState("loading");
    setError("");
    try {
      const data = await api.listExecutableSpecs({ limit: PAGE_SIZE + 1, offset: (page - 1) * PAGE_SIZE });
      const pageData = paginateRows(data);
      setRows(pageData.rows);
      setHasNext(pageData.hasNext);
      setSelected((current) => rowsStillContain(pageData.rows, current, "spec_id"));
      setState("ready");
    } catch (err) {
      setError(errorMessage(err));
      setState("error");
    }
  }, [page]);

  useEffect(() => {
    void load();
  }, [load]);

  async function createSpec(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      await api.createExecutableSpec(parseJsonObjectField(specJson, "执行规格"));
      setCreateOpen(false);
      await load();
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function removeSpec(specId: string) {
    setError("");
    setBusyAction(`delete-spec:${specId}`);
    try {
      await api.deleteExecutableSpec(specId);
      setPendingDeleteSpec(null);
      if (selected?.spec_id === specId) {
        setSelected(null);
        setCompileResult(null);
        setBatchCompileResult(null);
        setRunResult(null);
        setBatchRunResult(null);
      }
      if (page === 1) {
        await load();
      } else {
        setPage(1);
      }
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyAction("");
    }
  }

  async function compileSelectedSpec(event: FormEvent) {
    event.preventDefault();
    if (!selected) return;
    setError("");
    setCompileResult(null);
    try {
      const result = await api.compileExecutableSpec(selected.spec_id, {
        env_id: compileForm.env_id || selected.env_id || null,
        data_bundle_ids: compileForm.data_bundle_ids ? splitCsv(compileForm.data_bundle_ids) : selected.data_bundle_ids,
        language: "en",
        include_traceability_tags: true,
        strict_assertions: compileForm.strict_assertions
      });
      setCompileResult(result);
      await load();
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function compileBddSpecs(specIds: string[]) {
    if (!specIds.length) {
      setError("没有可编译的 BDD 执行规格");
      return;
    }
    setError("");
    setBusyAction("batch-compile");
    setBatchCompileResult(null);
    try {
      const payload: {
        spec_ids: string[];
        env_id?: string | null;
        data_bundle_ids?: string[];
        language: "zh-CN";
        include_traceability_tags: boolean;
        strict_assertions: boolean;
      } = {
        spec_ids: specIds,
        language: "zh-CN",
        include_traceability_tags: true,
        strict_assertions: compileForm.strict_assertions
      };
      if (compileForm.env_id) {
        payload.env_id = compileForm.env_id;
      }
      if (compileForm.data_bundle_ids) {
        payload.data_bundle_ids = splitCsv(compileForm.data_bundle_ids);
      }
      const result = await api.compileExecutableSpecsBatch(payload);
      setBatchCompileResult(result);
      await load();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyAction("");
    }
  }

  async function createRunFromSelectedSpec() {
    if (!selected) return;
    setError("");
    setBusyAction("create-run");
    setRunResult(null);
    setBatchRunResult(null);
    try {
      const payload: { executable_spec_id: string; env_id?: string; data_bundle_ids?: string[] } = {
        executable_spec_id: selected.spec_id
      };
      if (compileForm.env_id) {
        payload.env_id = compileForm.env_id;
      }
      if (compileForm.data_bundle_ids) {
        payload.data_bundle_ids = splitCsv(compileForm.data_bundle_ids);
      }
      const run = await api.createExecutionRun(payload);
      setRunResult(run);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyAction("");
    }
  }

  async function createRunsFromSpecs(specIds: string[], dispatchWorker: boolean) {
    if (!specIds.length) {
      setError("没有可创建执行的 compiled/runnable 执行规格");
      return;
    }
    setError("");
    setBusyAction(dispatchWorker ? "batch-create-dispatch" : "batch-create-runs");
    setRunResult(null);
    setBatchRunResult(null);
    try {
      const payload: {
        spec_ids: string[];
        env_id?: string | null;
        data_bundle_ids?: string[];
        commit_sha?: string | null;
        dispatch_worker: boolean;
        worker_id?: string;
        max_jobs?: number;
      } = {
        spec_ids: specIds,
        dispatch_worker: dispatchWorker
      };
      if (compileForm.env_id) {
        payload.env_id = compileForm.env_id;
      }
      if (compileForm.data_bundle_ids) {
        payload.data_bundle_ids = splitCsv(compileForm.data_bundle_ids);
      }
      if (compileForm.commit_sha.trim()) {
        payload.commit_sha = compileForm.commit_sha.trim();
      }
      if (dispatchWorker) {
        payload.worker_id = "frontend-batch-worker";
        payload.max_jobs = Math.min(specIds.length, 50);
      }
      const result = await api.createExecutionRunsFromSpecs(payload);
      setBatchRunResult(result);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyAction("");
    }
  }

  const bddSpecIds = rows.filter((item) => item.format === "bdd").map((item) => item.spec_id);
  const runnableSpecIds = rows.filter((item) => ["compiled", "runnable"].includes(item.status)).map((item) => item.spec_id);
  const selectedCompiledArtifact = selected ? asJsonRecord(selected.compiled_artifact) : null;
  const selectedFeatureFileName = selectedCompiledArtifact ? recordStringValue(selectedCompiledArtifact, "feature_file_name") : null;
  const selectedFeatureHash = selectedCompiledArtifact ? recordStringValue(selectedCompiledArtifact, "feature_hash") : null;

  return (
    <Page>
      <PageHeader
        title="执行规格"
        subtitle={`${rows.length} specs · 第 ${page} 页`}
        actions={
          <>
            {selected && <IconButton icon={<ChevronLeft size={16} />} label="返回列表" onClick={() => setSelected(null)} />}
            {selected && (
              <IconButton
                icon={busyAction === `delete-spec:${selected.spec_id}` ? <Loader2 className="spin" size={16} /> : <Trash2 size={16} />}
                label="删除"
                onClick={() => setPendingDeleteSpec(selected)}
                disabled={Boolean(busyAction)}
              />
            )}
            <IconButton icon={<RefreshCw size={16} />} label="刷新" onClick={() => void load()} />
            <IconButton icon={<Plus size={16} />} label="新建" onClick={() => setCreateOpen(true)} primary />
          </>
        }
      />
      <LoadBanner state={state} error={error} />
      {!selected ? (
        <Panel title="可执行化规格" icon={<FileCode2 size={17} />}>
          <table className="data-table executable-spec-table">
            <thead>
              <tr>
                <th>{displayText("Spec ID")}</th>
                <th>{displayText("Functional")}</th>
                <th>{displayText("Channel")}</th>
                <th>{displayText("Executor")}</th>
                <th>{displayText("Status")}</th>
                <th>{displayText("Delete")}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((item) => (
                <tr
                  key={item.spec_id}
                  onClick={() => {
                    setSelected(item);
                    setCompileResult(null);
                    setBatchCompileResult(null);
                    setRunResult(null);
                    setBatchRunResult(null);
                    setCompileForm({
                      env_id: item.env_id ?? "",
                      data_bundle_ids: item.data_bundle_ids.join(","),
                      commit_sha: "",
                      strict_assertions: true
                    });
                  }}
                >
                  <td className="mono">{item.spec_id}</td>
                  <td className="mono">{item.functional_case_id}</td>
                  <td>{item.channel}</td>
                  <td>{item.executor}</td>
                  <td><Badge value={item.status} /></td>
                  <td className="row-actions">
                    <button
                      className="icon-only danger"
                      title="删除"
                      onClick={(event) => {
                        event.stopPropagation();
                        setPendingDeleteSpec(item);
                      }}
                      disabled={busyAction === `delete-spec:${item.spec_id}`}
                    >
                      {busyAction === `delete-spec:${item.spec_id}` ? <Loader2 className="spin" size={15} /> : <Trash2 size={15} />}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <PaginationBar page={page} hasNext={hasNext} onPrev={() => setPage((current) => Math.max(1, current - 1))} onNext={() => setPage((current) => current + 1)} />
          {!rows.length && <EmptyState icon={<FileCode2 size={20} />} text="No executable specs" />}
                </Panel>
      ) : (
        <DetailPanel title="详情" icon={<Eye size={17} />}>
            <div className="spec-detail-stack">
              <section className="spec-summary">
                <div className="spec-summary-head">
                  <div>
                    <div className="spec-section-title">规格摘要</div>
                    <div className="spec-summary-note">选中的执行规格和编译产物概览</div>
                  </div>
                  <div className="spec-summary-badges">
                    <Badge value={selected.format} />
                    <Badge value={selected.status} />
                  </div>
                </div>
                <div className="spec-summary-grid">
                  <KeyValue label="Spec ID" value={<span className="mono">{selected.spec_id}</span>} />
                  <KeyValue label="Functional" value={<span className="mono">{selected.functional_case_id} v{selected.functional_case_version}</span>} />
                  <KeyValue label="Channel" value={selected.channel} />
                  <KeyValue label="Executor" value={selected.executor} />
                  <KeyValue label="Env ID" value={<span className="mono">{selected.env_id ?? "-"}</span>} />
                  <KeyValue label="Data Bundles" value={selected.data_bundle_ids.join(", ") || "-"} />
                  <KeyValue label="Feature file" value={<span className="mono">{selectedFeatureFileName ?? "-"}</span>} />
                  <KeyValue label="Feature hash" value={<span className="mono">{selectedFeatureHash ?? "-"}</span>} />
                </div>
              </section>
              <section className="spec-section">
                <div className="spec-section-title">编译参数</div>
                <form className="spec-form-grid" onSubmit={compileSelectedSpec}>
                  <Input label="Env ID" value={compileForm.env_id} onChange={(value) => setCompileForm({ ...compileForm, env_id: value })} />
                  <Input
                    label="Data Bundles"
                    value={compileForm.data_bundle_ids}
                    onChange={(value) => setCompileForm({ ...compileForm, data_bundle_ids: value })}
                  />
                  <Input label="Commit SHA" value={compileForm.commit_sha} onChange={(value) => setCompileForm({ ...compileForm, commit_sha: value })} />
                  <label className="check-row spec-wide-field">
                    <input
                      checked={compileForm.strict_assertions}
                      type="checkbox"
                      onChange={(event) => setCompileForm({ ...compileForm, strict_assertions: event.currentTarget.checked })}
                    />
                    <span>严格断言</span>
                  </label>
                  <div className="spec-form-actions spec-wide-field">
                    <IconButton icon={<FileCode2 size={16} />} label="编译 BDD" type="submit" primary />
                  </div>
                </form>
              </section>
              <section className="spec-section">
                <div className="spec-section-title">执行操作</div>
                <div className="spec-action-grid">
                  <IconButton
                    icon={busyAction === "batch-compile" ? <Loader2 className="spin" size={16} /> : <Layers3 size={16} />}
                    label="批量编译 BDD"
                    onClick={() => void compileBddSpecs(bddSpecIds)}
                    disabled={Boolean(busyAction)}
                  />
                  <IconButton
                    icon={busyAction === "create-run" ? <Loader2 className="spin" size={16} /> : <Play size={16} />}
                    label="创建执行"
                    onClick={() => void createRunFromSelectedSpec()}
                    disabled={Boolean(busyAction)}
                    primary
                  />
                  <IconButton
                    icon={busyAction === "batch-create-runs" ? <Loader2 className="spin" size={16} /> : <Layers3 size={16} />}
                    label="批量创建执行"
                    onClick={() => void createRunsFromSpecs(runnableSpecIds, false)}
                    disabled={Boolean(busyAction)}
                  />
                  <IconButton
                    icon={busyAction === "batch-create-dispatch" ? <Loader2 className="spin" size={16} /> : <Play size={16} />}
                    label="创建并触发"
                    onClick={() => void createRunsFromSpecs(runnableSpecIds, true)}
                    disabled={Boolean(busyAction)}
                    primary
                  />
                </div>
              </section>
              <details className="disclosure">
                <summary>
                  <span>原始规格</span>
                  <span className="disclosure-meta">{selected.spec_id}</span>
                </summary>
                <JsonView data={selected} compact />
              </details>
              <div className="spec-result-stack">
                {compileResult && (
                  <details className="disclosure" open={compileResult.blockers.length > 0 || compileResult.status === "failed" || compileResult.status === "error"}>
                    <summary>
                      <span>编译结果</span>
                      <span className="disclosure-meta">
                        {joinSummaryParts([
                          compileResult.status,
                          compileResult.feature_file_name,
                          `warnings ${compileResult.warnings.length}`,
                          `blockers ${compileResult.blockers.length}`
                        ])}
                      </span>
                    </summary>
                    <JsonView data={compileResult} compact />
                  </details>
                )}
                {batchCompileResult && (
                  <details className="disclosure" open={batchCompileResult.skipped_count > 0}>
                    <summary>
                      <span>批量编译结果</span>
                      <span className="disclosure-meta">
                        {joinSummaryParts([
                          `${batchCompileResult.compiled_count}/${batchCompileResult.requested_spec_ids.length} compiled`,
                          `skipped ${batchCompileResult.skipped_count}`
                        ])}
                      </span>
                    </summary>
                    <JsonView data={batchCompileResult} compact />
                  </details>
                )}
                {runResult && (
                  <details className="disclosure" open={["failed", "error", "blocked"].includes(runResult.status)}>
                    <summary>
                      <span>执行结果</span>
                      <span className="disclosure-meta">
                        {joinSummaryParts([
                          runResult.status,
                          runResult.executable_spec_id ?? runResult.case_id,
                          runResult.env_id
                        ])}
                      </span>
                    </summary>
                    <JsonView data={runResult} compact />
                  </details>
                )}
                {batchRunResult && (
                  <details className="disclosure" open={batchRunResult.skipped_count > 0}>
                    <summary>
                      <span>批量执行结果</span>
                      <span className="disclosure-meta">
                        {joinSummaryParts([
                          `${batchRunResult.created_count} 已创建`,
                          `${batchRunResult.skipped_count} skipped`,
                          batchRunResult.worker_command?.command_id ?? null
                        ])}
                      </span>
                    </summary>
                    <JsonView data={batchRunResult} compact />
                  </details>
                )}
              </div>
            </div>
        </DetailPanel>
      )}
      <Modal open={createOpen} title="新建执行规格" onClose={() => setCreateOpen(false)} wide>
        <form className="modal-form" onSubmit={createSpec}>
          <textarea className="json-editor" value={specJson} onChange={(event) => setSpecJson(event.currentTarget.value)} />
          <FormActions>
            <IconButton icon={<X size={16} />} label="取消" onClick={() => setCreateOpen(false)} />
            <IconButton icon={<Save size={16} />} label="保存" type="submit" primary />
          </FormActions>
        </form>
      </Modal>
      <Modal open={Boolean(pendingDeleteSpec)} title="删除执行规格" onClose={() => setPendingDeleteSpec(null)}>
        {pendingDeleteSpec && (
          <div className="modal-form">
            <div className="delete-confirm-body">
              <AlertTriangle size={20} />
              <div>
                <strong>确认删除 {pendingDeleteSpec.spec_id}？</strong>
                <span>
                  功能用例：<span className="mono">{pendingDeleteSpec.functional_case_id}</span>，通道：{pendingDeleteSpec.channel}。该执行规格会从列表中移除。
                </span>
              </div>
            </div>
            <FormActions>
              <IconButton icon={<X size={16} />} label="取消" onClick={() => setPendingDeleteSpec(null)} />
              <IconButton
                icon={busyAction === `delete-spec:${pendingDeleteSpec.spec_id}` ? <Loader2 className="spin" size={16} /> : <Trash2 size={16} />}
                label="确认删除"
                onClick={() => void removeSpec(pendingDeleteSpec.spec_id)}
                disabled={Boolean(busyAction)}
                primary
              />
            </FormActions>
          </div>
        )}
      </Modal>
    </Page>
  );
}

function TestSuitesPage() {
  const [rows, setRows] = useState<TestSuiteRead[]>([]);
  const [specCatalog, setSpecCatalog] = useState<ExecutableSpecRead[]>([]);
  const [selected, setSelected] = useState<TestSuiteRead | null>(null);
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState("");
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [notice, setNotice] = useState("");
  const [formOpen, setFormOpen] = useState(false);
  const [editingSuiteId, setEditingSuiteId] = useState<string | null>(null);
  const [form, setForm] = useState(defaultTestSuiteForm());
  const [specFilters, setSpecFilters] = useState({ query: "", channel: "", status: "" });
  const [preflight, setPreflight] = useState<TestSuitePreflightRead | null>(null);
  const [preflightState, setPreflightState] = useState<LoadState>("idle");
  const [dispatchResult, setDispatchResult] = useState<ExecutionRunBatchCreateResult | null>(null);
  const [dispatchCommitSha, setDispatchCommitSha] = useState("");
  const [suiteCompileResult, setSuiteCompileResult] = useState<ExecutableSpecBddBatchCompileResult | null>(null);
  const [suiteBatches, setSuiteBatches] = useState<ExecutionBatchRead[]>([]);
  const [selectedSuiteBatch, setSelectedSuiteBatch] = useState<ExecutionBatchRead | null>(null);
  const [selectedSuiteBatchDetail, setSelectedSuiteBatchDetail] = useState<ExecutionBatchDetailRead | null>(null);
  const [suiteBatchState, setSuiteBatchState] = useState<LoadState>("idle");
  const [busyAction, setBusyAction] = useState("");
  const [pendingDeleteSuite, setPendingDeleteSuite] = useState<TestSuiteRead | null>(null);

  useEffect(() => {
    setDispatchCommitSha("");
  }, [selected?.suite_id]);

  const selectedSpecIds = useMemo(() => splitCsv(form.spec_ids), [form.spec_ids]);
  const selectedSpecIdSet = useMemo(() => new Set(selectedSpecIds), [selectedSpecIds]);
  const filteredSpecCatalog = useMemo(() => {
    const query = specFilters.query.trim().toLowerCase();
    return specCatalog.filter((item) => {
      const matchesQuery = !query ||
        item.spec_id.toLowerCase().includes(query) ||
        item.functional_case_id.toLowerCase().includes(query);
      const matchesChannel = !specFilters.channel || item.channel === specFilters.channel;
      const matchesStatus = !specFilters.status || item.status === specFilters.status;
      return matchesQuery && matchesChannel && matchesStatus;
    });
  }, [specCatalog, specFilters]);
  const repairableBddSpecIds = useMemo(() => {
    if (!preflight) return [];
    return preflight.specs
      .filter((item) => (
        item.exists &&
        item.format === "bdd" &&
        ["draft", "generated", "blocked"].includes(item.status ?? "") &&
        item.blockers.some((blocker) => blocker.startsWith("status_"))
      ))
      .map((item) => item.spec_id);
  }, [preflight]);

  const load = useCallback(async () => {
    setState("loading");
    setError("");
    try {
      const [data, specs] = await Promise.all([
        api.listTestSuites({ limit: PAGE_SIZE + 1, offset: (page - 1) * PAGE_SIZE }),
        api.listExecutableSpecs({ limit: 500 })
      ]);
      const pageData = paginateRows(data);
      setRows(pageData.rows);
      setHasNext(pageData.hasNext);
      setSpecCatalog(specs);
      setSelected((current) => rowsStillContain(pageData.rows, current, "suite_id"));
      setState("ready");
    } catch (err) {
      setError(errorMessage(err));
      setState("error");
    }
  }, [page]);

  useEffect(() => {
    void load();
  }, [load]);

  const loadPreflight = useCallback(async (suite: TestSuiteRead | null = selected) => {
    if (!suite) {
      setPreflight(null);
      setPreflightState("idle");
      return;
    }
    setPreflightState("loading");
    setError("");
    try {
      const result = await api.preflightTestSuite(suite.suite_id, { dispatch_worker: false });
      setPreflight(result);
      setPreflightState("ready");
    } catch (err) {
      setPreflight(null);
      setError(errorMessage(err));
      setPreflightState("error");
    }
  }, [selected]);

  useEffect(() => {
    void loadPreflight(selected);
  }, [selected?.suite_id, loadPreflight]);

  const loadSuiteBatches = useCallback(async (
    suite: TestSuiteRead | null = selected,
    preferredBatchId?: string | null,
    silent = false
  ) => {
    if (!suite) {
      setSuiteBatches([]);
      setSelectedSuiteBatch(null);
      setSelectedSuiteBatchDetail(null);
      setSuiteBatchState("idle");
      return;
    }
    if (!silent) {
      setSuiteBatchState("loading");
    }
    setError("");
    try {
      const batches = await api.listExecutionBatches({ suite_id: suite.suite_id, limit: 10 });
      setSuiteBatches(batches);
      const nextBatch = batches.find((item) => item.batch_id === preferredBatchId) ?? batches[0] ?? null;
      setSelectedSuiteBatch(nextBatch);
      if (nextBatch) {
        setSelectedSuiteBatchDetail(await api.getExecutionBatch(nextBatch.batch_id));
      } else {
        setSelectedSuiteBatchDetail(null);
      }
      setSuiteBatchState("ready");
    } catch (err) {
      setSelectedSuiteBatchDetail(null);
      setError(errorMessage(err));
      setSuiteBatchState("error");
    }
  }, [selected]);

  useEffect(() => {
    void loadSuiteBatches(selected, null);
  }, [selected?.suite_id, loadSuiteBatches]);

  const shouldPollSuiteBatches = useMemo(() => (
    suiteBatches.some((batch) => isActiveBatchStatus(batch.status)) ||
    Boolean(selectedSuiteBatchDetail?.worker_command && isActiveCommandStatus(selectedSuiteBatchDetail.worker_command.status)) ||
    Boolean(selectedSuiteBatchDetail?.run_details.some((item) => isActiveRunStatus(item.run.status)))
  ), [suiteBatches, selectedSuiteBatchDetail]);

  useEffect(() => {
    if (!selected || !shouldPollSuiteBatches) return;
    const timer = window.setInterval(() => {
      void loadSuiteBatches(selected, selectedSuiteBatch?.batch_id, true);
    }, 3000);
    return () => window.clearInterval(timer);
  }, [loadSuiteBatches, selected, selectedSuiteBatch?.batch_id, shouldPollSuiteBatches]);

  function openCreate() {
    setEditingSuiteId(null);
    setForm(defaultTestSuiteForm());
    setFormOpen(true);
    setDispatchCommitSha("");
    setDispatchResult(null);
    setSuiteCompileResult(null);
    setPreflight(null);
    setSuiteBatches([]);
    setSelectedSuiteBatch(null);
    setSelectedSuiteBatchDetail(null);
  }

  function openEdit(item: TestSuiteRead) {
    setEditingSuiteId(item.suite_id);
    setForm({
      suite_id: item.suite_id,
      name: item.name,
      description: item.description ?? "",
      status: item.status,
      owner: item.owner ?? "",
      spec_ids: item.spec_ids.join(","),
      default_env_id: item.default_env_id ?? "",
      default_data_bundle_ids: item.default_data_bundle_ids.join(","),
      tags: item.tags.join(","),
      payload: JSON.stringify(item.payload, null, 2)
    });
    setFormOpen(true);
    setDispatchCommitSha("");
    setDispatchResult(null);
    setSuiteCompileResult(null);
    setPreflight(null);
    setSuiteBatches([]);
    setSelectedSuiteBatch(null);
    setSelectedSuiteBatchDetail(null);
  }

  function setFormSpecIds(specIds: string[]) {
    const deduped = Array.from(new Set(specIds.map((item) => item.trim()).filter(Boolean)));
    setForm((current) => ({ ...current, spec_ids: deduped.join(",") }));
  }

  function toggleFormSpecId(specId: string) {
    if (selectedSpecIdSet.has(specId)) {
      setFormSpecIds(selectedSpecIds.filter((item) => item !== specId));
      return;
    }
    setFormSpecIds([...selectedSpecIds, specId]);
  }

  function addFilteredSpecsToForm() {
    setFormSpecIds([...selectedSpecIds, ...filteredSpecCatalog.map((item) => item.spec_id)]);
  }

  async function saveSuite(event: FormEvent) {
    event.preventDefault();
    setError("");
    setNotice("");
    try {
      if (editingSuiteId) {
        await api.updateTestSuite(editingSuiteId, testSuitePayload(form, true));
        setNotice(`${editingSuiteId} 已更新`);
      } else {
        const created = await api.createTestSuite(testSuitePayload(form, false));
        setNotice(`${created.suite_id} 已创建`);
      }
      setFormOpen(false);
      await load();
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function removeSuite(suiteId: string) {
    setError("");
    setNotice("");
    setBusyAction(`delete-suite:${suiteId}`);
    try {
      await api.deleteTestSuite(suiteId);
      setPendingDeleteSuite(null);
      setNotice(`${suiteId} 已删除`);
      if (selected?.suite_id === suiteId) {
        setSelected(null);
      }
      setDispatchResult(null);
      setSuiteCompileResult(null);
      setSuiteBatches([]);
      setSelectedSuiteBatch(null);
      setSelectedSuiteBatchDetail(null);
      await load();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyAction("");
    }
  }

  async function dispatchSelectedSuite() {
    if (!selected) return;
    if (preflight && !preflight.can_dispatch) {
      setError("执行前校验未通过，不能派发执行");
      return;
    }
    setError("");
    setNotice("");
    setDispatchResult(null);
    setBusyAction("dispatch");
    try {
      const payload: TestSuiteDispatchRequest = {
        dispatch_worker: true,
        worker_id: "frontend-suite-worker",
        max_jobs: Math.min(Math.max(selected.spec_ids.length, 1), 50),
        commit_sha: dispatchCommitSha.trim() || null
      };
      const result = await api.dispatchTestSuite(selected.suite_id, payload);
      setDispatchResult(result);
      setNotice(`${result.batch_id} 已创建，执行=${result.created_count}，跳过=${result.skipped_count}`);
      const detail = await api.getExecutionBatch(result.batch_id);
      setSelectedSuiteBatch(detail);
      setSelectedSuiteBatchDetail(detail);
      await loadSuiteBatches(selected, result.batch_id);
      await loadPreflight(selected);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyAction("");
    }
  }

  async function selectSuiteBatch(batch: ExecutionBatchRead) {
    setSelectedSuiteBatch(batch);
    setSuiteBatchState("loading");
    setError("");
    try {
      setSelectedSuiteBatchDetail(await api.getExecutionBatch(batch.batch_id));
      setSuiteBatchState("ready");
    } catch (err) {
      setSelectedSuiteBatchDetail(null);
      setError(errorMessage(err));
      setSuiteBatchState("error");
    }
  }

  async function cancelSelectedSuiteBatch() {
    if (!selected || !selectedSuiteBatch) return;
    setError("");
    setNotice("");
    setBusyAction("suite-batch-cancel");
    try {
      const detail = await api.cancelExecutionBatch(selectedSuiteBatch.batch_id);
      setSelectedSuiteBatch(detail);
      setSelectedSuiteBatchDetail(detail);
      setNotice(detail.status === "cancel_requested" ? `${detail.batch_id} 已请求中断运行中任务` : `${detail.batch_id} ${detail.status}`);
      await loadSuiteBatches(selected, detail.batch_id);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyAction("");
    }
  }

  async function retrySelectedSuiteBatch() {
    if (!selected || !selectedSuiteBatch) return;
    setError("");
    setNotice("");
    setBusyAction("suite-batch-retry");
    try {
      const result = await api.retryExecutionBatch(selectedSuiteBatch.batch_id, {
        dispatch_worker: true,
        worker_id: "frontend-suite-batch-retry-worker",
        retry_statuses: ["failed", "error", "cancelled", "blocked"]
      });
      setDispatchResult(result);
      setNotice(`${result.batch_id} 已创建重试批次，执行=${result.created_count}，跳过=${result.skipped_count}`);
      const detail = await api.getExecutionBatch(result.batch_id);
      setSelectedSuiteBatch(detail);
      setSelectedSuiteBatchDetail(detail);
      await loadSuiteBatches(selected, result.batch_id);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyAction("");
    }
  }

  async function openSelectedSuiteBatchReport(format: "html" | "json", disposition: "inline" | "attachment") {
    if (!selectedSuiteBatch) return;
    setError("");
    try {
      const url = api.executionBatchReportUrl(selectedSuiteBatch.batch_id, format, disposition);
      if (disposition === "attachment") {
        await api.downloadFileUrl(url, `${selectedSuiteBatch.batch_id}.${format}`);
      } else {
        await api.openFileUrl(url);
      }
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function compileRepairableBddSpecs() {
    if (!selected || !repairableBddSpecIds.length) return;
    setError("");
    setNotice("");
    setDispatchResult(null);
    setSuiteCompileResult(null);
    setBusyAction("suite-compile");
    try {
      const payload: {
        spec_ids: string[];
        env_id?: string | null;
        data_bundle_ids?: string[];
        language: "zh-CN";
        include_traceability_tags: boolean;
        strict_assertions: boolean;
      } = {
        spec_ids: repairableBddSpecIds,
        language: "zh-CN",
        include_traceability_tags: true,
        strict_assertions: true
      };
      if (selected.default_env_id) {
        payload.env_id = selected.default_env_id;
      }
      if (selected.default_data_bundle_ids.length) {
        payload.data_bundle_ids = selected.default_data_bundle_ids;
      }
      const result = await api.compileExecutableSpecsBatch(payload);
      setSuiteCompileResult(result);
      setNotice(`BDD 编译完成，已编译=${result.compiled_count}，跳过=${result.skipped_count}`);
      await load();
      await loadPreflight(selected);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyAction("");
    }
  }

  return (
    <Page>
      <PageHeader
        title="测试套件"
        subtitle={`${rows.length} suites · 第 ${page} 页`}
        actions={
          <>
            {selected && <IconButton icon={<ChevronLeft size={16} />} label="返回列表" onClick={() => setSelected(null)} />}
            <IconButton icon={<RefreshCw size={16} />} label="刷新" onClick={() => void load()} />
            <IconButton icon={<Plus size={16} />} label="新建" onClick={openCreate} primary />
          </>
        }
      />
      <LoadBanner state={state} error={error} />
      {notice && <NoticeBanner text={notice} />}
      {!selected ? (
        <Panel title="套件列表" icon={<Boxes size={17} />}>
          <table className="data-table test-suite-table">
            <thead>
              <tr>
                <th>{displayText("Suite ID")}</th>
                <th>{displayText("Name")}</th>
                <th>{displayText("Status")}</th>
                <th>{displayText("Specs")}</th>
                <th>{displayText("Owner")}</th>
                <th>{displayText("Operations")}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((item) => (
                <tr
	                  key={item.suite_id}
		                  onClick={() => {
		                    setSelected(item);
		                    setDispatchCommitSha("");
		                    setDispatchResult(null);
		                    setSuiteCompileResult(null);
		                    setPreflight(null);
		                    setSuiteBatches([]);
		                    setSelectedSuiteBatch(null);
		                    setSelectedSuiteBatchDetail(null);
		                  }}
	                >
                  <td className="mono">{item.suite_id}</td>
                  <td>{item.name}</td>
                  <td><Badge value={item.status} /></td>
                  <td>{item.spec_ids.length}</td>
                  <td>{item.owner ?? "-"}</td>
                  <td className="row-actions">
                    <button className="icon-only" title="编辑" onClick={(event) => { event.stopPropagation(); openEdit(item); }}><MonitorCog size={15} /></button>
                    <button
                      className="icon-only danger"
                      title="删除"
                      onClick={(event) => { event.stopPropagation(); setPendingDeleteSuite(item); }}
                      disabled={busyAction === `delete-suite:${item.suite_id}`}
                    >
                      {busyAction === `delete-suite:${item.suite_id}` ? <Loader2 className="spin" size={15} /> : <Trash2 size={15} />}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <PaginationBar page={page} hasNext={hasNext} onPrev={() => setPage((current) => Math.max(1, current - 1))} onNext={() => setPage((current) => current + 1)} />
          {!rows.length && <EmptyState icon={<Boxes size={20} />} text="No test suites" />}
                </Panel>
      ) : (
        <DetailPanel title="套件详情" icon={<Eye size={17} />}>
            <>
              <KeyValue label="Suite ID" value={selected.suite_id} />
              <KeyValue label="Status" value={<Badge value={selected.status} />} />
              <KeyValue label="Owner" value={selected.owner ?? "-"} />
	              <KeyValue label="Default Env" value={selected.default_env_id ?? "-"} />
	              <KeyValue label="Data Bundles" value={selected.default_data_bundle_ids.join(", ") || "-"} />
	              <KeyValue label="Specs" value={selected.spec_ids.length} />
	              <KeyValue label="Preflight" value={preflight ? <Badge value={preflight.can_dispatch ? "ready" : "blocked"} /> : "-"} />
              <Input
                label="Commit SHA"
                value={dispatchCommitSha}
                onChange={setDispatchCommitSha}
              />
	              <div className="command-actions">
	                <IconButton icon={<MonitorCog size={16} />} label="编辑" onClick={() => openEdit(selected)} />
	                <IconButton
	                  icon={preflightState === "loading" ? <Loader2 className="spin" size={16} /> : <ShieldCheck size={16} />}
	                  label="执行前校验"
	                  onClick={() => void loadPreflight(selected)}
	                  disabled={preflightState === "loading"}
	                />
	                <IconButton
	                  icon={busyAction === "suite-compile" ? <Loader2 className="spin" size={16} /> : <FileCode2 size={16} />}
	                  label="编译可修复 BDD"
	                  onClick={() => void compileRepairableBddSpecs()}
	                  disabled={Boolean(busyAction) || !repairableBddSpecIds.length}
	                />
	                <IconButton
	                  icon={busyAction === "dispatch" ? <Loader2 className="spin" size={16} /> : <Play size={16} />}
	                  label="派发执行"
	                  onClick={() => void dispatchSelectedSuite()}
	                  disabled={Boolean(busyAction) || selected.status !== "active" || preflightState === "loading" || !preflight?.can_dispatch}
	                  primary
	                />
                {dispatchResult && (
                  <Link className="button" to={`/execution-batches?batch_id=${encodeURIComponent(dispatchResult.batch_id)}`}>
                    <Layers3 size={16} />
                    <span>查看批次</span>
                  </Link>
                )}
              </div>
              <details className="disclosure" open>
	                <summary>执行规格</summary>
	                <pre className="code-block">{selected.spec_ids.join("\n") || "暂无规格"}</pre>
	              </details>
		              <TestSuitePreflightPanel preflight={preflight} repairableBddCount={repairableBddSpecIds.length} state={preflightState} />
              <SuiteBatchTracePanel
                batches={suiteBatches}
                detail={selectedSuiteBatchDetail}
                selectedBatchId={selectedSuiteBatch?.batch_id}
                state={suiteBatchState}
                busyAction={busyAction}
                onRefresh={() => void loadSuiteBatches(selected, selectedSuiteBatch?.batch_id)}
                onSelect={(batch) => void selectSuiteBatch(batch)}
                onCancel={() => void cancelSelectedSuiteBatch()}
                onRetry={() => void retrySelectedSuiteBatch()}
                onOpenReport={() => void openSelectedSuiteBatchReport("html", "inline")}
                onDownloadReport={() => void openSelectedSuiteBatchReport("json", "attachment")}
              />
              {suiteCompileResult && (
                <details className="disclosure">
                  <summary>编译结果</summary>
                  <JsonView data={suiteCompileResult} compact />
                </details>
              )}
              {dispatchResult && (
                <details className="disclosure">
                  <summary>派发结果</summary>
                  <JsonView data={dispatchResult} compact />
                </details>
              )}
              <details className="disclosure">
                <summary>原始套件配置</summary>
                <JsonView data={selected} compact />
              </details>
            </>
        </DetailPanel>
      )}
      <Modal open={Boolean(pendingDeleteSuite)} title="删除测试套件" onClose={() => setPendingDeleteSuite(null)}>
        {pendingDeleteSuite && (
          <div className="modal-form">
            <div className="delete-confirm-body">
              <AlertTriangle size={20} />
              <div>
                <strong>确认删除 {pendingDeleteSuite.name}？</strong>
                <span>套件 ID：<span className="mono">{pendingDeleteSuite.suite_id}</span>。此操作不可撤销。</span>
              </div>
            </div>
            <FormActions>
              <IconButton icon={<X size={16} />} label="取消" onClick={() => setPendingDeleteSuite(null)} />
              <IconButton
                icon={busyAction === `delete-suite:${pendingDeleteSuite.suite_id}` ? <Loader2 className="spin" size={16} /> : <Trash2 size={16} />}
                label="确认删除"
                onClick={() => void removeSuite(pendingDeleteSuite.suite_id)}
                disabled={Boolean(busyAction)}
                primary
              />
            </FormActions>
          </div>
        )}
      </Modal>
      <Modal open={formOpen} title={editingSuiteId ? "编辑测试套件" : "新建测试套件"} onClose={() => setFormOpen(false)} wide>
        <form className="modal-form form-grid" onSubmit={saveSuite}>
          {editingSuiteId ? (
            <KeyValue label="Suite ID" value={editingSuiteId} />
          ) : null}
          <Input label="Name" value={form.name} onChange={(value) => setForm({ ...form, name: value })} required />
          <Input label="Description" value={form.description} onChange={(value) => setForm({ ...form, description: value })} />
          <Select
            label="Status"
            value={form.status}
            onChange={(value) => setForm({ ...form, status: value || "active" })}
            options={["active", "draft", "archived"]}
          />
          <Input label="Owner" value={form.owner} onChange={(value) => setForm({ ...form, owner: value })} />
          <Input label="Default Env ID" value={form.default_env_id} onChange={(value) => setForm({ ...form, default_env_id: value })} />
          <Input
            label="Default Data Bundles"
            value={form.default_data_bundle_ids}
            onChange={(value) => setForm({ ...form, default_data_bundle_ids: value })}
          />
          <Input label="Tags" value={form.tags} onChange={(value) => setForm({ ...form, tags: value })} />
          <div className="wide-field stack">
            <Input label="Spec IDs" value={form.spec_ids} onChange={(value) => setForm({ ...form, spec_ids: value })} required />
            <Toolbar className="filter-toolbar">
              <Input
                value={specFilters.query}
                onChange={(value) => setSpecFilters({ ...specFilters, query: value })}
                icon={<Search size={15} />}
                placeholder="规格 / 功能用例"
              />
              <Select
                value={specFilters.channel}
                onChange={(value) => setSpecFilters({ ...specFilters, channel: value })}
                options={deriveChannels}
                placeholder="通道"
              />
              <Select
                value={specFilters.status}
                onChange={(value) => setSpecFilters({ ...specFilters, status: value })}
                options={["draft", "generated", "compiled", "runnable", "blocked", "archived"]}
                placeholder="规格状态"
              />
              <IconButton
                icon={<Plus size={16} />}
                label="加入过滤结果"
                onClick={addFilteredSpecsToForm}
                disabled={!filteredSpecCatalog.length}
              />
            </Toolbar>
            <KeyValue label="已选规格" value={selectedSpecIds.length} />
            {specCatalog.length ? (
              <table className="data-table compact-table spec-picker-table">
                <thead>
                  <tr>
                    <th>{displayText("Pick")}</th>
                    <th>{displayText("Spec ID")}</th>
                    <th>{displayText("Functional")}</th>
                    <th>{displayText("Channel")}</th>
                    <th>{displayText("Status")}</th>
                    <th>{displayText("Executor")}</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredSpecCatalog.slice(0, 80).map((item) => (
                    <tr className={selectedSpecIdSet.has(item.spec_id) ? "selected" : ""} key={item.spec_id}>
                      <td>
                        <input
                          checked={selectedSpecIdSet.has(item.spec_id)}
                          type="checkbox"
                          onChange={() => toggleFormSpecId(item.spec_id)}
                        />
                      </td>
                      <td className="mono">{item.spec_id}</td>
                      <td className="mono">{item.functional_case_id}</td>
                      <td>{item.channel}</td>
                      <td><Badge value={item.status} /></td>
                      <td>{item.executor}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <EmptyState icon={<FileCode2 size={20} />} text="No executable specs" />
            )}
          </div>
          <label className="field wide-field">
            <span>载荷 JSON</span>
            <textarea className="json-editor" value={form.payload} onChange={(event) => setForm({ ...form, payload: event.currentTarget.value })} />
          </label>
          <FormActions wide>
            <IconButton icon={<X size={16} />} label="取消" onClick={() => setFormOpen(false)} />
            <IconButton icon={<Save size={16} />} label="保存" type="submit" primary />
          </FormActions>
        </form>
      </Modal>
    </Page>
  );
}

function TestSuitePreflightPanel({
  preflight,
  repairableBddCount,
  state
}: {
  preflight: TestSuitePreflightRead | null;
  repairableBddCount: number;
  state: LoadState;
}) {
  if (state === "loading") {
    return <LoadBanner state="loading" error="" />;
  }
  if (!preflight) {
    return <EmptyState icon={<ShieldCheck size={20} />} text="No preflight result" />;
  }
  return (
    <details className="disclosure" open>
      <summary>执行前校验</summary>
      <div className="stack">
        <KeyValue label="Allowed" value={preflight.allowed_statuses.join(", ")} />
        <KeyValue label="Runnable" value={`${preflight.runnable_count}/${preflight.requested_spec_count}`} />
        <KeyValue label="Blocked" value={preflight.blocked_count} />
        <KeyValue label="Warnings" value={preflight.warning_count} />
        <KeyValue label="Repairable BDD" value={repairableBddCount} />
        {preflight.blockers.length > 0 && <pre className="code-block">{preflight.blockers.join("\n")}</pre>}
        <table className="data-table compact-table preflight-spec-table">
          <thead>
            <tr>
              <th>{displayText("Spec")}</th>
              <th>{displayText("Status")}</th>
              <th>{displayText("Env")}</th>
              <th>{displayText("Data")}</th>
              <th>{displayText("Result")}</th>
            </tr>
          </thead>
          <tbody>
            {preflight.specs.map((item) => (
              <tr key={item.spec_id}>
                <td className="mono">{item.spec_id}</td>
                <td>{item.status ? <Badge value={item.status} /> : "-"}</td>
                <td className="mono">{item.effective_env_id ?? "-"}</td>
                <td>{item.effective_data_bundle_ids.length}</td>
                <td title={[...item.blockers, ...item.warnings].join("\n")}>
                  <Badge value={item.runnable ? "ready" : "blocked"} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

function SuiteBatchTracePanel({
  batches,
  detail,
  selectedBatchId,
  state,
  busyAction,
  onRefresh,
  onSelect,
  onCancel,
  onRetry,
  onOpenReport,
  onDownloadReport
}: {
  batches: ExecutionBatchRead[];
  detail: ExecutionBatchDetailRead | null;
  selectedBatchId?: string;
  state: LoadState;
  busyAction: string;
  onRefresh: () => void;
  onSelect: (batch: ExecutionBatchRead) => void;
  onCancel: () => void;
  onRetry: () => void;
  onOpenReport: () => void;
  onDownloadReport: () => void;
}) {
  const hasBatch = Boolean(detail);
  const hasBusyAction = Boolean(busyAction);

  return (
    <details className="disclosure" open>
      <summary>最近执行批次</summary>
      <div className="stack">
        <div className="command-actions">
          <IconButton
            icon={state === "loading" ? <Loader2 className="spin" size={16} /> : <RefreshCw size={16} />}
            label="刷新批次"
            onClick={onRefresh}
            disabled={state === "loading"}
          />
          {detail && (
            <>
              <IconButton
                icon={busyAction === "suite-batch-cancel" ? <Loader2 className="spin" size={16} /> : <X size={16} />}
                label="取消批次"
                onClick={onCancel}
                disabled={!hasBatch || hasBusyAction}
              />
              <IconButton
                icon={busyAction === "suite-batch-retry" ? <Loader2 className="spin" size={16} /> : <RefreshCw size={16} />}
                label="重试失败项"
                onClick={onRetry}
                disabled={!hasBatch || hasBusyAction}
              />
              <Link className="button" to={`/execution-batches?batch_id=${encodeURIComponent(detail.batch_id)}`}>
                <Layers3 size={16} />
                <span>批次页</span>
              </Link>
              <button
                className="button"
                type="button"
                onClick={onOpenReport}
              >
                <Eye size={16} />
                <span>报告</span>
              </button>
              <button
                className="button"
                type="button"
                onClick={onDownloadReport}
              >
                <Download size={16} />
                <span>导出 JSON</span>
              </button>
            </>
          )}
        </div>
        {state === "loading" && <LoadBanner state="loading" error="" />}
        {batches.length ? (
          <BatchTable rows={batches} selectedId={selectedBatchId} onSelect={onSelect} />
        ) : (
          <EmptyState icon={<Layers3 size={20} />} text="No suite batches" />
        )}
        {detail && (
          <>
            <KeyValue label="Batch ID" value={detail.batch_id} />
            <KeyValue label="Status" value={<StatusBadge status={detail.status} />} />
            <KeyValue label="Runs" value={detail.run_ids.length} />
            <KeyValue label="Skipped" value={detail.skipped.length} />
            <BatchWorkerCommandPanel command={detail.worker_command ?? null} />
            <BatchSkippedPanel rows={detail.skipped} />
            <BatchRunDetails rows={detail.run_details} />
          </>
        )}
      </div>
    </details>
  );
}

function CasesPage() {
  const [rows, setRows] = useState<TestCaseRead[]>([]);
  const [selected, setSelected] = useState<TestCaseRead | null>(null);
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState("");
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [filters, setFilters] = useState({ type: "", executor_hint: "", review_status: "" });
  const [createOpen, setCreateOpen] = useState(false);
  const [caseJson, setCaseJson] = useState(defaultCaseJson());
  const [compileResult, setCompileResult] = useState<BddCompileResult | null>(null);
  const [compileForm, setCompileForm] = useState({ env_id: "", data_bundle_ids: "", strict_assertions: true });

  const load = useCallback(async () => {
    setState("loading");
    setError("");
    try {
      const data = await api.listTestCases({ ...filters, offset: (page - 1) * PAGE_SIZE, limit: PAGE_SIZE + 1 });
      const pageData = paginateRows(data);
      setRows(pageData.rows);
      setHasNext(pageData.hasNext);
      setSelected((current) => rowsStillContain(pageData.rows, current, "case_id"));
      setState("ready");
    } catch (err) {
      setError(errorMessage(err));
      setState("error");
    }
  }, [filters, page]);

  useEffect(() => {
    void load();
  }, [load]);

  async function createCase(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      await api.createTestCase(parseJsonObjectField(caseJson, "执行用例"));
      setCreateOpen(false);
      await load();
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function compileSelected(event: FormEvent) {
    event.preventDefault();
    if (!selected) return;
    setError("");
    setCompileResult(null);
    try {
      const result = await api.compileTestCase(selected.case_id, {
        version: selected.version,
        env_id: compileForm.env_id,
        data_bundle_ids: splitCsv(compileForm.data_bundle_ids),
        language: "en",
        include_traceability_tags: true,
        strict_assertions: compileForm.strict_assertions
      });
      setCompileResult(result);
      await load();
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  return (
    <Page>
      <PageHeader
        title="执行用例库"
        subtitle={`${rows.length} cases`}
        actions={
          <>
            {selected && <IconButton icon={<ChevronLeft size={16} />} label="返回列表" onClick={() => setSelected(null)} />}
            <IconButton icon={<RefreshCw size={16} />} label="刷新" onClick={load} />
            <IconButton icon={<Plus size={16} />} label="新建" onClick={() => setCreateOpen(true)} primary />
          </>
        }
      />
      <Toolbar className="filter-toolbar">
        <Select value={filters.type} onChange={(value) => { setFilters({ ...filters, type: value }); setPage(1); }} options={caseTypes} placeholder="类型" />
        <Select
          value={filters.executor_hint}
          onChange={(value) => { setFilters({ ...filters, executor_hint: value }); setPage(1); }}
          options={["auto_route", ...executors]}
          placeholder="执行器"
        />
        <Select
          value={filters.review_status}
          onChange={(value) => { setFilters({ ...filters, review_status: value }); setPage(1); }}
          options={["draft", "reviewed", "approved", "archived"]}
          placeholder="审核状态"
        />
      </Toolbar>
      <LoadBanner state={state} error={error} />
      {!selected ? (
        <Panel title="执行用例" icon={<ClipboardList size={17} />}>
          <table className="data-table case-list-table">
            <thead>
              <tr>
                <th>{displayText("Case ID")}</th>
                <th>{displayText("Title")}</th>
                <th>{displayText("Type")}</th>
                <th>{displayText("Executor")}</th>
                <th>{displayText("Status")}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((item) => (
                <tr
                  key={`${item.case_id}-${item.version}`}
                  onClick={() => {
                    setSelected(item);
                    setCompileResult(null);
                    setCompileForm({
                      env_id: item.environment_requirements[0] ?? "",
                      data_bundle_ids: item.data_requirements.join(","),
                      strict_assertions: true
                    });
                  }}
                >
                  <td className="mono">{item.case_id}</td>
                  <td>{item.title}</td>
                  <td>{item.type}</td>
                  <td>{item.executor_hint}</td>
                  <td><Badge value={item.review_status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
          <PaginationBar page={page} hasNext={hasNext} onPrev={() => setPage((current) => Math.max(1, current - 1))} onNext={() => setPage((current) => current + 1)} />
          {!rows.length && <EmptyState icon={<ClipboardList size={20} />} text="No cases" />}
        </Panel>
      ) : (
        <DetailPanel title="详情" icon={<Eye size={17} />}>
          {selected ? (
            <>
              <KeyValue label="Case ID" value={selected.case_id} />
              <KeyValue label="版本" value={selected.version} />
              <KeyValue label="需求" value={selected.requirement_id} />
              <KeyValue label="标题" value={selected.title} />
              <KeyValue label="优先级" value={selected.priority} />
              <KeyValue label="前置条件" value={selected.preconditions.join(" / ") || "-"} />
              <KeyValue label="步骤" value={selected.steps.join(" / ")} />
              <KeyValue label="预期结果" value={expectedResultDisplay(selected.expected_results, selected.assertions)} />
              <KeyValue label="断言" value={selected.assertions.length} />
              <form className="stack" onSubmit={compileSelected}>
                <Input label="Env ID" value={compileForm.env_id} onChange={(value) => setCompileForm({ ...compileForm, env_id: value })} />
                <Input
                  label="Data Bundles"
                  value={compileForm.data_bundle_ids}
                  onChange={(value) => setCompileForm({ ...compileForm, data_bundle_ids: value })}
                />
                <label className="check-row">
                  <input
                    checked={compileForm.strict_assertions}
                    type="checkbox"
                    onChange={(event) => setCompileForm({ ...compileForm, strict_assertions: event.currentTarget.checked })}
                  />
                  <span>严格断言</span>
                </label>
                <IconButton icon={<FileCode2 size={16} />} label="编译 BDD" type="submit" primary />
              </form>
              {compileResult && (
                <details className="disclosure">
                  <summary>编译结果</summary>
                  <JsonView data={compileResult} compact />
                </details>
              )}
            </>
          ) : <EmptyState icon={<Eye size={20} />} text="No selection" />}
        </DetailPanel>
      )}
      <Modal open={createOpen} title="新建执行用例" onClose={() => setCreateOpen(false)}>
        <form className="modal-form" onSubmit={createCase}>
          <textarea className="json-editor" value={caseJson} onChange={(event) => setCaseJson(event.currentTarget.value)} />
          <FormActions>
            <IconButton icon={<X size={16} />} label="取消" onClick={() => setCreateOpen(false)} />
            <IconButton icon={<Save size={16} />} label="保存" type="submit" primary />
          </FormActions>
        </form>
      </Modal>
    </Page>
  );
}

function EnvProfilesPage() {
  const [rows, setRows] = useState<EnvProfileRead[]>([]);
  const [selected, setSelected] = useState<EnvProfileRead | null>(null);
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState("");
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [formOpen, setFormOpen] = useState(false);
  const [editingEnvId, setEditingEnvId] = useState<string | null>(null);
  const [form, setForm] = useState(defaultEnvForm());
  const [pendingDeleteEnv, setPendingDeleteEnv] = useState<EnvProfileRead | null>(null);
  const [busyAction, setBusyAction] = useState("");

  const load = useCallback(async () => {
    setState("loading");
    setError("");
    try {
      const data = await api.listEnvProfiles({ offset: (page - 1) * PAGE_SIZE, limit: PAGE_SIZE + 1 });
      const pageData = paginateRows(data);
      setRows(pageData.rows);
      setHasNext(pageData.hasNext);
      setSelected((current) => rowsStillContain(pageData.rows, current, "env_id"));
      setState("ready");
    } catch (err) {
      setError(errorMessage(err));
      setState("error");
    }
  }, [page]);

  useEffect(() => {
    void load();
  }, [load]);

  function openCreate() {
    setEditingEnvId(null);
    setForm(defaultEnvForm());
    setFormOpen(true);
  }

  function openEdit(item: EnvProfileRead) {
    setEditingEnvId(item.env_id);
    setForm({
      env_id: item.env_id,
      name: item.name,
      base_url: item.base_url ?? "",
      app_type: item.app_type,
      executor: item.executor,
      browser_type: item.browser.type,
      headless: item.browser.headless,
      resolution: item.browser.resolution ?? "1280,720",
      device: item.browser.device,
      screenshots: item.evidence.screenshots,
      video: item.evidence.video,
      network: item.evidence.network,
      playwright_trace: item.evidence.playwright_trace,
      allow_write: item.risk_policy.allow_write,
      allow_delete: item.risk_policy.allow_delete,
      allow_payment: item.risk_policy.allow_payment,
      allow_production: item.risk_policy.allow_production,
      sandbox_tenant_id: item.risk_policy.sandbox_tenant_id
    });
    setFormOpen(true);
  }

  async function saveEnv(event: FormEvent) {
    event.preventDefault();
    setError("");
    const payload = envPayload(form);
    try {
      if (editingEnvId) {
        await api.updateEnvProfile(editingEnvId, payload);
      } else {
        await api.createEnvProfile(payload);
      }
      setFormOpen(false);
      await load();
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function removeEnv(envId: string) {
    setError("");
    setBusyAction(`delete-env:${envId}`);
    try {
      await api.deleteEnvProfile(envId);
      setPendingDeleteEnv(null);
      if (selected?.env_id === envId) {
        setSelected(null);
      }
      await load();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyAction("");
    }
  }

  return (
    <Page>
      <PageHeader
        title="环境"
        subtitle={`${rows.length} profiles · 第 ${page} 页`}
        actions={
          <>
            {selected && <IconButton icon={<ChevronLeft size={16} />} label="返回列表" onClick={() => setSelected(null)} />}
            <IconButton icon={<RefreshCw size={16} />} label="刷新" onClick={load} />
            <IconButton icon={<Plus size={16} />} label="新建" onClick={openCreate} primary />
          </>
        }
      />
      <LoadBanner state={state} error={error} />
      {!selected ? (
        <Panel title="环境配置" icon={<ServerCog size={17} />}>
          <table className="data-table env-profile-table">
            <thead>
              <tr>
                <th>{displayText("Env ID")}</th>
                <th>{displayText("Name")}</th>
                <th>{displayText("Type")}</th>
                <th>{displayText("Executor")}</th>
                <th>{displayText("Base URL")}</th>
                <th>{displayText("Operations")}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((item) => (
                <tr key={item.env_id} onClick={() => setSelected(item)}>
                  <td className="mono">{item.env_id}</td>
                  <td>{item.name}</td>
                  <td>{item.app_type}</td>
                  <td>{item.executor}</td>
                  <td className="truncate">{item.base_url}</td>
                  <td className="row-actions">
                    <button className="icon-only" title="编辑" onClick={(event) => { event.stopPropagation(); openEdit(item); }}><MonitorCog size={15} /></button>
                    <button
                      className="icon-only danger"
                      title="删除"
                      onClick={(event) => { event.stopPropagation(); setPendingDeleteEnv(item); }}
                      disabled={busyAction === `delete-env:${item.env_id}`}
                    >
                      {busyAction === `delete-env:${item.env_id}` ? <Loader2 className="spin" size={15} /> : <Trash2 size={15} />}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <PaginationBar page={page} hasNext={hasNext} onPrev={() => setPage((current) => Math.max(1, current - 1))} onNext={() => setPage((current) => current + 1)} />
          {!rows.length && <EmptyState icon={<ServerCog size={20} />} text="No environments" />}
                </Panel>
      ) : (
        <DetailPanel title="详情" icon={<Eye size={17} />}>
            <div className="spec-detail-stack">
              <section className="spec-summary">
                <div className="spec-summary-head">
                  <div>
                    <div className="spec-section-title">环境摘要</div>
                    <div className="spec-summary-note">执行环境与风险配置概览</div>
                  </div>
                  <Badge value={selected.executor} />
                </div>
                <div className="spec-summary-grid">
                  <KeyValue label="Env ID" value={<span className="mono">{selected.env_id}</span>} />
                  <KeyValue label="Name" value={selected.name} />
                  <KeyValue label="App Type" value={selected.app_type} />
                  <KeyValue label="Base URL" value={selected.base_url ?? "-"} />
                  <KeyValue label="Browser" value={`${selected.browser.type} / ${selected.browser.device}`} />
                  <KeyValue label="Risk tenant" value={<span className="mono">{selected.risk_policy.sandbox_tenant_id}</span>} />
                </div>
              </section>
              <details className="disclosure">
                <summary>原始环境配置</summary>
                <JsonView data={selected} compact />
              </details>
            </div>
        </DetailPanel>
      )}
      <Modal open={Boolean(pendingDeleteEnv)} title="删除环境" onClose={() => setPendingDeleteEnv(null)}>
        {pendingDeleteEnv && (
          <div className="modal-form">
            <div className="delete-confirm-body">
              <AlertTriangle size={20} />
              <div>
                <strong>确认删除 {pendingDeleteEnv.name}？</strong>
                <span>环境 ID：<span className="mono">{pendingDeleteEnv.env_id}</span>。此操作不可撤销。</span>
              </div>
            </div>
            <FormActions>
              <IconButton icon={<X size={16} />} label="取消" onClick={() => setPendingDeleteEnv(null)} />
              <IconButton
                icon={busyAction === `delete-env:${pendingDeleteEnv.env_id}` ? <Loader2 className="spin" size={16} /> : <Trash2 size={16} />}
                label="确认删除"
                onClick={() => void removeEnv(pendingDeleteEnv.env_id)}
                disabled={Boolean(busyAction)}
                primary
              />
            </FormActions>
          </div>
        )}
      </Modal>
      <EnvModal editingEnvId={editingEnvId} form={form} open={formOpen} setForm={setForm} onClose={() => setFormOpen(false)} onSubmit={saveEnv} />
    </Page>
  );
}

function DataBundlesPage() {
  const [rows, setRows] = useState<DataBundleRead[]>([]);
  const [selected, setSelected] = useState<DataBundleRead | null>(null);
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState("");
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [formOpen, setFormOpen] = useState(false);
  const [editingBundleId, setEditingBundleId] = useState<string | null>(null);
  const [form, setForm] = useState(defaultBundleForm());
  const [pendingDeleteBundle, setPendingDeleteBundle] = useState<DataBundleRead | null>(null);
  const [busyAction, setBusyAction] = useState("");

  const load = useCallback(async () => {
    setState("loading");
    setError("");
    try {
      const data = await api.listDataBundles({ offset: (page - 1) * PAGE_SIZE, limit: PAGE_SIZE + 1 });
      const pageData = paginateRows(data);
      setRows(pageData.rows);
      setHasNext(pageData.hasNext);
      setSelected((current) => rowsStillContain(pageData.rows, current, "data_bundle_id"));
      setState("ready");
    } catch (err) {
      setError(errorMessage(err));
      setState("error");
    }
  }, [page]);

  useEffect(() => {
    void load();
  }, [load]);

  function openCreate() {
    setEditingBundleId(null);
    setForm(defaultBundleForm());
    setFormOpen(true);
  }

  function openEdit(item: DataBundleRead) {
    setEditingBundleId(item.data_bundle_id);
    setForm({
      data_bundle_id: item.data_bundle_id,
      scope: item.scope,
      data_type: item.data_type,
      status: item.status,
      values: JSON.stringify(item.values, null, 2),
      files: item.files.join(","),
      setup_strategy: String(item.setup.strategy ?? "reuse"),
      teardown_strategy: String(item.teardown.strategy ?? "none"),
      namespace: String(item.isolation.namespace ?? "run_id"),
      unique_suffix: Boolean(item.isolation.unique_suffix ?? true)
    });
    setFormOpen(true);
  }

  async function saveBundle(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      const payload = bundlePayload(form);
      if (editingBundleId) {
        await api.updateDataBundle(editingBundleId, payload);
      } else {
        await api.createDataBundle(payload);
      }
      setFormOpen(false);
      await load();
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function removeBundle(bundleId: string) {
    setError("");
    setBusyAction(`delete-bundle:${bundleId}`);
    try {
      await api.deleteDataBundle(bundleId);
      setPendingDeleteBundle(null);
      if (selected?.data_bundle_id === bundleId) {
        setSelected(null);
      }
      await load();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyAction("");
    }
  }

  return (
    <Page>
      <PageHeader
        title="数据"
        subtitle={`${rows.length} bundles · 第 ${page} 页`}
        actions={
          <>
            {selected && <IconButton icon={<ChevronLeft size={16} />} label="返回列表" onClick={() => setSelected(null)} />}
            <IconButton icon={<RefreshCw size={16} />} label="刷新" onClick={load} />
            <IconButton icon={<Plus size={16} />} label="新建" onClick={openCreate} primary />
          </>
        }
      />
      <LoadBanner state={state} error={error} />
      {!selected ? (
        <Panel title="数据包" icon={<Database size={17} />}>
          <table className="data-table data-bundle-table">
            <thead>
              <tr>
                <th>{displayText("Bundle ID")}</th>
                <th>{displayText("Scope")}</th>
                <th>{displayText("Type")}</th>
                <th>{displayText("Status")}</th>
                <th>{displayText("Files")}</th>
                <th>{displayText("Operations")}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((item) => (
                <tr
                  key={item.data_bundle_id}
                  onClick={() => setSelected(item)}
                >
                  <td className="mono">{item.data_bundle_id}</td>
                  <td>{item.scope}</td>
                  <td>{item.data_type}</td>
                  <td><Badge value={item.status} /></td>
                  <td>{item.files.length}</td>
                  <td className="row-actions">
                    <button className="icon-only" title="编辑" onClick={(event) => { event.stopPropagation(); openEdit(item); }}><MonitorCog size={15} /></button>
                    <button
                      className="icon-only danger"
                      title="删除"
                      onClick={(event) => { event.stopPropagation(); setPendingDeleteBundle(item); }}
                      disabled={busyAction === `delete-bundle:${item.data_bundle_id}`}
                    >
                      {busyAction === `delete-bundle:${item.data_bundle_id}` ? <Loader2 className="spin" size={15} /> : <Trash2 size={15} />}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <PaginationBar page={page} hasNext={hasNext} onPrev={() => setPage((current) => Math.max(1, current - 1))} onNext={() => setPage((current) => current + 1)} />
          {!rows.length && <EmptyState icon={<Database size={20} />} text="No data bundles" />}
                </Panel>
      ) : (
        <DetailPanel title="详情" icon={<Eye size={17} />}>
            <div className="spec-detail-stack">
              <section className="spec-summary">
                <div className="spec-summary-head">
                  <div>
                    <div className="spec-section-title">数据包摘要</div>
                    <div className="spec-summary-note">数据作用域和装载策略概览</div>
                  </div>
                  <Badge value={selected.status} />
                </div>
                <div className="spec-summary-grid">
                  <KeyValue label="Bundle ID" value={<span className="mono">{selected.data_bundle_id}</span>} />
                  <KeyValue label="Scope" value={selected.scope} />
                  <KeyValue label="Type" value={selected.data_type} />
                  <KeyValue label="Files" value={selected.files.length} />
                  <KeyValue label="Setup" value={String(selected.setup.strategy ?? "-")} />
                  <KeyValue label="Teardown" value={String(selected.teardown.strategy ?? "-")} />
                </div>
              </section>
              <details className="disclosure">
                <summary>原始数据包</summary>
                <JsonView data={selected} compact />
              </details>
            </div>
        </DetailPanel>
      )}
      <Modal open={Boolean(pendingDeleteBundle)} title="删除数据包" onClose={() => setPendingDeleteBundle(null)}>
        {pendingDeleteBundle && (
          <div className="modal-form">
            <div className="delete-confirm-body">
              <AlertTriangle size={20} />
              <div>
                <strong>确认删除 {pendingDeleteBundle.data_bundle_id}？</strong>
                <span>数据包 ID：<span className="mono">{pendingDeleteBundle.data_bundle_id}</span>。此操作不可撤销。</span>
              </div>
            </div>
            <FormActions>
              <IconButton icon={<X size={16} />} label="取消" onClick={() => setPendingDeleteBundle(null)} />
              <IconButton
                icon={busyAction === `delete-bundle:${pendingDeleteBundle.data_bundle_id}` ? <Loader2 className="spin" size={16} /> : <Trash2 size={16} />}
                label="确认删除"
                onClick={() => void removeBundle(pendingDeleteBundle.data_bundle_id)}
                disabled={Boolean(busyAction)}
                primary
              />
            </FormActions>
          </div>
        )}
      </Modal>
      <BundleModal editingBundleId={editingBundleId} form={form} open={formOpen} setForm={setForm} onClose={() => setFormOpen(false)} onSubmit={saveBundle} />
    </Page>
  );
}

function AccessControlPage() {
  const { pushToast } = useToast();
  const [config, setConfig] = useState<AccessControlRead | null>(null);
  const [form, setForm] = useState<AccessPrincipalUpdate>({ token: "", actor: "user:qa_lead", roles: ["qa_lead"], tenant_id: "default" });
  const [deleteToken, setDeleteToken] = useState("");
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setState("loading");
    setError("");
    try {
      const data = await api.getAccessControl();
      setConfig(data);
      setState("ready");
    } catch (err) {
      setError(errorMessage(err));
      setState("error");
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  async function savePrincipal(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError("");
    try {
      const updated = await api.upsertAccessPrincipal(form);
      setConfig(updated);
      setForm({ token: "", actor: "user:qa_lead", roles: ["qa_lead"], tenant_id: "default" });
      pushToast("用户/角色配置已保存，重启后静态 Bearer Token 生效", "success");
    } catch (err) {
      const message = errorMessage(err);
      setError(message);
      pushToast(message, "error");
    } finally {
      setSaving(false);
    }
  }

  async function removePrincipal(event: FormEvent) {
    event.preventDefault();
    if (!deleteToken.trim()) return;
    setSaving(true);
    setError("");
    try {
      const updated = await api.deleteAccessPrincipal(deleteToken.trim());
      setConfig(updated);
      setDeleteToken("");
      pushToast("Token 主体已删除，重启后生效", "success");
    } catch (err) {
      const message = errorMessage(err);
      setError(message);
      pushToast(message, "error");
    } finally {
      setSaving(false);
    }
  }

  function toggleRole(role: string) {
    setForm((current) => ({
      ...current,
      roles: current.roles.includes(role) ? current.roles.filter((item) => item !== role) : [...current.roles, role]
    }));
  }

  return (
    <Page>
      <PageHeader title="用户/角色管理" subtitle="管理静态 Bearer Token 与角色映射" actions={<IconButton icon={<RefreshCw size={16} />} label="刷新" onClick={() => void load()} />} />
      <LoadBanner state={state} error={error} />
      <section className="split-grid">
        <Panel title="已配置主体" icon={<ShieldCheck size={17} />}>
          <table className="data-table compact-table access-table">
            <thead><tr><th>Token</th><th>Actor</th><th>Roles</th><th>Tenant</th></tr></thead>
            <tbody>{config?.principals.map((item) => (
              <tr key={`${item.token_hint}-${item.actor}`}>
                <td className="mono">{item.token_hint}</td><td>{item.actor}</td><td>{item.roles.join(", ")}</td><td>{item.tenant_id}</td>
              </tr>
            ))}</tbody>
          </table>
          {!config?.principals.length && <EmptyState icon={<ShieldCheck size={20} />} text="No selection" />}
        </Panel>
        <DetailPanel title="新增 / 更新主体" icon={<KeyRound size={17} />}>
          <form className="stack" onSubmit={(event) => void savePrincipal(event)}>
            <Input label="Bearer Token" value={form.token} onChange={(value) => setForm({ ...form, token: value })} required />
            <Input label="Actor" value={form.actor} onChange={(value) => setForm({ ...form, actor: value })} required />
            <Input label="Tenant" value={form.tenant_id} onChange={(value) => setForm({ ...form, tenant_id: value })} />
            <div className="check-grid">
              {config?.roles.map((role) => (
                <label className="check-row" key={role.role}>
                  <input type="checkbox" checked={form.roles.includes(role.role)} onChange={() => toggleRole(role.role)} />
                  <span>{role.role}</span>
                </label>
              ))}
            </div>
            <div className="load-banner warning project-time-note"><AlertTriangle size={16} /><span>静态 Token 映射会写入配置文件，后端重启后鉴权中间件完全生效。</span></div>
            <IconButton icon={saving ? <Loader2 className="spin" size={16} /> : <Save size={16} />} label="保存主体" type="submit" disabled={saving} primary />
          </form>
          <form className="stack" onSubmit={(event) => void removePrincipal(event)}>
            <Input label="删除 Token" value={deleteToken} onChange={setDeleteToken} />
            <IconButton icon={saving ? <Loader2 className="spin" size={16} /> : <Trash2 size={16} />} label="删除主体" type="submit" disabled={saving || !deleteToken.trim()} />
          </form>
        </DetailPanel>
      </section>
    </Page>
  );
}

function GenerationTemplatesPage() {
  const { pushToast } = useToast();
  const [rows, setRows] = useState<GenerationTemplateRead[]>([]);
  const [selected, setSelected] = useState<GenerationTemplateRead | null>(null);
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState({ name: "", template_type: "prompt", status: "draft", content: "", notes: "" });
  const [versionContent, setVersionContent] = useState("");

  const load = useCallback(async () => {
    setState("loading"); setError("");
    try {
      const data = await api.listGenerationTemplates();
      setRows(data);
      setSelected((current) => data.find((item) => item.template_id === current?.template_id) ?? null);
      setState("ready");
    } catch (err) { setError(errorMessage(err)); setState("error"); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  async function createTemplate(event: FormEvent) {
    event.preventDefault(); setSaving(true); setError("");
    try {
      const created = await api.createGenerationTemplate(form);
      setSelected(created); setForm({ name: "", template_type: "prompt", status: "draft", content: "", notes: "" });
      pushToast("生成模板已创建", "success"); await load();
    } catch (err) { const message = errorMessage(err); setError(message); pushToast(message, "error"); }
    finally { setSaving(false); }
  }

  async function createVersion(event: FormEvent) {
    event.preventDefault(); if (!selected) return; setSaving(true); setError("");
    try {
      const created = await api.createGenerationTemplateVersion(selected.template_id, { content: versionContent, notes: `基于 v${selected.version}`, status: "draft" });
      setSelected(created); setVersionContent(""); pushToast("模板新版本已创建", "success"); await load();
    } catch (err) { const message = errorMessage(err); setError(message); pushToast(message, "error"); }
    finally { setSaving(false); }
  }

  return (
    <Page>
      <PageHeader title="生成模板管理" subtitle={`${rows.length} templates`} actions={<IconButton icon={<RefreshCw size={16} />} label="刷新" onClick={() => void load()} />} />
      <LoadBanner state={state} error={error} />
      <section className="content-grid">
        <Panel title="模板列表" icon={<FileText size={17} />}>
          <table className="data-table compact-table template-table">
            <thead><tr><th>ID</th><th>类型</th><th>版本</th><th>状态</th><th>名称</th></tr></thead>
            <tbody>{rows.map((item) => <tr key={`${item.template_id}-${item.version}`} onClick={() => { setSelected(item); setVersionContent(item.content); }}><td className="mono">{item.template_id}</td><td>{item.template_type}</td><td>v{item.version}</td><td><Badge value={item.status} /></td><td>{item.name}</td></tr>)}</tbody>
          </table>
          {!rows.length && <EmptyState icon={<FileText size={20} />} text="No selection" />}
        </Panel>
        <DetailPanel title={selected ? "模板详情" : "新建模板"} icon={<FileText size={17} />}>
          {selected ? <form className="stack" onSubmit={(event) => void createVersion(event)}>
            <KeyValue label="Template" value={<span className="mono">{selected.template_id}</span>} />
            <KeyValue label="Type" value={selected.template_type} />
            <KeyValue label="Version" value={`v${selected.version}`} />
            <textarea className="json-editor template-editor" value={versionContent} onChange={(event) => setVersionContent(event.currentTarget.value)} />
            <IconButton icon={saving ? <Loader2 className="spin" size={16} /> : <Save size={16} />} label="保存为新版本" type="submit" disabled={saving} primary />
          </form> : <form className="stack" onSubmit={(event) => void createTemplate(event)}>
            <Input label="名称" value={form.name} onChange={(value) => setForm({ ...form, name: value })} required />
            <Select label="类型" value={form.template_type} onChange={(value) => setForm({ ...form, template_type: value })} options={["prompt", "agent", "skill", "excel"]} />
            <Select label="状态" value={form.status} onChange={(value) => setForm({ ...form, status: value })} options={["draft", "active", "archived"]} />
            <textarea className="json-editor template-editor" value={form.content} onChange={(event) => setForm({ ...form, content: event.currentTarget.value })} />
            <IconButton icon={saving ? <Loader2 className="spin" size={16} /> : <Save size={16} />} label="创建模板" type="submit" disabled={saving} primary />
          </form>}
        </DetailPanel>
      </section>
    </Page>
  );
}

function RequirementLineagePage() {
  const [searchParams] = useSearchParams();
  const sourceIdParam = searchParams.get("source_id") ?? "";
  const [sources, setSources] = useState<RequirementSourceRead[]>([]);
  const [selectedSourceId, setSelectedSourceId] = useState("");
  const [lineage, setLineage] = useState<RequirementLineageRead | null>(null);
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState("");

  const loadSources = useCallback(async () => {
    const data = await api.listRequirementSources({ limit: 200 });
    setSources(data);
    setSelectedSourceId((current) => current || sourceIdParam || data[0]?.source_id || "");
  }, [sourceIdParam]);
  useEffect(() => { void loadSources(); }, [loadSources]);

  useEffect(() => {
    if (sourceIdParam) setSelectedSourceId(sourceIdParam);
  }, [sourceIdParam]);

  const loadLineage = useCallback(async () => {
    if (!selectedSourceId) return;
    setState("loading"); setError("");
    try { setLineage(await api.getRequirementLineage(selectedSourceId)); setState("ready"); }
    catch (err) { setError(errorMessage(err)); setState("error"); }
  }, [selectedSourceId]);
  useEffect(() => { void loadLineage(); }, [loadLineage]);

  return <Page>
    <PageHeader title="需求-用例-执行链路图" subtitle="从需求文档追踪功能用例、执行规格和运行结果" actions={<IconButton icon={<RefreshCw size={16} />} label="刷新" onClick={() => void loadLineage()} />} />
    <Toolbar className="filter-toolbar"><Select value={selectedSourceId} onChange={setSelectedSourceId} options={sources.map((item) => item.source_id)} placeholder="选择需求" /></Toolbar>
    <LoadBanner state={state} error={error} />
    {lineage && <div className="lineage-board">
      <LineageColumn title="需求" rows={[lineage.source]} idKey="source_id" />
      <LineageColumn title="生成记录" rows={lineage.generation_runs} idKey="generation_id" />
      <LineageColumn title="功能用例" rows={lineage.functional_cases} idKey="functional_case_id" />
      <LineageColumn title="执行规格" rows={lineage.executable_specs} idKey="spec_id" />
      <LineageColumn title="执行结果" rows={lineage.execution_runs} idKey="run_id" />
    </div>}
  </Page>;
}

function LineageColumn({ title, rows, idKey }: { title: string; rows: Array<Record<string, unknown>>; idKey: string }) {
  return <Panel title={title} icon={<GitMerge size={17} />}>
    <div className="lineage-column-body">
      {rows.map((row) => <div className="lineage-card" key={String(row[idKey])}>
        <strong className="mono">{String(row[idKey] ?? "-")}</strong>
        <span>{String(row.title ?? row.status ?? row.mode ?? row.executor ?? "-")}</span>
        {row.created_at ? <small>{formatDate(String(row.created_at))}</small> : null}
      </div>)}
      {!rows.length && <EmptyState icon={<GitMerge size={20} />} text="No selection" />}
    </div>
  </Panel>;
}

function EnvironmentHealthPage() {
  const { pushToast } = useToast();
  const [result, setResult] = useState<EnvironmentHealthRead | null>(null);
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState("");

  async function runChecks() {
    setState("loading"); setError("");
    try {
      const data = await api.runEnvironmentHealthChecks();
      setResult(data); setState("ready"); pushToast(`健康检查完成：${displayText(data.status)}`, data.status === "error" ? "error" : "success");
    } catch (err) { const message = errorMessage(err); setError(message); setState("error"); pushToast(message, "error"); }
  }

  return <Page>
    <PageHeader title="执行环境健康检查" subtitle="Hercules、Appium、API 执行器、数据库、LLM 一键检测" actions={<IconButton icon={state === "loading" ? <Loader2 className="spin" size={16} /> : <MonitorCog size={16} />} label="开始检测" onClick={() => void runChecks()} primary />} />
    <LoadBanner state={state} error={error} />
    {result && <Panel title="检测结果" icon={<MonitorCog size={17} />}>
      <table className="data-table compact-table health-table"><thead><tr><th>组件</th><th>状态</th><th>说明</th><th>时间</th></tr></thead><tbody>{result.checks.map((check) => <tr key={check.component}><td>{check.component}</td><td><Badge value={check.status} /></td><td>{check.detail}</td><td>{formatDate(check.checked_at)}</td></tr>)}</tbody></table>
    </Panel>}
  </Page>;
}


function ProjectTimePage() {
  const { pushToast } = useToast();
  const [config, setConfig] = useState<LlmConfigRead | null>(null);
  const [fixedNow, setFixedNow] = useState("");
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setState("loading");
    setError("");
    try {
      const data = await api.getLlmConfig();
      setConfig(data);
      setFixedNow(data.project_time.fixed_now ?? "");
      setState("ready");
    } catch (err) {
      setError(errorMessage(err));
      setState("error");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function saveProjectTime(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError("");
    try {
      const updated = await api.updateLlmConfig({ project_fixed_now: fixedNow.trim() || null });
      setConfig(updated);
      setFixedNow(updated.project_time.fixed_now ?? "");
      setState("ready");
      pushToast("项目时间已保存，后端当前进程已立即生效", "success");
    } catch (err) {
      const message = errorMessage(err);
      setError(message);
      setState("error");
      pushToast(message, "error");
    } finally {
      setSaving(false);
    }
  }

  async function clearProjectTime() {
    setSaving(true);
    setError("");
    try {
      const updated = await api.updateLlmConfig({ clear_project_fixed_now: true });
      setConfig(updated);
      setFixedNow("");
      setState("ready");
      pushToast("已恢复为实时项目时间", "success");
    } catch (err) {
      const message = errorMessage(err);
      setError(message);
      setState("error");
      pushToast(message, "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Page>
      <PageHeader
        title="项目时间配置"
        subtitle="只影响项目后端时间，不修改电脑系统时间"
        actions={<IconButton icon={<RefreshCw size={16} />} label="刷新" onClick={() => void load()} />}
      />
      <LoadBanner state={state} error={error} />
      <section className="split-grid">
        <Panel title="当前生效时间" icon={<Clock3 size={17} />}>
          <div className="runtime-panel project-time-panel">
            <div className="runtime-card">
              <div className="runtime-card-head">
                <span>项目时间模式</span>
                <Badge value={config?.project_time.mode ?? "unknown"} />
              </div>
              <KeyValue label="生效时间" value={formatFullDateTime(config?.project_time.effective_now)} />
              <KeyValue label="固定时间" value={config?.project_time.fixed_now ? <span className="mono">{config.project_time.fixed_now}</span> : "未设置"} />
              <KeyValue label="时区" value={config?.project_time.timezone ?? "UTC"} />
            </div>
            <div className="runtime-card">
              <div className="runtime-card-head">
                <span>配置文件</span>
                <Badge value="configured" />
              </div>
              <KeyValue label="路径" value={<span className="mono">{config?.secrets_env_path ?? "-"}</span>} />
              <KeyValue label="变量" value={<span className="mono">PROJECT_FIXED_NOW</span>} />
              <KeyValue label="说明" value="保存后立即影响新建数据、任务时间戳和项目内 now()" />
            </div>
          </div>
        </Panel>
        <DetailPanel title="设置固定项目时间" icon={<Clock3 size={17} />}>
          <form className="stack" onSubmit={(event) => void saveProjectTime(event)}>
            <Input
              label="PROJECT_FIXED_NOW"
              value={fixedNow}
              onChange={setFixedNow}
              placeholder="2026-07-08T07:00:00+08:00"
            />
            <div className="load-banner warning project-time-note">
              <AlertTriangle size={16} />
              <span>请输入 ISO-8601 时间，例如 2026-07-08T07:00:00+08:00；留空保存等同于恢复实时项目时间。</span>
            </div>
            <div className="form-actions">
              <IconButton
                icon={saving ? <Loader2 className="spin" size={16} /> : <Save size={16} />}
                label="保存项目时间"
                type="submit"
                disabled={saving}
                primary
              />
              <IconButton
                icon={saving ? <Loader2 className="spin" size={16} /> : <X size={16} />}
                label="清除固定时间"
                onClick={() => void clearProjectTime()}
                disabled={saving || !config?.project_time.fixed_now}
              />
            </div>
          </form>
        </DetailPanel>
      </section>
    </Page>
  );
}

type LlmConfigForm = {
  testcaseAgentPath: string;
  testcaseSkillPath: string;
  testcaseBaseUrl: string;
  testcaseModel: string;
  testcaseApiKey: string;
  testcaseClearApiKey: boolean;
  testcaseTemperature: string;
  testcaseTimeoutSeconds: string;
  herculesBaseUrl: string;
  herculesModel: string;
  herculesApiType: string;
  herculesApiKey: string;
  herculesClearApiKey: boolean;
  herculesTemperature: string;
};

type LlmConfigSection = "paths" | "testcase" | "hercules";

function LlmConfigPage() {
  const { pushToast } = useToast();
  const [config, setConfig] = useState<LlmConfigRead | null>(null);
  const [form, setForm] = useState<LlmConfigForm>(defaultLlmConfigForm());
  const [selected, setSelected] = useState<LlmConfigSection | null>(null);
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setState("loading");
    setError("");
    try {
      const data = await api.getLlmConfig();
      setConfig(data);
      setForm(llmConfigToForm(data));
      setState("ready");
    } catch (err) {
      setError(errorMessage(err));
      setState("error");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function saveConfig(event: FormEvent) {
    event.preventDefault();
    if (!selected) return;
    setSaving(true);
    setError("");
    setNotice("");
    try {
      const updated = await api.updateLlmConfig(llmConfigPayload(form, selected));
      setConfig(updated);
      setForm(llmConfigToForm(updated));
      setNotice(`${llmConfigSectionTitle(selected)} 已保存，当前后端进程已立即生效`);
      pushToast(`${llmConfigSectionTitle(selected)} 已保存`, "success");
      setState("ready");
    } catch (err) {
      const message = errorMessage(err);
      setError(message);
      setState("error");
      pushToast(message, "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Page>
      <PageHeader
        title="LLM 配置"
        subtitle="测试用例生成与修复分析模型配置"
        actions={
          <>
            {selected && <IconButton icon={<ChevronLeft size={16} />} label="返回列表" onClick={() => setSelected(null)} />}
            <IconButton icon={<RefreshCw size={16} />} label="刷新" onClick={() => void load()} />
          </>
        }
      />
      <LoadBanner state={state} error={error} />
      {notice && <NoticeBanner text={notice} />}
      {!selected ? (
        <Panel title="配置列表" icon={<KeyRound size={17} />}>
          {config ? (
            <>
              <table className="data-table llm-config-table">
                <thead>
                  <tr>
                    <th>{displayText("配置项")}</th>
                    <th>{displayText("状态")}</th>
                    <th>{displayText("模型 / 路径")}</th>
                    <th>{displayText("说明")}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr onClick={() => setSelected("paths")}>
                    <td>测试用例生成 Agent / Skill</td>
                    <td><Badge value="configured" /></td>
                    <td className="mono">{config.testcase_generation.agent_path ?? "-"}</td>
                    <td>Agent Path 与 Skill Path</td>
                  </tr>
                  <tr onClick={() => setSelected("testcase")}>
                    <td>测试用例生成 LLM</td>
                    <td>{config.testcase_llm.api_key_configured ? <Badge value="configured" /> : <Badge value="missing" />}</td>
                    <td>{config.testcase_llm.model ?? "-"}</td>
                    <td>{config.testcase_llm.base_url ?? "-"}</td>
                  </tr>
                  <tr onClick={() => setSelected("hercules")}>
                    <td>Hercules / 修复分析 LLM</td>
                    <td>{config.hercules_llm.api_key_configured ? <Badge value="configured" /> : <Badge value="missing" />}</td>
                    <td>{config.hercules_llm.model ?? "-"}</td>
                    <td>{config.hercules_llm.base_url ?? "-"}</td>
                  </tr>
                  <tr>
                    <td>项目时间</td>
                    <td><Badge value={config.project_time.mode} /></td>
                    <td className="mono">{config.project_time.fixed_now ?? "system"}</td>
                    <td><Link to="/project-time">进入项目时间配置</Link></td>
                  </tr>
                </tbody>
              </table>
              <section className="llm-runtime-panel">
                <div className="llm-runtime-head">
                  <div>
                    <div className="spec-section-title">生成模式</div>
                    <div className="spec-summary-note">非 stub 才会调用真实模型生成用例</div>
                  </div>
                  <Badge value={config.testcase_generation.generation_mode} />
                </div>
                <div className="llm-runtime-grid">
                  <KeyValue label="配置文件" value={<span className="mono">{config.secrets_env_path}</span>} />
                  <KeyValue label="生效方式" value="保存后立即生效，重启后从配置文件读取" />
                </div>
                <div className={`runtime-check ${config.testcase_generation.generation_mode === "deterministic_stub" ? "warn" : "ok"}`}>
                  {config.testcase_generation.generation_mode === "deterministic_stub" ? <AlertTriangle size={16} /> : <CheckCircle2 size={16} />}
                  <div>
                    <strong>{config.testcase_generation.generation_mode === "deterministic_stub" ? "当前仍在本地 stub 模式" : "测试用例生成已连接 LLM"}</strong>
                    <span>{config.testcase_generation.model ?? "-"}</span>
                  </div>
                </div>
              </section>
            </>
          ) : <EmptyState icon={<KeyRound size={20} />} text="No runtime status" />}
        </Panel>
      ) : (
        <DetailPanel title={llmConfigSectionTitle(selected)} icon={<KeyRound size={17} />}>
          <form className="modal-form llm-config-form" onSubmit={(event) => void saveConfig(event)}>
            {selected === "paths" && (
              <>
                <section className="spec-summary">
                  <div className="spec-summary-head">
                    <div>
                      <div className="spec-section-title">测试用例生成 Agent / Skill</div>
                      <div className="spec-summary-note">仅保存路径配置，不会改动 LLM Key 或模型</div>
                    </div>
                    <Badge value="paths" />
                  </div>
                </section>
                <Input
                  label="Agent Path"
                  value={form.testcaseAgentPath}
                  onChange={(value) => setForm({ ...form, testcaseAgentPath: value })}
                  placeholder="~/.claude/agents/testcase-agent.md"
                  required
                />
                <Input
                  label="Skill Path"
                  value={form.testcaseSkillPath}
                  onChange={(value) => setForm({ ...form, testcaseSkillPath: value })}
                  placeholder="~/.claude/agents/function-case.md"
                  required
                />
              </>
            )}
            {selected === "testcase" && (
              <>
                <section className="spec-summary">
                  <div className="spec-summary-head">
                    <div>
                      <div className="spec-section-title">测试用例生成 LLM</div>
                      <div className="spec-summary-note">仅保存测试用例生成模型配置</div>
                    </div>
                    {config?.testcase_llm.api_key_configured ? <Badge value="configured" /> : <Badge value="missing" />}
                  </div>
                </section>
                <Input
                  label="Base URL"
                  value={form.testcaseBaseUrl}
                  onChange={(value) => setForm({ ...form, testcaseBaseUrl: value })}
                  placeholder="https://api.deepseek.com"
                  required
                />
                <Input
                  label="模型"
                  value={form.testcaseModel}
                  onChange={(value) => setForm({ ...form, testcaseModel: value })}
                  placeholder="deepseek-v4-flash"
                  required
                />
                <Input
                  label="API Key"
                  type="password"
                  value={form.testcaseApiKey}
                  onChange={(value) => setForm({ ...form, testcaseApiKey: value, testcaseClearApiKey: false })}
                  placeholder={config?.testcase_llm.api_key_configured ? "留空表示不修改" : "粘贴新的 API Key"}
                  disabled={form.testcaseClearApiKey}
                />
                <Input
                  label="温度"
                  type="number"
                  value={form.testcaseTemperature}
                  onChange={(value) => setForm({ ...form, testcaseTemperature: value })}
                  placeholder="0.1"
                />
                <Input
                  label="超时秒数"
                  type="number"
                  value={form.testcaseTimeoutSeconds}
                  onChange={(value) => setForm({ ...form, testcaseTimeoutSeconds: value })}
                  placeholder="120"
                />
                <Toggle
                  label="清空测试用例生成 API Key"
                  checked={form.testcaseClearApiKey}
                  onChange={(value) => setForm({ ...form, testcaseClearApiKey: value, testcaseApiKey: value ? "" : form.testcaseApiKey })}
                />
              </>
            )}
            {selected === "hercules" && (
              <>
                <section className="spec-summary">
                  <div className="spec-summary-head">
                    <div>
                      <div className="spec-section-title">Hercules / 修复分析 LLM</div>
                      <div className="spec-summary-note">仅保存 Hercules 与修复分析模型配置</div>
                    </div>
                    {config?.hercules_llm.api_key_configured ? <Badge value="configured" /> : <Badge value="missing" />}
                  </div>
                </section>
                <Input
                  label="Base URL"
                  value={form.herculesBaseUrl}
                  onChange={(value) => setForm({ ...form, herculesBaseUrl: value })}
                  placeholder="https://api.deepseek.com"
                />
                <Input
                  label="模型"
                  value={form.herculesModel}
                  onChange={(value) => setForm({ ...form, herculesModel: value })}
                  placeholder="gpt-4o 或 deepseek-chat"
                />
                <Select
                  label="API Type"
                  value={form.herculesApiType}
                  onChange={(value) => setForm({ ...form, herculesApiType: value })}
                  options={["openai", "azure", "deepseek"]}
                  placeholder="请选择"
                />
                <Input
                  label="API Key"
                  type="password"
                  value={form.herculesApiKey}
                  onChange={(value) => setForm({ ...form, herculesApiKey: value, herculesClearApiKey: false })}
                  placeholder={config?.hercules_llm.api_key_configured ? "留空表示不修改" : "粘贴新的 API Key"}
                  disabled={form.herculesClearApiKey}
                />
                <Input
                  label="温度"
                  type="number"
                  value={form.herculesTemperature}
                  onChange={(value) => setForm({ ...form, herculesTemperature: value })}
                  placeholder="0.1"
                />
                <Toggle
                  label="清空 Hercules API Key"
                  checked={form.herculesClearApiKey}
                  onChange={(value) => setForm({ ...form, herculesClearApiKey: value, herculesApiKey: value ? "" : form.herculesApiKey })}
                />
              </>
            )}
            <FormActions wide>
              <IconButton icon={<Save size={16} />} label={saving ? "保存中" : "保存"} type="submit" primary disabled={saving} />
            </FormActions>
            {config && (
              <details className="disclosure">
                <summary>运行配置摘要</summary>
                <JsonView data={config} compact />
              </details>
            )}
          </form>
        </DetailPanel>
      )}
    </Page>
  );
}

function CodeRepositoriesPage() {
  const [rows, setRows] = useState<CodeRepositoryRead[]>([]);
  const [selected, setSelected] = useState<CodeRepositoryRead | null>(null);
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [filters, setFilters] = useState({ provider: "", status: "" });
  const [formOpen, setFormOpen] = useState(false);
  const [editingRepositoryId, setEditingRepositoryId] = useState<string | null>(null);
  const [form, setForm] = useState(defaultCodeRepositoryForm());
  const [pendingDeleteRepository, setPendingDeleteRepository] = useState<CodeRepositoryRead | null>(null);
  const [busyAction, setBusyAction] = useState("");

  const load = useCallback(async () => {
    setState("loading");
    setError("");
    try {
      const data = await api.listCodeRepositories({ ...filters, limit: 500 });
      setRows(data);
      setSelected((current) => rowsStillContain(data, current, "repo_id"));
      setState("ready");
    } catch (err) {
      setError(errorMessage(err));
      setState("error");
    }
  }, [filters]);

  useEffect(() => {
    void load();
  }, [load]);

  function openCreate() {
    setEditingRepositoryId(null);
    setForm(defaultCodeRepositoryForm());
    setFormOpen(true);
  }

  function openEdit(item: CodeRepositoryRead) {
    setEditingRepositoryId(item.repo_id);
    setForm({
      name: item.name,
      provider: item.provider,
      default_branch: item.default_branch,
      local_path: item.local_path ?? "",
      remote_url: item.remote_url ?? "",
      auth_secret_ref: item.auth_secret_ref ?? "",
      status: item.status,
      metadata: JSON.stringify(item.metadata ?? {}, null, 2)
    });
    setFormOpen(true);
  }

  async function saveRepository(event: FormEvent) {
    event.preventDefault();
    setError("");
    setNotice("");
    try {
      const payload = codeRepositoryPayload(form, Boolean(editingRepositoryId));
      const saved = editingRepositoryId
        ? await api.updateCodeRepository(editingRepositoryId, payload)
        : await api.createCodeRepository(payload);
      setFormOpen(false);
      setNotice(`${saved.repo_id} ${editingRepositoryId ? "已更新" : "已创建"}`);
      await load();
      setSelected(saved);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function removeRepository(repoId: string) {
    setError("");
    setNotice("");
    setBusyAction(`delete-repository:${repoId}`);
    try {
      const removed = await api.deleteCodeRepository(repoId);
      setPendingDeleteRepository(null);
      setNotice(`${removed.repo_id} 已删除`);
      if (selected?.repo_id === repoId) {
        setSelected(null);
      }
      await load();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyAction("");
    }
  }

  return (
    <Page>
      <PageHeader
        title="代码仓库"
        subtitle={`${rows.length} repositories`}
        actions={
          <>
            {selected && <IconButton icon={<ChevronLeft size={16} />} label="返回列表" onClick={() => setSelected(null)} />}
            <IconButton icon={<RefreshCw size={16} />} label="刷新" onClick={load} />
            <IconButton icon={<Plus size={16} />} label="新建" onClick={openCreate} primary />
          </>
        }
      />
      <Toolbar className="filter-toolbar">
        <Select
          value={filters.provider}
          onChange={(value) => setFilters({ ...filters, provider: value })}
          options={codeRepositoryProviders}
          placeholder="服务提供方"
        />
        <Select
          value={filters.status}
          onChange={(value) => setFilters({ ...filters, status: value })}
          options={codeRepositoryStatuses}
          placeholder="状态"
        />
      </Toolbar>
      <LoadBanner state={state} error={error} />
      {notice && <NoticeBanner text={notice} />}
      {!selected ? (
        <Panel title="仓库列表" icon={<GitMerge size={17} />}>
          <table className="data-table code-repository-table">
            <thead>
              <tr>
                <th>{displayText("Repo ID")}</th>
                <th>{displayText("Name")}</th>
                <th>{displayText("Provider")}</th>
                <th>{displayText("Status")}</th>
                <th>{displayText("Branch")}</th>
                <th>{displayText("Operations")}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((item) => (
                <tr key={item.repo_id} onClick={() => setSelected(item)}>
                  <td className="mono">{item.repo_id}</td>
                  <td>{item.name}</td>
                  <td>{item.provider}</td>
                  <td><Badge value={item.status} /></td>
                  <td className="mono">{item.default_branch}</td>
                  <td className="row-actions">
                    <button className="icon-only" title="编辑" onClick={(event) => { event.stopPropagation(); openEdit(item); }}><MonitorCog size={15} /></button>
                    <button
                      className="icon-only danger"
                      title="删除"
                      onClick={(event) => { event.stopPropagation(); setPendingDeleteRepository(item); }}
                      disabled={busyAction === `delete-repository:${item.repo_id}`}
                    >
                      {busyAction === `delete-repository:${item.repo_id}` ? <Loader2 className="spin" size={15} /> : <Trash2 size={15} />}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!rows.length && <EmptyState icon={<GitMerge size={20} />} text="No repositories" />}
                </Panel>
      ) : (
        <DetailPanel title="仓库详情" icon={<Eye size={17} />}>
            <div className="spec-detail-stack">
              <section className="spec-summary">
                <div className="spec-summary-head">
                  <div>
                    <div className="spec-section-title">仓库摘要</div>
                    <div className="spec-summary-note">代码修复和 PR/MR provider 配置</div>
                  </div>
                  <Badge value={selected.status} />
                </div>
                <div className="spec-summary-grid">
                  <KeyValue label="Repo ID" value={<span className="mono">{selected.repo_id}</span>} />
                  <KeyValue label="Provider" value={selected.provider} />
                  <KeyValue label="Branch" value={<span className="mono">{selected.default_branch}</span>} />
                  <KeyValue label="Secret Ref" value={secretRefDisplay(selected.auth_secret_ref)} />
                  <KeyValue label="Local Path" value={selected.local_path ?? "-"} />
                  <KeyValue
                    label="Remote URL"
                    value={(
                      <span className="inline-stack">
                        <span className="mono">{selected.remote_url_display ?? selected.remote_url ?? "-"}</span>
                        {selected.remote_url_redacted && <Badge value="redacted" />}
                      </span>
                    )}
                  />
                </div>
              </section>
              <details className="disclosure">
                <summary>元数据</summary>
                <JsonView data={selected.metadata} compact />
              </details>
            </div>
        </DetailPanel>
      )}
      <Modal open={Boolean(pendingDeleteRepository)} title="删除代码仓库" onClose={() => setPendingDeleteRepository(null)}>
        {pendingDeleteRepository && (
          <div className="modal-form">
            <div className="delete-confirm-body">
              <AlertTriangle size={20} />
              <div>
                <strong>确认删除 {pendingDeleteRepository.name}？</strong>
                <span>仓库 ID：<span className="mono">{pendingDeleteRepository.repo_id}</span>。此操作不可撤销。</span>
              </div>
            </div>
            <FormActions>
              <IconButton icon={<X size={16} />} label="取消" onClick={() => setPendingDeleteRepository(null)} />
              <IconButton
                icon={busyAction === `delete-repository:${pendingDeleteRepository.repo_id}` ? <Loader2 className="spin" size={16} /> : <Trash2 size={16} />}
                label="确认删除"
                onClick={() => void removeRepository(pendingDeleteRepository.repo_id)}
                disabled={Boolean(busyAction)}
                primary
              />
            </FormActions>
          </div>
        )}
      </Modal>
      <Modal open={formOpen} title={editingRepositoryId ? "编辑代码仓库" : "新建代码仓库"} onClose={() => setFormOpen(false)} wide>
        <form className="modal-form" onSubmit={saveRepository}>
          {editingRepositoryId ? (
            <KeyValue label="Repo ID" value={<span className="mono">{editingRepositoryId}</span>} />
          ) : null}
          <Input label="Name" value={form.name} onChange={(value) => setForm({ ...form, name: value })} required />
          <Select label="Provider" value={form.provider} onChange={(value) => setForm({ ...form, provider: value })} options={codeRepositoryProviders} />
          <Select label="Status" value={form.status} onChange={(value) => setForm({ ...form, status: value })} options={codeRepositoryStatuses} />
          <Input label="Default Branch" value={form.default_branch} onChange={(value) => setForm({ ...form, default_branch: value })} required />
          <Input label="Local Path" value={form.local_path} onChange={(value) => setForm({ ...form, local_path: value })} />
          <Input label="Remote URL" value={form.remote_url} onChange={(value) => setForm({ ...form, remote_url: value })} />
          <Input label="Auth Secret Ref" value={form.auth_secret_ref} onChange={(value) => setForm({ ...form, auth_secret_ref: value })} />
          <label className="field wide-field">
            <span>元数据 JSON</span>
            <textarea className="json-editor small" value={form.metadata} onChange={(event) => setForm({ ...form, metadata: event.currentTarget.value })} />
          </label>
          <FormActions wide>
            <IconButton icon={<X size={16} />} label="取消" onClick={() => setFormOpen(false)} />
            <IconButton icon={<Save size={16} />} label="保存" type="submit" primary />
          </FormActions>
        </form>
      </Modal>
    </Page>
  );
}

function CiIntegrationsPage() {
  const [rows, setRows] = useState<CiCdIntegrationRead[]>([]);
  const [suites, setSuites] = useState<TestSuiteRead[]>([]);
  const [repositories, setRepositories] = useState<CodeRepositoryRead[]>([]);
  const [selected, setSelected] = useState<CiCdIntegrationRead | null>(null);
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busyAction, setBusyAction] = useState("");
  const [pendingDeleteIntegration, setPendingDeleteIntegration] = useState<CiCdIntegrationRead | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [editingIntegrationId, setEditingIntegrationId] = useState<string | null>(null);
  const [form, setForm] = useState(defaultCiIntegrationForm());
  const [dispatchCommitSha, setDispatchCommitSha] = useState("");
  const [dispatchResult, setDispatchResult] = useState<ExecutionRunBatchCreateResult | null>(null);
  const selectedRepository = useMemo(() => (
    selected ? repositories.find((item) => item.repo_id === selected.repository_id) ?? null : null
  ), [repositories, selected?.repository_id]);
  const selectedSuite = useMemo(() => (
    selected ? suites.find((item) => item.suite_id === selected.suite_id) ?? null : null
  ), [suites, selected?.suite_id]);
  const selectedGates = useMemo(() => readCiIntegrationGates(selected?.gates), [selected?.gates]);
  const selectedReporting = useMemo(() => readCiIntegrationReporting(selected?.reporting), [selected?.reporting]);
  const selectedRequiredArtifacts = useMemo(() => (
    [
      selectedReporting.junitArtifact ? "junit_xml" : null,
      selectedReporting.htmlReport ? "html_report" : null,
      selectedReporting.evidenceManifest ? "evidence_manifest" : null
    ].filter((item): item is string => Boolean(item))
  ), [selectedReporting]);
  const formGates = useMemo(() => readCiIntegrationGates(parseJsonObjectText(form.gates)), [form.gates]);
  const formReporting = useMemo(() => readCiIntegrationReporting(parseJsonObjectText(form.reporting)), [form.reporting]);

  const load = useCallback(async () => {
    setState("loading");
    setError("");
    try {
      const [data, suiteRows, repositoryRows] = await Promise.all([
        api.listCiIntegrations(),
        api.listTestSuites({ limit: 500 }),
        api.listCodeRepositories({ limit: 500 })
      ]);
      setRows(data);
      setSuites(suiteRows);
      setRepositories(repositoryRows);
      setSelected((current) => rowsStillContain(data, current, "integration_id"));
      setState("ready");
    } catch (err) {
      setError(errorMessage(err));
      setState("error");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    setDispatchCommitSha("");
    setDispatchResult(null);
  }, [selected?.integration_id]);

  function openCreate() {
    setEditingIntegrationId(null);
    setForm(defaultCiIntegrationForm());
    setFormOpen(true);
  }

  function openEdit(item: CiCdIntegrationRead) {
    setEditingIntegrationId(item.integration_id);
    setForm({
      provider: item.provider,
      trigger: item.trigger,
      suite_id: item.suite_id,
      repository_id: item.repository_id ?? "",
      status_context: item.status_context ?? "ai-test-platform/gate",
      gates: JSON.stringify(item.gates ?? {}, null, 2),
      reporting: JSON.stringify(item.reporting ?? {}, null, 2)
    });
    setFormOpen(true);
  }

  async function saveIntegration(event: FormEvent) {
    event.preventDefault();
    setError("");
    setNotice("");
    try {
      if (!form.suite_id.trim()) {
        throw new Error("必须选择套件");
      }
      if (formReporting.statusCheck && !form.repository_id.trim()) {
        throw new Error("启用状态检查时必须选择代码仓库");
      }
      const payload = ciIntegrationPayload(form, Boolean(editingIntegrationId));
      const saved = editingIntegrationId
        ? await api.updateCiIntegration(editingIntegrationId, payload)
        : await api.createCiIntegration(payload);
      setFormOpen(false);
      setNotice(`${saved.integration_id} ${editingIntegrationId ? "已更新" : "已创建"}`);
      setDispatchResult(null);
      await load();
      setSelected(saved);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function removeIntegration(integrationId: string) {
    setError("");
    setNotice("");
    setBusyAction(`delete-integration:${integrationId}`);
    try {
      const removed = await api.deleteCiIntegration(integrationId);
      setPendingDeleteIntegration(null);
      setNotice(`${removed.integration_id} 已删除`);
      if (selected?.integration_id === integrationId) {
        setSelected(null);
      }
      setDispatchResult(null);
      await load();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyAction("");
    }
  }

  async function dispatchSelectedIntegration() {
    if (!selected) return;
    setError("");
    setNotice("");
    setDispatchResult(null);
    setBusyAction("dispatch");
    try {
      const commitSha = dispatchCommitSha.trim();
      if (selectedReporting.statusCheck && !selected.repository_id) {
        throw new Error("启用状态检查时必须先绑定代码仓库");
      }
      if (selectedReporting.statusCheck && !commitSha) {
        throw new Error("启用状态检查时必须填写 Commit SHA");
      }
      const maxJobs = Math.min(Math.max(selectedSuite?.spec_ids.length ?? 1, 1), 50);
      const result = await api.dispatchCiIntegration(selected.integration_id, {
        dispatch_worker: true,
        worker_id: "frontend-ci-worker",
        max_jobs: maxJobs,
        commit_sha: commitSha || null
      });
      setDispatchResult(result);
      setNotice(`${selected.integration_id} 已派发 ${result.batch_id}，执行=${result.created_count}`);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyAction("");
    }
  }

  return (
    <Page>
      <PageHeader
        title="CI 集成"
        subtitle={`${rows.length} integrations`}
        actions={
          <>
            {selected && <IconButton icon={<ChevronLeft size={16} />} label="返回列表" onClick={() => setSelected(null)} />}
            <IconButton icon={<RefreshCw size={16} />} label="刷新" onClick={load} />
            <IconButton icon={<Plus size={16} />} label="新建" onClick={openCreate} primary />
          </>
        }
      />
      <LoadBanner state={state} error={error} />
      {notice && <NoticeBanner text={notice} />}
      {!selected ? (
        <Panel title="集成列表" icon={<GitPullRequest size={17} />}>
          <table className="data-table ci-integration-table">
            <thead>
              <tr>
                <th>{displayText("Integration ID")}</th>
                <th>{displayText("Provider")}</th>
                <th>{displayText("Trigger")}</th>
                <th>{displayText("Suite")}</th>
                <th>{displayText("Repository")}</th>
                <th>{displayText("Context")}</th>
                <th>{displayText("Operations")}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((item) => (
                <tr key={item.integration_id} onClick={() => setSelected(item)}>
                  <td className="mono">{item.integration_id}</td>
                  <td>{item.provider}</td>
                  <td>{item.trigger}</td>
                  <td className="mono">{item.suite_id}</td>
                  <td className="mono truncate" title={item.repository_id ?? "-"}>{item.repository_id ?? "-"}</td>
                  <td className="mono truncate" title={item.status_context}>{item.status_context}</td>
                  <td className="row-actions">
                    <button className="icon-only" title="编辑" onClick={(event) => { event.stopPropagation(); openEdit(item); }}><MonitorCog size={15} /></button>
                    <button
                      className="icon-only danger"
                      title="删除"
                      onClick={(event) => { event.stopPropagation(); setPendingDeleteIntegration(item); }}
                      disabled={busyAction === `delete-integration:${item.integration_id}`}
                    >
                      {busyAction === `delete-integration:${item.integration_id}` ? <Loader2 className="spin" size={15} /> : <Trash2 size={15} />}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!rows.length && <EmptyState icon={<GitPullRequest size={20} />} text="No CI integrations" />}
                </Panel>
      ) : (
        <DetailPanel title="集成详情" icon={<Eye size={17} />}>
            <div className="spec-detail-stack">
              <section className="spec-summary">
                <div className="spec-summary-head">
                  <div>
                    <div className="spec-section-title">门禁配置</div>
                    <div className="spec-summary-note">批次页可选择具体 integration 评估 gate</div>
                  </div>
                  <Badge value={selected.provider} />
                </div>
                <div className="spec-summary-grid">
                  <KeyValue label="Integration" value={<span className="mono">{selected.integration_id}</span>} />
                  <KeyValue label="Trigger" value={selected.trigger} />
                  <KeyValue label="Suite" value={<Link to="/test-suites">{selected.suite_id}</Link>} />
                  <KeyValue label="Repository" value={selected.repository_id ?? "-"} />
                  <KeyValue label="Context" value={<span className="mono">{selected.status_context}</span>} />
                  <KeyValue label="Known Suites" value={suites.length} />
                  <KeyValue label="Known Repos" value={repositories.length} />
                  <KeyValue label="Resolved Suite" value={selectedSuite ? `${selectedSuite.suite_id} (${selectedSuite.spec_ids.length} specs)` : "-"} />
                  <KeyValue label="Resolved Repo" value={selectedRepository ? `${selectedRepository.repo_id} (${selectedRepository.provider})` : "-"} />
                </div>
              </section>
              <section className="spec-section">
                <div className="spec-section-title">门禁 / 回写</div>
                <div className="spec-summary-grid">
                  <KeyValue label="Status Check" value={<Badge value={selectedReporting.statusCheck ? "enabled" : "disabled"} />} />
                  <KeyValue label="Required Artifacts" value={<span className="mono">{selectedRequiredArtifacts.length ? selectedRequiredArtifacts.join(", ") : "-"}</span>} />
                  <KeyValue label="Block on Failure" value={<Badge value={selectedGates.blockOnFailure ? "enabled" : "disabled"} />} />
                  <KeyValue label="Max Failure Count" value={selectedGates.maxFailureCount} />
                  <KeyValue label="Allow Skipped Specs" value={<Badge value={selectedGates.allowSkippedSpecs ? "enabled" : "disabled"} />} />
                  <KeyValue label="Require High Risk Approval" value={<Badge value={selectedGates.requireApprovalForHighRisk ? "required" : "optional"} />} />
                </div>
              </section>
              <section className="spec-section">
                <div className="spec-section-title">派发</div>
                <div className="spec-form-grid">
                  <Input label="Commit SHA" value={dispatchCommitSha} onChange={setDispatchCommitSha} />
                  <div className="spec-form-actions">
                    <IconButton
                      icon={busyAction === "dispatch" ? <Loader2 className="spin" size={16} /> : <Play size={16} />}
                      label="触发套件"
                      onClick={() => void dispatchSelectedIntegration()}
                      disabled={!selectedSuite || Boolean(busyAction)}
                      primary
                    />
                  </div>
                </div>
                {dispatchResult && (
                  <div className="spec-summary-grid">
                    <KeyValue label="Batch" value={<Link to={`/execution-batches?batch_id=${encodeURIComponent(dispatchResult.batch_id)}`}>{dispatchResult.batch_id}</Link>} />
                    <KeyValue label="Created Runs" value={dispatchResult.created_count} />
                    <KeyValue label="Skipped" value={dispatchResult.skipped_count} />
                    <KeyValue label="Trace" value={<span className="mono">{dispatchResult.trace_id}</span>} />
                  </div>
                )}
              </section>
              <details className="disclosure" open>
                <summary>门禁</summary>
                <JsonView data={selected.gates} compact />
              </details>
              <details className="disclosure">
                <summary>报告配置</summary>
                <JsonView data={selected.reporting} compact />
              </details>
            </div>
        </DetailPanel>
      )}
      <Modal open={Boolean(pendingDeleteIntegration)} title="删除 CI 集成" onClose={() => setPendingDeleteIntegration(null)}>
        {pendingDeleteIntegration && (
          <div className="modal-form">
            <div className="delete-confirm-body">
              <AlertTriangle size={20} />
              <div>
                <strong>确认删除 {pendingDeleteIntegration.integration_id}？</strong>
                <span>关联套件：<span className="mono">{pendingDeleteIntegration.suite_id}</span>。此操作不可撤销。</span>
              </div>
            </div>
            <FormActions>
              <IconButton icon={<X size={16} />} label="取消" onClick={() => setPendingDeleteIntegration(null)} />
              <IconButton
                icon={busyAction === `delete-integration:${pendingDeleteIntegration.integration_id}` ? <Loader2 className="spin" size={16} /> : <Trash2 size={16} />}
                label="确认删除"
                onClick={() => void removeIntegration(pendingDeleteIntegration.integration_id)}
                disabled={Boolean(busyAction)}
                primary
              />
            </FormActions>
          </div>
        )}
      </Modal>
      <Modal open={formOpen} title={editingIntegrationId ? "编辑 CI 集成" : "新建 CI 集成"} onClose={() => setFormOpen(false)} wide>
        <form className="modal-form" onSubmit={saveIntegration}>
          {editingIntegrationId ? (
            <KeyValue label="Integration ID" value={<span className="mono">{editingIntegrationId}</span>} />
          ) : null}
          <Select label="Provider" value={form.provider} onChange={(value) => setForm({ ...form, provider: value })} options={ciProviders} />
          <Select label="Trigger" value={form.trigger} onChange={(value) => setForm({ ...form, trigger: value })} options={ciTriggers} />
          <Select
            label="Suite"
            value={form.suite_id}
            onChange={(value) => setForm({ ...form, suite_id: value })}
            options={Array.from(new Set([form.suite_id, ...suites.map((item) => item.suite_id)].filter(Boolean)))}
            placeholder="选择套件"
          />
          <Select
            label="Repository"
            value={form.repository_id}
            onChange={(value) => setForm({ ...form, repository_id: value })}
            options={repositories.map((item) => item.repo_id)}
            placeholder="未选择"
          />
          <Input label="Status Context" value={form.status_context} onChange={(value) => setForm({ ...form, status_context: value })} />
          <section className="spec-section wide-field">
            <div className="spec-section-title">门禁规则</div>
            <CheckGrid>
              <Toggle
                label="Block on Failure"
                checked={formGates.blockOnFailure}
                onChange={(value) => setForm({ ...form, gates: updateJsonObjectField(form.gates, "block_on_failure", value) })}
              />
              <Input
                label="Max Failure Count"
                type="number"
                value={String(formGates.maxFailureCount)}
                onChange={(value) => setForm({ ...form, gates: updateJsonObjectField(form.gates, "max_failure_count", coerceNumber(value, 0)) })}
              />
              <Toggle
                label="Allow Skipped Specs"
                checked={formGates.allowSkippedSpecs}
                onChange={(value) => setForm({ ...form, gates: updateJsonObjectField(form.gates, "allow_skipped_specs", value) })}
              />
              <Toggle
                label="Require High Risk Approval"
                checked={formGates.requireApprovalForHighRisk}
                onChange={(value) => setForm({ ...form, gates: updateJsonObjectField(form.gates, "require_approval_for_high_risk", value) })}
              />
            </CheckGrid>
          </section>
          <section className="spec-section wide-field">
            <div className="spec-section-title">报告配置</div>
            <CheckGrid>
              <Toggle
                label="Status Check"
                checked={formReporting.statusCheck}
                onChange={(value) => setForm({ ...form, reporting: updateJsonObjectField(form.reporting, "status_check", value) })}
              />
              <Toggle
                label="JUnit Artifact"
                checked={formReporting.junitArtifact}
                onChange={(value) => setForm({ ...form, reporting: updateJsonObjectField(form.reporting, "junit_artifact", value) })}
              />
              <Toggle
                label="HTML Report"
                checked={formReporting.htmlReport}
                onChange={(value) => setForm({ ...form, reporting: updateJsonObjectField(form.reporting, "html_report", value) })}
              />
              <Toggle
                label="Evidence Manifest"
                checked={formReporting.evidenceManifest}
                onChange={(value) => setForm({ ...form, reporting: updateJsonObjectField(form.reporting, "evidence_manifest", value) })}
              />
            </CheckGrid>
          </section>
          <details className="disclosure wide-field">
            <summary>高级 JSON</summary>
            <label className="field wide-field">
              <span>门禁 JSON</span>
              <textarea className="json-editor small" value={form.gates} onChange={(event) => setForm({ ...form, gates: event.currentTarget.value })} />
            </label>
            <label className="field wide-field">
              <span>报告配置 JSON</span>
              <textarea className="json-editor small" value={form.reporting} onChange={(event) => setForm({ ...form, reporting: event.currentTarget.value })} />
            </label>
          </details>
          <FormActions wide>
            <IconButton icon={<X size={16} />} label="取消" onClick={() => setFormOpen(false)} />
            <IconButton icon={<Save size={16} />} label="保存" type="submit" primary />
          </FormActions>
        </form>
      </Modal>
    </Page>
  );
}

function CiGateEvaluationsPage() {
  const [rows, setRows] = useState<CiGateEvaluationRead[]>([]);
  const [selected, setSelected] = useState<CiGateEvaluationRead | null>(null);
  const [integrations, setIntegrations] = useState<CiCdIntegrationRead[]>([]);
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [filters, setFilters] = useState({ integration_id: "", batch_id: "", status: "" });

  const selectedIntegration = useMemo(
    () => integrations.find((item) => item.integration_id === selected?.integration_id) ?? null,
    [integrations, selected?.integration_id]
  );
  const writeback = useMemo(() => asJsonRecord(selected?.writeback), [selected?.writeback]);
  const summary = useMemo(() => asJsonRecord(selected?.summary), [selected?.summary]);
  const gates = useMemo(() => asJsonRecord(selected?.gates), [selected?.gates]);
  const reporting = useMemo(() => asJsonRecord(selected?.reporting), [selected?.reporting]);
  const selectedEvaluationId = selected?.evaluation_id ?? "";

  const load = useCallback(async () => {
    setState("loading");
    setError("");
    try {
      const [data, integrationRows] = await Promise.all([
        api.listAllCiGateEvaluations({
          integration_id: filters.integration_id || undefined,
          batch_id: filters.batch_id || undefined,
          status: filters.status || undefined,
          limit: PAGE_SIZE + 1,
          offset: (page - 1) * PAGE_SIZE
        }),
        api.listCiIntegrations()
      ]);
      const pageData = paginateRows(data);
      setRows(pageData.rows);
      setHasNext(pageData.hasNext);
      setIntegrations(integrationRows);
      setSelected((current) => rowsStillContain(pageData.rows, current, "evaluation_id"));
      setState("ready");
    } catch (err) {
      setError(errorMessage(err));
      setState("error");
    }
  }, [filters, page]);

  useEffect(() => {
    void load();
  }, [load]);

  async function refreshEvaluations() {
    await load();
  }

  async function openReport(evaluationId: string, format: "html" | "json", disposition: "inline" | "attachment") {
    try {
      const url = api.ciGateReportUrl(evaluationId, format, disposition);
      if (disposition === "attachment") {
        await api.downloadFileUrl(url, `${evaluationId}.${format}`);
      } else {
        await api.openFileUrl(url);
      }
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function openStatusPayload(evaluationId: string) {
    try {
      await api.openFileUrl(api.ciGateStatusPayloadUrl(evaluationId));
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  return (
    <Page>
      <PageHeader
        title="CI 门禁"
        subtitle={`${rows.length} evaluations`}
        actions={
          <>
            {selected && <IconButton icon={<ChevronLeft size={16} />} label="返回列表" onClick={() => setSelected(null)} />}
            <IconButton icon={<RefreshCw size={16} />} label="刷新" onClick={() => void refreshEvaluations()} />
          </>
        }
      />
      <Toolbar className="filter-toolbar">
        <Select
          label="Integration"
          value={filters.integration_id}
          onChange={(value) => { setPage(1); setFilters({ ...filters, integration_id: value }); }}
          options={integrations.map((item) => item.integration_id)}
          placeholder="全部集成"
        />
        <Input
          label="Batch"
          value={filters.batch_id}
          onChange={(value) => { setPage(1); setFilters({ ...filters, batch_id: value }); }}
          placeholder="批次 ID"
          icon={<Search size={15} />}
        />
        <Select
          label="Status"
          value={filters.status}
          onChange={(value) => { setPage(1); setFilters({ ...filters, status: value }); }}
          options={["passed", "failed", "blocked", "inconclusive"]}
          placeholder="全部状态"
        />
      </Toolbar>
      <LoadBanner state={state} error={error} />
      {notice && <NoticeBanner text={notice} />}
      {!selected ? (
        <Panel title="评估列表" icon={<ShieldCheck size={17} />}>
          <table className="data-table gate-evaluation-table">
            <thead>
              <tr>
                <th>{displayText("Evaluation")}</th>
                <th>{displayText("Status")}</th>
                <th>{displayText("Integration")}</th>
                <th>{displayText("Batch")}</th>
                <th>{displayText("Writeback")}</th>
                <th>{displayText("Evaluated")}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => {
                const rowWriteback = asJsonRecord(row.writeback);
                return (
                  <tr key={row.evaluation_id} onClick={() => setSelected(row)}>
                    <td className="mono">{row.evaluation_id}</td>
                    <td><StatusBadge status={row.status} /></td>
                    <td className="mono">{row.integration_id}</td>
                    <td className="mono">{row.batch_id}</td>
                    <td><Badge value={stringValue(rowWriteback.published) === "true" ? "published" : stringValue(rowWriteback.status) || "pending"} /></td>
                    <td>{formatDate(row.evaluated_at)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <PaginationBar page={page} hasNext={hasNext} onPrev={() => setPage((current) => Math.max(1, current - 1))} onNext={() => setPage((current) => current + 1)} />
          {!rows.length && <EmptyState icon={<ShieldCheck size={20} />} text="No gate evaluations" />}
        </Panel>
      ) : (
        <DetailPanel title="门禁详情" icon={<Eye size={17} />}>
          {selected ? (
            <div className="spec-detail-stack">
              <section className="spec-summary">
                <div className="spec-summary-head">
                  <div>
                    <div className="spec-section-title">{selected.evaluation_id}</div>
                    <div className="spec-summary-note">评估结果与 provider 回写状态</div>
                  </div>
                  <Badge value={selected.status} />
                </div>
                <div className="spec-summary-grid">
                  <KeyValue label="Integration" value={<Link to="/ci">{selected.integration_id}</Link>} />
                  <KeyValue label="Batch" value={<Link to={`/execution-batches?batch_id=${encodeURIComponent(selected.batch_id)}`}>{selected.batch_id}</Link>} />
                  <KeyValue label="Trace" value={<span className="mono">{selected.trace_id}</span>} />
                  <KeyValue label="Evaluated By" value={selected.evaluated_by} />
                  <KeyValue label="Evaluated At" value={formatDate(selected.evaluated_at)} />
                  <KeyValue label="Provider" value={stringValue(writeback.provider) || selectedIntegration?.provider || "-"} />
                </div>
              </section>
              <section className="spec-section">
                <div className="spec-section-title">摘要</div>
                <div className="spec-summary-grid">
                  <KeyValue label="Runs" value={String(summary.run_count ?? "-")} />
                  <KeyValue label="Skipped" value={String(summary.skipped_count ?? "-")} />
                  <KeyValue label="Failures" value={String(summary.failure_count ?? "-")} />
                  <KeyValue label="Suite" value={String(summary.suite_id ?? "-")} />
                  <KeyValue label="Integration Suite" value={String(summary.integration_suite_id ?? "-")} />
                </div>
              </section>
              <section className="spec-section">
                <div className="spec-section-title">回写</div>
                <div className="spec-summary-grid">
                  <KeyValue label="Published" value={<Badge value={stringValue(writeback.published) === "true" ? "yes" : "no"} />} />
                  <KeyValue label="Status" value={stringValue(writeback.status) || "-"} />
                  <KeyValue label="Reason" value={stringValue(writeback.reason) || "-"} />
                  <KeyValue label="Provider State" value={stringValue(writeback.provider_state) || "-"} />
                  <KeyValue label="Repository" value={stringValue(writeback.repository_id) || "-"} />
                  <KeyValue label="Commit SHA" value={stringValue(writeback.commit_sha) || "-"} />
                  <KeyValue label="Context" value={<span className="mono">{stringValue(writeback.context) || "-"}</span>} />
                  <KeyValue label="Target URL" value={<span className="mono truncate">{stringValue(writeback.target_url) || "-"}</span>} />
                </div>
                <div className="command-actions">
                  <IconButton icon={<Eye size={16} />} label="打开报告" onClick={() => void openReport(selected.evaluation_id, "html", "inline")} />
                  <IconButton icon={<FileCode2 size={16} />} label="查看载荷" onClick={() => void openStatusPayload(selected.evaluation_id)} />
                  <IconButton icon={<Download size={16} />} label="导出 JSON" onClick={() => void openReport(selected.evaluation_id, "json", "attachment")} primary />
                </div>
              </section>
              <details className="disclosure" open>
                <summary>检查项</summary>
                <div className="result-list">
                  {selected.checks.map((check) => (
                    <div className="result-row" key={check.name}>
                      <span className="mono">{check.name}</span>
                      <Badge value={check.status} />
                      <strong>{check.reason}</strong>
                    </div>
                  ))}
                </div>
              </details>
              <details className="disclosure">
                <summary>门禁</summary>
                <JsonView data={gates} compact />
              </details>
              <details className="disclosure">
                <summary>报告配置</summary>
                <JsonView data={reporting} compact />
              </details>
              <details className="disclosure">
                <summary>回写 JSON</summary>
                <JsonView data={selected.writeback} compact />
              </details>
            </div>
          ) : (
            <EmptyState icon={<ShieldCheck size={20} />} text="No gate evaluation selected" />
          )}
        </DetailPanel>
      )}
    </Page>
  );
}

function AuditEventsPage() {
  const [searchParams] = useSearchParams();
  const [rows, setRows] = useState<AuditEventRead[]>([]);
  const [selected, setSelected] = useState<AuditEventRead | null>(null);
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState("");
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [filters, setFilters] = useState(() => ({
    trace_id: searchParams.get("trace_id") ?? "",
    resource_type: searchParams.get("resource_type") ?? "",
    resource_id: searchParams.get("resource_id") ?? "",
    actor: searchParams.get("actor") ?? "",
    action: searchParams.get("action") ?? "",
    outcome: searchParams.get("outcome") ?? ""
  }));

  const load = useCallback(async () => {
    setState("loading");
    setError("");
    try {
      const data = await api.listAuditEvents({
        trace_id: filters.trace_id || undefined,
        resource_type: filters.resource_type || undefined,
        resource_id: filters.resource_id || undefined,
        actor: filters.actor || undefined,
        action: filters.action || undefined,
        outcome: filters.outcome || undefined,
        offset: (page - 1) * PAGE_SIZE,
        limit: PAGE_SIZE + 1
      });
      const pageData = paginateRows(data);
      setRows(pageData.rows);
      setHasNext(pageData.hasNext);
      setSelected((current) => rowsStillContain(pageData.rows, current, "event_id"));
      setState("ready");
    } catch (err) {
      setError(errorMessage(err));
      setState("error");
    }
  }, [filters, page]);

  useEffect(() => {
    void load();
  }, [load]);

  function updateFilters(patch: Partial<typeof filters>) {
    setPage(1);
    setFilters((current) => ({ ...current, ...patch }));
  }

  return (
    <Page>
      <PageHeader
        title="审计"
        subtitle={`${rows.length} events · 第 ${page} 页`}
        actions={<IconButton icon={<RefreshCw size={16} />} label="刷新" onClick={load} />}
      />
      <Toolbar className="filter-toolbar">
        <Input
          value={filters.trace_id}
          onChange={(value) => updateFilters({ trace_id: value })}
          placeholder="Trace ID"
          icon={<Search size={15} />}
        />
        <Input
          value={filters.resource_type}
          onChange={(value) => updateFilters({ resource_type: value })}
          placeholder="资源类型"
        />
        <Input
          value={filters.resource_id}
          onChange={(value) => updateFilters({ resource_id: value })}
          placeholder="资源 ID"
        />
        <Input
          value={filters.actor}
          onChange={(value) => updateFilters({ actor: value })}
          placeholder="操作者"
        />
        <Input
          value={filters.action}
          onChange={(value) => updateFilters({ action: value })}
          placeholder="动作"
        />
        <Select
          value={filters.outcome}
          onChange={(value) => updateFilters({ outcome: value })}
          options={auditOutcomes}
          placeholder="全部结果"
        />
      </Toolbar>
      <LoadBanner state={state} error={error} />
      {!selected ? (
        <Panel title="审计列表" icon={<Archive size={17} />}>
          <table className="data-table audit-event-table">
            <thead>
              <tr>
                <th>{displayText("Event")}</th>
                <th>{displayText("Action")}</th>
                <th>{displayText("Outcome")}</th>
                <th>{displayText("Actor")}</th>
                <th>{displayText("Resource")}</th>
                <th>{displayText("Trace")}</th>
                <th>{displayText("Created")}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.event_id} onClick={() => setSelected(row)}>
                  <td className="mono">{row.event_id}</td>
                  <td>{row.action}</td>
                  <td><Badge value={row.outcome} /></td>
                  <td className="mono truncate" title={row.actor}>{row.actor}</td>
                  <td className="mono truncate" title={`${row.resource_type}:${row.resource_id}`}>
                    {row.resource_type}:{row.resource_id}
                  </td>
                  <td className="mono truncate" title={row.trace_id}>{row.trace_id}</td>
                  <td>{formatDate(row.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <PaginationBar page={page} hasNext={hasNext} onPrev={() => setPage((current) => Math.max(1, current - 1))} onNext={() => setPage((current) => current + 1)} />
          {!rows.length && <EmptyState icon={<Archive size={20} />} text="No audit events" />}
                </Panel>
      ) : (
        <DetailPanel title="审计详情" icon={<Eye size={17} />}>
            <div className="spec-detail-stack">
              <section className="spec-summary">
                <div className="spec-summary-head">
                  <div>
                    <div className="spec-section-title">{selected.action}</div>
                    <div className="spec-summary-note">{selected.actor} · {formatDate(selected.created_at)}</div>
                  </div>
                  <Badge value={selected.outcome} />
                </div>
                <div className="spec-summary-grid">
                  <KeyValue label="Event ID" value={<span className="mono">{selected.event_id}</span>} />
                  <KeyValue label="Trace" value={<span className="mono">{selected.trace_id}</span>} />
                  <KeyValue label="Actor" value={selected.actor} />
                  <KeyValue label="Resource Type" value={selected.resource_type} />
                  <KeyValue label="Resource" value={resourceLink(selected.resource_type, selected.resource_id)} />
                  <KeyValue label="Created" value={formatDate(selected.created_at)} />
                  <KeyValue label="Redacted" value={<Badge value={selected.redacted ? "yes" : "no"} />} />
                </div>
              </section>
              <details className="disclosure" open>
                <summary>详情</summary>
                <JsonView data={selected.details} compact />
              </details>
            </div>
        </DetailPanel>
      )}
    </Page>
  );
}

function ObservabilityPage() {
  const [metrics, setMetrics] = useState<SystemMetricsRead | null>(null);
  const [failureMemory, setFailureMemory] = useState<FailureMemoryIndexRead | null>(null);
  const [alerts, setAlerts] = useState<SystemAlertRead[]>([]);
  const [selected, setSelected] = useState<SystemAlertRead | null>(null);
  const [selectedPattern, setSelectedPattern] = useState<FailureMemoryPatternRead | null>(null);
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busyAction, setBusyAction] = useState("");
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [filters, setFilters] = useState({ status: "", severity: "", category: "", resource_type: "", resource_id: "" });

  const load = useCallback(async () => {
    setState("loading");
    setError("");
    try {
      const [metricData, failureMemoryData, alertRows] = await Promise.all([
        api.getSystemMetrics(),
        api.getFailureMemoryIndex({ limit: 20 }),
        api.listSystemAlerts({ ...filters, offset: (page - 1) * PAGE_SIZE, limit: PAGE_SIZE + 1 })
      ]);
      const pageData = paginateRows(alertRows);
      setMetrics(metricData);
      setFailureMemory(failureMemoryData);
      setAlerts(pageData.rows);
      setHasNext(pageData.hasNext);
      setSelected((current) => rowsStillContain(pageData.rows, current, "alert_id"));
      setSelectedPattern((current) => failureMemoryData.patterns.find((item) => item.pattern_id === current?.pattern_id) ?? null);
      setState("ready");
    } catch (err) {
      setError(errorMessage(err));
      setState("error");
    }
  }, [filters, page]);

  useEffect(() => {
    void load();
  }, [load]);

  const metricEntries = Object.entries(metrics?.counts ?? {}).sort(([left], [right]) => left.localeCompare(right));
  const qualityMetricEntries = metricEntries.filter(([name]) => name.startsWith("quality_"));
  const operationalMetricEntries = metricEntries.filter(([name]) => !name.startsWith("quality_"));
  const failureMemoryPatterns = failureMemory?.patterns ?? [];

  async function acknowledgeSelectedAlert() {
    if (!selected) return;
    setError("");
    setNotice("");
    setBusyAction("ack");
    try {
      const updated = await api.acknowledgeSystemAlert(selected.alert_id);
      setNotice(`${updated.alert_id} ${displayText(updated.status)}`);
      await load();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyAction("");
    }
  }

  async function resolveSelectedAlert() {
    if (!selected) return;
    setError("");
    setNotice("");
    setBusyAction("resolve");
    try {
      const updated = await api.resolveSystemAlert(selected.alert_id);
      setNotice(`${updated.alert_id} ${displayText(updated.status)}`);
      await load();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyAction("");
    }
  }

  return (
    <Page>
      <PageHeader
        title="观测"
        subtitle={metrics ? `${metricEntries.length} 项指标 · ${alerts.length} 条告警 · 第 ${page} 页` : "指标 / 告警"}
        actions={
          <>
            {selected && <IconButton icon={<ChevronLeft size={16} />} label="返回告警列表" onClick={() => setSelected(null)} />}
            {selectedPattern && !selected && <IconButton icon={<ChevronLeft size={16} />} label="返回失败记忆列表" onClick={() => setSelectedPattern(null)} />}
            <IconButton icon={<RefreshCw size={16} />} label="刷新" onClick={load} />
          </>
        }
      />
      <Toolbar className="filter-toolbar">
        <Select
          value={filters.status}
          onChange={(value) => { setFilters({ ...filters, status: value }); setPage(1); }}
          options={alertStatuses}
          placeholder="告警状态"
        />
        <Select
          value={filters.severity}
          onChange={(value) => { setFilters({ ...filters, severity: value }); setPage(1); }}
          options={alertSeverities}
          placeholder="级别"
        />
        <Input
          value={filters.category}
          onChange={(value) => { setFilters({ ...filters, category: value }); setPage(1); }}
          placeholder="分类"
        />
        <Input
          value={filters.resource_type}
          onChange={(value) => { setFilters({ ...filters, resource_type: value }); setPage(1); }}
          placeholder="资源类型"
        />
        <Input
          value={filters.resource_id}
          onChange={(value) => { setFilters({ ...filters, resource_id: value }); setPage(1); }}
          placeholder="资源 ID"
        />
      </Toolbar>
      <LoadBanner state={state} error={error} />
      {notice && <NoticeBanner text={notice} />}
      <Panel title="系统指标" icon={<Activity size={17} />}>
        <div className="spec-summary-grid">
          <KeyValue label="Tenant" value={metrics?.tenant_id ?? "-"} />
          <KeyValue label="Generated" value={formatDate(metrics?.generated_at)} />
          <KeyValue label="Metrics" value={metricEntries.length} />
          <KeyValue label="Alerts" value={alerts.length} />
        </div>
        <details className="disclosure" open>
          <summary>指标明细</summary>
          <table className="data-table metric-table">
            <thead>
              <tr>
                <th>{displayText("Metric")}</th>
                <th>{displayText("Count")}</th>
              </tr>
            </thead>
            <tbody>
              {operationalMetricEntries.map(([name, count]) => (
                <tr key={name}>
                  <td className="mono">{name}</td>
                  <td>{count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
        {!operationalMetricEntries.length && !qualityMetricEntries.length && <EmptyState icon={<Activity size={20} />} text="No metrics" />}
        {qualityMetricEntries.length > 0 && (
          <details className="disclosure" open>
            <summary>质量指标</summary>
            <table className="data-table compact-table metric-table">
              <thead>
                <tr>
                  <th>{displayText("Metric")}</th>
                  <th>{displayText("Count")}</th>
                </tr>
              </thead>
              <tbody>
                {qualityMetricEntries.map(([name, count]) => (
                  <tr key={name}>
                    <td className="mono">{name}</td>
                    <td>{count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
        )}
        <details className="disclosure">
          <summary>指标 JSON</summary>
          <JsonView data={metrics?.counts ?? {}} compact />
        </details>
      </Panel>
      {!selectedPattern ? (
        <Panel title="失败记忆" icon={<Wrench size={17} />}>
          <table className="data-table failure-pattern-table">
            <thead>
              <tr>
                <th>{displayText("Pattern")}</th>
                <th>{displayText("Category")}</th>
                <th>{displayText("Profile")}</th>
                <th>{displayText("Count")}</th>
                <th>{displayText("Latest")}</th>
              </tr>
            </thead>
            <tbody>
              {failureMemoryPatterns.map((pattern) => (
                <tr key={pattern.pattern_id} onClick={() => setSelectedPattern(pattern)}>
                  <td className="mono">{pattern.pattern_id}</td>
                  <td><Badge value={pattern.primary_category} /></td>
                  <td>{pattern.verify_profile_name ?? "-"}</td>
                  <td>{pattern.occurrence_count}</td>
                  <td>{formatDate(pattern.latest_updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!failureMemoryPatterns.length && <EmptyState icon={<Wrench size={20} />} text="No failure memory patterns" />}
        </Panel>
      ) : (
        <DetailPanel title="失败记忆详情" icon={<Eye size={17} />}>
          <div className="spec-detail-stack">
            <section className="spec-summary">
              <div className="spec-summary-head">
                <div>
                  <div className="spec-section-title">{selectedPattern.primary_category}</div>
                  <div className="spec-summary-note">
                    {selectedPattern.pattern_id} · {selectedPattern.occurrence_count} occurrence(s)
                  </div>
                </div>
                <Badge value={selectedPattern.executor ?? "unknown"} />
              </div>
              <div className="spec-summary-grid">
                <KeyValue label="Profile" value={selectedPattern.verify_profile_name ?? "-"} />
                <KeyValue label="Latest" value={formatDate(selectedPattern.latest_updated_at)} />
                <KeyValue label="Runs" value={selectedPattern.affected_run_ids.length} />
                <KeyValue label="Cases" value={selectedPattern.affected_case_ids.length} />
              </div>
            </section>
            <details className="disclosure" open>
              <summary>下一步动作</summary>
              {selectedPattern.next_actions.length ? (
                <ul className="compact-list">
                  {selectedPattern.next_actions.map((action) => <li key={action}>{action}</li>)}
                </ul>
              ) : (
                <EmptyState icon={<Wrench size={20} />} text="No next action" />
              )}
            </details>
            <details className="disclosure" open>
              <summary>最近出现</summary>
              <div className="result-list">
                {selectedPattern.occurrences.map((occurrence) => (
                  <div className="result-row" key={occurrence.run_id}>
                    <Link className="mono" to={`/runs?run_id=${encodeURIComponent(occurrence.run_id)}`}>{occurrence.run_id}</Link>
                    <Badge value={occurrence.status ?? "unknown"} />
                    <strong>{occurrence.case_id}</strong>
                  </div>
                ))}
              </div>
            </details>
            <details className="disclosure">
              <summary>模式 JSON</summary>
              <JsonView data={selectedPattern} compact />
            </details>
          </div>
        </DetailPanel>
      )}
      {!selected && !selectedPattern ? (
        <Panel title="系统告警" icon={<AlertTriangle size={17} />}>
          <table className="data-table alert-table">
            <thead>
              <tr>
                <th>{displayText("Alert ID")}</th>
                <th>{displayText("Severity")}</th>
                <th>{displayText("Status")}</th>
                <th>{displayText("Category")}</th>
                <th>{displayText("Resource")}</th>
              </tr>
            </thead>
            <tbody>
              {alerts.map((alert) => (
                <tr key={alert.alert_id} onClick={() => setSelected(alert)}>
                  <td className="mono">{alert.alert_id}</td>
                  <td><Badge value={alert.severity} /></td>
                  <td><Badge value={alert.status} /></td>
                  <td>{alert.category}</td>
                  <td className="mono">{alert.resource_type}:{alert.resource_id}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <PaginationBar page={page} hasNext={hasNext} onPrev={() => setPage((current) => Math.max(1, current - 1))} onNext={() => setPage((current) => current + 1)} />
          {!alerts.length && <EmptyState icon={<AlertTriangle size={20} />} text="No alerts" />}
        </Panel>
      ) : selected ? (
        <DetailPanel title="告警详情" icon={<Eye size={17} />}>
          {selected ? (
            <div className="spec-detail-stack">
              <section className="spec-summary">
                <div className="spec-summary-head">
                  <div>
                    <div className="spec-section-title">{selected.message}</div>
                    <div className="spec-summary-note">{selected.source}</div>
                  </div>
                  <Badge value={selected.severity} />
                </div>
                <div className="spec-summary-grid">
                  <KeyValue label="Alert ID" value={<span className="mono">{selected.alert_id}</span>} />
                  <KeyValue label="Trace" value={<span className="mono">{selected.trace_id}</span>} />
                  <KeyValue label="Status" value={<Badge value={selected.status} />} />
                  <KeyValue label="Created" value={formatDate(selected.created_at)} />
                  <KeyValue label="Resource" value={resourceLink(selected.resource_type, selected.resource_id)} />
                  <KeyValue label="Created By" value={selected.created_by} />
                  <KeyValue label="Ack By" value={selected.acknowledged_by ?? "-"} />
                  <KeyValue label="Ack At" value={formatDate(selected.acknowledged_at)} />
                  <KeyValue label="Resolved By" value={selected.resolved_by ?? "-"} />
                  <KeyValue label="Resolved At" value={formatDate(selected.resolved_at)} />
                </div>
                <div className="command-actions">
                  <IconButton
                    icon={busyAction === "ack" ? <Loader2 className="spin" size={16} /> : <Bell size={16} />}
                    label="确认"
                    onClick={() => void acknowledgeSelectedAlert()}
                    disabled={selected.status !== "open" || Boolean(busyAction)}
                  />
                  <IconButton
                    icon={busyAction === "resolve" ? <Loader2 className="spin" size={16} /> : <CheckCircle2 size={16} />}
                    label="解决"
                    onClick={() => void resolveSelectedAlert()}
                    disabled={selected.status === "resolved" || Boolean(busyAction)}
                    primary
                  />
                </div>
              </section>
              <details className="disclosure" open>
                <summary>详情</summary>
                <JsonView data={selected.details} compact />
              </details>
            </div>
          ) : <EmptyState icon={<Eye size={20} />} text="No alert" />}
        </DetailPanel>
      ) : null}
    </Page>
  );
}

function TraceEventsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [recentRuns, setRecentRuns] = useState<ExecutionRunRead[]>([]);
  const [run, setRun] = useState<ExecutionRunRead | null>(null);
  const [events, setEvents] = useState<TraceEventRow[]>([]);
  const [selected, setSelected] = useState<TraceEventRow | null>(null);
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [filters, setFilters] = useState({ event_type: "", actor: "", step_id: "", search: "" });

  const runId = searchParams.get("run_id") ?? recentRuns[0]?.run_id ?? "";
  const harness = asJsonRecord(run?.harness);
  const harnessTrace = asJsonRecord(harness.trace);
  const eventTypes = useMemo(() => Array.from(new Set(events.map((event) => event.event_type))).sort(), [events]);
  const runOptions = useMemo(() => {
    const ids = recentRuns.map((item) => item.run_id);
    if (runId && !ids.includes(runId)) {
      return [runId, ...ids];
    }
    return ids;
  }, [recentRuns, runId]);
  const filteredEvents = useMemo(() => {
    const eventTypeFilter = filters.event_type.trim().toLowerCase();
    const actorFilter = filters.actor.trim().toLowerCase();
    const stepFilter = filters.step_id.trim().toLowerCase();
    const searchFilter = filters.search.trim().toLowerCase();

    return events.filter((event) => {
      if (eventTypeFilter && event.event_type.toLowerCase() !== eventTypeFilter) {
        return false;
      }
      if (actorFilter && !event.actor.toLowerCase().includes(actorFilter)) {
        return false;
      }
      if (stepFilter && !(event.step_id ?? "").toLowerCase().includes(stepFilter)) {
        return false;
      }
      if (searchFilter) {
        const haystack = [
          event.timestamp,
          event.run_id,
          event.trace_id,
          event.event_type,
          event.step_id ?? "",
          event.actor,
          event.message,
          JSON.stringify(event.payload)
        ].join("\n").toLowerCase();
        if (!haystack.includes(searchFilter)) {
          return false;
        }
      }
      return true;
    });
  }, [events, filters]);

  const summaryCount = Number(harnessTrace.event_count ?? events.length ?? 0);
  const openRawTrace = useCallback(() => {
    if (!runId) {
      return;
    }
    api.openFileUrl(api.harnessFileUrl(runId, "trace", "inline"))
      .catch((err) => setError(errorMessage(err)));
  }, [runId]);

  const loadRecentRuns = useCallback(async () => {
    try {
      const data = await api.listExecutionRuns({ limit: 20 });
      setRecentRuns(data);
    } catch {
      // The browser still works with a direct run_id link.
    }
  }, []);

  const loadTrace = useCallback(async (traceRunId: string) => {
    if (!traceRunId) {
      setRun(null);
      setEvents([]);
      setSelected(null);
      setNotice("");
      setState("idle");
      return;
    }

    setState("loading");
    setError("");
    setNotice("");
    try {
      const runData = await api.getExecutionRun(traceRunId);
      const traceResponse: ExecutionRunTraceRead = await api.getExecutionRunTraceEvents(traceRunId);
      const runTrace = asJsonRecord(asJsonRecord(runData.harness).trace);
      setRun(runData);
      setEvents(traceResponse.events);
      setSelected(null);
      const notices = traceResponse.warnings.slice();
      const expectedCount = Number(runTrace.event_count ?? 0);
      if (expectedCount > 0 && traceResponse.event_count !== expectedCount) {
        notices.push(`Harness 摘要记录 ${expectedCount} 个事件，API 返回 ${traceResponse.event_count} 个事件`);
      }
      setNotice(notices.join(" · "));
      setState("ready");
    } catch (err) {
      setError(errorMessage(err));
      setState("error");
    }
  }, []);

  useEffect(() => {
    void loadRecentRuns();
  }, [loadRecentRuns]);

  useEffect(() => {
    void loadTrace(runId);
  }, [loadTrace, runId]);

  useEffect(() => {
    setSelected((current) => current && filteredEvents.some((event) => event.line_no === current.line_no) ? current : null);
  }, [filteredEvents]);

  async function refreshTrace() {
    await Promise.all([loadRecentRuns(), loadTrace(runId)]);
  }

  const selectedEvent = selected && filteredEvents.some((event) => event.line_no === selected.line_no)
    ? selected
    : null;
  const traceFilePath = stringValue(harnessTrace.path) || "-";

  return (
    <Page>
      <PageHeader
        title="Trace 事件"
        subtitle={run ? `${run.run_id} · ${filteredEvents.length}/${events.length} 个事件` : "选择一个执行以浏览 Trace"}
        actions={
          <>
            {selectedEvent && <IconButton icon={<ChevronLeft size={16} />} label="返回列表" onClick={() => setSelected(null)} />}
            <IconButton icon={<RefreshCw size={16} />} label="刷新" onClick={() => void refreshTrace()} />
            <IconButton icon={<FileText size={16} />} label="Raw Trace" onClick={() => void openRawTrace()} disabled={!runId} />
          </>
        }
      />
      <Toolbar className="filter-toolbar">
        <Select
          label="Run"
          value={runId}
          onChange={(value) => setSearchParams(value ? { run_id: value } : {})}
          options={runOptions}
          placeholder="最近执行"
        />
        <Select
          label="Event"
          value={filters.event_type}
          onChange={(value) => setFilters({ ...filters, event_type: value })}
          options={eventTypes}
          placeholder="全部类型"
        />
        <Input
          label="Actor"
          value={filters.actor}
          onChange={(value) => setFilters({ ...filters, actor: value })}
          placeholder="操作者"
          icon={<Search size={15} />}
        />
        <Input
          label="Step"
          value={filters.step_id}
          onChange={(value) => setFilters({ ...filters, step_id: value })}
          placeholder="步骤 ID"
        />
        <Input
          label="Search"
          value={filters.search}
          onChange={(value) => setFilters({ ...filters, search: value })}
          placeholder="消息 / payload"
          icon={<Search size={15} />}
        />
      </Toolbar>
      <LoadBanner state={state} error={error} />
      {notice && <NoticeBanner text={notice} />}
      {!selectedEvent ? (
        <Panel title="Trace 事件流" icon={<Search size={17} />}>
          {run ? (
            <>
              <div className="spec-summary-grid">
                <KeyValue label="Run" value={<Link to={`/runs?run_id=${encodeURIComponent(run.run_id)}`}>{run.run_id}</Link>} />
                <KeyValue label="Trace" value={<span className="mono">{run.trace_id}</span>} />
                <KeyValue label="Status" value={<StatusBadge status={run.status} />} />
                <KeyValue label="Case" value={run.case_id} />
                <KeyValue label="Executor" value={run.executor} />
                <KeyValue label="Harness Events" value={summaryCount} />
                <KeyValue label="Parsed Events" value={events.length} />
                <KeyValue label="Trace File" value={<span className="mono truncate" title={traceFilePath}>{traceFilePath}</span>} />
              </div>
              <table className="data-table compact-table trace-event-table">
                <thead>
                  <tr>
                    <th>{displayText("Line")}</th>
                    <th>{displayText("Time")}</th>
                    <th>{displayText("Type")}</th>
                    <th>{displayText("Step")}</th>
                    <th>{displayText("Actor")}</th>
                    <th>{displayText("Message")}</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredEvents.map((event) => (
                    <tr
                      key={event.line_no}
                      onClick={() => setSelected(event)}
                    >
                      <td className="mono">{event.line_no}</td>
                      <td>{formatTraceTimestamp(event.timestamp)}</td>
                      <td><Badge value={event.event_type} /></td>
                      <td className="mono">{event.step_id ?? "-"}</td>
                      <td>{event.actor || "-"}</td>
                      <td className="truncate" title={event.message}>{event.message || "-"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!filteredEvents.length && <EmptyState icon={<Search size={20} />} text="No trace events" />}
            </>
          ) : (
            <EmptyState icon={<Search size={20} />} text="选择一个执行以查看 Trace" />
          )}
        </Panel>
      ) : (
        <DetailPanel title="事件详情" icon={<Eye size={17} />}>
          {selectedEvent ? (
            <div className="spec-detail-stack">
              <section className="spec-summary">
                <div className="spec-summary-head">
                  <div>
                    <div className="spec-section-title">{selectedEvent.message || selectedEvent.event_type}</div>
                    <div className="spec-summary-note">{selectedEvent.actor} · {formatTraceTimestamp(selectedEvent.timestamp)}</div>
                  </div>
                  <Badge value={selectedEvent.event_type} />
                </div>
                <div className="spec-summary-grid">
                  <KeyValue label="Run" value={<Link to={`/runs?run_id=${encodeURIComponent(selectedEvent.run_id)}`}>{selectedEvent.run_id}</Link>} />
                  <KeyValue label="Trace" value={<span className="mono">{selectedEvent.trace_id}</span>} />
                  <KeyValue label="Line" value={selectedEvent.line_no} />
                  <KeyValue label="Step" value={selectedEvent.step_id ?? "-"} />
                  <KeyValue label="Actor" value={selectedEvent.actor} />
                  <KeyValue label="Time" value={formatTraceTimestamp(selectedEvent.timestamp)} />
                </div>
              </section>
              <details className="disclosure" open>
                <summary>载荷</summary>
                <JsonView data={selectedEvent.payload} compact />
              </details>
              <details className="disclosure">
                <summary>原始事件</summary>
                <JsonView data={selectedEvent} compact />
              </details>
            </div>
          ) : (
            <EmptyState icon={<Eye size={20} />} text="No trace event selected" />
          )}
        </DetailPanel>
      )}
    </Page>
  );
}

function ExecutionBatchesPage() {
  const [searchParams] = useSearchParams();
  const [rows, setRows] = useState<ExecutionBatchRead[]>([]);
  const [selected, setSelected] = useState<ExecutionBatchRead | null>(null);
  const [detail, setDetail] = useState<ExecutionBatchDetailRead | null>(null);
  const [gate, setGate] = useState<CiGateEvaluationRead | null>(null);
  const [ciIntegrations, setCiIntegrations] = useState<CiCdIntegrationRead[]>([]);
  const [selectedCiIntegrationId, setSelectedCiIntegrationId] = useState("");
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState("");
  const [actionNotice, setActionNotice] = useState("");
  const [busyAction, setBusyAction] = useState("");
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [filters, setFilters] = useState({ status: "" });
  const batchIdParam = searchParams.get("batch_id");
  const selectedBatchIdRef = useRef<string | null>(null);
  const selectedCiIntegrationIdRef = useRef("");
  const selectedCiIntegration = useMemo(
    () => ciIntegrations.find((item) => item.integration_id === selectedCiIntegrationId) ?? null,
    [ciIntegrations, selectedCiIntegrationId]
  );

  const load = useCallback(async (silent = false) => {
    if (!silent) setState("loading");
    setError("");
    try {
      const [data, integrationRows] = await Promise.all([
        api.listExecutionBatches({ ...filters, offset: (page - 1) * PAGE_SIZE, limit: PAGE_SIZE + 1 }),
        api.listCiIntegrations()
      ]);
      const pageData = paginateRows(data);
      let pageRows = pageData.rows;
      if (batchIdParam && !pageRows.some((item) => item.batch_id === batchIdParam)) {
        const targetBatch = await api.getExecutionBatch(batchIdParam);
        pageRows = [targetBatch, ...pageRows];
      }
      const currentBatchId = selectedBatchIdRef.current;
      const currentIntegrationId = selectedCiIntegrationIdRef.current;
      const nextSelected = (
        pageRows.find((item) => item.batch_id === batchIdParam) ??
        pageRows.find((item) => item.batch_id === currentBatchId) ??
        null
      );
      const nextSelectedCiIntegrationId = (() => {
        const sameBatch = Boolean(currentBatchId && nextSelected && currentBatchId === nextSelected.batch_id);
        if (sameBatch && currentIntegrationId && integrationRows.some((item) => item.integration_id === currentIntegrationId)) {
          return currentIntegrationId;
        }
        return matchedCiIntegrationIdForBatch(nextSelected, integrationRows);
      })();
      setRows(pageRows);
      setHasNext(pageData.hasNext);
      setCiIntegrations(integrationRows);
      setSelected(nextSelected);
      setSelectedCiIntegrationId(nextSelectedCiIntegrationId);
      setState("ready");
      return { selected: nextSelected, integrationId: nextSelectedCiIntegrationId };
    } catch (err) {
      setError(errorMessage(err));
      setState("error");
      return { selected: null, integrationId: "" };
    }
  }, [batchIdParam, filters, page]);

  const loadDetail = useCallback(async (batchId: string) => {
    const data = await api.getExecutionBatch(batchId);
    setDetail(data);
  }, []);

  const loadGate = useCallback(async (batch: ExecutionBatchRead | null, integrationId: string) => {
    if (!batch || !integrationId) {
      setGate(null);
      return;
    }
    const rows = await api.listCiGateEvaluations(integrationId, batch.batch_id, { limit: 1 });
    setGate(rows[0] ?? null);
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    selectedBatchIdRef.current = selected?.batch_id ?? null;
  }, [selected?.batch_id]);

  useEffect(() => {
    selectedCiIntegrationIdRef.current = selectedCiIntegrationId;
  }, [selectedCiIntegrationId]);

  useEffect(() => {
    if (!selected) {
      setDetail(null);
      setGate(null);
      return;
    }
    loadDetail(selected.batch_id).catch((err) => setError(errorMessage(err)));
  }, [selected?.batch_id, loadDetail]);

  useEffect(() => {
    void loadGate(selected, selectedCiIntegration?.integration_id ?? "")
      .catch((err) => setError(errorMessage(err)));
  }, [loadGate, selected?.batch_id, selectedCiIntegration?.integration_id]);

  const shouldPoll = Boolean(
    rows.some((batch) => isActiveBatchStatus(batch.status)) ||
    (detail?.worker_command && isActiveCommandStatus(detail.worker_command.status)) ||
    detail?.run_details.some((item) => isActiveRunStatus(item.run.status))
  );

  useEffect(() => {
    if (!shouldPoll) return;
    const timer = window.setInterval(() => {
      void refreshBatches(true);
    }, 3000);
    return () => window.clearInterval(timer);
  }, [load, loadDetail, loadGate, selected?.batch_id, shouldPoll]);

  async function refreshBatches(silent = false) {
    const refreshed = await load(silent);
    if (!refreshed.selected) {
      return;
    }
    await Promise.all([
      loadDetail(refreshed.selected.batch_id),
      loadGate(refreshed.selected, refreshed.integrationId)
    ]);
  }

  const handleSelectBatch = useCallback((batch: ExecutionBatchRead) => {
    setSelected(batch);
    setSelectedCiIntegrationId(matchedCiIntegrationIdForBatch(batch, ciIntegrations));
  }, [ciIntegrations]);

  async function cancelSelectedBatch() {
    if (!selected) return;
    setError("");
    setActionNotice("");
    setBusyAction("cancel");
    try {
      const data = await api.cancelExecutionBatch(selected.batch_id);
      setDetail(data);
      setActionNotice(data.status === "cancel_requested" ? `${data.batch_id} 已请求中断运行中任务` : `${data.batch_id} ${data.status}`);
      await refreshBatches(true);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyAction("");
    }
  }

  async function retrySelectedBatch() {
    if (!selected) return;
    setError("");
    setActionNotice("");
    setBusyAction("retry");
    try {
      const result = await api.retryExecutionBatch(selected.batch_id, {
        dispatch_worker: true,
        worker_id: "frontend-batch-retry-worker",
        retry_statuses: ["failed", "error", "cancelled", "blocked"]
      });
      setActionNotice(`${result.batch_id} 已创建重试批次，执行=${result.created_count}`);
      const replacement = await api.getExecutionBatch(result.batch_id);
      setSelected(replacement);
      setDetail(replacement);
      await refreshBatches(true);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyAction("");
    }
  }

  async function openBatchReport(format: "html" | "json", disposition: "inline" | "attachment") {
    if (!selected) return;
    setError("");
    try {
      const url = api.executionBatchReportUrl(selected.batch_id, format, disposition);
      if (disposition === "attachment") {
        await api.downloadFileUrl(url, `${selected.batch_id}.${format}`);
      } else {
        await api.openFileUrl(url);
      }
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function evaluateSelectedGate() {
    if (!selected) return;
    const integration = selectedCiIntegration;
    if (!integration) {
      setActionNotice("未配置 CI 集成");
      return;
    }
    setError("");
    setActionNotice("");
    setBusyAction("gate");
    try {
      const result = await api.evaluateCiGate(integration.integration_id, selected.batch_id);
      setGate(result);
      setActionNotice(`${result.integration_id} 门禁 ${result.status}`);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyAction("");
    }
  }

  return (
    <Page>
      <PageHeader
        title="执行批次"
        subtitle={`${rows.length} batches`}
        actions={
          <>
            {selected && <IconButton icon={<ChevronLeft size={16} />} label="返回列表" onClick={() => setSelected(null)} />}
            <IconButton icon={<RefreshCw size={16} />} label="刷新" onClick={() => void refreshBatches()} />
            <IconButton
              icon={busyAction === "cancel" ? <Loader2 className="spin" size={16} /> : <X size={16} />}
              label="取消批次"
              onClick={() => void cancelSelectedBatch()}
              disabled={!selected || Boolean(busyAction)}
            />
            <IconButton
              icon={busyAction === "retry" ? <Loader2 className="spin" size={16} /> : <RefreshCw size={16} />}
              label="重试批次"
              onClick={() => void retrySelectedBatch()}
              disabled={!selected || Boolean(busyAction)}
            />
            <IconButton
              icon={busyAction === "gate" ? <Loader2 className="spin" size={16} /> : <ShieldCheck size={16} />}
              label="评估门禁"
              onClick={() => void evaluateSelectedGate()}
              disabled={!selected || !selectedCiIntegration || Boolean(busyAction)}
            />
            <IconButton icon={<Eye size={16} />} label="打开报告" onClick={() => openBatchReport("html", "inline")} disabled={!selected} />
            <IconButton icon={<Download size={16} />} label="导出 JSON" onClick={() => openBatchReport("json", "attachment")} disabled={!selected} primary />
          </>
        }
      />
      <Toolbar className="filter-toolbar">
        <Select
          value={filters.status}
          onChange={(value) => { setFilters({ ...filters, status: value }); setPage(1); }}
          options={["queued", "running", "cancel_requested", "passed", "failed", "blocked", "cancelled", "completed"]}
          placeholder="状态"
        />
        <Select
          value={selectedCiIntegrationId}
          onChange={(value) => setSelectedCiIntegrationId(value)}
          options={ciIntegrations.map((integration) => integration.integration_id)}
          placeholder="CI 集成"
        />
      </Toolbar>
      <LoadBanner state={state} error={error} />
      {actionNotice && <NoticeBanner text={actionNotice} />}
      {!selected ? (
        <Panel title="批次列表" icon={<Layers3 size={17} />}>
          <BatchTable rows={rows} onSelect={handleSelectBatch} />
          <PaginationBar page={page} hasNext={hasNext} onPrev={() => setPage((current) => Math.max(1, current - 1))} onNext={() => setPage((current) => current + 1)} />
        </Panel>
      ) : (
        <DetailPanel title="批次证据链" icon={<Boxes size={17} />}>
          {detail ? (
            <>
              <KeyValue label="Batch ID" value={detail.batch_id} />
              <KeyValue label="Status" value={<StatusBadge status={detail.status} />} />
              <KeyValue label="Trace" value={detail.trace_id} />
              <KeyValue label="Requested By" value={detail.requested_by} />
              <KeyValue label="Runs" value={detail.run_ids.length} />
              <KeyValue label="Skipped" value={detail.skipped.length} />
              <KeyValue label="CI Integration" value={selectedCiIntegration?.integration_id ?? "-"} />
              <KeyValue label="CI Repository" value={selectedCiIntegration?.repository_id ?? "-"} />
              <KeyValue label="CI Context" value={selectedCiIntegration?.status_context ?? "-"} />
              <BatchGatePanel gate={gate} onError={(message) => setError(message)} />
              <BatchWorkerCommandPanel command={detail.worker_command ?? null} />
              <BatchSkippedPanel rows={detail.skipped} />
              <BatchRunDetails rows={detail.run_details} />
              <details className="disclosure">
                <summary>批次摘要</summary>
                <JsonView data={detail.summary} />
              </details>
            </>
          ) : (
            <EmptyState icon={<Boxes size={20} />} text="No batch" />
          )}
        </DetailPanel>
      )}
    </Page>
  );
}

function JobsPage() {
  const { pushToast } = useToast();
  const [searchParams] = useSearchParams();
  const commandIdParam = searchParams.get("command_id");
  const [commands, setCommands] = useState<WorkerCommandRead[]>([]);
  const [loopCommands, setLoopCommands] = useState<WorkerCommandRead[]>([]);
  const [jobs, setJobs] = useState<JobQueueRead[]>([]);
  const [batches, setBatches] = useState<ExecutionBatchRead[]>([]);
  const [auditTrail, setAuditTrail] = useState<AuditEventRead[]>([]);
  const [selected, setSelected] = useState<WorkerCommandRead | null>(null);
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busyAction, setBusyAction] = useState("");
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [filters, setFilters] = useState({ command_status: "", command_type: "", target_run_id: "", job_status: "", job_type: "" });

  const load = useCallback(async (silent = false) => {
    if (!silent) setState("loading");
    setError("");
    try {
      let commandRows = await api.listWorkerCommands({
        status: filters.command_status,
        command_type: filters.command_type,
        target_run_id: filters.target_run_id,
        offset: (page - 1) * PAGE_SIZE,
        limit: PAGE_SIZE + 1
      });
      if (commandIdParam && !commandRows.some((command) => command.command_id === commandIdParam)) {
        const target = await api.getWorkerCommand(commandIdParam);
        commandRows = [target, ...commandRows];
      }
      const [jobRows, batchRows, loopRows] = await Promise.all([
        api.listJobs({
          run_id: filters.target_run_id,
          status: filters.job_status,
          job_type: filters.job_type,
          limit: 200
        }),
        api.listExecutionBatches({ limit: 200 }),
        api.listWorkerCommands({ command_type: "sync_code_repair_statuses", limit: 20 })
      ]);
      const pageData = paginateRows(commandRows);
      setCommands(pageData.rows);
      setLoopCommands(loopRows);
      setHasNext(pageData.hasNext);
      setJobs(jobRows);
      setBatches(batchRows);
      setSelected((current) => (
        pageData.rows.find((command) => command.command_id === commandIdParam) ??
        pageData.rows.find((command) => command.command_id === current?.command_id) ??
        null
      ));
      setState("ready");
    } catch (err) {
      setError(errorMessage(err));
      setState("error");
    }
  }, [commandIdParam, filters, page]);

  useEffect(() => {
    void load();
  }, [load]);

  const selectedJobs = useMemo(() => {
    if (!selected) return jobs.slice(0, 20);
    const directRows = jobs.filter((job) => (
      job.worker_command_id === selected.command_id ||
      (selected.target_job_id && job.job_id === selected.target_job_id) ||
      (selected.target_run_id && job.run_id === selected.target_run_id)
    ));
    if (directRows.length) return directRows;
    return jobs.filter((job) => job.trace_id === selected.trace_id).slice(0, 20);
  }, [jobs, selected]);

  useEffect(() => {
    let cancelled = false;

    async function loadJobAuditTrail() {
      const auditRequests: Array<Promise<AuditEventRead[]>> = [];
      if (selected) {
        auditRequests.push(api.listAuditEvents({ resource_type: "worker_command", resource_id: selected.command_id, limit: 20 }));
      }
      for (const job of selectedJobs.slice(0, 5)) {
        auditRequests.push(api.listAuditEvents({ resource_type: "job_queue", resource_id: job.job_id, limit: 20 }));
        if (job.run_id) {
          auditRequests.push(api.listAuditEvents({ resource_type: "execution_run", resource_id: job.run_id, limit: 20 }));
        }
      }
      if (!auditRequests.length) {
        setAuditTrail([]);
        return;
      }
      const rows = await Promise.all(auditRequests);
      if (!cancelled) {
        setAuditTrail(dedupeAuditEvents(rows.flat()).slice(0, 30));
      }
    }

    loadJobAuditTrail().catch((err) => {
      if (!cancelled) setError(errorMessage(err));
    });

    return () => {
      cancelled = true;
    };
  }, [selected?.command_id, selectedJobs]);

  const shouldPoll = commands.some((command) => isActiveCommandStatus(command.status)) ||
    jobs.some((job) => isActiveJobStatus(job.status));
  const activeCommands = commands.filter((command) => isActiveCommandStatus(command.status));
  const failedCommands = commands.filter((command) => ["failed", "error"].includes(command.status));
  const activeJobs = jobs.filter((job) => isActiveJobStatus(job.status));
  const failedJobs = jobs.filter((job) => ["failed", "error", "blocked"].includes(job.status));
  const completedJobs = jobs.filter((job) => ["passed", "cancelled"].includes(job.status));
  const activeLoopCommand = loopCommands.find((command) => isActiveCommandStatus(command.status)) ?? null;
  const latestLoopCommand = loopCommands[0] ?? null;
  const recentActivity = [...activeJobs, ...jobs]
    .sort((left, right) => new Date(right.updated_at ?? right.created_at ?? "").getTime() - new Date(left.updated_at ?? left.created_at ?? "").getTime())
    .slice(0, 6);

  useEffect(() => {
    if (!shouldPoll) return;
    const timer = window.setInterval(() => {
      void load(true);
    }, 3000);
    return () => window.clearInterval(timer);
  }, [load, shouldPoll]);

  async function refreshJobs() {
    await load();
  }

  async function cancelSelectedCommand() {
    if (!selected) return;
    setError("");
    setNotice("");
    setBusyAction("cancel");
    try {
      const result = await api.cancelWorkerCommand(selected.command_id);
      setSelected(result.command);
      setNotice(`${result.command.command_id} ${result.command.status}`);
      pushToast(`${result.command.command_id} 已请求取消`, "success");
      await load(true);
    } catch (err) {
      const message = errorMessage(err);
      setError(message);
      pushToast(message, "error");
    } finally {
      setBusyAction("");
    }
  }

  async function retrySelectedCommand() {
    if (!selected) return;
    setError("");
    setNotice("");
    setBusyAction("retry");
    try {
      const result = await api.retryWorkerCommand(selected.command_id);
      const replacement = result.replacement_command;
      setSelected(replacement ?? result.command);
      setNotice(replacement ? `${replacement.command_id} ${replacement.status}，重试来源=${selected.command_id}` : `${result.command.command_id} 已请求重试`);
      pushToast(replacement ? `${replacement.command_id} 已创建重试命令` : `${result.command.command_id} 已请求重试`, "success");
      await load(true);
    } catch (err) {
      const message = errorMessage(err);
      setError(message);
      pushToast(message, "error");
    } finally {
      setBusyAction("");
    }
  }

  async function triggerCodeRepairLoopSync() {
    setError("");
    setNotice("");
    setBusyAction("loop-sync");
    try {
      const result = await api.createWorkerCommand({
        command_type: "sync_code_repair_statuses",
        worker_id: "frontend-loop-sync-worker",
        max_jobs: 1,
        payload: {
          source: "jobs_page",
          manual: true,
          limit: 50,
          statuses: ["pr_opened", "regression_running", "regression_passed", "merge_failed"]
        }
      });
      setLoopCommands((current) => [result, ...current.filter((command) => command.command_id !== result.command_id)]);
      setNotice(`${result.command_id} ${result.status}，Loop 同步已投递`);
      pushToast("Loop 同步已投递", "success");
      await load(true);
    } catch (err) {
      const message = errorMessage(err);
      setError(message);
      pushToast(message, "error");
    } finally {
      setBusyAction("");
    }
  }

  const selectedBatchId = selected ? recordStringValue(selected.payload, "batch_id") : null;
  const selectedSuiteId = selected ? recordStringValue(selected.payload, "suite_id") : null;

  return (
    <Page>
      <PageHeader
        title="任务进度中心"
        subtitle={`${activeCommands.length} active commands / ${activeJobs.length} active jobs · 第 ${page} 页`}
        actions={
          <>
            {selected && <IconButton icon={<ChevronLeft size={16} />} label="返回列表" onClick={() => setSelected(null)} />}
            <IconButton icon={<RefreshCw size={16} />} label="刷新" onClick={() => void refreshJobs()} />
            <IconButton
              icon={busyAction === "cancel" ? <Loader2 className="spin" size={16} /> : <X size={16} />}
              label="取消命令"
              onClick={() => void cancelSelectedCommand()}
              disabled={!selected || !isActiveCommandStatus(selected.status) || Boolean(busyAction)}
            />
            <IconButton
              icon={busyAction === "retry" ? <Loader2 className="spin" size={16} /> : <RefreshCw size={16} />}
              label="重试命令"
              onClick={() => void retrySelectedCommand()}
              disabled={!selected || !isRetriableCommandStatus(selected.status) || Boolean(busyAction)}
              primary
            />
          </>
        }
      />
      <Toolbar className="filter-toolbar">
        <Select
          value={filters.command_status}
          onChange={(value) => {
            setPage(1);
            setFilters((current) => ({ ...current, command_status: value }));
          }}
          options={["queued", "running", "cancel_requested", "completed", "failed", "error", "cancelled"]}
          placeholder="命令状态"
        />
        <Select
          value={filters.command_type}
          onChange={(value) => {
            setPage(1);
            setFilters((current) => ({ ...current, command_type: value }));
          }}
          options={workerCommandTypes}
          placeholder="命令类型"
        />
        <Select
          value={filters.job_status}
          onChange={(value) => {
            setPage(1);
            setFilters((current) => ({ ...current, job_status: value }));
          }}
          options={["queued", "running", "cancel_requested", "passed", "failed", "error", "blocked", "cancelled"]}
          placeholder="任务状态"
        />
        <Select
          value={filters.job_type}
          onChange={(value) => {
            setPage(1);
            setFilters((current) => ({ ...current, job_type: value }));
          }}
          options={jobTypes}
          placeholder="任务类型"
        />
        <Input
          value={filters.target_run_id}
          onChange={(value) => {
            setPage(1);
            setFilters((current) => ({ ...current, target_run_id: value }));
          }}
          icon={<Search size={15} />}
          placeholder="目标执行"
        />
      </Toolbar>
      <LoadBanner state={state} error={error} />
      {notice && <NoticeBanner text={notice} />}
      <section className="metric-grid job-metric-grid">
        <Metric icon={<Wrench size={18} />} label="活跃命令" value={activeCommands.length} />
        <Metric icon={<Layers3 size={18} />} label="活跃任务" value={activeJobs.length} />
        <Metric icon={<CheckCircle2 size={18} />} label="已完成任务" value={completedJobs.length} tone="success" />
        <Metric icon={<AlertTriangle size={18} />} label="失败/阻断" value={failedCommands.length + failedJobs.length} tone="danger" />
      </section>
      {!selected && (
        <LoopSyncPanel
          activeCommand={activeLoopCommand}
          latestCommand={latestLoopCommand}
          totalCommands={loopCommands.length}
          busy={busyAction === "loop-sync"}
          onSync={() => void triggerCodeRepairLoopSync()}
        />
      )}
      {!selected && (
        <Panel title="最近活动" icon={<Activity size={17} />}>
          <div className="job-activity-list">
            {recentActivity.map((job) => (
              <div className="job-activity-item" key={`${job.job_id}-${job.updated_at ?? job.created_at ?? ""}`}>
                <div>
                  <strong className="mono">{job.job_id}</strong>
                  <span>{job.job_type} · {formatDate(job.updated_at ?? job.created_at)}</span>
                </div>
                <Badge value={job.status} />
              </div>
            ))}
            {!recentActivity.length && <EmptyState icon={<Layers3 size={20} />} text="No job record" />}
          </div>
        </Panel>
      )}
      {!selected ? (
        <Panel title="Worker 命令" icon={<Wrench size={17} />}>
          <table className="data-table worker-command-table">
            <thead>
              <tr>
                <th>{displayText("Command")}</th>
                <th>{displayText("Type")}</th>
                <th>{displayText("Status")}</th>
                <th>{displayText("Worker")}</th>
                <th>{displayText("Progress")}</th>
                <th>{displayText("Run")}</th>
              </tr>
            </thead>
            <tbody>
              {commands.map((command) => (
                <tr
                  key={command.command_id}
                  onClick={() => setSelected(command)}
                >
                  <td className="mono">{command.command_id}</td>
                  <td>{command.command_type}</td>
                  <td><Badge value={command.status} /></td>
                  <td>{command.worker_id}</td>
                  <td><WorkerCommandProgress command={command} /></td>
                  <td className="mono">{command.target_run_id ?? "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!commands.length && <EmptyState icon={<Wrench size={20} />} text="No worker commands" />}
          <PaginationBar page={page} hasNext={hasNext} onPrev={() => setPage((current) => Math.max(1, current - 1))} onNext={() => setPage((current) => current + 1)} />
        </Panel>
      ) : (
        <DetailPanel title="命令详情" icon={<Boxes size={17} />}>
          {selected ? (
            <>
              <KeyValue label="Command ID" value={selected.command_id} />
              <KeyValue label="Status" value={<StatusBadge status={selected.status} />} />
              <KeyValue label="Type" value={selected.command_type} />
              <KeyValue label="Worker" value={selected.worker_id} />
              <KeyValue label="Trace" value={selected.trace_id} />
              <KeyValue
                label="Target Run"
                value={selected.target_run_id ? <Link to={`/runs?run_id=${encodeURIComponent(selected.target_run_id)}`}>{selected.target_run_id}</Link> : "-"}
              />
              <KeyValue label="Target Job" value={selected.target_job_id ?? "-"} />
              <KeyValue
                label="Batch"
                value={selectedBatchId ? <Link to={`/execution-batches?batch_id=${encodeURIComponent(selectedBatchId)}`}>{selectedBatchId}</Link> : "-"}
              />
              <KeyValue label="Suite" value={selectedSuiteId ?? "-"} />
              <KeyValue label="Requested By" value={selected.requested_by} />
              <KeyValue label="Max Jobs" value={selected.max_jobs} />
              <KeyValue label="Progress" value={<WorkerCommandProgress command={selected} />} />
              <KeyValue label="Started" value={formatDate(selected.started_at)} />
              <KeyValue label="Finished" value={formatDate(selected.finished_at)} />
              <JobStatusPanel batches={batches} rows={selectedJobs} />
              <AuditTrailPanel rows={auditTrail} />
              {selected.error && <pre className="error-block">{selected.error}</pre>}
              <details className="disclosure">
                <summary>载荷</summary>
                <JsonView data={selected.payload} compact />
              </details>
              <details className="disclosure">
                <summary>结果</summary>
                <JsonView data={selected.result} compact />
              </details>
            </>
          ) : (
            <>
              <JobStatusPanel batches={batches} rows={jobs.slice(0, 20)} />
              <AuditTrailPanel rows={auditTrail} />
            </>
          )}
        </DetailPanel>
      )}
    </Page>
  );
}

function LoopSyncPanel({
  activeCommand,
  latestCommand,
  totalCommands,
  busy,
  onSync
}: {
  activeCommand: WorkerCommandRead | null;
  latestCommand: WorkerCommandRead | null;
  totalCommands: number;
  busy: boolean;
  onSync: () => void;
}) {
  const displayCommand = activeCommand ?? latestCommand;
  const result = asJsonRecord(displayCommand?.result);
  const processedChanges = displayCommand
    ? jsonNumberField(result, "processed_changes", jsonNumberField(result, "processed_jobs", 0))
    : 0;
  const status = activeCommand?.status ?? latestCommand?.status ?? "idle";

  return (
    <Panel title="Loop 同步" icon={<RefreshCw size={17} />}>
      <div className="loop-sync-panel">
        <div className="loop-sync-head">
          <div>
            <strong>代码修复状态 Loop</strong>
            <span>sync_code_repair_statuses · 最近 {totalCommands} 条</span>
          </div>
          <IconButton
            icon={busy ? <Loader2 className="spin" size={16} /> : <RefreshCw size={16} />}
            label="同步一轮"
            onClick={onSync}
            disabled={busy}
            primary
          />
        </div>
        <div className="loop-sync-grid">
          <KeyValue label="状态" value={<Badge value={status} />} />
          <KeyValue
            label="最近命令"
            value={latestCommand ? <Link className="mono" to={`/jobs?command_id=${encodeURIComponent(latestCommand.command_id)}`}>{latestCommand.command_id}</Link> : "-"}
          />
          <KeyValue label="进度" value={displayCommand ? <WorkerCommandProgress command={displayCommand} /> : "-"} />
          <KeyValue label="处理变更" value={String(processedChanges)} />
          <KeyValue label="Worker" value={displayCommand?.worker_id ?? "-"} />
          <KeyValue label="更新时间" value={formatDate(displayCommand?.updated_at ?? displayCommand?.created_at)} />
        </div>
      </div>
    </Panel>
  );
}

const approvalInboxTabs: Array<{ view: ApprovalInboxView; label: string; hint: string }> = [
  { view: "pending_for_me", label: "我待审批", hint: "按当前账号角色筛选待处理审批" },
  { view: "requested_by_me", label: "我发起", hint: "当前账号提交的审批请求" },
  { view: "processed", label: "已处理", hint: "当前账号已经审批过的记录" }
];
const approvalRuleStatusOptions = ["active", "inactive"] as const;

function defaultApprovalRuleForm(rule?: ApprovalRuleRead) {
  return {
    rule_id: rule?.rule_id ?? "",
    name: rule?.name ?? "",
    resource_type: rule?.resource_type ?? "repair_suggestion",
    action: rule?.action ?? "approve_repair",
    risk_flags: (rule?.risk_flags ?? ["write_data"]).join(", "),
    required_role: rule?.required_role ?? "reviewer",
    status: rule?.status ?? "active",
    priority: String(rule?.priority ?? 100),
    notes: rule?.notes ?? ""
  };
}

function approvalRulePayload(form: ReturnType<typeof defaultApprovalRuleForm>): ApprovalRuleCreate {
  const priority = Number.parseInt(form.priority, 10);
  return {
    rule_id: form.rule_id.trim() || undefined,
    name: form.name.trim(),
    resource_type: form.resource_type.trim(),
    action: form.action.trim(),
    risk_flags: splitCsv(form.risk_flags),
    required_role: form.required_role.trim(),
    status: form.status === "inactive" ? "inactive" : "active",
    priority: Number.isFinite(priority) ? priority : 100,
    notes: form.notes.trim() || null
  };
}

function ApprovalsPage() {
  const [searchParams] = useSearchParams();
  const { pushToast } = useToast();
  const approvalIdParam = searchParams.get("approval_id");
  const [inboxView, setInboxView] = useState<ApprovalInboxView>("pending_for_me");
  const [approvals, setApprovals] = useState<ApprovalRequestRead[]>([]);
  const [risks, setRisks] = useState<RiskEvaluationRead[]>([]);
  const [selected, setSelected] = useState<ApprovalRequestRead | null>(null);
  const [timeline, setTimeline] = useState<ApprovalTimelineEventRead[]>([]);
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [actorSummary, setActorSummary] = useState("");
  const [rules, setRules] = useState<ApprovalRuleRead[]>([]);
  const [rulesOpen, setRulesOpen] = useState(false);
  const [ruleForm, setRuleForm] = useState(defaultApprovalRuleForm());
  const [editingRuleId, setEditingRuleId] = useState("");
  const [ruleBusy, setRuleBusy] = useState(false);
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busyAction, setBusyAction] = useState("");
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [filters, setFilters] = useState({ status: "", required_role: "", resource_type: "", resource_id: "", decision: "" });
  const [decisionForm, setDecisionForm] = useState({ reason: "", conditions: "" });

  const load = useCallback(async () => {
    setState("loading");
    setError("");
    try {
      const [inbox, riskRows] = await Promise.all([
        api.getApprovalInbox(inboxView, {
          status: filters.status,
          required_role: filters.required_role,
          resource_type: filters.resource_type,
          resource_id: filters.resource_id,
          offset: (page - 1) * PAGE_SIZE,
          limit: PAGE_SIZE + 1
        }),
        api.listRiskEvaluations({
          decision: filters.decision,
          resource_type: filters.resource_type,
          resource_id: filters.resource_id,
          offset: (page - 1) * PAGE_SIZE,
          limit: PAGE_SIZE + 1
        })
      ]);
      let approvalRows = inbox.rows;
      if (approvalIdParam && !approvalRows.some((approval) => approval.approval_id === approvalIdParam)) {
        const target = await api.getApprovalRequest(approvalIdParam);
        approvalRows = [target, ...approvalRows];
      }
      const pageData = paginateRows(approvalRows);
      setApprovals(pageData.rows);
      setHasNext(pageData.hasNext);
      setCounts(inbox.counts);
      setActorSummary(`${inbox.actor} · ${inbox.roles.join(", ") || "无角色"}`);
      setRisks(riskRows);
      setSelected((current) => (
        pageData.rows.find((item) => item.approval_id === approvalIdParam) ??
        pageData.rows.find((item) => item.approval_id === current?.approval_id) ??
        null
      ));
      setState("ready");
    } catch (err) {
      const message = errorMessage(err);
      setError(message);
      pushToast(message, "error");
      setState("error");
    }
  }, [approvalIdParam, filters, inboxView, page, pushToast]);

  const loadRules = useCallback(async () => {
    try {
      setRules(await api.listApprovalRules());
    } catch (err) {
      const message = errorMessage(err);
      setError(message);
      pushToast(message, "error");
    }
  }, [pushToast]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (rulesOpen) void loadRules();
  }, [loadRules, rulesOpen]);

  const selectedRisk = useMemo(() => (
    selected ? risks.find((risk) => risk.evaluation_id === selected.risk_evaluation_id) ?? null : null
  ), [risks, selected?.risk_evaluation_id]);

  useEffect(() => {
    if (!selected || selectedRisk) {
      return;
    }
    let cancelled = false;
    api.listRiskEvaluations({
      resource_type: selected.resource_type,
      resource_id: selected.resource_id,
      limit: 100
    })
      .then((rows) => {
        if (cancelled || !rows.length) return;
        setRisks((current) => {
          const next = [...current];
          const seen = new Set(current.map((item) => item.evaluation_id));
          for (const row of rows) {
            if (!seen.has(row.evaluation_id)) {
              seen.add(row.evaluation_id);
              next.push(row);
            }
          }
          return next;
        });
      })
      .catch((err) => {
        const message = errorMessage(err);
        setError(message);
        pushToast(message, "error");
      });
    return () => {
      cancelled = true;
    };
  }, [selected?.approval_id, selected?.resource_id, selected?.resource_type, selectedRisk, pushToast]);

  useEffect(() => {
    if (!selected) {
      setTimeline([]);
      return;
    }
    api.getApprovalTimeline(selected.approval_id)
      .then((rows) => setTimeline(rows))
      .catch((err) => {
        const message = errorMessage(err);
        setError(message);
        pushToast(message, "error");
      });
  }, [selected?.approval_id, pushToast]);

  async function decideSelected(decision: ApprovalDecisionCreate["decision"]) {
    if (!selected) return;
    const reason = decisionForm.reason.trim();
    if (!reason) {
      const message = decision === "rejected" ? "退回原因不能为空" : "审批意见不能为空";
      setError(message);
      pushToast(message, "error");
      return;
    }
    setError("");
    setNotice("");
    setBusyAction(decision);
    try {
      const result = await api.decideApproval(selected.approval_id, {
        decision,
        decided_by: "user:frontend_operator",
        reason,
        conditions: splitCsv(decisionForm.conditions)
      });
      const [refreshed, timelineRows] = await Promise.all([
        api.getApprovalRequest(selected.approval_id),
        api.getApprovalTimeline(selected.approval_id)
      ]);
      setSelected(refreshed);
      setTimeline(timelineRows);
      setNotice(`${result.approval_id} ${displayText(result.decision)}`);
      setDecisionForm({ reason: "", conditions: "" });
      pushToast(decision === "approved" ? "审批已通过" : "审批已退回", "success");
      await load();
      setSelected(refreshed);
    } catch (err) {
      const message = errorMessage(err);
      setError(message);
      pushToast(message, "error");
    } finally {
      setBusyAction("");
    }
  }

  async function saveRule(event: FormEvent) {
    event.preventDefault();
    setRuleBusy(true);
    setError("");
    try {
      const payload = approvalRulePayload(ruleForm);
      if (editingRuleId) {
        await api.updateApprovalRule(editingRuleId, payload);
        pushToast("审批规则已更新", "success");
      } else {
        await api.createApprovalRule(payload);
        pushToast("审批规则已创建", "success");
      }
      setRuleForm(defaultApprovalRuleForm());
      setEditingRuleId("");
      await loadRules();
    } catch (err) {
      const message = errorMessage(err);
      setError(message);
      pushToast(message, "error");
    } finally {
      setRuleBusy(false);
    }
  }

  const currentTab = approvalInboxTabs.find((tab) => tab.view === inboxView) ?? approvalInboxTabs[0];
  const canDecide = Boolean(selected && selected.status === "requested" && !busyAction);

  return (
    <Page>
      <PageHeader
        title="审批待办中心"
        subtitle={`${currentTab.label} · ${approvals.length} 条记录 · 第 ${page} 页${actorSummary ? ` · ${actorSummary}` : ""}`}
        actions={
          <>
            {selected && <IconButton icon={<ChevronLeft size={16} />} label="返回列表" onClick={() => setSelected(null)} />}
            <IconButton icon={<ShieldCheck size={16} />} label="规则配置" onClick={() => setRulesOpen(true)} />
            <IconButton icon={<RefreshCw size={16} />} label="刷新" onClick={() => void load()} />
            <IconButton
              icon={busyAction === "approved" ? <Loader2 className="spin" size={16} /> : <CheckCircle2 size={16} />}
              label="通过"
              onClick={() => void decideSelected("approved")}
              disabled={!canDecide}
              primary
            />
            <IconButton
              icon={busyAction === "rejected" ? <Loader2 className="spin" size={16} /> : <X size={16} />}
              label="退回"
              onClick={() => void decideSelected("rejected")}
              disabled={!canDecide}
            />
          </>
        }
      />
      <div className="approval-inbox-tabs" role="tablist" aria-label="审批待办视图">
        {approvalInboxTabs.map((tab) => (
          <button
            key={tab.view}
            className={tab.view === inboxView ? "active" : ""}
            type="button"
            role="tab"
            aria-selected={tab.view === inboxView}
            title={tab.hint}
            onClick={() => {
              setInboxView(tab.view);
              setPage(1);
              setSelected(null);
            }}
          >
            <span>{tab.label}</span>
            <strong>{counts[tab.view] ?? 0}</strong>
          </button>
        ))}
      </div>
      <Toolbar className="filter-toolbar">
        <Select
          value={filters.status}
          onChange={(value) => {
            setPage(1);
            setFilters((current) => ({ ...current, status: value }));
          }}
          options={approvalStatuses}
          placeholder="全部状态"
        />
        <Select
          value={filters.decision}
          onChange={(value) => {
            setPage(1);
            setFilters((current) => ({ ...current, decision: value }));
          }}
          options={riskDecisions}
          placeholder="风险决策"
        />
        <Input
          value={filters.required_role}
          onChange={(value) => {
            setPage(1);
            setFilters((current) => ({ ...current, required_role: value }));
          }}
          icon={<ShieldCheck size={15} />}
          placeholder="必需角色"
        />
        <Input
          value={filters.resource_type}
          onChange={(value) => {
            setPage(1);
            setFilters((current) => ({ ...current, resource_type: value }));
          }}
          icon={<Search size={15} />}
          placeholder="资源类型"
        />
        <Input
          value={filters.resource_id}
          onChange={(value) => {
            setPage(1);
            setFilters((current) => ({ ...current, resource_id: value }));
          }}
          icon={<Search size={15} />}
          placeholder="资源 ID"
        />
      </Toolbar>
      <LoadBanner state={state} error={error} />
      {notice && <NoticeBanner text={notice} />}
      {!selected ? (
        <Panel title="审批请求" icon={<CheckCircle2 size={17} />}>
          <table className="data-table approval-table">
            <thead>
              <tr>
                <th>{displayText("Approval")}</th>
                <th>{displayText("Status")}</th>
                <th>{displayText("Role")}</th>
                <th>{displayText("Resource")}</th>
                <th>{displayText("Action")}</th>
                <th>{displayText("Requested By")}</th>
                <th>{displayText("Created")}</th>
              </tr>
            </thead>
            <tbody>
              {approvals.map((approval) => (
                <tr
                  key={approval.approval_id}
                  onClick={() => setSelected(approval)}
                >
                  <td className="mono truncate" title={approval.approval_id}>{approval.approval_id}</td>
                  <td><Badge value={approval.status} /></td>
                  <td>{approval.required_role}</td>
                  <td className="mono truncate" title={`${approval.resource_type}:${approval.resource_id}`}>
                    {approval.resource_type}:{approval.resource_id}
                  </td>
                  <td className="truncate" title={approval.action}>{approval.action}</td>
                  <td className="truncate" title={approval.requested_by}>{approval.requested_by}</td>
                  <td>{formatDate(approval.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <PaginationBar page={page} hasNext={hasNext} onPrev={() => setPage((current) => Math.max(1, current - 1))} onNext={() => setPage((current) => current + 1)} />
          {!approvals.length && <EmptyState icon={<CheckCircle2 size={20} />} text="No approval requests" />}
        </Panel>
      ) : (
        <DetailPanel title="审批详情" icon={<Archive size={17} />}>
          <>
            <KeyValue label="Approval ID" value={selected.approval_id} />
            <KeyValue label="Status" value={<StatusBadge status={selected.status} />} />
            <KeyValue label="Requested By" value={selected.requested_by} />
            <KeyValue label="Required Role" value={selected.required_role} />
            <KeyValue label="Action" value={selected.action} />
            <KeyValue label="Resource" value={resourceLink(selected.resource_type, selected.resource_id)} />
            <KeyValue label="Created" value={formatDate(selected.created_at)} />
            <KeyValue label="Updated" value={formatDate(selected.updated_at)} />
            <KeyValue label="Expires" value={formatDate(selected.expires_at)} />
            <KeyValue label="Risk Evaluation" value={selected.risk_evaluation_id} />
            {selected.decision && (
              <div className="approval-decision-summary">
                <KeyValue label="Decision" value={<Badge value={selected.decision.decision} />} />
                <KeyValue label="By" value={selected.decision.decided_by} />
                <KeyValue label="Time" value={formatDate(selected.decision.decided_at)} />
                <KeyValue label={selected.decision.decision === "rejected" ? "退回原因" : "审批意见"} value={selected.decision.reason || "-"} />
              </div>
            )}
            {selected.status === "requested" && (
              <div className="approval-decision-form">
                <label className="field">
                  <span>审批意见 / 退回原因</span>
                  <textarea
                    className="json-editor small-editor"
                    value={decisionForm.reason}
                    placeholder="通过时填写审批意见；退回时填写明确原因"
                    onChange={(event) => setDecisionForm({ ...decisionForm, reason: event.currentTarget.value })}
                  />
                </label>
                <Input
                  label="Conditions"
                  value={decisionForm.conditions}
                  placeholder="多个条件用逗号分隔"
                  onChange={(value) => setDecisionForm({ ...decisionForm, conditions: value })}
                />
              </div>
            )}
            {selectedRisk ? (
              <details className="disclosure" open>
                <summary>风险评估</summary>
                <div className="stack">
                  <KeyValue label="Decision" value={<Badge value={selectedRisk.decision} />} />
                  <KeyValue label="Risk Flags" value={selectedRisk.risk_flags.join(", ") || "-"} />
                  <KeyValue label="Required Roles" value={selectedRisk.required_approval_roles.join(", ") || "-"} />
                  <pre className="code-block">{selectedRisk.reasons.join("\n")}</pre>
                  <JsonView data={selectedRisk.payload} compact />
                </div>
              </details>
            ) : (
              <EmptyState icon={<ShieldCheck size={20} />} text="No matched risk evaluation" />
            )}
            <ApprovalTimelinePanel rows={timeline} />
            <details className="disclosure">
              <summary>审批 Payload</summary>
              <JsonView data={selected.payload} compact />
            </details>
          </>
        </DetailPanel>
      )}
      <ApprovalRulesModal
        open={rulesOpen}
        rules={rules}
        form={ruleForm}
        editingRuleId={editingRuleId}
        busy={ruleBusy}
        onClose={() => setRulesOpen(false)}
        onEdit={(rule) => {
          setEditingRuleId(rule.rule_id);
          setRuleForm(defaultApprovalRuleForm(rule));
        }}
        onReset={() => {
          setEditingRuleId("");
          setRuleForm(defaultApprovalRuleForm());
        }}
        onChange={setRuleForm}
        onSubmit={saveRule}
      />
    </Page>
  );
}

function ApprovalTimelinePanel({ rows }: { rows: ApprovalTimelineEventRead[] }) {
  if (!rows.length) {
    return (
      <div className="job-panel">
        <div className="artifact-title">审批记录时间线</div>
        <EmptyState icon={<Clock3 size={20} />} text="暂无审批记录" />
      </div>
    );
  }

  return (
    <div className="job-panel">
      <div className="artifact-title">审批记录时间线</div>
      <div className="approval-timeline">
        {rows.map((event) => {
          const reason = stringValue(event.details.reason);
          const conditions = Array.isArray(event.details.conditions) ? event.details.conditions.map(String) : [];
          const reasons = Array.isArray(event.details.reasons) ? event.details.reasons.map(String) : [];
          return (
            <div className={`approval-timeline-item ${event.kind}`} key={event.event_id}>
              <div className="approval-timeline-dot" />
              <div className="approval-timeline-card">
                <div className="job-card-head">
                  <div>
                    <div className="event-title">{displayText(event.title)}</div>
                    <div className="event-subtitle">{event.actor || "-"} · {formatDate(event.occurred_at)}</div>
                  </div>
                  {event.outcome && <Badge value={event.outcome} />}
                </div>
                <div className="audit-resource">
                  <span>{event.resource_type}</span>
                  <strong className="mono">{event.resource_id}</strong>
                </div>
                {reason && <p className="timeline-note">{reason}</p>}
                {!!conditions.length && <p className="timeline-note">条件：{conditions.join(" / ")}</p>}
                {!!reasons.length && <p className="timeline-note">{reasons.join(" / ")}</p>}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function ApprovalRulesModal({
  open,
  rules,
  form,
  editingRuleId,
  busy,
  onClose,
  onEdit,
  onReset,
  onChange,
  onSubmit
}: {
  open: boolean;
  rules: ApprovalRuleRead[];
  form: ReturnType<typeof defaultApprovalRuleForm>;
  editingRuleId: string;
  busy: boolean;
  onClose: () => void;
  onEdit: (rule: ApprovalRuleRead) => void;
  onReset: () => void;
  onChange: (form: ReturnType<typeof defaultApprovalRuleForm>) => void;
  onSubmit: (event: FormEvent) => void;
}) {
  return (
    <Modal open={open} title="审批规则配置" onClose={onClose} wide>
      <div className="approval-rules-layout">
        <div className="approval-rules-list">
          <div className="artifact-title">已配置规则</div>
          <table className="data-table compact-table approval-rule-table">
            <thead>
              <tr>
                <th>规则</th>
                <th>状态</th>
                <th>资源</th>
                <th>动作</th>
                <th>角色</th>
              </tr>
            </thead>
            <tbody>
              {rules.map((rule) => (
                <tr key={rule.rule_id} className={rule.rule_id === editingRuleId ? "selected" : ""} onClick={() => onEdit(rule)}>
                  <td>
                    <div className="case-title-cell">
                      <strong>{rule.name}</strong>
                      <span className="mono">{rule.rule_id}</span>
                    </div>
                  </td>
                  <td><Badge value={rule.status} /></td>
                  <td className="mono truncate" title={rule.resource_type}>{rule.resource_type}</td>
                  <td className="truncate" title={rule.action}>{rule.action}</td>
                  <td>{rule.required_role}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!rules.length && <EmptyState icon={<ShieldCheck size={20} />} text="暂无审批规则" />}
        </div>
        <form className="modal-form form-grid approval-rule-form" onSubmit={onSubmit}>
          <Input label="规则 ID" value={form.rule_id} disabled={Boolean(editingRuleId)} placeholder="留空自动生成" onChange={(value) => onChange({ ...form, rule_id: value })} />
          <Input label="规则名称" value={form.name} required onChange={(value) => onChange({ ...form, name: value })} />
          <Input label="资源类型" value={form.resource_type} required onChange={(value) => onChange({ ...form, resource_type: value })} />
          <Input label="动作" value={form.action} required onChange={(value) => onChange({ ...form, action: value })} />
          <Input label="风险标记" value={form.risk_flags} placeholder="write_data, permission_change" onChange={(value) => onChange({ ...form, risk_flags: value })} />
          <Input label="审批角色" value={form.required_role} required onChange={(value) => onChange({ ...form, required_role: value })} />
          <Select label="状态" value={form.status} options={approvalRuleStatusOptions} onChange={(value) => onChange({ ...form, status: value === "inactive" ? "inactive" : "active" })} />
          <Input label="优先级" value={form.priority} type="number" onChange={(value) => onChange({ ...form, priority: value })} />
          <label className="field wide-field">
            <span>说明</span>
            <textarea className="json-editor small-editor" value={form.notes} onChange={(event) => onChange({ ...form, notes: event.currentTarget.value })} />
          </label>
          <FormActions wide>
            <IconButton icon={busy ? <Loader2 className="spin" size={16} /> : <Save size={16} />} label={editingRuleId ? "更新规则" : "创建规则"} type="submit" primary disabled={busy} />
            <IconButton icon={<Plus size={16} />} label="新建" onClick={onReset} disabled={busy} />
          </FormActions>
        </form>
      </div>
    </Modal>
  );
}

function RunsPage() {
  const [searchParams] = useSearchParams();
  const targetRunId = searchParams.get("run_id");
  const [rows, setRows] = useState<ExecutionRunRead[]>([]);
  const [selected, setSelected] = useState<ExecutionRunRead | null>(null);
  const [artifacts, setArtifacts] = useState<ExecutionRunArtifactRead[]>([]);
  const [assertionReviews, setAssertionReviews] = useState<AssertionReviewRead[]>([]);
  const [failureClassifications, setFailureClassifications] = useState<FailureClassificationRead[]>([]);
  const [repairSuggestions, setRepairSuggestions] = useState<RepairSuggestionRead[]>([]);
  const [repairApplications, setRepairApplications] = useState<RepairApplicationRead[]>([]);
  const [codeRepairChanges, setCodeRepairChanges] = useState<CodeRepairChangeRead[]>([]);
  const [approvalRequests, setApprovalRequests] = useState<ApprovalRequestRead[]>([]);
  const [dryRuns, setDryRuns] = useState<DryRunRead[]>([]);
  const [jobs, setJobs] = useState<JobQueueRead[]>([]);
  const [commands, setCommands] = useState<WorkerCommandRead[]>([]);
  const [autoHealingCommand, setAutoHealingCommand] = useState<WorkerCommandRead | null>(null);
  const [auditTrail, setAuditTrail] = useState<AuditEventRead[]>([]);
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState("");
  const [workerNotice, setWorkerNotice] = useState("");
  const [filters, setFilters] = useState({ status: "", executor: "", executable_spec_id: "", case_id: "" });
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const selectedRunIdRef = useRef<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [form, setForm] = useState(defaultRunForm());

  const loadRunDetails = useCallback(async (runId: string) => {
    const [artifactRows, assertionRows, classificationRows, suggestionRows, applicationRows, dryRunRows, jobRows, latestAutoHealing] = await Promise.all([
      api.listExecutionArtifacts(runId),
      api.listAssertionReviews(runId),
      api.listFailureClassifications(runId),
      api.listRepairSuggestions(runId),
      api.listRepairApplications(runId),
      api.listDryRuns(runId),
      api.listJobs({ run_id: runId }),
      getLatestAutoHealingCommandOrNull(runId)
    ]);
    const codeChangeRows = (await Promise.all(
      applicationRows.slice(0, 20).map((application) => api.listCodeRepairChanges(runId, application.application_id))
    )).flat();
    setArtifacts(artifactRows);
    setAssertionReviews(assertionRows);
    setFailureClassifications(classificationRows);
    const approvalRows = (await Promise.all(
      suggestionRows.slice(0, 20).map((suggestion) => api.listApprovalRequests({
        resource_type: "repair_suggestion",
        resource_id: suggestion.suggestion_id,
        limit: 5
      }))
    )).flat();
    setRepairSuggestions(suggestionRows);
    setRepairApplications(applicationRows);
    setCodeRepairChanges(codeChangeRows);
    setApprovalRequests(approvalRows);
    setDryRuns(dryRunRows);
    setJobs(jobRows);
    setAutoHealingCommand(latestAutoHealing);
  }, []);

  const loadWorkerCommands = useCallback(async () => {
    const commandRows = await api.listWorkerCommands({ limit: 50 });
    setCommands(commandRows);
  }, []);

  const loadAuditTrail = useCallback(async (
    run: ExecutionRunRead | null,
    commandRows: WorkerCommandRead[],
    reviewRows: AssertionReviewRead[],
    classificationRows: FailureClassificationRead[],
    suggestionRows: RepairSuggestionRead[],
    applicationRows: RepairApplicationRead[],
    codeChangeRows: CodeRepairChangeRead[],
    dryRunRows: DryRunRead[]
  ) => {
    if (!run) {
      setAuditTrail([]);
      return;
    }
    const commandIds = commandRows.map((command) => command.command_id).slice(0, 5);
    const reviewIds = reviewRows.map((review) => review.review_id).slice(0, 5);
    const classificationIds = classificationRows.map((classification) => classification.classification_id).slice(0, 5);
    const suggestionIds = suggestionRows.map((suggestion) => suggestion.suggestion_id).slice(0, 5);
    const applicationIds = applicationRows.map((application) => application.application_id).slice(0, 5);
    const codeChangeIds = codeChangeRows.map((change) => change.change_id).slice(0, 5);
    const dryRunIds = dryRunRows.map((dryRun) => dryRun.dry_run_id).slice(0, 5);
    const auditRows = await Promise.all([
      api.listAuditEvents({ resource_type: "execution_run", resource_id: run.run_id, limit: 20 }),
      ...commandIds.map((commandId) => api.listAuditEvents({ resource_type: "worker_command", resource_id: commandId, limit: 20 })),
      ...reviewIds.map((reviewId) => api.listAuditEvents({ resource_type: "assertion_review", resource_id: reviewId, limit: 20 })),
      ...classificationIds.map((classificationId) => api.listAuditEvents({ resource_type: "failure_classification", resource_id: classificationId, limit: 20 })),
      ...suggestionIds.map((suggestionId) => api.listAuditEvents({ resource_type: "repair_suggestion", resource_id: suggestionId, limit: 20 })),
      ...applicationIds.map((applicationId) => api.listAuditEvents({ resource_type: "repair_application", resource_id: applicationId, limit: 20 })),
      ...codeChangeIds.map((changeId) => api.listAuditEvents({ resource_type: "code_repair_change", resource_id: changeId, limit: 20 })),
      ...dryRunIds.map((dryRunId) => api.listAuditEvents({ resource_type: "dry_run", resource_id: dryRunId, limit: 20 }))
    ]);
    setAuditTrail(dedupeAuditEvents(auditRows.flat()).slice(0, 20));
  }, []);

  const load = useCallback(async (silent = false) => {
    if (!silent) setState("loading");
    setError("");
    try {
      let data = await api.listExecutionRuns({ ...filters, offset: (page - 1) * PAGE_SIZE, limit: PAGE_SIZE + 1 });
      if (targetRunId && !data.some((item) => item.run_id === targetRunId)) {
        const target = await api.getExecutionRun(targetRunId);
        data = [target, ...data];
      }
      const pageData = paginateRows(data);
      const currentRunId = selectedRunIdRef.current;
      const nextSelected = (
        pageData.rows.find((item) => item.run_id === targetRunId) ??
        pageData.rows.find((item) => item.run_id === currentRunId) ??
        null
      );
      setRows(pageData.rows);
      setHasNext(pageData.hasNext);
      setSelected(nextSelected);
      setState("ready");
      return { selected: nextSelected };
    } catch (err) {
      setError(errorMessage(err));
      setState("error");
      return { selected: null };
    }
  }, [filters, page, targetRunId]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    selectedRunIdRef.current = selected?.run_id ?? null;
  }, [selected?.run_id]);

  useEffect(() => {
    void loadWorkerCommands().catch((err) => setError(errorMessage(err)));
  }, [loadWorkerCommands]);

  useEffect(() => {
    if (!selected) {
      setArtifacts([]);
      setAssertionReviews([]);
      setFailureClassifications([]);
      setRepairSuggestions([]);
      setRepairApplications([]);
      setCodeRepairChanges([]);
      setApprovalRequests([]);
      setDryRuns([]);
      setJobs([]);
      setAutoHealingCommand(null);
      setAuditTrail([]);
      return;
    }
    loadRunDetails(selected.run_id)
      .catch((err) => setError(errorMessage(err)));
  }, [selected?.run_id, loadRunDetails]);

  const visibleCommands = useMemo(() => {
    if (!selected) return commands.slice(0, 5);
    const related = commands.filter((command) => command.target_run_id === selected.run_id || command.payload.selected_run_id === selected.run_id);
    return (related.length ? related : commands).slice(0, 5);
  }, [commands, selected?.run_id]);

  const harness = asJsonRecord(selected?.harness);
  const harnessWorkspace = asJsonRecord(harness.workspace);
  const harnessMemory = asJsonRecord(harness.memory);
  const harnessLogs = asJsonRecord(harness.logs);
  const harnessState = asJsonRecord(harness.state);
  const harnessVerify = asJsonRecord(harness.verify);
  const harnessTrace = asJsonRecord(harness.trace);
  const harnessVerifyProfile = asJsonRecord(harnessVerify.profile);
  const harnessFailureMemory = asJsonRecord(harnessMemory.failure_memory);
  const harnessFailureMemoryVerifyProfile = asJsonRecord(harnessFailureMemory.verify_profile);
  const harnessFailureMemoryClassification = asJsonRecord(harnessFailureMemory.classification);
  const harnessFailureMemoryJunit = asJsonRecord(harnessFailureMemory.junit);
  const appiumRunSummary = useMemo(() => buildAppiumRunSummary(selected, artifacts), [selected, artifacts]);
  const canRetrySelectedRun = Boolean(selected && isRetryableRunStatus(selected.status));
  const autoHealingRepoId = autoHealingRepositoryId(codeRepairChanges);
  const canTriggerAutoHealing = Boolean(selected && autoHealingRepoId && !isMobileExecutionContext(selected));

  async function openHarnessFile(fileKey: string) {
    if (!selected) return;
    setError("");
    try {
      await api.openFileUrl(api.harnessFileUrl(selected.run_id, fileKey, "inline"));
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  useEffect(() => {
    void loadAuditTrail(selected, visibleCommands, assertionReviews, failureClassifications, repairSuggestions, repairApplications, codeRepairChanges, dryRuns).catch((err) => setError(errorMessage(err)));
  }, [loadAuditTrail, selected?.run_id, visibleCommands, assertionReviews, failureClassifications, repairSuggestions, repairApplications, codeRepairChanges, dryRuns]);

  const shouldPoll = Boolean(
    (selected && isActiveRunStatus(selected.status)) ||
    jobs.some((job) => isActiveJobStatus(job.status)) ||
    commands.some((command) => isActiveCommandStatus(command.status))
  );

  const refreshRuns = useCallback(async (silent = false) => {
    const refreshed = await load(silent);
    await loadWorkerCommands();
    if (refreshed.selected) {
      await loadRunDetails(refreshed.selected.run_id);
    }
  }, [load, loadRunDetails, loadWorkerCommands]);

  useEffect(() => {
    if (!shouldPoll) return;
    const timer = window.setInterval(() => {
      void refreshRuns(true).catch((err) => setError(errorMessage(err)));
    }, 3000);
    return () => window.clearInterval(timer);
  }, [refreshRuns, shouldPoll]);

  async function triggerWorkerOnce() {
    setError("");
    setWorkerNotice("");
    try {
      const result = await api.createWorkerCommand({
        command_type: "run_once",
        worker_id: "frontend-manual-worker",
        target_run_id: selected?.run_id,
        max_jobs: 1,
        payload: selected ? { selected_run_id: selected.run_id } : {}
      });
      setWorkerNotice(`${result.command_id} ${result.status}, worker=${result.worker_id}`);
      await refreshRuns(true);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function retrySelectedRun() {
    setError("");
    setWorkerNotice("");
    if (!selected) {
      setWorkerNotice("未选择执行");
      return;
    }
    if (!isRetryableRunStatus(selected.status)) {
      setWorkerNotice("该执行不可重试");
      return;
    }
    try {
      const result = await api.retryExecutionRun(selected.run_id, {
        worker_id: "frontend-run-retry-worker",
        dispatch_worker: true,
        max_jobs: 1
      });
      setWorkerNotice(`${result.run_id} ${result.status}，已请求重试`);
      await refreshRuns(true);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function triggerResultGovernance() {
    setError("");
    setWorkerNotice("");
    if (!selected) {
      setWorkerNotice("未选择执行");
      return;
    }
    try {
      const result = await api.createWorkerCommand({
        command_type: "result_governance",
        worker_id: "frontend-governance-worker",
        target_run_id: selected.run_id,
        max_jobs: 1,
        payload: { selected_run_id: selected.run_id }
      });
      setWorkerNotice(`${result.command_id} ${result.status}，结果治理=${selected.run_id}`);
      await refreshRuns(true);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function triggerRepairSuggestion() {
    setError("");
    setWorkerNotice("");
    if (!selected) {
      setWorkerNotice("未选择执行");
      return;
    }
    try {
      const result = await api.createWorkerCommand({
        command_type: "repair_suggestion",
        worker_id: "frontend-repair-worker",
        target_run_id: selected.run_id,
        max_jobs: 1,
        payload: { selected_run_id: selected.run_id }
      });
      setWorkerNotice(`${result.command_id} ${result.status}，修复建议=${selected.run_id}`);
      await refreshRuns(true);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function triggerDryRun() {
    setError("");
    setWorkerNotice("");
    if (!selected) {
      setWorkerNotice("未选择执行");
      return;
    }
    const suggestion = repairSuggestions[0];
    if (!suggestion) {
      setWorkerNotice("暂无修复建议");
      return;
    }
    try {
      const result = await api.createWorkerCommand({
        command_type: "dry_run",
        worker_id: "frontend-dry-run-worker",
        target_run_id: selected.run_id,
        max_jobs: 1,
        payload: { selected_run_id: selected.run_id, suggestion_id: suggestion.suggestion_id }
      });
      setWorkerNotice(`${result.command_id} ${result.status}，Dry-run=${suggestion.suggestion_id}`);
      await refreshRuns(true);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function triggerAutoHealing() {
    setError("");
    setWorkerNotice("");
    if (!selected) {
      setWorkerNotice("未选择执行");
      return;
    }
    if (isMobileExecutionContext(selected)) {
      setWorkerNotice("移动端执行上下文已暂停自动自愈");
      return;
    }
    const repoId = autoHealingRepositoryId(codeRepairChanges);
    if (!repoId) {
      setWorkerNotice("没有可用于自动自愈的代码仓库");
      return;
    }
    try {
      const result = await api.createWorkerCommand({
        command_type: "auto_healing",
        worker_id: "frontend-auto-heal-worker",
        target_run_id: selected.run_id,
        max_jobs: 1,
        payload: autoHealingPayload(selected, repoId)
      });
      setWorkerNotice(`${result.command_id} ${result.status}，自动自愈=${selected.run_id}`);
      await refreshRuns(true);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function requestApprovalForSuggestion(suggestion: RepairSuggestionRead) {
    setError("");
    setWorkerNotice("");
    try {
      const existing = await api.listApprovalRequests({
        resource_type: "repair_suggestion",
        resource_id: suggestion.suggestion_id,
        status: "requested",
        limit: 1
      });
      if (existing.length) {
        setWorkerNotice(`${existing[0].approval_id} 已在审核中心待处理`);
        return;
      }
      const relatedDryRun = dryRuns.find((dryRun) => dryRun.suggestion_id === suggestion.suggestion_id);
      const risk = await api.createRiskEvaluation({
        trace_id: selected?.trace_id,
        requested_by: "user:frontend_operator",
        resource_type: "repair_suggestion",
        resource_id: suggestion.suggestion_id,
        action: "approve_repair",
        risk_flags: repairSuggestionRiskFlags(suggestion),
        payload: {
          suggestion_id: suggestion.suggestion_id,
          run_id: suggestion.run_id,
          case_id: suggestion.case_id,
          classification_id: suggestion.classification_id,
          dry_run_id: relatedDryRun?.dry_run_id,
          dry_run_status: relatedDryRun?.status,
          dry_run_next_action: relatedDryRun?.next_action,
          risk: suggestion.risk,
          proposed_change_count: suggestion.proposed_changes.length
        }
      });
      const approval = await api.createApprovalRequest({
        trace_id: risk.trace_id,
        requested_by: "user:frontend_operator",
        resource_type: "repair_suggestion",
        resource_id: suggestion.suggestion_id,
        action: "approve_repair",
        risk_evaluation_id: risk.evaluation_id,
        required_role: risk.required_approval_roles[0] ?? "reviewer",
        payload: {
          suggestion_id: suggestion.suggestion_id,
          run_id: suggestion.run_id,
          case_id: suggestion.case_id,
          dry_run_id: relatedDryRun?.dry_run_id,
          risk_evaluation_id: risk.evaluation_id
        }
      });
      setApprovalRequests((current) => [approval, ...current.filter((item) => item.approval_id !== approval.approval_id)]);
      setWorkerNotice(`${approval.approval_id} 已提交审核`);
      if (selected) {
        await loadRunDetails(selected.run_id);
      }
      await loadAuditTrail(selected, visibleCommands, assertionReviews, failureClassifications, repairSuggestions, repairApplications, codeRepairChanges, dryRuns);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function applyRepairSuggestionAction(suggestion: RepairSuggestionRead) {
    setError("");
    setWorkerNotice("");
    try {
      const result = await api.applyRepairSuggestion(suggestion.run_id, suggestion.suggestion_id, {
        suggestion_id: suggestion.suggestion_id,
        worker_id: "frontend-repair-apply-worker",
        max_jobs: 1,
        payload: {
          selected_run_id: suggestion.run_id,
          case_id: suggestion.case_id,
          source: "runs_page"
        }
      });
      setWorkerNotice(`${result.command_id} ${result.status}，应用=${suggestion.suggestion_id}`);
      await Promise.all([load(true), loadWorkerCommands()]);
      await loadRunDetails(suggestion.run_id);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function archiveRepairSuggestionAction(suggestion: RepairSuggestionRead) {
    setError("");
    setWorkerNotice("");
    try {
      const archived = await api.archiveRepairSuggestion(suggestion.run_id, suggestion.suggestion_id, {
        reason: "archived from run detail"
      });
      setWorkerNotice(`${archived.suggestion_id} ${archived.status}`);
      await Promise.all([load(true), loadWorkerCommands()]);
      await loadRunDetails(suggestion.run_id);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function createDraftSpecFromRepairApplication(application: RepairApplicationRead) {
    setError("");
    setWorkerNotice("");
    try {
      const result = await api.createRepairApplicationDraftSpec(application.run_id, application.application_id, {
        status: "draft"
      });
      setWorkerNotice(`${result.executable_spec.spec_id} 已创建修复草案`);
      await Promise.all([load(true), loadWorkerCommands()]);
      await loadRunDetails(application.run_id);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function validateRepairApplicationDraftAction(application: RepairApplicationRead) {
    setError("");
    setWorkerNotice("");
    try {
      const result = await api.validateRepairApplicationDraft(application.run_id, application.application_id, {
        language: "zh-CN",
        create_run: true,
        dispatch_worker: false
      });
      const runCount = result.execution_batch?.created_count ?? 0;
      setWorkerNotice(`${application.application_id} ${result.compile_result.status}，验证执行=${runCount}`);
      await Promise.all([load(true), loadWorkerCommands()]);
      await loadRunDetails(application.run_id);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function requestCodeRepairRegressionAction(change: CodeRepairChangeRead) {
    setError("");
    setWorkerNotice("");
    const specId = selected?.executable_spec_id;
    if (!specId) {
      setWorkerNotice("没有可用于回归的执行规格");
      return;
    }
    try {
      const result = await api.requestCodeRepairPreMergeRegression(change.run_id, change.application_id, change.change_id, {
        spec_ids: [specId],
        dispatch_worker: false
      });
      setWorkerNotice(`${result.batch_id} 已创建合并前回归批次`);
      await Promise.all([load(true), loadWorkerCommands()]);
      await loadRunDetails(change.run_id);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function openCodeRepairPullRequestAction(change: CodeRepairChangeRead) {
    setError("");
    setWorkerNotice("");
    try {
      const result = await api.requestCodeRepairPullRequestOpen(change.run_id, change.application_id, change.change_id, {
        title: `Code repair ${change.change_id}`,
        draft: true,
        worker_id: "frontend-code-repair-pr-worker"
      });
      setWorkerNotice(`${result.command_id} ${result.status}，打开 PR=${change.change_id}`);
      await Promise.all([load(true), loadWorkerCommands()]);
      await loadRunDetails(change.run_id);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function syncCodeRepairStatusAction(change: CodeRepairChangeRead) {
    setError("");
    setWorkerNotice("");
    try {
      const result = await api.requestCodeRepairStatusSync(change.run_id, change.application_id, change.change_id, {
        worker_id: "frontend-code-repair-sync-worker"
      });
      setWorkerNotice(`${result.command_id} ${result.status}，同步=${change.change_id}`);
      await Promise.all([load(true), loadWorkerCommands()]);
      await loadRunDetails(change.run_id);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function mergeCodeRepairAction(change: CodeRepairChangeRead) {
    setError("");
    setWorkerNotice("");
    try {
      const result = await api.requestCodeRepairMerge(change.run_id, change.application_id, change.change_id, {
        worker_id: "frontend-code-repair-merge-worker"
      });
      setWorkerNotice(`${result.command_id} ${result.status}，合并=${change.change_id}`);
      await Promise.all([load(true), loadWorkerCommands()]);
      await loadRunDetails(change.run_id);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function triggerStaleReconcile() {
    setError("");
    setWorkerNotice("");
    try {
      const result = await api.createWorkerCommand({
        command_type: "reconcile_stale_executions",
        worker_id: "frontend-stale-reaper",
        max_jobs: 1,
        payload: { stale_after_seconds: 1800, limit: 50, dry_run: false }
      });
      setWorkerNotice(`${result.command_id} ${result.status}，已请求回收过期执行`);
      await Promise.all([load(true), loadWorkerCommands()]);
      if (selected) {
        await loadRunDetails(selected.run_id);
      }
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function cancelCommand(commandId: string) {
    setError("");
    setWorkerNotice("");
    try {
      const result = await api.cancelWorkerCommand(commandId);
      setWorkerNotice(`${result.command.command_id} ${result.command.status}`);
      await Promise.all([load(true), loadWorkerCommands()]);
      if (selected) {
        await loadRunDetails(selected.run_id);
      }
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function retryCommand(commandId: string) {
    setError("");
    setWorkerNotice("");
    try {
      const result = await api.retryWorkerCommand(commandId);
      const replacement = result.replacement_command;
      setWorkerNotice(replacement ? `${replacement.command_id} ${replacement.status}，重试来源=${commandId}` : `${result.command.command_id} 已请求重试`);
      await Promise.all([load(true), loadWorkerCommands()]);
      if (selected) {
        await loadRunDetails(selected.run_id);
      }
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function createRun(event: FormEvent) {
    event.preventDefault();
    setError("");
    setWorkerNotice("");
    try {
      const payload: Record<string, unknown> = {
        run_id: form.run_id || null,
        trace_id: form.trace_id || null,
        executable_spec_id: form.executable_spec_id || null,
        require_functional_case_lineage: true,
        case_id: form.case_id || null,
        case_version: form.case_version ? Number(form.case_version) : null,
        env_id: form.env_id || null,
        executor: form.executor || null,
        status: "queued"
      };
      if (form.data_bundle_ids) {
        payload.data_bundle_ids = splitCsv(form.data_bundle_ids);
      }
      const created = await api.createExecutionRun(payload);
      setSelected(created);
      setCreateOpen(false);
      await load();
      await loadRunDetails(created.run_id);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  return (
    <Page>
      <PageHeader
        title="执行"
        subtitle={`${rows.length} runs · 第 ${page} 页`}
        actions={
          <>
            {selected && <IconButton icon={<ChevronLeft size={16} />} label="返回列表" onClick={() => setSelected(null)} />}
            <IconButton icon={<RefreshCw size={16} />} label="刷新" onClick={() => void refreshRuns()} />
            <IconButton icon={<Play size={16} />} label="执行一次" onClick={() => void triggerWorkerOnce()} />
            <IconButton icon={<RefreshCw size={16} />} label="重试" onClick={() => void retrySelectedRun()} disabled={!canRetrySelectedRun} />
            <IconButton icon={<CheckCircle2 size={16} />} label="生成治理" onClick={() => void triggerResultGovernance()} />
            <IconButton icon={<Wrench size={16} />} label="生成建议" onClick={() => void triggerRepairSuggestion()} />
            <IconButton icon={<FlaskConical size={16} />} label="Dry-run" onClick={() => void triggerDryRun()} />
            <IconButton icon={<ShieldCheck size={16} />} label="Auto-Heal" onClick={() => void triggerAutoHealing()} disabled={!canTriggerAutoHealing} />
            <IconButton icon={<Archive size={16} />} label="回收过期" onClick={() => void triggerStaleReconcile()} />
            <IconButton icon={<Plus size={16} />} label="新建" onClick={() => setCreateOpen(true)} primary />
          </>
        }
      />
      <Toolbar className="filter-toolbar">
        <Select
          value={filters.status}
          onChange={(value) => {
            setPage(1);
            setFilters((current) => ({ ...current, status: value }));
          }}
          options={statuses}
          placeholder="状态"
        />
        <Select
          value={filters.executor}
          onChange={(value) => {
            setPage(1);
            setFilters((current) => ({ ...current, executor: value }));
          }}
          options={executors}
          placeholder="执行器"
        />
        <Input
          value={filters.executable_spec_id}
          onChange={(value) => {
            setPage(1);
            setFilters((current) => ({ ...current, executable_spec_id: value }));
          }}
          icon={<Search size={15} />}
          placeholder="规格 ID"
        />
        <Input
          value={filters.case_id}
          onChange={(value) => {
            setPage(1);
            setFilters((current) => ({ ...current, case_id: value }));
          }}
          icon={<Search size={15} />}
          placeholder="用例 ID"
        />
      </Toolbar>
      <LoadBanner state={state} error={error} />
      {workerNotice && <NoticeBanner text={workerNotice} />}
      {!selected ? (
        <Panel title="执行记录" icon={<Play size={17} />}>
          <RunTable rows={rows} onSelect={setSelected} />
          <PaginationBar page={page} hasNext={hasNext} onPrev={() => setPage((current) => Math.max(1, current - 1))} onNext={() => setPage((current) => current + 1)} />
        </Panel>
      ) : (
        <DetailPanel title="证据链" icon={<Boxes size={17} />}>
          {selected ? (
            <>
              <KeyValue label="Run ID" value={selected.run_id} />
              <KeyValue label="Status" value={<StatusBadge status={selected.status} />} />
              <KeyValue label="Spec" value={selected.executable_spec_id ?? "-"} />
              <KeyValue label="Functional" value={selected.functional_case_id ? `${selected.functional_case_id} v${selected.functional_case_version ?? "-"}` : "-"} />
              <KeyValue label="Case" value={`${selected.case_id} v${selected.case_version}`} />
              <KeyValue label="Executor" value={selected.executor} />
              <KeyValue label="Feature Hash" value={selected.feature_file_hash ?? "-"} />
              <details className="disclosure">
                <summary>Harness</summary>
                <div className="stack">
                  <KeyValue label="Task Status" value={String(harnessState.task_status ?? "-")} />
                  <KeyValue label="Execution Status" value={String(harnessState.execution_status ?? "-")} />
                  <KeyValue label="Current Step" value={String(harnessState.current_step_id ?? "-")} />
                  <KeyValue label="Approval Required" value={String(harnessState.approval_required ?? false)} />
                  <KeyValue
                    label="Trace Events"
                    value={<Link to={`/trace-events?run_id=${encodeURIComponent(selected.run_id)}`}>{String(harnessTrace.event_count ?? 0)}</Link>}
                  />
                  <KeyValue label="Plan" value={String(harnessWorkspace.plan_file ?? "-")} />
                  <KeyValue label="State File" value={String(harnessWorkspace.state_file ?? "-")} />
                  <KeyValue label="Trace File" value={String(harnessWorkspace.trace_file ?? "-")} />
                  <KeyValue label="AGENTS" value={String(harnessMemory.agents_file ?? "-")} />
                  <KeyValue label="Tool Calls" value={String(harnessLogs.tool_calls_file ?? "-")} />
                  <KeyValue label="Errors" value={String(harnessLogs.errors_file ?? "-")} />
                  <KeyValue label="Verify Status" value={String(asJsonRecord(harnessVerify.result).status ?? "-")} />
                  <div className="command-actions">
                    <IconButton icon={<FileText size={16} />} label="Plan" onClick={() => openHarnessFile("plan")} />
                    <IconButton icon={<FileCode2 size={16} />} label="State" onClick={() => openHarnessFile("state")} />
                    <IconButton icon={<FileText size={16} />} label="AGENTS" onClick={() => openHarnessFile("agents")} />
                    <IconButton icon={<FileText size={16} />} label="Raw Trace" onClick={() => openHarnessFile("trace")} />
                    <IconButton icon={<ClipboardList size={16} />} label="Tool Calls" onClick={() => openHarnessFile("tool-calls")} />
                    <IconButton icon={<AlertTriangle size={16} />} label="Errors" onClick={() => openHarnessFile("errors")} />
                  </div>
                  <JsonView data={selected.harness} compact />
                </div>
              </details>
              <section className="spec-section">
                <div className="spec-section-title">验证画像</div>
                {hasObjectEntries(harnessVerifyProfile) ? (
                  <>
                    <div className="spec-summary-grid">
                      <KeyValue label="Name" value={String(harnessVerifyProfile.name ?? "-")} />
                      <KeyValue label="Selected Executor" value={String(harnessVerifyProfile.selected_executor ?? "-")} />
                      <KeyValue label="Matched Executor" value={String(harnessVerifyProfile.matched_executor ?? "-")} />
                      <KeyValue label="Fallback" value={<Badge value={harnessVerifyProfile.is_fallback ? "yes" : "no"} />} />
                      <KeyValue
                        label="Required Artifacts"
                        value={stringList(harnessVerifyProfile.required_artifacts).join(", ") || "-"}
                      />
                      <KeyValue
                        label="Non-empty Artifacts"
                        value={stringList(harnessVerifyProfile.required_non_empty_artifacts).join(", ") || "-"}
                      />
                    </div>
                    {stringList(harnessVerifyProfile.checklist_notes).length > 0 && (
                      <details className="disclosure">
                        <summary>检查清单备注</summary>
                        <pre className="code-block">{stringList(harnessVerifyProfile.checklist_notes).join("\n")}</pre>
                      </details>
                    )}
                  </>
                ) : (
                  <EmptyState icon={<ShieldCheck size={20} />} text="No verify profile" />
                )}
              </section>
              <section className="spec-section">
                <div className="spec-section-title">失败记忆</div>
                {hasObjectEntries(harnessFailureMemory) ? (
                  <>
                    <div className="spec-summary-grid">
                      <KeyValue label="Review Status" value={String(harnessFailureMemory.review_status ?? "-")} />
                      <KeyValue label="Next Action" value={String(harnessFailureMemory.next_action ?? "-")} />
                      <KeyValue label="Executor" value={String(harnessFailureMemory.executor ?? "-")} />
                      <KeyValue label="Status" value={String(harnessFailureMemory.status ?? "-")} />
                      <KeyValue
                        label="Verify Profile"
                        value={String(harnessFailureMemoryVerifyProfile.name ?? harnessVerifyProfile.name ?? "-")}
                      />
                      <KeyValue
                        label="Classification"
                        value={String(harnessFailureMemoryClassification.primary_category ?? "-")}
                      />
                      <KeyValue
                        label="Junit Parsed"
                        value={<Badge value={harnessFailureMemoryJunit.parsed ? "yes" : "no"} />}
                      />
                      <KeyValue label="Evidence Gaps" value={stringList(harnessFailureMemory.evidence_gaps).length} />
                    </div>
                    <details className="disclosure">
                      <summary>失败记忆 JSON</summary>
                      <JsonView data={harnessFailureMemory} compact />
                    </details>
                  </>
                ) : (
                  <EmptyState icon={<Wrench size={20} />} text="No failure memory" />
                )}
              </section>
              <WorkerCommandPanel rows={visibleCommands} onCancel={cancelCommand} onRetry={retryCommand} />
              <AssertionReviewPanel rows={assertionReviews} />
              <FailureClassificationPanel rows={failureClassifications} />
              <RepairSuggestionPanel
                approvals={approvalRequests}
                dryRuns={dryRuns}
                rows={repairSuggestions}
                onApply={(suggestion) => void applyRepairSuggestionAction(suggestion)}
                onArchive={(suggestion) => void archiveRepairSuggestionAction(suggestion)}
                onRequestApproval={(suggestion) => void requestApprovalForSuggestion(suggestion)}
              />
              <RepairApplicationPanel
                rows={repairApplications}
                onCreateDraft={(application) => void createDraftSpecFromRepairApplication(application)}
                onValidateDraft={(application) => void validateRepairApplicationDraftAction(application)}
              />
              <CodeRepairChangePanel
                rows={codeRepairChanges}
                onRequestRegression={(change) => void requestCodeRepairRegressionAction(change)}
                onOpenPullRequest={(change) => void openCodeRepairPullRequestAction(change)}
                onSyncStatus={(change) => void syncCodeRepairStatusAction(change)}
                onMerge={(change) => void mergeCodeRepairAction(change)}
              />
              <AutoHealingResultPanel command={autoHealingCommand} />
              <DryRunPanel approvals={approvalRequests} rows={dryRuns} />
              <AuditTrailPanel rows={auditTrail} />
              <JobStatusPanel rows={jobs} />
              <AppiumRunSummaryPanel summary={appiumRunSummary} runId={selected.run_id} />
              <ArtifactTable rows={artifacts} runId={selected.run_id} />
            </>
          ) : (
            <EmptyState icon={<Boxes size={20} />} text="No run" />
          )}
        </DetailPanel>
      )}
      <Modal open={createOpen} title="新建执行" onClose={() => setCreateOpen(false)}>
        <form className="modal-form" onSubmit={createRun}>
          <NoticeBanner text="UI / Appium 自动化会按前置生成的功能用例执行：请先在功能用例页派生并编译执行规格，再用执行规格 ID 创建执行。旧 Case ID 仅保留给接口、单测等兼容入口。" />
          <Input label="Trace ID" value={form.trace_id} onChange={(value) => setForm({ ...form, trace_id: value })} />
          <Input label="执行规格 ID" value={form.executable_spec_id} onChange={(value) => setForm({ ...form, executable_spec_id: value })} />
          <Input label="兼容 Case ID" value={form.case_id} onChange={(value) => setForm({ ...form, case_id: value })} />
          <Input label="Case 版本" value={form.case_version} onChange={(value) => setForm({ ...form, case_version: value })} />
          <Input label="环境 ID" value={form.env_id} onChange={(value) => setForm({ ...form, env_id: value })} />
          <Input label="数据包" value={form.data_bundle_ids} onChange={(value) => setForm({ ...form, data_bundle_ids: value })} />
          <Select label="执行器" value={form.executor} onChange={(value) => setForm({ ...form, executor: value })} options={executors} placeholder="自动" />
          <FormActions>
            <IconButton icon={<X size={16} />} label="取消" onClick={() => setCreateOpen(false)} />
            <IconButton icon={<Play size={16} />} label="排队" type="submit" primary />
          </FormActions>
        </form>
      </Modal>
    </Page>
  );
}

function CodeRepairPage() {
  const [searchParams] = useSearchParams();
  const targetRunId = searchParams.get("run_id");
  const [rows, setRows] = useState<ExecutionRunRead[]>([]);
  const [selected, setSelected] = useState<ExecutionRunRead | null>(null);
  const [assertionReviews, setAssertionReviews] = useState<AssertionReviewRead[]>([]);
  const [failureClassifications, setFailureClassifications] = useState<FailureClassificationRead[]>([]);
  const [repairSuggestions, setRepairSuggestions] = useState<RepairSuggestionRead[]>([]);
  const [repairApplications, setRepairApplications] = useState<RepairApplicationRead[]>([]);
  const [codeRepairChanges, setCodeRepairChanges] = useState<CodeRepairChangeRead[]>([]);
  const [approvalRequests, setApprovalRequests] = useState<ApprovalRequestRead[]>([]);
  const [dryRuns, setDryRuns] = useState<DryRunRead[]>([]);
  const [commands, setCommands] = useState<WorkerCommandRead[]>([]);
  const [autoHealingCommand, setAutoHealingCommand] = useState<WorkerCommandRead | null>(null);
  const [state, setState] = useState<LoadState>("idle");
  const [error, setError] = useState("");
  const [workerNotice, setWorkerNotice] = useState("");
  const [filters, setFilters] = useState({ status: "", executor: "", executable_spec_id: "", case_id: "" });
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const selectedRunIdRef = useRef<string | null>(null);

  const loadRunDetails = useCallback(async (runId: string) => {
    const [assertionRows, classificationRows, suggestionRows, applicationRows, dryRunRows, latestAutoHealing] = await Promise.all([
      api.listAssertionReviews(runId),
      api.listFailureClassifications(runId),
      api.listRepairSuggestions(runId),
      api.listRepairApplications(runId),
      api.listDryRuns(runId),
      getLatestAutoHealingCommandOrNull(runId)
    ]);
    const codeChangeRows = (await Promise.all(
      applicationRows.slice(0, 20).map((application) => api.listCodeRepairChanges(runId, application.application_id))
    )).flat();
    const approvalRows = (await Promise.all(
      suggestionRows.slice(0, 20).map((suggestion) => api.listApprovalRequests({
        resource_type: "repair_suggestion",
        resource_id: suggestion.suggestion_id,
        limit: 5
      }))
    )).flat();
    setAssertionReviews(assertionRows);
    setFailureClassifications(classificationRows);
    setRepairSuggestions(suggestionRows);
    setRepairApplications(applicationRows);
    setCodeRepairChanges(codeChangeRows);
    setApprovalRequests(approvalRows);
    setDryRuns(dryRunRows);
    setAutoHealingCommand(latestAutoHealing);
  }, []);

  const loadWorkerCommands = useCallback(async () => {
    const commandRows = await api.listWorkerCommands({ limit: 50 });
    setCommands(commandRows);
  }, []);

  const load = useCallback(async (silent = false) => {
    if (!silent) setState("loading");
    setError("");
    try {
      let data = await api.listExecutionRuns({ ...filters, offset: (page - 1) * PAGE_SIZE, limit: PAGE_SIZE + 1 });
      if (targetRunId && !data.some((item) => item.run_id === targetRunId)) {
        const target = await api.getExecutionRun(targetRunId);
        data = [target, ...data];
      }
      const pageData = paginateRows(data);
      const currentRunId = selectedRunIdRef.current;
      const nextSelected = (
        pageData.rows.find((item) => item.run_id === targetRunId) ??
        pageData.rows.find((item) => item.run_id === currentRunId) ??
        null
      );
      setRows(pageData.rows);
      setHasNext(pageData.hasNext);
      setSelected(nextSelected);
      setState("ready");
      return { selected: nextSelected };
    } catch (err) {
      setError(errorMessage(err));
      setState("error");
      return { selected: null };
    }
  }, [filters, page, targetRunId]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    void loadWorkerCommands().catch((err) => setError(errorMessage(err)));
  }, [loadWorkerCommands]);

  useEffect(() => {
    selectedRunIdRef.current = selected?.run_id ?? null;
  }, [selected?.run_id]);

  useEffect(() => {
    if (!selected) {
      setAssertionReviews([]);
      setFailureClassifications([]);
      setRepairSuggestions([]);
      setRepairApplications([]);
      setCodeRepairChanges([]);
      setApprovalRequests([]);
      setDryRuns([]);
      setAutoHealingCommand(null);
      return;
    }
    loadRunDetails(selected.run_id).catch((err) => setError(errorMessage(err)));
  }, [selected?.run_id, loadRunDetails]);

  const visibleCommands = useMemo(() => {
    if (!selected) return commands.slice(0, 5);
    const related = commands.filter((command) => command.target_run_id === selected.run_id || command.payload.selected_run_id === selected.run_id);
    return (related.length ? related : commands).slice(0, 5);
  }, [commands, selected?.run_id]);
  const autoHealingRepoId = autoHealingRepositoryId(codeRepairChanges);
  const canTriggerAutoHealing = Boolean(selected && autoHealingRepoId && !isMobileExecutionContext(selected));

  const shouldPoll = Boolean(
    (selected && isActiveRunStatus(selected.status)) ||
    visibleCommands.some((command) => isActiveCommandStatus(command.status))
  );

  const refreshRuns = useCallback(async (silent = false) => {
    const refreshed = await load(silent);
    await loadWorkerCommands();
    if (refreshed.selected) {
      await loadRunDetails(refreshed.selected.run_id);
    }
  }, [load, loadRunDetails, loadWorkerCommands]);

  useEffect(() => {
    if (!shouldPoll) return;
    const timer = window.setInterval(() => {
      void load(true);
      void loadWorkerCommands().catch((err) => setError(errorMessage(err)));
      if (selected) {
        void loadRunDetails(selected.run_id).catch((err) => setError(errorMessage(err)));
      }
    }, 3000);
    return () => window.clearInterval(timer);
  }, [load, loadRunDetails, loadWorkerCommands, selected?.run_id, shouldPoll]);

  async function refreshRepairWorkspace() {
    await refreshRuns();
  }

  async function cancelCommand(commandId: string) {
    setError("");
    setWorkerNotice("");
    try {
      const result = await api.cancelWorkerCommand(commandId);
      setWorkerNotice(`${result.command.command_id} ${result.command.status}`);
      await Promise.all([load(true), loadWorkerCommands()]);
      if (selected) {
        await loadRunDetails(selected.run_id);
      }
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function retryCommand(commandId: string) {
    setError("");
    setWorkerNotice("");
    try {
      const result = await api.retryWorkerCommand(commandId);
      const replacement = result.replacement_command;
      setWorkerNotice(replacement ? `${replacement.command_id} ${replacement.status}，重试来源=${commandId}` : `${result.command.command_id} 已请求重试`);
      await Promise.all([load(true), loadWorkerCommands()]);
      if (selected) {
        await loadRunDetails(selected.run_id);
      }
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function triggerRepairSuggestion() {
    setError("");
    setWorkerNotice("");
    if (!selected) {
      setWorkerNotice("未选择执行");
      return;
    }
    try {
      const result = await api.createWorkerCommand({
        command_type: "repair_suggestion",
        worker_id: "frontend-repair-worker",
        target_run_id: selected.run_id,
        max_jobs: 1,
        payload: { selected_run_id: selected.run_id }
      });
      setWorkerNotice(`${result.command_id} ${result.status}，修复建议=${selected.run_id}`);
      await Promise.all([load(true), loadWorkerCommands()]);
      await loadRunDetails(selected.run_id);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function triggerDryRun() {
    setError("");
    setWorkerNotice("");
    if (!selected) {
      setWorkerNotice("未选择执行");
      return;
    }
    const suggestion = repairSuggestions[0];
    if (!suggestion) {
      setWorkerNotice("暂无修复建议");
      return;
    }
    try {
      const result = await api.createWorkerCommand({
        command_type: "dry_run",
        worker_id: "frontend-dry-run-worker",
        target_run_id: selected.run_id,
        max_jobs: 1,
        payload: { selected_run_id: selected.run_id, suggestion_id: suggestion.suggestion_id }
      });
      setWorkerNotice(`${result.command_id} ${result.status}，Dry-run=${suggestion.suggestion_id}`);
      await Promise.all([load(true), loadWorkerCommands()]);
      await loadRunDetails(selected.run_id);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function triggerAutoHealing() {
    setError("");
    setWorkerNotice("");
    if (!selected) {
      setWorkerNotice("未选择执行");
      return;
    }
    if (isMobileExecutionContext(selected)) {
      setWorkerNotice("移动端执行上下文已暂停自动自愈");
      return;
    }
    const repoId = autoHealingRepositoryId(codeRepairChanges);
    if (!repoId) {
      setWorkerNotice("没有可用于自动自愈的代码仓库");
      return;
    }
    try {
      const result = await api.createWorkerCommand({
        command_type: "auto_healing",
        worker_id: "frontend-repair-auto-heal-worker",
        target_run_id: selected.run_id,
        max_jobs: 1,
        payload: autoHealingPayload(selected, repoId)
      });
      setWorkerNotice(`${result.command_id} ${result.status}，自动自愈=${selected.run_id}`);
      await Promise.all([load(true), loadWorkerCommands()]);
      await loadRunDetails(selected.run_id);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function requestApprovalForSuggestion(suggestion: RepairSuggestionRead) {
    setError("");
    setWorkerNotice("");
    try {
      const existing = await api.listApprovalRequests({
        resource_type: "repair_suggestion",
        resource_id: suggestion.suggestion_id,
        status: "requested",
        limit: 1
      });
      if (existing.length) {
        setWorkerNotice(`${existing[0].approval_id} 已在审核中心待处理`);
        return;
      }
      const relatedDryRun = dryRuns.find((dryRun) => dryRun.suggestion_id === suggestion.suggestion_id);
      const risk = await api.createRiskEvaluation({
        trace_id: selected?.trace_id,
        requested_by: "user:frontend_operator",
        resource_type: "repair_suggestion",
        resource_id: suggestion.suggestion_id,
        action: "approve_repair",
        risk_flags: repairSuggestionRiskFlags(suggestion),
        payload: {
          suggestion_id: suggestion.suggestion_id,
          run_id: suggestion.run_id,
          case_id: suggestion.case_id,
          classification_id: suggestion.classification_id,
          dry_run_id: relatedDryRun?.dry_run_id,
          dry_run_status: relatedDryRun?.status,
          dry_run_next_action: relatedDryRun?.next_action,
          risk: suggestion.risk,
          proposed_change_count: suggestion.proposed_changes.length
        }
      });
      const approval = await api.createApprovalRequest({
        trace_id: risk.trace_id,
        requested_by: "user:frontend_operator",
        resource_type: "repair_suggestion",
        resource_id: suggestion.suggestion_id,
        action: "approve_repair",
        risk_evaluation_id: risk.evaluation_id,
        required_role: risk.required_approval_roles[0] ?? "reviewer",
        payload: {
          suggestion_id: suggestion.suggestion_id,
          run_id: suggestion.run_id,
          case_id: suggestion.case_id,
          dry_run_id: relatedDryRun?.dry_run_id,
          risk_evaluation_id: risk.evaluation_id
        }
      });
      setApprovalRequests((current) => [approval, ...current.filter((item) => item.approval_id !== approval.approval_id)]);
      setWorkerNotice(`${approval.approval_id} 已提交审核`);
      await refreshRuns(true);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function applyRepairSuggestionAction(suggestion: RepairSuggestionRead) {
    setError("");
    setWorkerNotice("");
    try {
      const result = await api.applyRepairSuggestion(suggestion.run_id, suggestion.suggestion_id, {
        suggestion_id: suggestion.suggestion_id,
        worker_id: "frontend-repair-apply-worker",
        max_jobs: 1,
        payload: {
          selected_run_id: suggestion.run_id,
          case_id: suggestion.case_id,
          source: "repair_page"
        }
      });
      setWorkerNotice(`${result.command_id} ${result.status}，应用=${suggestion.suggestion_id}`);
      await refreshRuns(true);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function archiveRepairSuggestionAction(suggestion: RepairSuggestionRead) {
    setError("");
    setWorkerNotice("");
    try {
      const archived = await api.archiveRepairSuggestion(suggestion.run_id, suggestion.suggestion_id, {
        reason: "archived from repair workspace"
      });
      setWorkerNotice(`${archived.suggestion_id} ${archived.status}`);
      await refreshRuns(true);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function createDraftSpecFromRepairApplication(application: RepairApplicationRead) {
    setError("");
    setWorkerNotice("");
    try {
      const result = await api.createRepairApplicationDraftSpec(application.run_id, application.application_id, {
        status: "draft"
      });
      setWorkerNotice(`${result.executable_spec.spec_id} 已创建修复草案`);
      await refreshRuns(true);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function validateRepairApplicationDraftAction(application: RepairApplicationRead) {
    setError("");
    setWorkerNotice("");
    try {
      const result = await api.validateRepairApplicationDraft(application.run_id, application.application_id, {
        language: "zh-CN",
        create_run: true,
        dispatch_worker: false
      });
      const runCount = result.execution_batch?.created_count ?? 0;
      setWorkerNotice(`${application.application_id} ${result.compile_result.status}，验证执行=${runCount}`);
      await refreshRuns(true);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function requestCodeRepairRegressionAction(change: CodeRepairChangeRead) {
    setError("");
    setWorkerNotice("");
    const specId = selected?.executable_spec_id;
    if (!specId) {
      setWorkerNotice("没有可用于回归的执行规格");
      return;
    }
    try {
      const result = await api.requestCodeRepairPreMergeRegression(change.run_id, change.application_id, change.change_id, {
        spec_ids: [specId],
        dispatch_worker: false
      });
      setWorkerNotice(`${result.batch_id} 已创建合并前回归批次`);
      await refreshRuns(true);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function openCodeRepairPullRequestAction(change: CodeRepairChangeRead) {
    setError("");
    setWorkerNotice("");
    try {
      const result = await api.requestCodeRepairPullRequestOpen(change.run_id, change.application_id, change.change_id, {
        title: `Code repair ${change.change_id}`,
        draft: true,
        worker_id: "frontend-code-repair-pr-worker"
      });
      setWorkerNotice(`${result.command_id} ${result.status}，打开 PR=${change.change_id}`);
      await refreshRuns(true);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function syncCodeRepairStatusAction(change: CodeRepairChangeRead) {
    setError("");
    setWorkerNotice("");
    try {
      const result = await api.requestCodeRepairStatusSync(change.run_id, change.application_id, change.change_id, {
        worker_id: "frontend-code-repair-sync-worker"
      });
      setWorkerNotice(`${result.command_id} ${result.status}，同步=${change.change_id}`);
      await refreshRuns(true);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function mergeCodeRepairAction(change: CodeRepairChangeRead) {
    setError("");
    setWorkerNotice("");
    try {
      const result = await api.requestCodeRepairMerge(change.run_id, change.application_id, change.change_id, {
        worker_id: "frontend-code-repair-merge-worker"
      });
      setWorkerNotice(`${result.command_id} ${result.status}，合并=${change.change_id}`);
      await refreshRuns(true);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  return (
    <Page>
      <PageHeader
        title="修复治理"
        subtitle={`${rows.length} runs · 第 ${page} 页`}
        actions={
          <>
            {selected && <IconButton icon={<ChevronLeft size={16} />} label="返回列表" onClick={() => setSelected(null)} />}
            <IconButton icon={<RefreshCw size={16} />} label="刷新" onClick={() => void refreshRepairWorkspace()} />
            <IconButton icon={<Wrench size={16} />} label="生成建议" onClick={() => void triggerRepairSuggestion()} />
            <IconButton
              icon={<FlaskConical size={16} />}
              label="Dry-run"
              onClick={() => void triggerDryRun()}
              disabled={!selected || !repairSuggestions.length}
            />
            <IconButton
              icon={<ShieldCheck size={16} />}
              label="Auto-Heal"
              onClick={() => void triggerAutoHealing()}
              disabled={!canTriggerAutoHealing}
            />
          </>
        }
      />
      <Toolbar className="filter-toolbar">
        <Select
          value={filters.status}
          onChange={(value) => {
            setPage(1);
            setFilters((current) => ({ ...current, status: value }));
          }}
          options={statuses}
          placeholder="状态"
        />
        <Select
          value={filters.executor}
          onChange={(value) => {
            setPage(1);
            setFilters((current) => ({ ...current, executor: value }));
          }}
          options={executors}
          placeholder="执行器"
        />
        <Input
          value={filters.executable_spec_id}
          onChange={(value) => {
            setPage(1);
            setFilters((current) => ({ ...current, executable_spec_id: value }));
          }}
          icon={<Search size={15} />}
          placeholder="规格 ID"
        />
        <Input
          value={filters.case_id}
          onChange={(value) => {
            setPage(1);
            setFilters((current) => ({ ...current, case_id: value }));
          }}
          icon={<Search size={15} />}
          placeholder="用例 ID"
        />
      </Toolbar>
      <LoadBanner state={state} error={error} />
      {workerNotice && <NoticeBanner text={workerNotice} />}
      {!selected ? (
        <Panel title="执行记录" icon={<Play size={17} />}>
          <RunTable rows={rows} onSelect={setSelected} />
          <PaginationBar page={page} hasNext={hasNext} onPrev={() => setPage((current) => Math.max(1, current - 1))} onNext={() => setPage((current) => current + 1)} />
        </Panel>
      ) : (
        <DetailPanel title="修复工作区" icon={<Wrench size={17} />}>
          {selected ? (
            <>
              <KeyValue label="Run ID" value={selected.run_id} />
              <KeyValue label="Status" value={<StatusBadge status={selected.status} />} />
              <KeyValue label="Spec" value={selected.executable_spec_id ?? "-"} />
              <KeyValue label="Functional" value={selected.functional_case_id ? `${selected.functional_case_id} v${selected.functional_case_version ?? "-"}` : "-"} />
              <KeyValue label="Case" value={`${selected.case_id} v${selected.case_version}`} />
              <KeyValue label="Executor" value={selected.executor} />
              <KeyValue label="Feature Hash" value={selected.feature_file_hash ?? "-"} />
              <div className="command-actions">
                <Link className="button" to={`/runs?run_id=${encodeURIComponent(selected.run_id)}`}>
                  <Play size={16} />
                  <span>执行详情</span>
                </Link>
              </div>
              <AssertionReviewPanel rows={assertionReviews} />
              <FailureClassificationPanel rows={failureClassifications} />
              <RepairSuggestionPanel
                approvals={approvalRequests}
                dryRuns={dryRuns}
                rows={repairSuggestions}
                onApply={(suggestion) => void applyRepairSuggestionAction(suggestion)}
                onArchive={(suggestion) => void archiveRepairSuggestionAction(suggestion)}
                onRequestApproval={(suggestion) => void requestApprovalForSuggestion(suggestion)}
              />
              <RepairApplicationPanel
                rows={repairApplications}
                onCreateDraft={(application) => void createDraftSpecFromRepairApplication(application)}
                onValidateDraft={(application) => void validateRepairApplicationDraftAction(application)}
              />
              <CodeRepairChangePanel
                rows={codeRepairChanges}
                onRequestRegression={(change) => void requestCodeRepairRegressionAction(change)}
                onOpenPullRequest={(change) => void openCodeRepairPullRequestAction(change)}
                onSyncStatus={(change) => void syncCodeRepairStatusAction(change)}
                onMerge={(change) => void mergeCodeRepairAction(change)}
              />
              <AutoHealingResultPanel command={autoHealingCommand} />
              <DryRunPanel approvals={approvalRequests} rows={dryRuns} />
              <WorkerCommandPanel rows={visibleCommands} onCancel={cancelCommand} onRetry={retryCommand} />
            </>
          ) : (
            <EmptyState icon={<Wrench size={20} />} text="No run" />
          )}
        </DetailPanel>
      )}
    </Page>
  );
}

function RunTable({
  rows,
  selectedId,
  compact = false,
  onSelect
}: {
  rows: ExecutionRunRead[];
  selectedId?: string;
  compact?: boolean;
  onSelect?: (run: ExecutionRunRead) => void;
}) {
  return (
    <table className={`data-table run-table${compact ? " compact-table compact-run-table" : ""}`}>
      <thead>
        <tr>
          <th>{displayText("Run ID")}</th>
          {!compact && <th>{displayText("Spec / Case")}</th>}
          <th>{displayText("Status")}</th>
          <th>{displayText("Executor")}</th>
          {!compact && <th>{displayText("Finished")}</th>}
        </tr>
      </thead>
      <tbody>
        {rows.map((run) => (
          <tr className={selectedId === run.run_id ? "selected" : ""} key={run.run_id} onClick={() => onSelect?.(run)}>
            <td className="mono">{run.run_id}</td>
            {!compact && <td className="mono">{run.executable_spec_id ?? run.case_id}</td>}
            <td><StatusBadge status={run.status} /></td>
            <td>{run.executor}</td>
            {!compact && <td>{formatDate(run.finished_at)}</td>}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function BatchTable({
  rows,
  selectedId,
  onSelect
}: {
  rows: ExecutionBatchRead[];
  selectedId?: string;
  onSelect?: (batch: ExecutionBatchRead) => void;
}) {
  return (
    <table className="data-table batch-table">
      <thead>
        <tr>
          <th>{displayText("Batch ID")}</th>
          <th>{displayText("Status")}</th>
          <th>{displayText("Runs")}</th>
          <th>{displayText("Skipped")}</th>
          <th>{displayText("Worker")}</th>
          <th>{displayText("Created")}</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((batch) => (
          <tr className={selectedId === batch.batch_id ? "selected" : ""} key={batch.batch_id} onClick={() => onSelect?.(batch)}>
            <td className="mono">{batch.batch_id}</td>
            <td><StatusBadge status={batch.status} /></td>
            <td>{batch.run_ids.length}</td>
            <td>{batch.skipped.length}</td>
            <td className="mono">{batch.worker_command_id ?? "-"}</td>
            <td>{formatDate(batch.created_at)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function BatchGatePanel({ gate, onError }: { gate: CiGateEvaluationRead | null; onError?: (message: string) => void }) {
  if (!gate) {
    return null;
  }

  const writeback = asJsonRecord(gate.writeback);
  const hasWriteback = Object.keys(writeback).length > 0;
  const openGateReport = () => {
    api.openFileUrl(api.ciGateReportUrl(gate.evaluation_id, "html", "inline"))
      .catch((err) => onError?.(errorMessage(err)));
  };
  const openStatusPayload = () => {
    api.openFileUrl(api.ciGateStatusPayloadUrl(gate.evaluation_id))
      .catch((err) => onError?.(errorMessage(err)));
  };

  return (
    <div className="job-panel">
      <div className="artifact-title">{displayText("CI Gate")}</div>
      <div className="job-card">
        <div className="job-card-head">
          <span className="mono">{gate.integration_id}</span>
          <div className="command-actions">
            <Badge value={gate.status} />
            <button
              className="icon-only"
              title="打开门禁报告"
              onClick={openGateReport}
            >
              <Eye size={15} />
            </button>
            <button
              className="icon-only"
              title="打开状态载荷"
              onClick={openStatusPayload}
            >
              <FileCode2 size={15} />
            </button>
          </div>
        </div>
        <div className="job-grid">
          <KeyValue label="Evaluation" value={gate.evaluation_id} />
          <KeyValue label="Evaluated" value={formatDate(gate.evaluated_at)} />
          <KeyValue label="By" value={gate.evaluated_by} />
          <KeyValue label="Runs" value={String(gate.summary.run_count ?? "-")} />
          <KeyValue label="Skipped" value={String(gate.summary.skipped_count ?? "-")} />
          <KeyValue label="Failures" value={String(gate.summary.failure_count ?? "-")} />
        </div>
        {hasWriteback && (
          <div className="job-grid">
            <KeyValue label="Writeback" value={<Badge value={stringValue(writeback.published) === "true" ? "published" : "skipped"} />} />
            <KeyValue label="Reason" value={stringValue(writeback.reason) || "-"} />
            <KeyValue label="Provider" value={stringValue(writeback.provider) || "-"} />
            <KeyValue label="State" value={stringValue(writeback.provider_state) || stringValue(writeback.status) || "-"} />
            <KeyValue label="Repository" value={stringValue(writeback.repository_id) || "-"} />
            <KeyValue label="Commit SHA" value={stringValue(writeback.commit_sha) || "-"} />
            <KeyValue label="Context" value={<span className="mono">{stringValue(writeback.context) || "-"}</span>} />
            <KeyValue label="Target URL" value={<span className="mono truncate">{stringValue(writeback.target_url) || "-"}</span>} />
          </div>
        )}
        <div className="result-list">
          {gate.checks.map((check) => (
            <div className="result-row" key={check.name}>
              <span className="mono">{check.name}</span>
              <Badge value={check.status} />
              <strong>{check.reason}</strong>
            </div>
          ))}
        </div>
        {hasWriteback && (
          <details className="disclosure">
            <summary>回写</summary>
            <JsonView data={gate.writeback} compact />
          </details>
        )}
      </div>
    </div>
  );
}

function BatchWorkerCommandPanel({ command }: { command: WorkerCommandRead | null }) {
  if (!command) {
    return (
      <div className="job-panel">
        <div className="artifact-title">{displayText("Worker Command")}</div>
        <EmptyState icon={<Layers3 size={20} />} text="No worker command" />
      </div>
    );
  }

  return (
    <div className="job-panel">
      <div className="artifact-title">{displayText("Worker Command")}</div>
      <div className="job-card">
        <div className="job-card-head">
          <Link className="mono" to={`/jobs?command_id=${encodeURIComponent(command.command_id)}`}>{command.command_id}</Link>
          <Badge value={command.status} />
        </div>
        <div className="job-grid">
          <KeyValue label="Type" value={command.command_type} />
          <KeyValue label="Worker" value={command.worker_id} />
          <KeyValue label="Requested By" value={command.requested_by} />
          <KeyValue label="Max Jobs" value={command.max_jobs} />
          <KeyValue label="Processed" value={String(command.result.processed_jobs ?? "-")} />
          <KeyValue label="Finished" value={formatDate(command.finished_at)} />
        </div>
        {command.error && <pre className="error-block">{command.error}</pre>}
      </div>
    </div>
  );
}

function BatchSkippedPanel({ rows }: { rows: ExecutionBatchDetailRead["skipped"] }) {
  if (!rows.length) {
    return null;
  }
  return (
    <div className="job-panel">
      <div className="artifact-title">{displayText("Skipped")}</div>
      <div className="result-list">
        {rows.map((item, index) => (
          <div className="result-row" key={`${item.spec_id}-${index}`}>
            <span className="mono">{item.spec_id || "-"}</span>
            <Badge value={item.reason} />
            <strong>{item.detail ?? "-"}</strong>
          </div>
        ))}
      </div>
    </div>
  );
}

function BatchRunDetails({ rows }: { rows: ExecutionBatchDetailRead["run_details"] }) {
  if (!rows.length) {
    return (
      <div className="job-panel">
        <div className="artifact-title">{displayText("Runs")}</div>
        <EmptyState icon={<Play size={20} />} text="No runs" />
      </div>
    );
  }

  return (
    <div className="job-panel">
      <div className="artifact-title">{displayText("Runs & Artifacts")}</div>
      {rows.map((item) => (
        <div className="job-card" key={item.run.run_id}>
          <div className="job-card-head">
            <span className="mono">{item.run.run_id}</span>
            <div className="command-actions">
              <Badge value={item.run.status} />
	              <Link className="button" to={`/repair?run_id=${encodeURIComponent(item.run.run_id)}`}>
	                <AlertTriangle size={15} />
	                <span>分诊/修复</span>
	              </Link>
            </div>
          </div>
          <div className="job-grid">
            <KeyValue label="Spec" value={item.run.executable_spec_id ?? "-"} />
            <KeyValue label="Functional" value={item.run.functional_case_id ?? "-"} />
            <KeyValue label="Executor" value={item.run.executor} />
            <KeyValue label="Finished" value={formatDate(item.run.finished_at)} />
          </div>
          <ArtifactTable rows={item.artifacts} runId={item.run.run_id} />
        </div>
      ))}
    </div>
  );
}

function AppiumRunSummaryPanel({ summary, runId }: { summary: AppiumRunSummary | null; runId: string }) {
  const [error, setError] = useState("");
  if (!summary) return null;

  function openArtifact(artifact: ExecutionRunArtifactRead | undefined) {
    if (!artifact) return;
    setError("");
    api.openFileUrl(api.artifactFileUrl(runId, artifact.id, "inline")).catch((err) => setError(errorMessage(err)));
  }

  return (
    <div className="job-panel">
      <div className="artifact-title">{displayText("Appium")}</div>
      <div className="job-card">
        <div className="job-card-head">
          <div>
            <div className="event-title">移动端执行摘要</div>
            <div className="event-subtitle">无需打开产物表即可查看 Appium 请求和结果证据。</div>
          </div>
          <Badge value={summary.simulationMode ? "simulated" : "real"} />
        </div>
        {error && <LoadBanner state="error" error={error} />}
        <div className="spec-summary-grid">
          <KeyValue label="Device Profile" value={summary.deviceProfile} />
          <KeyValue label="Platform" value={summary.platformName} />
          <KeyValue label="Adapter" value={summary.adapterName} />
          <KeyValue label="Mode" value={summary.adapterMode} />
          <KeyValue label="Simulation" value={<Badge value={summary.simulationMode ? "enabled" : "disabled"} />} />
          <KeyValue label="Appium Server" value={<span className="mono truncate" title={summary.appiumServerUrl}>{summary.appiumServerUrl}</span>} />
          <KeyValue label="App Ref" value={<span className="mono truncate" title={summary.appRef}>{summary.appRef}</span>} />
          <KeyValue label="Feature File" value={<span className="mono truncate" title={summary.featureFile}>{summary.featureFile}</span>} />
        </div>
        <div className="command-actions">
          <button className="button" type="button" disabled={!summary.requestArtifact} onClick={() => openArtifact(summary.requestArtifact)}>
            <FileText size={15} />
            <span>Appium 请求</span>
          </button>
          <button className="button" type="button" disabled={!summary.resultArtifact} onClick={() => openArtifact(summary.resultArtifact)}>
            <FileText size={15} />
            <span>Appium 结果</span>
          </button>
        </div>
      </div>
    </div>
  );
}

function ArtifactTable({ rows, runId }: { rows: ExecutionRunArtifactRead[]; runId: string }) {
  const [preview, setPreview] = useState<ExecutionRunArtifactRead | null>(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const [previewError, setPreviewError] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    let currentUrl = "";
    if (!preview) {
      setPreviewUrl("");
      setPreviewError("");
      return;
    }
    setPreviewUrl("");
    setPreviewError("");
    if (!canEmbedArtifact(preview) || isTextArtifact(preview)) {
      return;
    }
    api.fetchFileObjectUrl(api.artifactFileUrl(runId, preview.id, "inline"))
      .then((url) => {
        if (cancelled) {
          URL.revokeObjectURL(url);
          return;
        }
        currentUrl = url;
        setPreviewUrl(url);
      })
      .catch((err) => {
        if (!cancelled) {
          setPreviewUrl("");
          setPreviewError(errorMessage(err));
        }
      });
    return () => {
      cancelled = true;
      if (currentUrl) {
        URL.revokeObjectURL(currentUrl);
      }
    };
  }, [preview, runId]);

  function openPreview(artifact: ExecutionRunArtifactRead) {
    setError("");
    if (canEmbedArtifact(artifact)) {
      setPreview(artifact);
      return;
    }
    api.openFileUrl(api.artifactFileUrl(runId, artifact.id, "inline")).catch((err) => setError(errorMessage(err)));
  }

  function download(artifact: ExecutionRunArtifactRead) {
    setError("");
    api.downloadFileUrl(api.artifactFileUrl(runId, artifact.id, "attachment"), artifact.path).catch((err) => setError(errorMessage(err)));
  }

  return (
    <div className="artifact-list">
      <div className="artifact-title">{displayText("Artifacts")}</div>
      {error && <LoadBanner state="error" error={error} />}
      <table className="data-table compact-table artifact-table">
        <thead>
          <tr>
            <th>{displayText("Type")}</th>
            <th>{displayText("Path")}</th>
            <th>{displayText("Hash")}</th>
            <th>{displayText("Operations")}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((artifact, index) => (
            <tr key={`${artifact.path}-${index}`}>
              <td>{artifact.artifact_type}</td>
              <td className="mono truncate" title={artifact.path}>{artifact.path}</td>
              <td className="mono hash">{artifact.hash ?? "-"}</td>
              <td className="row-actions">
                <button className="icon-only" title="预览" onClick={() => openPreview(artifact)}><Eye size={15} /></button>
                <button className="icon-only" title="下载" onClick={() => download(artifact)}><Download size={15} /></button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {!rows.length && <EmptyState icon={<FileText size={20} />} text="No artifacts" />}
      <Modal open={Boolean(preview)} title={preview?.artifact_type ?? "Preview"} onClose={() => setPreview(null)} wide>
        {preview && (
          <div className="stack">
            <div className="spec-summary-grid">
              <KeyValue label="Type" value={preview.artifact_type} />
              <KeyValue label="Path" value={<span className="mono truncate">{preview.path}</span>} />
              <KeyValue label="Hash" value={preview.hash ?? "-"} />
              <KeyValue
                label="Role"
                value={String(objectValue(preview.metadata)?.artifact_role ?? objectValue(preview.metadata)?.evidence_role ?? "-")}
              />
              <KeyValue label="Verify Profile" value={String(objectValue(preview.metadata)?.verify_profile ?? "-")} />
            </div>
            <ArtifactPreview artifact={preview} runId={runId} url={previewUrl} previewError={previewError} />
            {hasObjectEntries(preview.metadata) && (
              <details className="disclosure">
                <summary>元数据</summary>
                <JsonView data={preview.metadata} compact />
              </details>
            )}
          </div>
        )}
      </Modal>
    </div>
  );
}

function DocumentEvidencePanel({ source }: { source: RequirementSourceRead }) {
  const normalization = asJsonRecord(source.metadata.document_normalization);
  const sourceReferences = dictList(normalization.source_references);
  const imageIndex = dictList(normalization.image_index);
  const metricDefinitions = dictList(normalization.metric_definitions);
  const [error, setError] = useState("");

  function evidenceFileUrl(item: JsonRecord, disposition: "inline" | "attachment") {
    const imageId = stringValue(item.image_id);
    if (!imageId) return "";
    return api.requirementEvidenceImageFileUrl(source.source_id, imageId, disposition);
  }

  async function openEvidenceImage(item: JsonRecord) {
    setError("");
    const url = evidenceFileUrl(item, "inline");
    if (!url) return;
    try {
      await api.openFileUrl(url);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function downloadEvidenceImage(item: JsonRecord) {
    setError("");
    const url = evidenceFileUrl(item, "attachment");
    if (!url) return;
    try {
      await api.downloadFileUrl(url, stringValue(item.filename) || `${stringValue(item.image_id) || "evidence-image"}.png`);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  if (!Object.keys(normalization).length) {
    return (
      <div className="job-panel">
        <div className="artifact-title">文档证据</div>
        <EmptyState icon={<FileText size={20} />} text="暂无文档证据" />
      </div>
    );
  }

  return (
    <div className="job-panel">
      <div className="artifact-title">文档证据</div>
      {error && <LoadBanner state="error" error={error} />}
      <div className="evidence-grid">
        <EvidenceSection
          title="来源引用"
          emptyText="暂无来源引用"
          rows={sourceReferences}
          columns={[
            ["来源文件", (item) => stringValue(item.source_file)],
            ["章节/首行", (item) => stringValue(item.section)],
            ["行数", (item) => stringValue(item.line_count)],
            ["字符数", (item) => stringValue(item.char_count)]
          ]}
        />
        <EvidenceSection
          title="图片索引"
          emptyText="暂无图片索引"
          rows={imageIndex}
          columns={[
            ["图片ID", (item) => stringValue(item.image_id)],
            ["文件名", (item) => stringValue(item.filename)],
            ["来源", (item) => stringValue(item.source_file || item.docx_member)],
            ["OCR", (item) => {
              const status = stringValue(item.ocr_status);
              const text = stringValue(item.ocr_text);
              const warning = stringValue(item.ocr_warning);
              return [status, text || warning].filter(Boolean).join(" · ");
            }],
            ["说明", (item) => stringValue(item.description)],
            ["操作", (item) => stringValue(item.image_id)]
          ]}
          actions={(item) => stringValue(item.image_id) ? (
            <div className="row-actions">
              <button className="icon-only" title="预览图片证据" onClick={() => void openEvidenceImage(item)}><Eye size={15} /></button>
              <button className="icon-only" title="下载图片证据" onClick={() => void downloadEvidenceImage(item)}><Download size={15} /></button>
            </div>
          ) : null}
        />
        <EvidenceSection
          title="指标口径"
          emptyText="暂无指标口径"
          rows={metricDefinitions}
          columns={[
            ["指标名称", (item) => stringValue(item.metric_name || item.name)],
            ["数据来源", (item) => stringValue(item.data_source)],
            ["统计口径/计算逻辑", (item) => stringValue(item.definition || item.calculation || item.formula)],
            ["备注", (item) => stringValue(item.notes || item.remark)]
          ]}
        />
      </div>
      <details className="disclosure">
        <summary>规范化元数据</summary>
        <JsonView data={normalization} compact />
      </details>
    </div>
  );
}

function EvidenceSection({
  title,
  emptyText,
  rows,
  columns,
  actions
}: {
  title: string;
  emptyText: string;
  rows: JsonRecord[];
  columns: Array<[string, (item: JsonRecord) => string]>;
  actions?: (item: JsonRecord) => ReactNode;
}) {
  return (
    <div className="evidence-section">
      <div className="artifact-title">{title}</div>
      {rows.length ? (
        <table className="data-table compact-table evidence-table">
          <thead>
            <tr>
              {columns.map(([label]) => <th key={label}>{label}</th>)}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, rowIndex) => (
              <tr key={rowIndex}>
                {columns.map(([label, render]) => {
                  const rendered = render(row);
                  if (label === "操作" && actions) {
                    return <td key={label}>{actions(row) || "-"}</td>;
                  }
                  return <td key={label} title={rendered}>{rendered || "-"}</td>;
                })}
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <EmptyState icon={<FileText size={20} />} text={emptyText} />
      )}
    </div>
  );
}

function GenerationRunsView({ rows }: { rows: FunctionalCaseGenerationRunRead[] }) {
  const [error, setError] = useState("");

  async function downloadExport(run: FunctionalCaseGenerationRunRead, format: "xlsx" | "xmind") {
    setError("");
    try {
      await api.downloadFunctionalCaseGenerationExport(run.source_id, run.generation_id, format);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  if (!rows.length) {
    return (
      <div className="job-panel">
        <div className="artifact-title">生成记录</div>
        <EmptyState icon={<FlaskConical size={20} />} text="No generation runs" />
      </div>
    );
  }

  return (
    <div className="job-panel">
      <div className="artifact-title">生成记录</div>
      {error && <LoadBanner state="error" error={error} />}
      {rows.slice(0, 3).map((run) => {
        const warnings = stringList(run.result.warnings);
        const qualityGate = asJsonRecord(run.raw_output.quality_gate);
        const qualityVerdict = String(qualityGate.verdict ?? "-");
        const qualityReasons = stringList(qualityGate.reasons);
        const qualityBlockingItems = stringList(qualityGate.blocking_items);
        const warningText = warnings.length > 0
          ? warnings.join(" / ")
          : run.generation_mode === "deterministic_stub"
            ? "本地 stub 已启用"
            : "-";
        return (
          <div className="job-card" key={run.generation_id}>
            <div className="job-card-head">
              <span className="mono">{run.generation_id}</span>
              <div className="command-actions">
                <button className="icon-only" title="导出测试用例 Excel" onClick={() => void downloadExport(run, "xlsx")}><Download size={15} /></button>
                <button className="icon-only" title="导出测试点 XMind" onClick={() => void downloadExport(run, "xmind")}><FileText size={15} /></button>
                <Badge value={run.status} />
              </div>
            </div>
            <div className="job-grid">
              <KeyValue label="模式" value={<Badge value={run.generation_mode} />} />
              <KeyValue label="模型" value={run.llm_model ?? "-"} />
              <KeyValue label="质量门" value={<Badge value={qualityVerdict} />} />
              <KeyValue label="提醒" value={warningText} />
              <KeyValue label="用例数" value={run.case_count} />
              <KeyValue label="覆盖项" value={run.coverage_matrix.length} />
              <KeyValue label="待确认" value={run.open_questions.length} />
              <KeyValue label="生成时间" value={formatDate(run.created_at)} />
            </div>
            {(qualityReasons.length > 0 || qualityBlockingItems.length > 0) && (
              <div className="alert-card warn">
                <strong>生成质量结论</strong>
                {qualityReasons.length > 0 && <span>原因：{qualityReasons.join(" / ")}</span>}
                {qualityBlockingItems.length > 0 && <span>阻塞项：{qualityBlockingItems.join(" / ")}</span>}
              </div>
            )}
            <details className="disclosure">
              <summary>覆盖矩阵</summary>
              <JsonView data={run.coverage_matrix} />
            </details>
            <details className="disclosure">
              <summary>待确认项</summary>
              <JsonView data={run.open_questions} />
            </details>
            <details className="disclosure">
              <summary>生成结果</summary>
              <JsonView data={run.result} />
            </details>
            <details className="disclosure">
              <summary>原始输出</summary>
              <JsonView data={run.raw_output} />
            </details>
          </div>
        );
      })}
    </div>
  );
}

function JobStatusPanel({ rows, batches = [] }: { rows: JobQueueRead[]; batches?: ExecutionBatchRead[] }) {
  if (!rows.length) {
    return (
      <div className="job-panel">
        <div className="artifact-title">{displayText("Job")}</div>
        <EmptyState icon={<Layers3 size={20} />} text="No job record" />
      </div>
    );
  }

  return (
    <div className="job-panel">
      <div className="artifact-title">{displayText("Job")}</div>
      {rows.map((job) => {
        const batch = findBatchForJob(job, batches);
        return (
          <div className="job-card" key={job.job_id}>
            <div className="job-card-head">
              <span className="mono">{job.job_id}</span>
              <Badge value={job.status} />
            </div>
            <div className="job-grid">
              <KeyValue label="Type" value={job.job_type} />
              <KeyValue label="Attempts" value={job.attempts} />
              <KeyValue label="Executor" value={job.executor ?? "-"} />
              <KeyValue label="Run" value={job.run_id ? <Link to={`/runs?run_id=${encodeURIComponent(job.run_id)}`}>{job.run_id}</Link> : "-"} />
              <KeyValue
                label="Command"
                value={job.worker_command_id ? <Link to={`/jobs?command_id=${encodeURIComponent(job.worker_command_id)}`}>{job.worker_command_id}</Link> : "-"}
              />
              <KeyValue
                label="Batch"
                value={batch ? <Link to={`/execution-batches?batch_id=${encodeURIComponent(batch.batch_id)}`}>{batch.batch_id}</Link> : "-"}
              />
              <KeyValue label="Locked By" value={job.lock_owner ?? "-"} />
              <KeyValue label="Run At" value={formatDate(job.run_at)} />
              <KeyValue label="Locked At" value={formatDate(job.locked_at)} />
            </div>
            {job.last_error && <pre className="error-block">{job.last_error}</pre>}
          </div>
        );
      })}
    </div>
  );
}

function WorkerCommandPanel({
  rows,
  onCancel,
  onRetry
}: {
  rows: WorkerCommandRead[];
  onCancel: (commandId: string) => void;
  onRetry: (commandId: string) => void;
}) {
  if (!rows.length) {
    return (
      <div className="job-panel">
        <div className="artifact-title">{displayText("Worker Commands")}</div>
        <EmptyState icon={<Layers3 size={20} />} text="No worker commands" />
      </div>
    );
  }

  return (
    <div className="job-panel">
      <div className="artifact-title">{displayText("Worker Commands")}</div>
      {rows.map((command) => (
        <div className="job-card" key={command.command_id}>
          <div className="job-card-head">
            <Link className="mono" to={`/jobs?command_id=${encodeURIComponent(command.command_id)}`}>{command.command_id}</Link>
            <div className="command-actions">
              <Badge value={command.status} />
              {isActiveCommandStatus(command.status) && (
                <button className="icon-only danger" title="取消" onClick={() => onCancel(command.command_id)}><X size={15} /></button>
              )}
              {isRetriableCommandStatus(command.status) && (
                <button className="icon-only" title="重试" onClick={() => onRetry(command.command_id)}><RefreshCw size={15} /></button>
              )}
            </div>
          </div>
          <div className="job-grid">
            <KeyValue label="Type" value={command.command_type} />
            <KeyValue label="Worker" value={command.worker_id} />
            <KeyValue label="Run" value={command.target_run_id ?? "-"} />
            <KeyValue label="Job" value={command.target_job_id ?? "-"} />
            <KeyValue label="Requested By" value={command.requested_by} />
            <KeyValue label="Max Jobs" value={command.max_jobs} />
            <KeyValue label="Processed" value={String(command.result.processed_jobs ?? "-")} />
            <KeyValue label="Finished" value={formatDate(command.finished_at)} />
          </div>
          {command.error && <pre className="error-block">{command.error}</pre>}
        </div>
      ))}
    </div>
  );
}

function AutoHealingResultPanel({ command }: { command: WorkerCommandRead | null }) {
  if (!command) {
    return (
      <div className="job-panel">
        <div className="artifact-title">{displayText("Auto-Healing Result")}</div>
        <EmptyState icon={<ShieldCheck size={20} />} text="No auto-healing result" />
      </div>
    );
  }

  const result = command.result ?? {};
  const policy = objectValue(result.policy) ?? {};
  const classification = objectValue(policy.classification) ?? {};
  const failureMemory = objectValue(policy.failure_memory) ?? {};
  const repairSuggestion = objectValue(policy.repair_suggestion) ?? {};
  const status = stringValue(result.auto_healing_status) || command.status;
  const nextAction = stringValue(result.next_action) || "-";
  const blockedReasons = stringList(result.blocked_reasons);
  const prUrl = stringValue(result.pr_url);
  const prProvider = stringValue(result.pr_provider);
  const prNumber = stringValue(result.pr_number);
  const memoryCount = stringValue(failureMemory.similar_occurrence_count) || "0";
  const memoryMaxAllowed = stringValue(failureMemory.max_allowed) || "-";
  const confidence = stringValue(classification.confidence);
  const confidenceText = confidence ? `${Math.round(Number(confidence) * 100)}%` : "-";

  return (
    <div className="job-panel">
      <div className="artifact-title">{displayText("Auto-Healing Result")}</div>
      <div className="job-card">
        <div className="job-card-head">
          <Link className="mono" to={`/jobs?command_id=${encodeURIComponent(command.command_id)}`}>{command.command_id}</Link>
          <div className="command-actions">
            <Badge value={status} />
            <Badge value={command.status} />
          </div>
        </div>
        <div className="job-grid">
          <KeyValue label="Auto Status" value={status} />
          <KeyValue label="Next Action" value={nextAction} />
          <KeyValue label="Policy" value={stringValue(policy.version) || "-"} />
          <KeyValue label="Executor" value={stringValue(policy.executor) || "-"} />
          <KeyValue label="Env" value={stringValue(policy.env_id) || "-"} />
          <KeyValue label="Category" value={stringValue(classification.primary_category) || "-"} />
          <KeyValue label="Confidence" value={confidenceText} />
          <KeyValue label="Suggestion" value={stringValue(repairSuggestion.suggestion_id) || stringValue(result.repair_suggestion_id) || "-"} />
          <KeyValue label="Suggestion Risk" value={stringValue(repairSuggestion.risk) || "-"} />
          <KeyValue label="Failure Memory" value={`${memoryCount}/${memoryMaxAllowed}`} />
          <KeyValue label="Dry Run" value={stringValue(result.dry_run_id) || "-"} />
          <KeyValue label="Repair App" value={stringValue(result.repair_application_id) || "-"} />
          <KeyValue label="Code Change" value={stringValue(result.code_change_id) || "-"} />
          <KeyValue label="Code Status" value={stringValue(result.code_change_status) || "-"} />
          <KeyValue
            label="PR"
            value={safeExternalLink(prUrl)}
          />
          <KeyValue label="PR Provider" value={prProvider || "-"} />
          <KeyValue label="PR Number" value={prNumber || "-"} />
          <KeyValue label="Merge Dispatch" value={String(result.merge_auto_dispatch ?? false)} />
          <KeyValue label="Finished" value={formatDate(command.finished_at)} />
        </div>
        {blockedReasons.length > 0 && (
          <div className="result-list">
            {blockedReasons.map((reason, index) => (
              <div className="result-row" key={`${command.command_id}-blocked-${index}`}>
                <span>已阻断</span>
                <Badge value="blocked" />
                <strong>{reason}</strong>
              </div>
            ))}
          </div>
        )}
        {command.error && <pre className="error-block">{command.error}</pre>}
        <details className="disclosure">
          <summary>策略 JSON</summary>
          <JsonView data={policy} compact />
        </details>
      </div>
    </div>
  );
}

function AssertionReviewPanel({ rows }: { rows: AssertionReviewRead[] }) {
  if (!rows.length) {
    return (
      <div className="job-panel">
        <div className="artifact-title">{displayText("Assertion Reviews")}</div>
        <EmptyState icon={<CheckCircle2 size={20} />} text="No assertion reviews" />
      </div>
    );
  }

  return (
    <div className="job-panel">
      <div className="artifact-title">{displayText("Assertion Reviews")}</div>
      {rows.slice(0, 3).map((review) => (
        <div className="job-card" key={review.review_id}>
          <div className="job-card-head">
            <span className="mono">{review.review_id}</span>
            <Badge value={review.status} />
          </div>
          <div className="job-grid">
            <KeyValue label="Assertions" value={review.assertions.length} />
            <KeyValue label="Evidence Gaps" value={review.evidence_gaps.length ? review.evidence_gaps.join(", ") : "-"} />
            <KeyValue label="Created" value={formatDate(review.created_at)} />
          </div>
          <div className="result-list">
            {review.assertions.slice(0, 4).map((assertion) => (
              <div className="result-row" key={assertion.assertion_id}>
                <span className="mono">{assertion.assertion_id}</span>
                <Badge value={assertion.status} />
                <strong>{assertion.message ?? "暂无消息"}</strong>
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}

function FailureClassificationPanel({ rows }: { rows: FailureClassificationRead[] }) {
  if (!rows.length) {
    return (
      <div className="job-panel">
        <div className="artifact-title">{displayText("Failure Classifications")}</div>
        <EmptyState icon={<AlertTriangle size={20} />} text="No failure classifications" />
      </div>
    );
  }

  return (
    <div className="job-panel">
      <div className="artifact-title">{displayText("Failure Classifications")}</div>
      {rows.slice(0, 3).map((classification) => {
        const analysis = objectValue(classification.analysis) ?? {};
        return (
          <div className="job-card" key={classification.classification_id}>
            <div className="job-card-head">
              <span className="mono">{classification.classification_id}</span>
              <Badge value={classification.primary_category} />
            </div>
            <div className="job-grid">
              <KeyValue label="Confidence" value={`${Math.round(classification.confidence * 100)}%`} />
              <KeyValue label="Human Review" value={classification.requires_human_review ? "required" : "not required"} />
              <KeyValue label="Evidence" value={classification.evidence_refs.length ? classification.evidence_refs.join(", ") : "-"} />
              <KeyValue label="Mode" value={stringValue(analysis.mode) || "-"} />
              <KeyValue label="Source" value={stringValue(analysis.source) || "-"} />
              <KeyValue label="Model" value={stringValue(analysis.model) || "-"} />
            </div>
            <p className="result-rationale">{classification.rationale}</p>
          </div>
        );
      })}
    </div>
  );
}

function RepairSuggestionPanel({
  approvals = [],
  dryRuns = [],
  rows,
  onApply,
  onArchive,
  onRequestApproval
}: {
  approvals?: ApprovalRequestRead[];
  dryRuns?: DryRunRead[];
  rows: RepairSuggestionRead[];
  onApply?: (suggestion: RepairSuggestionRead) => void;
  onArchive?: (suggestion: RepairSuggestionRead) => void;
  onRequestApproval?: (suggestion: RepairSuggestionRead) => void;
}) {
  if (!rows.length) {
    return (
      <div className="job-panel">
        <div className="artifact-title">{displayText("Repair Suggestions")}</div>
        <EmptyState icon={<Wrench size={20} />} text="No repair suggestions" />
      </div>
    );
  }

  return (
    <div className="job-panel">
      <div className="artifact-title">{displayText("Repair Suggestions")}</div>
      {rows.slice(0, 3).map((suggestion) => {
        const analysis = objectValue(suggestion.analysis) ?? {};
        const approval = approvals.find((item) => item.resource_id === suggestion.suggestion_id);
        const latestDryRun = dryRuns.find((item) => item.suggestion_id === suggestion.suggestion_id);
        const hasPendingApproval = approval?.status === "requested";
        const hasApprovedApproval = approval?.status === "approved";
        const canRequestApproval = onRequestApproval &&
          suggestion.requires_review &&
          !hasPendingApproval &&
          !hasApprovedApproval &&
          !["approved", "rejected", "archived"].includes(suggestion.status);
        const canApply = onApply &&
          approval?.status === "approved" &&
          latestDryRun?.status === "passed" &&
          latestDryRun.next_action === "ready_for_approval" &&
          !["rejected", "archived"].includes(suggestion.status);
        const canArchive = onArchive && suggestion.status !== "archived";
        return (
          <div className="job-card" key={suggestion.suggestion_id}>
            <div className="job-card-head">
              <span className="mono">{suggestion.suggestion_id}</span>
              <div className="command-actions">
                <Badge value={suggestion.type} />
                <Badge value={suggestion.risk} />
                {approval && <Badge value={approval.status} />}
                {canApply && (
                  <button
                    className="icon-only"
                    title="应用修复建议"
                    onClick={() => onApply?.(suggestion)}
                  >
                    <Play size={15} />
                  </button>
                )}
                {canArchive && (
                  <button
                    className="icon-only danger"
                    title="归档修复建议"
                    onClick={() => onArchive?.(suggestion)}
                  >
                    <Archive size={15} />
                  </button>
                )}
                {canRequestApproval && (
                  <button
                    className="icon-only"
                    title="发起审批"
                    onClick={() => onRequestApproval(suggestion)}
                  >
                    <CheckCircle2 size={15} />
                  </button>
                )}
              </div>
            </div>
            <div className="job-grid">
              <KeyValue label="Status" value={suggestion.status} />
              <KeyValue label="Review" value={suggestion.requires_review ? "required" : "not required"} />
              <KeyValue label="Dry Run" value={suggestion.dry_run_allowed ? "allowed" : "blocked"} />
              <KeyValue label="Classification" value={suggestion.classification_id ?? "-"} />
              <KeyValue label="Latest Dry Run" value={latestDryRun ? `${latestDryRun.dry_run_id} ${latestDryRun.status}` : "-"} />
              <KeyValue label="Mode" value={stringValue(analysis.mode) || "-"} />
              <KeyValue label="Source" value={stringValue(analysis.source) || "-"} />
              <KeyValue label="Model" value={stringValue(analysis.model) || "-"} />
              <KeyValue
                label="Approval"
                value={approval ? <Link to={`/approvals?approval_id=${encodeURIComponent(approval.approval_id)}`}>{approval.approval_id}</Link> : "-"}
              />
            </div>
            <p className="result-rationale">{suggestion.summary}</p>
            <div className="result-list">
              {suggestion.proposed_changes.slice(0, 3).map((change, index) => (
                <div className="result-row" key={`${suggestion.suggestion_id}-${index}`}>
                  <span>{change.target}</span>
                  <strong>{change.change}</strong>
                </div>
              ))}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function RepairApplicationPanel({
  rows,
  onCreateDraft,
  onValidateDraft
}: {
  rows: RepairApplicationRead[];
  onCreateDraft?: (application: RepairApplicationRead) => void;
  onValidateDraft?: (application: RepairApplicationRead) => void;
}) {
  if (!rows.length) {
    return (
      <div className="job-panel">
        <div className="artifact-title">{displayText("Repair Applications")}</div>
        <EmptyState icon={<FileCode2 size={20} />} text="No repair applications" />
      </div>
    );
  }

  return (
    <div className="job-panel">
      <div className="artifact-title">{displayText("Repair Applications")}</div>
      {rows.slice(0, 3).map((application) => {
        const draftSpecId = recordStringValue(application.result, "draft_spec_id");
        const validationStatus = recordStringValue(application.result, "draft_validation_status");
        const canCreateDraft = onCreateDraft && !draftSpecId && !["failed", "archived"].includes(application.status);
        const canValidateDraft = onValidateDraft && draftSpecId && validationStatus !== "compiled" && !["failed", "archived"].includes(application.status);
        return (
          <div className="job-card" key={application.application_id}>
            <div className="job-card-head">
              <span className="mono">{application.application_id}</span>
              <div className="command-actions">
                <Badge value={application.status} />
                <Badge value={application.applied ? "applied" : "preview"} />
                {canCreateDraft && (
                  <button
                    className="icon-only"
                    title="创建执行规格草稿"
                    onClick={() => onCreateDraft?.(application)}
                  >
                    <FileCode2 size={15} />
                  </button>
                )}
                {canValidateDraft && (
                  <button
                    className="icon-only"
                    title="校验执行规格草稿"
                    onClick={() => onValidateDraft?.(application)}
                  >
                    <CheckCircle2 size={15} />
                  </button>
                )}
              </div>
            </div>
            <div className="job-grid">
              <KeyValue label="Suggestion" value={application.suggestion_id} />
              <KeyValue label="Approval" value={application.approval_id ?? "-"} />
              <KeyValue label="Dry Run" value={application.dry_run_id ?? "-"} />
              <KeyValue label="Worker" value={application.worker_command_id ?? "-"} />
              <KeyValue label="Draft Spec" value={draftSpecId ?? "-"} />
              <KeyValue label="Validation" value={validationStatus ?? "-"} />
              <KeyValue label="Evidence" value={application.evidence_refs.length ? application.evidence_refs.join(", ") : "-"} />
            </div>
            <div className="result-list">
              {application.patch_preview.slice(0, 3).map((patch, index) => (
                <div className="result-row" key={`${application.application_id}-${index}`}>
                  <span>{stringValue(patch.target) || `patch:${index + 1}`}</span>
                  <strong>{stringValue(patch.change) || stringValue(patch.applicability) || "preview"}</strong>
                </div>
              ))}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function CodeRepairChangePanel({
  rows,
  onRequestRegression,
  onOpenPullRequest,
  onSyncStatus,
  onMerge
}: {
  rows: CodeRepairChangeRead[];
  onRequestRegression?: (change: CodeRepairChangeRead) => void;
  onOpenPullRequest?: (change: CodeRepairChangeRead) => void;
  onSyncStatus?: (change: CodeRepairChangeRead) => void;
  onMerge?: (change: CodeRepairChangeRead) => void;
}) {
  if (!rows.length) {
    return (
      <div className="job-panel">
        <div className="artifact-title">{displayText("Code Repair Changes")}</div>
        <EmptyState icon={<GitPullRequest size={20} />} text="No code repair changes" />
      </div>
    );
  }

  return (
    <div className="job-panel">
      <div className="artifact-title">{displayText("Code Repair Changes")}</div>
      {rows.slice(0, 5).map((change) => {
        const regression = objectValue(change.merge_result.pre_merge_regression);
        const regressionStatus = regression ? stringValue(regression.status) : "";
        const validationStatus = stringValue(change.validation.status) || "-";
        const canOpenPr = onOpenPullRequest && !change.pr_url && ["worktree_applied", "regression_requested", "regression_running"].includes(change.status);
        const canRequestRegression = onRequestRegression && Boolean(change.pr_url) && !change.regression_batch_id && !["merged", "archived"].includes(change.status);
        const canSync = onSyncStatus && Boolean(change.regression_batch_id) && !["merged", "archived"].includes(change.status);
        const canMerge = onMerge && Boolean(change.pr_url) && ["regression_passed", "merge_ready"].includes(change.status);
        return (
          <div className="job-card" key={change.change_id}>
            <div className="job-card-head">
              <span className="mono">{change.change_id}</span>
              <div className="command-actions">
                <Badge value={change.status} />
                {canRequestRegression && (
                  <button
                    className="icon-only"
                    title="创建合并前回归批次"
                    onClick={() => onRequestRegression?.(change)}
                  >
                    <FlaskConical size={15} />
                  </button>
                )}
                {canOpenPr && (
                  <button
                    className="icon-only"
                    title="打开 PR 命令"
                    onClick={() => onOpenPullRequest?.(change)}
                  >
                    <GitPullRequest size={15} />
                  </button>
                )}
                {canSync && (
                  <button
                    className="icon-only"
                    title="同步代码修复状态"
                    onClick={() => onSyncStatus?.(change)}
                  >
                    <RefreshCw size={15} />
                  </button>
                )}
                {canMerge && (
                  <button
                    className="icon-only"
                    title="合并代码修复命令"
                    onClick={() => onMerge?.(change)}
                  >
                    <GitMerge size={15} />
                  </button>
                )}
              </div>
            </div>
            <div className="job-grid">
              <KeyValue label="Repository" value={change.repo_id} />
              <KeyValue label="Branch" value={change.branch_name} />
              <KeyValue label="Base" value={change.base_branch} />
              <KeyValue label="Validation" value={validationStatus} />
              <KeyValue label="Files" value={String(change.changed_files.length)} />
              <KeyValue label="PR" value={change.pr_url ?? "-"} />
              <KeyValue
                label="Regression"
                value={change.regression_batch_id ? <Link to={`/execution-batches?batch_id=${encodeURIComponent(change.regression_batch_id)}`}>{change.regression_batch_id}</Link> : "-"}
              />
              <KeyValue label="Regression Status" value={regressionStatus || "-"} />
              <KeyValue label="Worker" value={change.worker_command_id ? <Link to={`/jobs?command_id=${encodeURIComponent(change.worker_command_id)}`}>{change.worker_command_id}</Link> : "-"} />
              <KeyValue label="Diff" value={change.diff_path ?? "-"} />
            </div>
            <div className="result-list">
              {change.changed_files.slice(0, 4).map((file, index) => (
                <div className="result-row" key={`${change.change_id}-${index}`}>
                  <span className="mono">{stringValue(file.path) || `file:${index + 1}`}</span>
                  <strong>{stringValue(file.operation) || stringValue(file.status) || "已变更"}</strong>
                </div>
              ))}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function DryRunPanel({ approvals = [], rows }: { approvals?: ApprovalRequestRead[]; rows: DryRunRead[] }) {
  if (!rows.length) {
    return (
      <div className="job-panel">
        <div className="artifact-title">{displayText("Dry Runs")}</div>
        <EmptyState icon={<FlaskConical size={20} />} text="No dry runs" />
      </div>
    );
  }

  return (
    <div className="job-panel">
      <div className="artifact-title">{displayText("Dry Runs")}</div>
      {rows.slice(0, 3).map((dryRun) => {
        const approval = approvals.find((item) => item.resource_id === dryRun.suggestion_id);
        const gateCheck = dryRun.checks.find((check) => check.name === "approval_policy" || check.name === "risk_policy");
        return (
          <div className="job-card" key={dryRun.dry_run_id}>
            <div className="job-card-head">
              <span className="mono">{dryRun.dry_run_id}</span>
              <div className="command-actions">
                <Badge value={dryRun.status} />
                <Badge value={dryRun.mode} />
                {approval && <Badge value={approval.status} />}
              </div>
            </div>
            <div className="job-grid">
              <KeyValue label="Suggestion" value={dryRun.suggestion_id} />
              <KeyValue label="Next" value={dryRun.next_action ?? "-"} />
              <KeyValue label="Targets" value={dryRun.targets.length ? dryRun.targets.join(", ") : "-"} />
              <KeyValue label="Evidence" value={dryRun.evidence_refs.length ? dryRun.evidence_refs.join(", ") : "-"} />
              <KeyValue
                label="Approval"
                value={approval ? <Link to={`/approvals?approval_id=${encodeURIComponent(approval.approval_id)}`}>{approval.approval_id}</Link> : "-"}
              />
              <KeyValue label="Gate" value={gateCheck ? `${gateCheck.name}:${gateCheck.status}` : "-"} />
            </div>
            <div className="result-list">
              {dryRun.checks.map((check) => (
                <div className="result-row" key={`${dryRun.dry_run_id}-${check.name}`}>
                  <span>{check.name}</span>
                  <Badge value={check.status} />
                  <strong>{check.message ?? "暂无消息"}</strong>
                </div>
              ))}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function AuditTrailPanel({ rows }: { rows: AuditEventRead[] }) {
  if (!rows.length) {
    return (
      <div className="job-panel">
        <div className="artifact-title">{displayText("Audit Trail")}</div>
        <EmptyState icon={<Archive size={20} />} text="No audit events" />
      </div>
    );
  }

  return (
    <div className="job-panel">
      <div className="artifact-title">{displayText("Audit Trail")}</div>
      {rows.map((event) => (
        <div className="audit-card" key={event.event_id}>
          <div className="job-card-head">
            <div>
              <div className="event-title">{event.action}</div>
              <div className="event-subtitle">{event.actor} · {formatDate(event.created_at)}</div>
            </div>
            <Badge value={event.outcome} />
          </div>
          <div className="audit-resource">
            <span>{event.resource_type}</span>
            <strong className="mono">{event.resource_id}</strong>
          </div>
        </div>
      ))}
    </div>
  );
}

function ArtifactPreview({
  artifact,
  runId,
  url,
  previewError
}: {
  artifact: ExecutionRunArtifactRead;
  runId: string;
  url: string;
  previewError?: string;
}) {
  const [text, setText] = useState("");
  const [state, setState] = useState<LoadState>("idle");
  const [textError, setTextError] = useState("");
  const isText = isTextArtifact(artifact);

  useEffect(() => {
    if (!isText) {
      setText("");
      setState("idle");
      setTextError("");
      return;
    }

    let cancelled = false;
    setState("loading");
    setTextError("");
    api.fetchArtifactText(runId, artifact.id)
      .then((value) => {
        if (!cancelled) {
          setText(formatArtifactText(artifact, value));
          setState("ready");
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setTextError(errorMessage(err));
          setState("error");
        }
      });

    return () => {
      cancelled = true;
    };
  }, [artifact, isText, runId]);

  if (previewError) {
    return <LoadBanner state="error" error={previewError} />;
  }
  if (artifact.artifact_type === "screenshot") {
    if (!url) {
      return <LoadBanner state="loading" error="" />;
    }
    return (
      <div className="preview-frame">
        <img alt={artifact.path} src={url} />
      </div>
    );
  }
  if (artifact.artifact_type === "video") {
    if (!url) {
      return <LoadBanner state="loading" error="" />;
    }
    return (
      <div className="preview-frame">
        <video controls src={url} />
      </div>
    );
  }
  if (isText) {
    return (
      <div className="preview-frame text-preview-shell">
        <LoadBanner state={state} error={textError} />
        {state === "ready" && <pre className="text-preview">{text}</pre>}
      </div>
    );
  }
  if (!url) {
    return <LoadBanner state="loading" error="" />;
  }
  return (
    <div className="preview-frame">
      <iframe title={artifact.path} src={url} />
    </div>
  );
}

function AuditList({ rows }: { rows: AuditEventRead[] }) {
  if (!rows.length) return <EmptyState icon={<Archive size={20} />} text="No audit events" />;
  return (
    <div className="event-list">
      {rows.map((event) => (
        <div className="event-row" key={event.event_id}>
          <div>
            <div className="event-title">{event.action}</div>
            <div className="event-subtitle">{event.resource_type} · {event.resource_id}</div>
          </div>
          <Badge value={event.outcome} />
        </div>
      ))}
    </div>
  );
}

function EnvModal({
  open,
  editingEnvId,
  form,
  setForm,
  onClose,
  onSubmit
}: {
  open: boolean;
  editingEnvId: string | null;
  form: ReturnType<typeof defaultEnvForm>;
  setForm: (form: ReturnType<typeof defaultEnvForm>) => void;
  onClose: () => void;
  onSubmit: (event: FormEvent) => void;
}) {
  return (
    <Modal open={open} title={editingEnvId ? "编辑环境配置" : "新建环境配置"} onClose={onClose}>
      <form className="modal-form form-grid" onSubmit={onSubmit}>
        {editingEnvId ? (
          <KeyValue label="Env ID" value={<span className="mono">{editingEnvId}</span>} />
        ) : null}
        <Input label="Name" value={form.name} onChange={(value) => setForm({ ...form, name: value })} required />
        <Input label="Base URL" value={form.base_url} onChange={(value) => setForm({ ...form, base_url: value })} required />
        <Select label="App Type" value={form.app_type} onChange={(value) => setForm({ ...form, app_type: value })} options={appTypes} />
        <Select label="Executor" value={form.executor} onChange={(value) => setForm({ ...form, executor: value })} options={executors} />
        <Select label="Browser" value={form.browser_type} onChange={(value) => setForm({ ...form, browser_type: value })} options={["chromium", "firefox", "webkit"]} />
        <Input label="Resolution" value={form.resolution} onChange={(value) => setForm({ ...form, resolution: value })} />
        <Input label="Device" value={form.device} onChange={(value) => setForm({ ...form, device: value })} />
        <CheckGrid>
          <Toggle label="Headless" checked={form.headless} onChange={(value) => setForm({ ...form, headless: value })} />
          <Toggle label="Screenshots" checked={form.screenshots} onChange={(value) => setForm({ ...form, screenshots: value })} />
          <Toggle label="Video" checked={form.video} onChange={(value) => setForm({ ...form, video: value })} />
          <Toggle label="Network" checked={form.network} onChange={(value) => setForm({ ...form, network: value })} />
          <Toggle label="Trace" checked={form.playwright_trace} onChange={(value) => setForm({ ...form, playwright_trace: value })} />
          <Toggle label="Write" checked={form.allow_write} onChange={(value) => setForm({ ...form, allow_write: value })} />
          <Toggle label="Delete" checked={form.allow_delete} onChange={(value) => setForm({ ...form, allow_delete: value })} />
          <Toggle label="Payment" checked={form.allow_payment} onChange={(value) => setForm({ ...form, allow_payment: value })} />
          <Toggle label="Production" checked={form.allow_production} onChange={(value) => setForm({ ...form, allow_production: value })} />
        </CheckGrid>
        <Input label="Sandbox Tenant" value={form.sandbox_tenant_id} onChange={(value) => setForm({ ...form, sandbox_tenant_id: value })} />
        <FormActions wide>
          <IconButton icon={<X size={16} />} label="取消" onClick={onClose} />
          <IconButton icon={<Save size={16} />} label="保存" type="submit" primary />
        </FormActions>
      </form>
    </Modal>
  );
}

function BundleModal({
  open,
  editingBundleId,
  form,
  setForm,
  onClose,
  onSubmit
}: {
  open: boolean;
  editingBundleId: string | null;
  form: ReturnType<typeof defaultBundleForm>;
  setForm: (form: ReturnType<typeof defaultBundleForm>) => void;
  onClose: () => void;
  onSubmit: (event: FormEvent) => void;
}) {
  return (
    <Modal open={open} title={editingBundleId ? "编辑数据包" : "新建数据包"} onClose={onClose}>
      <form className="modal-form form-grid" onSubmit={onSubmit}>
        {editingBundleId ? (
          <KeyValue label="Bundle ID" value={<span className="mono">{editingBundleId}</span>} />
        ) : null}
        <Select label="Scope" value={form.scope} onChange={(value) => setForm({ ...form, scope: value })} options={["case", "suite", "run", "environment"]} />
        <Select
          label="Type"
          value={form.data_type}
          onChange={(value) => setForm({ ...form, data_type: value })}
          options={["account_pool", "fixture", "generated", "api_seed", "sql_seed", "file", "mock"]}
        />
        <Input label="Status" value={form.status} onChange={(value) => setForm({ ...form, status: value })} />
        <Input label="Files" value={form.files} onChange={(value) => setForm({ ...form, files: value })} />
        <Select
          label="Setup"
          value={form.setup_strategy}
          onChange={(value) => setForm({ ...form, setup_strategy: value })}
          options={["reuse", "generate", "api_seed", "sql_seed", "ui_seed", "mock", "none"]}
        />
        <Select
          label="Teardown"
          value={form.teardown_strategy}
          onChange={(value) => setForm({ ...form, teardown_strategy: value })}
          options={["delete", "rollback", "soft_delete", "expire", "none"]}
        />
        <Select label="Namespace" value={form.namespace} onChange={(value) => setForm({ ...form, namespace: value })} options={["run_id", "case_id", "suite_id", "none"]} />
        <Toggle label="Unique suffix" checked={form.unique_suffix} onChange={(value) => setForm({ ...form, unique_suffix: value })} />
        <label className="field wide-field">
          <span>值</span>
          <textarea className="json-editor small" value={form.values} onChange={(event) => setForm({ ...form, values: event.currentTarget.value })} />
        </label>
        <FormActions wide>
          <IconButton icon={<X size={16} />} label="取消" onClick={onClose} />
          <IconButton icon={<Save size={16} />} label="保存" type="submit" primary />
        </FormActions>
      </form>
    </Modal>
  );
}

function Page({ children }: { children: ReactNode }) {
  return <div className="page">{children}</div>;
}

function PageHeader({ title, subtitle, actions }: { title: string; subtitle: string; actions?: ReactNode }) {
  return (
    <header className="page-header">
      <div>
        <h1>{displayText(title)}</h1>
        <p>{displayText(subtitle)}</p>
      </div>
      <div className="header-actions">{actions}</div>
    </header>
  );
}

function Panel({ title, icon, children }: { title: string; icon: ReactNode; children: ReactNode }) {
  return (
    <section className="panel">
      <div className="panel-title">
        {icon}
        <span>{displayText(title)}</span>
      </div>
      {children}
    </section>
  );
}

function DetailPanel({ title, icon, children }: { title: string; icon: ReactNode; children: ReactNode }) {
  return (
    <aside className="detail-panel">
      <div className="panel-title">
        {icon}
        <span>{displayText(title)}</span>
      </div>
      <div className="detail-body">{children}</div>
    </aside>
  );
}

function Metric({ icon, label, value, tone }: { icon: ReactNode; label: string; value: number; tone?: "success" | "danger" }) {
  return (
    <div className={`metric ${tone ?? ""}`}>
      <div className="metric-icon">{icon}</div>
      <div>
        <div className="metric-value">{value}</div>
        <div className="metric-label">{label}</div>
      </div>
    </div>
  );
}

function Toolbar({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={`toolbar ${className ?? ""}`}>{children}</div>;
}

function IconButton({
  icon,
  label,
  primary,
  type,
  onClick,
  disabled
}: {
  icon: ReactNode;
  label: string;
  primary?: boolean;
  type?: "button" | "submit";
  onClick?: () => void;
  disabled?: boolean;
}) {
  return (
    <button className={`button ${primary ? "primary" : ""}`} type={type ?? "button"} onClick={onClick} disabled={disabled}>
      {icon}
      <span>{displayText(label)}</span>
    </button>
  );
}

function Input({
  label,
  value,
  onChange,
  placeholder,
  icon,
  required,
  type = "text",
  disabled = false
}: {
  label?: string;
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  icon?: ReactNode;
  required?: boolean;
  type?: string;
  disabled?: boolean;
}) {
  const input = (
    <div className="input-shell">
      {icon}
      <input disabled={disabled} type={type} required={required} value={value} placeholder={placeholder ? displayText(placeholder) : undefined} onChange={(event) => onChange(event.currentTarget.value)} />
    </div>
  );
  if (!label) return input;
  return (
    <label className="field">
      <span>{displayText(label)}</span>
      {input}
    </label>
  );
}

function Select({
  label,
  value,
  onChange,
  options,
  placeholder
}: {
  label?: string;
  value: string;
  onChange: (value: string) => void;
  options: readonly string[];
  placeholder?: string;
}) {
  const select = (
    <select value={value} onChange={(event) => onChange(event.currentTarget.value)}>
      <option value="">{placeholder ? displayText(placeholder) : "请选择"}</option>
      {options.map((option) => (
        <option key={option} value={option}>{displayText(option)}</option>
      ))}
    </select>
  );
  if (!label) return select;
  return (
    <label className="field">
      <span>{displayText(label)}</span>
      {select}
    </label>
  );
}

function Toggle({ label, checked, onChange }: { label: string; checked: boolean; onChange: (value: boolean) => void }) {
  return (
    <label className="toggle">
      <input type="checkbox" checked={checked} onChange={(event) => onChange(event.currentTarget.checked)} />
      <span>{displayText(label)}</span>
    </label>
  );
}

function CheckGrid({ children }: { children: ReactNode }) {
  return <div className="check-grid wide-field">{children}</div>;
}

function FormActions({ children, wide }: { children: ReactNode; wide?: boolean }) {
  return <div className={`form-actions ${wide ? "wide-field" : ""}`}>{children}</div>;
}

function Modal({
  open,
  title,
  children,
  onClose,
  wide
}: {
  open: boolean;
  title: string;
  children: ReactNode;
  onClose: () => void;
  wide?: boolean;
}) {
  if (!open) return null;
  return (
    <div className="modal-backdrop" role="presentation">
      <div className={`modal ${wide ? "wide-modal" : ""}`} role="dialog" aria-modal="true">
        <div className="modal-header">
          <h2>{displayText(title)}</h2>
          <button className="icon-only" title="关闭" onClick={onClose}><X size={17} /></button>
        </div>
        {children}
      </div>
    </div>
  );
}

function RequirementSourceEditModal({
  source,
  form,
  onChange,
  onClose,
  onSubmit,
  busy
}: {
  source: RequirementSourceRead | null;
  form: RequirementSourceEditForm;
  onChange: (form: RequirementSourceEditForm) => void;
  onClose: () => void;
  onSubmit: (event: FormEvent) => void;
  busy: boolean;
}) {
  return (
    <Modal open={Boolean(source)} title="修改需求来源" onClose={onClose} wide>
      {source && (
        <form className="modal-form form-grid requirement-source-edit-form" onSubmit={onSubmit}>
          <Input label="Source ID" value={source.source_id} onChange={() => undefined} disabled />
          <Select
            label="来源类型"
            value={form.source_type}
            onChange={(value) => onChange({ ...form, source_type: value })}
            options={requirementSourceTypes}
          />
          <Input label="标题" value={form.title} onChange={(value) => onChange({ ...form, title: value })} />
          <label className="field wide-field">
            <span>需求正文</span>
            <textarea
              className="json-editor small"
              value={form.content_text}
              onChange={(event) => onChange({ ...form, content_text: event.currentTarget.value })}
              placeholder="填写或修正需求正文"
            />
          </label>
          <label className="field wide-field">
            <span>文件引用（每行一个）</span>
            <textarea
              className="json-editor small"
              value={form.file_refs_text}
              onChange={(event) => onChange({ ...form, file_refs_text: event.currentTarget.value })}
              placeholder="prd/login.md"
            />
          </label>
          <label className="field wide-field">
            <span>Metadata JSON</span>
            <textarea
              className="json-editor small"
              value={form.metadata_json}
              onChange={(event) => onChange({ ...form, metadata_json: event.currentTarget.value })}
            />
          </label>
          <FormActions wide>
            <IconButton icon={<X size={16} />} label="取消" onClick={onClose} />
            <IconButton
              icon={busy ? <Loader2 className="spin" size={16} /> : <Save size={16} />}
              label="保存修改"
              type="submit"
              disabled={busy}
              primary
            />
          </FormActions>
        </form>
      )}
    </Modal>
  );
}

function LoadBanner({ state, error }: { state: LoadState; error: string }) {
  if (state === "loading") {
    return (
      <div className="load-banner">
        <Loader2 className="spin" size={16} />
        <span>加载中</span>
      </div>
    );
  }
  if (state === "error") {
    return (
      <div className="load-banner error">
        <AlertTriangle size={16} />
        <span>{error}</span>
      </div>
    );
  }
  return null;
}

function NoticeBanner({ text }: { text: string }) {
  return (
    <div className="load-banner success">
      <CheckCircle2 size={16} />
      <span>{text}</span>
    </div>
  );
}

function Badge({ value }: { value: string }) {
  return <span className={`badge ${value}`}>{displayText(value)}</span>;
}

function StatusBadge({ status }: { status: string }) {
  return <span className={`status-badge ${status}`}>{displayText(status)}</span>;
}

function WorkerCommandProgress({ command }: { command: WorkerCommandRead }) {
  const progress = workerCommandProgress(command);
  return (
    <div className="progress-cell" title={progress.label}>
      <div className="progress-track">
        <div className="progress-fill" style={{ width: `${progress.percent}%` }} />
      </div>
      <span>{progress.label}</span>
    </div>
  );
}

function EmptyState({ icon, text }: { icon: ReactNode; text: string }) {
  return (
    <div className="empty-state">
      {icon}
      <span>{displayText(text)}</span>
    </div>
  );
}

function KeyValue({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="key-value">
      <span>{displayText(label)}</span>
      <strong>{value}</strong>
    </div>
  );
}

function JsonView({ data, compact }: { data: unknown; compact?: boolean }) {
  return <pre className={`code-block ${compact ? "compact" : ""}`}>{JSON.stringify(data, null, 2)}</pre>;
}

function joinSummaryParts(parts: Array<string | number | null | undefined>) {
  return parts
    .filter((part) => part !== null && part !== undefined && part !== "")
    .map((part) => String(part))
    .join(" · ");
}

function paginateRows<T>(rows: T[], pageSize = PAGE_SIZE) {
  const hasNext = rows.length > pageSize;
  return {
    rows: hasNext ? rows.slice(0, pageSize) : rows,
    hasNext
  };
}

function PaginationBar({
  page,
  hasNext,
  onPrev,
  onNext
}: {
  page: number;
  hasNext: boolean;
  onPrev: () => void;
  onNext: () => void;
}) {
  return (
    <div className="pagination-bar">
      <span className="pagination-meta">第 {page} 页</span>
      <div className="pagination-actions">
        <IconButton icon={<ChevronLeft size={16} />} label="上一页" onClick={onPrev} disabled={page <= 1} />
        <IconButton icon={<ChevronRight size={16} />} label="下一页" onClick={onNext} disabled={!hasNext} />
      </div>
    </div>
  );
}

function splitCsv(value: string) {
  return value.split(",").map((item) => item.trim()).filter(Boolean);
}

function normalizePositiveInt(value: string, fallback: number) {
  const parsed = Number.parseInt(value, 10);
  if (!Number.isFinite(parsed) || parsed <= 0) return fallback;
  return parsed;
}

function selectedDeriveChannels(form: ReturnType<typeof defaultExecutableSpecDeriveForm>) {
  return deriveChannels.filter((channel) => form.channels[channel]);
}

function readFileAsBase64(file: File) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = reader.result;
      if (typeof result !== "string") {
        reject(new Error(`Unable to read file ${file.name}`));
        return;
      }
      const base64 = result.includes(",") ? result.split(",", 2)[1] : result;
      resolve(base64);
    };
    reader.onerror = () => reject(reader.error ?? new Error(`Unable to read file ${file.name}`));
    reader.readAsDataURL(file);
  });
}

function canEmbedArtifact(artifact: ExecutionRunArtifactRead) {
  return ["html_report", "screenshot", "video"].includes(artifact.artifact_type) || isTextArtifact(artifact);
}

function isTextArtifact(artifact: ExecutionRunArtifactRead) {
  return [
    "junit_xml",
    "agent_log",
    "network_log",
    "api_response",
    "trace",
    "evidence_manifest",
    "appium_request",
    "appium_result",
    "planner_log",
    "run_manifest",
    "run_result",
  ].includes(artifact.artifact_type);
}

function formatArtifactText(artifact: ExecutionRunArtifactRead, value: string) {
  const trimmed = value.trim();
  const looksJson = trimmed.startsWith("{") || trimmed.startsWith("[") || artifact.path.endsWith(".json");
  if (looksJson) {
    try {
      return JSON.stringify(JSON.parse(value), null, 2);
    } catch {
      return value;
    }
  }
  return value;
}

function recordStringValue(record: Record<string, unknown>, key: string) {
  const value = record[key];
  return typeof value === "string" ? value : null;
}

function stringValue(value: unknown) {
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  return "";
}

function stringList(value: unknown) {
  return Array.isArray(value) ? value.map((item) => String(item)).filter(Boolean) : [];
}

function dictList(value: unknown): JsonRecord[] {
  return Array.isArray(value) ? value.map(asJsonRecord).filter((item) => Object.keys(item).length > 0) : [];
}

function matchedCiIntegrationIdForBatch(
  batch: ExecutionBatchRead | null,
  integrations: CiCdIntegrationRead[],
) {
  if (!integrations.length) {
    return "";
  }
  if (!batch) {
    return "";
  }

  const summary = asJsonRecord(batch.summary);
  const directIntegrationId = stringValue(summary.ci_integration_id || summary.integration_id);
  if (directIntegrationId && integrations.some((item) => item.integration_id === directIntegrationId)) {
    return directIntegrationId;
  }

  const repositoryId = stringValue(summary.ci_repository_id || summary.repository_id);
  const suiteId = batch.suite_id || stringValue(summary.integration_suite_id || summary.suite_id);
  const statusContext = stringValue(summary.ci_status_context || summary.status_context);
  if (repositoryId || suiteId || statusContext) {
    const matched = integrations.find((integration) => (
      (!repositoryId || integration.repository_id === repositoryId) &&
      (!suiteId || integration.suite_id === suiteId) &&
      (!statusContext || integration.status_context === statusContext)
    ));
    if (matched) {
      return matched.integration_id;
    }
  }

  return "";
}

function hasObjectEntries(value: unknown) {
  const record = objectValue(value);
  return record !== null && Object.keys(record).length > 0;
}

function parseJsonObjectText(value: string) {
  try {
    const parsed = JSON.parse(value || "{}");
    return objectValue(parsed) ?? {};
  } catch {
    return {};
  }
}

function jsonBooleanField(record: JsonRecord | null | undefined, fieldName: string, fallback: boolean) {
  const value = record?.[fieldName];
  return typeof value === "boolean" ? value : fallback;
}

function jsonNumberField(record: JsonRecord | null | undefined, fieldName: string, fallback: number) {
  const value = record?.[fieldName];
  if (typeof value === "number" && Number.isFinite(value)) {
    return value;
  }
  if (typeof value === "string") {
    const parsed = Number(value);
    if (Number.isFinite(parsed)) {
      return parsed;
    }
  }
  return fallback;
}

function coerceNumber(value: string, fallback: number) {
  if (value.trim() === "") {
    return fallback;
  }
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function updateJsonObjectField(value: string, fieldName: string, nextValue: unknown) {
  const record = parseJsonObjectText(value);
  return JSON.stringify({
    ...record,
    [fieldName]: nextValue
  }, null, 2);
}

type CiIntegrationGateSettings = {
  blockOnFailure: boolean;
  maxFailureCount: number;
  allowSkippedSpecs: boolean;
  requireApprovalForHighRisk: boolean;
};

type CiIntegrationReportingSettings = {
  statusCheck: boolean;
  junitArtifact: boolean;
  htmlReport: boolean;
  evidenceManifest: boolean;
};

function readCiIntegrationGates(record: JsonRecord | null | undefined): CiIntegrationGateSettings {
  return {
    blockOnFailure: jsonBooleanField(record, "block_on_failure", true),
    maxFailureCount: jsonNumberField(record, "max_failure_count", 0),
    allowSkippedSpecs: jsonBooleanField(record, "allow_skipped_specs", false),
    requireApprovalForHighRisk: jsonBooleanField(record, "require_approval_for_high_risk", false)
  };
}

function readCiIntegrationReporting(record: JsonRecord | null | undefined): CiIntegrationReportingSettings {
  return {
    statusCheck: jsonBooleanField(record, "status_check", false),
    junitArtifact: jsonBooleanField(record, "junit_artifact", false),
    htmlReport: jsonBooleanField(record, "html_report", false),
    evidenceManifest: jsonBooleanField(record, "evidence_manifest", false)
  };
}

function repairSuggestionRiskFlags(suggestion: RepairSuggestionRead) {
  const flags = new Set<string>(["write_data"]);
  if (suggestion.risk === "high" || suggestion.risk === "critical") {
    flags.add("permission_change");
  }
  if (!suggestion.dry_run_allowed) {
    flags.add("requires_manual_review");
  }
  return Array.from(flags);
}

function resourceLink(resourceType: string, resourceId: string) {
  if (resourceType === "execution_run") {
    return <Link to={`/runs?run_id=${encodeURIComponent(resourceId)}`}>{resourceId}</Link>;
  }
  if (resourceType === "execution_batch") {
    return <Link to={`/execution-batches?batch_id=${encodeURIComponent(resourceId)}`}>{resourceId}</Link>;
  }
  if (resourceType === "worker_command") {
    return <Link to={`/jobs?command_id=${encodeURIComponent(resourceId)}`}>{resourceId}</Link>;
  }
  if (resourceType === "audit_event") {
    return <Link to="/audit-events">{resourceId}</Link>;
  }
  const resourcePages: Record<string, string> = {
    assertion_review: "/runs",
    ci_cd_integration: "/ci",
    ci_gate_evaluation: "/ci-gates",
    code_repair_change: "/repair",
    code_repository: "/code-repositories",
    data_bundle: "/data",
    dry_run: "/repair",
    env_profile: "/envs",
    executable_spec: "/executable-specs",
    failure_classification: "/runs",
    functional_test_case: "/functional-cases",
    repair_application: "/repair",
    repair_suggestion: "/repair",
    requirement_source: "/requirements",
    system_alert: "/observability",
    test_case: "/cases",
    test_suite: "/test-suites"
  };
  const target = resourcePages[resourceType];
  if (target) {
    return <Link to={target}>{resourceId}</Link>;
  }
  return resourceId;
}

function findBatchForJob(job: JobQueueRead, batches: ExecutionBatchRead[]) {
  if (job.run_id) {
    const byRun = batches.find((batch) => batch.run_ids.includes(job.run_id ?? ""));
    if (byRun) return byRun;
  }
  if (job.trace_id) {
    return batches.find((batch) => batch.trace_id === job.trace_id) ?? null;
  }
  return null;
}

function isActiveRunStatus(status: string) {
  return status === "queued" || status === "running" || status === "cancel_requested";
}

function isRetryableRunStatus(status: string) {
  return status === "failed" || status === "error" || status === "cancelled" || status === "blocked";
}

function isActiveJobStatus(status: string) {
  return status === "queued" || status === "running" || status === "cancel_requested" || status === "locked";
}

function isActiveCommandStatus(status: string) {
  return status === "queued" || status === "running" || status === "cancel_requested";
}

function isActiveBatchStatus(status: string) {
  return status === "queued" || status === "running" || status === "cancel_requested";
}

function isRetriableCommandStatus(status: string) {
  return ["completed", "failed", "error", "cancelled"].includes(status);
}

function workerCommandProgress(command: WorkerCommandRead) {
  const result = asJsonRecord(command.result);
  const processed = jsonNumberField(result, "processed_jobs", jsonNumberField(result, "created_count", 0));
  const total = command.max_jobs > 0 ? command.max_jobs : Math.max(processed, 1);
  const terminal = !isActiveCommandStatus(command.status) && command.status !== "queued";
  const rawPercent = total > 0 ? Math.round((processed / total) * 100) : 0;
  const percent = command.status === "completed" && processed === 0 ? 100 : Math.max(0, Math.min(100, terminal && processed >= total ? 100 : rawPercent));
  return {
    processed,
    total,
    percent,
    label: `${Math.min(processed, total)}/${total}`
  };
}

function dedupeAuditEvents(rows: AuditEventRead[]) {
  const byId = new Map<string, AuditEventRead>();
  for (const row of rows) {
    byId.set(row.event_id, row);
  }
  return Array.from(byId.values()).sort((left, right) => (
    new Date(right.created_at).getTime() - new Date(left.created_at).getTime()
  ));
}

function formatDate(value?: string | null) {
  if (!value) return "-";
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit"
  }).format(new Date(value));
}

function formatFullDateTime(value?: string | null) {
  if (!value) return "-";
  return new Intl.DateTimeFormat("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit"
  }).format(new Date(value));
}

function formatTraceTimestamp(value?: string | null) {
  if (!value) return "-";
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit"
  }).format(new Date(value));
}

function defaultRequirementSourceJson() {
  return JSON.stringify(
    {
      source_type: "prd",
      title: "登录能力 PRD",
      content_text: "用户可以使用正确账号密码登录系统。",
      file_refs: ["prd/login.md"],
      metadata: { owner: "product" }
    },
    null,
    2
  );
}

function defaultRequirementSourceUploadForm() {
  return {
    source_type: "prd",
    title: "",
    metadata_json: "{}",
    generate_after_upload: true,
    max_cases: "20"
  };
}

function defaultRequirementSourceEditForm(): RequirementSourceEditForm {
  return {
    source_type: "prd",
    title: "",
    content_text: "",
    file_refs_text: "",
    metadata_json: "{}"
  };
}

function requirementSourceEditForm(source: RequirementSourceRead): RequirementSourceEditForm {
  return {
    source_type: source.source_type,
    title: source.title,
    content_text: source.content_text ?? "",
    file_refs_text: source.file_refs.join("\n"),
    metadata_json: JSON.stringify(source.metadata ?? {}, null, 2)
  };
}

function splitRequirementSourceFileRefs(value: string) {
  return value
    .split(/[\n,]+/)
    .map((item) => item.trim())
    .filter(Boolean);
}

function requirementSourceUpdatePayload(form: RequirementSourceEditForm): RequirementSourceUpdate {
  const sourceType = form.source_type.trim();
  const title = form.title.trim();
  if (!sourceType) {
    throw new Error("来源类型不能为空");
  }
  if (!title) {
    throw new Error("标题不能为空");
  }
  return {
    source_type: sourceType,
    title,
    content_text: form.content_text.trim() || null,
    file_refs: splitRequirementSourceFileRefs(form.file_refs_text),
    metadata: parseJsonObjectField(form.metadata_json, "Metadata")
  };
}

function defaultFunctionalCaseJson() {
  return JSON.stringify(
    {
      version: 1,
      source_id: "SRC-PRD-LOGIN-001",
      requirement_id: "REQ-LOGIN-001",
      test_point_id: "TP-LOGIN-SUCCESS",
      title: "普通用户使用正确账号密码登录成功",
      scenario: "验证登录主路径。",
      priority: "P1",
      risk_level: "low",
      review_status: "generated",
      preconditions: ["测试账号存在且未锁定"],
      business_steps: ["打开登录入口", "输入正确账号密码", "提交登录"],
      expected_results: ["登录成功", "进入首页"],
      assertions: [
        {
          assertion_id: "FA-LOGIN-001",
          assertion_type: "business_outcome",
          expected: { state: "logged_in" },
          required_evidence: ["junit_xml", "screenshot"]
        }
      ],
      data_requirements: ["normal_user_account"],
      environment_requirements: ["web_test_env"],
      tags: ["login", "smoke"]
    },
    null,
    2
  );
}

function defaultExecutableSpecDeriveForm() {
  return {
    env_id: "",
    data_bundle_ids: "",
    channels: {
      ui: true,
      api: true,
      mobile_web: false,
      mobile_native: false,
      unit: false,
      integration: false,
      performance: false,
      security: false,
      sql: false
    } as Record<string, boolean>
  };
}

function defaultExecutableSpecJson() {
  return JSON.stringify(
    {
      functional_case_id: "FC-LOGIN-001",
      functional_case_version: 1,
      channel: "ui",
      executor: "playwright_agent",
      format: "playwright_agent_flow",
      status: "generated",
      env_id: "web_test_env",
      data_bundle_ids: ["normal_user_account"],
      compiled_artifact: {
        playwright_agent: {
          url: "https://test.example.com/login",
          commands: [["open", "https://test.example.com/login"], ["snapshot"]]
        }
      }
    },
    null,
    2
  );
}

function defaultTestSuiteForm() {
  return {
    suite_id: "",
    name: "",
    description: "",
    status: "active",
    owner: "qa",
    spec_ids: "",
    default_env_id: "",
    default_data_bundle_ids: "",
    tags: "smoke",
    payload: "{\n  \"source\": \"manual_console\"\n}"
  };
}

function testSuitePayload(form: ReturnType<typeof defaultTestSuiteForm>, update: boolean) {
  const payload = {
    name: form.name,
    description: form.description || null,
    status: form.status,
    owner: form.owner || null,
    spec_ids: splitCsv(form.spec_ids),
    default_env_id: form.default_env_id || null,
    default_data_bundle_ids: splitCsv(form.default_data_bundle_ids),
    tags: splitCsv(form.tags),
    payload: parseJsonObjectField(form.payload, "payload")
  };
  if (update) {
    return payload;
  }
  return {
    ...payload,
    suite_id: null
  };
}

function defaultCodeRepositoryForm() {
  return {
    name: "",
    provider: "local",
    default_branch: "main",
    local_path: "",
    remote_url: "",
    auth_secret_ref: "",
    status: "active",
    metadata: "{\n  \"owner\": \"qa\"\n}"
  };
}

function codeRepositoryPayload(form: ReturnType<typeof defaultCodeRepositoryForm>, update: boolean) {
  const payload = {
    name: form.name,
    provider: form.provider,
    default_branch: form.default_branch,
    local_path: form.local_path || null,
    remote_url: form.remote_url || null,
    auth_secret_ref: form.auth_secret_ref || null,
    status: form.status,
    metadata: parseJsonObjectField(form.metadata, "metadata")
  };
  if (update) {
    return payload;
  }
  return {
    ...payload,
    repo_id: null
  };
}

function defaultLlmConfigForm(): LlmConfigForm {
  return {
    testcaseAgentPath: "~/.claude/agents/testcase-agent.md",
    testcaseSkillPath: "~/.claude/agents/function-case.md",
    testcaseBaseUrl: "https://api.deepseek.com",
    testcaseModel: "deepseek-v4-flash",
    testcaseApiKey: "",
    testcaseClearApiKey: false,
    testcaseTemperature: "0.1",
    testcaseTimeoutSeconds: "120",
    herculesBaseUrl: "",
    herculesModel: "",
    herculesApiType: "openai",
    herculesApiKey: "",
    herculesClearApiKey: false,
    herculesTemperature: ""
  };
}

function llmConfigToForm(config: LlmConfigRead): LlmConfigForm {
  return {
    testcaseAgentPath: config.testcase_generation.agent_path ?? "~/.claude/agents/testcase-agent.md",
    testcaseSkillPath: config.testcase_generation.skill_path ?? "~/.claude/agents/function-case.md",
    testcaseBaseUrl: config.testcase_llm.base_url ?? "https://api.deepseek.com",
    testcaseModel: config.testcase_llm.model ?? "deepseek-v4-flash",
    testcaseApiKey: "",
    testcaseClearApiKey: false,
    testcaseTemperature: optionalNumberText(config.testcase_llm.temperature, "0.1"),
    testcaseTimeoutSeconds: optionalNumberText(config.testcase_llm.timeout_seconds, "120"),
    herculesBaseUrl: config.hercules_llm.base_url ?? "",
    herculesModel: config.hercules_llm.model ?? "",
    herculesApiType: config.hercules_llm.api_type ?? "openai",
    herculesApiKey: "",
    herculesClearApiKey: false,
    herculesTemperature: optionalNumberText(config.hercules_llm.temperature, "")
  };
}

function llmConfigPayload(form: LlmConfigForm, section: LlmConfigSection): LlmConfigUpdate {
  const testcaseTemperature = optionalNumberValue(form.testcaseTemperature);
  const testcaseTimeoutSeconds = optionalIntegerValue(form.testcaseTimeoutSeconds);
  const herculesTemperature = optionalNumberValue(form.herculesTemperature);
  if (section === "paths") {
    return {
      testcase_agent_path: form.testcaseAgentPath.trim(),
      testcase_skill_path: form.testcaseSkillPath.trim()
    };
  }
  if (section === "testcase") {
    return {
      testcase_llm: {
        base_url: form.testcaseBaseUrl.trim(),
        model: form.testcaseModel.trim(),
        temperature: testcaseTemperature,
        timeout_seconds: testcaseTimeoutSeconds,
        api_key: form.testcaseApiKey.trim() || null,
        clear_api_key: form.testcaseClearApiKey
      }
    };
  }
  return {
    hercules_llm: {
      base_url: form.herculesBaseUrl.trim() || null,
      model: form.herculesModel.trim() || null,
      api_type: form.herculesApiType.trim() || null,
      temperature: herculesTemperature,
      api_key: form.herculesApiKey.trim() || null,
      clear_api_key: form.herculesClearApiKey
    }
  };
}

function llmConfigSectionTitle(section: LlmConfigSection) {
  if (section === "paths") return "测试用例生成 Agent / Skill";
  if (section === "testcase") return "测试用例生成 LLM";
  return "Hercules / 修复分析 LLM";
}

function legacyLlmConfigPayload(form: LlmConfigForm): LlmConfigUpdate {
  const testcaseTemperature = optionalNumberValue(form.testcaseTemperature);
  const testcaseTimeoutSeconds = optionalIntegerValue(form.testcaseTimeoutSeconds);
  const herculesTemperature = optionalNumberValue(form.herculesTemperature);
  return {
    testcase_agent_path: form.testcaseAgentPath.trim(),
    testcase_skill_path: form.testcaseSkillPath.trim(),
    testcase_llm: {
      base_url: form.testcaseBaseUrl.trim(),
      model: form.testcaseModel.trim(),
      temperature: testcaseTemperature,
      timeout_seconds: testcaseTimeoutSeconds,
      api_key: form.testcaseApiKey.trim() || null,
      clear_api_key: form.testcaseClearApiKey
    },
    hercules_llm: {
      base_url: form.herculesBaseUrl.trim() || null,
      model: form.herculesModel.trim() || null,
      api_type: form.herculesApiType.trim() || null,
      temperature: herculesTemperature,
      api_key: form.herculesApiKey.trim() || null,
      clear_api_key: form.herculesClearApiKey
    }
  };
}

function optionalNumberText(value: number | null | undefined, fallback: string) {
  return typeof value === "number" && Number.isFinite(value) ? String(value) : fallback;
}

function optionalNumberValue(value: string) {
  if (!value.trim()) return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function optionalIntegerValue(value: string) {
  const parsed = optionalNumberValue(value);
  return parsed === null ? null : Math.trunc(parsed);
}

function secretRefDisplay(secretRef: string | null | undefined) {
  if (!secretRef) return "-";
  return (
    <span className="inline-stack">
      <Badge value="configured" />
      <span className="muted">已隐藏</span>
    </span>
  );
}

function safeExternalLink(url: string) {
  if (!url) return "-";
  if (!isSafeExternalUrl(url)) {
    return (
      <span className="inline-stack">
        <Badge value="unsafe_url_hidden" />
        <span className="muted">不支持的链接协议</span>
      </span>
    );
  }
  return <a className="mono truncate" href={url} target="_blank" rel="noreferrer">{url}</a>;
}

function defaultCiIntegrationForm() {
  return {
    provider: "manual",
    trigger: "manual_dispatch",
    suite_id: "",
    repository_id: "",
    status_context: "ai-test-platform/gate",
    gates: "{\n  \"block_on_failure\": true,\n  \"max_failure_count\": 0,\n  \"allow_skipped_specs\": false,\n  \"require_approval_for_high_risk\": false\n}",
    reporting: "{\n  \"status_check\": false,\n  \"junit_artifact\": true,\n  \"html_report\": true,\n  \"evidence_manifest\": true\n}"
  };
}

function ciIntegrationPayload(form: ReturnType<typeof defaultCiIntegrationForm>, update: boolean) {
  const statusContext = form.status_context.trim() || "ai-test-platform/gate";
  const payload = {
    provider: form.provider,
    trigger: form.trigger,
    suite_id: form.suite_id.trim(),
    repository_id: form.repository_id.trim(),
    status_context: statusContext,
    gates: parseJsonObjectField(form.gates, "gates"),
    reporting: parseJsonObjectField(form.reporting, "reporting")
  };
  if (update) {
    return payload;
  }
  return {
    ...payload,
    integration_id: null
  };
}

function defaultCaseJson() {
  return JSON.stringify(
    {
      version: 1,
      requirement_id: "REQ-WEB-001",
      test_point_id: "TP-WEB-001",
      title: "Web smoke test",
      description: "Open the target page and verify visible content.",
      type: "ui",
      method: "blackbox",
      priority: "P1",
      automation_level: "e2e",
      automation_candidate: true,
      executor_hint: "hercules",
      preconditions: ["Target page is reachable"],
      steps: ["Open the target page", "Inspect visible heading"],
      expected_results: ["Expected heading is visible"],
      data_requirements: [],
      environment_requirements: [],
      assertions: [
        {
          assertion_id: "AS-WEB-001",
          assertion_type: "text_contains",
          target: "ui",
          expected: { text: "Expected heading" },
          required_evidence: ["screenshot", "junit_xml"]
        }
      ],
      risk_level: "low",
      risk_flags: ["read_only"],
      review_status: "reviewed",
      tags: ["smoke"]
    },
    null,
    2
  );
}

function defaultEnvForm() {
  return {
    env_id: "",
    name: "",
    base_url: "",
    app_type: "web",
    executor: "hercules",
    browser_type: "chromium",
    headless: true,
    resolution: "1280,720",
    device: "desktop",
    screenshots: true,
    video: true,
    network: true,
    playwright_trace: false,
    allow_write: false,
    allow_delete: false,
    allow_payment: false,
    allow_production: false,
    sandbox_tenant_id: "restricted_agent"
  };
}

function envPayload(form: ReturnType<typeof defaultEnvForm>) {
  return {
    env_id: form.env_id || null,
    name: form.name,
    base_url: form.base_url,
    app_type: form.app_type,
    executor: form.executor,
    browser: {
      type: form.browser_type,
      headless: form.headless,
      resolution: form.resolution,
      device: form.device
    },
    evidence: {
      screenshots: form.screenshots,
      video: form.video,
      network: form.network,
      playwright_trace: form.playwright_trace
    },
    secrets: {},
    health_checks: [],
    risk_policy: {
      allow_write: form.allow_write,
      allow_delete: form.allow_delete,
      allow_payment: form.allow_payment,
      allow_production: form.allow_production,
      requires_approval_for_security_scan: true,
      sandbox_tenant_id: form.sandbox_tenant_id
    }
  };
}

function defaultBundleForm() {
  return {
    data_bundle_id: "",
    scope: "case",
    data_type: "fixture",
    status: "ready",
    values: "{\n  \"target_url\": \"https://example.com\"\n}",
    files: "",
    setup_strategy: "reuse",
    teardown_strategy: "none",
    namespace: "run_id",
    unique_suffix: true
  };
}

function bundlePayload(form: ReturnType<typeof defaultBundleForm>) {
  const values = parseJsonObjectField(form.values, "values");
  return {
    data_bundle_id: form.data_bundle_id || null,
    scope: form.scope,
    data_type: form.data_type,
    values,
    files: splitCsv(form.files),
    setup: { strategy: form.setup_strategy },
    teardown: { strategy: form.teardown_strategy },
    isolation: {
      namespace: form.namespace,
      unique_suffix: form.unique_suffix
    },
    status: form.status
  };
}

function defaultRunForm() {
  return {
    run_id: "",
    trace_id: "",
    executable_spec_id: "",
    case_id: "",
    case_version: "1",
    env_id: "",
    data_bundle_ids: "",
    executor: ""
  };
}
