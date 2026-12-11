"use client";

import { useMemo, useState, type KeyboardEvent } from "react";
import { ChevronDown, ChevronUp } from "lucide-react";
import { useTranslation } from "react-i18next";
import { isImeComposing } from "@/lib/ime";
import {
  MATH_ITEMS_BY_ID,
  type MathInsertMode,
  type MathSymbolItem,
} from "@/lib/math-input";
import Tooltip from "@/shared/ui/Tooltip";

export interface StemQuickSymbolBarProps {
  subjectId?: string;
  onInsertSymbol: (
    item: MathSymbolItem,
    options?: { mode?: MathInsertMode; forceBlock?: boolean },
  ) => void;
  onOpenPalette?: () => void;
  defaultExpanded?: boolean;
}

const SUBJECT_PRESET_IDS: Record<string, readonly string[]> = {
  j_math: ["frac", "sup", "sqrt", "pm", "le", "ge", "neq", "approx", "degree", "pi"],
  h_math: [
    "frac",
    "sup",
    "sqrt",
    "hs_abs",
    "pm",
    "le",
    "ge",
    "infty",
    "in",
    "subseteq",
    "cup",
    "cap",
    "emptyset",
    "forall",
    "implies",
    "vec",
    "theta",
    "pi",
    "hs_log",
    "hs_ln",
    "hs_prime",
    "deriv",
    "defint",
    "binom",
  ],
  u_calc: [
    "lim",
    "int",
    "defint",
    "partial",
    "nabla",
    "infty",
    "u_dx",
    "to",
    "frac",
    "sum",
    "deriv",
    "pderiv",
  ],
  u_linalg: [
    "det",
    "transpose",
    "u_inv",
    "lambda",
    "u_rank",
    "u_oplus",
    "pmatrix2",
    "bmatrix2",
    "vec",
    "norm",
    "inner",
  ],
  u_prob: [
    "condprob",
    "u_prob_ex",
    "u_prob_dx",
    "u_prob_norm",
    "u_prob_chi2",
    "u_prob_phi",
    "variance",
    "binom",
    "sum",
    "int",
  ],
  j_phys: ["frac", "Delta", "force_vec", "accel_unit", "Omega", "rho", "degree", "times", "approx", "propto"],
  h_phys: [
    "frac",
    "sup",
    "sqrt",
    "phys_sci_ten",
    "force_vec",
    "Delta",
    "theta",
    "mu",
    "Omega",
    "accel_unit",
    "degree",
    "phys_deg_c",
    "Phi",
    "omega",
    "lambda",
    "phys_nu",
    "pi",
  ],
  j_chem: ["chem_gas", "chem_precip", "chem_yield", "chem_eq", "chem_heat_triangle", "chem_plus_ion", "chem_minus_ion", "chem_sub_2", "chem_sub_3"],
  h_chem: [
    "chem_eq",
    "chem_yield",
    "chem_ksp",
    "chem_ph",
    "chem_delta_h",
    "chem_gas",
    "chem_precip",
    "chem_heat",
    "chem_conc",
    "chem_electron",
    "chem_ion",
    "chem_formula",
  ],
  h_bio: [
    "bio_cross",
    "bio_f1",
    "bio_f2",
    "bio_male",
    "bio_female",
    "bio_x_dom",
    "bio_x_rec",
    "bio_dir_5to3",
    "bio_dir_3to5",
    "bio_atp",
    "bio_co2",
    "bio_o2",
    "bio_k_half",
    "bio_hw",
  ],
};

const EXTRA_SYMBOL_ITEMS: Record<string, MathSymbolItem> = {
  chem_heat_triangle: {
    id: "chem_heat_triangle",
    category: "chemistry",
    glyph: "△",
    labelKey: "phase1_ui.symbolBar.heatTriangle",
    latex: "\\triangle",
    command: "\\triangle",
    unicode: "△",
    aliases: ["heat", "triangle", "jiare"],
  },
  chem_plus_ion: {
    id: "chem_plus_ion",
    category: "chemistry",
    glyph: "⁺",
    labelKey: "phase1_ui.symbolBar.plusIon",
    latex: "^{+}",
    command: "^{+}",
    unicode: "⁺",
    aliases: ["cation", "plus", "charge"],
  },
  chem_minus_ion: {
    id: "chem_minus_ion",
    category: "chemistry",
    glyph: "⁻",
    labelKey: "phase1_ui.symbolBar.minusIon",
    latex: "^{-}",
    command: "^{-}",
    unicode: "⁻",
    aliases: ["anion", "minus", "charge"],
  },
  chem_sub_2: {
    id: "chem_sub_2",
    category: "chemistry",
    glyph: "₂",
    labelKey: "phase1_ui.symbolBar.sub2",
    latex: "_{2}",
    command: "_{2}",
    unicode: "₂",
    aliases: ["sub2", "2", "formula"],
  },
  chem_sub_3: {
    id: "chem_sub_3",
    category: "chemistry",
    glyph: "₃",
    labelKey: "phase1_ui.symbolBar.sub3",
    latex: "_{3}",
    command: "_{3}",
    unicode: "₃",
    aliases: ["sub3", "3", "formula"],
  },
  hs_abs: {
    id: "hs_abs",
    category: "common",
    glyph: "|x|",
    labelKey: "phase2_ui.symbolBar.abs",
    latex: "\\lvert $1 \\rvert",
    command: "\\lvert",
    unicode: "|x|",
    aliases: ["abs", "modulus", "jueduizhi"],
  },
  hs_log: {
    id: "hs_log",
    category: "common",
    glyph: "logₐb",
    labelKey: "phase2_ui.symbolBar.logBase",
    latex: "\\log_{$1}{$2}",
    command: "\\log",
    aliases: ["log", "logarithm", "duishu"],
  },
  hs_ln: {
    id: "hs_ln",
    category: "calculus",
    glyph: "ln",
    labelKey: "phase2_ui.symbolBar.ln",
    latex: "\\ln $1",
    command: "\\ln",
    aliases: ["ln", "natural log"],
  },
  hs_prime: {
    id: "hs_prime",
    category: "calculus",
    glyph: "f′",
    labelKey: "phase2_ui.symbolBar.derivPrime",
    latex: "f'($1)",
    command: "f'",
    unicode: "′",
    aliases: ["prime", "derivative", "daoshu"],
  },
  phys_sci_ten: {
    id: "phys_sci_ten",
    category: "greek_physics",
    glyph: "×10ⁿ",
    labelKey: "phase2_ui.symbolBar.sciTen",
    latex: "\\times 10^{$1}",
    command: "\\times 10^",
    unicode: "×10",
    aliases: ["scientific", "exponent", "power10"],
  },
  phys_deg_c: {
    id: "phys_deg_c",
    category: "greek_physics",
    glyph: "°C",
    labelKey: "phase2_ui.symbolBar.degCelsius",
    latex: "^{\\circ}\\mathrm{C}",
    command: "^\\circ C",
    unicode: "°C",
    aliases: ["celsius", "temperature", "sheshidu"],
  },
  phys_nu: {
    id: "phys_nu",
    category: "greek_physics",
    glyph: "ν",
    labelKey: "phase2_ui.symbolBar.freqNu",
    latex: "\\nu",
    command: "\\nu",
    unicode: "ν",
    aliases: ["nu", "frequency", "photon"],
  },
  chem_ksp: {
    id: "chem_ksp",
    category: "chemistry",
    glyph: "Kₛₚ",
    labelKey: "phase3_ui.symbolBar.ksp",
    latex: "K_{\\mathrm{sp}}",
    command: "K_sp",
    unicode: "Ksp",
    aliases: ["ksp", "solubility", "precipitate"],
  },
  chem_ph: {
    id: "chem_ph",
    category: "chemistry",
    glyph: "pH",
    labelKey: "phase3_ui.symbolBar.ph",
    latex: "\\mathrm{pH}",
    command: "pH",
    unicode: "pH",
    aliases: ["ph", "acid", "base", "acidity"],
  },
  chem_delta_h: {
    id: "chem_delta_h",
    category: "chemistry",
    glyph: "ΔH",
    labelKey: "phase3_ui.symbolBar.deltaH",
    latex: "\\Delta H",
    command: "\\Delta H",
    unicode: "ΔH",
    aliases: ["enthalpy", "deltah", "heat"],
  },
  chem_electron: {
    id: "chem_electron",
    category: "chemistry",
    glyph: "e⁻",
    labelKey: "phase3_ui.symbolBar.electron",
    latex: "\\mathrm{e}^{-}",
    command: "e^-",
    unicode: "e⁻",
    aliases: ["electron", "redox", "charge"],
  },
  u_dx: {
    id: "u_dx",
    category: "calculus",
    glyph: "dx",
    labelKey: "phase4_ui.symbolBar.dx",
    latex: "\\,\\mathrm{d}x",
    command: "\\mathrm{d}x",
    unicode: "dx",
    aliases: ["dx", "differential", "weifen"],
  },
  u_inv: {
    id: "u_inv",
    category: "linalg_prob",
    glyph: "⁻¹",
    labelKey: "phase4_ui.symbolBar.inverse",
    latex: "{$1}^{-1}",
    command: "^{-1}",
    unicode: "⁻¹",
    aliases: ["inverse", "ni", "juzhenni"],
  },
  u_rank: {
    id: "u_rank",
    category: "linalg_prob",
    glyph: "rank",
    labelKey: "phase4_ui.symbolBar.rank",
    latex: "\\operatorname{rank}($1)",
    command: "\\operatorname{rank}",
    unicode: "rank",
    aliases: ["rank", "zhi"],
  },
  u_oplus: {
    id: "u_oplus",
    category: "linalg_prob",
    glyph: "⊕",
    labelKey: "phase4_ui.symbolBar.directSum",
    latex: "\\oplus",
    command: "\\oplus",
    unicode: "⊕",
    aliases: ["directsum", "oplus", "zhihe"],
  },
  u_prob_ex: {
    id: "u_prob_ex",
    category: "linalg_prob",
    glyph: "E(X)",
    labelKey: "phase4_ui.symbolBar.expectation",
    latex: "E($1)",
    command: "E(X)",
    aliases: ["expectation", "mean", "qiwang"],
  },
  u_prob_dx: {
    id: "u_prob_dx",
    category: "linalg_prob",
    glyph: "D(X)",
    labelKey: "phase4_ui.symbolBar.varianceD",
    latex: "D($1)",
    command: "D(X)",
    aliases: ["variance", "fangcha"],
  },
  u_prob_norm: {
    id: "u_prob_norm",
    category: "linalg_prob",
    glyph: "~N(μ,σ²)",
    labelKey: "phase4_ui.symbolBar.normalDist",
    latex: "\\sim \\mathcal{N}($1, $2)",
    command: "\\sim \\mathcal{N}",
    unicode: "~N(μ,σ²)",
    aliases: ["normal", "gaussian", "zhengtai"],
  },
  u_prob_chi2: {
    id: "u_prob_chi2",
    category: "linalg_prob",
    glyph: "χ²",
    labelKey: "phase4_ui.symbolBar.chiSquare",
    latex: "\\chi^{2}",
    command: "\\chi^2",
    unicode: "χ²",
    aliases: ["chisquare", "chi2", "kafang"],
  },
  u_prob_phi: {
    id: "u_prob_phi",
    category: "linalg_prob",
    glyph: "Φ(x)",
    labelKey: "phase4_ui.symbolBar.stdNormalCdf",
    latex: "\\Phi($1)",
    command: "\\Phi",
    aliases: ["phi", "cdf", "normal"],
  },
};

const EXTRA_SYMBOL_DEFAULT_LABELS: Record<string, string> = {
  "phase2_ui.symbolBar.abs": "Absolute value |x|",
  "phase2_ui.symbolBar.logBase": "Logarithm logₐb",
  "phase2_ui.symbolBar.ln": "Natural logarithm ln",
  "phase2_ui.symbolBar.derivPrime": "Derivative f'(x)",
  "phase2_ui.symbolBar.sciTen": "Scientific notation ×10ⁿ",
  "phase2_ui.symbolBar.degCelsius": "Degrees Celsius °C",
  "phase2_ui.symbolBar.freqNu": "Frequency ν",
  "phase3_ui.symbolBar.ksp": "Solubility product Ksp",
  "phase3_ui.symbolBar.ph": "Acidity / alkalinity pH",
  "phase3_ui.symbolBar.deltaH": "Enthalpy change ΔH",
  "phase3_ui.symbolBar.electron": "Electron e⁻",
  "phase4_ui.symbolBar.dx": "Differential dx",
  "phase4_ui.symbolBar.inverse": "Matrix inverse A⁻¹",
  "phase4_ui.symbolBar.rank": "Matrix rank",
  "phase4_ui.symbolBar.directSum": "Direct sum ⊕",
  "phase4_ui.symbolBar.expectation": "Expectation E(X)",
  "phase4_ui.symbolBar.varianceD": "Variance D(X)",
  "phase4_ui.symbolBar.normalDist": "Normal distribution ~N(μ,σ²)",
  "phase4_ui.symbolBar.chiSquare": "Chi-square χ²",
  "phase4_ui.symbolBar.stdNormalCdf": "Standard normal CDF Φ(x)",
};

const DEFAULT_PRESET_IDS: readonly string[] = [
  "frac",
  "sup",
  "sub",
  "sqrt",
  "pm",
  "le",
  "ge",
  "neq",
  "int",
  "sum",
];

export function StemQuickSymbolBar({
  subjectId = "",
  onInsertSymbol,
  onOpenPalette,
  defaultExpanded,
}: StemQuickSymbolBarProps) {
  const { t } = useTranslation();
  const isStemSubject = Boolean(subjectId && subjectId in SUBJECT_PRESET_IDS);
  const [expanded, setExpanded] = useState<boolean>(
    defaultExpanded ?? isStemSubject,
  );

  const items = useMemo(() => {
    const ids = SUBJECT_PRESET_IDS[subjectId] ?? DEFAULT_PRESET_IDS;
    return ids
      .map((id) => EXTRA_SYMBOL_ITEMS[id] ?? MATH_ITEMS_BY_ID.get(id))
      .filter((item): item is MathSymbolItem => Boolean(item));
  }, [subjectId]);

  const handleKeyDown = (
    event: KeyboardEvent<HTMLButtonElement>,
    item: MathSymbolItem,
  ) => {
    if (isImeComposing(event)) return;
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      onInsertSymbol(item, { mode: "latex" });
    }
  };

  if (!expanded) {
    return (
      <div
        data-testid="stem-quick-symbol-bar-collapsed"
        className="flex items-center justify-between border-b border-[var(--border)] px-3 py-1"
      >
        <button
          type="button"
          onMouseDown={(event) => event.preventDefault()}
          onClick={() => setExpanded(true)}
          aria-expanded={false}
          data-testid="stem-symbol-bar-toggle"
          className="inline-flex min-h-[44px] items-center gap-1.5 rounded-[var(--dt-radius-sm)] px-2 text-[12.5px] font-medium text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
        >
          <span className="font-serif text-[14px] text-[var(--primary)]">{"Σ"}</span>
          <span>{t("pedagogy.stem.symbolBar.showBtn")}</span>
          <ChevronDown size={14} aria-hidden="true" />
        </button>
      </div>
    );
  }

  return (
    <div
      data-testid="stem-quick-symbol-bar"
      role="toolbar"
      aria-label={t("pedagogy.stem.symbolBar.ariaLabel")}
      className="flex items-center gap-1.5 border-b border-[var(--border)] px-2.5 py-1"
    >
      <div className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
        {items.map((item) => {
          const fallback = EXTRA_SYMBOL_DEFAULT_LABELS[item.labelKey];
          const label = fallback
            ? t(item.labelKey, { defaultValue: fallback })
            : t(item.labelKey);
          return (
            <Tooltip key={item.id} label={label} side="top" className="shrink-0">
              <button
                type="button"
                data-testid={`stem-quick-symbol-${item.id}`}
                aria-label={label}
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => onInsertSymbol(item, { mode: "latex" })}
                onKeyDown={(event) => handleKeyDown(event, item)}
                className="inline-flex min-h-[44px] min-w-[44px] shrink-0 items-center justify-center rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--card)] px-2 font-serif text-[14px] text-[var(--foreground)] transition-[border-color,background-color,color] duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:bg-[var(--accent)] hover:text-[var(--accent-foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
              >
                {item.glyph}
              </button>
            </Tooltip>
          );
        })}
      </div>

      {onOpenPalette ? (
        <button
          type="button"
          data-testid="stem-symbol-bar-more"
          onMouseDown={(event) => event.preventDefault()}
          onClick={onOpenPalette}
          className="inline-flex min-h-[44px] shrink-0 items-center gap-1 rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--secondary)] px-2.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
        >
          <span>{t("pedagogy.stem.symbolBar.moreBtn")}</span>
        </button>
      ) : null}

      <button
        type="button"
        data-testid="stem-symbol-bar-toggle"
        aria-expanded={true}
        aria-label={t("pedagogy.stem.symbolBar.hideBtn")}
        onMouseDown={(event) => event.preventDefault()}
        onClick={() => setExpanded(false)}
        className="inline-flex min-h-[44px] min-w-[44px] shrink-0 items-center justify-center rounded-[var(--dt-radius-sm)] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
      >
        <ChevronUp size={15} aria-hidden="true" />
      </button>
    </div>
  );
}
