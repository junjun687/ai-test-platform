import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  appTypes,
  auditOutcomes,
  ciProviders,
  codeRepositoryProviders,
  codeRepositoryStatuses,
} from "./platformOptions.ts";
import { workerCommandTypes } from "./workerCommands.ts";

function assertUnique(name: string, values: readonly string[]): void {
  assert.equal(new Set(values).size, values.length, `${name} must not contain duplicates`);
}

describe("platform option guards", () => {
  it("keeps finite option lists duplicate-free", () => {
    assertUnique("appTypes", appTypes);
    assertUnique("auditOutcomes", auditOutcomes);
    assertUnique("ciProviders", ciProviders);
    assertUnique("codeRepositoryProviders", codeRepositoryProviders);
    assertUnique("codeRepositoryStatuses", codeRepositoryStatuses);
    assertUnique("workerCommandTypes", workerCommandTypes);
  });

  it("exposes only supported repository providers for writeback-capable workflows", () => {
    assert.deepEqual([...codeRepositoryProviders], ["local", "github", "gitlab"]);
    assert.equal(codeRepositoryProviders.includes("bitbucket" as never), false);
  });

  it("keeps CI providers explicit and separate from repository providers", () => {
    assert.deepEqual([...ciProviders], ["github_actions", "gitlab_ci", "jenkins", "manual"]);
    assert.equal(ciProviders.includes("github" as never), false);
    assert.equal(ciProviders.includes("gitlab" as never), false);
  });

  it("keeps auto-healing and repair workflow commands available in the UI", () => {
    for (const command of [
      "auto_healing",
      "result_governance",
      "repair_suggestion",
      "apply_code_repair",
      "open_code_repair_pr",
      "merge_code_repair",
      "sync_code_repair_statuses",
    ]) {
      assert.equal(workerCommandTypes.includes(command as never), true, `${command} command is missing`);
    }
  });
});
