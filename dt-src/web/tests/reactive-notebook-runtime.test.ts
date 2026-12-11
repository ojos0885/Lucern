import assert from "node:assert/strict";
import test from "node:test";
import {
  buildReactiveNotebookFollowupPrompt,
  evaluateReactiveNotebook,
  type ReactiveNotebookPayload,
} from "@/lib/reactive-notebook-runtime";

test("evaluateReactiveNotebook resolves out-of-order DAG cells topologically and generates series", () => {
  const payload: ReactiveNotebookPayload = {
    title: "样本量与置信区间",
    controls: [
      { name: "sigma", label: "σ", min: 1, max: 20, step: 1, initial: 10 },
      { name: "n", label: "n", min: 16, max: 400, step: 4, initial: 100 },
    ],
    cells: [
      // Downstream cell placed BEFORE upstream cell to prove topological sort works!
      {
        id: "ci",
        title: "95% 半宽",
        code: "margin = 1.96 * se",
        outputVar: "margin",
        expr: "1.96 * se",
        series: {
          varName: "x",
          xMin: 16,
          xMax: 400,
          steps: 12,
          expr: "1.96 * sigma / sqrt(x)",
        },
      },
      {
        id: "se",
        title: "标准误",
        code: "se = sigma / sqrt(n)",
        outputVar: "se",
        expr: "sigma / sqrt(n)",
      },
    ],
  };

  const res = evaluateReactiveNotebook(payload, { sigma: 10, n: 100 });
  assert.equal(res.hasCycle, false);
  assert.deepEqual(res.order, ["se", "ci"]);
  assert.ok(Math.abs(res.env.se - 1.0) < 1e-6);
  assert.ok(Math.abs(res.env.margin - 1.96) < 1e-6);
  assert.equal(res.cells[0].seriesPoints.length, 13);

  const prompt = buildReactiveNotebookFollowupPrompt(payload, { sigma: 10, n: 100 }, res, true);
  assert.ok(prompt.includes("sigma=10.00"));
  assert.ok(prompt.includes("margin=1.96"));
});
