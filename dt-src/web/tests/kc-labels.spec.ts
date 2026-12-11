import { describe, expect, it } from "vitest";
import { formatReadableKcLabel } from "@/lib/kc-labels";

const dict: Record<string, string> = {
  "kc.paperAspect.contribution": "论文 · 核心贡献",
  "kc.paperAspect.critique": "论文 · 假设与局限",
  "kc.paperAspect.context": "论文 · 研究脉络",
  "kc.paperAspect.figure": "论文 · 图表证据",
  "kc.paperAspect.generic": "论文精读",
  "kc.lecturePoint": "精讲要点",
  "sample.prob.bayesian_updating": "贝叶斯更新",
};

const t = (key: string) => dict[key] ?? key;

describe("formatReadableKcLabel", () => {
  it("never leaks raw colon-delimited paper:<hex>:<aspect> machine keys", () => {
    expect(formatReadableKcLabel("paper:4aa8935dfacaf6ae:contribution", t)).toBe("论文 · 核心贡献");
    expect(formatReadableKcLabel("paper:4aa8935dfacaf6ae:figure", t)).toBe("论文 · 图表证据");
    expect(formatReadableKcLabel("paper:4aa8935dfacaf6ae:critique", t)).toBe("论文 · 假设与局限");
    expect(formatReadableKcLabel("paper:4aa8935dfacaf6ae:custom_axis", t)).toBe("论文精读 · Custom Axis");
  });

  it("humanizes lecture.llm.<idx> and preserves already-readable labels", () => {
    expect(formatReadableKcLabel("lecture.llm.0", t)).toBe("精讲要点 1");
    expect(formatReadableKcLabel("FlashAttention2 · 核心贡献", t)).toBe("FlashAttention2 · 核心贡献");
    expect(formatReadableKcLabel("线性结构与二分查找", t)).toBe("线性结构与二分查找");
    expect(formatReadableKcLabel("sample.prob.bayesian_updating", t)).toBe("贝叶斯更新");
  });
});
