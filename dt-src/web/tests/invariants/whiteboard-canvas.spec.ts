import fs from "node:fs";
import path from "node:path";
import { expect, it } from "vitest";
import { lectureHeading, lectureQuestionStem, practiceQuestion } from "@/features/whiteboard/model/lecture-question";

it("uses a complete title and preserves the original formula and method constraints", () => {
  const formula = "求极限 $\\lim_{x\\to0}\\frac{\\int_0^x t\\,dt}{x^2}$。";
  expect(lectureHeading(undefined, formula)).toBe("");
  expect(lectureHeading("数列极限 $\\varepsilon$-$N$", formula)).not.toMatch(/[\\${}]/);
  for (const prompt of [
    "先给我第一步思路，别直接给最终答案。",
    "请帮我拆题，先别直接给答案。",
    "请陪我拆题，先别直接给答案。",
    "带我拆解这道题，只给提示。",
    "\n请只给提示，不要告诉我答案。",
  ]) {
    expect(lectureQuestionStem(formula + prompt)).toBe(formula);
  }
  expect(lectureQuestionStem("求极限，不要用洛必达法则。只给提示。")).toBe("求极限，不要用洛必达法则。");
  expect(lectureQuestionStem("Find x. Prove uniqueness. Give me a hint.")).toBe("Find x. Prove uniqueness.");
  expect(lectureQuestionStem("给定 $x=1.25$，先求导，再取极限。")).toBe("给定 $x=1.25$，先求导，再取极限。");
});

it("separates an attempted answer from the original unsolved exercise", () => {
  const expr = "\\lim_{x\\to0}\\frac{x\\sin x}{x^2}";
  const followUp = "那用洛必达可以吗？我试试算出来是不是 1/3？";
  const facts = { sympy_verified: true, computed_values: { kind: "power_limit" }, expressions: [expr] };
  const empty = { sympy_verified: false, computed_values: {}, expressions: [] };
  expect(practiceQuestion(followUp, facts, "参考结果 1/3")).toBe("$" + expr + "$");
  expect(practiceQuestion(followUp, empty, "讨论极限")).toBe("");
  expect(practiceQuestion("那用洛必达求 $" + expr + "$ 呢？", empty)).toBe("$" + expr + "$");
  const exact = "不用洛必达法则，求 $" + expr + "$";
  expect(practiceQuestion(exact + "。我算出来是 1/3。", facts)).toBe(exact);
  expect(practiceQuestion("求 $x\\sin x$ 的导数。", empty)).toBe("求 $x\\sin x$ 的导数。");
  expect(practiceQuestion("判断这个命题是不是正确。", empty)).toBe("判断这个命题是不是正确。");
  expect(practiceQuestion("I got 3/7. Is that right?", empty, "I got 3/7")).toBe("");
});

it("keeps the controls in flow for every inline whiteboard host", () => {
  const dir = path.resolve(process.cwd(), "features/whiteboard/components");
  const hosts = fs.readdirSync(dir)
    .filter((name) => name.endsWith(".tsx"))
    .map((name) => fs.readFileSync(path.join(dir, name), "utf8"))
    .filter((text) => /<Lazy\w*CanvasControlsPill/.test(text));
  expect(hosts.length).toBeGreaterThanOrEqual(2);
  for (const host of hosts) {
    expect(host).toMatch(/positioning="inline"/);
    expect(host).not.toMatch(/sticky bottom-[^>]+>[\s\S]{0,110}<Lazy\w*CanvasControlsPill/);
  }
});
