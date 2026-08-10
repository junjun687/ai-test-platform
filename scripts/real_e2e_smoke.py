#!/usr/bin/env python3
from __future__ import annotations

import argparse
import base64
import json
import shlex
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Any


DEFAULT_API_BASE = "http://127.0.0.1:8000/api/v1"
GENERATION_MODES = ("deepseek", "hercules_llm", "deterministic_stub")
SMOKE_TARGETS = ("hercules", "playwright_agent", "api_direct", "unit_runner")
ADAPTER_MODES = ("stub", "cli", "http", "subprocess")


class ApiClient:
    def __init__(self, api_base: str) -> None:
        """保存ApiClient运行所需的依赖和配置，供后续方法复用。"""
        self.api_base = api_base.rstrip("/")

    def request(
        self,
        method: str,
        path: str,
        *,
        payload: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        timeout: int = 60,
    ) -> Any:
        """封装平台模块中的请求辅助计算，统一空值、类型和返回结构。"""
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            self.api_base + path,
            data=data,
            method=method,
            headers=headers or {},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = response.read()
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"{method} {path} failed with HTTP {exc.code}: {body}") from exc
        if not body:
            return None
        return json.loads(body.decode("utf-8"))


def actor_headers(actor: str, roles: str) -> dict[str, str]:
    """封装平台模块中的操作者请求头辅助计算，统一空值、类型和返回结构。"""
    return {
        "Content-Type": "application/json",
        "X-Actor": actor,
        "X-Actor-Roles": roles,
    }


def service_base_url(api_base: str) -> str:
    """封装平台模块中的service 基础 URL辅助计算，统一空值、类型和返回结构。"""
    parsed = urllib.parse.urlsplit(api_base.rstrip("/"))
    path = parsed.path.rstrip("/")
    if path.endswith("/api/v1"):
        path = path[: -len("/api/v1")]
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, path, "", "")).rstrip("/")


def runtime_preflight(args: argparse.Namespace) -> dict[str, Any]:
    """封装平台模块中的runtimepreflight辅助计算，统一空值、类型和返回结构。"""
    url = f"{service_base_url(args.api_base)}/runtimez"
    request = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            runtime = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"runtime preflight failed with HTTP {exc.code}: {body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"runtime preflight failed: {exc.reason}") from exc

    if runtime.get("status") != "ok":
        raise RuntimeError(f"runtime preflight returned non-ok status: {runtime}")

    generation = runtime.get("testcase_generation") or {}
    hercules = runtime.get("hercules") or {}
    adapters = runtime.get("execution_adapters") if isinstance(runtime.get("execution_adapters"), dict) else {}
    smoke_target = getattr(args, "smoke_target", "hercules")
    target_adapter = adapters.get(smoke_target) or (hercules if smoke_target == "hercules" else {})
    if args.require_generation_mode and generation.get("generation_mode") != args.require_generation_mode:
        raise RuntimeError(
            "runtime preflight expected generation_mode="
            f"{args.require_generation_mode}, got {generation.get('generation_mode')}; "
            "restart the backend with TESTCASE_LLM_API_KEY or HERCULES_LLM_MODEL_API_KEY for LLM generation"
        )
    if args.require_adapter_name and target_adapter.get("adapter_name") != args.require_adapter_name:
        raise RuntimeError(
            "runtime preflight expected "
            f"{smoke_target} adapter_name={args.require_adapter_name}, "
            f"got {target_adapter.get('adapter_name')}"
        )
    if args.require_adapter_mode and target_adapter.get("adapter_mode") != args.require_adapter_mode:
        raise RuntimeError(
            "runtime preflight expected "
            f"{smoke_target} adapter_mode={args.require_adapter_mode}, "
            f"got {target_adapter.get('adapter_mode')}"
        )
    if smoke_target == "hercules" and args.require_adapter_mode == "cli" and not hercules.get("llm_api_key_configured"):
        raise RuntimeError("runtime preflight found Hercules CLI enabled without an LLM API key")

    return {
        "smoke_target": smoke_target,
        "generation_mode": generation.get("generation_mode"),
        "generation_model": generation.get("model"),
        "hercules_adapter_name": hercules.get("adapter_name"),
        "hercules_adapter_mode": hercules.get("adapter_mode"),
        "hercules_model": hercules.get("llm_model"),
        "target_adapter_name": target_adapter.get("adapter_name"),
        "target_adapter_mode": target_adapter.get("adapter_mode"),
    }


def wait_worker_command(client: ApiClient, command_id: str, timeout_seconds: int) -> dict[str, Any]:
    """轮询等待后台命令达到终态，超时或异常时抛出清晰错误。"""
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        command = client.request("GET", f"/jobs/worker-commands/{urllib.parse.quote(command_id)}")
        if command["status"] in {"completed", "failed", "cancelled"}:
            return command
        time.sleep(1)
    raise TimeoutError(f"worker command {command_id} did not finish in {timeout_seconds}s")


def wait_execution_run(client: ApiClient, run_id: str, timeout_seconds: int) -> dict[str, Any]:
    """轮询等待执行运行达到终态，超时或异常时抛出清晰错误。"""
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        run = client.request("GET", f"/execution-runs/{urllib.parse.quote(run_id)}")
        if run["status"] not in {"queued", "running"}:
            return run
        time.sleep(1)
    raise TimeoutError(f"execution run {run_id} did not finish in {timeout_seconds}s")


def first_artifact_preview(client: ApiClient, run_id: str, artifacts: list[dict[str, Any]]) -> dict[str, Any] | None:
    """封装平台模块中的first 产物预览辅助计算，统一空值、类型和返回结构。"""
    if not artifacts:
        return None
    artifact = next((item for item in artifacts if item["artifact_type"] == "html_report"), artifacts[0])
    request = urllib.request.Request(
        f"{client.api_base}/execution-runs/{urllib.parse.quote(run_id)}/artifacts/{artifact['id']}/file?disposition=inline",
        method="GET",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        sample = response.read(2000)
        return {
            "artifact_id": artifact["id"],
            "artifact_type": artifact["artifact_type"],
            "status": response.status,
            "content_type": response.headers.get("content-type"),
            "sample_bytes": len(sample),
        }


def run_hercules_smoke(args: argparse.Namespace) -> dict[str, Any]:
    """串联Hercules 冒烟主流程中的准备、调用、等待和结果检查步骤。"""
    client = ApiClient(args.api_base)
    suffix = args.suffix or datetime.now().strftime("%Y%m%d%H%M%S")
    qa = actor_headers("user:qa_lead", "qa_lead")
    admin = actor_headers("user:admin", "admin")
    reviewer = actor_headers("user:reviewer", "reviewer")
    executor = actor_headers("user:executor", "executor")

    source_id = f"SRC-REAL-E2E-{suffix}"
    env_id = f"real_web_{suffix}"
    bundle_id = f"real_bundle_{suffix}"
    trace_id = f"TRACE-REAL-E2E-{suffix}"

    before_queued = client.request("GET", "/execution-runs?status=queued&limit=50")
    before_queued_ids = [run["run_id"] for run in before_queued]

    client.request(
        "POST",
        "/env-profiles",
        payload={
            "env_id": env_id,
            "name": f"Real E2E Web Env {suffix}",
            "base_url": args.base_url,
            "app_type": "web",
            "executor": "hercules",
            "browser": {
                "type": "chromium",
                "headless": args.headless,
                "resolution": "1365,768",
                "device": "desktop",
            },
            "evidence": {
                "screenshots": True,
                "video": args.video,
                "network": True,
                "playwright_trace": False,
            },
            "secrets": {},
            "health_checks": [
                {
                    "name": "homepage",
                    "type": "http",
                    "target": args.base_url,
                    "expected": {"status": 200},
                }
            ],
            "risk_policy": {
                "allow_write": False,
                "allow_delete": False,
                "allow_payment": False,
                "allow_production": False,
                "requires_approval_for_security_scan": True,
                "sandbox_tenant_id": "restricted_agent",
            },
        },
        headers=admin,
    )
    client.request(
        "POST",
        "/data-bundles",
        payload={
            "data_bundle_id": bundle_id,
            "scope": "case",
            "data_type": "fixture",
            "values": {
                "target_url": args.base_url,
                "expected_title_keyword": args.expected_keyword,
            },
            "files": [],
            "setup": {"strategy": "none", "script": None, "health_check": None},
            "teardown": {"strategy": "none", "script": None},
            "isolation": {"namespace": "run_id", "unique_suffix": True},
            "status": "ready",
        },
        headers=admin,
    )

    requirement_text = args.requirement_text or (
        f"User opens {args.base_url}. The page should load successfully and show "
        f"content related to {args.expected_keyword}. Keep JUnit and HTML evidence."
    )
    encoded = base64.b64encode(requirement_text.encode("utf-8")).decode("ascii")
    client.request(
        "POST",
        "/requirement-sources/upload",
        payload={
            "source_id": source_id,
            "source_type": "prd",
            "title": f"Real E2E smoke PRD {suffix}",
            "files": [
                {
                    "filename": f"real-e2e-smoke-{suffix}.md",
                    "content_base64": encoded,
                    "mime_type": "text/markdown",
                }
            ],
            "metadata": {"real_e2e_smoke": True, "suffix": suffix},
        },
        headers=qa,
    )

    generation_command = client.request(
        "POST",
        f"/requirement-sources/{urllib.parse.quote(source_id)}/generate-functional-cases",
        payload={
            "max_cases": args.max_cases,
            "language": args.language,
            "llm_model": args.llm_model,
            "regenerate_existing": True,
        },
        headers=qa,
        timeout=args.timeout_seconds,
    )
    generation_command = wait_worker_command(client, generation_command["command_id"], args.timeout_seconds)
    if generation_command["status"] != "completed":
        raise RuntimeError(f"functional case generation command failed: {generation_command}")

    generation_runs = client.request("GET", f"/requirement-sources/{urllib.parse.quote(source_id)}/generation-runs")
    if not generation_runs:
        raise RuntimeError("functional case generation completed but no generation run was recorded")
    generation = generation_runs[0]
    if args.require_generation_mode and generation["generation_mode"] != args.require_generation_mode:
        raise RuntimeError(
            f"expected generation_mode={args.require_generation_mode}, got {generation['generation_mode']}"
        )

    functional_cases = client.request("GET", f"/functional-cases?source_id={urllib.parse.quote(source_id)}")
    if not functional_cases:
        raise RuntimeError("no functional cases were generated")
    functional_case_id = functional_cases[0]["functional_case_id"]

    client.request(
        "POST",
        f"/functional-cases/{urllib.parse.quote(functional_case_id)}/review",
        payload={"review_status": "approved", "reviewer_notes": "real environment smoke validation"},
        headers=reviewer,
    )

    derive_result = client.request(
        "POST",
        "/functional-cases/derive-executable-specs",
        payload={
            "functional_case_ids": [functional_case_id],
            "channels": ["ui"],
            "env_id": env_id,
            "data_bundle_ids": [bundle_id],
            "allowed_review_statuses": ["approved"],
        },
        headers=qa,
    )
    if not derive_result["created_specs"]:
        raise RuntimeError(f"no executable specs were derived: {derive_result}")
    spec_id = derive_result["created_specs"][0]["spec_id"]

    compile_result = client.request(
        "POST",
        f"/executable-specs/{urllib.parse.quote(spec_id)}/compile",
        payload={
            "env_id": env_id,
            "data_bundle_ids": [bundle_id],
            "language": args.language,
            "include_traceability_tags": True,
            "strict_assertions": True,
        },
        headers=qa,
    )
    if compile_result["status"] != "compiled":
        raise RuntimeError(f"BDD compile did not produce a runnable feature: {compile_result}")

    batch = client.request(
        "POST",
        "/execution-runs/from-executable-specs",
        payload={
            "spec_ids": [spec_id],
            "trace_id": trace_id,
            "env_id": env_id,
            "data_bundle_ids": [bundle_id],
            "allowed_statuses": ["compiled", "runnable"],
            "dispatch_worker": True,
            "worker_id": f"real-e2e-worker-{suffix}",
            "max_jobs": 1,
        },
        headers=executor,
        timeout=args.timeout_seconds,
    )
    if not batch["runs"]:
        raise RuntimeError(f"execution batch created no runs: {batch}")
    run_id = batch["runs"][0]["run_id"]
    worker_command_id = batch["worker_command"]["command_id"]

    run = wait_execution_run(client, run_id, args.timeout_seconds)
    command = wait_worker_command(client, worker_command_id, args.timeout_seconds)
    artifacts = client.request("GET", f"/execution-runs/{urllib.parse.quote(run_id)}/artifacts")
    jobs = client.request("GET", f"/jobs?run_id={urllib.parse.quote(run_id)}")
    after_queued = client.request("GET", "/execution-runs?status=queued&limit=50")
    after_queued_ids = [item["run_id"] for item in after_queued]
    artifact_types = sorted({artifact["artifact_type"] for artifact in artifacts})

    allowed_statuses = set(args.allowed_run_statuses.split(","))
    if run["status"] not in allowed_statuses:
        raise RuntimeError(f"expected run status in {sorted(allowed_statuses)}, got {run['status']}: {run}")
    required_artifact_types = {item.strip() for item in args.require_artifact_types.split(",") if item.strip()}
    missing_artifact_types = sorted(required_artifact_types.difference(artifact_types))
    if missing_artifact_types:
        raise RuntimeError(f"missing required artifact types {missing_artifact_types}, got {artifact_types}")
    if args.require_adapter_name and run.get("metrics", {}).get("adapter_name") != args.require_adapter_name:
        raise RuntimeError(
            f"expected adapter_name={args.require_adapter_name}, got {run.get('metrics', {}).get('adapter_name')}"
        )
    if args.require_adapter_mode and run.get("metrics", {}).get("adapter_contract_mode") != args.require_adapter_mode:
        raise RuntimeError(
            "expected adapter_contract_mode="
            f"{args.require_adapter_mode}, got {run.get('metrics', {}).get('adapter_contract_mode')}"
        )

    return {
        "suffix": suffix,
        "source_id": source_id,
        "generation_command_id": generation_command["command_id"],
        "generation_mode": generation["generation_mode"],
        "generation_llm_model": generation.get("llm_model"),
        "generated_case_count": len(functional_cases),
        "functional_case_id": functional_case_id,
        "executable_spec_id": spec_id,
        "compile_status": compile_result["status"],
        "feature_hash": compile_result["feature_hash"],
        "batch_id": batch["batch_id"],
        "worker_command_id": worker_command_id,
        "worker_payload_run_ids": batch["worker_command"]["payload"].get("run_ids"),
        "worker_processed_jobs": command["result"].get("processed_jobs"),
        "run_id": run_id,
        "run_status": run["status"],
        "job_status": jobs[0]["status"] if jobs else None,
        "job_worker_command_id": jobs[0]["worker_command_id"] if jobs else None,
        "adapter_name": run.get("metrics", {}).get("adapter_name"),
        "adapter_mode": run.get("metrics", {}).get("adapter_contract_mode"),
        "artifact_count": len(artifacts),
        "artifact_types": artifact_types,
        "artifact_preview": first_artifact_preview(client, run_id, artifacts),
        "pre_existing_queued_run_ids": before_queued_ids,
        "still_queued_after_batch": [run_id for run_id in before_queued_ids if run_id in after_queued_ids],
    }


def run_non_mobile_adapter_smoke(args: argparse.Namespace) -> dict[str, Any]:
    """串联non 移动端适配器冒烟主流程中的准备、调用、等待和结果检查步骤。"""
    client = ApiClient(args.api_base)
    suffix = args.suffix or datetime.now().strftime("%Y%m%d%H%M%S")
    qa = actor_headers("user:qa_lead", "qa_lead")
    admin = actor_headers("user:admin", "admin")
    executor = actor_headers("user:executor", "executor")
    target = args.smoke_target
    if target not in {"playwright_agent", "api_direct", "unit_runner"}:
        raise RuntimeError(f"unsupported non-mobile smoke target: {target}")

    env_id = f"real_{target}_{suffix}"
    functional_case_id = f"FC-{target.upper().replace('_', '-')}-SMOKE-{suffix}"
    spec_id = f"XSPEC-{target.upper().replace('_', '-')}-SMOKE-{suffix}"
    trace_id = f"TRACE-{target.upper().replace('_', '-')}-SMOKE-{suffix}"
    channel = {"playwright_agent": "ui", "api_direct": "api", "unit_runner": "unit"}[target]
    spec_format = {
        "playwright_agent": "playwright_agent_flow",
        "api_direct": "openapi_flow",
        "unit_runner": "unit_spec",
    }[target]

    before_queued = client.request("GET", "/execution-runs?status=queued&limit=50")
    before_queued_ids = [run["run_id"] for run in before_queued]

    client.request(
        "POST",
        "/env-profiles",
        payload={
            "env_id": env_id,
            "name": f"Real {target} Env {suffix}",
            "base_url": args.base_url if target in {"playwright_agent", "api_direct"} else "local://unit-runner",
            "app_type": {"playwright_agent": "web", "api_direct": "api", "unit_runner": "service"}[target],
            "executor": target,
            "browser": {
                "type": "chromium",
                "headless": args.headless if target == "playwright_agent" else True,
                "resolution": "1365,768",
                "device": "desktop",
            },
            "evidence": {
                "screenshots": target == "playwright_agent",
                "video": False,
                "network": target in {"playwright_agent", "api_direct"},
                "playwright_trace": False,
            },
            "secrets": {},
            "health_checks": _non_mobile_health_checks(args, target),
            "risk_policy": {
                "allow_write": False,
                "allow_delete": False,
                "allow_payment": False,
                "allow_production": False,
                "requires_approval_for_security_scan": True,
                "sandbox_tenant_id": "restricted_agent",
            },
        },
        headers=admin,
    )

    client.request(
        "POST",
        "/functional-cases",
        payload={
            "functional_case_id": functional_case_id,
            "version": 1,
            "source_id": None,
            "requirement_id": f"REQ-{target.upper().replace('_', '-')}-SMOKE",
            "test_point_id": f"TP-{target.upper().replace('_', '-')}-SMOKE",
            "title": _non_mobile_title(target),
            "scenario": _non_mobile_scenario(target),
            "priority": "P1",
            "risk_level": "low",
            "review_status": "approved",
            "preconditions": _non_mobile_preconditions(args, target),
            "business_steps": _non_mobile_steps(target),
            "expected_results": _non_mobile_expected_results(args, target),
            "assertions": _non_mobile_assertions(target),
            "data_requirements": [],
            "environment_requirements": [env_id],
            "tags": ["real-e2e-smoke", target],
        },
        headers=qa,
    )

    client.request(
        "POST",
        "/executable-specs",
        payload={
            "spec_id": spec_id,
            "functional_case_id": functional_case_id,
            "functional_case_version": 1,
            "channel": channel,
            "executor": target,
            "format": spec_format,
            "status": "runnable",
            "env_id": env_id,
            "data_bundle_ids": [],
            "compiled_artifact": _non_mobile_compiled_artifact(args, target),
        },
        headers=qa,
    )

    batch = client.request(
        "POST",
        "/execution-runs/from-executable-specs",
        payload={
            "spec_ids": [spec_id],
            "trace_id": trace_id,
            "env_id": env_id,
            "data_bundle_ids": [],
            "allowed_statuses": ["runnable"],
            "dispatch_worker": True,
            "worker_id": f"real-{target}-worker-{suffix}",
            "max_jobs": 1,
        },
        headers=executor,
        timeout=args.timeout_seconds,
    )
    if not batch["runs"]:
        raise RuntimeError(f"execution batch created no runs: {batch}")

    run_id = batch["runs"][0]["run_id"]
    worker_command_id = batch["worker_command"]["command_id"]
    run = wait_execution_run(client, run_id, args.timeout_seconds)
    command = wait_worker_command(client, worker_command_id, args.timeout_seconds)
    artifacts = client.request("GET", f"/execution-runs/{urllib.parse.quote(run_id)}/artifacts")
    jobs = client.request("GET", f"/jobs?run_id={urllib.parse.quote(run_id)}")
    after_queued = client.request("GET", "/execution-runs?status=queued&limit=50")
    after_queued_ids = [item["run_id"] for item in after_queued]
    artifact_types = sorted({artifact["artifact_type"] for artifact in artifacts})

    allowed_statuses = set(args.allowed_run_statuses.split(","))
    if run["status"] not in allowed_statuses:
        raise RuntimeError(f"expected run status in {sorted(allowed_statuses)}, got {run['status']}: {run}")
    required_artifact_types = {item.strip() for item in args.require_artifact_types.split(",") if item.strip()}
    missing_artifact_types = sorted(required_artifact_types.difference(artifact_types))
    if missing_artifact_types:
        raise RuntimeError(f"missing required artifact types {missing_artifact_types}, got {artifact_types}")
    if args.require_adapter_name and run.get("metrics", {}).get("adapter_name") != args.require_adapter_name:
        raise RuntimeError(
            f"expected adapter_name={args.require_adapter_name}, got {run.get('metrics', {}).get('adapter_name')}"
        )
    if args.require_adapter_mode and run.get("metrics", {}).get("adapter_contract_mode") != args.require_adapter_mode:
        raise RuntimeError(
            "expected adapter_contract_mode="
            f"{args.require_adapter_mode}, got {run.get('metrics', {}).get('adapter_contract_mode')}"
        )

    return {
        "suffix": suffix,
        "smoke_target": target,
        "functional_case_id": functional_case_id,
        "executable_spec_id": spec_id,
        "batch_id": batch["batch_id"],
        "worker_command_id": worker_command_id,
        "worker_payload_run_ids": batch["worker_command"]["payload"].get("run_ids"),
        "worker_processed_jobs": command["result"].get("processed_jobs"),
        "run_id": run_id,
        "run_status": run["status"],
        "job_status": jobs[0]["status"] if jobs else None,
        "job_worker_command_id": jobs[0]["worker_command_id"] if jobs else None,
        "adapter_name": run.get("metrics", {}).get("adapter_name"),
        "adapter_mode": run.get("metrics", {}).get("adapter_contract_mode"),
        "artifact_count": len(artifacts),
        "artifact_types": artifact_types,
        "artifact_preview": first_artifact_preview(client, run_id, artifacts),
        "pre_existing_queued_run_ids": before_queued_ids,
        "still_queued_after_batch": [run_id for run_id in before_queued_ids if run_id in after_queued_ids],
    }


def _non_mobile_health_checks(args: argparse.Namespace, target: str) -> list[dict[str, Any]]:
    """生成nonmobilehealthchecks检查项，包含状态、原因和可展示详情。"""
    if target not in {"playwright_agent", "api_direct"}:
        return []
    return [
        {
            "name": "homepage" if target == "playwright_agent" else "api_target",
            "type": "http",
            "target": args.base_url,
            "expected": {"status": args.api_expected_status_code},
        }
    ]


def _non_mobile_compiled_artifact(args: argparse.Namespace, target: str) -> dict[str, Any]:
    """封装平台模块中的nonmobile 编译后产物辅助计算，统一空值、类型和返回结构。"""
    if target == "playwright_agent":
        return {
            "playwright_agent": {
                "url": args.base_url,
                "commands": [
                    {"action": "open", "url": args.base_url},
                    {"action": "snapshot"},
                    {"action": "screenshot", "filename": "screenshots/playwright-agent.png"},
                ],
                "mcp_config": True,
                "screenshot": True,
                "timeout_seconds": args.timeout_seconds,
            }
        }

    if target == "api_direct":
        api_request: dict[str, Any] = {
            "method": "GET",
            "url": args.base_url,
            "expected_status_code": args.api_expected_status_code,
            "timeout_seconds": 15,
        }
        if args.api_expected_body_contains:
            api_request["expected_body_contains"] = args.api_expected_body_contains
        return {"api_request": api_request}

    command = shlex.split(args.unit_command) if args.unit_command else [sys.executable, "-c", "print('unit ok')"]
    return {
        "unit_request": {
            "command": command,
            "timeout_seconds": args.unit_timeout_seconds,
        }
    }


def _non_mobile_title(target: str) -> str:
    """封装平台模块中的nonmobiletitle辅助计算，统一空值、类型和返回结构。"""
    if target == "playwright_agent":
        return "Playwright Agent accessibility snapshot smoke"
    if target == "api_direct":
        return "API direct adapter HTTP smoke"
    return "Unit runner adapter subprocess smoke"


def _non_mobile_scenario(target: str) -> str:
    """封装平台模块中的nonmobile 场景辅助计算，统一空值、类型和返回结构。"""
    if target == "playwright_agent":
        return "Validate that Playwright Agent opens the target, captures an accessibility snapshot, and records evidence."
    if target == "api_direct":
        return "Validate that api_direct executes a real HTTP request and records response evidence."
    return "Validate that unit_runner executes a real subprocess command and records stdout/stderr evidence."


def _non_mobile_preconditions(args: argparse.Namespace, target: str) -> list[str]:
    """封装平台模块中的nonmobilepreconditions辅助计算，统一空值、类型和返回结构。"""
    if target == "playwright_agent":
        return [
            f"Web page {args.base_url} is reachable from the backend process.",
            "Playwright Agent CLI and a Chromium browser are available to the backend worker.",
        ]
    if target == "api_direct":
        return [f"API endpoint {args.base_url} is reachable from the backend process."]
    return ["Local subprocess execution is allowed for the backend worker process."]


def _non_mobile_steps(target: str) -> list[str]:
    """封装平台模块中的nonmobile 步骤辅助计算，统一空值、类型和返回结构。"""
    if target == "playwright_agent":
        return [
            "Open the configured page through Playwright Agent.",
            "Capture an accessibility snapshot and screenshot in the same browser session.",
        ]
    if target == "api_direct":
        return ["Send the configured HTTP request through api_direct."]
    return ["Run the configured unit command through unit_runner."]


def _non_mobile_expected_results(args: argparse.Namespace, target: str) -> list[str]:
    """封装平台模块中的nonmobileexpectedresults辅助计算，统一空值、类型和返回结构。"""
    if target == "playwright_agent":
        return [
            "All Playwright Agent commands exit with status 0.",
            "JUnit, CLI logs, trace, screenshot, MCP config, and evidence manifest are recorded.",
        ]
    if target == "api_direct":
        return [f"HTTP response status is {args.api_expected_status_code}."]
    return ["The unit command exits with status 0."]


def _non_mobile_assertions(target: str) -> list[dict[str, Any]]:
    """封装平台模块中的nonmobileassertions辅助计算，统一空值、类型和返回结构。"""
    if target == "playwright_agent":
        return [
            {
                "assertion_id": "FA-PLAYWRIGHT-AGENT-SMOKE",
                "assertion_type": "business_outcome",
                "expected": {"browser_session": "opened", "accessibility_snapshot": "captured"},
                "required_evidence": ["junit_xml", "agent_log", "screenshot"],
            }
        ]
    if target == "api_direct":
        return [
            {
                "assertion_id": "FA-API-DIRECT-SMOKE",
                "assertion_type": "api_response",
                "expected": {"status_code": "matches request expectation"},
                "required_evidence": ["junit_xml", "api_response", "network_log"],
            }
        ]
    return [
        {
            "assertion_id": "FA-UNIT-RUNNER-SMOKE",
            "assertion_type": "unit_result",
            "expected": {"returncode": 0},
            "required_evidence": ["junit_xml", "trace", "agent_log"],
        }
    ]


def run_smoke(args: argparse.Namespace) -> dict[str, Any]:
    """串联冒烟主流程中的准备、调用、等待和结果检查步骤。"""
    if args.smoke_target == "hercules":
        return run_hercules_smoke(args)
    return run_non_mobile_adapter_smoke(args)


def parse_args() -> argparse.Namespace:
    """解析args输入并转换为平台内部可验证的结构化数据。"""
    parser = argparse.ArgumentParser(description="Run a real API/MySQL/worker smoke flow against ai-test-platform.")
    parser.add_argument("--api-base", default=DEFAULT_API_BASE)
    parser.add_argument("--smoke-target", choices=SMOKE_TARGETS, default="hercules")
    parser.add_argument("--suffix", default=None)
    parser.add_argument("--base-url", default="https://www.baidu.com")
    parser.add_argument("--expected-keyword", default="Baidu")
    parser.add_argument("--requirement-text", default=None)
    parser.add_argument("--language", choices=["zh-CN", "en"], default="en")
    parser.add_argument("--max-cases", type=int, default=3)
    parser.add_argument("--llm-model", default=None)
    parser.add_argument("--timeout-seconds", type=int, default=180)
    parser.add_argument("--headless", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--video", action=argparse.BooleanOptionalAction, default=False)
    parser.add_argument("--allowed-run-statuses", default="passed")
    parser.add_argument("--require-artifact-types", default="")
    parser.add_argument("--require-generation-mode", choices=GENERATION_MODES, default=None)
    parser.add_argument("--require-adapter-name", default=None)
    parser.add_argument("--require-adapter-mode", choices=ADAPTER_MODES, default=None)
    parser.add_argument("--api-expected-status-code", type=int, default=200)
    parser.add_argument("--api-expected-body-contains", default=None)
    parser.add_argument("--unit-command", default=None)
    parser.add_argument("--unit-timeout-seconds", type=int, default=30)
    parser.add_argument("--skip-runtime-preflight", action="store_true")
    return parser.parse_args()


def main() -> int:
    """解析命令行参数并串联脚本主流程，异常时以非零退出码暴露给调用方。"""
    args = parse_args()
    preflight = None if args.skip_runtime_preflight else runtime_preflight(args)
    summary = run_smoke(args)
    if preflight is not None:
        summary["runtime_preflight"] = preflight
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"real_e2e_smoke failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
