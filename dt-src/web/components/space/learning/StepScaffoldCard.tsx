"use client";

import dynamic from "next/dynamic";
import { type ReactNode, useEffect, useId, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  BookOpenCheck,
  CheckCircle2,
  ChevronDown,
  Circle,
  Lightbulb,
  Loader2,
  Lock,
  RefreshCw,
  Sparkles,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import Markdown from "@/components/common/MarkdownRenderer";
import { EmbeddedMathBlankScaffold } from "@/components/common/math/EmbeddedMathBlankScaffold";
import { IntuitionHookMicroCard } from "@/components/learning/IntuitionHookMicroCard";
import { DiagramSvgFrame } from "@/components/learning/practice/DiagramSvgFrame";
import { CbmConfidenceBar } from "@/components/learning/practice/session/CbmConfidenceBar";
import type { InterventionDualChoicePrompt } from "@/features/director/transport/director-api";
import { StemQuickSymbolBar } from "@/features/pedagogy/components/StemQuickSymbolBar";
import {
  getGuidancePolicy,
  GuidancePolicyApiError,
  revealWorkedExample,
  type GuidancePolicySettings,
  type RevealWorkedExampleResponse,
} from "@/features/pedagogy/transport/guidance-policy-api";
import {
  collectBlankSlots,
  detectEmbeddedScaffoldFromStep,
  serializeBlankScaffoldAnswer,
  type EmbeddedMathBlankSpec,
} from "@/lib/embedded-math-blank";
import { isImeComposing } from "@/lib/ime";
import { flashKeycapEcho } from "@/lib/keycap-echo";
import {
  resolveIntuitionHookPreset,
  type IntuitionHookPreset,
} from "@/lib/p1-hook-presets";
import {
  isEditableTextTarget,
  isNonChoiceInteractiveTarget,
  isTopLayerOverlayActive,
  resolveChoiceKeyIndex,
} from "@/lib/practice-keyboard";
import {
  fetchOfflineKcPack,
  requestStepScaffoldHint,
  startStepScaffoldSession,
  submitStepScaffoldAnswer,
  type CbmConfidence,
  type LessonPhase,
  type MasteryTier,
  type OfflineKcPackResponse,
  type StepHintRequest,
  type StepHintResponse,
  type StepScaffoldSessionResponse,
  type StepSubmitRequest,
  type StepSubmitResponse,
} from "@/lib/learning-api";
import type { MathInsertMode, MathSymbolItem } from "@/lib/math-input";
import { sanitizeSvg } from "@/lib/svg-sanitize";
import {
  isDesktopViewport,
  isTierSGeometryOrSpatial,
} from "@/lib/viz-kit";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { activeScaffoldStep } from "./scaffold-follow-up";
import { SandboxedKitFrame } from "@/shared/ui/SandboxedKitFrame";

const InterventionDualChoiceModal = dynamic(
  () =>
    import("@/features/director/components/InterventionDualChoiceModal").then(
      (module) => module.InterventionDualChoiceModal,
    ),
  { ssr: false },
);

const ExamVariantPreviewCard = dynamic(
  () =>
    import("@/components/learning/ExamVariantPreviewCard").then(
      (module) => module.ExamVariantPreviewCard,
    ),
  { ssr: false },
);

export interface CounterexamplePreset {
  misconception_code: string;
  subject_id?: string;
  engine?: "html_kit_v2" | "lucern_geom_v1" | string;
  template_id?: string;
  scene_id?: string;
  label_zh?: string;
  label_en?: string;
  values: Record<string, number | string | boolean>;
  counterexample_zh: string;
  counterexample_en: string;
  mutates_mastery?: boolean;
}

const CLIENT_COUNTEREXAMPLE_FALLBACK: Record<string, CounterexamplePreset> = {
  jm_abs_sum_min_mid_err: {
    misconception_code: "jm_abs_sum_min_mid_err",
    subject_id: "j_math",
    engine: "html_kit_v2",
    template_id: "math_numline_abs_v1",
    values: { mode: "abs", a: -2, b: 4, x: 5 },
    counterexample_zh: "把 x 移到区间 [-2, 4] 外侧 x=5 时，|5-(-2)|+|5-4| = 7+1 = 8 > 6，明显大于区间内任意点处的最小值 6。",
    counterexample_en: "At x=5 outside [-2, 4], |5-(-2)|+|5-4| = 7+1 = 8 > 6, strictly larger than the flat minimum 6 on [-2, 4].",
    mutates_mastery: false,
  },
  up_bayes_base_rate_neglect: {
    misconception_code: "up_bayes_base_rate_neglect",
    subject_id: "u_prob",
    engine: "html_kit_v2",
    template_id: "prob_bayes_rect_v1",
    values: { preset: "rare_disease", prior: 1.0, tpr: 99.0, fpr: 5.0 },
    counterexample_zh: "先验仅 1% 时，99% 健康人群的 5% 假阳性人数远超患病者，矩形面积显示阳性后验仅约 16.7%，并非 95% 以上。",
    counterexample_en: "With a 1% prior, 5% false positives among the 99% healthy population swamp true positives: posterior P(disease|+) is only ~16.7%.",
    mutates_mastery: false,
  },
  jp_buoyancy_depth_increase: {
    misconception_code: "jp_buoyancy_depth_increase",
    subject_id: "j_phys",
    engine: "html_kit_v2",
    template_id: "phys_hydro_buoyancy_v1",
    values: { rho_obj: 2.0, depth_cm: 30 },
    counterexample_zh: "物体密度 $2.0\\ \\mathrm{g/cm^3}$ 完全浸没后继续下沉到 $30\\ \\mathrm{cm}$，排开液体体积 $V_{\\text{排}}$ 锁死不再增大，浮力 $F_{\\text{浮}}$ 保持恒定不变。",
    counterexample_en: "Once fully submerged at $\\rho = 2.0\\ \\mathrm{g/cm^3}$, sinking deeper to $30\\ \\mathrm{cm}$ does not increase displaced volume $V_{\\text{disp}}$, so buoyant force stays constant.",
    mutates_mastery: false,
  },
  jp_ohm_local_mismatch: {
    misconception_code: "jp_ohm_local_mismatch",
    subject_id: "j_phys",
    engine: "html_kit_v2",
    template_id: "phys_junior_circuit_em_v1",
    values: { r_rh: 15, fault: "normal" },
    counterexample_zh: "当滑片调至 $15\\ \\Omega$ 时，不可把电源总电压直接除以定值电阻 $R_0$；必须使用同一段导体、同一时刻的 $U$、$I$、$R$。",
    counterexample_en: "At $R_{\\mathrm{rh}} = 15\\ \\Omega$, dividing total source voltage by $R_0$ alone breaks locality; $U$, $I$, and $R$ must belong to the exact same element.",
    mutates_mastery: false,
  },
  jc_ph_curve_add_order_swap: {
    misconception_code: "jc_ph_curve_add_order_swap",
    subject_id: "j_chem",
    engine: "html_kit_v2",
    template_id: "jchem_acid_base_salt_wheel_v1",
    values: { pair: "CuSO4+NaOH", drop_vol_ml: 25 },
    counterexample_zh: "在 $25\\ \\mathrm{mL}$ 节点观察初液与滴加试剂的 $\\mathrm{pH}$ 起点及沉淀量，可区分“碱入酸/盐”与“酸入碱”，避免看反滴加方向。",
    counterexample_en: "Checking initial $\\mathrm{pH}$ at $V=0$ and precipitate state at $25\\ \\mathrm{mL}$ separates adding base into salt from the reversed addition direction.",
    mutates_mastery: false,
  },
  up_ci_one_sided_alpha_half: {
    misconception_code: "up_ci_one_sided_alpha_half",
    subject_id: "u_prob",
    engine: "html_kit_v2",
    template_id: "prob_ci_ht_duality_power_v1",
    values: { tab: "ht", conf: 95, n: 25, alpha: 0.05, delta: 0.8, seed: 11 },
    counterexample_zh: "$\\alpha = 0.05$、$n = 25$ 时，单侧检验把全部 $5\\%$ 尾概率集中于一端（$z_{0.05} = 1.645$），若误用双侧 $\\alpha/2$（$1.96$）会高估拒绝门槛。",
    counterexample_en: "At $\\alpha = 0.05$, $n = 25$, a one-sided bound puts all $5\\%$ tail mass in one tail ($z_{0.05} = 1.645$), whereas using $\\alpha/2$ ($1.96$) over-widens the bound.",
    mutates_mastery: false,
  },
  hb_net_vs_gross_photo: {
    misconception_code: "hb_net_vs_gross_photo",
    subject_id: "h_bio",
    engine: "html_kit_v2",
    template_id: "bio_photo_resp_v1",
    values: { light: 15, resp: 30, perturb: "normal" },
    counterexample_zh: "光照 $15$ 低于呼吸 $30$ 时，总光合速率仍为正，但净光合 $=$ 总光合 $-$ 呼吸 $< 0$（表现为释放 $\\ce{CO2}$），不能把净光合与总光合反置。",
    counterexample_en: "When light $= 15$ and respiration $= 30$, gross photosynthesis is positive while net photosynthesis ($\\text{gross} - \\text{respiration}$) is negative.",
    mutates_mastery: false,
  },
  jm_sqrt_drop_abs: {
    misconception_code: "jm_sqrt_drop_abs",
    subject_id: "j_math",
    engine: "lucern_geom_v1",
    scene_id: "j_math.u08.t02.sqrt_sq_abs",
    values: { x0: -2.5 },
    counterexample_zh: "令 $x_0 = -2.5$，则 $x_0^2 = 6.25$，$\\sqrt{(-2.5)^2} = 2.5 = |x_0|$，而直接写成 $x_0 = -2.5$ 为负，违背算术平方根非负性。",
    counterexample_en: "At $x_0 = -2.5$, $\\sqrt{(-2.5)^2} = 2.5 = |x_0|$ rather than $-2.5$; a principal square root is never negative.",
    mutates_mastery: false,
  },
  jm_tri_side_ineq_eq_ok: {
    misconception_code: "jm_tri_side_ineq_eq_ok",
    subject_id: "j_math",
    engine: "lucern_geom_v1",
    scene_id: "j_math.u06.t01.tri_ineq",
    values: { r: 2.0, ang: 20.0 },
    counterexample_zh: "当短边和等于第三边时，三顶点压成同一条线段（面积 $= 0$），无法围成三角形；必须严格满足两边之和大于第三边。",
    counterexample_en: "When the sum of two shorter sides equals the third, the three points collapse onto one line with zero area; strict inequality is required.",
    mutates_mastery: false,
  },
  jm_pythagoras_hyp_swap: {
    misconception_code: "jm_pythagoras_hyp_swap",
    subject_id: "j_math",
    engine: "lucern_geom_v1",
    scene_id: "j_math.u08.t05.pythagoras_right",
    values: { a: 3.0, b: 4.0 },
    counterexample_zh: "$a = 3, b = 4$ 为直角边时，斜边 $c = \\sqrt{3^2 + 4^2} = 5$；若误把 $4$ 当斜边而算成 $\\sqrt{4^2 - 3^2} = \\sqrt{7}$，会得出错误第三边。",
    counterexample_en: "With legs $a = 3$ and $b = 4$, hypotenuse $c = 5$; swapping $b = 4$ into the hypotenuse slot gives $\\sqrt{16 - 9} = \\sqrt{7}$, violating right-angle geometry.",
    mutates_mastery: false,
  },
  jm_quad_vertex_shift_opp: {
    misconception_code: "jm_quad_vertex_shift_opp",
    subject_id: "j_math",
    engine: "lucern_geom_v1",
    scene_id: "j_math.u11.t08.parabola_vertex_shift",
    values: { a: 1.0, h: -2.0, k: -1.0 },
    counterexample_zh: "$y = (x + 2)^2 - 1$ 即 $y = (x - (-2))^2 + (-1)$，顶点在 $(-2, -1)$（左移 $2$ 个单位），而非 $(+2, -1)$。",
    counterexample_en: "In $y = (x + 2)^2 - 1 = (x - (-2))^2 - 1$, the vertex is at $(-2, -1)$ (shifted left by $2$), not at $(+2, -1)$.",
    mutates_mastery: false,
  },
  jm_circle_tangent_angle: {
    misconception_code: "jm_circle_tangent_angle",
    subject_id: "j_math",
    engine: "lucern_geom_v1",
    scene_id: "j_math.u12.t05.inscribed_angle_arc",
    values: { span: 100.0, ang_p: 120.0 },
    counterexample_zh: "圆心角为 $100^\\circ$ 时，劣弧上同侧圆周角为 $50^\\circ$，而另一侧优弧圆周角为 $130^\\circ$，不可把两倍关系写反或漏掉优劣弧两解。",
    counterexample_en: "For a $100^\\circ$ central angle, the inscribed angle is $50^\\circ$ on the major arc and $130^\\circ$ on the minor arc—never swap the $2\\times$ factor.",
    mutates_mastery: false,
  },
  jm_inv_prop_cross_quadrant: {
    misconception_code: "jm_inv_prop_cross_quadrant",
    subject_id: "j_math",
    engine: "lucern_geom_v1",
    scene_id: "j_math.u13.t04.linear_inv_ineq",
    values: { x0: -1.5 },
    counterexample_zh: "对 $y = k/x\\ (k > 0)$，$x_0 = -1.5 < 0$ 时函数值在第三象限为负，严格小于第一象限任意正值，不能跨象限直接套用单调递减。",
    counterexample_en: "For $y = k/x\\ (k > 0)$, $x_0 = -1.5$ lies in $Q_3$ with $y < 0$, strictly below $Q_1$ points with $x > 0$; monotonicity holds only within each branch.",
    mutates_mastery: false,
  },
  hm_quad_ineq_param_a0_miss: {
    misconception_code: "hm_quad_ineq_param_a0_miss",
    subject_id: "h_math",
    engine: "lucern_geom_v1",
    scene_id: "h_math.u01.t10.param_quad_ineq",
    values: { a: 0.0, x0: 0.5 },
    counterexample_zh: "当二次项系数 $a = 0$ 时，图像不再是开口向上/向下的抛物线，判别式 $\\Delta$ 不再适用，必须单独按一次不等式求解。",
    counterexample_en: "At $a = 0$, the quadratic degenerates into a line; the discriminant test fails and the linear inequality must be solved separately.",
    mutates_mastery: false,
  },
  hm_trig_phase_shift_dir: {
    misconception_code: "hm_trig_phase_shift_dir",
    subject_id: "h_math",
    engine: "lucern_geom_v1",
    scene_id: "h_math.u04.t09.wave_shift_scale",
    values: { phi: -1.0 },
    counterexample_zh: "令 $\\varphi = -1.0$（即 $\\sin(\\omega x - 1)$），图像相对原曲线向右平移，且平移量必须先提取系数 $\\omega$ 后再算 $|\\varphi|/\\omega$。",
    counterexample_en: "With $\\varphi = -1.0$, the wave shifts right (not left), and horizontal shift equals $|\\varphi|/\\omega$ after factoring $\\omega$ out of $x$.",
    mutates_mastery: false,
  },
  hm_circle_tangent_ext_one_line: {
    misconception_code: "hm_circle_tangent_ext_one_line",
    subject_id: "h_math",
    engine: "lucern_geom_v1",
    scene_id: "h_math.u10.t07.circle_two_tangents",
    values: { px: -4.0 },
    counterexample_zh: "过圆外一点 $p_x = -4.0$ 向圆作切线恒有两条对称切线；当其中一条为竖直直线 $x = x_0$ 时，斜率 $k$ 不存在不可漏解。",
    counterexample_en: "An external point at $p_x = -4.0$ always yields two tangents to the circle; if one is vertical ($x = x_0$), slope-intercept form misses it.",
    mutates_mastery: false,
  },
  hm_circum_sphere_center_err: {
    misconception_code: "hm_circum_sphere_center_err",
    subject_id: "h_math",
    engine: "lucern_geom_v1",
    scene_id: "h_math.u07.hm_circum_sphere_center_err",
    values: { h: 4.0 },
    counterexample_zh: "直棱柱高 $h = 4.0$ 时，外接球心距底面高度为 $h/2 = 2.0$，球半径满足 $R^2 = r_{\\text{底}}^2 + (h/2)^2$，而非直接加 $h^2$。",
    counterexample_en: "For a right prism of height $h = 4.0$, the circumsphere center sits at $h/2 = 2.0$ above the base, giving $R^2 = r_{\\text{base}}^2 + (h/2)^2$.",
    mutates_mastery: false,
  },
  hm_solid_cone_frustum_slant: {
    misconception_code: "hm_solid_cone_frustum_slant",
    subject_id: "h_math",
    engine: "lucern_geom_v1",
    scene_id: "h_math.u07.cylinder_cone_frustum",
    values: { R: 2.4, H: 4.0 },
    counterexample_zh: "$R = 2.4, H = 4.0$ 时，直高 $H = 4.0$ 用于计算体积，而侧面积必须用斜高（母线）$l = \\sqrt{(R - r)^2 + H^2} > H$。",
    counterexample_en: "At $R = 2.4$ and $H = 4.0$, volume uses vertical altitude $H = 4.0$ while lateral area requires slant height $l = \\sqrt{(R - r)^2 + H^2} > H$.",
    mutates_mastery: false,
  },
  hm_deriv_secant_vs_tangent: {
    misconception_code: "hm_deriv_secant_vs_tangent",
    subject_id: "h_math",
    engine: "lucern_geom_v1",
    scene_id: "h_math.u13.t01.secant_to_tangent",
    values: { x0: 1.5, h: 1.5 },
    counterexample_zh: "在 $x_0 = 1.5$ 取大步长 $h = 1.5$ 时，两点割线平均斜率明显偏离 $x_0$ 处的瞬时切线斜率，只有 $h \\to 0$ 的极限才是导数。",
    counterexample_en: "At $x_0 = 1.5$ with large $h = 1.5$, the secant slope differs visibly from the tangent slope; only the limit as $h \\to 0$ gives the derivative.",
    mutates_mastery: false,
  },
  hp_mag_circle_center_geom_err: {
    misconception_code: "hp_mag_circle_center_geom_err",
    subject_id: "h_phys",
    engine: "lucern_geom_v1",
    scene_id: "h_phys.u10.cyclotron_spiral",
    values: { R_m: 2.6 },
    counterexample_zh: "设回旋半径 $R_m = 2.6$ 时，速度偏向角严格等于轨迹圆心角（为弦切角的 $2$ 倍），切勿把直径当作半径或把弦切角当圆心角。",
    counterexample_en: "With orbit radius $R_m = 2.6$, the velocity deflection angle equals the central angle (twice the chord-tangent angle), not the diameter.",
    mutates_mastery: false,
  },
  hc_ch4_planar_isomer_err: {
    misconception_code: "hc_ch4_planar_isomer_err",
    subject_id: "h_chem",
    engine: "lucern_geom_v1",
    scene_id: "h_chem.u09.hc_ch4_planar_isomer_err",
    values: {},
    counterexample_zh: "旋转三维正四面体可见 $4$ 个氢顶点两两相邻且完全等价（键角 $109.5^\\circ$），因此 $\\ce{CH2Cl2}$ 只有 $1$ 种结构，不存在平面顺反异构。",
    counterexample_en: "Rotating the 3D $\\ce{CH4}$ tetrahedron ($109.5^\\circ$ angles) shows all four $\\ce{H}$ positions are mutually adjacent and equivalent, so $\\ce{CH2Cl2}$ has only $1$ isomer.",
    mutates_mastery: false,
  },
  uc_multivar_limit_path: {
    misconception_code: "uc_multivar_limit_path",
    subject_id: "u_calc",
    engine: "lucern_geom_v1",
    scene_id: "u_calc.u09.extrema_hessian_saddle",
    values: { c: -1.0 },
    counterexample_zh: "在 $c = -1.0$ 的鞍面曲面处，沿 $x$ 轴与沿 $y$ 轴趋近原点呈现相反弯曲方向，仅靠少数直线路径相等不能断定多元极限或极值成立。",
    counterexample_en: "At $c = -1.0$ on the saddle surface, approaching along the $x$-axis vs $y$-axis behaves oppositely; agreement along lines cannot prove a 2D limit.",
    mutates_mastery: false,
  },
  ul_cauchy_schwarz_eq_cond: {
    misconception_code: "ul_cauchy_schwarz_eq_cond",
    subject_id: "u_linalg",
    engine: "lucern_geom_v1",
    scene_id: "u_linalg.u06.ul_cauchy_schwarz_eq_cond",
    values: { th: 45.0 },
    counterexample_zh: "当两向量夹角 $\\theta = 45^\\circ$（线性无关）时，$|(u, v)| = \\|u\\| \\|v\\| \\cos 45^\\circ < \\|u\\| \\|v\\|$；仅当共线线性相关（$\\theta = 0^\\circ$ 或 $180^\\circ$）才取等号。",
    counterexample_en: "At $\\theta = 45^\\circ$, the vectors are linearly independent so $|\\langle u, v \\rangle| = \\|u\\|\\|v\\|\\cos 45^\\circ < \\|u\\|\\|v\\|$; equality holds only when collinear.",
    mutates_mastery: false,
  },
  ul_congruence_preserves_eigval_err: {
    misconception_code: "ul_congruence_preserves_eigval_err",
    subject_id: "u_linalg",
    engine: "lucern_geom_v1",
    scene_id: "u_linalg.u08.inertia_congruence",
    values: { d1: 1.0, d2: -1.0 },
    counterexample_zh: "作合同变换 $C^T A C$ 时，特征值与迹会随伸缩改变，但正负惯性指数 $(p = 1, q = 1)$ 与二次型双曲形状严格保持不变。",
    counterexample_en: "Under congruence $C^T A C$ with $d_1 = 1.0, d_2 = -1.0$, eigenvalues and trace change while the inertia index $(p = 1, q = 1)$ stays invariant.",
    mutates_mastery: false,
  },
};

function parseEmbeddedCounterexamplePresets(
  html?: string | null,
): Record<string, CounterexamplePreset> {
  if (!html) return {};
  const match = html.match(/data-counterexample-presets=(?:"([^"]*)"|'([^']*)')/i);
  const rawAttr = match?.[1] ?? match?.[2];
  if (!rawAttr) return {};
  try {
    const decoded = rawAttr
      .replace(/&quot;/g, '"')
      .replace(/&#39;/g, "'")
      .replace(/&lt;/g, "<")
      .replace(/&gt;/g, ">")
      .replace(/&amp;/g, "&");
    const parsed = JSON.parse(decoded) as unknown;
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
      return parsed as Record<string, CounterexamplePreset>;
    }
  } catch {
    return {};
  }
  return {};
}

type StepSubmitWithInterventionResponse = StepSubmitResponse & {
  intervention_prompt?: InterventionDualChoicePrompt | null;
  counterexample_preset?: CounterexamplePreset | null;
};

export interface StepScaffoldCardProps {
  pathId: string;
  session: StepScaffoldSessionResponse;
  activeKcId?: string;
  onSessionChange?: (next: StepScaffoldSessionResponse) => void;
  onStepSubmitted?: (res: StepSubmitResponse, request: StepSubmitRequest) => void;
  onCompleted?: (res: StepSubmitResponse) => void;
  onStartMode?: (mode: "L0" | "L1" | "L2") => void;
  onStartPracticeMode?: () => void;
  onSubmitStep?: (req: StepSubmitRequest) => Promise<StepSubmitResponse>;
  onRequestHint?: (req: StepHintRequest) => Promise<StepHintResponse>;
  nextRecommendedPoint?: {
    id: string;
    name: string;
    moduleName?: string;
    isNextModule?: boolean;
  } | null;
  onContinueNextPoint?: (kcId: string) => void;
  onGoToTodayReview?: () => void;
  onAskTutorDeepDive?: (prompt: string) => void;
  embeddedScaffoldSpec?: EmbeddedMathBlankSpec | null;
  p1HookPreset?: IntuitionHookPreset | null;
  workspaceId?: string;
  className?: string;
}

const LESSON_PHASES: readonly LessonPhase[] = [
  "p1_hook",
  "p2_build",
  "p3_l0_demo",
  "p4_l1_scaffold",
  "p5_l2_transfer",
];

function masteryTierTone(tier: MasteryTier): string {
  switch (tier) {
    case "verified_mastered":
    case "provisional_mastered":
      return "bg-[var(--success-surface)] text-[var(--success-foreground)]";
    case "practiced_assisted":
      return "bg-[var(--info-surface)] text-[var(--info-foreground)]";
    case "placement_provisional":
      return "bg-[var(--accent)] text-[var(--accent-foreground)]";
    case "unseen":
    default:
      return "bg-[var(--muted)] text-[var(--muted-foreground)]";
  }
}

const UNICODE_SUB_MAP: Record<string, string> = {
  "0": "₀", "1": "₁", "2": "₂", "3": "₃", "4": "₄",
  "5": "₅", "6": "₆", "7": "₇", "8": "₈", "9": "₉",
  "+": "₊", "-": "₋", "=": "₌", "(": "₍", ")": "₎",
  a: "ₐ", e: "ₑ", o: "ₒ", x: "ₓ", h: "ₕ", k: "ₖ",
  l: "ₗ", m: "ₘ", n: "ₙ", p: "ₚ", s: "ₛ", t: "ₜ",
  i: "ᵢ", j: "ⱼ", r: "ᵣ", u: "ᵤ", v: "ᵥ",
};

const UNICODE_SUP_MAP: Record<string, string> = {
  "0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴",
  "5": "⁵", "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹",
  "+": "⁺", "-": "⁻", "=": "⁼", "(": "⁽", ")": "⁾",
  n: "ⁿ", i: "ⁱ",
};

function toUnicodeScript(raw: string, map: Record<string, string>): string | null {
  const chars = Array.from(raw);
  if (chars.length === 0) return null;
  const mapped: string[] = [];
  for (const ch of chars) {
    const m = map[ch];
    if (!m) return null;
    mapped.push(m);
  }
  return mapped.join("");
}

function normalizeStageLabel(raw: string): string {
  if (!raw) return raw;
  // Preserve any existing $...$ math spans untouched
  return raw
    .split(/(\$[^$\n]+\$)/g)
    .map((part, idx) => {
      if (idx % 2 === 1) return part;
      return part
        .replace(/,,+/g, ", …, ")
        .replace(/([A-Za-z0-9\u0370-\u03ff)])_\{([^}]+)\}/g, (m, prev: string, sub: string) => {
          const uni = toUnicodeScript(sub, UNICODE_SUB_MAP);
          return uni ? `${prev}${uni}` : m;
        })
        .replace(/([A-Za-z0-9\u0370-\u03ff)])_([0-9nijkmaeo+\-]+)/g, (m, prev: string, sub: string) => {
          const uni = toUnicodeScript(sub, UNICODE_SUB_MAP);
          return uni ? `${prev}${uni}` : m;
        })
        .replace(/([A-Za-z0-9\u0370-\u03ff)])\^\{([^}]+)\}/g, (m, prev: string, sup: string) => {
          const uni = toUnicodeScript(sup, UNICODE_SUP_MAP);
          return uni ? `${prev}${uni}` : m;
        })
        .replace(/([A-Za-z0-9\u0370-\u03ff)])\^([+-]?\d+|[+-]|[ni])/g, (m, prev: string, sup: string) => {
          const uni = toUnicodeScript(sup, UNICODE_SUP_MAP);
          return uni ? `${prev}${uni}` : m;
        })
        .replace(/=\s*Lambda\b/g, "= Λ")
        .replace(/\s{2,}/g, " ")
        .trim();
    })
    .join("");
}

function extractHtmlTitle(rawHtml?: string | null): string {
  const match = (rawHtml || "").match(/<title\b[^>]*>([\s\S]*?)<\/title>/i);
  if (!match?.[1]) return "";
  return match[1]
    .replace(/<[^>]+>/g, "")
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/\s+/g, " ")
    .trim();
}

function stripActiveTitleFormulas(rawTitle: string): string {
  const original = (rawTitle || "").trim();
  if (!original) return "";
  const cleaned = original
    .replace(/[（(][^()（）]*=[^()（）]*[）)]/g, " ")
    .replace(/\$\$[^$]*=[^$]*\$\$|\$[^$]*=[^$]*\$/g, " ")
    .replace(/[（(]\s*[）)]/g, " ")
    .replace(/\s+/g, " ")
    .replace(/^[\s·—\-:：,，、]+|[\s·—\-:：,，、]+$/g, "")
    .trim();
  return cleaned || original;
}

// Earlier worked examples used Chinese text in place of Markdown. Keep a
// deliberate empty Markdown field, and tolerate steps that only have a note.
function exampleMarkdown(current: unknown, legacy: unknown): string {
  if (typeof current === "string") return current;
  return typeof legacy === "string" ? legacy : "";
}

// Some lessons supply the same explanation as both a calculation and a note.
// Match complete paragraphs or sentences only. A shared formula is not a match.
function repeatsExplanation(text: string, note: string) {
  const key = (value: string) => value.trim().replace(/\s+/g, " ");
  const target = key(note);
  if (!target) return false;
  if (key(text) === target) return true;
  return text.split(/\r?\n\s*\r?\n/).some((paragraph) => {
    const line = key(paragraph);
    if (line === target) return true;
    if (!line.startsWith(target)) return false;
    return /[。！？]$/.test(target) ||
      (/[.!?]$/.test(target) && line[target.length] === " ");
  });
}

function hintText(hint: StepHintResponse, zh: boolean) {
  const prompt = (zh ? hint.prompt_zh : hint.prompt_en || hint.prompt_zh).trim();
  if (hint.kind !== "worked_step") return { prompt, work: "", why: "" };

  const work = hint.worked_step?.trim() ?? "";
  const why = hint.why_zh?.trim() ?? "";
  const instruction = repeatsExplanation(work, prompt) ? "" : prompt;
  return {
    prompt: instruction,
    work: repeatsExplanation(instruction, work) ? "" : work,
    why: repeatsExplanation(work, why) || repeatsExplanation(prompt, why) ? "" : why,
  };
}

function normalizeOptions(
  options: string[] | Record<string, string>,
): Array<{ key: string; label: string }> {
  if (Array.isArray(options)) {
    return options.map((opt) => ({ key: opt, label: opt }));
  }
  return Object.entries(options || {}).map(([key, label]) => ({ key, label }));
}

function splitAnalogyLines(
  text: string,
): Array<{ text: string; isWarning: boolean }> {
  return text
    .split(/\r?\n/)
    .flatMap((line) => {
      const trimmed = line.trim();
      if (!trimmed) return [];
      const warnIdx = trimmed.indexOf("⚠️");
      if (warnIdx > 0) {
        return [
          { text: trimmed.slice(0, warnIdx).trim(), isWarning: false },
          { text: trimmed.slice(warnIdx).trim(), isWarning: true },
        ];
      }
      return [{ text: trimmed, isWarning: trimmed.includes("⚠️") }];
    });
}

// Keep toggling an offline explanation independent of answer inputs,
// diagrams and the current grading state in the rest of the scaffold.
function StepConceptCard({ feynmanCard }: {
  feynmanCard: NonNullable<OfflineKcPackResponse["feynman_card"]>;
}) {
  const { t } = useTranslation();
  const panelId = useId();
  const [feynmanOpen, setFeynmanOpen] = useState(false);
  const feynmanPitfalls = useMemo(
    () =>
      (feynmanCard?.top3_pitfalls_zh ?? [])
        .filter((item) => Boolean(item?.tip_zh?.trim()))
        .slice(0, 3),
    [feynmanCard],
  );
  const hasFeynmanCard = Boolean(
    (feynmanCard.intuition_30s_zh?.trim() ||
        feynmanCard.why_invent_zh?.trim() ||
        feynmanCard.boundary_counterexample_zh?.trim() ||
        feynmanPitfalls.length > 0),
  );
  if (!hasFeynmanCard) return null;
  return (
    <div className="overflow-hidden rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)]">
      <button
        type="button"
        data-testid="step-feynman-toggle"
        aria-expanded={feynmanOpen}
        aria-controls={panelId}
        onClick={() => setFeynmanOpen((prev) => !prev)}
        className="flex min-h-[44px] w-full items-center justify-between gap-2 px-3 py-1.5 text-left text-[13px] font-medium text-[var(--foreground)] transition-colors duration-150 motion-reduce:transition-none hover:bg-[var(--card)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[var(--ring)] sm:min-h-[36px]"
      >
        <span className="inline-flex items-center gap-1.5">
          <Lightbulb
            size={14}
            aria-hidden="true"
            className="shrink-0 text-[var(--primary)]"
          />
          <span>{t("phase4_5.feynman.toggleLabel")}</span>
        </span>
        <span className="inline-flex items-center gap-1 text-[12px] text-[var(--muted-foreground)]">
          <span>
            {feynmanOpen
              ? t("phase4_5.feynman.collapse")
              : t("phase4_5.feynman.expand")}
          </span>
          <ChevronDown
            size={14}
            aria-hidden="true"
            className={`transition-transform duration-150 motion-reduce:transition-none ${
              feynmanOpen ? "rotate-180" : ""
            }`}
          />
        </span>
      </button>
      {/* Typeset the short concept card with its asynchronous offline pack.
          The toggle only changes visibility, without re-parsing formulas. */}
      <div
        id={panelId}
        hidden={!feynmanOpen}
        data-testid="step-feynman-panel"
        className="space-y-2.5 border-t border-[var(--border)] bg-[var(--card)] px-3.5 py-3 text-[13px] leading-[1.6] text-[var(--foreground)]"
      >
        {feynmanCard.intuition_30s_zh?.trim() ? (
          <div>
            <div className="text-[12px] font-semibold text-[var(--foreground-secondary)]">
              {t("phase4_5.feynman.intuitionLabel")}
            </div>
            <p className="mt-0.5">
              <InlineMathText
                text={feynmanCard.intuition_30s_zh}
                inlineDisplayMath
              />
            </p>
          </div>
        ) : null}
        {feynmanCard.why_invent_zh?.trim() ? (
          <div>
            <div className="text-[12px] font-semibold text-[var(--foreground-secondary)]">
              {t("phase4_5.feynman.whyInventLabel")}
            </div>
            <p className="mt-0.5">
              <InlineMathText
                text={feynmanCard.why_invent_zh}
                inlineDisplayMath
              />
            </p>
          </div>
        ) : null}
        {feynmanCard.boundary_counterexample_zh?.trim() ? (
          <div>
            <div className="text-[12px] font-semibold text-[var(--foreground-secondary)]">
              {t("phase4_5.feynman.boundaryLabel")}
            </div>
            <p className="mt-0.5">
              <InlineMathText
                text={feynmanCard.boundary_counterexample_zh}
                inlineDisplayMath
              />
            </p>
          </div>
        ) : null}
        {feynmanPitfalls.length > 0 ? (
          <div>
            <div className="text-[12px] font-semibold text-[var(--foreground-secondary)]">
              {t("phase4_5.feynman.pitfallsLabel")}
            </div>
            <ul className="mt-1 list-disc space-y-1 pl-4">
              {feynmanPitfalls.map((item) => (
                <li key={item.code || item.tip_zh}>
                  <InlineMathText
                    text={item.tip_zh}
                    inlineDisplayMath
                  />
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
    </div>
  );
}

// An offline explanation is local to this step. Switching it should not
// render the active exercise, reset its answer or update any remote hint.
function StepOfflineGuidance({
  pack,
  stepId,
  submit,
  hint,
}: {
  pack: OfflineKcPackResponse | null;
  stepId: string;
  submit: ReactNode;
  hint: ReactNode;
}) {
  const { t } = useTranslation();
  const [offlineChipMode, setOfflineChipMode] = useState<
    "why" | "analogy" | null
  >(null);
  const stepBranch = pack?.step_branches?.[stepId];
  const branch = stepBranch ?? pack?.step_branches?.s1;
  const whyStepText = branch?.why_this_step_zh?.trim() || "";
  const analogyText = branch?.everyday_analogy_zh?.trim() || "";
  // Older packs sometimes store the lesson introduction under a step ID.
  // Name that scope accurately and leave the graded per-step hints separate.
  const card = pack?.feynman_card;
  const sharedLesson = !stepBranch || (!!whyStepText && (
    whyStepText === card?.intuition_30s_zh?.trim() ||
    whyStepText === card?.why_invent_zh?.trim()
  ));
  const whyLabel = sharedLesson
    ? t("phase4_5.stepCard.lessonPrinciple")
    : t("phase4_5.stepCard.whyThisStepBtn");
  const analogyLabel = sharedLesson
    ? t("phase4_5.stepCard.lessonAnalogy")
    : t("phase4_5.stepCard.analogyBtn");
  const whyHeading = sharedLesson ? whyLabel : t("phase4_5.stepCard.whyThisStepHeading");
  const analogyHeading = sharedLesson ? analogyLabel : t("phase4_5.stepCard.analogyHeading");
  const isContinuedAnalogy =
    stepId !== "s1" && !!analogyText &&
    analogyText === pack?.step_branches?.s1?.everyday_analogy_zh?.trim();
  const analogyParts = useMemo(
    () => (analogyText ? splitAnalogyLines(analogyText) : []),
    [analogyText],
  );

  return (
    <>
      {(offlineChipMode === "why" && whyStepText) ||
      (offlineChipMode === "analogy" && analogyText) ? (
        <div
          data-testid="step-offline-guidance-box"
          className="space-y-2 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] p-3 text-[13px] leading-[1.6] text-[var(--foreground)] transition-colors duration-150 motion-reduce:transition-none"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-[12px] font-semibold text-[var(--foreground-secondary)]">
              {offlineChipMode === "why"
                ? whyHeading
                : analogyHeading}
            </span>
            {offlineChipMode === "analogy" && isContinuedAnalogy ? (
              <span
                data-testid="step-offline-continued-analogy-badge"
                className="inline-flex items-center rounded-[var(--dt-radius-sm)] bg-[var(--muted)] px-1.5 py-0.5 text-[12px] font-medium text-[var(--muted-foreground)]"
              >
                {t("phase4_5.stepCard.continuedAnalogyBadge")}
              </span>
            ) : null}
          </div>
          {offlineChipMode === "why" ? (
            <p>
              <InlineMathText
                text={whyStepText}
                inlineDisplayMath
              />
            </p>
          ) : (
            <div className="space-y-1.5">
              {analogyParts.map((part, idx) =>
                part.isWarning ? (
                  <div
                    key={idx}
                    data-testid="step-offline-analogy-warning"
                    className="rounded-[var(--dt-radius-sm)] border border-[var(--warning)] bg-[var(--warning-surface)] px-2.5 py-1.5 text-[12.5px] leading-5 text-[var(--warning-foreground)]"
                  >
                    <InlineMathText
                      text={part.text}
                      inlineDisplayMath
                    />
                  </div>
                ) : (
                  <p key={idx}>
                    <InlineMathText
                      text={part.text}
                      inlineDisplayMath
                    />
                  </p>
                ),
              )}
            </div>
          )}
        </div>
      ) : null}

      <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
        {submit}
        <div className="flex flex-wrap items-center gap-1.5">
          {whyStepText ? (
            <button
              type="button"
              data-testid="step-offline-why-btn"
              aria-pressed={offlineChipMode === "why"}
              onClick={() =>
                setOfflineChipMode((prev) =>
                  prev === "why" ? null : "why",
                )
              }
              className={`inline-flex min-h-[44px] items-center rounded-[var(--dt-radius-md)] border px-2.5 py-1 text-[12.5px] font-medium transition-colors duration-150 motion-reduce:transition-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] sm:min-h-[34px] ${
                offlineChipMode === "why"
                  ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                  : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground-secondary)] hover:border-[var(--primary)] hover:text-[var(--foreground)]"
              }`}
            >
              {whyLabel}
            </button>
          ) : null}
          {analogyText ? (
            <button
              type="button"
              data-testid="step-offline-analogy-btn"
              aria-pressed={offlineChipMode === "analogy"}
              onClick={() =>
                setOfflineChipMode((prev) =>
                  prev === "analogy" ? null : "analogy",
                )
              }
              className={`inline-flex min-h-[44px] items-center rounded-[var(--dt-radius-md)] border px-2.5 py-1 text-[12.5px] font-medium transition-colors duration-150 motion-reduce:transition-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] sm:min-h-[34px] ${
                offlineChipMode === "analogy"
                  ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                  : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground-secondary)] hover:border-[var(--primary)] hover:text-[var(--foreground)]"
              }`}
            >
              {analogyLabel}
            </button>
          ) : null}
          {hint}
        </div>
      </div>
    </>
  );
}

export function StepScaffoldCard({
  pathId,
  session,
  activeKcId,
  onSessionChange,
  onStepSubmitted,
  onCompleted,
  onStartMode,
  onStartPracticeMode,
  onSubmitStep,
  onRequestHint,
  nextRecommendedPoint,
  onContinueNextPoint,
  onGoToTodayReview,
  onAskTutorDeepDive,
  embeddedScaffoldSpec = null,
  p1HookPreset = null,
  workspaceId,
  className = "",
}: StepScaffoldCardProps) {
  const { t, i18n } = useTranslation();
  const zh = !String(i18n?.language ?? "zh")
    .toLowerCase()
    .startsWith("en");
  const language: "zh" | "en" = zh ? "zh" : "en";

  const [localSession, setLocalSession] =
    useState<StepScaffoldSessionResponse>(session);
  const [answer, setAnswer] = useState("");
  const [blankValues, setBlankValues] = useState<Record<string, string>>({});
  const [confidence, setConfidence] = useState<CbmConfidence | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [hintLoading, setHintLoading] = useState(false);
  const [activeHint, setActiveHint] = useState<StepHintResponse | null>(null);
  const hintContent = activeHint ? hintText(activeHint, zh) : null;
  const hintId = useId();
  const [subAnswer, setSubAnswer] = useState("");
  const [subChecking, setSubChecking] = useState(false);
  const stepRequestPending = submitting || hintLoading || subChecking;
  const [remediation, setRemediation] = useState<{
    tag: string;
    bridge: string;
    rollback: boolean;
    socraticGuidance?: string;
    counterexamplePreset?: CounterexamplePreset | null;
  } | null>(null);
  const [counterexampleParams, setCounterexampleParams] = useState<Record<
    string,
    number | string | boolean
  > | null>(null);
  const [appliedCounterexample, setAppliedCounterexample] =
    useState<CounterexamplePreset | null>(null);
  const [challengeBadge, setChallengeBadge] = useState<{
    sceneId: string;
    passed: boolean;
  } | null>(null);
  const [offlinePack, setOfflinePack] = useState<OfflineKcPackResponse | null>(
    null,
  );
  const [kaoyanMultiOpen, setKaoyanMultiOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [diagramOpen, setDiagramOpen] = useState<boolean>(
    () => isDesktopViewport() && isTierSGeometryOrSpatial(session),
  );
  const [guidancePolicy, setGuidancePolicy] = useState<GuidancePolicySettings | null>(null);
  const [workedExample, setWorkedExample] = useState<RevealWorkedExampleResponse | null>(null);
  const [workedExampleRevealedCount, setWorkedExampleRevealedCount] = useState(1);
  const [demoRevealedCount, setDemoRevealedCount] = useState(1);
  const [revealingExample, setRevealingExample] = useState(false);
  const [remixLoading, setRemixLoading] = useState(false);
  const [strictLockNotice, setStrictLockNotice] = useState(false);
  const [fireCreditedLabels, setFireCreditedLabels] = useState<string[]>([]);
  const [examVariantsDeck, setExamVariantsDeck] = useState<Record<string, unknown> | null>(null);
  const [examVariantsDismissed, setExamVariantsDismissed] = useState(false);
  const [interventionPrompt, setInterventionPrompt] =
    useState<InterventionDualChoicePrompt | null>(null);
  const [interventionOpen, setInterventionOpen] = useState(false);
  const cardRootRef = useRef<HTMLElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const prevSessionKeyRef = useRef(`${session.session_id}:${session.mode}`);
  const prevDiagramKeyRef = useRef(
    `${session.session_id}:${session.mode}:${session.visualizer_html || ""}`,
  );

  useEffect(() => {
    setLocalSession(session);
    const nextKey = `${session.session_id}:${session.mode}`;
    if (prevSessionKeyRef.current !== nextKey) {
      prevSessionKeyRef.current = nextKey;
      setAnswer("");
      setBlankValues({});
      setConfidence(null);
      setActiveHint(null);
      setSubAnswer("");
      setRemediation(null);
      setCounterexampleParams(null);
      setAppliedCounterexample(null);
      setChallengeBadge(null);
      setKaoyanMultiOpen(false);
      setError(null);
      setWorkedExample(null);
      setWorkedExampleRevealedCount(1);
      setDemoRevealedCount(1);
      setStrictLockNotice(false);
      setFireCreditedLabels([]);
      setExamVariantsDeck(null);
      setExamVariantsDismissed(false);
      setInterventionPrompt(null);
      setInterventionOpen(false);
    }
    const nextDiagramKey = `${session.session_id}:${session.mode}:${session.visualizer_html || ""}`;
    if (prevDiagramKeyRef.current !== nextDiagramKey) {
      prevDiagramKeyRef.current = nextDiagramKey;
      setDiagramOpen(isDesktopViewport() && isTierSGeometryOrSpatial(session));
    }
  }, [session]);

  useEffect(() => {
    let active = true;
    void getGuidancePolicy()
      .then((res) => {
        if (active && res) setGuidancePolicy(res);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  const activeStep = useMemo(() => activeScaffoldStep(localSession), [localSession]);

  useEffect(() => {
    const kcId = (localSession.atlas_kc_id || "").trim();
    setOfflinePack(null);
    if (!kcId) return;
    let active = true;
    void fetchOfflineKcPack(kcId, workspaceId).then((pack) => {
      if (active) setOfflinePack(pack);
    });
    return () => {
      active = false;
    };
  }, [localSession.atlas_kc_id, workspaceId]);

  useEffect(() => {
    setBlankValues({});
  }, [activeStep?.step_id]);

  const activeEmbeddedSpec = useMemo<EmbeddedMathBlankSpec | null>(() => {
    if (embeddedScaffoldSpec) return embeddedScaffoldSpec;
    if (!activeStep) return null;
    return detectEmbeddedScaffoldFromStep(activeStep, language);
  }, [activeStep, embeddedScaffoldSpec, language]);

  const activeEmbeddedSlots = useMemo(
    () => (activeEmbeddedSpec ? collectBlankSlots(activeEmbeddedSpec) : []),
    [activeEmbeddedSpec],
  );
  // If a weak-model embedded spec degrades to a plain fallback input (0 slots),
  // rely on non-empty `answer` so the user is never stuck with a disabled Submit button.
  const allEmbeddedFilled =
    activeEmbeddedSlots.length === 0
      ? Boolean(answer.trim())
      : activeEmbeddedSlots.every((slot) => Boolean((blankValues[slot.id] ?? "").trim()));

  const resolvedP1HookPreset = useMemo<IntuitionHookPreset | null>(() => {
    if (p1HookPreset) return p1HookPreset;
    if (localSession.phase !== "p1_hook") return null;
    return resolveIntuitionHookPreset({ subjectId: localSession.subject_id });
  }, [localSession.phase, localSession.subject_id, p1HookPreset]);


  const isIndependentCheck =
    localSession.mode === "L2" ||
    localSession.cbm_required ||
    localSession.phase === "p5_l2_transfer";
  const isWorkedDemo = localSession.mode === "L0";
  const currentPhaseIdx = Math.max(
    0,
    LESSON_PHASES.indexOf(localSession.phase),
  );
  const stemText = zh
    ? localSession.stem_zh
    : localSession.stem_en || localSession.stem_zh;
  const rawTitle = localSession.kc_name_zh || t("phase1_ui.stepCard.title");
  const displayTitle =
    !localSession.completed && !isWorkedDemo
      ? stripActiveTitleFormulas(rawTitle)
      : rawTitle;
  const sanitizedDiagramSvg = useMemo(
    () => (localSession.diagram_svg?.trim() ? sanitizeSvg(localSession.diagram_svg) : ""),
    [localSession.diagram_svg],
  );
  const hasDiagramSvg = Boolean(sanitizedDiagramSvg);
  const hasVisualizerHtml = Boolean(localSession.visualizer_html?.trim());
  const showStaticDiagram = hasDiagramSvg && !hasVisualizerHtml;
  const conceptLabName = useMemo(
    () => extractHtmlTitle(localSession.visualizer_html),
    [localSession.visualizer_html],
  );
  // Offline packs group several examples by topic. A topic match alone
  // cannot make another exercise's hint or worked solution the current one.
  const enrichment = localSession.kaoyan_enrichment;
  const kaoyanEnrichment =
    enrichment?.kc_id === localSession.atlas_kc_id && (!isIndependentCheck || localSession.completed)
      ? enrichment
      : null;
  const belongsToTopic = (item: { sub_kc_id?: string }) =>
    !item.sub_kc_id || item.sub_kc_id === localSession.atlas_kc_id;
  const matchesStem = (stem?: string) =>
    !!stem?.trim() && stem.replace(/\s+/g, "") === localSession.stem_zh.replace(/\s+/g, "");
  const matchesHint = (item: { sub_kc_id?: string; stem_zh?: string }) =>
    belongsToTopic(item) && (!item.stem_zh?.trim() || matchesStem(item.stem_zh));
  const kaoyanStep0 = kaoyanEnrichment?.step0_trees?.find(matchesHint);
  const kaoyanTrap = kaoyanEnrichment?.traps?.find(matchesHint);
  const examples = kaoyanEnrichment?.multi_method_cards?.filter(belongsToTopic) ?? [];
  const sameProblem = examples.filter((card) => matchesStem(card.mini_example_stem_zh));
  const relatedOnly = sameProblem.length === 0;
  const kaoyanMultiCards = relatedOnly ? examples : sameProblem;
  const stageLabel = normalizeStageLabel(
    conceptLabName
      ? t("phase4_5.stepCard.conceptLabTitle", { title: conceptLabName })
      : t("phase4_5.stepCard.diagramStageTitle"),
  );

  const updateSession = (next: StepScaffoldSessionResponse) => {
    setLocalSession(next);
    onSessionChange?.(next);
  };

  const handleInsertSymbol = (
    item: MathSymbolItem,
    options?: { mode?: MathInsertMode },
  ) => {
    const token =
      options?.mode === "unicode" && item.unicode
        ? item.unicode
        : item.latex.replace(/\$\d+/g, "");
    const el = inputRef.current;
    if (!el) {
      setAnswer((prev) => prev + token);
      return;
    }
    const start = el.selectionStart ?? answer.length;
    const end = el.selectionEnd ?? answer.length;
    const next = answer.slice(0, start) + token + answer.slice(end);
    setAnswer(next);
    requestAnimationFrame(() => {
      el.focus();
      const pos = start + token.length;
      el.setSelectionRange(pos, pos);
    });
  };

  const handleRequestHint = async () => {
    if (!activeStep || stepRequestPending || isIndependentCheck) return;
    if (!localSession.can_use_hints || activeStep.hint_level_used >= activeStep.max_hints) return;
    const nextLevel = Math.min(3, (activeStep.hint_level_used || 0) + 1) as
      | 1
      | 2
      | 3;
    setHintLoading(true);
    setError(null);
    try {
      const req: StepHintRequest = {
        session_id: localSession.session_id,
        step_id: activeStep.step_id,
        level: nextLevel,
        language,
      };
      const hintRes = onRequestHint
        ? await onRequestHint(req)
        : await requestStepScaffoldHint(localSession.session_id, req, workspaceId);
      setActiveHint(hintRes);
      setSubAnswer("");
      const updatedSteps = localSession.steps.map((step) =>
        step.step_id === activeStep.step_id
          ? {
              ...step,
              hint_level_used: Math.max(
                step.hint_level_used,
                hintRes.hint_level_used,
              ),
            }
          : step,
      );
      updateSession({
        ...localSession,
        hint_levels_used: {
          ...localSession.hint_levels_used,
          [activeStep.step_id]: hintRes.hint_level_used,
        },
        steps: updatedSteps,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setHintLoading(false);
    }
  };

  const editSubAnswer = (value: string) => {
    setSubAnswer(value);
    if (activeHint?.sub_answer_checked) {
      setActiveHint({ ...activeHint, sub_answer_checked: false, sub_answer_correct: null });
    }
  };

  const handleVerifySubScaffold = async (overrideAnswer?: string) => {
    if (!activeStep || !activeHint || stepRequestPending) return;
    const val = (overrideAnswer ?? subAnswer).trim();
    if (!val) return;
    setSubChecking(true);
    setError(null);
    try {
      const req: StepHintRequest = {
        session_id: localSession.session_id,
        step_id: activeStep.step_id,
        level: 2,
        sub_answer: val,
        language,
      };
      const hintRes = onRequestHint
        ? await onRequestHint(req)
        : await requestStepScaffoldHint(localSession.session_id, req, workspaceId);
      setActiveHint(hintRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSubChecking(false);
    }
  };

  const handleSubmitStep = async () => {
    if (!activeStep || stepRequestPending || !answer.trim()) return;
    if (isIndependentCheck && !confidence) return;
    setSubmitting(true);
    setError(null);
    setRemediation(null);
    setAppliedCounterexample(null);
    try {
      const req: StepSubmitRequest = {
        session_id: localSession.session_id,
        step_id: activeStep.step_id,
        answer: answer.trim(),
        ...(isIndependentCheck && confidence ? { confidence } : {}),
        ...(subAnswer.trim() ? { sub_scaffold_answer: subAnswer.trim() } : {}),
        language,
      };
      const res = (onSubmitStep
        ? await onSubmitStep(req)
        : await submitStepScaffoldAnswer(
            localSession.session_id,
            req,
            workspaceId,
          )) as StepSubmitWithInterventionResponse;
      onStepSubmitted?.(res, req);

      if (res.is_correct) {
        const hasRemainingSteps = localSession.steps.some(
          (step) => step.step_id !== activeStep.step_id && !step.completed,
        );
        const shouldResetStepsForTransfer =
          !res.session_completed &&
          res.phase === "p5_l2_transfer" &&
          !hasRemainingSteps;
        const updatedSteps = localSession.steps.map((step) =>
          shouldResetStepsForTransfer
            ? { ...step, completed: false }
            : step.step_id === activeStep.step_id
              ? {
                  ...step,
                  completed: true,
                  hint_level_used: Math.max(
                    step.hint_level_used,
                    res.hint_level_used,
                  ),
                }
              : step,
        );
        const completedIds = shouldResetStepsForTransfer
          ? []
          : Array.from(
              new Set([...localSession.completed_step_ids, activeStep.step_id]),
            );
        const nextSession: StepScaffoldSessionResponse = {
          ...localSession,
          phase: res.phase,
          mastery_tier: res.mastery_tier,
          current_step_index: shouldResetStepsForTransfer
            ? 0
            : res.next_step_index,
          completed_step_ids: completedIds,
          steps: updatedSteps,
          completed: res.session_completed,
          independent_pass: res.independent_pass,
          ...(shouldResetStepsForTransfer
            ? { cbm_required: true, can_use_hints: false }
            : {}),
        };
        updateSession(nextSession);
        setAnswer("");
        setBlankValues({});
        setActiveHint(null);
        setSubAnswer("");
        setConfidence(null);
        setCounterexampleParams(null);
        setAppliedCounterexample(null);
        if (res.session_completed) {
          if (res.independent_pass && Array.isArray(res.fire_credited_labels) && res.fire_credited_labels.length > 0) {
            setFireCreditedLabels(res.fire_credited_labels);
          }
          if (res.exam_variants && typeof res.exam_variants === "object") {
            setExamVariantsDeck(res.exam_variants);
            setExamVariantsDismissed(false);
          }
          onCompleted?.(res);
        }
      } else {
        const bridge = zh
          ? res.bridge_zh || res.feedback_zh
          : res.bridge_en || res.bridge_zh || res.feedback_en || res.feedback_zh;
        const hasRollback = Boolean(res.rollback_target_phase);
        const misconceptionCode = (res.misconception_code || "").trim();
        const embeddedPresets = parseEmbeddedCounterexamplePresets(
          localSession.visualizer_html,
        );
        const counterexamplePreset =
          res.counterexample_preset ??
          (misconceptionCode
            ? embeddedPresets[misconceptionCode] ??
              CLIENT_COUNTEREXAMPLE_FALLBACK[misconceptionCode] ??
              null
            : null);
        const socraticGuidance =
          misconceptionCode &&
          offlinePack?.misconception_branches?.[misconceptionCode]?.socratic_zh?.trim()
            ? offlinePack.misconception_branches[misconceptionCode].socratic_zh.trim()
            : undefined;
        setRemediation({
          tag: res.misconception_tag_zh || t("phase1_ui.stepCard.remediationTitle"),
          bridge,
          rollback: hasRollback,
          ...(socraticGuidance ? { socraticGuidance } : {}),
          counterexamplePreset,
        });
        if (res.intervention_prompt) {
          setInterventionPrompt(res.intervention_prompt);
          setInterventionOpen(true);
        }
        if (hasRollback) {
          setConfidence(null);
          const rollbackStepIndex = res.rollback_step_index;
          const rolledBackSteps =
            typeof rollbackStepIndex === "number"
              ? localSession.steps.map((step) =>
                  step.step_index >= rollbackStepIndex
                    ? { ...step, completed: false }
                    : step,
                )
              : localSession.steps;
          const rolledBackCompletedIds =
            typeof rollbackStepIndex === "number"
              ? localSession.completed_step_ids.filter((id) => {
                  const matched = localSession.steps.find(
                    (step) => step.step_id === id,
                  );
                  return matched ? matched.step_index < rollbackStepIndex : true;
                })
              : localSession.completed_step_ids;
          updateSession({
            ...localSession,
            phase: res.rollback_target_phase || res.phase,
            current_step_index:
              typeof rollbackStepIndex === "number"
                ? Math.max(0, rollbackStepIndex - 1)
                : localSession.current_step_index,
            steps: rolledBackSteps,
            completed_step_ids: rolledBackCompletedIds,
          });
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSubmitting(false);
    }
  };

  const handleSubmitStepRef = useRef(handleSubmitStep);
  handleSubmitStepRef.current = handleSubmitStep;
  const handleRequestHintRef = useRef(handleRequestHint);
  handleRequestHintRef.current = handleRequestHint;

  // Unified 1-4 / A-D / Enter / H keyboard protocol for active choice steps.
  useEffect(() => {
    if (!activeStep || isWorkedDemo || localSession.completed || submitting) return;
    const isChoiceStep = activeStep.answer_type === "choice" && !activeEmbeddedSpec;
    const stepOptions = isChoiceStep ? normalizeOptions(activeStep.options) : [];
    const optionKeys = stepOptions.map((opt) => opt.key);
    const onKeyDown = (event: KeyboardEvent) => {
      if (
        event.defaultPrevented ||
        isImeComposing(event) ||
        event.altKey ||
        event.ctrlKey ||
        event.metaKey
      ) {
        return;
      }
      if (interventionOpen || isTopLayerOverlayActive(event.target, cardRootRef.current)) {
        return;
      }
      if (isEditableTextTarget(event.target)) return;
      if (isChoiceStep && optionKeys.length > 0) {
        const idx = resolveChoiceKeyIndex(event.key, optionKeys);
        if (idx >= 0 && idx < stepOptions.length) {
          event.preventDefault();
          const chosenKey = stepOptions[idx].key;
          const choiceSelector = `[data-step-choice-idx="${idx}"]`;
          flashKeycapEcho(choiceSelector);
          const focusedEl = isNonChoiceInteractiveTarget(event.target)
            ? event.target
            : isNonChoiceInteractiveTarget(document.activeElement)
              ? document.activeElement
              : null;
          if (focusedEl) {
            const choiceBtn = document.querySelector<HTMLElement>(choiceSelector);
            if (choiceBtn) choiceBtn.focus({ preventScroll: true });
            if (document.activeElement === focusedEl && focusedEl instanceof HTMLElement) {
              focusedEl.blur();
            }
          }
          setAnswer(chosenKey);
          return;
        }
      }
      if ((event.key === "h" || event.key === "H") && !isIndependentCheck) {
        event.preventDefault();
        flashKeycapEcho('[data-testid="step-hint-btn"]');
        void handleRequestHintRef.current();
        return;
      }
      if (
        event.key === "Enter" &&
        !isNonChoiceInteractiveTarget(event.target) &&
        answer.trim() &&
        (!activeEmbeddedSpec || allEmbeddedFilled) &&
        (!isIndependentCheck || Boolean(confidence))
      ) {
        event.preventDefault();
        flashKeycapEcho('[data-testid="step-submit-btn"]');
        void handleSubmitStepRef.current();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [
    activeEmbeddedSpec,
    activeStep,
    allEmbeddedFilled,
    answer,
    confidence,
    interventionOpen,
    isIndependentCheck,
    isWorkedDemo,
    localSession.completed,
    submitting,
  ]);

  const isStrictLock = Boolean(
    strictLockNotice ||
      guidancePolicy?.strict_lock_enabled ||
      guidancePolicy?.practice_default_mode === "strict_lock",
  );

  const handleRevealWorkedExample = async () => {
    if (revealingExample || isStrictLock || localSession.completed || isWorkedDemo) return;
    setRevealingExample(true);
    setError(null);
    try {
      const res = await revealWorkedExample(localSession.session_id, {
        reason: "stuck",
        language,
      });
      setWorkedExample(res);
      setWorkedExampleRevealedCount(1);
      updateSession({
        ...localSession,
        independent_pass: false,
        remix_available: res.remix_available,
        recommended_remix_seed: res.recommended_remix_seed,
      });
    } catch (err) {
      if (err instanceof GuidancePolicyApiError && err.errorCode === "STRICT_LOCK_ACTIVE") {
        setStrictLockNotice(true);
      } else {
        setError(err instanceof Error ? err.message : String(err));
      }
    } finally {
      setRevealingExample(false);
    }
  };

  const handleStartRemixVariant = async () => {
    if (remixLoading) return;
    const seed =
      workedExample?.recommended_remix_seed ??
      localSession.recommended_remix_seed ??
      1;
    setRemixLoading(true);
    setError(null);
    try {
      const nextSession = await startStepScaffoldSession(
        pathId || localSession.path_id,
        {
          atlas_kc_id: localSession.atlas_kc_id,
          mode: localSession.mode,
          seed,
          language,
        },
        workspaceId,
      );
      setWorkedExample(null);
      setWorkedExampleRevealedCount(1);
      setAnswer("");
      setActiveHint(null);
      setRemediation(null);
      setCounterexampleParams(null);
      setAppliedCounterexample(null);
      setChallengeBadge(null);
      setConfidence(null);
      setFireCreditedLabels([]);
      updateSession(nextSession);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setRemixLoading(false);
    }
  };

  const completedStepsForStrip = useMemo(
    () =>
      !localSession.completed && !isWorkedDemo
        ? localSession.steps.filter(
            (step) => step.completed && (!activeStep || step.step_id !== activeStep.step_id),
          )
        : [],
    [activeStep, isWorkedDemo, localSession.completed, localSession.steps],
  );

  const hasKcMismatch = Boolean(
    activeKcId &&
      (session.atlas_kc_id !== activeKcId ||
        localSession.atlas_kc_id !== activeKcId),
  );

  if (hasKcMismatch) {
    return (
      <section
        data-testid="step-scaffold-kc-mismatch"
        role="status"
        className={`mx-auto w-full max-w-[68ch] rounded-[var(--dt-radius-xl)] border border-[var(--warning)] bg-[var(--warning-surface)] px-4 py-3 text-[13px] text-[var(--warning-foreground)] ${className}`}
      >
        <div className="flex items-center gap-2">
          <AlertTriangle size={15} className="shrink-0" aria-hidden="true" />
          <span>{t("v1_1_kit.kcMismatchWarning")}</span>
        </div>
      </section>
    );
  }

  return (
    <section
      ref={cardRootRef}
      data-testid="step-scaffold-card"
      className={`mx-auto w-full ${
        showStaticDiagram ? "max-w-5xl" : "max-w-[68ch]"
      } rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4 sm:p-6 ${className}`}
    >
      {/* Compact single-row status strip <= 48px */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] pb-3">
        <div
          data-testid="step-scaffold-phase-dots"
          className="flex flex-wrap items-center gap-2"
        >
          {LESSON_PHASES.map((phaseKey, idx) => {
            const done = idx < currentPhaseIdx || localSession.completed;
            const active = phaseKey === localSession.phase && !localSession.completed;
            return (
              <span
                key={phaseKey}
                data-testid={`phase-dot-${phaseKey}`}
                aria-current={active ? "step" : undefined}
                className={`inline-flex items-center gap-1.5 text-[12.5px] ${
                  active
                    ? "font-semibold text-[var(--primary)]"
                    : done
                      ? "font-medium text-[var(--success)]"
                      : "text-[var(--muted-foreground)]"
                }`}
              >
                <span
                  className={`h-2 w-2 rounded-full ${
                    active
                      ? "bg-[var(--primary)] ring-2 ring-[var(--accent)]"
                      : done
                        ? "bg-[var(--success)]"
                        : "border border-[var(--border)] bg-[var(--background)]"
                  }`}
                />
                <span>{t(`phase1_ui.lessonPhase.${phaseKey}`)}</span>
              </span>
            );
          })}
        </div>

        <div className="flex items-center gap-2">
          {localSession.unseen ? (
            <span
              data-testid="step-scaffold-unseen-badge"
              className="inline-flex items-center gap-1 rounded-[var(--dt-radius-sm)] bg-[var(--accent)] px-2 py-0.5 text-[12.5px] font-medium text-[var(--accent-foreground)]"
            >
              <Sparkles size={12} aria-hidden="true" />
              <span>{t("phase1_ui.stepCard.unseenTransferBadge")}</span>
            </span>
          ) : null}
          {(() => {
            const isActivelySolvingUnseen =
              localSession.mastery_tier === "unseen" &&
              !localSession.completed &&
              !isWorkedDemo;
            return (
              <span
                data-testid="step-scaffold-mastery-badge"
                className={`inline-flex items-center rounded-[var(--dt-radius-sm)] px-2 py-0.5 text-[12.5px] font-medium ${
                  isActivelySolvingUnseen
                    ? "bg-[var(--info-surface)] text-[var(--info-foreground)]"
                    : masteryTierTone(localSession.mastery_tier)
                }`}
              >
                {isActivelySolvingUnseen
                  ? isIndependentCheck
                    ? t("phase3_ui.stepCard.checkingBadge")
                    : t("phase3_ui.stepCard.inProgressBadge")
                  : t(`phase1_ui.masteryTier.${localSession.mastery_tier}`)}
              </span>
            );
          })()}
        </div>
      </div>

      <div
        className={
          showStaticDiagram
            ? "mt-4 grid grid-cols-1 gap-5 lg:grid-cols-[52fr_48fr] lg:items-start"
            : "mt-4"
        }
      >
        <div className="min-w-0 space-y-2">
          {completedStepsForStrip.length > 0 ? (
            <div
              data-testid="step-completed-known-strip"
              className="space-y-1 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3 py-2"
            >
              {completedStepsForStrip.map((step) => {
                const prompt = zh
                  ? step.prompt_zh
                  : step.prompt_en || step.prompt_zh;
                return (
                  <div
                    key={step.step_id}
                    data-testid={`step-completed-row-${step.step_index}`}
                    className="flex items-center gap-2 text-[12.5px] leading-5 text-[var(--muted-foreground)]"
                  >
                    <CheckCircle2
                      size={13}
                      className="shrink-0 text-[var(--success)]"
                      aria-hidden="true"
                    />
                    <span className="min-w-0 flex-1 truncate">
                      <span>
                        {t("phase3_ui.stepCard.completedStepPrefix", {
                          index: step.step_index,
                        })}
                      </span>
                      <InlineMathText
                        text={step.worked_answer ? `${prompt} → ${step.worked_answer}` : prompt}
                        inlineDisplayMath
                      />
                    </span>
                  </div>
                );
              })}
            </div>
          ) : null}

          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2
              data-testid="step-scaffold-title"
              className="text-[14px] font-semibold text-[var(--foreground-secondary)]"
            >
              <InlineMathText
                text={displayTitle}
                inlineDisplayMath
              />
            </h2>
            {localSession.total_steps > 0 ? (
              <span
                data-testid="step-scaffold-progress"
                className="text-[12.5px] tabular-nums text-[var(--muted-foreground)]"
              >
                {t("phase1_ui.stepCard.stepProgress", {
                  current:
                    activeStep?.step_index ??
                    Math.min(
                      localSession.total_steps,
                      Math.max(1, localSession.current_step_index + 1),
                    ),
                  total: localSession.total_steps,
                })}
              </span>
            ) : null}
          </div>
          {offlinePack?.feynman_card ? (
            <StepConceptCard
              key={JSON.stringify([workspaceId, localSession.session_id, localSession.mode, localSession.atlas_kc_id])}
              feynmanCard={offlinePack.feynman_card}
            />
          ) : null}
          <div
            data-testid="step-scaffold-stem"
            className="max-w-[68ch] text-[17px] leading-[1.75] text-[var(--foreground)]"
          >
            <InlineMathText text={stemText} />
          </div>
          {resolvedP1HookPreset && !localSession.completed && !isWorkedDemo ? (
            <IntuitionHookMicroCard
              preset={resolvedP1HookPreset}
              compact
              testId="step-p1-hook-card"
              className="mt-2"
            />
          ) : null}
          {kaoyanStep0?.step0_visual_signal_zh?.trim() ||
          kaoyanTrap?.trap_takeaway_zh?.trim() ? (
            <div
              data-testid="step-kaoyan-step0-hint-bar"
              className="space-y-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-[12.5px] leading-5 text-[var(--foreground-secondary)]"
            >
              {kaoyanStep0?.step0_visual_signal_zh?.trim() ? (
                <div className="flex flex-wrap items-baseline gap-1.5">
                  <span className="shrink-0 font-semibold text-[var(--primary)]">
                    {t("phase4_5.kaoyan.step0HintLabel", {
                      defaultValue: "Pattern cue:",
                    })}
                  </span>
                  <span className="text-[var(--foreground)]">
                    <InlineMathText
                      text={
                        kaoyanStep0.chosen_route_zh?.trim()
                          ? `${kaoyanStep0.step0_visual_signal_zh} → ${kaoyanStep0.chosen_route_zh}`
                          : kaoyanStep0.step0_visual_signal_zh
                      }
                      inlineDisplayMath
                    />
                  </span>
                </div>
              ) : null}
              {kaoyanTrap?.trap_takeaway_zh?.trim() ? (
                <div
                  data-testid="step-kaoyan-trap-alert"
                  className="flex items-start gap-1.5 rounded-[var(--dt-radius-sm)] bg-[var(--warning-surface)] px-2.5 py-1 text-[12.5px] text-[var(--warning-foreground)]"
                >
                  <AlertTriangle
                    size={13}
                    className="mt-0.5 shrink-0"
                    aria-hidden="true"
                  />
                  <span>
                    <InlineMathText
                      text={kaoyanTrap.trap_takeaway_zh}
                      inlineDisplayMath
                    />
                  </span>
                </div>
              ) : null}
            </div>
          ) : null}
          {kaoyanMultiCards.length > 0 && (!isStrictLock || localSession.completed) ? (
            <div
              data-testid="step-kaoyan-multi-method-drawer"
              className="overflow-hidden rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)]"
            >
              <button
                type="button"
                data-testid="step-kaoyan-multi-method-toggle"
                aria-expanded={kaoyanMultiOpen}
                onClick={() => setKaoyanMultiOpen((prev) => !prev)}
                className="flex min-h-[40px] w-full items-center justify-between gap-2 px-3 py-1.5 text-left text-[13px] font-medium text-[var(--foreground)] transition-colors duration-150 motion-reduce:transition-none hover:bg-[var(--card)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[var(--ring)]"
              >
                <span className="inline-flex items-center gap-1.5">
                  <Sparkles
                    size={14}
                    aria-hidden="true"
                    className="shrink-0 text-[var(--primary)]"
                  />
                  <span>
                    {relatedOnly
                      ? t("problemBreakdown.relatedMethod")
                      : t("phase4_5.kaoyan.multiMethodToggle", {
                          defaultValue: "Try a faster method (multi-method comparison)",
                        })}
                  </span>
                </span>
                <ChevronDown
                  size={14}
                  aria-hidden="true"
                  className={`shrink-0 text-[var(--muted-foreground)] transition-transform duration-150 motion-reduce:transition-none ${
                    kaoyanMultiOpen ? "rotate-180" : ""
                  }`}
                />
              </button>
              {kaoyanMultiOpen ? (
                <div
                  data-testid="step-kaoyan-multi-method-panel"
                  className="space-y-3 border-t border-[var(--border)] bg-[var(--card)] px-3.5 py-3 text-[13px] leading-[1.6] text-[var(--foreground)]"
                >
                  {kaoyanMultiCards.map((card) => (
                    <div
                      key={card.card_id}
                      className="space-y-2 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] p-3"
                    >
                      {relatedOnly && card.mini_example_stem_zh?.trim() ? (
                        <p className="border-b border-[var(--border)] pb-2 font-medium">
                          <InlineMathText text={card.mini_example_stem_zh} inlineDisplayMath />
                        </p>
                      ) : null}
                      {card.standard_method_zh?.trim() ? (
                        <div>
                          <div className="text-[12px] font-semibold text-[var(--foreground-secondary)]">
                            {t("phase4_5.kaoyan.standardMethodLabel", {
                              defaultValue: "Standard method",
                            })}
                          </div>
                          <p className="mt-0.5">
                            <InlineMathText
                              text={card.standard_method_zh}
                              inlineDisplayMath
                            />
                          </p>
                        </div>
                      ) : null}
                      {card.fast_shortcut_zh?.trim() ? (
                        <div>
                          <div className="text-[12px] font-semibold text-[var(--primary)]">
                            {t("phase4_5.kaoyan.fastShortcutLabel", {
                              defaultValue: "Fast shortcut",
                            })}
                          </div>
                          <p className="mt-0.5">
                            <InlineMathText
                              text={card.fast_shortcut_zh}
                              inlineDisplayMath
                            />
                          </p>
                        </div>
                      ) : null}
                      {card.counterexample_elimination_zh?.trim() ? (
                        <div>
                          <div className="text-[12px] font-semibold text-[var(--foreground-secondary)]">
                            {t("phase4_5.kaoyan.counterexampleLabel", {
                              defaultValue: "Counterexample elimination",
                            })}
                          </div>
                          <p className="mt-0.5">
                            <InlineMathText
                              text={card.counterexample_elimination_zh}
                              inlineDisplayMath
                            />
                          </p>
                        </div>
                      ) : null}
                      {card.applicability_boundary_zh?.trim() ? (
                        <div className="rounded-[var(--dt-radius-sm)] bg-[var(--warning-surface)] px-2.5 py-1 text-[12.5px] text-[var(--warning-foreground)]">
                          <span className="font-semibold">
                            {t("phase4_5.kaoyan.boundaryLabel", {
                              defaultValue: "Applicability boundary: ",
                            })}
                          </span>
                          <InlineMathText
                            text={card.applicability_boundary_zh}
                            inlineDisplayMath
                          />
                        </div>
                      ) : null}
                    </div>
                  ))}
                </div>
              ) : null}
            </div>
          ) : null}
          {!isWorkedDemo && !localSession.completed && !workedExample ? (
            <div className="flex flex-wrap items-center gap-2 pt-1">
              {!isStrictLock ? (
                <button
                  type="button"
                  data-testid="step-reveal-worked-example-btn"
                  disabled={revealingExample}
                  onClick={() => void handleRevealWorkedExample()}
                  className="inline-flex min-h-[36px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3 py-1 text-[13px] font-medium text-[var(--foreground-secondary)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-50"
                >
                  <BookOpenCheck size={14} aria-hidden="true" />
                  <span>
                    {revealingExample
                      ? t("b2b.practice.loadingWorkedExample")
                      : t("b2b.practice.revealWorkedExample")}
                  </span>
                </button>
              ) : (
                <span
                  data-testid="step-strict-lock-badge"
                  className="inline-flex items-center gap-1.5 rounded-[var(--dt-radius-sm)] bg-[var(--muted)] px-2.5 py-1 text-[12px] font-medium text-[var(--muted-foreground)]"
                >
                  <Lock size={12} aria-hidden="true" />
                  <span>{t("b2b.guidance.strictLockActiveBadge")}</span>
                </span>
              )}
            </div>
          ) : null}
        </div>

        {showStaticDiagram ? (
          <div className="min-w-0 lg:sticky lg:top-4">
            <DiagramSvgFrame
              svg={localSession.diagram_svg ?? ""}
              title={displayTitle}
              testId="step-scaffold-diagram-svg"
            />
          </div>
        ) : null}
      </div>

      {workedExample ? (() => {
        const totalExampleSteps = workedExample.worked_example_steps.length;
        const finalAnswer = exampleMarkdown(
          workedExample.final_answer_markdown,
          "final_answer_zh" in workedExample ? workedExample.final_answer_zh : undefined,
        );
        const visibleExampleCount =
          totalExampleSteps <= 1
            ? totalExampleSteps
            : Math.min(Math.max(1, workedExampleRevealedCount), totalExampleSteps);
        const allExampleStepsVisible = visibleExampleCount >= totalExampleSteps;
        const nextExampleStep =
          !allExampleStepsVisible
            ? workedExample.worked_example_steps[visibleExampleCount]
            : null;
        return (
        <div
          data-testid="step-worked-example-panel"
          className="mt-4 space-y-3 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-[var(--primary)]">
              <BookOpenCheck size={14} aria-hidden="true" />
              <span>{t("b2b.practice.workedExampleTitle")}</span>
            </span>
            <div className="flex flex-wrap items-center gap-2">
              {totalExampleSteps > 1 ? (
                <>
                  <span
                    data-testid="step-worked-example-progress"
                    className="rounded-full border border-[var(--border)] bg-[var(--card)] px-2 py-0.5 text-xs font-medium text-[var(--muted-foreground)]"
                  >
                    {t("phase1_ui.stepCard.stepProgress", {
                      current: visibleExampleCount,
                      total: totalExampleSteps,
                    })}
                  </span>
                  <button
                    type="button"
                    data-testid="step-worked-example-toggle-all-btn"
                    onClick={() =>
                      setWorkedExampleRevealedCount(
                        allExampleStepsVisible ? 1 : totalExampleSteps,
                      )
                    }
                    className="rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--card)] px-2 py-0.5 text-xs font-medium text-[var(--foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
                  >
                    {allExampleStepsVisible ? t("Show less") : t("Show all")}
                  </button>
                </>
              ) : null}
              <span className="text-xs text-[var(--muted-foreground)]">
                {t("b2b.practice.workedExampleZeroShameNote")}
              </span>
            </div>
          </div>
          <ol className="space-y-2.5">
            {workedExample.worked_example_steps.map((exStep, idx) => {
              const isVisible = idx < visibleExampleCount;
              if (!isVisible) {
                return (
                  <li
                    key={exStep.step_index}
                    className="rounded-[var(--dt-radius-md)] border border-dashed border-[var(--border)] bg-[var(--card)]"
                  >
                    <button
                      type="button"
                      data-testid={`step-worked-example-reveal-${exStep.step_index}`}
                      onClick={() => setWorkedExampleRevealedCount(idx + 1)}
                      className="flex w-full items-center justify-between gap-2 px-3 py-2.5 text-left text-xs font-medium text-[var(--muted-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[var(--ring)]"
                    >
                      <span className="min-w-0 truncate">
                        <InlineMathText text={exStep.title_zh} inlineDisplayMath />
                      </span>
                      <span className="inline-flex shrink-0 items-center gap-1 text-[var(--primary)]">
                        <span>{t("Expand")}</span>
                        <ChevronDown size={13} aria-hidden="true" />
                      </span>
                    </button>
                  </li>
                );
              }
              const derivation = exampleMarkdown(
                exStep.derivation_markdown,
                "body_zh" in exStep ? exStep.body_zh : undefined,
              );
              return (
              <li
                key={exStep.step_index}
                className="rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] p-3"
              >
                <div className="text-[13.5px] font-semibold text-[var(--foreground)] [&_.katex]:text-[1em]">
                  <InlineMathText text={exStep.title_zh} inlineDisplayMath />
                </div>
                {derivation.trim() && derivation.trim() !== exStep.title_zh.trim() ? (
                  <div className="mt-1 text-[13.5px] leading-[1.65] text-[var(--foreground)] [&_p]:text-[13.5px] [&_p]:leading-[1.65] [&_.katex]:text-[1em]">
                    <Markdown content={derivation} allowHtml={false} variant="compact" />
                  </div>
                ) : null}
                {exStep.formula_latex ? (
                  <div className="mt-1.5 text-[13.5px] text-[var(--foreground)] [&_.katex]:text-[1em]">
                    <InlineMathText text={exStep.formula_latex} />
                  </div>
                ) : null}
                {exStep.pitfall_note_zh &&
                !repeatsExplanation(derivation, exStep.pitfall_note_zh) &&
                !repeatsExplanation(exStep.title_zh, exStep.pitfall_note_zh) ? (
                  <p className="mt-1.5 rounded-[var(--dt-radius-sm)] bg-[var(--warning-surface)] px-2.5 py-1 text-[13.5px] leading-[1.6] text-[var(--warning-foreground)] [&_.katex]:text-[1em]">
                    <InlineMathText text={exStep.pitfall_note_zh} inlineDisplayMath />
                  </p>
                ) : null}
              </li>
              );
            })}
          </ol>
          {nextExampleStep ? (
            <div className="flex flex-wrap items-center gap-2 pt-0.5">
              <button
                type="button"
                data-testid="step-worked-example-next-btn"
                onClick={() =>
                  setWorkedExampleRevealedCount((c) => Math.min(totalExampleSteps, c + 1))
                }
                className="inline-flex min-h-9 items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--primary)] bg-[var(--accent)] px-3 py-1.5 text-xs font-semibold text-[var(--accent-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:opacity-90 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
              >
                <span>
                  {t("Continue")} · {t("phase1_ui.stepCard.stepLabel", { index: nextExampleStep.step_index })}
                </span>
                <ArrowRight size={13} aria-hidden="true" />
              </button>
            </div>
          ) : null}
          {allExampleStepsVisible && finalAnswer ? (
            <div
              data-testid="step-worked-example-final-answer"
              className="rounded-[var(--dt-radius-md)] bg-[var(--success-surface)] px-3 py-2 text-sm text-[var(--success-foreground)]"
            >
              <Markdown
                content={finalAnswer}
                allowHtml={false}
                variant="compact"
              />
            </div>
          ) : null}
          {workedExample.remix_available || localSession.remix_available ? (
            <div className="pt-1">
              <button
                type="button"
                data-testid="step-remix-variant-btn"
                disabled={remixLoading}
                onClick={() => void handleStartRemixVariant()}
                className="inline-flex min-h-[40px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--primary)] bg-[var(--accent)] px-3.5 py-1.5 text-xs font-medium text-[var(--accent-foreground)] transition-opacity hover:opacity-90 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-50"
              >
                <RefreshCw size={14} className={remixLoading ? "animate-spin motion-reduce:animate-none" : ""} aria-hidden="true" />
                <span>{t("b2b.practice.remixVariant")}</span>
              </button>
            </div>
          ) : null}
        </div>
        );
      })() : null}

      {hasVisualizerHtml ? (
        <div
          data-testid="step-scaffold-diagram-stage"
          className="mt-4 overflow-hidden rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)]"
        >
          <button
            type="button"
            data-testid="step-scaffold-diagram-toggle"
            aria-expanded={diagramOpen}
            onClick={() => setDiagramOpen((prev) => !prev)}
            className="flex min-h-[44px] w-full items-center justify-between gap-2 px-3.5 py-2 text-left text-[13px] font-medium text-[var(--foreground)] transition-colors duration-150 motion-reduce:transition-none hover:bg-[var(--background)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[var(--ring)]"
          >
            <span>
              {diagramOpen ? (
                t("phase4_5.stepCard.diagramStageTitle")
              ) : (
                <InlineMathText text={stageLabel} inlineDisplayMath />
              )}
            </span>
            <span className="inline-flex items-center gap-1 text-[12.5px] text-[var(--muted-foreground)]">
              <span>
                {diagramOpen
                  ? t("phase4_5.stepCard.collapseDiagram", {
                      defaultValue: "Collapse",
                    })
                  : t("phase4_5.stepCard.expandDiagram", {
                      defaultValue: "Expand",
                    })}
              </span>
              <ChevronDown
                size={14}
                aria-hidden="true"
                className={`transition-transform duration-150 motion-reduce:transition-none ${
                  diagramOpen ? "rotate-180" : ""
                }`}
              />
            </span>
          </button>
          {diagramOpen ? (
            <div className="space-y-2.5 border-t border-[var(--border)] bg-[var(--background)] p-3">
              {challengeBadge ? (
                <div
                  role="status"
                  data-testid="step-kit-challenge-badge"
                  className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[12px] font-medium ${
                    challengeBadge.passed
                      ? "border-[var(--success)] bg-[var(--success-surface)] text-[var(--success)]"
                      : "border-[var(--warning)] bg-[var(--warning-surface)] text-[var(--warning)]"
                  }`}
                >
                  {challengeBadge.passed ? (
                    <CheckCircle2 size={12} aria-hidden="true" />
                  ) : null}
                  <span>
                    {challengeBadge.passed
                      ? t("phase4_5.stepCard.kitChallengePassed", {
                          defaultValue: "Exploration check passed",
                        })
                      : t("phase4_5.stepCard.kitChallengeRetry", {
                          defaultValue: "Keep exploring parameters",
                        })}
                  </span>
                </div>
              ) : null}
              <SandboxedKitFrame
                html={localSession.visualizer_html || ""}
                title={stageLabel}
                kitParams={counterexampleParams}
                onChallenge={(payload) => setChallengeBadge(payload)}
                testId="step-scaffold-visualizer-iframe"
                defaultHeight={340}
                className="w-full overflow-hidden rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)]"
              />
            </div>
          ) : null}
        </div>
      ) : null}

      {error ? (
        <div
          role="alert"
          className="mt-4 rounded-[var(--dt-radius-md)] border border-[var(--destructive)] bg-[var(--background)] px-3.5 py-2.5 text-[13px] text-[var(--destructive)]"
        >
          {error}
        </div>
      ) : null}

      {/* L0 Worked Demo — Photomath-style client-side progressive step-by-step reveal */}
      {isWorkedDemo ? (() => {
        const totalDemoSteps = localSession.steps.length;
        const visibleDemoCount =
          totalDemoSteps <= 1
            ? totalDemoSteps
            : Math.min(Math.max(1, demoRevealedCount), totalDemoSteps);
        const allDemoStepsVisible = visibleDemoCount >= totalDemoSteps;
        const nextDemoStep = !allDemoStepsVisible ? localSession.steps[visibleDemoCount] : null;
        return (
        <div className="mt-5 space-y-3" data-testid="step-scaffold-worked-demo">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-[var(--muted-foreground)]">
              {t("phase1_ui.stepCard.workedDemoNote")}
            </p>
            {totalDemoSteps > 1 ? (
              <div className="flex items-center gap-2">
                <span
                  data-testid="worked-demo-progress"
                  className="rounded-full border border-[var(--border)] bg-[var(--background)] px-2.5 py-0.5 text-xs font-medium text-[var(--muted-foreground)]"
                >
                  {t("phase1_ui.stepCard.stepProgress", {
                    current: visibleDemoCount,
                    total: totalDemoSteps,
                  })}
                </span>
                <button
                  type="button"
                  data-testid="worked-demo-toggle-all-btn"
                  onClick={() =>
                    setDemoRevealedCount(allDemoStepsVisible ? 1 : totalDemoSteps)
                  }
                  className="rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--background)] px-2.5 py-0.5 text-xs font-medium text-[var(--foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
                >
                  {allDemoStepsVisible ? t("Show less") : t("Show all")}
                </button>
              </div>
            ) : null}
          </div>
          <ol className="space-y-2.5">
            {localSession.steps.map((step, idx) => {
              const isVisible = idx < visibleDemoCount;
              if (!isVisible) {
                return (
                  <li
                    key={step.step_id}
                    className="rounded-[var(--dt-radius-lg)] border border-dashed border-[var(--border)] bg-[var(--background)]"
                  >
                    <button
                      type="button"
                      data-testid={`worked-demo-reveal-step-${step.step_index}`}
                      onClick={() => setDemoRevealedCount(idx + 1)}
                      className="flex w-full items-center justify-between gap-2 px-3.5 py-2.5 text-left text-xs font-medium text-[var(--muted-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[var(--ring)]"
                    >
                      <span>{t("phase1_ui.stepCard.stepLabel", { index: step.step_index })}</span>
                      <span className="inline-flex items-center gap-1 text-[var(--primary)]">
                        <span>{t("Expand")}</span>
                        <ChevronDown size={13} aria-hidden="true" />
                      </span>
                    </button>
                  </li>
                );
              }
              return (
              <li
                key={step.step_id}
                data-testid={`worked-demo-step-open-${step.step_index}`}
                className="rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-3.5"
              >
                <div className="text-xs font-semibold text-[var(--primary)]">
                  {t("phase1_ui.stepCard.stepLabel", { index: step.step_index })}
                </div>
                <p className="mt-1 text-sm leading-6 text-[var(--foreground)]">
                  <InlineMathText text={step.action_zh || step.prompt_zh} />
                </p>
                {step.why_zh &&
                !repeatsExplanation(step.action_zh || step.prompt_zh, step.why_zh) ? (
                  <p className="mt-1 text-xs text-[var(--foreground-secondary)]">
                    <InlineMathText text={step.why_zh} />
                  </p>
                ) : null}
                {step.worked_answer ? (
                  <div className="mt-2 inline-block rounded-[var(--dt-radius-sm)] bg-[var(--success-surface)] px-2.5 py-1 text-xs font-medium text-[var(--success-foreground)]">
                    <InlineMathText text={step.worked_answer} inlineDisplayMath />
                  </div>
                ) : null}
              </li>
              );
            })}
          </ol>
          <div className="flex flex-wrap items-center gap-2.5">
            {nextDemoStep ? (
              <button
                type="button"
                data-testid="worked-demo-next-step-btn"
                onClick={() =>
                  setDemoRevealedCount((c) => Math.min(totalDemoSteps, c + 1))
                }
                className="inline-flex min-h-[44px] items-center gap-2 rounded-[var(--dt-radius-md)] border border-[var(--primary)] bg-[var(--accent)] px-4 py-2 text-sm font-medium text-[var(--accent-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:opacity-90 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
              >
                <span>
                  {t("Continue")} · {t("phase1_ui.stepCard.stepLabel", { index: nextDemoStep.step_index })}
                </span>
                <ArrowRight size={15} aria-hidden="true" />
              </button>
            ) : null}
            {onStartMode || onStartPracticeMode ? (
              <button
                type="button"
                data-testid="step-scaffold-start-guided-btn"
                onClick={() => {
                  if (onStartMode) onStartMode("L1");
                  else onStartPracticeMode?.();
                }}
                className="inline-flex min-h-[44px] items-center gap-2 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-4 py-2 text-sm font-medium text-[var(--primary-foreground)] transition-opacity duration-150 hover:opacity-90 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
              >
                <span>{t("phase1_ui.stepCard.startGuidedBtn")}</span>
                <ArrowRight size={15} aria-hidden="true" />
              </button>
            ) : null}
          </div>
        </div>
        );
      })() : localSession.completed ? (
        <div
          data-testid="step-scaffold-completed-banner"
          className="mt-5 rounded-[var(--dt-radius-lg)] border border-[var(--success)] bg-[var(--success-surface)] p-4 text-[var(--success-foreground)]"
        >
          <div className="flex items-center gap-2 text-[14px] font-semibold">
            <CheckCircle2 size={16} aria-hidden="true" />
            <span>{t("phase1_ui.stepCard.allDoneTitle")}</span>
          </div>
          <p className="mt-1 text-[13px] leading-5">
            {localSession.independent_pass
              ? t("phase1_ui.stepCard.allDoneIndependent")
              : t("phase1_ui.stepCard.allDoneAssisted")}
          </p>
          {localSession.mode === "L1" && !localSession.independent_pass && onStartMode ? (
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <button
                type="button"
                data-testid="step-start-l2-btn"
                onClick={() => onStartMode("L2")}
                className="inline-flex min-h-[44px] items-center gap-2 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-4 py-2 text-[14px] font-semibold text-[var(--primary-foreground)] transition-opacity duration-150 hover:opacity-90 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
              >
                <span>{t("phase1_ui.stepCard.startIndependentBtn")}</span>
                <ArrowRight size={15} aria-hidden="true" />
              </button>
              <button
                type="button"
                data-testid="step-start-l0-btn"
                onClick={() => onStartMode("L0")}
                className="inline-flex min-h-[44px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-3.5 py-2 text-[13px] font-medium text-[var(--foreground)] transition-colors duration-150 hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
              >
                <span>{t("phase1_ui.stepCard.viewWorkedDemoBtn")}</span>
              </button>
            </div>
          ) : localSession.independent_pass ? (
            <div data-testid="step-post-l2-actions" className="mt-3 space-y-2.5">
              {fireCreditedLabels.length > 0 ? (
                <div
                  data-testid="step-fire-credited-strip"
                  className="flex flex-wrap items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-[12.5px] text-[var(--foreground)]"
                >
                  <span className="font-medium text-[var(--success)]">
                    {t("b2b.practice.prereqCreditedNotice")}
                  </span>
                  {fireCreditedLabels.map((label) => (
                    <span
                      key={label}
                      className="inline-flex items-center rounded-full bg-[var(--dt-state-verified-wash)] px-2.5 py-0.5 text-[12px] font-medium text-[var(--dt-state-verified)]"
                    >
                      {label}
                    </span>
                  ))}
                </div>
              ) : null}
              {!nextRecommendedPoint ? (
                <p className="text-[13px] font-medium text-[var(--success-foreground)]">
                  {t("phase3_ui.stepCard.allUnitsCleared")}
                </p>
              ) : null}
              <div className="flex flex-wrap items-center gap-2">
                {nextRecommendedPoint && onContinueNextPoint ? (
                  <button
                    type="button"
                    data-testid="step-next-lesson-btn"
                    onClick={() => onContinueNextPoint(nextRecommendedPoint.id)}
                    className="inline-flex min-h-[44px] items-center gap-2 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-4 py-2 text-[14px] font-semibold text-[var(--primary-foreground)] transition-opacity duration-150 motion-reduce:transition-none hover:opacity-90 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
                  >
                    <span className="inline-flex flex-wrap items-center gap-1">
                      <span>
                        {nextRecommendedPoint.isNextModule
                          ? t("phase3_ui.stepCard.nextUnitPrefix")
                          : t("phase3_ui.stepCard.nextLessonPrefix")}
                      </span>
                      <InlineMathText
                        text={nextRecommendedPoint.name}
                        inlineDisplayMath
                      />
                    </span>
                    <ArrowRight size={15} aria-hidden="true" />
                  </button>
                ) : !nextRecommendedPoint && onGoToTodayReview ? (
                  <button
                    type="button"
                    data-testid="step-all-mastered-review-btn"
                    onClick={onGoToTodayReview}
                    className="inline-flex min-h-[44px] items-center gap-2 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-4 py-2 text-[14px] font-semibold text-[var(--primary-foreground)] transition-opacity duration-150 motion-reduce:transition-none hover:opacity-90 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
                  >
                    <span>{t("phase3_ui.stepCard.goToTodayReviewBtn")}</span>
                    <ArrowRight size={15} aria-hidden="true" />
                  </button>
                ) : null}
                {onStartMode ? (
                  <button
                    type="button"
                    data-testid="step-retry-l2-btn"
                    onClick={() => onStartMode("L2")}
                    className="inline-flex min-h-[44px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-3.5 py-2 text-[13px] font-medium text-[var(--foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
                  >
                    <span>{t("phase3_ui.stepCard.practiceAnotherBtn")}</span>
                  </button>
                ) : null}
                {onAskTutorDeepDive ? (
                  <button
                    type="button"
                    data-testid="step-ask-ai-btn"
                    onClick={() =>
                      onAskTutorDeepDive(
                        t("phase3_ui.stepCard.deepDivePrefill", {
                          topic:
                            localSession.kc_name_zh ||
                            t("phase1_ui.stepCard.title"),
                        }),
                      )
                    }
                    className="inline-flex min-h-[44px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-3.5 py-2 text-[13px] font-medium text-[var(--foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
                  >
                    <span>{t("phase3_ui.stepCard.askAiDeepDiveBtn")}</span>
                  </button>
                ) : null}
              </div>
            </div>
          ) : null}
          {!examVariantsDismissed && (examVariantsDeck || localSession.independent_pass) ? (
            <div className="mt-3" data-testid="step-exam-variants-slot">
              <ExamVariantPreviewCard
                topic={localSession.kc_name_zh || localSession.stem_zh}
                discipline={localSession.subject_id}
                variants={examVariantsDeck}
                language={language}
                defaultExpanded={false}
                onDismiss={() => setExamVariantsDismissed(true)}
                onTryVariant={
                  onAskTutorDeepDive
                    ? (variant) =>
                        onAskTutorDeepDive(
                          `${variant.title}：${variant.preview_prompt || variant.change_point}`,
                        )
                    : undefined
                }
              />
            </div>
          ) : null}
        </div>
      ) : (
        <div className="mt-5 space-y-3">
          {localSession.steps.map((step) => {
            const isActive =
              Boolean(activeStep && step.step_id === activeStep.step_id) &&
              (!step.completed || !localSession.completed);
            if (step.completed && !isActive) {
              return null;
            }

            if (isActive) {
              const prompt = zh
                ? step.prompt_zh
                : step.prompt_en || step.prompt_zh;
              const options = normalizeOptions(step.options);
              const showSymbolBar =
                step.answer_type === "numeric" ||
                step.answer_type === "symbolic" ||
                step.answer_type === "equation";
              const hintsExhausted =
                step.hint_level_used >= step.max_hints ||
                !localSession.can_use_hints ||
                isIndependentCheck;

              return (
                <div
                  key={step.step_id}
                  data-active-step=""
                  data-testid={`step-active-panel-${step.step_index}`}
                  className="space-y-4 rounded-[var(--dt-radius-xl)] border-2 border-[var(--primary)] bg-[var(--card)] p-4"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-[var(--primary)]">
                      <Circle size={10} className="fill-current" aria-hidden="true" />
                      <span>
                        {t("phase1_ui.stepCard.stepLabel", {
                          index: step.step_index,
                        })}
                      </span>
                    </span>
                    {step.unit_suffix ? (
                      <span className="rounded-[var(--dt-radius-sm)] bg-[var(--secondary)] px-2 py-0.5 text-[12.5px] font-medium text-[var(--foreground-secondary)]">
                        <InlineMathText text={step.unit_suffix} inlineDisplayMath />
                      </span>
                    ) : null}
                  </div>

                  {!(
                    activeEmbeddedSpec &&
                    /\{\{\s*[\w-]+\s*\}\}/.test(prompt)
                  ) ? (
                    <div className="text-[17px] leading-[1.75] text-[var(--foreground)]">
                      <InlineMathText text={prompt} />
                    </div>
                  ) : null}

                  {activeEmbeddedSpec ? (
                    <EmbeddedMathBlankScaffold
                      spec={activeEmbeddedSpec}
                      values={blankValues}
                      disabled={submitting}
                      onChange={(nextValues) => {
                        setBlankValues(nextValues);
                        setAnswer(
                          serializeBlankScaffoldAnswer(
                            activeEmbeddedSpec,
                            nextValues,
                          ),
                        );
                      }}
                      onCompleteSubmit={() => {
                        if (!isIndependentCheck || Boolean(confidence)) {
                          void handleSubmitStepRef.current();
                        }
                      }}
                      testId="step-embedded-math-scaffold"
                    />
                  ) : step.answer_type === "choice" && options.length > 0 ? (
                    <div
                      role="radiogroup"
                      aria-label={t("phase1_ui.stepCard.stepLabel", {
                        index: step.step_index,
                      })}
                      className="space-y-2"
                    >
                      {options.map((opt, idx) => {
                        const chosen = answer === opt.key;
                        const badgeLetter = String.fromCharCode(65 + idx);
                        return (
                          <button
                            key={opt.key}
                            type="button"
                            role="radio"
                            aria-checked={chosen}
                            disabled={submitting}
                            data-step-choice-idx={idx}
                            data-testid={`step-choice-${opt.key}`}
                            onClick={() => setAnswer(opt.key)}
                            className={`flex min-h-[44px] w-full items-center gap-3 rounded-[var(--dt-radius-md)] border px-3.5 py-2 text-left text-[14px] leading-[22px] transition-[border-color,background-color] duration-150 motion-reduce:transition-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${
                              chosen
                                ? "border-[var(--primary)] bg-[var(--accent)] font-medium text-[var(--foreground)]"
                                : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:border-[var(--ring)]"
                            }`}
                          >
                            <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--card)] text-[12.5px] font-semibold tabular-nums">
                              {badgeLetter}
                            </span>
                            <span className="min-w-0 flex-1">
                              <InlineMathText text={opt.label} inlineDisplayMath />
                            </span>
                            {idx < 4 ? (
                              <kbd
                                aria-hidden="true"
                                className="hidden shrink-0 rounded border border-[var(--border)] bg-[var(--card)] px-1.5 py-0.5 font-sans text-xs tabular-nums text-[var(--muted-foreground)] sm:inline-block"
                              >
                                {idx + 1}
                              </kbd>
                            ) : null}
                          </button>
                        );
                      })}
                    </div>
                  ) : (
                    <div className="space-y-2">
                      {showSymbolBar ? (
                        <div className="overflow-hidden rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)]">
                          <StemQuickSymbolBar
                            subjectId={localSession.subject_id}
                            onInsertSymbol={handleInsertSymbol}
                            defaultExpanded={false}
                          />
                        </div>
                      ) : null}
                      <div className="flex items-center gap-2">
                        <input
                          aria-label={t("phase1_ui.stepCard.answerPlaceholder")}
                          ref={inputRef}
                          type="text"
                          data-testid="step-answer-input"
                          disabled={submitting}
                          value={answer}
                          onChange={(event) => setAnswer(event.target.value)}
                          onKeyDown={(event) => {
                            if (isImeComposing(event)) return;
                            if (
                              event.key === "Enter" &&
                              answer.trim() &&
                              (!isIndependentCheck || Boolean(confidence))
                            ) {
                              event.preventDefault();
                              void handleSubmitStep();
                            }
                          }}
                          placeholder={t("phase1_ui.stepCard.answerPlaceholder")}
                          className="min-h-[44px] w-full rounded-[var(--dt-radius-md)] border border-[var(--input)] bg-[var(--background)] px-3.5 py-2 text-[14px] text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                        />
                        {step.unit_suffix ? (
                          <span className="shrink-0 text-[13px] font-medium text-[var(--muted-foreground)]">
                            <InlineMathText text={step.unit_suffix} inlineDisplayMath />
                          </span>
                        ) : null}
                      </div>
                    </div>
                  )}

                  {remediation ? (
                    <div className="space-y-2">
                      <div
                        role="status"
                        data-testid="step-remediation-callout"
                        className="rounded-[var(--dt-radius-md)] border border-[var(--warning)] bg-[var(--warning-surface)] p-3 text-[13px] leading-5 text-[var(--warning-foreground)]"
                      >
                        <div className="flex items-center gap-2 font-semibold">
                          <AlertTriangle size={14} aria-hidden="true" />
                          <span>
                            <InlineMathText text={remediation.tag} inlineDisplayMath />
                          </span>
                        </div>
                        {remediation.bridge ? (
                          <p className="mt-1">
                            <InlineMathText text={remediation.bridge} />
                          </p>
                        ) : null}
                        {remediation.socraticGuidance ? (
                          <div
                            data-testid="step-offline-socratic-card"
                            className="mt-2.5 rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-[13px] leading-[1.6] text-[var(--foreground)]"
                          >
                            <div className="mb-1 text-[12px] font-semibold text-[var(--foreground-secondary)]">
                              {t("phase4_5.stepCard.socraticGuidanceTitle")}
                            </div>
                            <InlineMathText
                              text={remediation.socraticGuidance}
                              inlineDisplayMath
                            />
                          </div>
                        ) : null}
                        {remediation.rollback ? (
                          <div className="mt-2 space-y-2">
                            <p className="font-medium">
                              {t("phase1_ui.stepCard.rollbackNotice")}
                            </p>
                            {onStartMode ? (
                              <button
                                type="button"
                                data-testid="step-rollback-l1-btn"
                                onClick={() => onStartMode("L1")}
                                className="inline-flex min-h-[44px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--warning)] bg-[var(--card)] px-3.5 py-2 text-[13px] font-semibold text-[var(--foreground)] transition-colors duration-150 hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
                              >
                                <span>
                                  {t("phase1_ui.stepCard.rollbackToGuidedBtn")}
                                </span>
                                <ArrowRight size={14} aria-hidden="true" />
                              </button>
                            ) : null}
                          </div>
                        ) : null}
                      </div>

                      {remediation.counterexamplePreset ? (
                        <div className="flex flex-wrap items-center gap-2">
                          <button
                            type="button"
                            data-testid="step-apply-counterexample-btn"
                            onClick={() => {
                              const preset = remediation.counterexamplePreset;
                              if (!preset) return;
                              setDiagramOpen(true);
                              setCounterexampleParams({ ...preset.values });
                              setAppliedCounterexample(preset);
                            }}
                            className="inline-flex min-h-[38px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--primary)] bg-[var(--accent)] px-3.5 py-1.5 text-[13px] font-medium text-[var(--accent-foreground)] transition-colors hover:bg-[var(--primary)] hover:text-[var(--primary-foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
                          >
                            <Sparkles size={13} aria-hidden="true" />
                            <span>
                              {t("phase4_5.stepCard.showCounterexampleBtn", {
                                defaultValue: "Show Counterexample",
                              })}
                            </span>
                          </button>
                        </div>
                      ) : null}

                      {appliedCounterexample ? (
                        <div
                          role="status"
                          data-testid="step-counterexample-explanation"
                          className="rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3.5 py-2.5 text-[13px] leading-5 text-[var(--foreground)]"
                        >
                          <div className="mb-1 text-[12px] font-semibold text-[var(--primary)]">
                            {t("phase4_5.stepCard.counterexampleActiveLabel", {
                              defaultValue: "Counterexample preview",
                            })}
                          </div>
                          <InlineMathText
                            text={
                              zh
                                ? appliedCounterexample.counterexample_zh ||
                                  appliedCounterexample.counterexample_en
                                : appliedCounterexample.counterexample_en ||
                                  appliedCounterexample.counterexample_zh
                            }
                            inlineDisplayMath
                          />
                        </div>
                      ) : null}
                    </div>
                  ) : null}

                  {activeHint && hintContent ? (
                    <div
                      data-testid={`step-hint-panel-level-${activeHint.level}`}
                      className="space-y-2.5 rounded-[var(--dt-radius-md)] border border-[var(--info)] bg-[var(--info-surface)] p-3.5 text-[13px] leading-5 text-[var(--info-foreground)]"
                    >
                      <div className="flex items-center gap-2 font-semibold">
                        <Lightbulb size={14} aria-hidden="true" />
                        <span>
                          {activeHint.level === 1
                            ? t("phase1_ui.stepCard.hintLevel1Label")
                            : activeHint.level === 2
                              ? t("phase1_ui.stepCard.hintLevel2Label")
                              : t("phase1_ui.stepCard.hintLevel3Label")}
                        </span>
                      </div>
                      {hintContent.prompt ? (
                        <p id={hintId} className="whitespace-pre-line">
                          <InlineMathText text={hintContent.prompt} />
                        </p>
                      ) : null}

                      {activeHint.kind === "sub_scaffold" ? (
                        <div
                          data-testid="step-hint-sub-scaffold"
                          className="space-y-2 border-t border-[var(--border)] pt-2.5"
                        >
                          {normalizeOptions(activeHint.sub_options).length > 0 ? (
                            <div className="flex flex-wrap gap-2">
                              {normalizeOptions(activeHint.sub_options).map(
                                (subOpt) => (
                                  <button
                                    key={subOpt.key}
                                    type="button"
                                    disabled={stepRequestPending}
                                    data-testid={`step-sub-option-${subOpt.key}`}
                                    onClick={() => {
                                      editSubAnswer(subOpt.key);
                                      void handleVerifySubScaffold(subOpt.key);
                                    }}
                                    className={`min-h-[44px] rounded-[var(--dt-radius-md)] border px-3 text-[13px] ${
                                      subAnswer === subOpt.key
                                        ? "border-[var(--primary)] bg-[var(--card)] font-semibold text-[var(--foreground)]"
                                        : "border-[var(--border)] bg-[var(--card)] text-[var(--foreground)]"
                                    }`}
                                  >
                                    <InlineMathText text={subOpt.label} inlineDisplayMath />
                                  </button>
                                ),
                              )}
                            </div>
                          ) : (
                            <div className="flex flex-wrap items-center gap-2">
                              <input
                                type="text"
                                data-testid="step-sub-answer-input"
                                aria-labelledby={hintContent.prompt ? hintId : undefined}
                                aria-describedby={activeHint.unit_suffix ? hintId + "-unit" : undefined}
                                value={subAnswer}
                                disabled={submitting || hintLoading}
                                readOnly={subChecking}
                                onChange={(event) => editSubAnswer(event.target.value)}
                                onKeyDown={(event) => {
                                  if (isImeComposing(event) || event.key !== "Enter") return;
                                  event.preventDefault();
                                  void handleVerifySubScaffold();
                                }}
                                placeholder={t(
                                  "phase1_ui.stepCard.subAnswerPlaceholder",
                                )}
                                className="min-h-[44px] min-w-[160px] flex-1 rounded-[var(--dt-radius-md)] border border-[var(--input)] bg-[var(--card)] px-3 text-[13px] text-[var(--foreground)]"
                              />
                              {activeHint.unit_suffix ? (
                                <span
                                  id={hintId + "-unit"}
                                  data-testid="step-sub-unit"
                                  className="shrink-0 text-[13px] font-medium"
                                >
                                  <InlineMathText text={activeHint.unit_suffix} inlineDisplayMath />
                                </span>
                              ) : null}
                              <button
                                type="button"
                                data-testid="step-sub-verify-btn"
                                disabled={stepRequestPending || !subAnswer.trim()}
                                onClick={() => void handleVerifySubScaffold()}
                                className="inline-flex min-h-[44px] items-center rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-3.5 text-[13px] font-medium text-[var(--primary-foreground)] disabled:opacity-50"
                              >
                                {t("phase1_ui.stepCard.verifySubBtn")}
                              </button>
                            </div>
                          )}

                          {activeHint.sub_answer_checked ? (
                            <p
                              data-testid="step-sub-feedback"
                              role="status"
                              className={`text-[12.5px] font-medium ${
                                activeHint.sub_answer_correct
                                  ? "text-[var(--success)]"
                                  : "text-[var(--warning)]"
                              }`}
                            >
                              {activeHint.sub_answer_correct
                                ? t("phase1_ui.stepCard.subCorrect")
                                : t("phase1_ui.stepCard.subIncorrect")}
                            </p>
                          ) : null}
                        </div>
                      ) : null}

                      {activeHint.kind === "worked_step" ? (
                        <div
                          className={
                            hintContent.prompt
                              ? "space-y-2 border-t border-[var(--border)] pt-2"
                              : "space-y-2"
                          }
                        >
                          {hintContent.work ? (
                            <p className="whitespace-pre-line font-medium text-[var(--foreground)]">
                              <InlineMathText text={hintContent.work} />
                            </p>
                          ) : null}
                          {hintContent.why ? (
                            <p className="whitespace-pre-line">
                              <InlineMathText text={hintContent.why} />
                            </p>
                          ) : null}
                          {activeHint.mastery_blocked ? (
                            <p
                              data-testid="step-hint-assisted-note"
                              className="text-[12.5px] text-[var(--warning)]"
                            >
                              {t("phase1_ui.stepCard.assistedMasteryNote")}
                            </p>
                          ) : null}
                        </div>
                      ) : null}
                    </div>
                  ) : null}

                  {isIndependentCheck ? (
                    <CbmConfidenceBar
                      required
                      enableHotkeys
                      value={confidence}
                      onChange={setConfidence}
                      disabled={submitting}
                      testIdPrefix="step-l2-cbm"
                    />
                  ) : null}

                  <StepOfflineGuidance
                    key={JSON.stringify([
                      workspaceId,
                      localSession.session_id,
                      localSession.mode,
                      localSession.atlas_kc_id,
                      localSession.phase,
                      step.step_id,
                    ])}
                    pack={offlinePack}
                    stepId={step.step_id}
                    submit={
                      <button
                        type="button"
                        data-tactile="commit"
                        data-testid="step-submit-btn"
                        disabled={
                          stepRequestPending ||
                          !answer.trim() ||
                          (Boolean(activeEmbeddedSpec) && !allEmbeddedFilled) ||
                          (isIndependentCheck && !confidence)
                        }
                        onClick={() => void handleSubmitStep()}
                        className="inline-flex min-h-[44px] items-center gap-2 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-4 py-2 text-[14px] font-semibold text-[var(--primary-foreground)] transition-opacity duration-150 hover:opacity-90 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        {submitting ? (
                          <Loader2
                            size={15}
                            className="animate-spin motion-reduce:animate-none"
                            aria-hidden="true"
                          />
                        ) : null}
                        <span>
                          {isIndependentCheck
                            ? t("phase1_ui.stepCard.submitCheckBtn")
                            : t("phase1_ui.stepCard.checkStepBtn")}
                        </span>
                      </button>
                    }
                    hint={!isIndependentCheck &&
                    localSession.can_use_hints &&
                    step.max_hints > 0 ? (
                      <button
                        type="button"
                        data-testid="step-hint-btn"
                        disabled={stepRequestPending || hintsExhausted}
                        onClick={() => void handleRequestHint()}
                        className="inline-flex min-h-[44px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3.5 text-[13px] font-medium text-[var(--foreground)] transition-colors duration-150 hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        <Lightbulb size={14} aria-hidden="true" />
                        <span>
                          {t("phase1_ui.stepCard.hintBtn", {
                            used: step.hint_level_used,
                            max: step.max_hints,
                          })}
                        </span>
                      </button>
                    ) : null}
                  />
                </div>
              );
            }

            return (
              <div
                key={step.step_id}
                data-testid={`step-locked-row-${step.step_index}`}
                className="flex items-center gap-2.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3.5 py-2 text-[13px] text-[var(--muted-foreground)]"
              >
                <Lock size={14} className="shrink-0" aria-hidden="true" />
                <span>
                  {t("phase1_ui.stepCard.lockedStepLine", {
                    index: step.step_index,
                  })}
                </span>
              </div>
            );
          })}
        </div>
      )}

      {interventionOpen && interventionPrompt ? (
        <InterventionDualChoiceModal
          open={interventionOpen}
          prompt={interventionPrompt}
          strictLockEnabled={isStrictLock}
          onClose={() => setInterventionOpen(false)}
          onChooseWorkedDemo={() => {
            setInterventionOpen(false);
            if (!interventionPrompt.worked_demo_locked && !isStrictLock) {
              void handleRevealWorkedExample();
            }
          }}
          onChooseDetour={(detourKcId) => {
            setInterventionOpen(false);
            if (!detourKcId) return;
            if (onContinueNextPoint) {
              onContinueNextPoint(detourKcId);
              return;
            }
            void startStepScaffoldSession(
              pathId || localSession.path_id,
              {
                atlas_kc_id: detourKcId,
                mode: "L1",
                language,
              },
              workspaceId,
            )
              .then((nextSession) => {
                setWorkedExample(null);
                setAnswer("");
                setActiveHint(null);
                setRemediation(null);
                setCounterexampleParams(null);
                setAppliedCounterexample(null);
                setChallengeBadge(null);
                setConfidence(null);
                setFireCreditedLabels([]);
                updateSession(nextSession);
              })
              .catch((err) => {
                setError(err instanceof Error ? err.message : String(err));
              });
          }}
        />
      ) : null}
    </section>
  );
}
