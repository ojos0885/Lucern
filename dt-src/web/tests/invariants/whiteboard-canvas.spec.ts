import fs from "node:fs";
import path from "node:path";
import { expect, it } from "vitest";
import { lectureHeading, lectureQuestionStem } from "@/features/whiteboard/model/lecture-question";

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
