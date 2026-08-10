import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  isSafeExternalUrl,
  objectValue,
  parseJsonField,
  parseJsonObjectField,
  safeDownloadFilename,
} from "./uiGuards.ts";

describe("ui guards", () => {
  it("extracts only plain object-like records", () => {
    assert.deepEqual(objectValue({ owner: "qa" }), { owner: "qa" });
    assert.equal(objectValue(null), null);
    assert.equal(objectValue("owner"), null);
    assert.equal(objectValue(["owner"]), null);
  });

  it("parses generic JSON fields and reports malformed input", () => {
    assert.deepEqual(parseJsonField("[1,2,3]", "payload"), [1, 2, 3]);
    assert.deepEqual(parseJsonField("", "payload"), {});
    assert.throws(() => parseJsonField("{", "payload"), /payload JSON 格式错误/);
  });

  it("allows only supported external link schemes", () => {
    assert.equal(isSafeExternalUrl("https://github.com/acme/widget/pull/1"), true);
    assert.equal(isSafeExternalUrl("http://gitlab.local/acme/widget/-/merge_requests/1"), true);
    assert.equal(isSafeExternalUrl("local-pr://REPO-001/42"), true);
    assert.equal(isSafeExternalUrl("ftp://example.com/report"), false);
    assert.equal(isSafeExternalUrl("javascript:alert(1)"), false);
    assert.equal(isSafeExternalUrl("data:text/html,<script>alert(1)</script>"), false);
    assert.equal(isSafeExternalUrl("not a url"), false);
  });

  it("sanitizes download filenames to a safe leaf name", () => {
    assert.equal(safeDownloadFilename("../reports/result.html"), "result.html");
    assert.equal(safeDownloadFilename("C:\\tmp\\trace.json"), "trace.json");
    assert.equal(safeDownloadFilename("logs/run:01?.json"), "run_01_.json");
    assert.equal(safeDownloadFilename("   "), "download");
  });

  it("parses JSON object form fields with useful errors", () => {
    assert.deepEqual(parseJsonObjectField("{\"owner\":\"qa\"}", "metadata"), { owner: "qa" });
    assert.throws(() => parseJsonObjectField("[1,2,3]", "metadata"), /metadata must be a JSON object/);
    assert.throws(() => parseJsonObjectField("{", "metadata"), /metadata JSON 格式错误/);
  });
});
