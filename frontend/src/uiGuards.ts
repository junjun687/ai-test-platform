export type JsonRecord = Record<string, unknown>;

export function objectValue(value: unknown): JsonRecord | null {
  return value && typeof value === "object" && !Array.isArray(value) ? value as JsonRecord : null;
}

export function parseJsonField(value: string, fieldName: string): unknown {
  try {
    return JSON.parse(value || "{}");
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    throw new Error(`${fieldName} JSON 格式错误：${message}`);
  }
}

export function parseJsonObjectField(value: string, fieldName: string): JsonRecord {
  const parsed = parseJsonField(value, fieldName);
  const record = objectValue(parsed);
  if (!record) {
    throw new Error(`${fieldName} must be a JSON object`);
  }
  return record;
}

export function isSafeExternalUrl(url: string): boolean {
  try {
    const parsed = new URL(url);
    return ["http:", "https:", "local-pr:"].includes(parsed.protocol);
  } catch {
    return false;
  }
}

export function safeDownloadFilename(value: string): string {
  const leafName = value.split(/[\\/]/).filter(Boolean).pop() ?? "download";
  const sanitized = leafName.replace(/[^\w.\-() ]+/g, "_").trim();
  return sanitized || "download";
}
