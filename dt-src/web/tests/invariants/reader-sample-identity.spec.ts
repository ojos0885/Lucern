import { describe, expect, it } from "vitest";
import { detectSampleMaterialKind } from "@/components/reading/workspace/sample-material-helpers";

describe("reader sample bindings", () => {
  it.each([
    ["Lucern_Sample_高等数学.pdf", "Lucern_Sample_高等数学"],
    ["Lucern_Sample_Calculus_Quiz.pdf", "极限习题"],
    ["Contemporary_Calculus_Exercises.pdf", "Exercises"],
    ["Kuttler_Linear_Algebra_Chapter_2.pdf", "Matrices"],
    ["Favero_Statistics_Notes.pdf", "Notes"],
    ["chapter.pdf", "【体验包】广义积分"],
    ["exercise.pdf", "[Sample] Practice on derivatives"],
    ["assignment.pdf", "贝叶斯与误报率"],
  ])("does not replace %s with an unrelated packaged lesson", (filename, title) => {
    expect(detectSampleMaterialKind(filename, title)).toBeNull();
  });

  it.each([
    ["Contemporary_Calculus_3_2_Mean_Value_Theorem.pdf", "calculus_mvt", "高等数学 · 拉格朗日中值定理", "Calculus · Mean Value Theorem"],
    ["Kuttler_Linear_Algebra_Ch7_Eigenvalues_Diagonalization.pdf", "linalg_eigen", "线性代数 · 特征值与对角化", "Linear Algebra · Eigenvalues & Diagonalization"],
    ["Favero_Statistics_6_2_Central_Limit_Theorem.pdf", "prob_clt", "概率论 · 中心极限定理", "Probability · Central Limit Theorem"],
    ["Lucern_Sample_Bayesian_Inference.pdf", "stem", "概率直觉与贝叶斯推断", "Probability & Bayesian Inference"],
    ["Lucern_Sample_Causal_Inference.pdf", "humanities", "因果推断与实证思辨", "Causal Inference & Empirical Reasoning"],
    ["Lucern_Sample_Marginal_Decisions.pdf", "business", "边际决策与商业逻辑", "Marginal Decisions & Commercial Logic"],
  ])("recognizes %s after renaming and with title-only annotations", (file, kind, zh, en) => {
    expect(detectSampleMaterialKind(file, "我的笔记")).toBe(kind);
    expect(detectSampleMaterialKind(undefined, "【体验章节】" + zh)).toBe(kind);
    expect(detectSampleMaterialKind(undefined, "[Sample] " + en)).toBe(kind);
  });

  it.each([
    ["Lucern_Sample_Calculus_Lagrange_MVT.pdf", "calculus_mvt"],
    ["Lucern_Sample_Linalg_Eigen_Diag.pdf", "linalg_eigen"],
    ["Lucern_Sample_Prob_CLT.pdf", "prob_clt"],
  ])("keeps the legacy chapter %s available", (file, kind) => {
    expect(detectSampleMaterialKind(file)).toBe(kind);
  });
});
