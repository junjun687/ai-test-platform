# Real Environment Validation

This document records the repeatable smoke flow for the real MySQL/API/worker path.

## Current validated baseline

- MySQL: `mysql+pymysql://root@127.0.0.1:3307/ai_test_platform_e2e`
- Backend: `http://127.0.0.1:8000`
- Frontend: `http://127.0.0.1:5174`
- Alembic head: `20260615_0013`
- Smoke script: `scripts/real_e2e_smoke.py`
- Real-mode secrets: `.ai-test-platform/secrets.env` or `AI_TEST_PLATFORM_SECRETS_FILE`

The script creates an isolated requirement source, env profile, data bundle, functional case, executable spec, execution batch, worker command, run, and artifacts.
The launcher scripts merge secrets from the file above into the runtime environment, while shell environment variables still take precedence.

## Stub baseline

The deterministic fallback now emits a baseline set of happy-path, validation, and boundary cases instead of only a single main-flow stub.

Run this when the backend is already running:

```bash
scripts/real_e2e_smoke.py \
  --timeout-seconds 120 \
  --require-generation-mode deterministic_stub \
  --require-adapter-name hercules_contract_stub \
  --require-adapter-mode stub \
  --require-artifact-types junit_xml,html_report
```

Expected result:

- `generation_mode=deterministic_stub`
- `adapter_name=hercules_contract_stub`
- `run_status=passed`
- artifact types include `junit_xml` and `html_report`

## DeepSeek generation validation

Use a rotated key. Do not commit it to the repository.

```bash
mkdir -p .ai-test-platform
cat > .ai-test-platform/secrets.env <<'EOF'
DEEPSEEK_API_KEY=REPLACE_WITH_ROTATED_KEY
HERCULES_LLM_MODEL_API_KEY=REPLACE_WITH_ROTATED_KEY
TESTCASE_LLM_API_KEY=REPLACE_WITH_ROTATED_KEY
EOF

scripts/start_real_backend.py --enable-deepseek --preflight-only
scripts/start_real_backend.py --enable-deepseek
```

Replace every `REPLACE_WITH_*` value with a rotated real secret before running validation. Placeholder values are intentionally treated as missing by the backend, so `/runtimez` will report missing keys and testcase generation will remain `deterministic_stub`.

The `--preflight-only` command validates the DeepSeek chat/completions endpoint and the configured testcase model before stopping an existing backend.

Then run:

```bash
scripts/real_e2e_smoke.py \
  --timeout-seconds 180 \
  --require-generation-mode deepseek \
  --require-adapter-name hercules_contract_stub \
  --require-adapter-mode stub \
  --require-artifact-types junit_xml,html_report
```

This validates that requirement upload really uses DeepSeek to generate functional test cases while execution still uses the contract stub.

If testcase generation intentionally reuses only the Hercules LLM key, require `hercules_llm` instead:

```bash
scripts/real_e2e_smoke.py \
  --timeout-seconds 180 \
  --require-generation-mode hercules_llm \
  --require-adapter-name hercules_contract_stub \
  --require-adapter-mode stub \
  --require-artifact-types junit_xml,html_report
```

## Hercules CLI validation

Use the same rotated key for Hercules, or a separate key if needed.

```bash
scripts/start_real_backend.py \
  --enable-deepseek \
  --enable-hercules \
  --testcase-model deepseek-v4-flash \
  --hercules-model deepseek-v4-pro \
  --preflight-only

scripts/start_real_backend.py \
  --enable-deepseek \
  --enable-hercules \
  --testcase-model deepseek-v4-flash \
  --hercules-model deepseek-v4-pro
```

The default launcher command disables the uBlock browser extension download because that external GitHub download can timeout and prevent Hercules from producing JUnit/HTML artifacts.

Then run:

```bash
scripts/real_e2e_smoke.py \
  --timeout-seconds 1800 \
  --require-generation-mode deepseek \
  --require-adapter-name hercules_cli \
  --require-adapter-mode cli \
  --require-artifact-types junit_xml,html_report \
  --allowed-run-statuses passed,failed,error
```

For a strict pass gate, change `--allowed-run-statuses` to `passed`.

## Playwright Agent CLI validation

This validates the Playwright Agent CLI through the same backend/API/worker path. It creates a runnable UI executable spec with `compiled_artifact.playwright_agent`, runs `open`, `snapshot`, and `screenshot` in one browser session, and verifies the normalized CLI and MCP evidence.

Start the backend and worker with `PLAYWRIGHT_AGENT_ENABLED=true`, then run:

```bash
scripts/real_e2e_smoke.py \
  --smoke-target playwright_agent \
  --base-url https://www.baidu.com \
  --timeout-seconds 300 \
  --require-adapter-name playwright_agent_cli \
  --require-adapter-mode cli \
  --require-artifact-types junit_xml,agent_log,planner_log,trace,screenshot,evidence_manifest
```

The smoke payload requests an accessibility snapshot, a screenshot at `screenshots/playwright-agent.png`, and the default copyable Playwright MCP configuration. The adapter's `trace` artifact is its normalized command/result trace, not a native Playwright trace archive.

## API direct HTTP adapter validation

This validates the non-mobile `api_direct_http` adapter through the same backend/API/worker path. It creates a runnable API executable spec with `compiled_artifact.api_request`, dispatches the worker, and verifies HTTP response evidence.

```bash
scripts/real_e2e_smoke.py \
  --smoke-target api_direct \
  --base-url https://www.baidu.com \
  --timeout-seconds 180 \
  --require-adapter-name api_direct_http \
  --require-adapter-mode http \
  --require-artifact-types junit_xml,network_log,api_response,evidence_manifest
```

Use `--api-expected-body-contains TEXT` when the target response body should be asserted in addition to the status code.

## Unit runner subprocess adapter validation

This validates the non-mobile `unit_runner_subprocess` adapter through the backend/API/worker path. It creates a runnable unit executable spec with `compiled_artifact.unit_request.command`, runs the command without a shell, and records JUnit plus stdout/stderr/trace artifacts.

```bash
scripts/real_e2e_smoke.py \
  --smoke-target unit_runner \
  --timeout-seconds 180 \
  --require-adapter-name unit_runner_subprocess \
  --require-adapter-mode subprocess \
  --require-artifact-types junit_xml,agent_log,trace,evidence_manifest
```

Override the default `python -c "print('unit ok')"` command with `--unit-command "python -m pytest tests/unit -q"` when validating a real project command.

## Requirement upload OCR and evidence validation

Requirement uploads normalize source text and evidence into `metadata.document_normalization`. The frontend requirement detail page renders this metadata in the `文档证据` panel, including source references, image index, OCR status, metric definitions, and raw normalization metadata.

OCR is optional and uses the local `tesseract` CLI when available:

```bash
brew install tesseract tesseract-lang
export TESTCASE_OCR_LANG=chi_sim+eng
```

Validate runtime status before uploading image-heavy requirements:

```bash
curl -s http://127.0.0.1:8000/runtimez | jq '.ocr'
```

Expected healthy result:

- `enabled=true`
- `status=ok`
- `engine=tesseract`
- `language` matches `TESTCASE_OCR_LANG`

If `tesseract` is unavailable, uploads still succeed. The platform keeps image evidence, records an OCR warning, and skips OCR text extraction for that image.

## Notes

- The smoke script prints only IDs, statuses, adapter names, and artifact metadata.
- It does not print API keys.
- `scripts/start_real_backend.py` runs preflight before stopping an existing backend, so a bad real-mode config will not interrupt a working stub backend.
- DeepSeek API preflight validates the configured generation and Hercules models. Use `--skip-deepseek-api-preflight` only when isolating network/provider issues.
- `scripts/real_e2e_smoke.py` calls `/runtimez` before creating data unless `--skip-runtime-preflight` is passed.
- If neither `TESTCASE_LLM_API_KEY` nor `HERCULES_LLM_MODEL_API_KEY` is configured with a non-placeholder value, generation mode remains `deterministic_stub`.
- If `HERCULES_ENABLED` is not true, Hercules execution remains `hercules_contract_stub`.
- If `PLAYWRIGHT_AGENT_ENABLED` is not true, Playwright Agent execution remains `playwright_agent_contract_stub`.
- OCR is an optional upload enhancement. Missing `tesseract` should be treated as degraded evidence extraction, not a failed backend runtime.
- See `docs/runbooks/requirement-upload-evidence.md` for the normalized evidence schema and frontend display behavior.
- Runtime security warnings are expected for local development defaults (`AUTH_REQUIRED=false`, `AUTH_DEV_HEADERS_ENABLED=true`). For shared validation, set `AUTH_REQUIRED=true` and `AUTH_DEV_HEADERS_ENABLED=false`, then provide bearer/OIDC credentials.
- `api_direct` is real HTTP mode only when `api_request` is present; otherwise it falls back to `api_direct_contract_stub`.
- `unit_runner` is real subprocess mode only when `unit_request.command` is present; otherwise it falls back to `unit_runner_contract_stub`.
- Stop the backend with `scripts/stop_backend.py`.
