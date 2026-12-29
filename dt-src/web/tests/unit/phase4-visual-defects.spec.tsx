import React from "react";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import appEn from "@/locales/en/app.json";
import appZh from "@/locales/zh/app.json";
import { stripMathDelimitersToPlainText } from "@/lib/math-plain-text";
import type { ResourceSelection } from "@/features/chat/ChatStateAdapter";
import type { ComposerResourceCatalog } from "@/hooks/useComposerResources";

const captured = vi.hoisted(() => ({
  inputPlaceholder: "" as string | undefined,
  catalogSkills: [{ id: "skill-1", name: "Tutor" }] as ComposerResourceCatalog["skills"],
  selection: { skills: [], mcp: [] } as ResourceSelection,
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      typeof opts?.defaultValue === "string" ? opts.defaultValue : key,
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/features/chat/ChatStateAdapter", () => ({
  useChatStateAdapter: () => ({
    state: {
      messages: [],
      knowledgeBases: [],
      llmSelection: null,
      personaSelection: "",
      resourceSelection: captured.selection,
      workspaceId: "ws-1",
      isStreaming: false,
    },
    sendMessage: vi.fn(),
    submitUserReply: vi.fn(),
    cancelStreamingTurn: () => undefined,
    setKBs: () => undefined,
    setLLMSelection: () => undefined,
    setPersonaSelection: () => undefined,
    setResourceSelection: () => undefined,
  }),
}));

vi.mock("@/hooks/useWorkspaceChatActions", () => ({
  useWorkspaceChatActions: () => ({
    capabilities: [],
    activeCapabilityValue: "",
    selectCapability: () => undefined,
  }),
}));

vi.mock("@/hooks/useContextBudget", () => ({
  useContextBudget: () => null,
}));

vi.mock("@/hooks/useChatWorkspaces", () => ({
  useChatWorkspaces: () => ({ workspaces: [], error: "" }),
}));

vi.mock("@/hooks/useComposerResources", () => ({
  useComposerResources: () => ({
    skills: captured.catalogSkills,
    mcp: [],
  }),
}));

vi.mock("@/components/chat/home/StandaloneComposer", () => ({
  default: (props: { inputPlaceholder?: string }) => {
    captured.inputPlaceholder = props.inputPlaceholder;
    return <textarea aria-label="composer" placeholder={props.inputPlaceholder} readOnly />;
  },
}));

const { MasteryComposer } = await import(
  "@/components/space/learning/MasteryComposer"
);

describe("Phase 4 Stage 4.2 visual defect regressions", () => {
  beforeEach(() => {
    captured.inputPlaceholder = undefined;
  });

  afterEach(() => {
    cleanup();
  });

  it("uses 10-subject STEM title in both en and zh locales with zero 9-subject leftovers", () => {
    expect(appZh["pedagogy.stem.catalogTitle"]).toBe("十科 STEM 精通学习");
    expect(appEn["pedagogy.stem.catalogTitle"]).toBe("10-Subject STEM Mastery");
    expect(appZh["pedagogy.stem.catalogTitle"]).not.toContain("九科");
    expect(appEn["pedagogy.stem.catalogTitle"]).not.toContain("9-Subject");
  });

  it.each([
    ["\\dfrac13", "1/3"],
    ["\\dfrac00", "0/0"],
    ["\\frac12", "1/2"],
    ["\\tfrac{1}2", "1/2"],
    ["\\dfrac1{x+1}", "1/(x+1)"],
    ["\\frac a b", "a/b"],
    ["x\\ne0", "x ≠ 0"],
    ["x\\sin x", "x sin x"],
    ["2\\cos{t}", "2 cos t"],
    ["\\chi^2", "χ²"],
    ["\\fraction", "fraction"],
  ])("keeps token boundaries in labels for %s", (tex, expected) => {
    expect(stripMathDelimitersToPlainText(tex)).toBe(expected);
  });

  it("converts LaTeX delimiters and operators like \\mid to clean plain text without $ or Amid", () => {
    expect(
      stripMathDelimitersToPlainText("条件概率与全概率公式 $P(A\\mid B)$"),
    ).toBe("条件概率与全概率公式 P(A | B)");

    expect(
      stripMathDelimitersToPlainText("条件概率与全概率公式 $P(A \\mid B)$"),
    ).toBe("条件概率与全概率公式 P(A | B)");

    expect(
      stripMathDelimitersToPlainText("$2\\times 3 \\le 10$ 与 $a\\cdot b \\neq 0$"),
    ).toBe("2 × 3 ≤ 10 与 a·b ≠ 0");

    expect(
      stripMathDelimitersToPlainText("自由落体位移 $h = \\frac{1}{2}gt^2$"),
    ).toBe("自由落体位移 h = 1/2gt²");

    expect(
      stripMathDelimitersToPlainText(
        "标况 $0^\\circ\\text{C}$ 与 $c\\le 10^{-5}\\text{ mol/L}$",
      ),
    ).toBe("标况 0°C 与 c ≤ 10⁻⁵ mol/L");

    expect(
      stripMathDelimitersToPlainText("联立法 $\\begin{bmatrix}A\\\\B\\end{bmatrix}x=0$"),
    ).toBe("联立法 [A; B]x=0");

    expect(
      stripMathDelimitersToPlainText("$A\\to B \\implies C\\iff D$"),
    ).toBe("A → B ⇒ C ⇔ D");
  });

  it("renders clean P(A | B) placeholder inside MasteryComposer without $ or Amid", () => {
    render(
      <MasteryComposer
        placeholder={"问导师关于「条件概率与全概率公式 $P(A\\mid B)$」的问题…"}
      />,
    );

    const textarea = screen.getByRole("textbox", { name: "composer" });
    const ph = textarea.getAttribute("placeholder") ?? "";
    expect(ph).toBe("问导师关于「条件概率与全概率公式 P(A | B)」的问题…");
    expect(ph).not.toContain("Amid");
    expect(ph).not.toContain("$");
    expect(captured.inputPlaceholder).toBe(ph);
  });
});
