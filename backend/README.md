# Backend

This directory contains the control plane backend for the AI test platform.
Run the commands below from the `backend/` directory.

## Local setup

Set a MySQL database URL before running the service:

```bash
export DATABASE_URL='mysql+pymysql://user:password@127.0.0.1:3306/ai_test_platform'
```

For local tests, the app factory can also be pointed at SQLite:

```bash
export DATABASE_URL='sqlite+pysqlite:///./test.db'
```

## Migrations

```bash
alembic upgrade head
```

## Auth and RBAC

The API installs an auth middleware that resolves an `ActorContext` before route handlers run.

Local development keeps compatibility with:

```bash
X-Actor: user:qa_lead
X-Actor-Roles: qa_lead,executor
```

Bearer tokens can be configured without code changes:

```bash
export AUTH_TOKEN_MAP_JSON='{"local-admin-token":{"actor":"user:platform_admin","roles":["admin","executor","qa_lead","reviewer"]}}'
```

Set `AUTH_DEV_HEADERS_ENABLED=false` to disable development headers, and `AUTH_REQUIRED=true` to require authentication for protected API paths.

Runtime security status is exposed by `GET /runtimez` and `GET /api/v1/runtimez`. The default local profile reports `security.status=warning`, `mode=dev_open`, `auth_required=false`, and `dev_headers_enabled=true`; the dashboard renders this as a red warning. For shared or production-like environments, set both:

```bash
export AUTH_REQUIRED=true
export AUTH_DEV_HEADERS_ENABLED=false
```

Then provide either `AUTH_TOKEN_MAP_JSON` for bearer tokens or OIDC settings. The versioned runtime probe stays public so operators can see misconfiguration warnings before logging in.

## Run

```bash
uvicorn ai_test_platform.main:app --reload
```

## Worker

```bash
ai-test-platform-worker --once
```

The control plane can also create an audited worker command:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/jobs/worker-commands \
  -H 'Content-Type: application/json' \
  -H 'X-Actor: user:qa_lead' \
  -H 'X-Actor-Roles: executor' \
  -d '{"command_type":"run_once","target_run_id":"RUN-...","max_jobs":1}'
```

Worker commands are persisted in `worker_commands` and emit audit events for `worker_command_created`, `worker_command_started`, and `worker_command_completed` or `worker_command_failed`.
Queued commands can be cancelled with `POST /api/v1/jobs/worker-commands/{command_id}/cancel`. Terminal commands can be retried with `POST /api/v1/jobs/worker-commands/{command_id}/retry`; retry creates a replacement command and requeues the target run when needed.

## Result Governance

Assertion review and failure classification records are stored separately from raw execution artifacts:

```bash
GET /api/v1/execution-runs/{run_id}/assertion-reviews
POST /api/v1/execution-runs/{run_id}/assertion-reviews
GET /api/v1/execution-runs/{run_id}/failure-classifications
POST /api/v1/execution-runs/{run_id}/failure-classifications
```

Create operations require `reviewer` or `qa_lead` role and emit audit events.

## Hercules CLI Adapter

Hercules is disabled by default and the worker uses the contract stub. To call a local TestZeus Hercules checkout:

```bash
export HERCULES_ENABLED=true
export HERCULES_COMMAND='uv run testzeus-hercules'
export HERCULES_CLI_CWD='../testzeus-hercules'
export HERCULES_LLM_MODEL='gpt-4o'
export HERCULES_LLM_MODEL_API_TYPE='openai'
export HERCULES_LLM_MODEL_API_KEY='...'
ai-test-platform-worker --once
```

The adapter prepares `input/test.feature`, `test_data/`, `output/`, `proofs/`, `log_files/`, run manifests, `stdout.log`, `stderr.log`, and `hercules_run_result.json` under the execution run artifact directory.

`REPLACE_WITH_*`, `YOUR_*`, `CHANGEME`, and blank values are treated as placeholders, not configured secrets. If placeholder values are copied from `.env.example`, `/runtimez` will still report testcase generation and Hercules keys as missing and deterministic generation will remain in local stub mode.

## Playwright Agent CLI / MCP

Web UI and mobile-web executable specs can run through the Playwright Agent CLI executor. It is disabled by default and falls back to the platform contract stub until explicitly enabled:

```bash
export PLAYWRIGHT_AGENT_ENABLED=true
export PLAYWRIGHT_AGENT_COMMAND='npx -y @playwright/cli'
export PLAYWRIGHT_AGENT_TIMEOUT_SECONDS=300
ai-test-platform-worker --once
```

Flow Recorder output can attach a `compiled_artifact.playwright_agent` block with `url`, `commands`, `session_id`, and optional `mcp_config`. The adapter writes JUnit, stdout/stderr, a structured `playwright_agent_result.json`, and a copyable `mcp/playwright-mcp.json` config using `npx -y @playwright/mcp@latest` by default.

Run the real API/worker smoke path against the CLI adapter with:

```bash
scripts/real_e2e_smoke.py \
  --smoke-target playwright_agent \
  --base-url https://www.baidu.com \
  --require-adapter-name playwright_agent_cli \
  --require-adapter-mode cli \
  --require-artifact-types junit_xml,agent_log,planner_log,trace,screenshot,evidence_manifest
```

## Code Repair Webhooks

Webhook ingestion is public, but when secrets are configured the API validates provider signatures before processing:

- GitHub: `X-Hub-Signature-256`, secret from `CODE_REPAIR_GITHUB_WEBHOOK_SECRET`
- GitLab: `X-Gitlab-Token`, secret from `CODE_REPAIR_GITLAB_WEBHOOK_SECRET`

Those webhook secret settings can be direct values, `env:<NAME>`, or `secret_ref:<path>` references resolved by the code-repair credential vault.

Endpoints:

- `POST /api/v1/code-repair/webhooks/github`
- `POST /api/v1/code-repair/webhooks/gitlab`

Webhook events are recorded as artifacts and then passed through the same remote status sync path used by scheduled worker commands.

Repository `auth_secret_ref` values can be resolved from shell env or `CODE_REPAIR_SECRET_MAP_JSON`; the same vault also feeds webhook secret lookup. Do not store raw tokens in repository rows or artifacts.

## Tests

```bash
python -m pytest -q
```
