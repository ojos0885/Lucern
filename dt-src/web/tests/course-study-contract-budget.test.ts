import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import test from "node:test";

// Exercise the actual ESM generator from the CommonJS node-test bundle.
test("study operations cannot borrow the existing budget or an unlisted method", () => {
  const result = execFileSync(process.execPath, ["--input-type=module", "-e", `
    import assert from "node:assert/strict";
    import fs from "node:fs";
    import { createContractBudget } from "./scripts/contract-domains.mjs";
    const count = createContractBudget();
    const root = "/api/courses/{course_id}/study";
    for (let i = 0; i < 665; i++) count("get", "/api/normal/" + i, i % 2 ? "browser" : "admin");
    count("get", root, "browser");
    assert.throws(() => count("get", "/api/normal/665", "browser"), /limit 665/);
    assert.throws(() => count("post", root, "browser"), /Unapproved/);
    assert.throws(() => count("get", root + "/unlisted", "browser"), /Unapproved/);
    assert.throws(() => count("get", root, "internal"), /Unapproved/);
    assert.throws(() => count("put", root, "admin"), /Unapproved/);
    const pilot = createContractBudget();
    for (let i = 0; i < 22; i++) pilot("post", root + "/consult", "browser");
    assert.throws(() => pilot("get", root, "browser"), /22 operations/);
    const schema = JSON.parse(fs.readFileSync("contracts/schema/openapi.json", "utf8"));
    const actual = createContractBudget();
    let registered = 0;
    for (const [url, operations] of Object.entries(schema.paths)) {
      for (const [verb, op] of Object.entries(operations)) {
        if (!op.responses) continue;
        actual(verb, url, op["x-contract-surface"]);
        if (url === root || url.startsWith(root + "/")) registered++;
      }
    }
    assert.equal(registered, 22);
    // Even with the pilot full, a verb change or sibling URL must remain unlisted.
    const pilotPaths = createContractBudget();
    for (const [verb,suffix] of [["get","/progress"],["put","/progress"],["post","/plan/confirm"],["post","/plan/withdraw"]]) {
      pilotPaths(verb,root + suffix,"browser");
    }
    assert.throws(() => pilotPaths("post", root + "/progress", "browser"), /Unapproved/);
    assert.throws(() => pilotPaths("post", root + "/plan", "browser"), /Unapproved/);
    assert.throws(() => pilotPaths("post", root + "/plan/confirm", "admin"), /Unapproved/);
    process.stdout.write("checked");
  `], { encoding: "utf8" });
  assert.equal(result, "checked");
});
