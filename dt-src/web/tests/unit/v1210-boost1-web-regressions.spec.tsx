import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

import {
  injectKaTeX,
  prepareIframeHtml,
  sanitizeIframeHtml,
} from "@/lib/iframe-html";
import { convertLatexDelimiters, hasMarkdownMath, processMarkdownContent } from "@/lib/latex";
import {
  hasInlineMathCandidate,
  normalizeMathMarkup,
  wrapBareScriptMath,
} from "@/lib/latex-normalize";
import {
  escapeUnknownHtmlTagsForDisplay,
  normalizeMarkdownForDisplay,
} from "@/lib/markdown-display";
import {
  findQuoteRange,
  segmentTextByQuotes,
} from "@/lib/reading-quote-locator";

describe("v1.2.10 Boost 1 Web Regressions", () => {
  describe("latex-normalize & latex", () => {
    it("escapes unclosed $$ fences without swallowing trailing prose or double-flipping parity (#3336)", () => {
      const truncated = [
        "所以",
        "",
        "$$\\{\\tau<\\infty\\}=\\Big\\{\\max_{t\\ge 0}\\big(S(t)-ct\\big)>u\\Big\\### 2（续）",
        "",
        "$$L=\\max_{t\\ge 0}\\big(S(t)-ct\\big)\\ \\ge 0 .$$",
        "",
        "破产概率就是 $L$ 的生存函数。",
      ].join("\n");
      const out = normalizeMathMarkup(truncated);
      expect(out).toContain("\\$\\$\\{\\tau<\\infty\\}");
      expect(out).toContain("$$L=\\max");
      expect(out).toContain("破产概率就是 $L$ 的生存函数。");
      expect(normalizeMathMarkup(out)).toBe(out);

      // Mid-line unclosed $$ must keep ASCII exponent wrapping suppressed
      expect(normalizeMathMarkup("推导 $$x^2 + y")).toBe("推导 $$x^2 + y");
      // Abandoned $$ fence line with bare subscript stays literal while trailing prose recovers
      const abandonedSub = normalizeMathMarkup("$$\\frac{1}{2} + a_1\n\n后续 a_2");
      expect(abandonedSub).toBe("\\$\\$\\frac{1}{2} + a_1\n\n后续 $a_2$");
      expect(normalizeMathMarkup(abandonedSub)).toBe(abandonedSub);
      // Closed display blocks remain intact
      expect(normalizeMathMarkup("$$\n\\frac{1}{2}\n$$")).toBe("$$\n\\frac{1}{2}\n$$");
    });

    it("prevents bare LaTeX triggers inside groups or scripts from splitting formulas (#3332)", () => {
      expect(normalizeMathMarkup("{\\alpha}")).toBe("{\\alpha}");
      expect(normalizeMathMarkup("x^{\\alpha}")).toBe("x^{\\alpha}");
      expect(normalizeMathMarkup("x^{(\\tau)}")).toBe("x^{(\\tau)}");
      expect(normalizeMathMarkup("x^\\tau")).toBe("x^\\tau");
      expect(normalizeMathMarkup("x^{2\\tau}")).toBe("x^{2\\tau}");
      expect(normalizeMathMarkup("x^{2 + a_1 + \\alpha}")).toBe("x^{2 + a_1 + \\alpha}");
      expect(
        normalizeMathMarkup("\\t p_x^{(\\tau)}=\\prod_j \\t p_x'^{(j)}"),
      ).toBe("\\t p_x^{(\\tau)}=$\\prod_j \\t p_x'^{(j)}$");
    });

    it("recognizes statistics bracket calls, abbreviations, and long number lists (#3521 #3391 #3372)", () => {
      const validMath = [
        "$MSE$",
        "$MSE(x)$",
        "$SST=SSE+SSR$",
        "$SST/(n-1)=0.148/4=0.037$",
        `$${"SST=SSE+SSR+".repeat(7)}SSR$`,
        "方差 $Var[X]=9$ 与 $Cov[X, Y]$ 及 $Prob[X>0]$。",
        "方差 $Var (N)$ 与 $Cov(X, Y)$。",
        String.raw`$120,\ 145,\ 160,\ 178,\ 195,\ 210,\ 228,\ 240,\ 265,\ 290,\ 310,\ 340$`,
      ];
      for (const sample of validMath) {
        expect(hasInlineMathCandidate(sample), sample).toBe(true);
        expect(hasMarkdownMath(sample), sample).toBe(true);
        expect(normalizeMathMarkup(sample), sample).toBe(sample);
      }

      expect(normalizeMathMarkup("$THIS IS PROSE$")).toBe("\\$THIS IS PROSE$");
      expect(
        normalizeMathMarkup("Standard: $5 USD + TAX OR $10 USD + TAX."),
      ).toBe("Standard: \\$5 USD + TAX OR $10 USD + TAX.");
      expect(
        hasInlineMathCandidate(
          "$50 и ещё очень длинный русский текст без латинских букв до следующего $100",
        ),
      ).toBe(false);
    });

    it("recovers bare subscripts in mastery options while keeping existing ^ and ' rules (#3339)", () => {
      const option =
        "ψ(u)=P(L>u)=1-F_L(u)，ψ(0)=1/(1+θ)，且 N 服从参数为 θ/(1+θ) 的几何分布";
      expect(hasMarkdownMath(option)).toBe(true);
      expect(normalizeMathMarkup(option)).toBe(
        "ψ(u)=P(L>u)=1-$F_L$(u)，ψ(0)=1/(1+θ)，且 N 服从参数为 θ/(1+θ) 的几何分布",
      );
      expect(normalizeMathMarkup("A. a_1 + x_i = 0")).toBe("A. $a_1$ + $x_i$ = 0");
      expect(wrapBareScriptMath("B_{0.707}")).toBe("$B_{0.707}$");

      // Existing Lucern ^ and ' rules still work
      expect(
        normalizeMathMarkup("已知 f(x) = x^3 - 3x^2 + 2，计算 f'(2)。"),
      ).toBe("已知 $f(x) = x^3 - 3x^2 + 2$，计算 $f'(2)$。");

      // Identifiers, calls, and paths stay literal
      for (const literal of [
        "call f_0() now",
        "call E_1() and X_1()",
        "type-D_1",
        "X_1/foo",
        "user_id report_2026 MAX_LEN",
      ]) {
        expect(normalizeMathMarkup(literal), literal).toBe(literal);
        expect(hasMarkdownMath(literal), literal).toBe(false);
      }
    });
  });

  describe("markdown-display", () => {
    it("preserves 3+ backtick fences, tilde fences, streaming fences, and multi-backtick inline code (#3433)", () => {
      for (const marker of ["````", "~~~"]) {
        const lines = [
          `${marker}md`,
          "```js",
          "| a |",
          "|---|",
          "| 1 |",
          "<input>",
          "",
          "",
          "x[1]",
        ];
        for (const example of [lines, [...lines, marker]]) {
          const source = example.join("\n");
          expect(normalizeMarkdownForDisplay(source)).toBe(source);
          expect(convertLatexDelimiters(source)).toBe(source);
        }
      }
      const multiTick = "Literal `` `<input>` and `<foo>` `` stays intact.";
      expect(normalizeMarkdownForDisplay(multiTick)).toBe(multiTick);
      expect(normalizeMathMarkup("Use `` \\alpha `x` `` here")).toBe("Use `` \\alpha `x` `` here");
      expect(processMarkdownContent("Use `` `$$x$$` `` here")).toBe("Use `` `$$x$$` `` here");
      const embeddedFlow = "````md\n```flow\nst=>start: Start\ne=>end: End\nst->e\n```\n[TOC]\n````";
      expect(processMarkdownContent(embeddedFlow)).toBe(embeddedFlow);
      expect(escapeUnknownHtmlTagsForDisplay("foo $$x <Tag>$a$")).toBe("foo $$x `<Tag>`$a$");
    });

    it("keeps strict inequalities inside single-line and multi-line math out of HTML escaping (#3337)", () => {
      const display = String.raw`$$h_{x+t}^{(j)}=\lim_{h\to 0}\frac{P(t<T\le t+h,\ J=j\mid T>t)}{h}$$`;
      expect(normalizeMarkdownForDisplay(display)).toBe(display);
      expect(escapeUnknownHtmlTagsForDisplay(display)).toBe(display);
      const processed = processMarkdownContent(normalizeMarkdownForDisplay(display));
      expect(processed).toContain(String.raw`P(t<T\le t+h,\ J=j\mid T>t)`);
      expect(processed.match(/\$/g)?.length).toBe(4);

      const multiline = "$$\nP(t<T\\le t+h,\nJ=j\\mid T>t)\n$$";
      expect(normalizeMarkdownForDisplay(multiline)).toBe(multiline);
      expect(normalizeMarkdownForDisplay("用 $t<T$ 表示。")).toBe("用 $t<T$ 表示。");
    });
  });

  describe("iframe-html", () => {
    it("masks script/style/comment/attribute literals before stripping external KaTeX or color-scheme tags (#3437)", () => {
      const scriptPayload =
        'const tpl = \'<script src="https://cdn.example/katex.min.js"><\\/script><link href="https://cdn.example/katex.min.css"><meta name="color-scheme" content="dark">\';';
      const src = [
        "<!doctype html><html><head>",
        '<script src="https://cdn.example/katex.min.js"></script>',
        '<link rel="stylesheet" href="https://cdn.example/katex.min.css">',
        '<meta name="color-scheme" content="dark">',
        "</head><body>",
        `<script>${scriptPayload}</script>`,
        '<p title=" target=_parent "> target=_top </p>',
        '<style>a::after{content:" target=_parent "}</style>',
        '<!-- <a target="_top"> --><main>ok</main>',
        "</body></html>",
      ].join("\n");

      const injected = injectKaTeX(src, "<style data-dt-katex></style>");
      expect(injected).toContain(scriptPayload);
      expect(injected).toContain("<style data-dt-katex></style>");
      expect(injected.slice(0, injected.indexOf("<body>"))).not.toMatch(
        /cdn\.example\/katex/i,
      );

      const prepared = prepareIframeHtml(src);
      expect(prepared).toContain(scriptPayload);
      expect(prepared).toContain('<p title=" target=_parent "> target=_top </p>');
      expect(prepared).toContain('<style>a::after{content:" target=_parent "}</style>');
      expect(prepared).toContain('<!-- <a target="_top"> -->');
      expect(
        sanitizeIframeHtml('<script>const s = " target=_top ";</script>'),
      ).toBe('<script>const s = " target=_top ";</script>');

      // Quoted attributes containing `>` must never truncate tag stripping or corrupt head HTML
      const gtAttrSrc = [
        "<!doctype html><html><head>",
        '<script data-x="1>2" src="https://cdn.example/katex.min.js"></script>',
        '<link href="https://cdn.example/katex.min.css" title="1>0">',
        '<meta name="color-scheme" title="a > b" content="dark">',
        '<meta title="c > d" name="color-scheme" content="dark">',
        "</head><body><main>ok</main></body></html>",
      ].join("\n");
      const gtInjected = injectKaTeX(gtAttrSrc, "<style data-dt-katex></style>");
      expect(gtInjected).not.toMatch(/cdn\.example\/katex/i);
      expect(gtInjected).not.toContain('0">');
      const gtPrepared = prepareIframeHtml(gtAttrSrc);
      const gtHead = gtPrepared.slice(0, gtPrepared.indexOf("<body>"));
      expect(gtHead).not.toContain('b" content="dark">');
      expect(gtHead).not.toContain('title="c > d"');
      expect((gtHead.match(/name="color-scheme"/gi) ?? []).length).toBe(1);
    });
  });

  describe("reading-quote-locator", () => {
    it("preserves exact highlight offsets when toLowerCase() expands Unicode code units (#3445)", () => {
      const range = findQuoteRange(["İ"], "İ");
      expect(range).not.toBeNull();
      expect(range!.start).toEqual({ segment: 0, offset: 0 });
      expect(range!.end).toEqual({ segment: 0, offset: 1 });

      expect(
        segmentTextByQuotes("aİb", [{ quote: "İ" }]).map((r) => [
          r.text,
          Boolean(r.mark),
        ]),
      ).toEqual([
        ["a", false],
        ["İ", true],
        ["b", false],
      ]);

      expect(
        segmentTextByQuotes("İstanbul alpha", [{ quote: "alpha" }]).map((r) => [
          r.text,
          Boolean(r.mark),
        ]),
      ).toEqual([
        ["İstanbul ", false],
        ["alpha", true],
      ]);
    });
  });

  describe("mastery-theme.css & bundle-split guards", () => {
    it("adds offscreen content-visibility: auto in mastery-theme.css without touching globals display math", () => {
      const css = readFileSync(
        path.resolve(process.cwd(), "components/space/learning/mastery-theme.css"),
        "utf8",
      );
      expect(css).toContain("content-visibility: auto");
      expect(css).toContain("contain-intrinsic-block-size: auto 500px");
      expect(css).toContain('[data-chat-message-role="assistant"]:has(~ [data-chat-message-role="assistant"])');
    });

    it("keeps TurnNavigator and SelectionActions lazy-loaded and decoupled from ChatMessageList", () => {
      const paneSrc = readFileSync(
        path.resolve(process.cwd(), "features/chat/components/ChatConversationPane.tsx"),
        "utf8",
      );
      expect(paneSrc).toMatch(/const TurnNavigator = dynamic\(/);
      expect(paneSrc).toMatch(/const SelectionActions = dynamic\(/);

      const navSrc = readFileSync(
        path.resolve(process.cwd(), "components/chat/home/TurnNavigator.tsx"),
        "utf8",
      );
      expect(navSrc).toContain("@/features/chat/messages/mode-badge");
      expect(navSrc).not.toMatch(/from "@\/features\/chat\/messages"/);

      const codeBlockSrc = readFileSync(
        path.resolve(process.cwd(), "components/common/RichCodeBlock.tsx"),
        "utf8",
      );
      expect(codeBlockSrc).toContain("PrismLight");
      expect(codeBlockSrc).not.toMatch(/import\s*\{\s*Prism\b/);
    });
  });
});
