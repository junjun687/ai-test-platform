import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { buildAppiumRunSummary } from "./appiumRunSummary.ts";
import type { ExecutionRunArtifactRead, ExecutionRunRead } from "./types.ts";

describe("appium run summary", () => {
  it("returns null for non-Appium runs without Appium artifacts", () => {
    assert.equal(buildAppiumRunSummary(runFixture({ executor: "hercules" }), []), null);
  });

  it("summarizes simulated Appium run metadata and artifact links", () => {
    const requestArtifact = artifactFixture(1, "appium_request", "/tmp/appium_run_request.json");
    const resultArtifact = artifactFixture(2, "appium_result", "/tmp/appium_run_result.json");
    const summary = buildAppiumRunSummary(
      runFixture({
        executor: "appium",
        metrics: {
          adapter_name: "appium_simulated",
          adapter_contract_mode: "simulated",
          appium_simulated: true,
          appium_device_profile: "Pixel_7_API_35",
          appium_platform_name: "Android",
          appium_server_url: "http://127.0.0.1:4723",
          appium_capabilities: {
            "appium:app": "file:///tmp/app-debug.apk",
          },
          adapter_request_summary: {
            feature_file: "login_flow.yaml",
          },
        },
        artifacts: {
          appium_request: "/tmp/appium_run_request.json",
          appium_result: "/tmp/appium_run_result.json",
        },
      }),
      [requestArtifact, resultArtifact],
    );

    assert.deepEqual(summary, {
      visible: true,
      adapterName: "appium_simulated",
      adapterMode: "simulated",
      deviceProfile: "Pixel_7_API_35",
      platformName: "Android",
      appiumServerUrl: "http://127.0.0.1:4723",
      appRef: "file:///tmp/app-debug.apk",
      featureFile: "login_flow.yaml",
      simulationMode: true,
      requestArtifact,
      resultArtifact,
    });
  });

  it("falls back to adapter request summary fields when metrics are sparse", () => {
    const summary = buildAppiumRunSummary(
      runFixture({
        executor: "appium",
        metrics: {
          adapter_name: "appium_simulated",
          adapter_contract_mode: "simulated",
          adapter_request_summary: {
            device_profile: "simulated_android",
            platform_name: "Android",
            appium_server_url: "http://127.0.0.1:4723",
            app_ref: "simulated://app-under-test",
            feature_file: "compiled_appium_flow.yaml",
          },
        },
      }),
      [],
    );

    assert.equal(summary?.deviceProfile, "simulated_android");
    assert.equal(summary?.appRef, "simulated://app-under-test");
    assert.equal(summary?.simulationMode, true);
  });
});

function runFixture(overrides: Partial<ExecutionRunRead> = {}): ExecutionRunRead {
  return {
    run_id: "RUN-APPIUM-SUMMARY-001",
    trace_id: "TRACE-APPIUM-SUMMARY-001",
    case_id: "FC-APPIUM-SUMMARY-001",
    case_version: 1,
    executor: "appium",
    env_id: "mobile_test_env",
    data_bundle_ids: [],
    status: "passed",
    failure_count: 0,
    harness: {},
    artifacts: {},
    metrics: {},
    ...overrides,
  };
}

function artifactFixture(id: number, artifactType: string, path: string): ExecutionRunArtifactRead {
  return {
    id,
    artifact_type: artifactType,
    path,
    hash: `sha256:${id}`,
    metadata: {},
  };
}
