import React from "react";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { cleanup, render } from "@testing-library/react";
import { initI18n } from "@/i18n/init";
import {
  createKatexOptions,
  katex,
  normalizeExtendedLatex,
  parseSvgMathSegments,
} from "@/lib/katex-config";
import { InlineMathText } from "@/shared/ui/InlineMathText";

function visibleTextWithoutMathML(root: Element): string {
  const clone = root.cloneNode(true) as Element;
  clone.querySelectorAll(".katex-mathml").forEach((el) => el.remove());
  return clone.textContent ?? "";
}

describe("Wave B-Seal Track S-C Gates (Vitest)", () => {
  beforeAll(() => {
    initI18n("zh");
  });

  afterEach(() => {
    cleanup();
  });

  it("Gate 1: normalizeExtendedLatex handles Unicode cdot in \\text, \\text{\\Omega}, and unbraced _\\max/_\\min without rescue cards", () => {
    const texCases = [
      "\\text{mol/(L·s)}",
      "\\text{kg·m/s}",
      "\\text{J/(kg·°C)}",
      "\\text{ \\Omega}",
      "\\text{\\Omega}",
      "\\text{k\\Omega}",
      "S_\\max",
      "d_\\min",
    ];

    for (const rawTex of texCases) {
      const normalized = normalizeExtendedLatex(rawTex);
      expect(() =>
        katex.renderToString(normalized, createKatexOptions({ throwOnError: true })),
      ).not.toThrow();
    }

    const { container } = render(
      <InlineMathText
        text={"$v = 0.5\\text{mol/(L·s)}$，$R = 10\\text{ \\Omega}$，$S_\\max > d_\\min$"}
      />,
    );
    expect(container.querySelectorAll(".katex").length).toBe(3);
    expect(container.querySelectorAll(".katex-error")).toHaveLength(0);
    expect(container.querySelectorAll('[data-testid="math-error-rescue-card"]')).toHaveLength(0);
    expect(container.querySelectorAll('[data-testid="math-graceful-fallback"]')).toHaveLength(0);
    const visible = visibleTextWithoutMathML(container);
    expect(visible).not.toContain("LaTeX 源码");
    expect(visible).not.toContain("LaTeX source");
  });

  it("Gate 3: InlineMathText renders **bold** (including across inline math) while keeping `**code**` literal", () => {
    const basic = render(
      <InlineMathText text="**加粗** 与 $x^2$ 以及 `**code**`" />,
    );
    const strongs = Array.from(basic.container.querySelectorAll("strong"));
    expect(strongs.map((el) => el.textContent)).toEqual(["加粗"]);
    expect(basic.container.querySelectorAll(".katex").length).toBe(1);
    expect(basic.container.querySelectorAll(".katex-error")).toHaveLength(0);
    const visibleBasic = visibleTextWithoutMathML(basic.container);
    expect(visibleBasic).toContain("**code**");
    const visibleOutsideCode = visibleBasic.replace(/`[^`\n]+`/g, "");
    expect(visibleOutsideCode).not.toMatch(/\*\*[^*\n]+\*\*/);
    basic.unmount();

    const spanningMath = render(
      <InlineMathText
        text={"**无机含氧酸 $(\\text{HO})_m\\text{RO}_n$ 酸性规律**"}
      />,
    );
    const spanStrong = spanningMath.container.querySelector("strong");
    expect(spanStrong).not.toBeNull();
    expect(spanStrong!.querySelectorAll(".katex").length).toBe(1);
    expect(spanStrong!.textContent).toContain("无机含氧酸");
    expect(spanStrong!.textContent).toContain("酸性规律");
    expect(spanningMath.container.querySelectorAll(".katex-error")).toHaveLength(0);
    expect(visibleTextWithoutMathML(spanningMath.container)).not.toMatch(/\*\*[^*\n]+\*\*/);
    spanningMath.unmount();

    const multi = render(<InlineMathText text="**第一点** 和 **第二点**" />);
    expect(
      Array.from(multi.container.querySelectorAll("strong")).map((el) => el.textContent),
    ).toEqual(["第一点", "第二点"]);
    expect(visibleTextWithoutMathML(multi.container)).not.toMatch(/\*\*[^*\n]+\*\*/);
    multi.unmount();

    const edge = render(<InlineMathText text="未闭合 **孤立星号 与 $a * b$" />);
    expect(edge.container.querySelectorAll("strong")).toHaveLength(0);
    expect(edge.container.querySelectorAll(".katex-error")).toHaveLength(0);
    edge.unmount();
  });

  it("Gate 4: parseSvgMathSegments splits multi-letter chemistry subscripts without splitting non-chemical tokens", () => {
    const reaction = parseSvgMathSegments("2FeCl3 + Cu -> 2FeCl2 + CuCl2");
    expect(reaction.filter((s) => s.kind === "sub").map((s) => s.text)).toEqual([
      "3",
      "2",
      "2",
    ]);
    expect(reaction.map((s) => s.text).join("")).toBe("2FeCl3 + Cu -> 2FeCl2 + CuCl2");

    const h2o = parseSvgMathSegments("H2O");
    expect(h2o).toEqual([
      { text: "H", kind: "normal" },
      { text: "2", kind: "sub" },
      { text: "O", kind: "normal" },
    ]);

    const co2 = parseSvgMathSegments("CO2");
    expect(co2.filter((s) => s.kind === "sub").map((s) => s.text)).toEqual(["2"]);
    expect(co2.map((s) => s.text).join("")).toBe("CO2");

    const sulfate = parseSvgMathSegments("SO4^2-");
    expect(sulfate.filter((s) => s.kind === "sub").map((s) => s.text)).toEqual(["4"]);
    expect(sulfate.filter((s) => s.kind === "sup").map((s) => s.text)).toEqual(["2-"]);

    const na2o2 = parseSvgMathSegments("Na2O2");
    expect(na2o2.filter((s) => s.kind === "sub").map((s) => s.text)).toEqual(["2", "2"]);
    expect(na2o2.map((s) => s.text).join("")).toBe("Na2O2");

    const h2so4 = parseSvgMathSegments("H2SO4");
    expect(h2so4.filter((s) => s.kind === "sub").map((s) => s.text)).toEqual(["2", "4"]);

    const feoh3 = parseSvgMathSegments("Fe(OH)3");
    expect(feoh3.filter((s) => s.kind === "sub").map((s) => s.text)).toEqual(["3"]);

    for (const nonChem of ["UTF8", "Base64", "ES2020", "OAuth2"]) {
      const segs = parseSvgMathSegments(nonChem);
      expect(segs.every((s) => s.kind === "normal")).toBe(true);
      expect(segs.map((s) => s.text).join("")).toBe(nonChem);
    }

    expect(parseSvgMathSegments("Q1")).toEqual([
      { text: "Q", kind: "normal" },
      { text: "1", kind: "sub" },
    ]);
    expect(parseSvgMathSegments("x_0")).toEqual([
      { text: "x", kind: "normal" },
      { text: "0", kind: "sub" },
    ]);
    expect(parseSvgMathSegments("x^2")).toEqual([
      { text: "x", kind: "normal" },
      { text: "2", kind: "sup" },
    ]);
  });
});
