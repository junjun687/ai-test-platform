import type { ExecutionRunArtifactRead, ExecutionRunRead } from "./types.ts";

type JsonRecord = Record<string, unknown>;

export type AppiumRunSummary = {
  visible: boolean;
  adapterName: string;
  adapterMode: string;
  deviceProfile: string;
  platformName: string;
  appiumServerUrl: string;
  appRef: string;
  featureFile: string;
  simulationMode: boolean;
  requestArtifact?: ExecutionRunArtifactRead;
  resultArtifact?: ExecutionRunArtifactRead;
};

function objectValue(value: unknown): JsonRecord | null {
  return value && typeof value === "object" && !Array.isArray(value) ? value as JsonRecord : null;
}

function stringValue(value: unknown): string {
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  return "";
}

function booleanValue(value: unknown, fallback: boolean): boolean {
  return typeof value === "boolean" ? value : fallback;
}

function artifactByType(artifacts: ExecutionRunArtifactRead[], artifactType: string): ExecutionRunArtifactRead | undefined {
  return artifacts.find((artifact) => artifact.artifact_type === artifactType);
}

export function buildAppiumRunSummary(
  run: ExecutionRunRead | null | undefined,
  artifacts: ExecutionRunArtifactRead[],
): AppiumRunSummary | null {
  if (!run) return null;
  const metrics = objectValue(run.metrics) ?? {};
  const runArtifacts = objectValue(run.artifacts) ?? {};
  const requestArtifact = artifactByType(artifacts, "appium_request");
  const resultArtifact = artifactByType(artifacts, "appium_result");
  const adapterName = stringValue(metrics.adapter_name);
  const adapterMode = stringValue(metrics.adapter_contract_mode || runArtifacts.adapter_contract_mode);
  const isAppium = (
    run.executor === "appium" ||
    adapterName.startsWith("appium_") ||
    Boolean(requestArtifact || resultArtifact || runArtifacts.appium_request || runArtifacts.appium_result)
  );
  if (!isAppium) return null;

  const requestSummary = objectValue(metrics.adapter_request_summary) ?? objectValue(runArtifacts.request_summary) ?? {};
  const capabilities = objectValue(metrics.appium_capabilities) ?? {};
  const deviceProfile = (
    stringValue(metrics.appium_device_profile) ||
    stringValue(requestSummary.device_profile) ||
    stringValue(capabilities["appium:deviceName"]) ||
    "-"
  );
  const platformName = (
    stringValue(metrics.appium_platform_name) ||
    stringValue(requestSummary.platform_name) ||
    stringValue(capabilities.platformName) ||
    "-"
  );
  const simulationMode = booleanValue(metrics.appium_simulated, adapterMode === "simulated" || adapterName === "appium_simulated");

  return {
    visible: true,
    adapterName: adapterName || "-",
    adapterMode: adapterMode || "-",
    deviceProfile,
    platformName,
    appiumServerUrl: stringValue(metrics.appium_server_url) || stringValue(requestSummary.appium_server_url) || "-",
    appRef: stringValue(requestSummary.app_ref) || stringValue(capabilities["appium:app"]) || "-",
    featureFile: stringValue(requestSummary.feature_file) || "-",
    simulationMode,
    requestArtifact,
    resultArtifact,
  };
}
