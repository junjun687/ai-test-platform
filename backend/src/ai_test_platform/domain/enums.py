from __future__ import annotations

from enum import StrEnum


class TestCaseType(StrEnum):
    UI = "ui"
    API = "api"
    MOBILE_WEB = "mobile_web"
    MOBILE_NATIVE = "mobile_native"
    UNIT = "unit"
    INTEGRATION = "integration"
    PERFORMANCE = "performance"
    SECURITY = "security"
    SQL = "sql"


class TestCaseMethod(StrEnum):
    BLACKBOX = "blackbox"
    WHITEBOX = "whitebox"
    GRAYBOX = "graybox"
    EXPLORATORY = "exploratory"
    UNKNOWN = "unknown"


class TestCasePriority(StrEnum):
    P0 = "P0"
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"


class AutomationLevel(StrEnum):
    UNIT = "unit"
    API = "api"
    INTEGRATION = "integration"
    E2E = "e2e"
    MANUAL = "manual"
    UNKNOWN = "unknown"


class ExecutorHint(StrEnum):
    HERCULES = "hercules"
    PLAYWRIGHT_AGENT = "playwright_agent"
    APPIUM = "appium"
    API_DIRECT = "api_direct"
    UNIT_RUNNER = "unit_runner"
    MANUAL = "manual"
    AUTO_ROUTE = "auto_route"


class ReviewStatus(StrEnum):
    DRAFT = "draft"
    GENERATED = "generated"
    REVIEWED = "reviewed"
    BDD_COMPILED = "bdd_compiled"
    EXECUTABLE = "executable"
    APPROVED = "approved"
    RUNNABLE = "runnable"
    ARCHIVED = "archived"


class RiskLevel(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class RiskDecision(StrEnum):
    ALLOW = "allow"
    REQUIRE_APPROVAL = "require_approval"
    BLOCK = "block"


class ApprovalStatus(StrEnum):
    REQUESTED = "requested"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class ApprovalDecision(StrEnum):
    APPROVED = "approved"
    REJECTED = "rejected"


class ExecutionStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"
    SKIPPED = "skipped"
    BLOCKED = "blocked"
    CANCELLED = "cancelled"


class ExecutionExecutor(StrEnum):
    HERCULES = "hercules"
    PLAYWRIGHT_AGENT = "playwright_agent"
    APPIUM = "appium"
    API_DIRECT = "api_direct"
    UNIT_RUNNER = "unit_runner"
    MANUAL = "manual"


class ArtifactType(StrEnum):
    JUNIT_XML = "junit_xml"
    HTML_REPORT = "html_report"
    SCREENSHOT = "screenshot"
    VIDEO = "video"
    NETWORK_LOG = "network_log"
    AGENT_LOG = "agent_log"
    PLANNER_LOG = "planner_log"
    API_RESPONSE = "api_response"
    DB_QUERY = "db_query"
    TRACE = "trace"
    APPIUM_REQUEST = "appium_request"
    APPIUM_RESULT = "appium_result"
    PROOFS_ROOT = "proofs_root"
    LOGS_ROOT = "logs_root"


class AuditOutcome(StrEnum):
    SUCCESS = "success"
    DENIED = "denied"
    FAILED = "failed"


class CIProvider(StrEnum):
    GITHUB_ACTIONS = "github_actions"
    GITLAB_CI = "gitlab_ci"
    JENKINS = "jenkins"
    MANUAL = "manual"


class CITrigger(StrEnum):
    PULL_REQUEST = "pull_request"
    MERGE_MAIN = "merge_main"
    NIGHTLY = "nightly"
    RELEASE_CANDIDATE = "release_candidate"
    MANUAL_DISPATCH = "manual_dispatch"
