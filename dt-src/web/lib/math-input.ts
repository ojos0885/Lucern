import { browserStorage } from "@/shared/storage";

export type MathCategoryKey =
  | "common"
  | "calculus"
  | "linalg_prob"
  | "greek_physics"
  | "chemistry"
  | "discrete_logic"
  | "biology";

export type MathInsertMode = "latex" | "unicode";

export interface MathSymbolItem {
  id: string;
  category: MathCategoryKey;
  /** Short visual glyph rendered on the button & autocomplete row. */
  glyph: string;
  /** i18n label key describing the symbol or structure. */
  labelKey: string;
  /** LaTeX template using $1, $2, ... for tab-stop cursor slots. */
  latex: string;
  /** Display LaTeX command (also used for backslash autocomplete). */
  command: string;
  /** Direct Unicode character(s) when inserted in plain-symbol mode. */
  unicode?: string;
  /** Additional search keywords. */
  aliases?: readonly string[];
  /** Whether block math ($$...$$) is preferred when inserting into plain text. */
  blockPreferred?: boolean;
}

export interface MathCategoryDef {
  key: MathCategoryKey;
  labelKey: string;
  shortBadge: string;
}

export const RECENT_MATH_STORAGE_KEY = "dt.composer.recentMathItems";
const MAX_RECENT_MATH_ITEMS = 12;

export const MATH_CATEGORIES: readonly MathCategoryDef[] = [
  { key: "common", labelKey: "Common & Algebra", shortBadge: "x²" },
  { key: "calculus", labelKey: "Calculus & Analysis", shortBadge: "∫" },
  { key: "linalg_prob", labelKey: "Linear Algebra & Stats", shortBadge: "[A]" },
  { key: "greek_physics", labelKey: "Greek & Physics", shortBadge: "αℏ" },
  { key: "chemistry", labelKey: "Chemistry & Engineering", shortBadge: "⇌" },
  { key: "discrete_logic", labelKey: "Discrete & Logic", shortBadge: "∀∈" },
  { key: "biology", labelKey: "Biology & Genetics", shortBadge: "Aa" },
];

export const MATH_ITEMS: readonly MathSymbolItem[] = [
  // ── 1. Common & Algebra ──────────────────────────────────────────────────
  {
    id: "frac",
    category: "common",
    glyph: "a/b",
    labelKey: "Fraction",
    latex: "\\frac{$1}{$2}",
    command: "\\frac",
    aliases: ["fraction", "divide", "over", "fenshi"],
  },
  {
    id: "sup",
    category: "common",
    glyph: "xⁿ",
    labelKey: "Superscript / Power",
    latex: "{$1}^{$2}",
    command: "^",
    unicode: "²",
    aliases: ["power", "exponent", "square", "superscript"],
  },
  {
    id: "sub",
    category: "common",
    glyph: "xᵢ",
    labelKey: "Subscript",
    latex: "{$1}_{$2}",
    command: "_",
    unicode: "ᵢ",
    aliases: ["subscript", "index"],
  },
  {
    id: "sqrt",
    category: "common",
    glyph: "√x",
    labelKey: "Square root",
    latex: "\\sqrt{$1}",
    command: "\\sqrt",
    unicode: "√",
    aliases: ["root", "radical"],
  },
  {
    id: "nthroot",
    category: "common",
    glyph: "ⁿ√x",
    labelKey: "n-th root",
    latex: "\\sqrt[$1]{$2}",
    command: "\\sqrt[n]",
    unicode: "∛",
    aliases: ["nthroot", "cuberoot"],
  },
  {
    id: "pm",
    category: "common",
    glyph: "±",
    labelKey: "Plus-minus",
    latex: "\\pm",
    command: "\\pm",
    unicode: "±",
    aliases: ["plusminus"],
  },
  {
    id: "cdot",
    category: "common",
    glyph: "·",
    labelKey: "Dot product / Multiply",
    latex: "\\cdot",
    command: "\\cdot",
    unicode: "·",
    aliases: ["dot", "multiply"],
  },
  {
    id: "times",
    category: "common",
    glyph: "×",
    labelKey: "Cross / Times",
    latex: "\\times",
    command: "\\times",
    unicode: "×",
    aliases: ["cross", "multiply"],
  },
  {
    id: "div",
    category: "common",
    glyph: "÷",
    labelKey: "Division",
    latex: "\\div",
    command: "\\div",
    unicode: "÷",
  },
  {
    id: "neq",
    category: "common",
    glyph: "≠",
    labelKey: "Not equal",
    latex: "\\neq",
    command: "\\neq",
    unicode: "≠",
    aliases: ["ne", "notequal"],
  },
  {
    id: "le",
    category: "common",
    glyph: "≤",
    labelKey: "Less than or equal",
    latex: "\\le",
    command: "\\le",
    unicode: "≤",
    aliases: ["leq", "less"],
  },
  {
    id: "ge",
    category: "common",
    glyph: "≥",
    labelKey: "Greater than or equal",
    latex: "\\ge",
    command: "\\ge",
    unicode: "≥",
    aliases: ["geq", "greater"],
  },
  {
    id: "approx",
    category: "common",
    glyph: "≈",
    labelKey: "Approximately equal",
    latex: "\\approx",
    command: "\\approx",
    unicode: "≈",
  },
  {
    id: "equiv",
    category: "common",
    glyph: "≡",
    labelKey: "Identically equal",
    latex: "\\equiv",
    command: "\\equiv",
    unicode: "≡",
  },
  {
    id: "infty",
    category: "common",
    glyph: "∞",
    labelKey: "Infinity",
    latex: "\\infty",
    command: "\\infty",
    unicode: "∞",
    aliases: ["infinity", "inf"],
  },
  {
    id: "propto",
    category: "common",
    glyph: "∝",
    labelKey: "Proportional to",
    latex: "\\propto",
    command: "\\propto",
    unicode: "∝",
    aliases: ["proportional"],
  },

  // ── 2. Calculus & Analysis ───────────────────────────────────────────────
  {
    id: "int",
    category: "calculus",
    glyph: "∫",
    labelKey: "Indefinite integral",
    latex: "\\int $1 \\,\\mathrm{d}x",
    command: "\\int",
    unicode: "∫",
    aliases: ["integral", "jifen"],
  },
  {
    id: "defint",
    category: "calculus",
    glyph: "∫ₐᵇ",
    labelKey: "Definite integral",
    latex: "\\int_{$1}^{$2} $3 \\,\\mathrm{d}x",
    command: "\\int_{a}^{b}",
    unicode: "∫",
    aliases: ["definite", "integral", "dingjifen"],
  },
  {
    id: "iint",
    category: "calculus",
    glyph: "∬",
    labelKey: "Double integral",
    latex: "\\iint_{$1} $2 \\,\\mathrm{d}\\sigma",
    command: "\\iint",
    unicode: "∬",
    aliases: ["double", "integral"],
  },
  {
    id: "oint",
    category: "calculus",
    glyph: "∮",
    labelKey: "Contour integral",
    latex: "\\oint_{$1} $2 \\,\\mathrm{d}s",
    command: "\\oint",
    unicode: "∮",
    aliases: ["contour", "loop", "integral"],
  },
  {
    id: "sum",
    category: "calculus",
    glyph: "∑",
    labelKey: "Summation",
    latex: "\\sum_{$1}^{$2} $3",
    command: "\\sum",
    unicode: "∑",
    aliases: ["sum", "sigma", "qiuhe"],
  },
  {
    id: "prod",
    category: "calculus",
    glyph: "∏",
    labelKey: "Product",
    latex: "\\prod_{$1}^{$2} $3",
    command: "\\prod",
    unicode: "∏",
    aliases: ["product", "pi"],
  },
  {
    id: "lim",
    category: "calculus",
    glyph: "lim",
    labelKey: "Limit",
    latex: "\\lim_{$1 \\to $2} $3",
    command: "\\lim",
    aliases: ["limit", "jixian"],
  },
  {
    id: "deriv",
    category: "calculus",
    glyph: "dy/dx",
    labelKey: "Derivative",
    latex: "\\frac{\\mathrm{d}$1}{\\mathrm{d}$2}",
    command: "\\frac{dy}{dx}",
    aliases: ["derivative", "daoshu", "dydx"],
  },
  {
    id: "pderiv",
    category: "calculus",
    glyph: "∂y/∂x",
    labelKey: "Partial derivative",
    latex: "\\frac{\\partial $1}{\\partial $2}",
    command: "\\frac{\\partial}{\\partial x}",
    aliases: ["partial", "piandao"],
  },
  {
    id: "partial",
    category: "calculus",
    glyph: "∂",
    labelKey: "Partial symbol",
    latex: "\\partial",
    command: "\\partial",
    unicode: "∂",
  },
  {
    id: "nabla",
    category: "calculus",
    glyph: "∇",
    labelKey: "Nabla / Gradient",
    latex: "\\nabla",
    command: "\\nabla",
    unicode: "∇",
    aliases: ["gradient", "grad", "divergence", "curl"],
  },
  {
    id: "cases",
    category: "calculus",
    glyph: "{f(x)",
    labelKey: "Piecewise function",
    latex: "\\begin{cases} $1, & $2 \\\\ $3, & $4 \\end{cases}",
    command: "\\begin{cases}",
    aliases: ["piecewise", "cases", "fenduan"],
    blockPreferred: true,
  },
  {
    id: "fourier",
    category: "calculus",
    glyph: "ℱ{f}",
    labelKey: "Fourier / Laplace transform",
    latex: "\\mathcal{F}\\{$1\\}",
    command: "\\mathcal{F}",
    unicode: "ℱ",
    aliases: ["fourier", "laplace", "transform"],
  },
  {
    id: "to",
    category: "calculus",
    glyph: "→",
    labelKey: "Approaches / Right arrow",
    latex: "\\to",
    command: "\\to",
    unicode: "→",
    aliases: ["arrow", "approaches"],
  },

  // ── 3. Linear Algebra & Probability / Statistics ─────────────────────────
  {
    id: "pmatrix2",
    category: "linalg_prob",
    glyph: "(2×2)",
    labelKey: "2×2 matrix (parentheses)",
    latex: "\\begin{pmatrix} $1 & $2 \\\\ $3 & $4 \\end{pmatrix}",
    command: "\\pmatrix",
    aliases: ["matrix", "pmatrix", "juzhen"],
  },
  {
    id: "bmatrix2",
    category: "linalg_prob",
    glyph: "[2×2]",
    labelKey: "2×2 matrix (brackets)",
    latex: "\\begin{bmatrix} $1 & $2 \\\\ $3 & $4 \\end{bmatrix}",
    command: "\\bmatrix",
    aliases: ["matrix", "bmatrix", "juzhen"],
  },
  {
    id: "vmatrix2",
    category: "linalg_prob",
    glyph: "|2×2|",
    labelKey: "2×2 determinant",
    latex: "\\begin{vmatrix} $1 & $2 \\\\ $3 & $4 \\end{vmatrix}",
    command: "\\vmatrix",
    aliases: ["determinant", "vmatrix", "hanglieshi"],
  },
  {
    id: "pmatrix3",
    category: "linalg_prob",
    glyph: "(3×3)",
    labelKey: "3×3 matrix",
    latex:
      "\\begin{pmatrix} $1 & $2 & $3 \\\\ $4 & $5 & $6 \\\\ $7 & $8 & $9 \\end{pmatrix}",
    command: "\\pmatrix3",
    aliases: ["matrix3", "3x3"],
    blockPreferred: true,
  },
  {
    id: "vec",
    category: "linalg_prob",
    glyph: "v⃗",
    labelKey: "Vector arrow",
    latex: "\\vec{$1}",
    command: "\\vec",
    aliases: ["vector", "xiangliang"],
  },
  {
    id: "mathbf",
    category: "linalg_prob",
    glyph: "𝐀",
    labelKey: "Bold matrix / vector",
    latex: "\\mathbf{$1}",
    command: "\\mathbf",
    aliases: ["bold", "matrix", "vector"],
  },
  {
    id: "transpose",
    category: "linalg_prob",
    glyph: "Aᵀ",
    labelKey: "Transpose",
    latex: "{$1}^{\\top}",
    command: "\\top",
    unicode: "ᵀ",
    aliases: ["transpose", "zhuanzhi"],
  },
  {
    id: "norm",
    category: "linalg_prob",
    glyph: "‖x‖",
    labelKey: "Norm",
    latex: "\\|$1\\|",
    command: "\\|",
    unicode: "‖",
    aliases: ["norm", "fanshu"],
  },
  {
    id: "inner",
    category: "linalg_prob",
    glyph: "⟨u,v⟩",
    labelKey: "Inner product",
    latex: "\\langle $1, $2 \\rangle",
    command: "\\langle",
    unicode: "⟨⟩",
    aliases: ["inner", "angle", "bra", "ket"],
  },
  {
    id: "otimes",
    category: "linalg_prob",
    glyph: "⊗",
    labelKey: "Tensor / Kronecker product",
    latex: "\\otimes",
    command: "\\otimes",
    unicode: "⊗",
    aliases: ["tensor", "kronecker"],
  },
  {
    id: "expect",
    category: "linalg_prob",
    glyph: "𝔼[X]",
    labelKey: "Expected value",
    latex: "\\mathbb{E}[$1]",
    command: "\\mathbb{E}",
    unicode: "𝔼",
    aliases: ["expectation", "mean", "qiwang"],
  },
  {
    id: "variance",
    category: "linalg_prob",
    glyph: "Var",
    labelKey: "Variance",
    latex: "\\mathrm{Var}($1)",
    command: "\\mathrm{Var}",
    aliases: ["variance", "fangcha"],
  },
  {
    id: "condprob",
    category: "linalg_prob",
    glyph: "P(A|B)",
    labelKey: "Conditional probability",
    latex: "P($1 \\mid $2)",
    command: "\\mid",
    aliases: ["probability", "conditional", "bayes"],
  },
  {
    id: "normal_dist",
    category: "linalg_prob",
    glyph: "𝒩(μ,σ²)",
    labelKey: "Normal distribution",
    latex: "\\mathcal{N}($1, $2)",
    command: "\\mathcal{N}",
    unicode: "𝒩",
    aliases: ["normal", "gaussian"],
  },
  {
    id: "sim",
    category: "linalg_prob",
    glyph: "∼",
    labelKey: "Distributed as",
    latex: "\\sim",
    command: "\\sim",
    unicode: "∼",
    aliases: ["distributed", "tilde"],
  },
  {
    id: "binom",
    category: "linalg_prob",
    glyph: "(ⁿₖ)",
    labelKey: "Binomial coefficient",
    latex: "\\binom{$1}{$2}",
    command: "\\binom",
    aliases: ["binomial", "choose", "combination"],
  },
  {
    id: "det",
    category: "linalg_prob",
    glyph: "det",
    labelKey: "Determinant",
    latex: "\\det($1)",
    command: "\\det",
    aliases: ["determinant", "hanglieshi"],
  },
  {
    id: "sigma_sq",
    category: "linalg_prob",
    glyph: "σ²",
    labelKey: "Population variance (σ²)",
    latex: "\\sigma^{2}",
    command: "\\sigma^2",
    unicode: "σ²",
    aliases: ["variance", "sigma", "fangcha"],
  },
  {
    id: "cov",
    category: "linalg_prob",
    glyph: "Cov",
    labelKey: "Covariance",
    latex: "\\mathrm{Cov}($1, $2)",
    command: "\\mathrm{Cov}",
    aliases: ["covariance", "xiefangcha"],
  },

  // ── 4. Greek Letters & Physics ───────────────────────────────────────────
  {
    id: "alpha",
    category: "greek_physics",
    glyph: "α",
    labelKey: "Alpha",
    latex: "\\alpha",
    command: "\\alpha",
    unicode: "α",
  },
  {
    id: "beta",
    category: "greek_physics",
    glyph: "β",
    labelKey: "Beta",
    latex: "\\beta",
    command: "\\beta",
    unicode: "β",
  },
  {
    id: "gamma",
    category: "greek_physics",
    glyph: "γ",
    labelKey: "Gamma",
    latex: "\\gamma",
    command: "\\gamma",
    unicode: "γ",
  },
  {
    id: "delta",
    category: "greek_physics",
    glyph: "δ",
    labelKey: "Delta (lowercase)",
    latex: "\\delta",
    command: "\\delta",
    unicode: "δ",
  },
  {
    id: "Delta",
    category: "greek_physics",
    glyph: "Δ",
    labelKey: "Delta (change / Laplacian)",
    latex: "\\Delta",
    command: "\\Delta",
    unicode: "Δ",
  },
  {
    id: "epsilon",
    category: "greek_physics",
    glyph: "ε",
    labelKey: "Epsilon",
    latex: "\\varepsilon",
    command: "\\varepsilon",
    unicode: "ε",
    aliases: ["epsilon"],
  },
  {
    id: "theta",
    category: "greek_physics",
    glyph: "θ",
    labelKey: "Theta",
    latex: "\\theta",
    command: "\\theta",
    unicode: "θ",
  },
  {
    id: "lambda",
    category: "greek_physics",
    glyph: "λ",
    labelKey: "Lambda (eigenvalue / wavelength)",
    latex: "\\lambda",
    command: "\\lambda",
    unicode: "λ",
  },
  {
    id: "mu",
    category: "greek_physics",
    glyph: "μ",
    labelKey: "Mu (mean / micro)",
    latex: "\\mu",
    command: "\\mu",
    unicode: "μ",
  },
  {
    id: "pi",
    category: "greek_physics",
    glyph: "π",
    labelKey: "Pi",
    latex: "\\pi",
    command: "\\pi",
    unicode: "π",
  },
  {
    id: "rho",
    category: "greek_physics",
    glyph: "ρ",
    labelKey: "Rho (density / correlation)",
    latex: "\\rho",
    command: "\\rho",
    unicode: "ρ",
  },
  {
    id: "sigma",
    category: "greek_physics",
    glyph: "σ",
    labelKey: "Sigma (std dev / stress)",
    latex: "\\sigma",
    command: "\\sigma",
    unicode: "σ",
  },
  {
    id: "Sigma",
    category: "greek_physics",
    glyph: "Σ",
    labelKey: "Sigma (uppercase)",
    latex: "\\Sigma",
    command: "\\Sigma",
    unicode: "Σ",
  },
  {
    id: "tau",
    category: "greek_physics",
    glyph: "τ",
    labelKey: "Tau (time constant / torque)",
    latex: "\\tau",
    command: "\\tau",
    unicode: "τ",
  },
  {
    id: "phi",
    category: "greek_physics",
    glyph: "φ",
    labelKey: "Phi (phase / flux)",
    latex: "\\varphi",
    command: "\\varphi",
    unicode: "φ",
    aliases: ["phi"],
  },
  {
    id: "Phi",
    category: "greek_physics",
    glyph: "Φ",
    labelKey: "Phi (uppercase)",
    latex: "\\Phi",
    command: "\\Phi",
    unicode: "Φ",
  },
  {
    id: "psi",
    category: "greek_physics",
    glyph: "ψ",
    labelKey: "Psi (wavefunction)",
    latex: "\\psi",
    command: "\\psi",
    unicode: "ψ",
  },
  {
    id: "omega",
    category: "greek_physics",
    glyph: "ω",
    labelKey: "Omega (angular frequency)",
    latex: "\\omega",
    command: "\\omega",
    unicode: "ω",
  },
  {
    id: "Omega",
    category: "greek_physics",
    glyph: "Ω",
    labelKey: "Omega (ohm / sample space)",
    latex: "\\Omega",
    command: "\\Omega",
    unicode: "Ω",
  },
  {
    id: "hbar",
    category: "greek_physics",
    glyph: "ℏ",
    labelKey: "Reduced Planck constant",
    latex: "\\hbar",
    command: "\\hbar",
    unicode: "ℏ",
    aliases: ["planck", "quantum"],
  },
  {
    id: "ket",
    category: "greek_physics",
    glyph: "|ψ⟩",
    labelKey: "Quantum ket state",
    latex: "|$1\\rangle",
    command: "\\rangle",
    unicode: "|ψ⟩",
    aliases: ["ket", "dirac", "quantum"],
  },
  {
    id: "hat",
    category: "greek_physics",
    glyph: "Â",
    labelKey: "Operator / Unit vector hat",
    latex: "\\hat{$1}",
    command: "\\hat",
    aliases: ["operator", "estimator"],
  },
  {
    id: "dot",
    category: "greek_physics",
    glyph: "ẋ",
    labelKey: "Time derivative dot",
    latex: "\\dot{$1}",
    command: "\\dot",
    aliases: ["velocity", "time"],
  },
  {
    id: "degree",
    category: "greek_physics",
    glyph: "°",
    labelKey: "Degree",
    latex: "^{\\circ}",
    command: "\\circ",
    unicode: "°",
    aliases: ["degree", "angle", "temperature"],
  },
  {
    id: "force_vec",
    category: "greek_physics",
    glyph: "F⃗",
    labelKey: "Force vector",
    latex: "\\vec{F}",
    command: "\\vec{F}",
    unicode: "F⃗",
    aliases: ["force", "vector", "li"],
  },
  {
    id: "accel_unit",
    category: "greek_physics",
    glyph: "m/s²",
    labelKey: "Acceleration unit (m/s²)",
    latex: "\\,\\mathrm{m/s^{2}}",
    command: "\\mathrm{m/s^2}",
    unicode: "m/s²",
    aliases: ["acceleration", "unit", "mps2"],
  },

  // ── 5. Chemistry & Engineering ───────────────────────────────────────────
  {
    id: "chem_eq",
    category: "chemistry",
    glyph: "⇌",
    labelKey: "Reversible reaction",
    latex: "\\rightleftharpoons",
    command: "\\rightleftharpoons",
    unicode: "⇌",
    aliases: ["reversible", "equilibrium", "chem", "keni"],
  },
  {
    id: "chem_arrow",
    category: "chemistry",
    glyph: "⟶",
    labelKey: "Reaction arrow",
    latex: "\\longrightarrow",
    command: "\\longrightarrow",
    unicode: "⟶",
    aliases: ["reaction", "yields", "chem"],
  },
  {
    id: "chem_cond",
    category: "chemistry",
    glyph: "→[Δ]",
    labelKey: "Condition reaction arrow",
    latex: "\\xrightarrow[$2]{$1}",
    command: "\\xrightarrow",
    unicode: "→",
    aliases: ["catalyst", "heat", "condition", "chem"],
  },
  {
    id: "chem_gas",
    category: "chemistry",
    glyph: "↑",
    labelKey: "Gas evolution",
    latex: "\\uparrow",
    command: "\\uparrow",
    unicode: "↑",
    aliases: ["gas", "up"],
  },
  {
    id: "chem_precip",
    category: "chemistry",
    glyph: "↓",
    labelKey: "Precipitate",
    latex: "\\downarrow",
    command: "\\downarrow",
    unicode: "↓",
    aliases: ["precipitate", "down"],
  },
  {
    id: "chem_formula",
    category: "chemistry",
    glyph: "AₓBᵧ",
    labelKey: "Chemical formula (upright)",
    latex: "\\mathrm{$1}_{$2}",
    command: "\\mathrm",
    aliases: ["molecule", "chemical", "h2o"],
  },
  {
    id: "chem_ion",
    category: "chemistry",
    glyph: "Mⁿ⁺",
    labelKey: "Ion charge",
    latex: "\\mathrm{$1}^{$2}",
    command: "\\ion",
    aliases: ["ion", "charge", "cation", "anion"],
  },
  {
    id: "chem_isotope",
    category: "chemistry",
    glyph: "¹⁴₆C",
    labelKey: "Nuclide / Isotope",
    latex: "{}^{$1}_{$2}\\mathrm{$3}",
    command: "\\isotope",
    aliases: ["isotope", "nuclear", "atomic"],
  },
  {
    id: "enthalpy",
    category: "chemistry",
    glyph: "ΔH°",
    labelKey: "Standard enthalpy / Gibbs change",
    latex: "\\Delta $1^{\\ominus}",
    command: "\\ominus",
    unicode: "ΔH°",
    aliases: ["enthalpy", "gibbs", "thermodynamics"],
  },
  {
    id: "phasor_angle",
    category: "chemistry",
    glyph: "∠θ",
    labelKey: "Phasor / Angle",
    latex: "\\angle $1",
    command: "\\angle",
    unicode: "∠",
    aliases: ["phasor", "circuit", "angle"],
  },
  {
    id: "perp",
    category: "chemistry",
    glyph: "⊥",
    labelKey: "Perpendicular / Orthogonal",
    latex: "\\perp",
    command: "\\perp",
    unicode: "⊥",
    aliases: ["orthogonal", "perpendicular"],
  },
  {
    id: "parallel",
    category: "chemistry",
    glyph: "∥",
    labelKey: "Parallel",
    latex: "\\parallel",
    command: "\\parallel",
    unicode: "∥",
    aliases: ["parallel"],
  },
  {
    id: "chem_yield",
    category: "chemistry",
    glyph: "→",
    labelKey: "Yields arrow",
    latex: "\\rightarrow",
    command: "\\rightarrow",
    unicode: "→",
    aliases: ["yield", "arrow", "chem"],
  },
  {
    id: "chem_heat",
    category: "chemistry",
    glyph: "Δ",
    labelKey: "Heating / Enthalpy delta",
    latex: "\\Delta",
    command: "\\Delta",
    unicode: "Δ",
    aliases: ["heat", "jiare", "delta"],
  },
  {
    id: "chem_conc",
    category: "chemistry",
    glyph: "mol/L",
    labelKey: "Molar concentration (mol/L)",
    latex: "\\,\\mathrm{mol/L}",
    command: "\\mathrm{mol/L}",
    unicode: "mol/L",
    aliases: ["molarity", "concentration", "nongdu"],
  },

  // ── 6. Computer Science, Discrete Math & Logic ───────────────────────────
  {
    id: "in",
    category: "discrete_logic",
    glyph: "∈",
    labelKey: "Element of",
    latex: "\\in",
    command: "\\in",
    unicode: "∈",
    aliases: ["in", "belongs", "shuyu"],
  },
  {
    id: "notin",
    category: "discrete_logic",
    glyph: "∉",
    labelKey: "Not an element of",
    latex: "\\notin",
    command: "\\notin",
    unicode: "∉",
  },
  {
    id: "subseteq",
    category: "discrete_logic",
    glyph: "⊆",
    labelKey: "Subset or equal",
    latex: "\\subseteq",
    command: "\\subseteq",
    unicode: "⊆",
    aliases: ["subset", "ziji"],
  },
  {
    id: "subset",
    category: "discrete_logic",
    glyph: "⊂",
    labelKey: "Proper subset",
    latex: "\\subset",
    command: "\\subset",
    unicode: "⊂",
  },
  {
    id: "cup",
    category: "discrete_logic",
    glyph: "∪",
    labelKey: "Set union",
    latex: "\\cup",
    command: "\\cup",
    unicode: "∪",
    aliases: ["union", "bingji"],
  },
  {
    id: "cap",
    category: "discrete_logic",
    glyph: "∩",
    labelKey: "Set intersection",
    latex: "\\cap",
    command: "\\cap",
    unicode: "∩",
    aliases: ["intersection", "jiaoji"],
  },
  {
    id: "emptyset",
    category: "discrete_logic",
    glyph: "∅",
    labelKey: "Empty set",
    latex: "\\emptyset",
    command: "\\emptyset",
    unicode: "∅",
    aliases: ["empty", "nullset"],
  },
  {
    id: "forall",
    category: "discrete_logic",
    glyph: "∀",
    labelKey: "For all (universal)",
    latex: "\\forall",
    command: "\\forall",
    unicode: "∀",
    aliases: ["forall", "any", "renyi"],
  },
  {
    id: "exists",
    category: "discrete_logic",
    glyph: "∃",
    labelKey: "There exists",
    latex: "\\exists",
    command: "\\exists",
    unicode: "∃",
    aliases: ["exists", "cunzai"],
  },
  {
    id: "implies",
    category: "discrete_logic",
    glyph: "⇒",
    labelKey: "Implies",
    latex: "\\Rightarrow",
    command: "\\Rightarrow",
    unicode: "⇒",
    aliases: ["implies", "then", "tuichu"],
  },
  {
    id: "iff",
    category: "discrete_logic",
    glyph: "⇔",
    labelKey: "If and only if",
    latex: "\\Leftrightarrow",
    command: "\\Leftrightarrow",
    unicode: "⇔",
    aliases: ["iff", "equivalent", "dengjia"],
  },
  {
    id: "land",
    category: "discrete_logic",
    glyph: "∧",
    labelKey: "Logical AND",
    latex: "\\land",
    command: "\\land",
    unicode: "∧",
    aliases: ["and", "conjunction"],
  },
  {
    id: "lor",
    category: "discrete_logic",
    glyph: "∨",
    labelKey: "Logical OR",
    latex: "\\lor",
    command: "\\lor",
    unicode: "∨",
    aliases: ["or", "disjunction"],
  },
  {
    id: "neg",
    category: "discrete_logic",
    glyph: "¬",
    labelKey: "Logical NOT",
    latex: "\\neg",
    command: "\\neg",
    unicode: "¬",
    aliases: ["not", "negation"],
  },
  {
    id: "reals",
    category: "discrete_logic",
    glyph: "ℝ",
    labelKey: "Real numbers",
    latex: "\\mathbb{R}",
    command: "\\mathbb{R}",
    unicode: "ℝ",
    aliases: ["real", "R"],
  },
  {
    id: "integers",
    category: "discrete_logic",
    glyph: "ℤ",
    labelKey: "Integers",
    latex: "\\mathbb{Z}",
    command: "\\mathbb{Z}",
    unicode: "ℤ",
    aliases: ["integer", "Z"],
  },
  {
    id: "complex",
    category: "discrete_logic",
    glyph: "ℂ",
    labelKey: "Complex numbers",
    latex: "\\mathbb{C}",
    command: "\\mathbb{C}",
    unicode: "ℂ",
    aliases: ["complex", "C"],
  },
  {
    id: "bigo",
    category: "discrete_logic",
    glyph: "𝒪(n)",
    labelKey: "Big-O complexity",
    latex: "\\mathcal{O}($1)",
    command: "\\mathcal{O}",
    unicode: "𝒪",
    aliases: ["bigo", "complexity"],
  },
  {
    id: "floor",
    category: "discrete_logic",
    glyph: "⌊x⌋",
    labelKey: "Floor",
    latex: "\\lfloor $1 \\rfloor",
    command: "\\lfloor",
    unicode: "⌊⌋",
    aliases: ["floor"],
  },
  {
    id: "pmod",
    category: "discrete_logic",
    glyph: "mod",
    labelKey: "Modulo congruence",
    latex: "\\equiv $1 \\pmod{$2}",
    command: "\\pmod",
    aliases: ["mod", "modulo", "congruence"],
  },

  // ── 7. Biology & Genetics (16 STEM symbols) ──────────────────────────────
  {
    id: "bio_cross",
    category: "biology",
    glyph: "×",
    labelKey: "Genetic cross",
    latex: "\\times",
    command: "\\times",
    unicode: "×",
    aliases: ["cross", "hybrid", "zajiao"],
  },
  {
    id: "bio_f1",
    category: "biology",
    glyph: "F₁",
    labelKey: "First filial generation (F₁)",
    latex: "F_{1}",
    command: "F_1",
    unicode: "F₁",
    aliases: ["f1", "filial", "zidaione"],
  },
  {
    id: "bio_f2",
    category: "biology",
    glyph: "F₂",
    labelKey: "Second filial generation (F₂)",
    latex: "F_{2}",
    command: "F_2",
    unicode: "F₂",
    aliases: ["f2", "filial", "zidaitwo"],
  },
  {
    id: "bio_male",
    category: "biology",
    glyph: "♂",
    labelKey: "Male symbol",
    latex: "\\text{♂}",
    command: "\\text{♂}",
    unicode: "♂",
    aliases: ["male", "xiong"],
  },
  {
    id: "bio_female",
    category: "biology",
    glyph: "♀",
    labelKey: "Female symbol",
    latex: "\\text{♀}",
    command: "\\text{♀}",
    unicode: "♀",
    aliases: ["female", "ci"],
  },
  {
    id: "bio_x_dom",
    category: "biology",
    glyph: "Xᴮ",
    labelKey: "X-linked dominant allele",
    latex: "X^{B}",
    command: "X^B",
    unicode: "Xᴮ",
    aliases: ["allele", "xlinked", "dominant"],
  },
  {
    id: "bio_x_rec",
    category: "biology",
    glyph: "Xᵇ",
    labelKey: "X-linked recessive allele",
    latex: "X^{b}",
    command: "X^b",
    unicode: "Xᵇ",
    aliases: ["allele", "xlinked", "recessive"],
  },
  {
    id: "bio_y",
    category: "biology",
    glyph: "Y",
    labelKey: "Y chromosome",
    latex: "Y",
    command: "Y",
    unicode: "Y",
    aliases: ["chromosome", "ychromosome"],
  },
  {
    id: "bio_dir_3to5",
    category: "biology",
    glyph: "3'→5'",
    labelKey: "3' to 5' strand direction",
    latex: "3'\\to 5'",
    command: "3'->5'",
    unicode: "3'→5'",
    aliases: ["dna", "strand", "antiparallel", "3to5"],
  },
  {
    id: "bio_dir_5to3",
    category: "biology",
    glyph: "5'→3'",
    labelKey: "5' to 3' strand direction",
    latex: "5'\\to 3'",
    command: "5'->3'",
    unicode: "5'→3'",
    aliases: ["dna", "mrna", "strand", "5to3"],
  },
  {
    id: "bio_rev",
    category: "biology",
    glyph: "⇌",
    labelKey: "Bio reversible reaction",
    latex: "\\rightleftharpoons",
    command: "\\rightleftharpoons",
    unicode: "⇌",
    aliases: ["reversible", "enzyme", "atp"],
  },
  {
    id: "bio_atp",
    category: "biology",
    glyph: "ATP",
    labelKey: "Adenosine triphosphate (ATP)",
    latex: "\\mathrm{ATP}",
    command: "\\mathrm{ATP}",
    unicode: "ATP",
    aliases: ["atp", "energy", "respiration"],
  },
  {
    id: "bio_co2",
    category: "biology",
    glyph: "CO₂",
    labelKey: "Carbon dioxide (CO₂)",
    latex: "\\mathrm{CO}_{2}",
    command: "\\mathrm{CO_2}",
    unicode: "CO₂",
    aliases: ["co2", "photosynthesis", "respiration"],
  },
  {
    id: "bio_o2",
    category: "biology",
    glyph: "O₂",
    labelKey: "Oxygen (O₂)",
    latex: "\\mathrm{O}_{2}",
    command: "\\mathrm{O_2}",
    unicode: "O₂",
    aliases: ["o2", "oxygen", "photosynthesis"],
  },
  {
    id: "bio_k_half",
    category: "biology",
    glyph: "K/2",
    labelKey: "Carrying capacity half (K/2)",
    latex: "\\frac{K}{2}",
    command: "\\frac{K}{2}",
    unicode: "K/2",
    aliases: ["logistic", "population", "carrying"],
  },
  {
    id: "bio_hw",
    category: "biology",
    glyph: "p²+2pq+q²=1",
    labelKey: "Hardy-Weinberg equilibrium",
    latex: "p^{2}+2pq+q^{2}=1",
    command: "p^2+2pq+q^2=1",
    unicode: "p²+2pq+q²=1",
    aliases: ["hardy", "weinberg", "allele", "population"],
  },
];

export const MATH_ITEMS_BY_ID: ReadonlyMap<string, MathSymbolItem> = new Map(
  MATH_ITEMS.map((item) => [item.id, item]),
);

export function loadRecentMathIds(): string[] {
  try {
    const raw = browserStorage.readRaw("local", RECENT_MATH_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    const validIds = new Set(MATH_ITEMS.map((item) => item.id));
    return parsed.filter(
      (id): id is string => typeof id === "string" && validIds.has(id),
    );
  } catch {
    return [];
  }
}

export function recordRecentMathId(id: string): string[] {
  const current = loadRecentMathIds().filter((existing) => existing !== id);
  const next = [id, ...current].slice(0, MAX_RECENT_MATH_ITEMS);
  try {
    browserStorage.writeRaw(
      "local",
      RECENT_MATH_STORAGE_KEY,
      JSON.stringify(next),
    );
  } catch {
    // Storage quota or SSR fallback.
  }
  return next;
}

/**
 * Determine whether `cursorPos` sits inside an open or closed math region
 * ($...$, $$...$$, \(...\), \[...\]).
 */
export function isCaretInsideMath(text: string, cursorPos: number): boolean {
  const pos = Math.max(0, Math.min(text.length, cursorPos));
  let inSingle = false;
  let inDouble = false;
  let inParen = false;
  let inBracket = false;

  for (let i = 0; i < pos; i += 1) {
    if (text[i] === "\\") {
      const next = text[i + 1];
      if (next === "(" && !inSingle && !inDouble && !inBracket) {
        inParen = true;
        i += 1;
        continue;
      }
      if (next === ")" && inParen) {
        inParen = false;
        i += 1;
        continue;
      }
      if (next === "[" && !inSingle && !inDouble && !inParen) {
        inBracket = true;
        i += 1;
        continue;
      }
      if (next === "]" && inBracket) {
        inBracket = false;
        i += 1;
        continue;
      }
      if (next === "$" || next === "\\") {
        i += 1;
        continue;
      }
    }
    if (inParen || inBracket) continue;

    if (text[i] === "$") {
      if (text[i + 1] === "$") {
        if (!inSingle) {
          inDouble = !inDouble;
          i += 1;
          continue;
        }
      }
      if (!inDouble) {
        if (text[i] === "\n") {
          inSingle = false;
        } else {
          inSingle = !inSingle;
        }
      }
    } else if (text[i] === "\n" && inSingle) {
      // Single-$ inline math does not span across blank lines.
      if (text[i + 1] === "\n") inSingle = false;
    }
  }

  return inSingle || inDouble || inParen || inBracket;
}

export interface MathInsertionResult {
  value: string;
  selectionStart: number;
  selectionEnd: number;
}

/**
 * Build an m×n matrix LaTeX template with $1..$k slots.
 */
export function buildMatrixLatex(
  rows: number,
  cols: number,
  bracket: "pmatrix" | "bmatrix" | "vmatrix" = "pmatrix",
): MathSymbolItem {
  const r = Math.max(1, Math.min(6, Math.floor(rows)));
  const c = Math.max(1, Math.min(6, Math.floor(cols)));
  let slot = 1;
  const rowStrings: string[] = [];
  for (let i = 0; i < r; i += 1) {
    const cells: string[] = [];
    for (let j = 0; j < c; j += 1) {
      cells.push(`$${slot}`);
      slot += 1;
    }
    rowStrings.push(cells.join(" & "));
  }
  return {
    id: `custom_${bracket}_${r}x${c}`,
    category: "linalg_prob",
    glyph: `${r}×${c}`,
    labelKey: "Custom matrix",
    latex: `\\begin{${bracket}} ${rowStrings.join(" \\\\ ")} \\end{${bracket}}`,
    command: `\\begin{${bracket}}`,
    blockPreferred: r >= 3 || c >= 3,
  };
}

/**
 * Context-aware insertion of a STEM symbol or LaTeX template into a textarea.
 *
 * - In "unicode" mode (when the item defines a unicode character), inserts the
 *   raw symbol directly.
 * - In "latex" mode, checks whether the caret is already inside $...$ or $$...$$:
 *   if so, inserts the raw LaTeX template without double-wrapping in $;
 *   if outside math mode, wraps in $...$ (or $$...$$ when forceBlock is true).
 * - If the user selected text before inserting a slotted template, places the
 *   selected text into $1 and advances the caret to $2 (or after $1).
 */
export function applyMathInsertion(
  text: string,
  selectionStart: number,
  selectionEnd: number,
  item: MathSymbolItem,
  options?: {
    mode?: MathInsertMode;
    forceBlock?: boolean;
  },
): MathInsertionResult {
  const start = Math.max(0, Math.min(text.length, selectionStart));
  const end = Math.max(start, Math.min(text.length, selectionEnd));
  const selectedText = text.slice(start, end);
  const mode = options?.mode ?? "latex";

  if (mode === "unicode" && item.unicode) {
    const nextValue = text.slice(0, start) + item.unicode + text.slice(end);
    const caret = start + item.unicode.length;
    return { value: nextValue, selectionStart: caret, selectionEnd: caret };
  }

  const insideMath = isCaretInsideMath(text, start);
  const useBlock =
    !insideMath && Boolean(options?.forceBlock ?? item.blockPreferred);

  // Match whole slot numbers: matrices can contain $10 and beyond.
  const hasSlot1 = /\$1(?!\d)/.test(item.latex);
  const hasSlot2 = /\$2(?!\d)/.test(item.latex);
  const CARET_MARKER = "\u0000";

  let expanded = item.latex;
  if (hasSlot1) {
    expanded = expanded.replace(/\$(\d+)/g, (_slot, number: string) => {
      if (number === "1") return selectedText || CARET_MARKER;
      if (number === "2" && selectedText) return CARET_MARKER;
      return "";
    });
    if (selectedText && !hasSlot2) {
      expanded = `${expanded}${CARET_MARKER}`;
    }
  } else {
    // Bare macro like \alpha: if followed by an ASCII letter in math mode, add a space.
    const nextChar = text[end] ?? "";
    const needsSpace =
      insideMath &&
      /^\\[a-zA-Z]+$/.test(expanded) &&
      /^[a-zA-Z]/.test(nextChar);
    expanded = `${expanded}${needsSpace ? " " : ""}${CARET_MARKER}`;
  }

  let wrapped = expanded;
  if (!insideMath) {
    wrapped = useBlock ? `$$\n${expanded}\n$$` : `$${expanded}$`;
  }

  const markerOffset = wrapped.indexOf(CARET_MARKER);
  const cleanSnippet = wrapped.replace(CARET_MARKER, "");
  const nextValue = text.slice(0, start) + cleanSnippet + text.slice(end);
  const caret =
    start + (markerOffset >= 0 ? markerOffset : cleanSnippet.length);

  return {
    value: nextValue,
    selectionStart: caret,
    selectionEnd: caret,
  };
}

export interface MathSlashMatch {
  tokenStart: number;
  tokenEnd: number;
  query: string;
  matches: MathSymbolItem[];
}

/**
 * Detect a trailing `\command` prefix at the caret for inline LaTeX autocomplete.
 * Ignores Windows drive paths (`C:\...`) and mid-word backslashes (`foo\bar`).
 */
export function matchMathSlashQuery(
  text: string,
  cursorPos: number,
  recentIds: readonly string[] = [],
): MathSlashMatch | null {
  const pos = Math.max(0, Math.min(text.length, cursorPos));
  const prefix = text.slice(0, pos);
  const match = /(?:^|[^a-zA-Z0-9_.:/\\])\\([a-zA-Z]{1,18})$/.exec(prefix);
  if (!match) return null;

  const query = match[1].toLowerCase();
  const tokenStart = pos - query.length - 1;
  const recentOrder = new Map(recentIds.map((id, idx) => [id, idx]));

  const scored: Array<{ item: MathSymbolItem; score: number }> = [];
  for (const item of MATH_ITEMS) {
    const bareCommand = item.command.replace(/^\\+/, "").toLowerCase();
    const idLower = item.id.toLowerCase();
    const aliases = item.aliases ?? [];

    let score = -1;
    if (bareCommand === query || idLower === query) {
      score = 100;
    } else if (bareCommand.startsWith(query)) {
      score = 85 - (bareCommand.length - query.length);
    } else if (idLower.startsWith(query)) {
      score = 75 - (idLower.length - query.length);
    } else if (aliases.some((alias) => alias.toLowerCase().startsWith(query))) {
      score = 65;
    } else if (bareCommand.includes(query)) {
      score = 40;
    }

    if (score > 0) {
      const recentRank = recentOrder.get(item.id);
      if (recentRank !== undefined) {
        score += Math.max(2, 12 - recentRank);
      }
      scored.push({ item, score });
    }
  }

  if (scored.length === 0) return null;
  scored.sort((a, b) => b.score - a.score);

  return {
    tokenStart,
    tokenEnd: pos,
    query,
    matches: scored.slice(0, 8).map((entry) => entry.item),
  };
}

/**
 * Replace the active `\query` prefix with the chosen math item.
 */
export function applyMathSlashCompletion(
  text: string,
  cursorPos: number,
  item: MathSymbolItem,
): MathInsertionResult {
  const match = matchMathSlashQuery(text, cursorPos);
  if (!match) {
    return applyMathInsertion(text, cursorPos, cursorPos, item);
  }
  const stripped = text.slice(0, match.tokenStart) + text.slice(match.tokenEnd);
  return applyMathInsertion(stripped, match.tokenStart, match.tokenStart, item);
}

/**
 * When the caret is inside an active math formula ($...$ or $$...$$),
 * pressing Tab jumps to the next empty/next `{...}` slot, matrix cell `&`,
 * or finally right outside the closing `$` / `$$`.
 *
 * Returns null when the caret is outside math mode so normal Tab focus order
 * is completely unaffected.
 */
export function jumpNextMathSlot(
  text: string,
  selectionStart: number,
  selectionEnd: number,
): { selectionStart: number; selectionEnd: number } | null {
  const pos = Math.max(0, Math.min(text.length, selectionEnd));
  if (!isCaretInsideMath(text, pos)) return null;

  // Find the end of the current math span.
  let closeIndex = -1;
  let closeLen = 1;
  for (let i = pos; i < text.length; i += 1) {
    if (text[i] === "\\") {
      if (text[i + 1] === ")" || text[i + 1] === "]") {
        closeIndex = i;
        closeLen = 2;
        break;
      }
      i += 1;
      continue;
    }
    if (text[i] === "$") {
      closeIndex = i;
      closeLen = text[i + 1] === "$" ? 2 : 1;
      break;
    }
  }

  const searchLimit = closeIndex >= 0 ? closeIndex : text.length;
  for (let i = pos; i < searchLimit; i += 1) {
    if (text[i] === "\\") {
      i += 1;
      continue;
    }
    // Jump inside the next `{...}` or `[...]` group after the current position.
    if (text[i] === "{" || text[i] === "[") {
      return { selectionStart: i + 1, selectionEnd: i + 1 };
    }
    // Inside a matrix or cases block, jump past `&` to the next cell.
    if (text[i] === "&") {
      const nextCell = text[i + 1] === " " ? i + 2 : i + 1;
      return { selectionStart: nextCell, selectionEnd: nextCell };
    }
  }

  // No further slot inside the formula: jump right outside the closing delimiter.
  if (closeIndex >= 0) {
    const exitPos = closeIndex + closeLen;
    return { selectionStart: exitPos, selectionEnd: exitPos };
  }
  return null;
}

/**
 * Wrap a non-empty text selection in `$selection$` when the user presses `$`.
 */
export function wrapSelectionWithDollar(
  text: string,
  selectionStart: number,
  selectionEnd: number,
): MathInsertionResult | null {
  if (selectionEnd <= selectionStart) return null;
  const start = Math.max(0, Math.min(text.length, selectionStart));
  const end = Math.max(start, Math.min(text.length, selectionEnd));
  const selected = text.slice(start, end);
  if (!selected || selected.includes("\n\n")) return null;

  const value = `${text.slice(0, start)}$${selected}$${text.slice(end)}`;
  return {
    value,
    selectionStart: start + 1,
    selectionEnd: end + 1,
  };
}

export interface ExtractedMathExpression {
  id: string;
  raw: string;
  tex: string;
  displayMode: boolean;
  start: number;
  /** Offset in the source text where the inner LaTeX content starts (after `$`, `$$`, `\(` or `\[`). */
  contentStart: number;
  end: number;
  isCurrent: boolean;
  unclosed: boolean;
  errorHint: string | null;
}

/**
 * Validate common LaTeX structural errors before rendering so the learner gets
 * an immediate, human-readable hint.
 */
export function validateLatexSyntax(
  tex: string,
  unclosed = false,
): string | null {
  if (unclosed) return "Unclosed formula delimiter ($)";
  const trimmed = tex.trim();
  if (!trimmed) return "Empty formula";
  if (/(?:^|[^\\])\\$/.test(trimmed)) {
    return "Incomplete LaTeX command (\\)";
  }

  let braceDepth = 0;
  for (let i = 0; i < trimmed.length; i += 1) {
    if (trimmed[i] === "\\") {
      i += 1;
      continue;
    }
    if (trimmed[i] === "{") braceDepth += 1;
    else if (trimmed[i] === "}") braceDepth -= 1;
    if (braceDepth < 0) return "Extra closing brace (})";
  }
  if (braceDepth > 0) return "Missing closing brace (})";

  const begins = [...trimmed.matchAll(/\\begin\{([a-zA-Z*]+)\}/g)].map(
    (m) => m[1],
  );
  const ends = [...trimmed.matchAll(/\\end\{([a-zA-Z*]+)\}/g)].map((m) => m[1]);
  if (begins.length > ends.length) {
    return `Missing \\end{${begins[begins.length - 1]}}`;
  }
  if (ends.length > begins.length) {
    return `Unexpected \\end{${ends[ends.length - 1]}}`;
  }
  return null;
}

/**
 * Fast check whether a draft has any math delimiters worth mounting the preview for.
 */
export function hasMathCandidate(text: string): boolean {
  return /\$|\\[([]/.test(text);
}

/**
 * Extract all inline and block math expressions from a draft, including an
 * in-progress unclosed `$` expression at the caret so live preview updates on
 * every keystroke.
 */
export function extractMathExpressions(
  text: string,
  cursorPos = text.length,
): ExtractedMathExpression[] {
  if (!hasMathCandidate(text)) return [];
  const results: ExtractedMathExpression[] = [];
  let i = 0;

  while (i < text.length) {
    if (text[i] === "\\") {
      const next = text[i + 1];
      if (next === "(" || next === "[") {
        const displayMode = next === "[";
        const closeSeq = displayMode ? "\\]" : "\\)";
        const closeIdx = text.indexOf(closeSeq, i + 2);
        const end = closeIdx >= 0 ? closeIdx + 2 : text.length;
        const tex = text.slice(i + 2, closeIdx >= 0 ? closeIdx : text.length);
        const unclosed = closeIdx < 0;
        if (tex.trim() || !unclosed) {
          results.push({
            id: `math-${i}`,
            raw: text.slice(i, end),
            tex,
            displayMode,
            start: i,
            contentStart: i + 2,
            end,
            isCurrent: cursorPos >= i && cursorPos <= end,
            unclosed,
            errorHint: validateLatexSyntax(tex, unclosed),
          });
        }
        i = end;
        continue;
      }
      i += 2;
      continue;
    }

    if (text[i] === "$") {
      const displayMode = text[i + 1] === "$";
      const openLen = displayMode ? 2 : 1;
      // Avoid matching currency like "$100 and $200" when a space or digit is not math:
      // still allow `$x$` or `$1/2$` or unclosed `$...` when it contains math tokens.
      let closeIdx = -1;
      for (let j = i + openLen; j < text.length; j += 1) {
        if (text[j] === "\\") {
          j += 1;
          continue;
        }
        if (!displayMode && text[j] === "\n" && text[j + 1] === "\n") {
          break;
        }
        if (text[j] === "$") {
          if (displayMode) {
            if (text[j + 1] === "$") {
              closeIdx = j;
              break;
            }
          } else {
            closeIdx = j;
            break;
          }
        }
      }

      const end = closeIdx >= 0 ? closeIdx + openLen : text.length;
      const tex = text.slice(i + openLen, closeIdx >= 0 ? closeIdx : text.length);
      const unclosed = closeIdx < 0;
      const trimmedTex = tex.trim();
      const hasLatexStructure = /\\[A-Za-z{}%]|[\^_=<>]/.test(tex);
      const nextCharAfterClose = closeIdx >= 0 ? (text[closeIdx + openLen] ?? "") : "";

      // Academic LaTeX currency guard: reject currency pairs/ranges like "$5-$10",
      // "$50 to $100", "$100, $200", or "价格是$50到$100", plus unclosed "$10 区间".
      // Advance by 1 char on rejected single-$ currency so a following real formula
      // (e.g. "Costs $5, solve $x+1=2$") is still parsed cleanly.
      const isClosedCurrencyPair =
        !displayMode &&
        !unclosed &&
        !hasLatexStructure &&
        ((/\d/.test(nextCharAfterClose) && /^\d/.test(trimmedTex)) ||
          /^\d+(?:[.,]\d+)?(?:\s*[-–—~,/]\s*|\s+(?:to|and|or|vs|per|of|for|in|at|from|至|到|和|与)\s*)$/i.test(
            trimmedTex,
          ) ||
          /^\d+(?:[.,]\d+)?(?:,\s+|\s+)(?:[a-zA-Z]{2,}|[\u4e00-\u9fff])/.test(trimmedTex));

      // Ignore plain currency like "$100" or "$10 区间。" when unclosed without math operators.
      const looksLikePlainCurrency =
        !displayMode &&
        unclosed &&
        !hasLatexStructure &&
        !/[+\-*/]/.test(tex) &&
        /^\d+(?:[.,]\d+)?(?:$|[\s,.;:!?，。；：！？)）\]]|[\u4e00-\u9fff])/.test(trimmedTex);

      if (isClosedCurrencyPair) {
        i += 1;
        continue;
      }

      if (!looksLikePlainCurrency && trimmedTex.length > 0) {
        results.push({
          id: `math-${i}`,
          raw: text.slice(i, end),
          tex,
          displayMode,
          start: i,
          contentStart: i + openLen,
          end,
          isCurrent: cursorPos >= i && cursorPos <= end,
          unclosed,
          errorHint: validateLatexSyntax(tex, unclosed),
        });
      }
      i = end;
      continue;
    }

    i += 1;
  }

  return results;
}

/**
 * Convert a catalog item's `$1..$9` slot template into a MathLive interactive
 * placeholder snippet (`#?`), so `<math-field>` renders visible dotted boxes
 * (`□`) for every fillable slot and auto-selects the first slot.
 */
export function toMathliveSnippet(item: MathSymbolItem): string {
  return item.latex.replace(/\$[1-9]/g, "#?");
}

/**
 * Strip unfilled MathLive `\placeholder{}` tokens before committing LaTeX to
 * the composer textarea.
 */
export function sanitizeMathliveLatex(raw: string): string {
  return raw
    .replace(/\\placeholder(?:\[[^\]]*\])?\{[^}]*\}/g, "")
    .replace(/\\(?:text)?backslash\s*([A-Za-z]+)/g, "\\$1")
    .replace(/\s+\n/g, "\n")
    .trim();
}

/**
 * Decorate raw LaTeX for KaTeX preview so empty parameter slots like
 * `\sqrt[]{}`, `\frac{}{}`, `\int_{}^{}`, `^{}`, `_{}` render as clear visible
 * boxes (`□` / highlighted active box at the caret) instead of blank space.
 */
export function decoratePreviewLatex(
  tex: string,
  relativeCaret?: number,
): string {
  let out = "";
  let i = 0;

  while (i < tex.length) {
    // Keep escaped characters intact.
    if (tex[i] === "\\" && i + 1 < tex.length) {
      out += tex[i] + tex[i + 1];
      i += 2;
      continue;
    }

    // Empty curly-brace slot `{}` (or whitespace-only `{ }`).
    if (tex[i] === "{") {
      let j = i + 1;
      while (j < tex.length && tex[j] === " ") j += 1;
      if (tex[j] === "}") {
        const isActive =
          relativeCaret !== undefined &&
          relativeCaret > i &&
          relativeCaret <= j;
        out += isActive
          ? "{\\color{royalblue}{\\boxed{\\,\\cdot\\,}}}"
          : "{\\color{gray}{\\square}}";
        i = j + 1;
        continue;
      }
    }

    // Empty optional square-bracket slot `[]` immediately after `\sqrt` or `\xrightarrow`.
    if (tex[i] === "[") {
      let j = i + 1;
      while (j < tex.length && tex[j] === " ") j += 1;
      if (
        tex[j] === "]" &&
        /(?:\\sqrt|\\xrightarrow|\\xleftarrow)$/.test(tex.slice(0, i))
      ) {
        const isActive =
          relativeCaret !== undefined &&
          relativeCaret > i &&
          relativeCaret <= j;
        out += isActive
          ? "[\\color{royalblue}{\\boxed{\\cdot}}]"
          : "[\\color{gray}{\\square}]";
        i = j + 1;
        continue;
      }
    }

    out += tex[i];
    i += 1;
  }

  return out;
}

/**
 * Insert or replace a complete LaTeX formula produced by the WYSIWYG visual
 * editor into the controlled textarea.
 */
export function applyRawLatexInsertion(
  text: string,
  selectionStart: number,
  selectionEnd: number,
  rawLatex: string,
  options?: {
    forceBlock?: boolean;
    replaceRange?: { start: number; end: number } | null;
  },
): MathInsertionResult {
  const clean = sanitizeMathliveLatex(rawLatex);
  const rangeStart = options?.replaceRange
    ? Math.max(0, Math.min(text.length, options.replaceRange.start))
    : Math.max(0, Math.min(text.length, selectionStart));
  const rangeEnd = options?.replaceRange
    ? Math.max(rangeStart, Math.min(text.length, options.replaceRange.end))
    : Math.max(rangeStart, Math.min(text.length, selectionEnd));

  if (!clean) {
    return { value: text, selectionStart: rangeStart, selectionEnd: rangeEnd };
  }

  const insideMath = !options?.replaceRange && isCaretInsideMath(text, rangeStart);
  const wrapped = insideMath
    ? clean
    : options?.forceBlock
      ? `$$\n${clean}\n$$`
      : `$${clean}$`;

  const nextValue = text.slice(0, rangeStart) + wrapped + text.slice(rangeEnd);
  const caret = rangeStart + wrapped.length;
  return {
    value: nextValue,
    selectionStart: caret,
    selectionEnd: caret,
  };
}

export function getClosedValidMathExpressions(
  text: string,
): ExtractedMathExpression[] {
  return extractMathExpressions(text, text.length).filter(
    (expr) => !expr.unclosed && !expr.errorHint && expr.tex.trim().length > 0,
  );
}
