"use client";

import {
  useCallback,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
} from "react";
import {
  AlertTriangle,
  ArrowRight,
  ChevronDown,
  ChevronUp,
  Compass,
  Repeat2,
  Shuffle,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { isImeComposing } from "@/lib/ime";
import { InlineMathText, safeMathSlice } from "@/shared/ui/InlineMathText";

export type ExamVariantDifficulty = "foundation" | "standard" | "challenge";

export type ExamVariantQuestionType =
  | "calculation"
  | "parameter_range"
  | "inverse_design"
  | "proof_boundary"
  | "graph_experiment";

export type ExamVariantDiscipline = "math" | "physics" | "chemistry" | "biology";

export interface ExamVariantPreviewItem {
  variant_id: string;
  variant_index: 1 | 2 | 3;
  title: string;
  change_point: string;
  opening_move: string;
  common_trap: string;
  difficulty: ExamVariantDifficulty;
  question_type: ExamVariantQuestionType;
  difficulty_label?: string;
  question_type_label?: string;
  preview_prompt?: string;
}

export type RawExamVariantInput =
  | Partial<ExamVariantPreviewItem>
  | Record<string, unknown>
  | string
  | null
  | undefined;

export interface ExamVariantPreviewCardProps {
  topic?: string | null;
  discipline?: ExamVariantDiscipline | string | null;
  variants?:
    | readonly RawExamVariantInput[]
    | string
    | Record<string, unknown>
    | null;
  rawPayload?: string | null;
  language?: string;
  defaultExpanded?: boolean;
  defaultActiveIndex?: number;
  onSelectVariant?: (variant: ExamVariantPreviewItem) => void;
  onTryVariant?: (variant: ExamVariantPreviewItem) => void;
  onDismiss?: () => void;
  className?: string;
}

const COPY = {
  zh: {
    heading: "考官换壳 · 3 变式预览",
    subtitle: "过关后提前看清 3 种高频改法，考试换壳也能一眼起手。",
    collapseLabel: "收起变式预览",
    expandLabel: "展开变式预览",
    dismissLabel: "关闭变式预览",
    escHint: "Esc",
    tablistAria: "切换 3 个考法变式",
    variantBadgePrefix: "变式",
    changePointLabel: "改变点",
    openingMoveLabel: "起手式",
    commonTrapLabel: "易错坑",
    sampleShellLabel: "换壳样例",
    tryVariantBtn: "演练此变式",
    defaultTopic: "核心考点",
    difficulty: {
      foundation: "基础变式",
      standard: "高频考法",
      challenge: "压轴拉分",
    },
    questionType: {
      calculation: "计算求解",
      parameter_range: "含参临界",
      inverse_design: "逆向设问",
      proof_boundary: "边界辨析",
      graph_experiment: "图像与实验",
    },
  },
  en: {
    heading: "Examiner Twists · 3 Variant Previews",
    subtitle:
      "Preview 3 common ways exams disguise this concept so you spot the opening move immediately.",
    collapseLabel: "Collapse variant previews",
    expandLabel: "Expand variant previews",
    dismissLabel: "Close variant previews",
    escHint: "Esc",
    tablistAria: "Switch among 3 exam variants",
    variantBadgePrefix: "Variant ",
    changePointLabel: "Change Point",
    openingMoveLabel: "Opening Move",
    commonTrapLabel: "Common Trap",
    sampleShellLabel: "Sample Shell",
    tryVariantBtn: "Practice this variant",
    defaultTopic: "Core Concept",
    difficulty: {
      foundation: "Core Variant",
      standard: "High-Yield Exam",
      challenge: "Stretch Variant",
    },
    questionType: {
      calculation: "Computation",
      parameter_range: "Parameter Bounds",
      inverse_design: "Inverse Setup",
      proof_boundary: "Boundary & Proof",
      graph_experiment: "Graph & Lab",
    },
  },
} as const;

interface FallbackTemplateSpec {
  slug: string;
  difficulty: ExamVariantDifficulty;
  question_type: ExamVariantQuestionType;
  title_zh: string;
  change_point_zh: string;
  opening_move_zh: string;
  common_trap_zh: string;
  preview_prompt_zh: string;
  title_en: string;
  change_point_en: string;
  opening_move_en: string;
  common_trap_en: string;
  preview_prompt_en: string;
}

const FALLBACK_TEMPLATES: Record<
  ExamVariantDiscipline,
  readonly [FallbackTemplateSpec, FallbackTemplateSpec, FallbackTemplateSpec]
> = {
  math: [
    {
      slug: "math_param_bound",
      difficulty: "standard",
      question_type: "parameter_range",
      title_zh: "含参临界范围讨论",
      change_point_zh:
        "在「{topic}」核心关系中引入未知参数 $a$，由单点求值改为按临界阈值分类讨论。",
      opening_move_zh:
        "先写定义域与退化边界，再找令关键式子变号的临界参数值分段讨论。",
      common_trap_zh:
        "漏检最高次系数为零、定义域端点或等号能否取到的边界情形。",
      preview_prompt_zh:
        "在「{topic}」标准模型中加入参数 $a$，确定结论成立的临界区间。",
      title_en: "Parametric Threshold Bounds",
      change_point_en:
        "Introduces an unknown parameter $a$ into '{topic}', shifting from direct calculation to threshold casework.",
      opening_move_en:
        "State domain and degenerate boundaries first, then split intervals at critical values of $a$.",
      common_trap_en:
        "Missing degenerate leading terms, domain endpoints, or strict vs non-strict boundary equalities.",
      preview_prompt_en:
        "Introduce a parameter $a$ into '{topic}' and determine the exact threshold interval.",
    },
    {
      slug: "math_inverse_given",
      difficulty: "standard",
      question_type: "inverse_design",
      title_zh: "已知结论反推条件",
      change_point_zh:
        "把「{topic}」的正向求解倒置，给定最终结果反求原式系数或初始约束。",
      opening_move_zh:
        "设未知条件为待定变量，沿正向定理列出等价方程组并核对解的唯一性。",
      common_trap_zh:
        "只代入必要条件得到增根，忘记回代原题检验充分性与定义域。",
      preview_prompt_zh:
        "已知「{topic}」的最终目标值，反推题干中待定系数满足的约束关系。",
      title_en: "Reverse Setup from Result",
      change_point_en:
        "Flips '{topic}' backwards: the final output is fixed and you recover the missing coefficients or conditions.",
      opening_move_en:
        "Introduce unknowns for the missing inputs, write forward equations, and verify back-substitution.",
      common_trap_en:
        "Accepting extraneous roots from necessary conditions without verifying sufficiency.",
      preview_prompt_en:
        "Given the target result for '{topic}', recover the unknown coefficients in the setup.",
    },
    {
      slug: "math_boundary_trap",
      difficulty: "challenge",
      question_type: "proof_boundary",
      title_zh: "隐含前提与边界辨析",
      change_point_zh:
        "在「{topic}」题面中弱化一个标准前提或嵌入分段临界点，考查定理适用边界。",
      opening_move_zh:
        "逐条核对连续、可导、非零或单调等成立条件，在临界点两侧单独检验。",
      common_trap_zh:
        "习惯性直接套用结论公式，忽视前提不满足时出现的反例或分段跳变。",
      preview_prompt_zh:
        "当「{topic}」中某个常见前提被放宽时，判断原结论是否仍成立并说明理由。",
      title_en: "Hidden Precondition & Boundary Check",
      change_point_en:
        "Relaxes one standard assumption or adds a piecewise seam in '{topic}' to test theorem boundaries.",
      opening_move_en:
        "Audit every precondition explicitly and test both sides of any piecewise or degenerate boundary.",
      common_trap_en:
        "Applying the textbook formula automatically even when a key hypothesis fails.",
      preview_prompt_en:
        "Relax one standard assumption in '{topic}' and test whether the conclusion still holds.",
    },
  ],
  physics: [
    {
      slug: "phys_critical_state",
      difficulty: "standard",
      question_type: "proof_boundary",
      title_zh: "临界状态与方向翻转",
      change_point_zh:
        "连续调节「{topic}」中的外力、角度或初速度，考查接触脱离或摩擦力反向的临界点。",
      opening_move_zh:
        "先写出临界判据（如 $N=0$ 或 $f=\\mu N$），画受力图并标出正方向后联立求解。",
      common_trap_zh:
        "把临界极值条件套到非临界阶段，或漏掉速度反向后阻力同步反向。",
      preview_prompt_zh:
        "分析「{topic}」中参数缓慢增大时，系统刚发生状态切换的临界条件。",
      title_en: "Critical Threshold & Sign Reversal",
      change_point_en:
        "Continuously varies force, angle, or speed in '{topic}' across a separation or slip threshold.",
      opening_move_en:
        "State the threshold criterion ($N=0$ or $f=\\mu N$), fix positive axes, and solve the free-body equations.",
      common_trap_en:
        "Applying threshold equalities outside the critical instant or keeping friction direction fixed after reversal.",
      preview_prompt_en:
        "Find the critical parameter where the physical regime switches in '{topic}'.",
    },
    {
      slug: "phys_graph_infer",
      difficulty: "standard",
      question_type: "graph_experiment",
      title_zh: "图像斜率与面积反推",
      change_point_zh:
        "隐去「{topic}」中的直接数值，改用过程图像要求通过斜率、截距或面积反求物理量。",
      opening_move_zh:
        "先将原始定律改写成 $y=kx+b$ 对应关系，明确图像斜率与截距的物理含义和单位。",
      common_trap_zh:
        "忽略坐标轴起点非零或单位前缀（如 $\\text{cm},\\text{mA}$）导致数量级算错。",
      preview_prompt_zh:
        "由「{topic}」对应的实验直线斜率与截距，反推未知系统常量。",
      title_en: "Graph Slope & Area Extraction",
      change_point_en:
        "Replaces explicit numbers in '{topic}' with a plotted graph where slopes, intercepts, or areas encode the unknowns.",
      opening_move_en:
        "Linearize the governing law into $y=kx+b$ and match physical meanings plus units to slope and intercept.",
      common_trap_en:
        "Missing a non-zero axis origin or metric prefix (such as $\\text{cm}$ or $\\text{mA}$).",
      preview_prompt_en:
        "Use the experimental plot's slope and intercept for '{topic}' to infer the hidden constant.",
    },
    {
      slug: "phys_multi_stage",
      difficulty: "challenge",
      question_type: "calculation",
      title_zh: "多过程分段衔接",
      change_point_zh:
        "将「{topic}」拆成加速、碰撞或场区切换的多段串联过程，考查衔接瞬间的守恒选择。",
      opening_move_zh:
        "先按受力突变点分段画草图，标出每段交界速度，再逐段判断动量与能量是否守恒。",
      common_trap_zh:
        "把非弹性碰撞或有摩擦耗散的全程误当成机械能守恒一步代完。",
      preview_prompt_zh:
        "拆解「{topic}」的两阶段衔接过程，分别写出各段适用定律并求末状态。",
      title_en: "Multi-Stage Process Coupling",
      change_point_en:
        "Splits '{topic}' into sequential stages joined at an impact or field boundary with different conservation laws.",
      opening_move_en:
        "Segment at every force discontinuity, label junction velocities, and verify conservation per stage.",
      common_trap_en:
        "Applying mechanical energy conservation across an inelastic collision or frictional segment.",
      preview_prompt_en:
        "Separate '{topic}' into linked stages, pick the valid law per stage, and solve the final state.",
    },
  ],
  chemistry: [
    {
      slug: "chem_condition_trap",
      difficulty: "standard",
      question_type: "proof_boundary",
      title_zh: "反应条件与过量边界",
      change_point_zh:
        "在「{topic}」中改变量比（过量/少量）、浓稀度或恒容/恒压条件，考查产物与守恒变化。",
      opening_move_zh:
        "先圈出限定条件（过量、浓稀、标况、介质酸碱性），再按原子与电荷守恒配平。",
      common_trap_zh:
        "忽略过量引发的继续反应，或把非气体/非标况体积套进 $22.4\\,\\text{L/mol}$。",
      preview_prompt_zh:
        "比较「{topic}」在试剂少量与过量两种边界下的离子方程式差异。",
      title_en: "Excess Reagent & Condition Swap",
      change_point_en:
        "Alters reagent ratio (limiting vs excess), concentration, or constant-$V$/$P$ conditions in '{topic}'.",
      opening_move_en:
        "Highlight every boundary condition first, then enforce atom, electron, and charge conservation.",
      common_trap_en:
        "Missing secondary reactions in excess reagent or using $22.4\\,\\text{L/mol}$ for liquids or non-STP states.",
      preview_prompt_en:
        "Contrast the net ionic equations for '{topic}' under limiting vs excess reagent conditions.",
    },
    {
      slug: "chem_stoich_reverse",
      difficulty: "standard",
      question_type: "inverse_design",
      title_zh: "守恒关系反推组分与系数",
      change_point_zh:
        "隐去「{topic}」中某项反应物或混合物配比，由产物质量、气体体积或电中性反推。",
      opening_move_zh:
        "写出元素守恒、电子得失守恒与电荷守恒三条主线，设未知物质的量列方程。",
      common_trap_zh:
        "漏算溶液介质中的 $\\text{H}^+/\\text{OH}^-$ 电荷贡献或重复统计同一原子。",
      preview_prompt_zh:
        "已知「{topic}」的产物定量数据，利用守恒关系反求未知组分比例。",
      title_en: "Conservation-Based Reverse Composition",
      change_point_en:
        "Hides a reactant ratio or species in '{topic}' and asks you to deduce it from product quantities.",
      opening_move_en:
        "Write atom, electron, and charge conservation equations in moles before expanding intermediates.",
      common_trap_en:
        "Omitting medium ions ($\\text{H}^+/\\text{OH}^-$) in charge balance or double-counting shared atoms.",
      preview_prompt_en:
        "Use product yields in '{topic}' with conservation laws to determine the unknown mixture ratio.",
    },
    {
      slug: "chem_lab_interference",
      difficulty: "challenge",
      question_type: "graph_experiment",
      title_zh: "实验除杂与干扰排除",
      change_point_zh:
        "将「{topic}」放入陌生实验流程，加入共存干扰离子要求设计无干扰检验与除杂顺序。",
      opening_move_zh:
        "先列全所有产生相同现象的干扰粒子，按「先除杂、后检验、不引入新杂质」定顺序。",
      common_trap_zh:
        "只凭单一沉淀或气体现象下结论，未排除同类干扰或除杂试剂过量残留。",
      preview_prompt_zh:
        "围绕「{topic}」设计含共存干扰物时的规范除杂与检验流程。",
      title_en: "Interference-Free Lab Protocol",
      change_point_en:
        "Embeds '{topic}' in an unfamiliar synthesis/analysis flow with interfering ions that mimic the target cue.",
      opening_move_en:
        "List every interfering species first, then sequence purification before verification without adding new contaminants.",
      common_trap_en:
        "Concluding from a single precipitate or gas without masking interferences or removing excess reagent.",
      preview_prompt_en:
        "Design an interference-free purification and verification sequence for '{topic}'.",
    },
  ],
  biology: [
    {
      slug: "bio_control_design",
      difficulty: "standard",
      question_type: "graph_experiment",
      title_zh: "对照实验单变量改设",
      change_point_zh:
        "把「{topic}」改写成实验探究题，要求补全空白对照、指明自变量或预测异常组现象。",
      opening_move_zh:
        "先列出自变量、因变量与无关变量三栏，按单一变量原则核对实验组与对照组差异。",
      common_trap_zh:
        "同时改动两个条件导致无法归因，或把实验现象直接写成推论结论。",
      preview_prompt_zh:
        "围绕「{topic}」补全对照实验分组，写出预期可观测指标变化。",
      title_en: "Controlled-Variable Experiment Swap",
      change_point_en:
        "Reframes '{topic}' as an experimental inquiry requiring a clean control and predicted observations.",
      opening_move_en:
        "Separate independent, dependent, and controlled variables first, varying strictly one factor per comparison.",
      common_trap_en:
        "Altering two variables simultaneously or confusing raw observations with mechanistic conclusions.",
      preview_prompt_en:
        "Complete the control setup for '{topic}' and predict the measurable outcome.",
    },
    {
      slug: "bio_curve_shift",
      difficulty: "standard",
      question_type: "parameter_range",
      title_zh: "曲线拐点与限制因子切换",
      change_point_zh:
        "用双因素曲线呈现「{topic}」，考查上升段与平台期主导限制因子的转换及曲线平移。",
      opening_move_zh:
        "先读坐标轴含义：上升段限制因子看横轴变量，平台期限制因子看横轴以外的环境或内因。",
      common_trap_zh:
        "在平台期仍把横轴因素当限制因子，或忽略拐点移动方向对应的生理含义。",
      preview_prompt_zh:
        "分析「{topic}」曲线在拐点前后主导限制因子的变化与条件改变后的平移方向。",
      title_en: "Curve Knee & Limiting-Factor Shift",
      change_point_en:
        "Presents '{topic}' as a multi-curve graph where the limiting factor switches past the plateau knee.",
      opening_move_en:
        "Read axis labels first: the x-axis limits the rising phase, while a secondary factor limits the plateau.",
      common_trap_en:
        "Treating the x-axis factor as still limiting along the flat plateau.",
      preview_prompt_en:
        "Identify the limiting factor before and after the knee of the '{topic}' curve.",
    },
    {
      slug: "bio_feedback_reverse",
      difficulty: "challenge",
      question_type: "inverse_design",
      title_zh: "阻断节点反推调节链",
      change_point_zh:
        "在「{topic}」的代谢或稳态调节通路中特异性抑制某一节点，反推上下游指标变化方向。",
      opening_move_zh:
        "先画全含负反馈箭头的因果链，从阻断点向后看产物下降、向前看底物堆积或反馈代偿。",
      common_trap_zh:
        "忘记负反馈调节回路，按单向直线推演导致上游调节因子变化方向判反。",
      preview_prompt_zh:
        "若阻断「{topic}」中的关键受体或酶，推断上下游物质浓度的变化趋势。",
      title_en: "Node Blockade & Feedback Reversal",
      change_point_en:
        "Inhibits one receptor or enzyme in '{topic}' and asks how upstream and downstream markers shift.",
      opening_move_en:
        "Draw the complete causal chain including negative feedback loops, then trace both directions from the block.",
      common_trap_en:
        "Ignoring negative feedback loops so upstream regulator changes are predicted backwards.",
      preview_prompt_en:
        "Predict upstream and downstream marker shifts when a key node in '{topic}' is blocked.",
    },
  ],
};

const DIFFICULTY_BADGE_CLASSES: Record<ExamVariantDifficulty, string> = {
  foundation: "bg-success-surface text-success-foreground border border-[var(--border)]",
  standard: "bg-info-surface text-info-foreground border border-[var(--border)]",
  challenge: "bg-warning-surface text-warning-foreground border border-[var(--border)]",
};

const SCRIPT_STYLE_RE = /<\s*(script|style)\b[^>]*>[\s\S]*?<\s*\/\s*\1\s*>/gi;
const HTML_TAG_RE =
  /<\/?(?:script|style|iframe|object|embed|svg|math|img|video|audio|br|hr|div|span|strong|em|code|pre|table|tr|td|th|ul|ol|li|h[1-6]|form|input|button|textarea|select|link|meta|body|html|head)\b(?:\s+[^<>$]*)?\/?>|<\/?(?:a|b|i|u|s|p)\b(?:\s+[a-zA-Z_:][-a-zA-Z0-9_:.]*\s*=\s*(?:"[^"]*"|'[^']*'|[^\s<>"'$]+))*\s*\/?>|<\/?[a-zA-Z][a-zA-Z0-9-]{1,15}(?:\s+[a-zA-Z_:][-a-zA-Z0-9_:.]*\s*=\s*(?:"[^"]*"|'[^']*'|[^\s<>"'$]+))+\s*\/?>/gi;
const DANGEROUS_SCHEME_RE = /\b(?:javascript|vbscript|data)\s*:/gi;
const FENCED_BLOCK_RE = /(```|~~~)\s*([A-Za-z0-9_+-]*)\s*\r?\n?([\s\S]*?)(?:\1|$)/gi;
const RAW_FENCE_MARKER_RE = /```[A-Za-z0-9_+-]*|~~~[A-Za-z0-9_+-]*/g;
const MD_HEADING_RE = /(?:^|\n)\s*#{1,6}\s+/g;
const MD_BLOCKQUOTE_BULLET_RE = /(?:^|\n)\s*(?:>+\s+|[-*+]\s+)/g;
const MD_BOLD_RE = /\*\*([^*\n]+?)\*\*|__([^_\n]+?)__/g;
const MD_INLINE_CODE_RE = /`([^`\n]+)`/g;
const MD_LINK_RE = /\[([^\]\n]+)\]\((?:[^()\n]|\([^()\n]*\))+\)/g;
const CTRL_CHAR_RE = /[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g;
const RAW_JSON_KV_RE =
  /['"](?:variant_id|variant_index|title|change_point|opening_move|common_trap|difficulty|question_type|preview_prompt|variants|exam_variants|first_step|pitfall|sample_shell|prompt|cards|items)['"]\s*:/i;
const LATEX_BEGIN_END_RE = /\\(begin|end)\s*\{([A-Za-z*]+)\}/g;
const LATEX_CTRL_CMD_RE =
  /^(?:frac|fbox|forall|flat|frown|tfrac|to|theta|tanh|tan|textbf|textit|textrm|textsf|texttt|text|therefore|thickapprox|times|tilde|tiny|triangleleft|triangleright|triangle|tau|top|beta|begin|bar|binom|boldsymbol|bold|boxed|big|Big|bigg|Bigg|bot|bullet|nabla|neq|newline|nu|notin|not|ni|natural|rho|right|rangle|rceil|rfloor|rightarrow|Rightarrow|rightharpoonup|rm)\b/;
const UNPACK_WRAPPER_KEYS = [
  "variants",
  "exam_variants",
  "items",
  "cards",
  "data",
  "results",
  "result",
] as const;
const DROP_FENCE_LANGS = new Set([
  "json",
  "jsonc",
  "json5",
  "yaml",
  "yml",
  "xml",
  "html",
  "js",
  "javascript",
  "ts",
  "typescript",
  "py",
  "python",
  "sql",
  "sh",
  "bash",
  "csv",
]);
const INTERNAL_CODE_RE =
  /(?<![A-Za-z0-9_])(?:(?:diag|ldr)\.)?(?:j_math|h_math|u_calc|u_linalg|u_prob|j_phys|h_phys|j_chem|h_chem|h_bio)(?:\.[a-z0-9_]+)*|(?<![A-Za-z0-9_])(?:p1_hook|p2_build|p3_l0_demo|p4_l1_scaffold|p5_l2_transfer|m0_patch|paused_qna|assisted_pass|independent_pass|change_point|opening_move|common_trap)(?![A-Za-z0-9_])|(?<![A-Za-z0-9_])(?:L0|L1|L2|KST|BKT|FSRS|ZPD|OATutor)(?![A-Za-z0-9_])|(?<![A-Za-z0-9_])[A-Za-z][A-Za-z0-9]*_[A-Za-z0-9]+(?:_[A-Za-z0-9]+)*(?![A-Za-z0-9_])/gi;

function looksLikeJsonPayload(text: string): boolean {
  const trimmed = text.trim();
  if (!trimmed) return false;
  if (RAW_JSON_KV_RE.test(trimmed)) return true;
  return (
    (trimmed.startsWith("{") || trimmed.startsWith("[")) &&
    trimmed.includes(":") &&
    (trimmed.includes('"') || trimmed.includes("'"))
  );
}

function stripEmbeddedJsonBlobs(text: string): string {
  const n = text.length;
  let out = "";
  let i = 0;
  while (i < n) {
    const ch = text[i];
    if (
      (ch === "{" || ch === "[") &&
      /^[[{]\s*(?:\{\s*)?['"][A-Za-z0-9_ -]{1,48}['"]\s*:/.test(
        text.slice(i, i + 80),
      )
    ) {
      let depth = 0;
      let quoteChar = "";
      let j = i;
      while (j < n) {
        const c = text[j];
        if (quoteChar) {
          if (c === "\\") {
            j += 2;
            continue;
          }
          if (c === quoteChar) quoteChar = "";
        } else if (c === '"' || c === "'") {
          quoteChar = c;
        } else if (c === "{" || c === "[") {
          depth += 1;
        } else if (c === "}" || c === "]") {
          depth -= 1;
          if (depth === 0) {
            j += 1;
            break;
          }
        }
        j += 1;
      }
      out += " ";
      i = j;
      continue;
    }
    out += ch;
    i += 1;
  }
  return out;
}

function hasBalancedBracketMathAndEnvs(text: string): boolean {
  let inParen = false;
  let inBracket = false;
  for (let i = 0; i < text.length; i += 1) {
    if (text[i] === "\\" && i + 1 < text.length) {
      const nxt = text[i + 1];
      if (nxt === "\\") {
        i += 1;
        continue;
      }
      if (nxt === "(") {
        if (inParen || inBracket) return false;
        inParen = true;
        i += 1;
        continue;
      }
      if (nxt === ")") {
        if (!inParen) return false;
        inParen = false;
        i += 1;
        continue;
      }
      if (nxt === "[") {
        if (inParen || inBracket) return false;
        inBracket = true;
        i += 1;
        continue;
      }
      if (nxt === "]") {
        if (!inBracket) return false;
        inBracket = false;
        i += 1;
        continue;
      }
    }
  }
  if (inParen || inBracket) return false;

  const envStack: string[] = [];
  const envRe = new RegExp(LATEX_BEGIN_END_RE.source, "g");
  let m: RegExpExecArray | null;
  while ((m = envRe.exec(text)) !== null) {
    const kind = m[1];
    const envName = m[2] ?? "";
    if (kind === "begin") {
      envStack.push(envName);
    } else {
      if (envStack.length === 0 || envStack[envStack.length - 1] !== envName) {
        return false;
      }
      envStack.pop();
    }
  }
  return envStack.length === 0;
}

function hasBalancedMathDelimiters(text: string): boolean {
  let inMath = false;
  let delimLen = 0;
  let braceDepth = 0;
  for (let i = 0; i < text.length; i += 1) {
    if (text[i] === "\\") {
      i += 1;
      continue;
    }
    if (text[i] === "$") {
      const tokenLen = text[i + 1] === "$" ? 2 : 1;
      if (!inMath) {
        inMath = true;
        delimLen = tokenLen;
        braceDepth = 0;
      } else if (tokenLen === delimLen) {
        if (braceDepth !== 0) return false;
        inMath = false;
        delimLen = 0;
      }
      if (tokenLen === 2) i += 1;
      continue;
    }
    if (inMath) {
      if (text[i] === "{") braceDepth += 1;
      else if (text[i] === "}") {
        braceDepth -= 1;
        if (braceDepth < 0) return false;
      }
    }
  }
  return !inMath && braceDepth === 0 && hasBalancedBracketMathAndEnvs(text);
}

function stripMarkdownInlineOutsideMath(text: string): string {
  const parts = text.split(/(\$\$[^$]+\$\$|\$[^$\n]+\$)/g);
  return parts
    .map((part) => {
      if (part.startsWith("$") && part.endsWith("$") && part.length >= 2) {
        return part;
      }
      return part
        .replace(MD_LINK_RE, "$1")
        .replace(MD_INLINE_CODE_RE, "$1")
        .replace(/`/g, "")
        .replace(MD_BOLD_RE, (_m, g1: string | undefined, g2: string | undefined) => g1 ?? g2 ?? "");
    })
    .join("");
}

function stripInternalCodesOutsideMath(text: string): string {
  const parts = text.split(/(\$\$[^$]+\$\$|\$[^$\n]+\$)/g);
  return parts
    .map((part) => {
      if (part.startsWith("$") && part.endsWith("$") && part.length >= 2) {
        return part;
      }
      return part.replace(INTERNAL_CODE_RE, "");
    })
    .join("")
    .replace(/\s+/g, " ")
    .trim();
}

export function sanitizeVariantText(raw: unknown, maxLen = 280): string {
  if (raw == null || typeof raw === "object" || typeof raw === "boolean") {
    return "";
  }
  let text = String(raw).replace(CTRL_CHAR_RE, "");
  text = text.replace(
    FENCED_BLOCK_RE,
    (_m, _fence: string, langTag: string, body: string) => {
      const cleanLang = (langTag || "").trim().toLowerCase();
      const cleanBody = (body || "").trim();
      if (DROP_FENCE_LANGS.has(cleanLang) || looksLikeJsonPayload(cleanBody)) {
        return " ";
      }
      return ` ${cleanBody} `;
    },
  );
  text = text.replace(RAW_FENCE_MARKER_RE, " ");
  text = text.replace(MD_HEADING_RE, " ");
  text = text.replace(MD_BLOCKQUOTE_BULLET_RE, " ");
  text = stripMarkdownInlineOutsideMath(text);
  text = stripEmbeddedJsonBlobs(text);
  if (looksLikeJsonPayload(text)) return "";
  text = text.replace(SCRIPT_STYLE_RE, "");
  text = text.replace(HTML_TAG_RE, "");
  text = text.replace(DANGEROUS_SCHEME_RE, "");
  text = text.replace(/\s+/g, " ").trim();
  if (!text || looksLikeJsonPayload(text)) return "";
  text = stripInternalCodesOutsideMath(text);
  if (text.length > maxLen) {
    text = safeMathSlice(text, maxLen).trimEnd();
  }
  if (!hasBalancedMathDelimiters(text)) {
    text = text
      .replace(/\$\$/g, "")
      .replace(/\$/g, "")
      .replace(/\\\(|\\\)|\\\[|\\\]/g, "")
      .replace(LATEX_BEGIN_END_RE, "")
      .replace(/\s+/g, " ")
      .trim();
  }
  return text;
}

function repairWeakModelJson(snippet: string): string {
  let out = "";
  const n = snippet.length;
  let inStr = false;
  for (let i = 0; i < n; i += 1) {
    const ch = snippet[i]!;
    if (inStr) {
      if (ch === "\\") {
        if (i + 1 >= n) {
          out += "\\\\";
          continue;
        }
        const nxt = snippet[i + 1]!;
        if (nxt === '"' || nxt === "\\" || nxt === "/") {
          out += ch + nxt;
          i += 1;
          continue;
        }
        if (nxt === "u" && /^[0-9a-fA-F]{4}$/.test(snippet.slice(i + 2, i + 6))) {
          out += snippet.slice(i, i + 6);
          i += 5;
          continue;
        }
        if (nxt === "f" || nxt === "t" || nxt === "b" || nxt === "n" || nxt === "r") {
          if (LATEX_CTRL_CMD_RE.test(snippet.slice(i + 1, i + 20))) {
            out += "\\\\" + nxt;
            i += 1;
            continue;
          }
          out += ch + nxt;
          i += 1;
          continue;
        }
        out += "\\\\" + nxt;
        i += 1;
        continue;
      }
      if (ch === '"') inStr = false;
      out += ch;
      continue;
    }
    if (ch === '"') {
      inStr = true;
      out += ch;
      continue;
    }
    if (ch === ",") {
      let k = i + 1;
      while (k < n && /\s/.test(snippet[k]!)) k += 1;
      if (k < n && (snippet[k] === "]" || snippet[k] === "}")) {
        continue;
      }
    }
    out += ch;
  }
  return out;
}

function tryParseJsonString(rawText: string): unknown {
  const text = rawText.trim();
  if (!text) return null;
  const snippets: string[] = [];
  const fenceRe = new RegExp(FENCED_BLOCK_RE.source, "gi");
  let m: RegExpExecArray | null;
  while ((m = fenceRe.exec(text)) !== null) {
    const body = (m[3] || "").trim();
    if (body) snippets.push(body);
  }
  snippets.push(text);
  for (const [openCh, closeCh] of [
    ["[", "]"],
    ["{", "}"],
  ] as const) {
    const start = text.indexOf(openCh);
    const end = text.lastIndexOf(closeCh);
    if (start >= 0 && end > start) {
      snippets.push(text.slice(start, end + 1));
    }
  }
  for (const candidate of snippets) {
    const repaired = repairWeakModelJson(candidate);
    for (const attempt of [repaired, candidate]) {
      try {
        return JSON.parse(attempt);
      } catch {
        // Weak model output may be truncated/invalid JSON; fall back cleanly.
      }
    }
  }
  return null;
}

function unpackRawVariants(
  variants: ExamVariantPreviewCardProps["variants"],
  rawPayload?: string | null,
): unknown[] {
  const out: unknown[] = [];
  const ingest = (value: unknown) => {
    if (value == null) return;
    if (typeof value === "string") {
      const parsed = tryParseJsonString(value);
      if (parsed != null) ingest(parsed);
      return;
    }
    if (Array.isArray(value)) {
      for (const entry of value) {
        if (typeof entry === "string") {
          ingest(entry);
        } else if (entry != null) {
          out.push(entry);
        }
      }
      return;
    }
    if (typeof value === "object") {
      const obj = value as Record<string, unknown>;
      for (const key of UNPACK_WRAPPER_KEYS) {
        if (key in obj) {
          ingest(obj[key]);
          return;
        }
      }
      out.push(obj);
    }
  };
  ingest(variants);
  if (rawPayload) ingest(rawPayload);
  return out;
}

function resolveDiscipline(
  discipline?: string | null,
  topic?: string | null,
): ExamVariantDiscipline {
  const combined = `${discipline ?? ""} ${topic ?? ""}`.toLowerCase();
  if (
    combined.includes("chem") ||
    combined.includes("化学") ||
    combined.includes("氧化") ||
    combined.includes("离子") ||
    combined.includes("摩尔") ||
    combined.includes("酸碱") ||
    combined.includes("redox") ||
    combined.includes("stoich")
  ) {
    return "chemistry";
  }
  if (
    combined.includes("phys") ||
    combined.includes("力学") ||
    combined.includes("摩擦") ||
    combined.includes("牛顿") ||
    combined.includes("电路") ||
    combined.includes("碰撞") ||
    combined.includes("动量")
  ) {
    return "physics";
  }
  if (
    combined.includes("bio") ||
    combined.includes("生物") ||
    combined.includes("遗传") ||
    combined.includes("光合") ||
    combined.includes("呼吸") ||
    combined.includes("细胞") ||
    combined.includes("酶")
  ) {
    return "biology";
  }
  return "math";
}

function normalizeDifficulty(
  raw: unknown,
  fallback: ExamVariantDifficulty,
): ExamVariantDifficulty {
  const s = typeof raw === "string" ? raw.trim().toLowerCase() : "";
  if (
    s === "foundation" ||
    s === "core" ||
    s === "basic" ||
    s === "easy" ||
    s === "基础" ||
    s === "基础变式"
  ) {
    return "foundation";
  }
  if (
    s === "standard" ||
    s === "medium" ||
    s === "normal" ||
    s === "high_yield" ||
    s === "高频" ||
    s === "高频考法"
  ) {
    return "standard";
  }
  if (
    s === "challenge" ||
    s === "hard" ||
    s === "stretch" ||
    s === "advanced" ||
    s === "压轴" ||
    s === "压轴拉分"
  ) {
    return "challenge";
  }
  return fallback;
}

function normalizeQuestionType(
  raw: unknown,
  fallback: ExamVariantQuestionType,
): ExamVariantQuestionType {
  const s = typeof raw === "string" ? raw.trim().toLowerCase() : "";
  if (
    s === "calculation" ||
    s === "parameter_range" ||
    s === "inverse_design" ||
    s === "proof_boundary" ||
    s === "graph_experiment"
  ) {
    return s;
  }
  if (
    s.includes("param") ||
    s.includes("range") ||
    s.includes("bound") ||
    s.includes("参")
  ) {
    return "parameter_range";
  }
  if (s.includes("inv") || s.includes("reverse") || s.includes("逆")) {
    return "inverse_design";
  }
  if (
    s.includes("proof") ||
    s.includes("boundary") ||
    s.includes("证") ||
    s.includes("辨析")
  ) {
    return "proof_boundary";
  }
  if (
    s.includes("graph") ||
    s.includes("lab") ||
    s.includes("exp") ||
    s.includes("图") ||
    s.includes("实验")
  ) {
    return "graph_experiment";
  }
  return fallback;
}

function buildFallbackDeck(
  discipline: ExamVariantDiscipline,
  topicLabel: string,
  lang: "zh" | "en",
): ExamVariantPreviewItem[] {
  const copy = COPY[lang];
  const templates = FALLBACK_TEMPLATES[discipline];
  const isZh = lang === "zh";
  return templates.map((tpl, idx) => {
    const slot = (idx + 1) as 1 | 2 | 3;
    const fill = (s: string) => s.replace(/\{topic\}/g, () => topicLabel);
    return {
      variant_id: `var_fb_${tpl.slug}_${slot}`,
      variant_index: slot,
      title: fill(isZh ? tpl.title_zh : tpl.title_en),
      change_point: fill(isZh ? tpl.change_point_zh : tpl.change_point_en),
      opening_move: fill(isZh ? tpl.opening_move_zh : tpl.opening_move_en),
      common_trap: fill(isZh ? tpl.common_trap_zh : tpl.common_trap_en),
      difficulty: tpl.difficulty,
      question_type: tpl.question_type,
      difficulty_label: copy.difficulty[tpl.difficulty],
      question_type_label: copy.questionType[tpl.question_type],
      preview_prompt: fill(
        isZh ? tpl.preview_prompt_zh : tpl.preview_prompt_en,
      ),
    };
  });
}

function pickField(obj: Record<string, unknown>, keys: readonly string[]): unknown {
  for (const key of keys) {
    if (obj[key] != null && String(obj[key]).trim()) {
      return obj[key];
    }
  }
  return undefined;
}

function isEditableOutsideTarget(
  target: EventTarget | null,
  container: HTMLElement | null,
): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (container && container.contains(target)) return false;
  const tag = target.tagName;
  return (
    tag === "INPUT" ||
    tag === "TEXTAREA" ||
    tag === "SELECT" ||
    target.isContentEditable
  );
}

function hasHigherExternalDialogOpen(container: HTMLElement | null): boolean {
  if (typeof document === "undefined") return false;
  const dialogs = document.querySelectorAll('[role="dialog"]');
  for (const dialog of dialogs) {
    if (!container || !container.contains(dialog)) {
      return true;
    }
  }
  return false;
}

export function ExamVariantPreviewCard({
  topic,
  discipline,
  variants,
  rawPayload,
  language,
  defaultExpanded = true,
  defaultActiveIndex = 0,
  onSelectVariant,
  onTryVariant,
  onDismiss,
  className = "",
}: ExamVariantPreviewCardProps) {
  const { i18n } = useTranslation();
  const baseId = useId();
  const sectionRef = useRef<HTMLElement>(null);
  const toggleBtnRef = useRef<HTMLButtonElement>(null);
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const resolvedLang: "zh" | "en" = (language || i18n.language || "zh")
    .toLowerCase()
    .startsWith("en")
    ? "en"
    : "zh";
  const copy = COPY[resolvedLang];

  const cleanTopic = useMemo(
    () => sanitizeVariantText(topic, 96).replace(/^[\s\-·:：，,.;；]+|[\s\-·:：，,.;；]+$/g, ""),
    [topic],
  );
  const effectiveTopicLabel = cleanTopic || copy.defaultTopic;
  const resolvedDiscipline = useMemo(
    () => resolveDiscipline(discipline, cleanTopic),
    [cleanTopic, discipline],
  );

  const cleanVariants = useMemo(() => {
    const fallbackDeck = buildFallbackDeck(
      resolvedDiscipline,
      effectiveTopicLabel,
      resolvedLang,
    );
    const rawList = unpackRawVariants(variants, rawPayload);
    const out: ExamVariantPreviewItem[] = [];
    const seenIds = new Set<string>();
    const seenTitles = new Set<string>();
    const seenChanges = new Set<string>();
    const fp = (s: string) =>
      String(s || "")
        .toLowerCase()
        .replace(/[\s,.;:!?，。；：！？、·\-—_()（）[\]【】"'`]+/g, "");

    const pushIfUnique = (candidate: ExamVariantPreviewItem) => {
      if (out.length >= 3) return;
      const idKey = candidate.variant_id || `${candidate.variant_index}:${candidate.title}`;
      const titleKey = fp(candidate.title);
      const changeKey = fp(candidate.change_point);
      if (
        seenIds.has(idKey) ||
        (titleKey && seenTitles.has(titleKey)) ||
        (changeKey && seenChanges.has(changeKey))
      ) {
        return;
      }
      seenIds.add(idKey);
      if (titleKey) seenTitles.add(titleKey);
      if (changeKey) seenChanges.add(changeKey);
      const slot = (out.length + 1) as 1 | 2 | 3;
      out.push({ ...candidate, variant_index: slot });
    };

    rawList.forEach((rawItem, idx) => {
      if (out.length >= 3) return;
      if (!rawItem || typeof rawItem !== "object") return;
      const rec = rawItem as Record<string, unknown>;
      const fb = fallbackDeck[idx % fallbackDeck.length]!;
      const title = sanitizeVariantText(
        pickField(rec, ["title", "name", "heading"]),
        120,
      );
      const changePoint = sanitizeVariantText(
        pickField(rec, ["change_point", "change", "twist", "modification"]),
        280,
      );
      if (title.length < 2 || changePoint.length < 4) return;

      const rawOpening = sanitizeVariantText(
        pickField(rec, ["opening_move", "first_step", "strategy", "approach", "hint"]),
        280,
      );
      const rawTrap = sanitizeVariantText(
        pickField(rec, ["common_trap", "trap", "pitfall", "mistake"]),
        280,
      );
      const rawPreview = sanitizeVariantText(
        pickField(rec, ["preview_prompt", "prompt", "sample_shell", "example"]),
        320,
      );
      const diff = normalizeDifficulty(rec.difficulty, fb.difficulty);
      const qtype = normalizeQuestionType(rec.question_type, fb.question_type);
      const rawDiffLabel = sanitizeVariantText(rec.difficulty_label, 40);
      const rawTypeLabel = sanitizeVariantText(rec.question_type_label, 48);
      const rawId =
        typeof rec.variant_id === "string"
          ? rec.variant_id.replace(/[^A-Za-z0-9_.:-]/g, "").slice(0, 64)
          : "";

      pushIfUnique({
        variant_id: rawId || `var_sanitized_${idx + 1}`,
        variant_index: ((out.length + 1) as 1 | 2 | 3),
        title,
        change_point: changePoint,
        opening_move: rawOpening.length >= 4 ? rawOpening : fb.opening_move,
        common_trap: rawTrap.length >= 4 ? rawTrap : fb.common_trap,
        difficulty: diff,
        question_type: qtype,
        difficulty_label: rawDiffLabel || undefined,
        question_type_label: rawTypeLabel || undefined,
        preview_prompt: rawPreview || undefined,
      });
    });

    for (const fb of fallbackDeck) {
      if (out.length >= 3) break;
      pushIfUnique(fb);
    }

    return out;
  }, [effectiveTopicLabel, rawPayload, resolvedDiscipline, resolvedLang, variants]);

  const initialSafePos = Number.isFinite(defaultActiveIndex)
    ? Math.max(0, Math.floor(defaultActiveIndex))
    : 0;
  const [expanded, setExpanded] = useState(defaultExpanded);
  const [activePos, setActivePos] = useState(initialSafePos);

  const handleExitLayer = useCallback(
    (restoreToggleFocus: boolean) => {
      if (onDismiss) {
        onDismiss();
        return;
      }
      setExpanded(false);
      if (restoreToggleFocus) {
        window.requestAnimationFrame(() => {
          toggleBtnRef.current?.focus();
        });
      }
    },
    [onDismiss],
  );

  useEffect(() => {
    if (!expanded && !onDismiss) return;
    const onWindowKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key !== "Escape") return;
      if (event.defaultPrevented || isImeComposing(event)) return;
      if (hasHigherExternalDialogOpen(sectionRef.current)) return;
      if (!onDismiss && isEditableOutsideTarget(event.target, sectionRef.current)) {
        return;
      }
      event.preventDefault();
      const focusInside = Boolean(
        sectionRef.current &&
          document.activeElement &&
          sectionRef.current.contains(document.activeElement),
      );
      handleExitLayer(focusInside);
    };
    window.addEventListener("keydown", onWindowKeyDown);
    return () => window.removeEventListener("keydown", onWindowKeyDown);
  }, [expanded, handleExitLayer, onDismiss]);

  const numericPos = Number.isFinite(activePos) ? Math.floor(activePos) : 0;
  const safePos = Math.min(Math.max(0, numericPos), cleanVariants.length - 1);
  const active = cleanVariants[safePos]!;

  const selectPos = (nextPos: number, moveFocus = false) => {
    const bounded = Math.min(Math.max(0, nextPos), cleanVariants.length - 1);
    setActivePos(bounded);
    if (moveFocus) {
      tabRefs.current[bounded]?.focus();
    }
    const chosen = cleanVariants[bounded];
    if (chosen) {
      onSelectVariant?.(chosen);
    }
  };

  const handleTabKeyDown = (event: KeyboardEvent<HTMLButtonElement>, idx: number) => {
    if (event.key === "ArrowRight") {
      event.preventDefault();
      selectPos((idx + 1) % cleanVariants.length, true);
    } else if (event.key === "ArrowLeft") {
      event.preventDefault();
      selectPos((idx - 1 + cleanVariants.length) % cleanVariants.length, true);
    } else if (event.key === "Home") {
      event.preventDefault();
      selectPos(0, true);
    } else if (event.key === "End") {
      event.preventDefault();
      selectPos(cleanVariants.length - 1, true);
    }
  };

  const diffBadgeClass =
    DIFFICULTY_BADGE_CLASSES[active.difficulty] ?? DIFFICULTY_BADGE_CLASSES.standard;
  const diffLabel =
    active.difficulty_label?.trim() ||
    copy.difficulty[active.difficulty] ||
    copy.difficulty.standard;
  const typeLabel =
    active.question_type_label?.trim() ||
    copy.questionType[active.question_type] ||
    copy.questionType.calculation;
  const panelId = `${baseId}-panel`;
  const activeTabId = `${baseId}-tab-${safePos}`;

  return (
    <section
      ref={sectionRef}
      data-testid="exam-variant-preview-card"
      aria-label={copy.heading}
      className={`flex max-w-full flex-col overflow-hidden rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] text-[var(--card-foreground)] ${className}`.trim()}
    >
      <header className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--secondary)] px-3 py-2 sm:px-3.5 sm:py-2.5">
        <div className="min-w-0 flex-1 space-y-0.5">
          <div className="flex flex-wrap items-center gap-1.5">
            <Shuffle
              size={14}
              aria-hidden="true"
              className="shrink-0 text-[var(--primary)]"
            />
            <h3 className="text-[13px] font-semibold text-[var(--foreground)]">
              {copy.heading}
            </h3>
            {cleanTopic ? (
              <span className="max-w-[240px] truncate rounded-full border border-[var(--border)] bg-[var(--card)] px-2 py-0.5 text-xs font-medium text-[var(--foreground-secondary)]">
                <InlineMathText text={cleanTopic} inlineDisplayMath />
              </span>
            ) : null}
          </div>
          <p className="text-xs leading-snug text-[var(--muted-foreground)]">
            {copy.subtitle}
          </p>
        </div>

        <div className="flex shrink-0 items-center gap-1.5">
          {expanded || onDismiss ? (
            <kbd className="hidden rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--card)] px-1.5 py-0.5 text-xs font-medium text-[var(--muted-foreground)] sm:inline-block">
              {copy.escHint}
            </kbd>
          ) : null}
          <button
            ref={toggleBtnRef}
            type="button"
            data-testid="exam-variant-collapse-toggle"
            aria-expanded={expanded}
            aria-label={expanded ? copy.collapseLabel : copy.expandLabel}
            onClick={() => setExpanded((prev) => !prev)}
            className="inline-flex min-h-[30px] min-w-[30px] shrink-0 items-center justify-center rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
          >
            {expanded ? (
              <ChevronUp size={15} aria-hidden="true" />
            ) : (
              <ChevronDown size={15} aria-hidden="true" />
            )}
          </button>
          {onDismiss ? (
            <button
              type="button"
              data-testid="exam-variant-dismiss-btn"
              aria-label={copy.dismissLabel}
              onClick={onDismiss}
              className="inline-flex min-h-[30px] min-w-[30px] shrink-0 items-center justify-center rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
            >
              <X size={14} aria-hidden="true" />
            </button>
          ) : null}
        </div>
      </header>

      {expanded ? (
        <>
          <div
            data-testid="exam-variant-body"
            className="min-h-0 max-h-[clamp(160px,calc(100dvh-21rem),380px)] space-y-2.5 overflow-y-auto overscroll-contain p-3 sm:p-3.5"
          >
            <div
              role="tablist"
              aria-label={copy.tablistAria}
              className="flex flex-wrap gap-1.5"
            >
              {cleanVariants.map((item, idx) => {
                const selected = idx === safePos;
                const displayIndex = idx + 1;
                const badge = `${copy.variantBadgePrefix}${item.variant_index || displayIndex}`;
                return (
                  <button
                    key={item.variant_id || idx}
                    ref={(el) => {
                      tabRefs.current[idx] = el;
                    }}
                    id={`${baseId}-tab-${idx}`}
                    type="button"
                    role="tab"
                    aria-selected={selected}
                    aria-controls={panelId}
                    tabIndex={selected ? 0 : -1}
                    data-testid={`exam-variant-tab-${displayIndex}`}
                    onClick={() => selectPos(idx)}
                    onKeyDown={(e) => handleTabKeyDown(e, idx)}
                    className={`inline-flex min-h-[30px] min-w-0 max-w-full items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition-colors duration-150 motion-reduce:transition-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${
                      selected
                        ? "border-[var(--primary)] bg-[var(--primary)] text-[var(--primary-foreground)]"
                        : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground-secondary)] hover:border-[var(--primary)] hover:text-[var(--foreground)]"
                    }`}
                  >
                    <span className="shrink-0 font-semibold">{badge}</span>
                    <span className="truncate">
                      <InlineMathText text={item.title} inlineDisplayMath />
                    </span>
                  </button>
                );
              })}
            </div>

            <div
              id={panelId}
              role="tabpanel"
              aria-labelledby={activeTabId}
              data-testid="exam-variant-panel"
              className="space-y-2.5 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-3"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h4 className="min-w-0 break-words text-[13.5px] font-semibold text-[var(--foreground)]">
                  <InlineMathText text={active.title} inlineDisplayMath />
                </h4>
                <div className="flex flex-wrap items-center gap-1.5">
                  <span
                    data-testid="exam-variant-difficulty-badge"
                    className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-semibold ${diffBadgeClass}`}
                  >
                    {diffLabel}
                  </span>
                  <span
                    data-testid="exam-variant-type-badge"
                    className="inline-flex items-center rounded-full border border-[var(--border)] bg-[var(--secondary)] px-2 py-0.5 text-xs font-medium text-[var(--foreground-secondary)]"
                  >
                    {typeLabel}
                  </span>
                </div>
              </div>

              {active.preview_prompt?.trim() ? (
                <div
                  data-testid="exam-variant-sample-shell"
                  className="break-words rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-2.5 py-2 text-xs leading-relaxed text-[var(--foreground)]"
                >
                  <span className="mr-1.5 font-semibold text-[var(--muted-foreground)]">
                    {copy.sampleShellLabel}
                  </span>
                  <InlineMathText
                    text={active.preview_prompt.trim()}
                    inlineDisplayMath
                  />
                </div>
              ) : null}

              <div className="grid grid-cols-1 gap-2 md:grid-cols-3">
                <div
                  data-testid="exam-variant-change-point"
                  className="min-w-0 space-y-1 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--secondary)] p-2.5"
                >
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-[var(--foreground)]">
                    <Repeat2
                      size={13}
                      aria-hidden="true"
                      className="shrink-0 text-[var(--primary)]"
                    />
                    <span>{copy.changePointLabel}</span>
                  </div>
                  <p className="break-words text-xs leading-relaxed text-[var(--foreground-secondary)]">
                    <InlineMathText text={active.change_point} inlineDisplayMath />
                  </p>
                </div>

                <div
                  data-testid="exam-variant-opening-move"
                  className="min-w-0 space-y-1 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-info-surface p-2.5"
                >
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-info-foreground">
                    <Compass size={13} aria-hidden="true" className="shrink-0" />
                    <span>{copy.openingMoveLabel}</span>
                  </div>
                  <p className="break-words text-xs leading-relaxed text-info-foreground">
                    <InlineMathText text={active.opening_move} inlineDisplayMath />
                  </p>
                </div>

                <div
                  data-testid="exam-variant-common-trap"
                  className="min-w-0 space-y-1 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-warning-surface p-2.5"
                >
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-warning-foreground">
                    <AlertTriangle
                      size={13}
                      aria-hidden="true"
                      className="shrink-0"
                    />
                    <span>{copy.commonTrapLabel}</span>
                  </div>
                  <p className="break-words text-xs leading-relaxed text-warning-foreground">
                    <InlineMathText text={active.common_trap} inlineDisplayMath />
                  </p>
                </div>
              </div>
            </div>
          </div>

          {onTryVariant ? (
            <div
              data-testid="exam-variant-footer"
              className="flex shrink-0 justify-end border-t border-[var(--border)] bg-[var(--card)] px-3 py-2 sm:px-3.5"
            >
              <button
                type="button"
                data-testid="exam-variant-try-btn"
                onClick={() => onTryVariant(active)}
                className="inline-flex min-h-[32px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--primary)] bg-[var(--accent)] px-3 py-1 text-xs font-semibold text-[var(--accent-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:bg-[var(--primary)] hover:text-[var(--primary-foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
              >
                <span>{copy.tryVariantBtn}</span>
                <ArrowRight size={12.5} aria-hidden="true" />
              </button>
            </div>
          ) : null}
        </>
      ) : null}
    </section>
  );
}

export default ExamVariantPreviewCard;
