import fs from "node:fs";
import path from "node:path";
import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

import KnowledgeSheetWorkbench from "@/features/knowledge-sheet/KnowledgeSheetWorkbench";
import { InlineMathFormula } from "@/features/knowledge-sheet/InlineMathFormula";
import {
  ChronoCausalLaneView,
  extractChronoYears,
  formatChronoYear,
  timelineColumns,
} from "@/features/knowledge-sheet/ChronoCausalLaneView";
import { computePathwaySugiyamaLayout } from "@/features/knowledge-sheet/pathwayLayout";
import type { KnowledgeSheetDeck, KnowledgeSheetPage, SheetEdge, SheetNode } from "@/features/knowledge-sheet/types";
import { clearClientCache } from "@/lib/client-cache";

const ZH_LOCALE = JSON.parse(
  fs.readFileSync(path.resolve(process.cwd(), "locales/zh/app.json"), "utf8"),
) as Record<string, string>;
const EN_LOCALE = JSON.parse(
  fs.readFileSync(path.resolve(process.cwd(), "locales/en/app.json"), "utf8"),
) as Record<string, string>;

let activeLang: "zh" | "en" = "zh";

function translateKey(key: string, opts?: Record<string, unknown>): string {
  const dict = activeLang === "en" ? EN_LOCALE : ZH_LOCALE;
  let text = dict[key] ?? (opts && typeof opts.defaultValue === "string" ? opts.defaultValue : key);
  if (opts) {
    for (const [k, v] of Object.entries(opts)) {
      if (k === "defaultValue") continue;
      text = text.replaceAll(`{{${k}}}`, String(v));
    }
  }
  return text;
}

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/learning/reading/ws_stress/sessions/sess_stress",
  useSearchParams: () => new URLSearchParams("dt_workspace=ws_stress"),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: translateKey,
    i18n: { language: activeLang },
  }),
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div>{content}</div>,
}));

/**
 * Full-curriculum 9-subject × 6-archetype scientifically audited stress deck.
 * Every formula, stoichiometry, physical sign, historical year, statute,
 * algorithm bound, economic model, and literary quotation is factually verified.
 */
function buildAllSubjectStressDeck(): KnowledgeSheetDeck {
  return {
    schemaVersion: "1.0.0",
    deckId: "ksd_cross_subject_stress_v1",
    title: "全门类学科压力测试图集（9大学科 × 6大认知原型）",
    subtitle: "含 $\\ce{Fe^{2+}}$ 价态、$\\nabla \\times \\mathbf{E}$ 电磁、$O(n\\log n)$ 算法与 BCE/CE 历史",
    subjectId: "general",
    language: "zh",
    sources: [{ materialId: "rm_stress_main", role: "textbook", title: "全门类学科讲义", unitCount: 90 }],
    pages: [
      // 1. Mathematics (Calculus & Probability) — axiom_derivation
      {
        pageId: "pg_math_axiom",
        pageOrder: 0,
        title: "微积分基本定理 $\\int_a^b f(x)\\,dx$ 双向推导",
        primaryArchetype: "axiom_derivation",
        aspectTarget: "a4_landscape",
        pageSpan: [1, 10],
        coreThesis: "定积分与原函数通过牛顿-莱布尼茨公式双向联通，概率方差满足 $\\Var(X)=\\E[X^2]-(\\E[X])^2$。",
        layoutConfig: {
          direction: "BIDIRECTIONAL_Y",
          centerAxiomNodeId: "ax_ftc_center",
          upwardAxisLabel: "前置定理",
          downwardAxisLabel: "核心推论",
        },
        nodes: [
          { id: "ax_root", parentId: null, orderIndex: 0, tier: "root", zoomLevel: "L1", title: "微积分基本定理" },
          // Bare container pillar with empty `slots: {}` must never force fallback to BraceTaxonomyView!
          { id: "ax_pillar_empty", parentId: "ax_root", orderIndex: 0, tier: "pillar", zoomLevel: "L1", title: "微积分双向推导", slots: {} },
          {
            id: "ax_up1",
            parentId: "ax_root",
            orderIndex: 1,
            tier: "law",
            zoomLevel: "L2",
            axisPosition: "up_1",
            title: "积分中值定理与连续性 $f \\in C[a,b]$",
            formulas: [{ id: "f_mvt", latex: "\\int_a^b f(x)\\,dx = f(\\xi)(b-a)", isCoreLaw: false, clozeable: true }],
            slots: { features: ["闭区间连续函数必可积且必达最值"] },
          },
          {
            id: "ax_ftc_center",
            parentId: "ax_root",
            orderIndex: 2,
            tier: "axiom",
            zoomLevel: "L1",
            axisPosition: "center",
            title: "牛顿-莱布尼茨公式（FTC）",
            formulas: [
              { id: "f_ftc_core", latex: "\\int_a^b f(x)\\,dx = F(b) - F(a)", isCoreLaw: true, clozeable: true },
              { id: "f_var_prob", latex: "\\Var(X) = \\E[X^2] - (\\E[X])^2", isCoreLaw: false, label: "概率方差恒等式 $\\Var(X)$", note: "样本方差分母为 $N-1$" },
            ],
            redline: { label: "前提红线", text: "$f$ 须在 $[a,b]$ 连续且 $F'(x)=f(x)$；若被积函数有无穷间断点必须改按瑕积分处理。", clozeable: true },
          },
          {
            id: "ax_dn1",
            parentId: "ax_root",
            orderIndex: 3,
            tier: "corollary",
            zoomLevel: "L1",
            axisPosition: "down_1",
            title: "分部积分与贝叶斯推论 $P(A\\mid B)$",
            formulas: [
              { id: "f_ibp", latex: "\\int u\\,dv = uv - \\int v\\,du", isCoreLaw: false, clozeable: true },
              { id: "f_bayes", latex: "P(A\\mid B) = \\frac{P(B\\mid A)P(A)}{P(B)}", isCoreLaw: false, note: "$P(B)>0$" },
            ],
            microExample: {
              title: "微积分验算 $\\int_0^1 x^2\\,dx$",
              stem: "求定积分 $\\int_0^1 x^2\\,dx$ 的精确值。",
              solutionSteps: ["取原函数 $F(x)=x^3/3$", "代入上下限得 $1/3 - 0 = 1/3$"],
              keyResultLatex: "\\int_0^1 x^2\\,dx = \\frac{1}{3}",
              sympyVerified: "verified",
            },
          },
        ],
        edges: [
          { id: "ea_up", source: "ax_ftc_center", target: "ax_up1", kind: "derives_up", conditionLabel: "$f$ 在 $[a,b]$ 连续" },
          { id: "ea_dn", source: "ax_ftc_center", target: "ax_dn1", kind: "derives_down", conditionLabel: "乘积求导逆运算", clozeable: true },
        ],
        footerModule: {
          kind: "method_summary",
          title: "高数易错速记 $f \\in C[a,b]$",
          items: [{ index: 1, text: "换元积分务必同步更换上下限；样本方差无偏估计自由度为 $N-1$。" }],
        },
      },

      // 2. Chemistry (Redox + Reversible Complexation + 8-node cyclic stress) — pathway_web
      {
        pageId: "pg_chem_pathway",
        pageOrder: 1,
        title: "铁三角价态转化与络合平衡路径网 $\\ce{Fe^{2+}/Fe^{3+}}$",
        primaryArchetype: "pathway_web",
        aspectTarget: "a4_landscape",
        pageSpan: [11, 20],
        layoutConfig: { direction: "LR", elkAlgorithm: "layered" },
        nodes: [
          { id: "pw_root", parentId: null, orderIndex: 0, tier: "root", zoomLevel: "L1", title: "铁三角价态转化与络合平衡路径网" },
          { id: "sp_fe", parentId: "pw_root", orderIndex: 1, tier: "species", zoomLevel: "L1", title: "$\\ce{Fe}$ 单质（0 价）", slots: { features: ["具还原性：遇弱氧化剂呈 +2 价，遇强氧化剂呈 +3 价"] } },
          { id: "sp_fe2", parentId: "pw_root", orderIndex: 2, tier: "species", zoomLevel: "L1", title: "$\\ce{Fe^{2+}}$（浅绿色）", formulas: [{ id: "f_fe_h", latex: "\\ce{Fe + 2H+ -> Fe^{2+} + H2 ^}", isCoreLaw: false }] },
          { id: "sp_fe3", parentId: "pw_root", orderIndex: 3, tier: "species", zoomLevel: "L1", title: "$\\ce{Fe^{3+}}$（棕黄色）", formulas: [{ id: "f_fe2_cl2", latex: "\\ce{2Fe^{2+} + Cl2 -> 2Fe^{3+} + 2Cl-}", isCoreLaw: true, clozeable: true }] },
          { id: "sp_scn", parentId: "pw_root", orderIndex: 4, tier: "species", zoomLevel: "L1", title: "$\\ce{[Fe(SCN)]^{2+}}$（血红色）", formulas: [{ id: "f_fe_scn", latex: "\\ce{Fe^{3+} + SCN- <=> [Fe(SCN)]^{2+}}", isCoreLaw: false }] },
          { id: "sp_oh2", parentId: "pw_root", orderIndex: 5, tier: "species", zoomLevel: "L2", title: "$\\ce{Fe(OH)2}$（白色沉淀）", slots: { features: ["空气中迅速变灰绿最终成红褐色"] } },
          { id: "sp_oh3", parentId: "pw_root", orderIndex: 6, tier: "species", zoomLevel: "L2", title: "$\\ce{Fe(OH)3}$（红褐色沉淀）", formulas: [{ id: "f_oh_ox", latex: "\\ce{4Fe(OH)2 + O2 + 2H2O -> 4Fe(OH)3}", isCoreLaw: false }] },
          { id: "sp_oxide", parentId: "pw_root", orderIndex: 7, tier: "species", zoomLevel: "L2", title: "$\\ce{Fe2O3}$（红棕色）", slots: { features: ["高温 CO 还原可得单质铁"] } },
          { id: "sp_nh3", parentId: "pw_root", orderIndex: 8, tier: "species", zoomLevel: "L3", title: "哈伯合成氨平衡", formulas: [{ id: "f_haber", latex: "\\ce{N2(g) + 3H2(g) <=> 2NH3(g)},\\ \\Delta H^\\circ = \\pu{-92.4 kJ/mol}", isCoreLaw: false }] },
        ],
        edges: [
          { id: "e_fe_fe2", source: "sp_fe", target: "sp_fe2", kind: "transforms", conditionLabel: "非氧化性稀酸 $\\ce{H+}$", clozeable: true },
          // Intentionally test frontend defensive guard: even if legacy data had bidirectional=true on Cl2,
          // explicit opposite edge e_fe3_fe2 MUST suppress marker-start so Cl2 NEVER draws a double arrow!
          { id: "e_fe2_fe3_cl2", source: "sp_fe2", target: "sp_fe3", kind: "transforms", conditionLabel: "$\\ce{Cl2}$ 氧化", bidirectional: true },
          { id: "e_fe3_fe2", source: "sp_fe3", target: "sp_fe2", kind: "cross_link", conditionLabel: "$\\ce{Fe}$ 粉还原" },
          { id: "e_fe_fe3", source: "sp_fe", target: "sp_fe3", kind: "transforms", conditionLabel: "$\\ce{Cl2},\\Delta$" },
          { id: "e_fe3_fe", source: "sp_fe3", target: "sp_fe", kind: "cross_link", conditionLabel: "过量 $\\ce{Zn}$" },
          // Genuine reversible complexation equilibrium with NO separate opposite edge -> MUST render double arrow!
          { id: "e_fe3_scn_eq", source: "sp_fe3", target: "sp_scn", kind: "transforms", conditionLabel: "$\\ce{SCN-}$ 可逆络合", bidirectional: true },
          { id: "e_fe2_oh2", source: "sp_fe2", target: "sp_oh2", kind: "transforms", conditionLabel: "$\\ce{OH-}$" },
          { id: "e_oh2_oh3", source: "sp_oh2", target: "sp_oh3", kind: "transforms", conditionLabel: "$\\ce{O2 + H2O}$" },
          { id: "e_oh3_ox", source: "sp_oh3", target: "sp_oxide", kind: "transforms", conditionLabel: "受热分解 $\\Delta$" },
          { id: "e_ox_fe", source: "sp_oxide", target: "sp_fe", kind: "cross_link", conditionLabel: "$\\ce{CO}$ 高温还原" },
          // Self-loop stress test (dynamic equilibrium)
          { id: "e_nh3_self", source: "sp_nh3", target: "sp_nh3", kind: "cross_link", conditionLabel: "动态平衡 $v_{\\text{正}} = v_{\\text{逆}}$" },
        ],
      },

      // 3. Computer Science & Physics — 7-column × 8-row heavy contrast_matrix stress
      {
        pageId: "pg_cs_matrix",
        pageOrder: 2,
        title: "经典算法复杂度与稳定性对照矩阵 $O(n\\log n)$",
        primaryArchetype: "contrast_matrix",
        aspectTarget: "a4_landscape",
        pageSpan: [21, 32],
        nodes: [
          { id: "cm_root", parentId: null, orderIndex: 0, tier: "root", zoomLevel: "L1", title: "算法复杂度矩阵" },
          { id: "cm_qsort", parentId: "cm_root", orderIndex: 1, tier: "concept", zoomLevel: "L1", title: "快速排序 Quicksort", fsrsMetrics: { heatTier: "critical", avgRetrievability: 0.42 } },
          { id: "cm_msort", parentId: "cm_root", orderIndex: 2, tier: "concept", zoomLevel: "L1", title: "归并排序 Mergesort", fsrsMetrics: { heatTier: "mastered", avgRetrievability: 0.96 } },
        ],
        edges: [],
        contrastMatrix: {
          groups: [
            {
              groupId: "grp_algo_7col",
              title: "排序与检索核心对照（含 $O(n\\log n)$ 比较下界）",
              subtitle: "基于比较的排序最坏下界为 $\\Omega(n\\log n)$",
              columns: [
                { key: "avg", label: "平均时间 $T_{\\text{avg}}$", isClozeTarget: true },
                { key: "best", label: "最好时间", isClozeTarget: false },
                { key: "worst", label: "最坏时间", isClozeTarget: true },
                { key: "space", label: "辅助空间", isClozeTarget: true },
                { key: "stable", label: "稳定性", isClozeTarget: true },
                { key: "scene", label: "典型工程场景", isClozeTarget: false },
                { key: "redline", label: "易错红线", isClozeTarget: true, isRedlineColumn: true },
              ],
              rows: [
                { rowId: "r1", nodeId: "cm_qsort", itemLabel: "快速排序", zoomLevel: "L1", cells: { avg: "$O(n\\log n)$", best: "$O(n\\log n)$", worst: "$O(n^2)$", space: "$O(\\log n)$ 栈（最坏 $O(n)$）", stable: "不稳定", scene: "内存原地排序、L-1 cache 友好", redline: "有序输入选首元素作枢轴退化至 $O(n^2)$" }, cellTones: { worst: "high", stable: "low" } },
                { rowId: "r2", nodeId: "cm_msort", itemLabel: "归并排序", zoomLevel: "L1", cells: { avg: "$O(n\\log n)$", best: "$O(n\\log n)$", worst: "$O(n\\log n)$", space: "$O(n)$", stable: "稳定", scene: "链表排序与外部磁盘归并", redline: "需额外 $O(n)$ 辅助数组" }, cellTones: { stable: "neutral" } },
                { rowId: "r3", itemLabel: "堆排序 Heapsort", zoomLevel: "L1", cells: { avg: "$O(n\\log n)$", best: "$O(n\\log n)$", worst: "$O(n\\log n)$", space: "$O(1)$", stable: "不稳定", scene: "Top-K 流式优先队列", redline: "建堆为 $O(n)$ 而非 $O(n\\log n)$" } },
                { rowId: "r4", itemLabel: "Timsort", zoomLevel: "L2", cells: { avg: "$O(n\\log n)$", best: "$O(n)$", worst: "$O(n\\log n)$", space: "$O(n)$", stable: "稳定", scene: "Python / Java 对象排序默认引擎", redline: "依赖自然有序片段（runs）" } },
                { rowId: "r5", itemLabel: "计数排序", zoomLevel: "L2", cells: { avg: "$O(n+k)$", best: "$O(n+k)$", worst: "$O(n+k)$", space: "$O(n+k)$", stable: "稳定", scene: "小值域非负整数频次统计", redline: "值域 $k \\gg n$ 时空间爆炸" } },
                { rowId: "r6", itemLabel: "基数排序 LSD", zoomLevel: "L2", cells: { avg: "$O(d(n+k))$", best: "$O(d(n+k))$", worst: "$O(d(n+k))$", space: "$O(n+k)$", stable: "稳定", scene: "定长整数/字符串多关键字排序", redline: "低位优先每轮子排序必须稳定" } },
                { rowId: "r7", itemLabel: "插入排序", zoomLevel: "L3", cells: { avg: "$O(n^2)$", best: "$O(n)$", worst: "$O(n^2)$", space: "$O(1)$", stable: "稳定", scene: "近乎有序序列与 $n \\le 32$ 子数组", redline: "逆序对数决定实际交换次数" } },
                { rowId: "r8", itemLabel: "二分查找", zoomLevel: "L1", cells: { avg: "$O(\\log n)$", best: "$O(1)$", worst: "$O(\\log n)$", space: "$O(1)$", stable: "只读", scene: "单调数组/答案二分判定", redline: "防整型溢出须写 $\\text{mid} = l + \\lfloor(r-l)/2\\rfloor$" } },
              ],
            },
          ],
        },
      },

      // 4. Medicine + Law — 5-leaf 3-level wide decision_router stress
      {
        pageId: "pg_med_law_decision",
        pageOrder: 3,
        title: "临床急诊分诊与《民法典》违约审查决策树",
        primaryArchetype: "decision_router",
        aspectTarget: "a4_landscape",
        pageSpan: [33, 46],
        layoutConfig: { direction: "TB", maxDepth: 4 },
        nodes: [
          { id: "dr_root", parentId: null, orderIndex: 0, tier: "root", zoomLevel: "L1", title: "临床急诊分诊与民法典违约审查" },
          { id: "d_ecg", parentId: "dr_root", orderIndex: 1, tier: "decision", zoomLevel: "L1", title: "急性胸痛：12导联心电图 ST 段抬高？", conditionBadge: { lines: ["相邻两导联 ST 抬高 ≥ 1 mm"], clozeable: true } },
          { id: "d_stemi", parentId: "d_ecg", orderIndex: 2, tier: "concept", zoomLevel: "L1", title: "疑似 STEMI：启动急诊再灌注", slots: { features: ["目标门-球时间 ≤ 90 min（PCI）"] } },
          { id: "d_ctni", parentId: "d_ecg", orderIndex: 3, tier: "decision", zoomLevel: "L1", title: "高敏肌钙蛋白 hs-cTn 动态升高？", conditionBadge: { lines: ["0h/1h 动态变化超过第99百分位"] } },
          { id: "d_nstemi", parentId: "d_ctni", orderIndex: 4, tier: "concept", zoomLevel: "L1", title: "NSTEMI：抗栓与危险分层介入" },
          { id: "d_ddimer", parentId: "d_ctni", orderIndex: 5, tier: "decision", zoomLevel: "L2", title: "警惕主动脉夹层 / 肺栓塞高危征象？" },
          { id: "d_pe", parentId: "d_ddimer", orderIndex: 6, tier: "concept", zoomLevel: "L2", title: "肺栓塞高危 → 肺动脉 CTA" },
          { id: "d_ad", parentId: "d_ddimer", orderIndex: 7, tier: "concept", zoomLevel: "L2", title: "撕裂样胸背痛 / 压差 > 20 mmHg → 主动脉 CTA" },
          { id: "d_low", parentId: "d_ddimer", orderIndex: 8, tier: "concept", zoomLevel: "L2", title: "低危胸壁/消化道病因门诊随访" },
          { id: "d_law_entry", parentId: "dr_root", orderIndex: 9, tier: "decision", zoomLevel: "L1", title: "《民法典》第590条：不可抗力是否发生于迟延履行后？", conditionBadge: { lines: ["比较发生时间：按期履行期间 vs 迟延履行后"] } },
          { id: "d_law_no", parentId: "d_law_entry", orderIndex: 10, tier: "concept", zoomLevel: "L1", title: "迟延履行后发生：不免除违约责任", slots: { features: ["依据《民法典》第577条、第584条与第590条第2款"] } },
          { id: "d_law_yes", parentId: "d_law_entry", orderIndex: 11, tier: "concept", zoomLevel: "L1", title: "按期履行中发生且及时通知：部分或全部免责" },
        ],
        edges: [
          { id: "ed1", source: "d_ecg", target: "d_stemi", kind: "decision_yes", conditionLabel: "是（ST 抬高）", clozeable: true },
          { id: "ed2", source: "d_ecg", target: "d_ctni", kind: "decision_no", conditionLabel: "否（无 ST 抬高）" },
          { id: "ed3", source: "d_ctni", target: "d_nstemi", kind: "decision_yes", conditionLabel: "hs-cTn 阳性" },
          { id: "ed4", source: "d_ctni", target: "d_ddimer", kind: "decision_no", conditionLabel: "hs-cTn 阴性" },
          { id: "ed5", source: "d_ddimer", target: "d_pe", kind: "decision_branch", conditionLabel: "Wells 高分 / D-dimer 升" },
          { id: "ed6", source: "d_ddimer", target: "d_ad", kind: "decision_branch", conditionLabel: "撕裂痛 + 双臂压差" },
          { id: "ed7", source: "d_ddimer", target: "d_low", kind: "decision_no", conditionLabel: "低危可复现压痛" },
          { id: "ed_l1", source: "d_law_entry", target: "d_law_no", kind: "decision_yes", conditionLabel: "是（迟延履行后发生）" },
          { id: "ed_l2", source: "d_law_entry", target: "d_law_yes", kind: "decision_no", conditionLabel: "否（未迟延且已通知）" },
        ],
      },

      // 5. History & Politics — 7-epoch BCE -> CE multi-lane chrono_causal_lane stress
      {
        pageId: "pg_history_chrono",
        pageOrder: 4,
        title: "中外政治与宪政制度演进史（公元前221年–1945年）",
        primaryArchetype: "chrono_causal_lane",
        aspectTarget: "a4_landscape",
        pageSpan: [47, 62],
        layoutConfig: {
          direction: "LR",
          lanes: [
            { laneId: "lane_ea", label: "东亚制度演进", timeMarker: "公元前221年–1911年" },
            { laneId: "lane_eu", label: "欧洲与国际宪政", timeMarker: "49 BCE–1945年" },
          ],
        },
        nodes: [
          { id: "hc_root", parentId: null, orderIndex: 0, tier: "root", zoomLevel: "L1", title: "中外政治与宪政制度演进史" },
          { id: "hm_qin", parentId: "hc_root", orderIndex: 1, tier: "milestone", laneId: "lane_ea", zoomLevel: "L1", title: "秦统一六国与郡县制", subtitle: "公元前221年", slots: { features: ["废分封立郡县，度量衡与文字统一；《民法典》第577条属现代法典不计入年份"] } },
          { id: "hm_tang", parentId: "hc_root", orderIndex: 2, tier: "milestone", laneId: "lane_ea", zoomLevel: "L1", title: "唐朝建立与三省六部制", subtitle: "公元618年", slots: { features: ["中书草拟、门下审核、尚书执行，历时长达300年间持续演进"] } },
          { id: "hm_1911", parentId: "hc_root", orderIndex: 3, tier: "milestone", laneId: "lane_ea", zoomLevel: "L1", title: "辛亥革命与共和肇始", subtitle: "1911年", slots: { features: ["终结两千余年君主专制"] } },
          { id: "hm_caesar", parentId: "hc_root", orderIndex: 4, tier: "milestone", laneId: "lane_eu", zoomLevel: "L1", title: "凯撒渡过卢比孔河", subtitle: "49 BCE", slots: { features: ["罗马共和制危机的转折点"] } },
          { id: "hm_rome", parentId: "hc_root", orderIndex: 5, tier: "milestone", laneId: "lane_eu", zoomLevel: "L1", title: "西罗马帝国灭亡", subtitle: "476 CE", slots: { features: ["西欧迈入中世纪多元封建格局"] } },
          { id: "hm_magna", parentId: "hc_root", orderIndex: 6, tier: "milestone", laneId: "lane_eu", zoomLevel: "L1", title: "英格兰《大宪章》", subtitle: "1215年", slots: { features: ["王在法下、无同意不征税原则"] } },
          { id: "hm_rights", parentId: "hc_root", orderIndex: 7, tier: "milestone", laneId: "lane_eu", zoomLevel: "L2", title: "英国《权利法案》", subtitle: "1689年", slots: { features: ["确立议会主权与君主立宪框架"] } },
          { id: "hm_un", parentId: "hc_root", orderIndex: 8, tier: "milestone", laneId: "lane_eu", zoomLevel: "L1", title: "《联合国宪章》签署", subtitle: "1945年", slots: { features: ["确立主权平等与集体安全秩序"] } },
        ],
        edges: [
          { id: "eh1", source: "hm_qin", target: "hm_tang", kind: "causal_next", conditionLabel: "中央集权官僚化" },
          { id: "eh2", source: "hm_tang", target: "hm_1911", kind: "causal_next", conditionLabel: "近代转型" },
          { id: "eh3", source: "hm_caesar", target: "hm_rome", kind: "causal_next", conditionLabel: "帝制兴衰" },
          { id: "eh4", source: "hm_rome", target: "hm_magna", kind: "causal_next", conditionLabel: "封建契约限权" },
          { id: "eh5", source: "hm_magna", target: "hm_rights", kind: "causal_next", conditionLabel: "议会主权演进" },
          { id: "eh6", source: "hm_rights", target: "hm_un", kind: "causal_next", conditionLabel: "国际人权法化" },
        ],
      },

      // 6. Physics + Economics + Biology + Literature — deep Level-3/4 brace_taxonomy with extreme equations & currency
      {
        pageId: "pg_multi_brace",
        pageOrder: 5,
        title: "物理电磁、经济金融与古典诗词全景 $\\nabla \\times \\mathbf{E}$",
        primaryArchetype: "brace_taxonomy",
        aspectTarget: "a4_landscape",
        pageSpan: [63, 90],
        layoutConfig: { direction: "LR", rootOrientation: "vertical_rl", maxDepth: 4 },
        nodes: [
          { id: "br_root", parentId: null, orderIndex: 0, tier: "root", zoomLevel: "L1", title: "跨学科核心全景" },
          { id: "br_p_phys", parentId: "br_root", orderIndex: 0, tier: "pillar", zoomLevel: "L1", title: "电磁学与热力学 $\\mathbf{E},\\mathbf{B}$" },
          {
            id: "br_c_maxwell",
            parentId: "br_p_phys",
            orderIndex: 0,
            tier: "concept",
            zoomLevel: "L1",
            title: "麦克斯韦方程组 $\\nabla \\times \\mathbf{E}$",
            subtitle: "真空光速 $c = 1/\\sqrt{\\mu_0\\varepsilon_0}$",
            formulas: [
              { id: "f_max1", latex: "\\nabla \\cdot \\mathbf{E} = \\frac{\\rho}{\\varepsilon_0},\\quad \\nabla \\cdot \\mathbf{B} = 0", isCoreLaw: true },
              { id: "f_max2", latex: "\\nabla \\times \\mathbf{E} = -\\frac{\\partial \\mathbf{B}}{\\partial t},\\quad \\nabla \\times \\mathbf{B} = \\mu_0\\mathbf{J} + \\mu_0\\varepsilon_0\\frac{\\partial \\mathbf{E}}{\\partial t}", isCoreLaw: true },
            ],
          },
          // Deep Level-3 brace node with long label (> 3 chars) to stress .ks-depth-3 label-col width & wrapping!
          { id: "br_l3_thermo", parentId: "br_c_maxwell", orderIndex: 0, tier: "law", zoomLevel: "L2", title: "热力学定律与卡诺效率" },
          {
            id: "br_l4_first",
            parentId: "br_l3_thermo",
            orderIndex: 0,
            tier: "corollary",
            zoomLevel: "L2",
            title: "第一定律 $\\Delta U$",
            formulas: [{ id: "f_td1", latex: "\\Delta U = Q - W\\ (W:\\ \\text{系统对外做功})", isCoreLaw: false }],
          },
          {
            id: "br_l4_carnot",
            parentId: "br_l3_thermo",
            orderIndex: 1,
            tier: "corollary",
            zoomLevel: "L2",
            title: "卡诺效率 $\\eta_{\\max}$",
            formulas: [{ id: "f_td2", latex: "\\eta_{\\max} = 1 - \\frac{T_C}{T_H}", isCoreLaw: false }],
          },
          { id: "br_p_econ", parentId: "br_root", orderIndex: 1, tier: "pillar", zoomLevel: "L1", title: "经济学与金融期权定价" },
          {
            id: "br_c_bs",
            parentId: "br_p_econ",
            orderIndex: 0,
            tier: "concept",
            zoomLevel: "L1",
            title: "Black-Scholes 与货币预算约束",
            formulas: [
              {
                id: "f_bs_wide",
                latex: "C(S,t) = S N(d_1) - K e^{-r(T-t)} N(d_2),\\quad d_1 = \\frac{\\ln(S/K) + (r + \\sigma^2/2)(T-t)}{\\sigma\\sqrt{T-t}},\\quad d_2 = d_1 - \\sigma\\sqrt{T-t}",
                isCoreLaw: true,
              },
            ],
            slots: {
              features: [
                "最低工资设定在 $15/hr，CPI 消费篮子从 $10,000 升至 $15,000。",
                "宏观支出法恒等式 $Y = C + I + G + (X - M)$，名义 GDP 示例 ¥100万亿、英镑计价 £200。",
              ],
            },
          },
          { id: "br_p_lit", parentId: "br_root", orderIndex: 2, tier: "pillar", zoomLevel: "L1", title: "生物学代谢与古典诗词" },
          {
            id: "br_c_lit",
            parentId: "br_p_lit",
            orderIndex: 0,
            tier: "concept",
            zoomLevel: "L1",
            title: "杜甫《登高》与细胞呼吸对比记忆",
            slots: {
              features: [
                "杜甫《登高》（767年七律）：“无边落木萧萧下，不尽长江滚滚来”——颔联颈联工整对仗。",
                "苏轼《念奴娇·赤壁怀古》（1082年）：“大江东去，浪淘尽，千古风流人物”。",
                "真核细胞有氧呼吸每分子葡萄糖约产 30–32 ATP，无氧糖酵解净产 2 ATP。",
              ],
            },
          },
        ],
        edges: [],
      },
    ],
    userOverrides: { version: 1, nodes: {}, detachedOverrides: [] },
  };
}

describe("Knowledge Sheet Cross-Subject Stress & Scientific Accuracy", () => {
  beforeEach(() => {
    activeLang = "zh";
    vi.clearAllMocks();
    clearClientCache();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("extracts BCE/CE historical dates accurately while rejecting cross-subject non-date numbers", () => {
    // Valid BCE / CE dates & Chinese BCE ranges
    expect(extractChronoYears("公元前221年 秦统一六国")).toEqual([-221]);
    expect(extractChronoYears("公元前221—206年 秦朝")).toEqual([-221, -206]);
    expect(extractChronoYears("前221–前206年")).toEqual([-221, -206]);
    expect(extractChronoYears("公元前202—公元8年 西汉")).toEqual([-202, 8]);
    expect(extractChronoYears("49 BCE Crossing the Rubicon")).toEqual([-49]);
    expect(extractChronoYears("221–206 BCE")).toEqual([-221, -206]);
    expect(extractChronoYears("476 CE Fall of Rome")).toEqual([476]);
    expect(extractChronoYears("AD 476")).toEqual([476]);
    expect(extractChronoYears("公元25年 东汉建立")).toEqual([25]);
    expect(extractChronoYears("１８６５年")).toEqual([1865]);
    expect(extractChronoYears("1687–1905")).toEqual([1687, 1905]);
    // Real English historical titles/prose must NEVER be rejected by `ip`/`port` substrings or lowercase article `a`
    expect(extractChronoYears("Dictatorship 1933 crisis")).toEqual([1933]);
    expect(extractChronoYears("Report 1945 & In 1945 a new charter began")).toEqual([1945, 1945]);

    // Cross-subject non-date numbers MUST NEVER be misread as historical years
    expect(extractChronoYears("《民法典》第577条与第1079条")).toEqual([]);
    expect(extractChronoYears("Law: Article 1079, Section 1983, Clause 1001, Rule 1042")).toEqual([]);
    expect(extractChronoYears("Physics: 273 K, 500 nm, 1013 hPa, 3000 K, 1000 eV, 1200 A")).toEqual([]);
    expect(extractChronoYears("Chemistry: 450 ℃, 200 atm, 1000 mL")).toEqual([]);
    expect(extractChronoYears("Biology/Med: 305 kJ, 500 mg, 1200 kcal, 2000 bp")).toEqual([]);
    expect(extractChronoYears("CS: HTTP 404, TCP 1024, SHA-256, RSA-2048, RFC 1918, port 8080, 1920x1080, 1080p, 1024-bit")).toEqual([]);
    expect(extractChronoYears("Economics: CPI 125, $1500, ¥2000, 1500元, 1500 USD, 1200 CNY")).toEqual([]);
    expect(extractChronoYears("长达300年间、200年前、1000余年、持续1000年、前100名")).toEqual([]);

    // BCE -> CE interval math has no year 0 (-1 to +1 is 1 year; +1 to +2 is 1 year -> equal intervals!)
    const mk = (id: string, subtitle: string): SheetNode => ({
      id,
      parentId: "r",
      orderIndex: 0,
      tier: "milestone",
      zoomLevel: "L1",
      title: id,
      subtitle,
    });
    const noYearZero = timelineColumns(
      [{ laneId: "l", label: "l" }],
      new Map([["l", [mk("a", "1 BCE"), mk("b", "1 CE"), mk("c", "2 CE")]]]),
    );
    expect(noYearZero.ticks).toEqual([-1, 1, 2]);
    expect(noYearZero.uneven).toBe(false);

    // Formatters in ZH and EN never show raw "-221"
    activeLang = "zh";
    expect(formatChronoYear(-221, translateKey)).toBe("公元前221年");
    expect(formatChronoYear(1687, translateKey)).toBe("1687");
    activeLang = "en";
    expect(formatChronoYear(-221, translateKey)).toBe("221 BCE");
    expect(formatChronoYear(1687, translateKey)).toBe("1687");
  });

  it("renders all 9 subjects × 6 archetypes with zero KaTeX errors, zero raw LaTeX leaks, accurate currency, and accurate arrow semantics", () => {
    const stressDeck = buildAllSubjectStressDeck();
    const { container } = render(
      <KnowledgeSheetWorkbench materialId="rm_stress_main" initialDeck={stressDeck} />,
    );

    // Helper: assert zero KaTeX errors and zero leaked LaTeX `$...$` (excluding real Economics currency "$15/hr", "$10,000", "$15,000")
    const assertCleanMathAndNoKatexErrors = (label: string) => {
      const katexErrors = container.querySelectorAll(".katex-error");
      expect(katexErrors.length, `[${label}] unexpected .katex-error`).toBe(0);
      const rawText = (container.textContent ?? "").replace(/\$15\/hr|\$10,000|\$15,000/g, "CURRENCY");
      expect(rawText, `[${label}] leaked raw $...$ LaTeX`).not.toMatch(/\$[^$\n]+\$/);
    };

    // Page 0: Math (Calculus + Probability) — axiom_derivation
    expect(screen.getByTestId("ks-archetype-axiom-derivation")).toBeInTheDocument();
    expect(container.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(6);
    assertCleanMathAndNoKatexErrors("math_axiom");

    // Page 1: Chemistry (8-node cyclic Iron Redox + Reversible Equilibrium + self-loop) — pathway_web
    fireEvent.click(screen.getByTestId("ks-page-tab-pg_chem_pathway"));
    expect(screen.getByTestId("ks-archetype-pathway-web")).toBeInTheDocument();
    expect(container.querySelectorAll(".ks-pathway-edge-path").length).toBe(11);
    // CRITICAL SCIENTIFIC CHECK:
    // 1) Fe2+ -> Fe3+ (Cl2) MUST NOT have marker-start (one-way oxidation; explicit reverse edge Fe3+ -> Fe2+ exists!)
    const cl2Path = container.querySelector('[data-route="e_fe2_fe3_cl2"]');
    expect(cl2Path).not.toBeNull();
    expect(cl2Path?.getAttribute("marker-start")).toBeNull();
    expect(cl2Path?.getAttribute("marker-end")).toBeTruthy();
    // 2) Fe3+ <-> [Fe(SCN)]2+ (SCN- complexation equilibrium) HAS NO opposite edge and MUST have BOTH markers!
    const scnPath = container.querySelector('[data-route="e_fe3_scn_eq"]');
    expect(scnPath).not.toBeNull();
    expect(scnPath?.getAttribute("marker-start")).toBeTruthy();
    expect(scnPath?.getAttribute("marker-end")).toBeTruthy();
    assertCleanMathAndNoKatexErrors("chem_pathway");

    // Page 2: Computer Science 7-column × 8-row heavy contrast_matrix
    fireEvent.click(screen.getByTestId("ks-page-tab-pg_cs_matrix"));
    expect(screen.getByTestId("ks-archetype-contrast-matrix")).toBeInTheDocument();
    expect(container.querySelector(".ks-matrix-scroll")).not.toBeNull();
    expect(container.querySelectorAll(".ks-matrix-table thead th").length).toBe(8); // item col + 7 data cols
    expect(container.querySelectorAll(".ks-matrix-table tbody tr").length).toBe(8);
    expect(container.textContent).toContain("L-1 cache");
    assertCleanMathAndNoKatexErrors("cs_matrix");

    // Page 3: Medicine + Law 5-leaf 3-level decision_router
    fireEvent.click(screen.getByTestId("ks-page-tab-pg_med_law_decision"));
    expect(screen.getByTestId("ks-archetype-decision-router")).toBeInTheDocument();
    expect(container.querySelectorAll(".ks-decision-tree-wrap").length).toBe(2);
    expect(container.textContent).toContain("《民法典》第590条");
    expect(container.textContent).toContain("疑似 STEMI");
    assertCleanMathAndNoKatexErrors("med_law_decision");

    // Page 4: History 7-epoch BCE -> CE chrono_causal_lane (ZH locale)
    fireEvent.click(screen.getByTestId("ks-page-tab-pg_history_chrono"));
    expect(screen.getByTestId("ks-archetype-chrono-causal-lane")).toBeInTheDocument();
    expect(container.querySelector(".ks-chrono-scroll")).not.toBeNull();
    const axisYears = Array.from(container.querySelectorAll(".ks-chrono-axis-year")).map(
      (el) => el.textContent?.trim(),
    );
    expect(axisYears).toEqual([
      "公元前221年",
      "公元前49年",
      "476",
      "618",
      "1215",
      "1689",
      "1911",
      "1945",
    ]);
    // Never render raw negative years like "-221" or "-49", and never parse "第577条" or "300年间" as fake years!
    expect(axisYears.join(" ")).not.toContain("-221");
    expect(axisYears.join(" ")).not.toContain("-49");
    expect(axisYears).not.toContain("577");
    expect(axisYears).not.toContain("300");
    assertCleanMathAndNoKatexErrors("history_chrono");

    // Page 5: Physics + Economics + Biology + Literature deep Level-3/4 brace_taxonomy
    fireEvent.click(screen.getByTestId("ks-page-tab-pg_multi_brace"));
    expect(screen.getByTestId("ks-archetype-brace-taxonomy")).toBeInTheDocument();
    expect(container.querySelector(".ks-depth-3")).not.toBeNull();
    // Economics currency must render verbatim without mangling!
    expect(container.textContent).toContain("$15/hr");
    expect(container.textContent).toContain("$10,000");
    expect(container.textContent).toContain("$15,000");
    expect(container.textContent).toContain("¥100万亿");
    expect(container.textContent).toContain("£200");
    // Classical Chinese literature quotes intact
    expect(container.textContent).toContain("无边落木萧萧下，不尽长江滚滚来");
    expect(container.textContent).toContain("大江东去，浪淘尽，千古风流人物");
    assertCleanMathAndNoKatexErrors("multi_brace");
  });

  it("renders English BCE labels cleanly and handles L1/L2/L3 + Cloze + Cram across cross-subject pages", () => {
    activeLang = "en";
    const stressDeck = buildAllSubjectStressDeck();
    const { container } = render(
      <KnowledgeSheetWorkbench materialId="rm_stress_main" initialDeck={stressDeck} />,
    );

    // Verify EN BCE axis formatting
    fireEvent.click(screen.getByTestId("ks-page-tab-pg_history_chrono"));
    const enYears = Array.from(container.querySelectorAll(".ks-chrono-axis-year")).map(
      (el) => el.textContent?.trim(),
    );
    expect(enYears[0]).toBe("221 BCE");
    expect(enYears[1]).toBe("49 BCE");

    // Verify Cloze + Cram on CS ContrastMatrix (mastered Mergesort collapses; critical Quicksort highlights)
    fireEvent.click(screen.getByTestId("ks-page-tab-pg_cs_matrix"));
    fireEvent.click(screen.getByTestId("ks-cram-toggle-btn"));
    expect(container.querySelector('[data-row-id="r2"][data-cram-collapsed="true"]')).not.toBeNull();
    expect(container.querySelector('[data-row-id="r1"][data-cram-critical="true"]')).not.toBeNull();

    // Verify Cloze all-mode masks formula/matrix targets
    fireEvent.change(screen.getByTestId("ks-cloze-select"), { target: { value: "all" } });
    expect(container.querySelectorAll(".ks-cloze-target.is-masked").length).toBeGreaterThanOrEqual(4);

    // Verify L1 zoom switches cleanly without breaking rendering
    fireEvent.click(screen.getByTestId("ks-zoom-L1"));
    expect(container.querySelector('[data-zoom="L1"]')).not.toBeNull();
  });

  it("computes finite non-overlapping Sugiyama layout for 10-node cyclic cross-subject pathway graph", () => {
    const nodes: SheetNode[] = Array.from({ length: 10 }, (_, idx) => ({
      id: `sp_${idx}`,
      parentId: null,
      orderIndex: idx,
      tier: "species",
      zoomLevel: "L1",
      title: `$\\ce{S_${idx}}$ 状态节点 ${idx}`,
      formulas: idx % 2 === 0 ? [{ id: `f_${idx}`, latex: `\\ce{S_${idx} -> S_${(idx + 1) % 10}}`, isCoreLaw: false }] : undefined,
    }));
    const edges: SheetEdge[] = [
      ...Array.from({ length: 9 }, (_, idx) => ({
        id: `ef_${idx}`,
        source: `sp_${idx}`,
        target: `sp_${idx + 1}`,
        kind: "transforms" as const,
        conditionLabel: `步骤 ${idx + 1}`,
      })),
      { id: "eb_1", source: "sp_4", target: "sp_1", kind: "cross_link", conditionLabel: "反馈抑制" },
      { id: "eb_2", source: "sp_9", target: "sp_0", kind: "cross_link", conditionLabel: "循环再生" },
      { id: "eb_self", source: "sp_5", target: "sp_5", kind: "cross_link", conditionLabel: "自催化平衡" },
    ];

    const layout = computePathwaySugiyamaLayout(nodes, edges, { direction: "LR" });
    expect(layout.brokenEdges).toEqual([]);
    expect(layout.width).toBeGreaterThan(400);
    expect(layout.height).toBeGreaterThan(100);
    expect(Number.isFinite(layout.width)).toBe(true);
    expect(Number.isFinite(layout.height)).toBe(true);
    expect(layout.nodes.size).toBe(10);
    expect(layout.edges.length).toBe(12);

    // Assert zero pairwise node card overlap!
    const boxes = Array.from(layout.nodes.values());
    for (let i = 0; i < boxes.length; i += 1) {
      for (let j = i + 1; j < boxes.length; j += 1) {
        const a = boxes[i];
        const b = boxes[j];
        const overlaps =
          a.x < b.x + b.width &&
          a.x + a.width > b.x &&
          a.y < b.y + b.height &&
          a.y + a.height > b.y;
        expect(overlaps, `Nodes ${a.id} and ${b.id} overlap`).toBe(false);
      }
    }
  });

  it("renders scientific SI-unit and numeric-variable inline math without raw '$' leaks while preserving compact currency", () => {
    const { container } = render(
      <div>
        <div data-testid="sci-units">
          <InlineMathFormula text="波长 $500 nm$ 光子能量 $2.48 eV$，温度 $25 ℃$，压强 $200 atm$，焓变 $100 kJ$，系数 $2 x$ 与 $3 y$。" />
        </div>
        <div data-testid="econ-currency">
          <InlineMathFormula text="价格区间 $10-$20，需求弹性 $E_d = -1.5$；价格从$15/hr涨到$20/hr，油价$80/桶，预算($10,$20)。" />
        </div>
      </div>,
    );

    expect(container.querySelectorAll(".katex-error").length).toBe(0);

    const sciEl = screen.getByTestId("sci-units");
    expect(sciEl.querySelectorAll(".katex").length).toBe(7);
    expect(sciEl.textContent).not.toContain("$");

    const econEl = screen.getByTestId("econ-currency");
    expect(econEl.querySelectorAll(".katex").length).toBe(1);
    expect(econEl.textContent).toContain("$10-$20");
    expect(econEl.textContent).toContain("$15/hr");
    expect(econEl.textContent).toContain("$20/hr");
    expect(econEl.textContent).toContain("$80/桶");
    expect(econEl.textContent).toContain("($10,$20)");
  });

  it("renders dense 10-era Humanities/History timelines with balanced per-lane grids, wrapping axis, and zero orphan arrows", () => {
    const denseHistoryPage: KnowledgeSheetPage = {
      pageId: "pg_10era_history",
      pageOrder: 0,
      title: "10纪元中外宪政与科技史（公元前221-206年至1945年）",
      primaryArchetype: "chrono_causal_lane",
      aspectTarget: "a4_landscape",
      pageSpan: [1, 10],
      layoutConfig: {
        direction: "LR",
        lanes: [
          { laneId: "lane_qin", label: "秦朝兴亡", timeMarker: "公元前221—206年" },
          { laneId: "lane_world", label: "世界法政与科学", timeMarker: "公元前49年—1945年" },
        ],
      },
      nodes: [
        {
          id: "q1",
          tier: "pillar",
          laneId: "lane_qin",
          orderIndex: 1,
          title: "秦统一六国",
          subtitle: "公元前221年",
          zoomLevel: "L1",
          slots: { features: ["Article 1079 与 RSA-2048 绝非年份"] },
        },
        {
          id: "q2",
          tier: "pillar",
          laneId: "lane_qin",
          orderIndex: 2,
          title: "秦朝覆灭（公元前206年终结）",
          subtitle: "公元前206年",
          zoomLevel: "L1",
        },
        ...[
          ["w1", "凯撒渡卢比孔河", "49 BCE"],
          ["w2", "西罗马灭亡", "476 CE"],
          ["w3", "唐三省六部制", "公元618年"],
          ["w4", "《大宪章》", "1215年"],
          ["w5", "《权利法案》", "1689年"],
          ["w6", "辛亥革命", "1911年"],
          ["w7", "Dictatorship 1933 crisis", "Dictatorship 1933"],
          ["w8", "联合国成立", "1945年"],
        ].map(([id, title, subtitle], idx) => ({
          id,
          tier: "pillar" as const,
          laneId: "lane_world",
          orderIndex: idx + 3,
          title,
          subtitle,
          zoomLevel: "L1" as const,
        })),
      ],
      edges: [
        {
          id: "e_qin",
          source: "q1",
          target: "q2",
          kind: "causal_next",
          conditionLabel: "法家苛政",
        },
        {
          id: "e_unlabeled",
          source: "w1",
          target: "w2",
          kind: "causal_next",
        },
      ],
    };

    const { container } = render(
      <ChronoCausalLaneView
        page={denseHistoryPage}
        ctx={{
          isPrintMode: true,
          clozeMode: "none",
          revealedClozeIds: new Set(),
          onToggleCloze: () => {},
        }}
      />,
    );

    const root = screen.getByTestId("ks-archetype-chrono-causal-lane");
    expect(root).toHaveAttribute("data-dense-chrono", "true");
    // Wrapping axis ruler keeps all 10 eras including 1945 cleanly visible
    const ruler = container.querySelector(".ks-chrono-axis-ruler");
    expect(ruler?.className).toContain("is-dense-ruler");
    const axisYears = Array.from(container.querySelectorAll(".ks-chrono-axis-year")).map(
      (el) => el.textContent?.trim(),
    );
    expect(axisYears).toHaveLength(10);
    expect(axisYears[0]).toBe("公元前221年");
    expect(axisYears[9]).toBe("1945");

    // Balanced per-lane grids: 2 cols for 2-event Qin lane, max 4 cols for 8-event World lane
    const qinTrack = container.querySelector('[data-lane-id="lane_qin"] .ks-lane-track') as HTMLElement;
    const worldTrack = container.querySelector('[data-lane-id="lane_world"] .ks-lane-track') as HTMLElement;
    expect(qinTrack.style.gridTemplateColumns).toBe("repeat(2, minmax(0, 1fr))");
    expect(worldTrack.style.gridTemplateColumns).toBe("repeat(4, minmax(0, 1fr))");

    // Only the labeled causal edge ("法家苛政") renders a connector; zero orphan unlabeled arrows
    const connectors = container.querySelectorAll(".ks-causal-connector");
    expect(connectors).toHaveLength(1);
    expect(connectors[0].textContent).toContain("法家苛政");
  });
});
