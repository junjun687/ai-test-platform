import type {
  ApprovalDecisionCreate,
  ApprovalDecisionRead,
  AccessControlRead,
  AccessPrincipalUpdate,
  ApprovalInboxRead,
  ApprovalInboxView,
  ApprovalRuleCreate,
  ApprovalRuleRead,
  ApprovalRequestCreate,
  ApprovalRequestRead,
  ApprovalTimelineEventRead,
  AssertionReviewRead,
  AuditEventRead,
  BddCompileResult,
  CiCdIntegrationRead,
  CiGateEvaluationRead,
  CodeRepositoryRead,
  CodeRepairChangeRead,
  CodeRepairMergeCommandRequest,
  CodeRepairOpenPullRequestCommandRequest,
  CodeRepairRegressionRequest,
  CodeRepairStatusSyncRequest,
  DataBundleRead,
  DryRunRead,
  EnvProfileRead,
  EnvironmentHealthRead,
  ExecutableSpecBddBatchCompileRequest,
  ExecutableSpecBddBatchCompileResult,
  ExecutableSpecDeriveRequest,
  ExecutableSpecDeriveResult,
  ExecutableSpecRead,
  ExecutionBatchDetailRead,
  ExecutionBatchRead,
  ExecutionBatchRetryRequest,
  ExecutionRunArtifactRead,
  ExecutionRunBatchCreateRequest,
  ExecutionRunBatchCreateResult,
  ExecutionRunRead,
  ExecutionRunTraceRead,
  ExecutionRunRetryRequest,
  FailureClassificationRead,
  FailureMemoryIndexRead,
  FunctionalCaseReviewCommentRead,
  FunctionalCaseReviewRequest,
  FunctionalCaseReviewThreadRead,
  FunctionalCaseGenerationRunRead,
  FunctionalCaseGenerationRequest,
  FunctionalTestCaseRead,
  GenerationTemplateRead,
  JobQueueRead,
  LlmConfigRead,
  LlmConfigUpdate,
  RepairApplicationDraftSpecRequest,
  RepairApplicationDraftSpecResult,
  RepairApplicationRead,
  RepairApplicationValidateDraftRequest,
  RepairApplicationValidateDraftResult,
  RepairSuggestionApplyRequest,
  RepairSuggestionArchiveRequest,
  RepairSuggestionRead,
  RequirementLineageRead,
  RequirementSourceRead,
  RequirementSourceUpdate,
  RequirementSourceUploadCreate,
  RiskEvaluationCreate,
  RiskEvaluationRead,
  RuntimeStatusRead,
  SystemAlertRead,
  SystemMetricsRead,
  TestCaseRead,
  TestSuiteDispatchRequest,
  TestSuitePreflightRead,
  TestSuiteRead,
  WorkerCommandActionResponse,
  WorkerCommandRead
} from "./types";
import type { WorkerCommandCreatePayload } from "./workerCommands";
import { safeDownloadFilename } from "./uiGuards";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "";
const API_BEARER_TOKEN = import.meta.env.VITE_API_BEARER_TOKEN ?? "";
const DEFAULT_ACTOR = "user:frontend_operator";

type QueryValue = string | number | boolean | null | undefined;
const MAX_ERROR_DETAIL_LENGTH = 360;

export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(status: number, detail: unknown) {
    super(typeof detail === "string" ? detail : `Request failed with status ${status}`);
    this.status = status;
    this.detail = detail;
  }
}

function queryString(params: Record<string, QueryValue> = {}) {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, String(value));
    }
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

function parseResponseDetail(body: string): unknown {
  if (!body) return body;
  try {
    const parsed = JSON.parse(body);
    return typeof parsed === "object" && parsed !== null && "detail" in parsed
      ? (parsed as { detail?: unknown }).detail ?? parsed
      : parsed;
  } catch {
    return summarizeNonJsonBody(body);
  }
}

function summarizeNonJsonBody(body: string) {
  const withoutEmbeddedContent = body
    .replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, " ")
    .replace(/<style\b[^>]*>[\s\S]*?<\/style>/gi, " ");
  const text = withoutEmbeddedContent
    .replace(/<[^>]+>/g, " ")
    .replace(/&nbsp;/g, " ")
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&amp;/g, "&")
    .replace(/\s+/g, " ")
    .trim();
  const summary = text || body.replace(/\s+/g, " ").trim();
  return summary.length > MAX_ERROR_DETAIL_LENGTH
    ? `${summary.slice(0, MAX_ERROR_DETAIL_LENGTH)}…`
    : summary;
}

function requestHeaders(initHeaders?: HeadersInit, includeJsonContentType = true) {
  const headers = new Headers(initHeaders);
  if (includeJsonContentType && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (!headers.has("X-Actor")) {
    headers.set("X-Actor", DEFAULT_ACTOR);
  }
  if (!headers.has("X-Actor-Roles")) {
    headers.set("X-Actor-Roles", "qa_lead,executor,admin,reviewer");
  }
  if (API_BEARER_TOKEN && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${API_BEARER_TOKEN}`);
  }
  return headers;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: requestHeaders(init.headers)
  });

  if (!response.ok) {
    const body = await response.text();
    throw new ApiError(response.status, parseResponseDetail(body));
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return response.json() as Promise<T>;
}

function jsonRequest<T>(path: string, method: string, body: unknown) {
  return request<T>(path, {
    method,
    body: JSON.stringify(body)
  });
}

function artifactFileUrl(runId: string, artifactId: number, disposition: "inline" | "attachment" = "inline") {
  return `${API_BASE_URL}/api/v1/execution-runs/${encodeURIComponent(runId)}/artifacts/${artifactId}/file${queryString({ disposition })}`;
}

function requirementEvidenceImageFileUrl(sourceId: string, imageId: string, disposition: "inline" | "attachment" = "inline") {
  return `${API_BASE_URL}/api/v1/requirement-sources/${encodeURIComponent(sourceId)}/evidence-images/${encodeURIComponent(imageId)}/file${queryString({ disposition })}`;
}

function harnessFileUrl(runId: string, fileKey: string, disposition: "inline" | "attachment" = "inline") {
  return `${API_BASE_URL}/api/v1/execution-runs/${encodeURIComponent(runId)}/harness-files/${encodeURIComponent(fileKey)}/file${queryString({ disposition })}`;
}

function executionBatchReportUrl(batchId: string, format: "html" | "json" = "html", disposition: "inline" | "attachment" = "attachment") {
  return `${API_BASE_URL}/api/v1/execution-batches/${encodeURIComponent(batchId)}/report${queryString({ format, disposition })}`;
}

function ciGateReportUrl(evaluationId: string, format: "html" | "json" = "html", disposition: "inline" | "attachment" = "inline") {
  return `${API_BASE_URL}/api/v1/ci/gate-evaluations/${encodeURIComponent(evaluationId)}/report${queryString({ format, disposition })}`;
}

function ciGateStatusPayloadUrl(evaluationId: string) {
  return `${API_BASE_URL}/api/v1/ci/gate-evaluations/${encodeURIComponent(evaluationId)}/status-payload`;
}

function functionalCaseGenerationExportUrl(sourceId: string, generationId: string, format: "xlsx" | "xmind") {
  return `${API_BASE_URL}/api/v1/requirement-sources/${encodeURIComponent(sourceId)}/generation-runs/${encodeURIComponent(generationId)}/export${queryString({ format, disposition: "attachment" })}`;
}

function functionalCasesExportUrl(sourceId: string) {
  return `${API_BASE_URL}/api/v1/functional-cases/export${queryString({ source_id: sourceId, disposition: "attachment" })}`;
}

async function textRequest(url: string): Promise<string> {
  const response = await fetch(url, {
    headers: requestHeaders(undefined, false)
  });

  if (!response.ok) {
    const body = await response.text();
    throw new ApiError(response.status, parseResponseDetail(body));
  }

  return response.text();
}

async function blobResponse(url: string): Promise<Response> {
  const response = await fetch(url, {
    headers: requestHeaders(undefined, false)
  });

  if (!response.ok) {
    const body = await response.text();
    throw new ApiError(response.status, parseResponseDetail(body));
  }

  return response;
}

async function fetchFileObjectUrl(url: string): Promise<string> {
  const response = await blobResponse(url);
  return URL.createObjectURL(await response.blob());
}

async function openFileUrl(url: string): Promise<void> {
  const popup = window.open("", "_blank", "noopener,noreferrer");
  if (!popup) {
    throw new Error("弹窗被浏览器拦截");
  }
  popup.document.write("<!doctype html><title>加载中</title><p>加载中...</p>");
  try {
    const objectUrl = await fetchFileObjectUrl(url);
    popup.location.href = objectUrl;
    window.setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000);
  } catch (err) {
    popup.close();
    throw err;
  }
}

async function downloadFileUrl(url: string, fallbackName = "download"): Promise<void> {
  const response = await blobResponse(url);
  const objectUrl = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = safeDownloadFilename(contentDispositionFilename(response.headers.get("Content-Disposition")) ?? fallbackName);
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000);
}

function contentDispositionFilename(value: string | null): string | null {
  if (!value) return null;
  const encoded = value.match(/filename\*=UTF-8''([^;]+)/i);
  if (encoded?.[1]) {
    return decodeURIComponent(encoded[1].replace(/"/g, ""));
  }
  const plain = value.match(/filename="?([^";]+)"?/i);
  return plain?.[1] ?? null;
}

export const api = {
  health: () => request<{ status: string }>("/healthz"),
  ready: () => request<{ status: string; database: string }>("/readyz"),
  runtime: () => request<RuntimeStatusRead>("/api/v1/runtimez"),
  getLlmConfig: () => request<LlmConfigRead>("/api/v1/llm-config"),
  updateLlmConfig: (payload: LlmConfigUpdate) => jsonRequest<LlmConfigRead>("/api/v1/llm-config", "PUT", payload),

  getAccessControl: () => request<AccessControlRead>("/api/v1/access-control"),
  updateAccessControl: (principals: AccessPrincipalUpdate[]) =>
    jsonRequest<AccessControlRead>("/api/v1/access-control", "PUT", { principals }),
  upsertAccessPrincipal: (payload: AccessPrincipalUpdate) =>
    jsonRequest<AccessControlRead>("/api/v1/access-control/principals", "POST", payload),
  deleteAccessPrincipal: (token: string) =>
    jsonRequest<AccessControlRead>("/api/v1/access-control/principals/delete", "POST", { token }),
  listGenerationTemplates: (params: Record<string, QueryValue> = {}) =>
    request<GenerationTemplateRead[]>(`/api/v1/generation-templates${queryString(params)}`),
  createGenerationTemplate: (payload: unknown) =>
    jsonRequest<GenerationTemplateRead>("/api/v1/generation-templates", "POST", payload),
  createGenerationTemplateVersion: (templateId: string, payload: unknown) =>
    jsonRequest<GenerationTemplateRead>(`/api/v1/generation-templates/${encodeURIComponent(templateId)}/versions`, "POST", payload),
  runEnvironmentHealthChecks: () => jsonRequest<EnvironmentHealthRead>("/api/v1/environment-health/checks", "POST", {}),

  listTestCases: (params: Record<string, QueryValue> = {}) =>
    request<TestCaseRead[]>(`/api/v1/test-cases${queryString(params)}`),
  createTestCase: (payload: unknown) => jsonRequest<TestCaseRead>("/api/v1/test-cases", "POST", payload),
  getTestCase: (caseId: string, version?: number) =>
    request<TestCaseRead>(`/api/v1/test-cases/${encodeURIComponent(caseId)}${queryString({ version })}`),
  compileTestCase: (caseId: string, payload: unknown) =>
    jsonRequest<BddCompileResult>(`/api/v1/test-cases/${encodeURIComponent(caseId)}/compile`, "POST", payload),

  listRequirementSources: (params: Record<string, QueryValue> = {}) =>
    request<RequirementSourceRead[]>(`/api/v1/requirement-sources${queryString(params)}`),
  createRequirementSource: (payload: unknown) =>
    jsonRequest<RequirementSourceRead>("/api/v1/requirement-sources", "POST", payload),
  updateRequirementSource: (sourceId: string, payload: RequirementSourceUpdate) =>
    jsonRequest<RequirementSourceRead>(`/api/v1/requirement-sources/${encodeURIComponent(sourceId)}`, "PUT", payload),
  deleteRequirementSource: (sourceId: string) =>
    request<RequirementSourceRead>(`/api/v1/requirement-sources/${encodeURIComponent(sourceId)}`, { method: "DELETE" }),
  uploadRequirementSource: (payload: RequirementSourceUploadCreate) =>
    jsonRequest<RequirementSourceRead>("/api/v1/requirement-sources/upload", "POST", payload),
  generateFunctionalCases: (sourceId: string, payload: FunctionalCaseGenerationRequest = {}) =>
    jsonRequest<WorkerCommandRead>(
      `/api/v1/requirement-sources/${encodeURIComponent(sourceId)}/generate-functional-cases`,
      "POST",
      payload
    ),
  listFunctionalCaseGenerationRuns: (sourceId: string, params: Record<string, QueryValue> = {}) =>
    request<FunctionalCaseGenerationRunRead[]>(
      `/api/v1/requirement-sources/${encodeURIComponent(sourceId)}/generation-runs${queryString(params)}`
    ),
  getRequirementLineage: (sourceId: string) =>
    request<RequirementLineageRead>(`/api/v1/requirement-sources/${encodeURIComponent(sourceId)}/lineage`),
  downloadFunctionalCaseGenerationExport: (sourceId: string, generationId: string, format: "xlsx" | "xmind") =>
    downloadFileUrl(functionalCaseGenerationExportUrl(sourceId, generationId, format), `${generationId}.${format === "xlsx" ? "xlsx" : "xmind"}`),

  listFunctionalCases: (params: Record<string, QueryValue> = {}) =>
    request<FunctionalTestCaseRead[]>(`/api/v1/functional-cases${queryString(params)}`),
  downloadFunctionalCasesExport: (sourceId: string) =>
    downloadFileUrl(functionalCasesExportUrl(sourceId), `${sourceId}-test-cases.xlsx`),
  createFunctionalCase: (payload: unknown) =>
    jsonRequest<FunctionalTestCaseRead>("/api/v1/functional-cases", "POST", payload),
  reviewFunctionalCase: (functionalCaseId: string, payload: FunctionalCaseReviewRequest) =>
    jsonRequest<FunctionalTestCaseRead>(
      `/api/v1/functional-cases/${encodeURIComponent(functionalCaseId)}/review`,
      "POST",
      payload
    ),
  listFunctionalCaseReviewComments: (functionalCaseId: string, version?: number) =>
    request<FunctionalCaseReviewThreadRead>(`/api/v1/functional-cases/${encodeURIComponent(functionalCaseId)}/review-comments${queryString({ version })}`),
  createFunctionalCaseReviewComment: (functionalCaseId: string, payload: unknown, version?: number) =>
    jsonRequest<FunctionalCaseReviewThreadRead>(
      `/api/v1/functional-cases/${encodeURIComponent(functionalCaseId)}/review-comments${queryString({ version })}`,
      "POST",
      payload
    ),
  deriveExecutableSpecs: (payload: ExecutableSpecDeriveRequest) =>
    jsonRequest<ExecutableSpecDeriveResult>("/api/v1/functional-cases/derive-executable-specs", "POST", payload),

  listExecutableSpecs: (params: Record<string, QueryValue> = {}) =>
    request<ExecutableSpecRead[]>(`/api/v1/executable-specs${queryString(params)}`),
  createExecutableSpec: (payload: unknown) =>
    jsonRequest<ExecutableSpecRead>("/api/v1/executable-specs", "POST", payload),
  deleteExecutableSpec: (specId: string) =>
    request<ExecutableSpecRead>(`/api/v1/executable-specs/${encodeURIComponent(specId)}`, { method: "DELETE" }),
  compileExecutableSpec: (specId: string, payload: unknown) =>
    jsonRequest<BddCompileResult>(`/api/v1/executable-specs/${encodeURIComponent(specId)}/compile`, "POST", payload),
  compileExecutableSpecsBatch: (payload: ExecutableSpecBddBatchCompileRequest) =>
    jsonRequest<ExecutableSpecBddBatchCompileResult>("/api/v1/executable-specs/compile-bdd", "POST", payload),

  listTestSuites: (params: Record<string, QueryValue> = {}) =>
    request<TestSuiteRead[]>(`/api/v1/test-suites${queryString(params)}`),
  createTestSuite: (payload: unknown) =>
    jsonRequest<TestSuiteRead>("/api/v1/test-suites", "POST", payload),
  updateTestSuite: (suiteId: string, payload: unknown) =>
    jsonRequest<TestSuiteRead>(`/api/v1/test-suites/${encodeURIComponent(suiteId)}`, "PUT", payload),
  deleteTestSuite: (suiteId: string) =>
    request<TestSuiteRead>(`/api/v1/test-suites/${encodeURIComponent(suiteId)}`, { method: "DELETE" }),
  preflightTestSuite: (suiteId: string, payload: TestSuiteDispatchRequest) =>
    jsonRequest<TestSuitePreflightRead>(`/api/v1/test-suites/${encodeURIComponent(suiteId)}/preflight`, "POST", payload),
  dispatchTestSuite: (suiteId: string, payload: TestSuiteDispatchRequest) =>
    jsonRequest<ExecutionRunBatchCreateResult>(`/api/v1/test-suites/${encodeURIComponent(suiteId)}/dispatch`, "POST", payload),

  listEnvProfiles: (params: Record<string, QueryValue> = {}) =>
    request<EnvProfileRead[]>(`/api/v1/env-profiles${queryString(params)}`),
  createEnvProfile: (payload: unknown) => jsonRequest<EnvProfileRead>("/api/v1/env-profiles", "POST", payload),
  updateEnvProfile: (envId: string, payload: unknown) =>
    jsonRequest<EnvProfileRead>(`/api/v1/env-profiles/${encodeURIComponent(envId)}`, "PUT", payload),
  deleteEnvProfile: (envId: string) =>
    request<EnvProfileRead>(`/api/v1/env-profiles/${encodeURIComponent(envId)}`, { method: "DELETE" }),

  listDataBundles: (params: Record<string, QueryValue> = {}) =>
    request<DataBundleRead[]>(`/api/v1/data-bundles${queryString(params)}`),
  createDataBundle: (payload: unknown) => jsonRequest<DataBundleRead>("/api/v1/data-bundles", "POST", payload),
  updateDataBundle: (bundleId: string, payload: unknown) =>
    jsonRequest<DataBundleRead>(`/api/v1/data-bundles/${encodeURIComponent(bundleId)}`, "PUT", payload),
  deleteDataBundle: (bundleId: string) =>
    request<DataBundleRead>(`/api/v1/data-bundles/${encodeURIComponent(bundleId)}`, { method: "DELETE" }),

  listCodeRepositories: (params: Record<string, QueryValue> = {}) =>
    request<CodeRepositoryRead[]>(`/api/v1/code-repositories${queryString(params)}`),
  createCodeRepository: (payload: unknown) =>
    jsonRequest<CodeRepositoryRead>("/api/v1/code-repositories", "POST", payload),
  updateCodeRepository: (repoId: string, payload: unknown) =>
    jsonRequest<CodeRepositoryRead>(`/api/v1/code-repositories/${encodeURIComponent(repoId)}`, "PATCH", payload),
  deleteCodeRepository: (repoId: string) =>
    request<CodeRepositoryRead>(`/api/v1/code-repositories/${encodeURIComponent(repoId)}`, { method: "DELETE" }),

  listExecutionRuns: (params: Record<string, QueryValue> = {}) =>
    request<ExecutionRunRead[]>(`/api/v1/execution-runs${queryString(params)}`),
  listExecutionBatches: (params: Record<string, QueryValue> = {}) =>
    request<ExecutionBatchRead[]>(`/api/v1/execution-batches${queryString(params)}`),
  listCiIntegrations: () =>
    request<CiCdIntegrationRead[]>("/api/v1/ci/integrations"),
  createCiIntegration: (payload: unknown) =>
    jsonRequest<CiCdIntegrationRead>("/api/v1/ci/integrations", "POST", payload),
  updateCiIntegration: (integrationId: string, payload: unknown) =>
    jsonRequest<CiCdIntegrationRead>(`/api/v1/ci/integrations/${encodeURIComponent(integrationId)}`, "PUT", payload),
  deleteCiIntegration: (integrationId: string) =>
    request<CiCdIntegrationRead>(`/api/v1/ci/integrations/${encodeURIComponent(integrationId)}`, { method: "DELETE" }),
  dispatchCiIntegration: (integrationId: string, payload: TestSuiteDispatchRequest) =>
    jsonRequest<ExecutionRunBatchCreateResult>(
      `/api/v1/ci/integrations/${encodeURIComponent(integrationId)}/dispatch`,
      "POST",
      payload
    ),
  getExecutionBatch: (batchId: string) =>
    request<ExecutionBatchDetailRead>(`/api/v1/execution-batches/${encodeURIComponent(batchId)}`),
  cancelExecutionBatch: (batchId: string) =>
    jsonRequest<ExecutionBatchDetailRead>(`/api/v1/execution-batches/${encodeURIComponent(batchId)}/cancel`, "POST", {}),
  retryExecutionBatch: (batchId: string, payload: ExecutionBatchRetryRequest = {}) =>
    jsonRequest<ExecutionRunBatchCreateResult>(`/api/v1/execution-batches/${encodeURIComponent(batchId)}/retry`, "POST", payload),
  evaluateCiGate: (integrationId: string, batchId: string) =>
    jsonRequest<CiGateEvaluationRead>(
      `/api/v1/ci/integrations/${encodeURIComponent(integrationId)}/execution-batches/${encodeURIComponent(batchId)}/gate`,
      "POST",
      {}
    ),
  listCiGateEvaluations: (integrationId: string, batchId: string, params: Record<string, QueryValue> = {}) =>
    request<CiGateEvaluationRead[]>(
      `/api/v1/ci/integrations/${encodeURIComponent(integrationId)}/execution-batches/${encodeURIComponent(batchId)}/gates${queryString(params)}`
    ),
  listAllCiGateEvaluations: (params: Record<string, QueryValue> = {}) =>
    request<CiGateEvaluationRead[]>(`/api/v1/ci/gate-evaluations${queryString(params)}`),
  getCiGateEvaluation: (evaluationId: string) =>
    request<CiGateEvaluationRead>(`/api/v1/ci/gate-evaluations/${encodeURIComponent(evaluationId)}`),
  createExecutionRun: (payload: unknown) =>
    jsonRequest<ExecutionRunRead>("/api/v1/execution-runs", "POST", payload),
  retryExecutionRun: (runId: string, payload: ExecutionRunRetryRequest = {}) =>
    jsonRequest<ExecutionRunRead>(`/api/v1/execution-runs/${encodeURIComponent(runId)}/retry`, "POST", payload),
  createExecutionRunsFromSpecs: (payload: ExecutionRunBatchCreateRequest) =>
    jsonRequest<ExecutionRunBatchCreateResult>("/api/v1/execution-runs/from-executable-specs", "POST", payload),
  listRiskEvaluations: (params: Record<string, QueryValue> = {}) =>
    request<RiskEvaluationRead[]>(`/api/v1/risk-evaluations${queryString(params)}`),
  createRiskEvaluation: (payload: RiskEvaluationCreate) =>
    jsonRequest<RiskEvaluationRead>("/api/v1/risk-evaluations", "POST", payload),
  listApprovalRequests: (params: Record<string, QueryValue> = {}) =>
    request<ApprovalRequestRead[]>(`/api/v1/approval-requests${queryString(params)}`),
  getApprovalInbox: (view: ApprovalInboxView, params: Record<string, QueryValue> = {}) =>
    request<ApprovalInboxRead>(`/api/v1/approval-inbox${queryString({ view, ...params })}`),
  listApprovalRules: () =>
    request<ApprovalRuleRead[]>("/api/v1/approval-rules"),
  createApprovalRule: (payload: ApprovalRuleCreate) =>
    jsonRequest<ApprovalRuleRead>("/api/v1/approval-rules", "POST", payload),
  updateApprovalRule: (ruleId: string, payload: ApprovalRuleCreate) =>
    jsonRequest<ApprovalRuleRead>(`/api/v1/approval-rules/${encodeURIComponent(ruleId)}`, "PUT", payload),
  createApprovalRequest: (payload: ApprovalRequestCreate) =>
    jsonRequest<ApprovalRequestRead>("/api/v1/approval-requests", "POST", payload),
  getApprovalRequest: (approvalId: string) =>
    request<ApprovalRequestRead>(`/api/v1/approval-requests/${encodeURIComponent(approvalId)}`),
  getApprovalTimeline: (approvalId: string) =>
    request<ApprovalTimelineEventRead[]>(`/api/v1/approval-requests/${encodeURIComponent(approvalId)}/timeline`),
  decideApproval: (approvalId: string, payload: ApprovalDecisionCreate) =>
    jsonRequest<ApprovalDecisionRead>(
      `/api/v1/approval-requests/${encodeURIComponent(approvalId)}/decisions`,
      "POST",
      payload
    ),
  getExecutionRun: (runId: string) =>
    request<ExecutionRunRead>(`/api/v1/execution-runs/${encodeURIComponent(runId)}`),
  getLatestAutoHealingCommand: (runId: string) =>
    request<WorkerCommandRead>(`/api/v1/execution-runs/${encodeURIComponent(runId)}/auto-healing/latest`),
  getExecutionRunTraceEvents: (runId: string) =>
    request<ExecutionRunTraceRead>(`/api/v1/execution-runs/${encodeURIComponent(runId)}/trace-events`),
  listExecutionArtifacts: (runId: string) =>
    request<ExecutionRunArtifactRead[]>(`/api/v1/execution-runs/${encodeURIComponent(runId)}/artifacts`),
  listAssertionReviews: (runId: string) =>
    request<AssertionReviewRead[]>(`/api/v1/execution-runs/${encodeURIComponent(runId)}/assertion-reviews`),
  listFailureClassifications: (runId: string) =>
    request<FailureClassificationRead[]>(`/api/v1/execution-runs/${encodeURIComponent(runId)}/failure-classifications`),
  listRepairSuggestions: (runId: string) =>
    request<RepairSuggestionRead[]>(`/api/v1/execution-runs/${encodeURIComponent(runId)}/repair-suggestions`),
  archiveRepairSuggestion: (runId: string, suggestionId: string, payload: RepairSuggestionArchiveRequest = {}) =>
    jsonRequest<RepairSuggestionRead>(
      `/api/v1/execution-runs/${encodeURIComponent(runId)}/repair-suggestions/${encodeURIComponent(suggestionId)}/archive`,
      "POST",
      payload
    ),
  applyRepairSuggestion: (runId: string, suggestionId: string, payload: RepairSuggestionApplyRequest) =>
    jsonRequest<WorkerCommandRead>(
      `/api/v1/execution-runs/${encodeURIComponent(runId)}/repair-suggestions/${encodeURIComponent(suggestionId)}/apply`,
      "POST",
      payload
    ),
  listRepairApplications: (runId: string, params: Record<string, QueryValue> = {}) =>
    request<RepairApplicationRead[]>(
      `/api/v1/execution-runs/${encodeURIComponent(runId)}/repair-applications${queryString(params)}`
    ),
  createRepairApplicationDraftSpec: (runId: string, applicationId: string, payload: RepairApplicationDraftSpecRequest = {}) =>
    jsonRequest<RepairApplicationDraftSpecResult>(
      `/api/v1/execution-runs/${encodeURIComponent(runId)}/repair-applications/${encodeURIComponent(applicationId)}/draft-executable-spec`,
      "POST",
      payload
    ),
  validateRepairApplicationDraft: (runId: string, applicationId: string, payload: RepairApplicationValidateDraftRequest = {}) =>
    jsonRequest<RepairApplicationValidateDraftResult>(
      `/api/v1/execution-runs/${encodeURIComponent(runId)}/repair-applications/${encodeURIComponent(applicationId)}/validate-draft`,
      "POST",
      payload
    ),
  listCodeRepairChanges: (runId: string, applicationId: string, params: Record<string, QueryValue> = {}) =>
    request<CodeRepairChangeRead[]>(
      `/api/v1/execution-runs/${encodeURIComponent(runId)}/repair-applications/${encodeURIComponent(applicationId)}/code-changes${queryString(params)}`
    ),
  getCodeRepairChange: (runId: string, applicationId: string, changeId: string) =>
    request<CodeRepairChangeRead>(
      `/api/v1/execution-runs/${encodeURIComponent(runId)}/repair-applications/${encodeURIComponent(applicationId)}/code-changes/${encodeURIComponent(changeId)}`
    ),
  requestCodeRepairPullRequestOpen: (
    runId: string,
    applicationId: string,
    changeId: string,
    payload: CodeRepairOpenPullRequestCommandRequest = {}
  ) =>
    jsonRequest<WorkerCommandRead>(
      `/api/v1/execution-runs/${encodeURIComponent(runId)}/repair-applications/${encodeURIComponent(applicationId)}/code-changes/${encodeURIComponent(changeId)}/open-pr/commands`,
      "POST",
      payload
    ),
  requestCodeRepairPreMergeRegression: (
    runId: string,
    applicationId: string,
    changeId: string,
    payload: CodeRepairRegressionRequest
  ) =>
    jsonRequest<ExecutionRunBatchCreateResult>(
      `/api/v1/execution-runs/${encodeURIComponent(runId)}/repair-applications/${encodeURIComponent(applicationId)}/code-changes/${encodeURIComponent(changeId)}/pre-merge-regression`,
      "POST",
      payload
    ),
  requestCodeRepairStatusSync: (
    runId: string,
    applicationId: string,
    changeId: string,
    payload: CodeRepairStatusSyncRequest = {}
  ) =>
    jsonRequest<WorkerCommandRead>(
      `/api/v1/execution-runs/${encodeURIComponent(runId)}/repair-applications/${encodeURIComponent(applicationId)}/code-changes/${encodeURIComponent(changeId)}/sync-status/commands`,
      "POST",
      payload
    ),
  syncCodeRepairStatus: (runId: string, applicationId: string, changeId: string) =>
    jsonRequest<CodeRepairChangeRead>(
      `/api/v1/execution-runs/${encodeURIComponent(runId)}/repair-applications/${encodeURIComponent(applicationId)}/code-changes/${encodeURIComponent(changeId)}/sync-status`,
      "POST",
      {}
    ),
  requestCodeRepairMerge: (
    runId: string,
    applicationId: string,
    changeId: string,
    payload: CodeRepairMergeCommandRequest = {}
  ) =>
    jsonRequest<WorkerCommandRead>(
      `/api/v1/execution-runs/${encodeURIComponent(runId)}/repair-applications/${encodeURIComponent(applicationId)}/code-changes/${encodeURIComponent(changeId)}/merge/commands`,
      "POST",
      payload
    ),
  listDryRuns: (runId: string) =>
    request<DryRunRead[]>(`/api/v1/execution-runs/${encodeURIComponent(runId)}/dry-runs`),
  artifactFileUrl,
  requirementEvidenceImageFileUrl,
  harnessFileUrl,
  executionBatchReportUrl,
  ciGateReportUrl,
  ciGateStatusPayloadUrl,
  fetchFileObjectUrl,
  openFileUrl,
  downloadFileUrl,
  fetchArtifactText: (runId: string, artifactId: number) => textRequest(artifactFileUrl(runId, artifactId, "inline")),

  listJobs: (params: Record<string, QueryValue> = {}) =>
    request<JobQueueRead[]>(`/api/v1/jobs${queryString(params)}`),
  listWorkerCommands: (params: Record<string, QueryValue> = {}) =>
    request<WorkerCommandRead[]>(`/api/v1/jobs/worker-commands${queryString(params)}`),
  getWorkerCommand: (commandId: string) =>
    request<WorkerCommandRead>(`/api/v1/jobs/worker-commands/${encodeURIComponent(commandId)}`),
  createWorkerCommand: (payload: WorkerCommandCreatePayload = {}) =>
    jsonRequest<WorkerCommandRead>("/api/v1/jobs/worker-commands", "POST", payload),
  cancelWorkerCommand: (commandId: string) =>
    jsonRequest<WorkerCommandActionResponse>(`/api/v1/jobs/worker-commands/${encodeURIComponent(commandId)}/cancel`, "POST", {}),
  retryWorkerCommand: (commandId: string) =>
    jsonRequest<WorkerCommandActionResponse>(`/api/v1/jobs/worker-commands/${encodeURIComponent(commandId)}/retry`, "POST", {}),

  listAuditEvents: (params: Record<string, QueryValue> = {}) =>
    request<AuditEventRead[]>(`/api/v1/audit-events${queryString(params)}`),

  getSystemMetrics: () => request<SystemMetricsRead>("/api/v1/observability/metrics"),
  getFailureMemoryIndex: (params: Record<string, QueryValue> = {}) =>
    request<FailureMemoryIndexRead>(`/api/v1/observability/failure-memory${queryString(params)}`),
  listSystemAlerts: (params: Record<string, QueryValue> = {}) =>
    request<SystemAlertRead[]>(`/api/v1/observability/alerts${queryString(params)}`),
  acknowledgeSystemAlert: (alertId: string) =>
    request<SystemAlertRead>(`/api/v1/observability/alerts/${encodeURIComponent(alertId)}/acknowledge`, { method: "POST" }),
  resolveSystemAlert: (alertId: string) =>
    request<SystemAlertRead>(`/api/v1/observability/alerts/${encodeURIComponent(alertId)}/resolve`, { method: "POST" })
};

export function errorMessage(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 409 && typeof error.detail === "string" && error.detail.includes("requirement source") && error.detail.includes("already exists")) {
      const matched = error.detail.match(/requirement source '([^']+)' already exists/);
      const sourceId = matched?.[1];
      return sourceId
        ? `需求来源 ID「${sourceId}」已存在。请更换来源 ID，或清空该字段让系统自动生成。`
        : "需求来源 ID 已存在。请更换来源 ID，或清空该字段让系统自动生成。";
    }
    if (Array.isArray(error.detail)) {
      return error.detail.map((item) => JSON.stringify(item)).join("\n");
    }
    if (typeof error.detail === "object" && error.detail !== null) {
      return JSON.stringify(error.detail, null, 2);
    }
    return `${error.status}: ${String(error.detail)}`;
  }
  if (error instanceof Error) {
    return error.message;
  }
  return String(error);
}
