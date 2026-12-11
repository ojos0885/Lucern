import fs from "node:fs";
import path from "node:path";
import React from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { StemQuickSymbolBar } from "@/features/pedagogy/components/StemQuickSymbolBar";
import {
  STEM_ATLAS_SUBJECTS,
  STEM_ATLAS_TOTAL_KCS,
  STEM_ATLAS_TOTAL_MODULES,
  findStemAtlasSubject,
} from "@/features/pedagogy/data/stem-atlas-catalog";

const FORBIDDEN_UI_TERMS_RE = /\b(?:univ_stem|check_[a-z_]+|KST|BKT|FSRS|L0|L1|L2)\b/;
const SNAKE_CASE_RE = /\b[a-z]+_[a-z0-9_]+\b/;

const LOCALES_DIR = path.resolve(process.cwd(), "locales");

afterEach(() => {
  cleanup();
});

describe("M3 HS Math, Physics, Chemistry & Biology + Phase 4 Univ catalog metadata", () => {
  it("reports v2 counts for h_math, h_phys, h_chem (13U/424S), h_bio (12U/379S), u_calc (12U/469S), u_linalg (10U/356S), u_prob (11U/375S), and exact totals 121/3992 with clean copy", () => {
    const hMath = findStemAtlasSubject("h_math");
    const hPhys = findStemAtlasSubject("h_phys");
    const hChem = findStemAtlasSubject("h_chem");
    const hBio = findStemAtlasSubject("h_bio");
    const uCalc = findStemAtlasSubject("u_calc");
    const uLinalg = findStemAtlasSubject("u_linalg");
    const uProb = findStemAtlasSubject("u_prob");

    expect(hMath).toBeDefined();
    expect(hMath?.moduleCount).toBe(14);
    expect(hMath?.kcCount).toBe(454);

    expect(hPhys).toBeDefined();
    expect(hPhys?.moduleCount).toBe(13);
    expect(hPhys?.kcCount).toBe(435);

    expect(hChem).toBeDefined();
    expect(hChem?.moduleCount).toBe(13);
    expect(hChem?.kcCount).toBe(424);

    expect(hBio).toBeDefined();
    expect(hBio?.moduleCount).toBe(12);
    expect(hBio?.kcCount).toBe(379);

    expect(uCalc).toBeDefined();
    expect(uCalc?.moduleCount).toBe(12);
    expect(uCalc?.kcCount).toBe(469);

    expect(uLinalg).toBeDefined();
    expect(uLinalg?.moduleCount).toBe(10);
    expect(uLinalg?.kcCount).toBe(356);

    expect(uProb).toBeDefined();
    expect(uProb?.moduleCount).toBe(11);
    expect(uProb?.kcCount).toBe(375);

    expect(STEM_ATLAS_TOTAL_MODULES).toBe(121);
    expect(STEM_ATLAS_TOTAL_KCS).toBe(3992);

    for (const subj of STEM_ATLAS_SUBJECTS) {
      for (const copy of [subj.nameZh, subj.nameEn, subj.previewZh, subj.previewEn]) {
        expect(copy).not.toMatch(FORBIDDEN_UI_TERMS_RE);
        expect(copy).not.toMatch(SNAKE_CASE_RE);
      }
    }
  });
});

describe("M3 StemQuickSymbolBar HS Math & Physics adaptation", () => {
  it("renders expanded HS Math symbols and emits valid LaTeX payloads on click", () => {
    const onInsertSymbol = vi.fn();
    render(
      <StemQuickSymbolBar
        subjectId="h_math"
        onInsertSymbol={onInsertSymbol}
      />,
    );

    expect(screen.getByTestId("stem-quick-symbol-bar")).toBeInTheDocument();

    const expectedMathPayloads: Record<string, string> = {
      hs_abs: "\\lvert $1 \\rvert",
      hs_log: "\\log_{$1}{$2}",
      hs_ln: "\\ln $1",
      hs_prime: "f'($1)",
      deriv: "\\frac{\\mathrm{d}$1}{\\mathrm{d}$2}",
      defint: "\\int_{$1}^{$2} $3 \\,\\mathrm{d}x",
      vec: "\\vec{$1}",
      binom: "\\binom{$1}{$2}",
      in: "\\in",
      emptyset: "\\emptyset",
    };

    for (const [id, expectedLatex] of Object.entries(expectedMathPayloads)) {
      const btn = screen.getByTestId(`stem-quick-symbol-${id}`);
      expect(btn.className).toContain("min-h-[44px]");
      expect(btn.className).toContain("min-w-[44px]");
      expect(btn.getAttribute("aria-label")).not.toContain("phase2_ui.symbolBar.");
      fireEvent.click(btn);
      expect(onInsertSymbol).toHaveBeenLastCalledWith(
        expect.objectContaining({ id, latex: expectedLatex }),
        { mode: "latex" },
      );
    }
  });

  it("renders expanded HS Physics symbols and emits valid LaTeX payloads on click", () => {
    const onInsertSymbol = vi.fn();
    render(
      <StemQuickSymbolBar
        subjectId="h_phys"
        onInsertSymbol={onInsertSymbol}
      />,
    );

    const expectedPhysPayloads: Record<string, string> = {
      frac: "\\frac{$1}{$2}",
      sup: "{$1}^{$2}",
      sqrt: "\\sqrt{$1}",
      phys_sci_ten: "\\times 10^{$1}",
      phys_deg_c: "^{\\circ}\\mathrm{C}",
      phys_nu: "\\nu",
      force_vec: "\\vec{F}",
      Delta: "\\Delta",
      accel_unit: "\\,\\mathrm{m/s^{2}}",
      Omega: "\\Omega",
    };

    for (const [id, expectedLatex] of Object.entries(expectedPhysPayloads)) {
      const btn = screen.getByTestId(`stem-quick-symbol-${id}`);
      expect(btn.getAttribute("aria-label")).not.toContain("phase2_ui.symbolBar.");
      fireEvent.click(btn);
      expect(onInsertSymbol).toHaveBeenLastCalledWith(
        expect.objectContaining({ id, latex: expectedLatex }),
        { mode: "latex" },
      );
    }
  });

  it("renders expanded HS Chemistry and Biology symbols and emits valid LaTeX payloads on click", () => {
    const onInsertSymbol = vi.fn();
    const chemRender = render(
      <StemQuickSymbolBar
        subjectId="h_chem"
        onInsertSymbol={onInsertSymbol}
      />,
    );

    const expectedChemPayloads: Record<string, string> = {
      chem_eq: "\\rightleftharpoons",
      chem_yield: "\\rightarrow",
      chem_ksp: "K_{\\mathrm{sp}}",
      chem_ph: "\\mathrm{pH}",
      chem_delta_h: "\\Delta H",
      chem_electron: "\\mathrm{e}^{-}",
    };

    for (const [id, expectedLatex] of Object.entries(expectedChemPayloads)) {
      const btn = screen.getByTestId(`stem-quick-symbol-${id}`);
      expect(btn.getAttribute("aria-label")).not.toContain("phase3_ui.symbolBar.");
      fireEvent.click(btn);
      expect(onInsertSymbol).toHaveBeenLastCalledWith(
        expect.objectContaining({ id, latex: expectedLatex }),
        { mode: "latex" },
      );
    }
    chemRender.unmount();

    render(
      <StemQuickSymbolBar
        subjectId="h_bio"
        onInsertSymbol={onInsertSymbol}
      />,
    );

    const expectedBioPayloads: Record<string, string> = {
      bio_cross: "\\times",
      bio_f1: "F_{1}",
      bio_f2: "F_{2}",
      bio_dir_5to3: "5'\\to 3'",
      bio_dir_3to5: "3'\\to 5'",
      bio_hw: "p^{2}+2pq+q^{2}=1",
    };

    for (const [id, expectedLatex] of Object.entries(expectedBioPayloads)) {
      const btn = screen.getByTestId(`stem-quick-symbol-${id}`);
      fireEvent.click(btn);
      expect(onInsertSymbol).toHaveBeenLastCalledWith(
        expect.objectContaining({ id, latex: expectedLatex }),
        { mode: "latex" },
      );
    }
  });

  it("ships matching bilingual i18n fragment keys with zero forbidden UI terms", () => {
    const fragEnPath = path.join(LOCALES_DIR, "fragments", "phase2_ui.en.json");
    const fragZhPath = path.join(LOCALES_DIR, "fragments", "phase2_ui.zh.json");
    const appEnPath = path.join(LOCALES_DIR, "en", "app.json");
    const appZhPath = path.join(LOCALES_DIR, "zh", "app.json");

    let enMap: Record<string, string>;
    let zhMap: Record<string, string>;

    if (fs.existsSync(fragEnPath) && fs.existsSync(fragZhPath)) {
      const enFrag = JSON.parse(fs.readFileSync(fragEnPath, "utf8")) as {
        add: Record<string, string>;
      };
      const zhFrag = JSON.parse(fs.readFileSync(fragZhPath, "utf8")) as {
        add: Record<string, string>;
      };
      expect(Object.keys(enFrag.add).sort()).toEqual(Object.keys(zhFrag.add).sort());
      enMap = enFrag.add;
      zhMap = zhFrag.add;
    } else {
      enMap = JSON.parse(fs.readFileSync(appEnPath, "utf8")) as Record<string, string>;
      zhMap = JSON.parse(fs.readFileSync(appZhPath, "utf8")) as Record<string, string>;
    }

    const symbolKeys = [
      "phase2_ui.symbolBar.abs",
      "phase2_ui.symbolBar.degCelsius",
      "phase2_ui.symbolBar.derivPrime",
      "phase2_ui.symbolBar.freqNu",
      "phase2_ui.symbolBar.ln",
      "phase2_ui.symbolBar.logBase",
      "phase2_ui.symbolBar.sciTen",
    ];

    for (const key of symbolKeys) {
      expect(typeof enMap[key]).toBe("string");
      expect(typeof zhMap[key]).toBe("string");
      expect(enMap[key].trim().length).toBeGreaterThan(0);
      expect(zhMap[key].trim().length).toBeGreaterThan(0);
      expect(enMap[key]).not.toMatch(FORBIDDEN_UI_TERMS_RE);
      expect(zhMap[key]).not.toMatch(FORBIDDEN_UI_TERMS_RE);
    }
  });
});

describe("Phase 4 StemQuickSymbolBar university adaptation", () => {
  it("renders expanded u_calc, u_linalg, and u_prob symbols with 44px touch targets and valid LaTeX payloads", () => {
    const onInsertSymbol = vi.fn();
    const calcRender = render(
      <StemQuickSymbolBar
        subjectId="u_calc"
        onInsertSymbol={onInsertSymbol}
      />,
    );
    const calcPayloads: Record<string, string> = {
      lim: "\\lim_{$1 \\to $2} $3",
      defint: "\\int_{$1}^{$2} $3 \\,\\mathrm{d}x",
      partial: "\\partial",
      nabla: "\\nabla",
      u_dx: "\\,\\mathrm{d}x",
      to: "\\to",
    };
    for (const [id, expectedLatex] of Object.entries(calcPayloads)) {
      const btn = screen.getByTestId(`stem-quick-symbol-${id}`);
      expect(btn.className).toContain("min-h-[44px]");
      expect(btn.className).toContain("min-w-[44px]");
      expect(btn.getAttribute("aria-label")).not.toContain("phase4_ui.symbolBar.");
      fireEvent.click(btn);
      expect(onInsertSymbol).toHaveBeenLastCalledWith(
        expect.objectContaining({ id, latex: expectedLatex }),
        { mode: "latex" },
      );
    }
    calcRender.unmount();

    const linalgRender = render(
      <StemQuickSymbolBar
        subjectId="u_linalg"
        onInsertSymbol={onInsertSymbol}
      />,
    );
    const linalgPayloads: Record<string, string> = {
      det: "\\det($1)",
      transpose: "{$1}^{\\top}",
      u_inv: "{$1}^{-1}",
      lambda: "\\lambda",
      u_rank: "\\operatorname{rank}($1)",
      u_oplus: "\\oplus",
    };
    for (const [id, expectedLatex] of Object.entries(linalgPayloads)) {
      const btn = screen.getByTestId(`stem-quick-symbol-${id}`);
      expect(btn.className).toContain("min-h-[44px]");
      expect(btn.className).toContain("min-w-[44px]");
      expect(btn.getAttribute("aria-label")).not.toContain("phase4_ui.symbolBar.");
      fireEvent.click(btn);
      expect(onInsertSymbol).toHaveBeenLastCalledWith(
        expect.objectContaining({ id, latex: expectedLatex }),
        { mode: "latex" },
      );
    }
    linalgRender.unmount();

    render(
      <StemQuickSymbolBar
        subjectId="u_prob"
        onInsertSymbol={onInsertSymbol}
      />,
    );
    const probPayloads: Record<string, string> = {
      condprob: "P($1 \\mid $2)",
      u_prob_ex: "E($1)",
      u_prob_dx: "D($1)",
      u_prob_norm: "\\sim \\mathcal{N}($1, $2)",
      u_prob_chi2: "\\chi^{2}",
      u_prob_phi: "\\Phi($1)",
    };
    for (const [id, expectedLatex] of Object.entries(probPayloads)) {
      const btn = screen.getByTestId(`stem-quick-symbol-${id}`);
      expect(btn.className).toContain("min-h-[44px]");
      expect(btn.className).toContain("min-w-[44px]");
      expect(btn.getAttribute("aria-label")).not.toContain("phase4_ui.symbolBar.");
      fireEvent.click(btn);
      expect(onInsertSymbol).toHaveBeenLastCalledWith(
        expect.objectContaining({ id, latex: expectedLatex }),
        { mode: "latex" },
      );
    }
  });

  it("respects defaultExpanded={false} on university subjects and expands on toggle click", () => {
    render(
      <StemQuickSymbolBar
        subjectId="u_calc"
        defaultExpanded={false}
        onInsertSymbol={vi.fn()}
      />,
    );
    expect(screen.getByTestId("stem-quick-symbol-bar-collapsed")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("stem-symbol-bar-toggle"));
    expect(screen.getByTestId("stem-quick-symbol-bar")).toBeInTheDocument();
    expect(screen.getByTestId("stem-quick-symbol-u_dx")).toBeInTheDocument();
  });
});
