/**
 * Curated bilingual presets for Interactive Learning Lab 2.0 (Modes A, B, and C).
 *
 * Preset 0 in Mode A preserves the exact Derivative & Tangent `a ∈ [-2, 2]` payload
 * tested by `teaching-timelines.audit.ts`.
 */

import type { MathLabPayloadV2 } from "@/lib/math-lab-eval";
import type { ReactiveNotebookPayloadV2 } from "@/lib/reactive-notebook-runtime";

export interface MathLabPreset {
  id: string;
  labelKey: string;
  titleKey: string;
  payload: MathLabPayloadV2;
}

export interface ReactiveLabPreset {
  id: string;
  labelKey: string;
  titleKey: string;
  payload: ReactiveNotebookPayloadV2;
  zhPayload: ReactiveNotebookPayloadV2;
}

export interface PyodideLabPreset {
  id: string;
  labelKey: string;
  descriptionKey: string;
  code: string;
}

export const MATH_LAB_PRESETS: readonly MathLabPreset[] = [
  {
    id: "tangent",
    labelKey: "lab.presets.math.tangent.label",
    titleKey: "lab.presets.math.tangent.title",
    payload: {
      view: { x_min: -5, x_max: 5, y_min: -6, y_max: 8 },
      params: [
        { name: "a", label: "a", min: -2, max: 2, step: 0.1, initial: 0.5 },
        { name: "b", label: "b", min: -3, max: 3, step: 0.2, initial: -1 },
      ],
      functions: [
        { expr: "a * x^2 + b * x", label: "$f(x) = a x^2 + b x$", color: "cobalt" },
      ],
      tangent: {
        enabled: true,
        func_index: 0,
        initial_x: 1.5,
        show_derivative: false,
        secant_h: null,
      },
    },
  },
  {
    id: "wave",
    labelKey: "lab.presets.math.wave.label",
    titleKey: "lab.presets.math.wave.title",
    payload: {
      view: { x_min: -6.5, x_max: 6.5, y_min: -4, y_max: 4 },
      params: [
        { name: "A", label: "A", min: 0.5, max: 3, step: 0.1, initial: 1.5 },
        { name: "w", label: "ω", min: 0.5, max: 3, step: 0.1, initial: 1.2 },
        { name: "phi", label: "φ", min: -3.1, max: 3.1, step: 0.1, initial: 0 },
      ],
      functions: [
        { expr: "A * sin(w * x + phi)", label: "$y = A\\sin(\\omega x + \\varphi)$", color: "teal" },
        { expr: "sin(x)", label: "$\\sin(x)$", color: "amber" },
      ],
      tangent: { enabled: true, func_index: 0, initial_x: 0 },
    },
  },
  {
    id: "integral",
    labelKey: "lab.presets.math.integral.label",
    titleKey: "lab.presets.math.integral.title",
    payload: {
      view: { x_min: -4, x_max: 4, y_min: -0.5, y_max: 2.5 },
      params: [
        { name: "s", label: "σ", min: 0.4, max: 2.2, step: 0.1, initial: 1.0 },
        { name: "m", label: "μ", min: -2, max: 2, step: 0.1, initial: 0 },
      ],
      functions: [
        {
          expr: "exp(-((x - m)^2) / (2 * s^2)) / s",
          label: "$f(x) = \\frac{1}{\\sigma} e^{-\\frac{(x - \\mu)^2}{2\\sigma^2}}$",
          color: "purple",
        },
      ],
      integral: {
        enabled: true,
        func_index: 0,
        from: -1,
        to: 1,
        riemann_rule: "mid",
        riemann_n: 12,
      },
    },
  },
  {
    id: "parametric",
    labelKey: "lab.presets.math.parametric.label",
    titleKey: "lab.presets.math.parametric.title",
    payload: {
      view: { x_min: -4, x_max: 4, y_min: -3.5, y_max: 3.5 },
      params: [
        { name: "a", label: "a", min: 0.5, max: 3.2, step: 0.1, initial: 2.6 },
        { name: "k", label: "k", min: 1, max: 6, step: 1, initial: 3 },
      ],
      functions: [],
      parametric: [
        {
          x_expr: "a * cos(3 * t)",
          y_expr: "2.2 * sin(2 * t)",
          t_min: 0,
          t_max: 6.2832,
          steps: 220,
          label: "$(a\\cos 3t,\\, 2.2\\sin 2t)$",
          color: "cobalt",
        },
      ],
      polar: [
        {
          r_expr: "a * cos(k * theta)",
          theta_min: 0,
          theta_max: 6.2832,
          steps: 220,
          label: "$r = a\\cos(k\\theta)$",
          color: "teal",
        },
      ],
    },
  },
  {
    id: "series",
    labelKey: "lab.presets.math.series.label",
    titleKey: "lab.presets.math.series.title",
    payload: {
      view: { x_min: -6.5, x_max: 6.5, y_min: -2.5, y_max: 2.5 },
      params: [
        { name: "c", label: "x₀", min: -2, max: 2, step: 0.25, initial: 0 },
      ],
      functions: [{ expr: "sin(x)", label: "$\\sin(x)$", color: "cobalt" }],
      series: {
        enabled: true,
        kind: "taylor",
        func_index: 0,
        center: 0,
        order: 5,
        label: "Taylor $P_n(x)$",
        color: "rose",
      },
    },
  },
  {
    id: "linear_algebra",
    labelKey: "lab.presets.math.linearAlgebra.label",
    titleKey: "lab.presets.math.linearAlgebra.title",
    payload: {
      view: { x_min: -4, x_max: 4, y_min: -3.5, y_max: 3.5 },
      params: [
        { name: "m11", label: "a₁₁", min: -2, max: 2, step: 0.1, initial: 1.4 },
        { name: "m12", label: "a₁₂", min: -2, max: 2, step: 0.1, initial: 0.6 },
        { name: "m21", label: "a₂₁", min: -2, max: 2, step: 0.1, initial: 0.2 },
        { name: "m22", label: "a₂₂", min: -2, max: 2, step: 0.1, initial: 1.1 },
      ],
      functions: [],
      vectors: [
        { x: "m11", y: "m21", label: "A·î", color: "cobalt" },
        { x: "m12", y: "m22", label: "A·ĵ", color: "teal" },
      ],
      matrix: {
        enabled: true,
        entries: [
          ["m11", "m12"],
          ["m21", "m22"],
        ],
        show_grid: true,
        show_eigenvectors: true,
        label: "2×2 Linear Transform",
      },
      vector_field: {
        enabled: false,
        dx_expr: "-y",
        dy_expr: "x",
        grid: 9,
        label: "$\\mathbf{F}(x,y) = (-y, x)$",
        color: "amber",
      },
    },
  },
];

// A 1 V step into a series RLC at rest. With D = w0² - alpha² the
// transient is exp(-alpha*t)/L times sin(w*t)/w, t, or sinh(w*t)/w,
// respectively, for D positive, zero, or negative. The safe expression
// language evaluates all operands. At the repeated root use t / 1.
const criticalRoot = "(1-sign(abs(w0^2-alpha^2)))";
const stepCurrent =
  "exp(-alpha*t)/L*(sin(t*sqrt(max(0,w0^2-alpha^2)))" +
  "+sinh(t*sqrt(max(0,alpha^2-w0^2)))+t*" + criticalRoot +
  ")/(sqrt(abs(w0^2-alpha^2))+" + criticalRoot + ")";

// For N0 >= K/2 the largest |dN/dt| on t >= 0 occurs at the start,
// including decay from above K. Keep the sign of the rate in the readout.
const fastestTime = "ln(max(1, (K - N0) / N0)) / r";
const fastestRate = "r * max(K / 2, N0) * (1 - max(K / 2, N0) / K)";

// -sum(p_i ln p_i) = ln Z - sum(p_i z_i) / tau (natural units).
const classEntropy = "ln(Z) - (z1 * exp(z1/tau) + 0.8 * exp(0.8/tau) - 0.4 * exp(-0.4/tau)) / (tau * Z)";

export const REACTIVE_LAB_PRESETS: readonly ReactiveLabPreset[] = [
  {
    id: "ci_sample",
    labelKey: "lab.presets.reactive.ci.label",
    titleKey: "lab.presets.reactive.ci.title",
    payload: {
      title: "Sampling & 95% Confidence Interval",
      summary: "Adjust population $\\sigma$ and sample size $n$ to observe how standard error shrinks as $1/\\sqrt{n}$.",
      controls: [
        { name: "sigma", label: "$\\sigma$ (Std Dev)", min: 1, max: 20, step: 0.5, initial: 10 },
        { name: "n", label: "$n$ (Sample Size)", min: 16, max: 400, step: 4, initial: 100 },
      ],
      cells: [
        {
          id: "se",
          title: "Standard Error",
          code: "se = sigma / sqrt(n)",
          outputVar: "se",
          expr: "sigma / sqrt(n)",
        },
        {
          id: "ci",
          title: "95% Half-Width",
          code: "margin = 1.96 * se",
          outputVar: "margin",
          expr: "1.96 * se",
          series: {
            varName: "x",
            xMin: 16,
            xMax: 400,
            steps: 36,
            expr: "1.96 * sigma / sqrt(x)",
            label: "Margin vs $n$",
          },
          note: "Quadrupling $n$ cuts the confidence half-width in half.",
        },
      ],
    },
    zhPayload: {
      title: "抽样分布与 95% 置信区间",
      summary: "调节总体标准差 $\\sigma$ 与样本量 $n$，观察标准误如何按 $1/\\sqrt{n}$ 规律收敛。",
      controls: [
        { name: "sigma", label: "总体标准差 $\\sigma$", min: 1, max: 20, step: 0.5, initial: 10 },
        { name: "n", label: "样本量 $n$", min: 16, max: 400, step: 4, initial: 100 },
      ],
      cells: [
        {
          id: "se",
          title: "样本均值标准误",
          code: "se = sigma / sqrt(n)",
          outputVar: "se",
          expr: "sigma / sqrt(n)",
        },
        {
          id: "ci",
          title: "95% 置信区间半宽",
          code: "margin = 1.96 * se",
          outputVar: "margin",
          expr: "1.96 * se",
          series: {
            varName: "x",
            xMin: 16,
            xMax: 400,
            steps: 36,
            expr: "1.96 * sigma / sqrt(x)",
            label: "置信半宽随 $n$ 变化",
          },
          note: "将样本量 $n$ 扩大为 4 倍，置信区间半宽恰好缩小一半。",
        },
      ],
    },
  },
  {
    id: "rlc_oscillator",
    labelKey: "lab.presets.reactive.rlc.label",
    titleKey: "lab.presets.reactive.rlc.title",
    payload: {
      title: "RLC Damped Harmonic Oscillator",
      summary: "Start with an uncharged capacitor and zero current. Apply a 1 V step. As you increase $R$, when does the current stop changing sign?",
      controls: [
        { name: "R", label: "$R$ ($\\Omega$)", min: 0.5, max: 12, step: 0.25, initial: 2.0, unit: "Ω" },
        { name: "L", label: "$L$ (H)", min: 0.5, max: 5, step: 0.1, initial: 1.0, unit: "H" },
        { name: "C", label: "$C$ (F)", min: 0.1, max: 2, step: 0.05, initial: 0.25, unit: "F" },
      ],
      cells: [
        {
          id: "omega0",
          title: "Natural Frequency $\\omega_0$",
          code: "w0 = 1 / sqrt(L * C)",
          outputVar: "w0",
          expr: "1 / sqrt(L * C)",
          unit: "rad/s",
        },
        {
          id: "zeta",
          title: "Damping Ratio $\\zeta$",
          code: "zeta = R / (2 * sqrt(L / C))",
          outputVar: "zeta",
          expr: "R / (2 * sqrt(L / C))",
          note: "$\\zeta < 1$ underdamped, $\\zeta = 1$ critically damped, $\\zeta > 1$ overdamped.",
        },
        {
          id: "decay",
          title: "Damping coefficient $\\alpha$",
          code: "alpha = R / (2 * L)",
          outputVar: "alpha",
          expr: "R / (2 * L)",
          unit: "s⁻¹",
          series: {
            varName: "t",
            xMin: 0,
            xMax: 8,
            steps: 80,
            expr: stepCurrent,
            label: "Current $i(t)$ (A) vs time $t$ (s)",
          },
        },
      ],
    },
    zhPayload: {
      title: "RLC 阻尼谐振子暂态响应",
      summary: "电容未充电，初始电流为零。串联电路接通 1 V 直流电源后，逐渐增大 $R$，观察电流何时不再反向。",
      controls: [
        { name: "R", label: "电阻 $R$（$\\Omega$）", min: 0.5, max: 12, step: 0.25, initial: 2.0, unit: "Ω" },
        { name: "L", label: "电感 $L$（$\\mathrm{H}$）", min: 0.5, max: 5, step: 0.1, initial: 1.0, unit: "H" },
        { name: "C", label: "电容 $C$（$\\mathrm{F}$）", min: 0.1, max: 2, step: 0.05, initial: 0.25, unit: "F" },
      ],
      cells: [
        {
          id: "omega0",
          title: "固有角频率 $\\omega_0$",
          code: "w0 = 1 / sqrt(L * C)",
          outputVar: "w0",
          expr: "1 / sqrt(L * C)",
          unit: "rad/s",
        },
        {
          id: "zeta",
          title: "阻尼比 $\\zeta$",
          code: "zeta = R / (2 * sqrt(L / C))",
          outputVar: "zeta",
          expr: "R / (2 * sqrt(L / C))",
          note: "$\\zeta < 1$ 为欠阻尼，$\\zeta = 1$ 为临界阻尼，$\\zeta > 1$ 为过阻尼。",
        },
        {
          id: "decay",
          title: "阻尼系数 $\\alpha$",
          code: "alpha = R / (2 * L)",
          outputVar: "alpha",
          expr: "R / (2 * L)",
          unit: "s⁻¹",
          series: {
            varName: "t",
            xMin: 0,
            xMax: 8,
            steps: 80,
            expr: stepCurrent,
            label: "电流 $i(t)$（A）随时间 $t$（秒）的变化",
          },
        },
      ],
    },
  },
  {
    id: "logistic_growth",
    labelKey: "lab.presets.reactive.logistic.label",
    titleKey: "lab.presets.reactive.logistic.title",
    payload: {
      title: "Logistic Population Growth",
      summary: "Track inflection time and carrying-capacity saturation for $\\frac{\\mathrm{d}N}{\\mathrm{d}t} = rN\\!\\left(1 - \\frac{N}{K}\\right)$.",
      controls: [
        { name: "r", label: "Growth rate $r$", min: 0.1, max: 2.0, step: 0.05, initial: 0.6 },
        { name: "K", label: "Capacity $K$", min: 20, max: 200, step: 5, initial: 100 },
        { name: "N0", label: "Initial $N_0$", min: 1, max: 40, step: 1, initial: 5 },
      ],
      cells: [
        {
          id: "t_half",
          title: "Time of fastest change $t^*$",
          note: "For $N_0 < K/2$ the curve reaches its inflection at $t^*$. Otherwise the fastest change starts at $t=0$.",
          code: "t_star = " + fastestTime,
          outputVar: "t_star",
          expr: fastestTime,
        },
        {
          id: "max_rate",
          title: "Rate of change at $t^*$",
          note: "A negative rate means the population is declining. At $N_0=K$ the population stays constant.",
          code: "max_dN = " + fastestRate,
          outputVar: "max_dN",
          expr: fastestRate,
          series: {
            varName: "t",
            xMin: 0,
            xMax: 15,
            steps: 50,
            expr: "K / (1 + ((K - N0) / N0) * exp(-r * t))",
            label: "Population $N(t)$ vs time $t$",
          },
        },
      ],
    },
    zhPayload: {
      title: "逻辑斯蒂种群增长模型",
      summary: "观察 $\\frac{\\mathrm{d}N}{\\mathrm{d}t} = rN\\!\\left(1 - \\frac{N}{K}\\right)$ 的增长拐点时刻与环境容纳量饱和曲线。",
      controls: [
        { name: "r", label: "内禀增长率 $r$", min: 0.1, max: 2.0, step: 0.05, initial: 0.6 },
        { name: "K", label: "环境容纳量 $K$", min: 20, max: 200, step: 5, initial: 100 },
        { name: "N0", label: "初始种群 $N_0$", min: 1, max: 40, step: 1, initial: 5 },
      ],
      cells: [
        {
          id: "t_half",
          title: "变化最快的时刻 $t^*$",
          note: "若 $N_0 < K/2$，种群达到 $K/2$ 时变化最快。若一开始就达到或超过一半，取起点 $t^*=0$。",
          code: "t_star = " + fastestTime,
          outputVar: "t_star",
          expr: fastestTime,
        },
        {
          id: "max_rate",
          title: "$t^*$ 时的变化率",
          note: "负号表示种群在减少。若初始种群正好等于环境容量，数量始终不变。",
          code: "max_dN = " + fastestRate,
          outputVar: "max_dN",
          expr: fastestRate,
          series: {
            varName: "t",
            xMin: 0,
            xMax: 15,
            steps: 50,
            expr: "K / (1 + ((K - N0) / N0) * exp(-r * t))",
            label: "种群数量 $N(t)$ 随时间 $t$ 的变化",
          },
        },
      ],
    },
  },
  {
    id: "softmax_entropy",
    labelKey: "lab.presets.reactive.softmax.label",
    titleKey: "lab.presets.reactive.softmax.title",
    payload: {
      title: "Softmax Temperature & Entropy",
      summary: "Inspect how temperature $\\tau$ sharpens or flattens a 3-class logit distribution.",
      controls: [
        { name: "tau", label: "Temperature $\\tau$", min: 0.2, max: 3.0, step: 0.05, initial: 1.0 },
        { name: "z1", label: "Class 1 logit $z_1$", min: 0, max: 4, step: 0.1, initial: 2.0 },
      ],
      cells: [
        {
          id: "z_sum",
          title: "Partition Function $Z$",
          code: "Z = exp(z1/tau) + exp(0.8/tau) + exp(-0.4/tau)",
          outputVar: "Z",
          expr: "exp(z1 / tau) + exp(0.8 / tau) + exp(-0.4 / tau)",
        },
        {
          id: "entropy",
          title: "Entropy $H$",
          code: "H = " + classEntropy,
          outputVar: "H",
          expr: classEntropy,
          unit: "nat",
          note: "The larger $H$ is, the more evenly the probabilities are spread. Compare $z_1$ with the other scores, $0.8$ and $-0.4$.",
        },
        {
          id: "p1",
          title: "Class 1 probability $p_1$",
          code: "p1 = exp(z1 / tau) / Z",
          outputVar: "p1",
          expr: "exp(z1 / tau) / Z",
          series: {
            varName: "x",
            xMin: 0.2,
            xMax: 3.0,
            steps: 44,
            expr: "exp(z1 / x) / (exp(z1 / x) + exp(0.8 / x) + exp(-0.4 / x))",
            label: "Class 1 probability $p_1$ vs temperature $\\tau$",
          },
        },
      ],
    },
    zhPayload: {
      title: "Softmax 温度缩放与信息熵",
      summary: "观察温度系数 $\\tau$ 如何使三分类 Logit 概率分布更尖锐或更平滑。",
      controls: [
        { name: "tau", label: "温度系数 $\\tau$", min: 0.2, max: 3.0, step: 0.05, initial: 1.0 },
        { name: "z1", label: "第一类得分 $z_1$", min: 0, max: 4, step: 0.1, initial: 2.0 },
      ],
      cells: [
        {
          id: "z_sum",
          title: "配分函数 $Z$",
          code: "Z = exp(z1/tau) + exp(0.8/tau) + exp(-0.4/tau)",
          outputVar: "Z",
          expr: "exp(z1 / tau) + exp(0.8 / tau) + exp(-0.4 / tau)",
        },
        {
          id: "entropy",
          title: "信息熵 $H$",
          code: "H = " + classEntropy,
          outputVar: "H",
          expr: classEntropy,
          unit: "nat",
          note: "熵越大，三类的概率越接近。另两类的得分固定为 $0.8$ 和 $-0.4$，第一类不一定最高。",
        },
        {
          id: "p1",
          title: "第一类概率 $p_1$",
          code: "p1 = exp(z1 / tau) / Z",
          outputVar: "p1",
          expr: "exp(z1 / tau) / Z",
          series: {
            varName: "x",
            xMin: 0.2,
            xMax: 3.0,
            steps: 44,
            expr: "exp(z1 / x) / (exp(z1 / x) + exp(0.8 / x) + exp(-0.4 / x))",
            label: "第一类概率 $p_1$ 随温度 $\\tau$ 的变化",
          },
        },
      ],
    },
  },
];

export function getReactiveLabPresetPayload(
  presetId: string,
  zh: boolean,
): ReactiveNotebookPayloadV2 {
  const found =
    REACTIVE_LAB_PRESETS.find((p) => p.id === presetId) ?? REACTIVE_LAB_PRESETS[0];
  return zh ? found.zhPayload : found.payload;
}

// Match the mathematical structure, not translated titles or live slider values.
function mathSignature(p: MathLabPayloadV2): string {
  return JSON.stringify([
    (p.params ?? []).map((param) => param.name),
    (p.functions ?? []).map((f) => f.expr),
    (p.parametric ?? []).map((f) => [f.x_expr, f.y_expr]),
    (p.polar ?? []).map((f) => f.r_expr),
    (p.vectors ?? []).map((v) => [v.x, v.y]),
    p.matrix?.entries,
    p.vector_field && [p.vector_field.dx_expr, p.vector_field.dy_expr],
    Boolean(p.tangent), Boolean(p.integral), Boolean(p.series), p.series?.expr,
  ]);
}

export function matchBuiltinMathPresetId(
  payload: MathLabPayloadV2 | null | undefined,
): string | null {
  if (!payload) return null;
  const signature = mathSignature(payload);
  return MATH_LAB_PRESETS.find((preset) => mathSignature(preset.payload) === signature)?.id ?? null;
}

export function matchBuiltinReactivePresetId(
  payload: ReactiveNotebookPayloadV2 | null | undefined,
): string | null {
  if (!payload?.title) return null;
  const matched = REACTIVE_LAB_PRESETS.find(
    (p) => p.payload.title === payload.title || p.zhPayload.title === payload.title,
  );
  return matched?.id ?? null;
}

export const PYODIDE_LAB_PRESETS: readonly PyodideLabPreset[] = [
  {
    id: "native_plot_demo",
    labelKey: "lab.presets.pyodide.nativePlot.label",
    descriptionKey: "lab.presets.pyodide.nativePlot.desc",
    code: `import math

def sinc(x):
    # lim sin(x)/x = 1 as x → 0
    return 1.0 if x == 0 else math.sin(x) / x

xs = [i / 10 for i in range(-40, 41)]
ys = [sinc(x) for x in xs]
lucern_plot(xs, ys, label="sinc(x)", x_label="x (rad)", y_label="sinc(x)", color="c-blue")

samples = [0, 1, 2, 3.1, math.pi, 4]
rows = [["π" if x == math.pi else str(x), f"{sinc(x):.4f}"] for x in samples]
lucern_table(["x (rad)", "sinc(x)"], rows, title="sinc(x)")
print(f"sinc(3.1) ≈ {sinc(3.1):.4f}    sinc(π) = 0")`,
  },
  {
    id: "sympy_calculus",
    labelKey: "lab.presets.pyodide.sympy.label",
    descriptionKey: "lab.presets.pyodide.sympy.desc",
    code: `import sympy as sp

x = sp.symbols("x", real=True)
expr = x**2 * sp.exp(-x)
deriv = sp.simplify(sp.diff(expr, x))
integ = sp.integrate(expr, (x, 0, sp.oo))

lucern_latex(sp.Eq(sp.Derivative(expr, x), deriv))
lucern_latex(sp.Eq(sp.Integral(expr, (x, 0, sp.oo)), integ))
print("f'(x) =", deriv)
print("Integral [0, oo) =", integ)`,
  },
  {
    id: "numpy_eigen",
    labelKey: "lab.presets.pyodide.numpy.label",
    descriptionKey: "lab.presets.pyodide.numpy.desc",
    code: `import numpy as np

A = np.array([[2.0, 1.0], [1.0, 3.0]])
vals, vecs = np.linalg.eigh(A)
print("Eigenvalues:", np.round(vals, 4))
print("Det(A):", round(float(np.linalg.det(A)), 4), "Product of eigenvalues:", round(float(np.prod(vals)), 4))
lucern_table(
    ["Index", "Eigenvalue", "Eigenvector"],
    [[f"λ{i+1}", f"{v:.4f}", str(np.round(vecs[:, i], 3))] for i, v in enumerate(vals)],
    title="Spectral Decomposition of Symmetric A",
)`,
  },
  {
    id: "matplotlib_svg",
    labelKey: "lab.presets.pyodide.matplotlib.label",
    descriptionKey: "lab.presets.pyodide.matplotlib.desc",
    code: `import numpy as np
import matplotlib.pyplot as plt

t = np.linspace(0, 6, 200)
fig, ax = plt.subplots(figsize=(5.5, 2.6))
for zeta in [0.15, 0.4, 1.0]:
    y = np.exp(-zeta * t) * np.cos(2.5 * t)
    ax.plot(t, y, label=f"ζ={zeta}")
ax.set_title("Damped Response (Matplotlib SVG)")
ax.set_xlabel("t")
ax.legend(frameon=False)
print("Rendered Matplotlib vector figure cleanly.")`,
  },
];
