import test from "node:test";
import assert from "node:assert/strict";
import {
  applyMathInsertion,
  applyMathSlashCompletion,
  applyRawLatexInsertion,
  buildMatrixLatex,
  decoratePreviewLatex,
  extractMathExpressions,
  isCaretInsideMath,
  jumpNextMathSlot,
  MATH_CATEGORIES,
  MATH_ITEMS,
  matchMathSlashQuery,
  sanitizeMathliveLatex,
  toMathliveSnippet,
  validateLatexSyntax,
  wrapSelectionWithDollar,
} from "../lib/math-input";

test("STEM catalog covers all 7 categories with non-empty templates", () => {
  const categoryKeys = new Set(MATH_CATEGORIES.map((c) => c.key));
  assert.deepEqual(
    [...categoryKeys],
    [
      "common",
      "calculus",
      "linalg_prob",
      "greek_physics",
      "chemistry",
      "discrete_logic",
      "biology",
    ],
  );
  for (const cat of categoryKeys) {
    const count = MATH_ITEMS.filter((item) => item.category === cat).length;
    assert.ok(count >= 8, `Expected at least 8 items in ${cat}, got ${count}`);
  }
});

test("isCaretInsideMath detects inline, block, and LaTeX parens without tripping on escaped dollars", () => {
  assert.equal(isCaretInsideMath("Plain question", 5), false);
  assert.equal(isCaretInsideMath("Solve $x^2 + 1 = 0$ now", 10), true);
  assert.equal(isCaretInsideMath("Solve $x^2 + 1 = 0$ now", 21), false);
  assert.equal(isCaretInsideMath("Cost is \\$100 and $y=2$", 12), false);
  assert.equal(isCaretInsideMath("Cost is \\$100 and $y=2$", 20), true);
  assert.equal(isCaretInsideMath("Block $$\n\\int_0^1 x dx\n$$ end", 14), true);
  assert.equal(isCaretInsideMath("Paren \\(a + b\\) text", 10), true);
});

test("applyMathInsertion wraps in $ outside math mode, avoids double-$ inside math mode, and fills $1 from selection", () => {
  const frac = MATH_ITEMS.find((item) => item.id === "frac")!;
  const alpha = MATH_ITEMS.find((item) => item.id === "alpha")!;

  // 1. Outside math mode: wraps in $...$ and places caret inside numerator {}
  const outside = applyMathInsertion("Calculate ", 10, 10, frac);
  assert.equal(outside.value, "Calculate $\\frac{}{}$");
  assert.equal(outside.value.slice(0, outside.selectionStart), "Calculate $\\frac{");

  // 2. Inside math mode: inserts raw \frac{}{} without extra $
  const inside = applyMathInsertion("$x + $", 5, 5, frac);
  assert.equal(inside.value, "$x + \\frac{}{}$");
  assert.equal(inside.value.slice(0, inside.selectionStart), "$x + \\frac{");

  // 3. Selected text fills $1 and moves caret to $2
  const withSelection = applyMathInsertion("Compute x+1", 8, 11, frac);
  assert.equal(withSelection.value, "Compute $\\frac{x+1}{}$");
  assert.equal(
    withSelection.value.slice(0, withSelection.selectionStart),
    "Compute $\\frac{x+1}{",
  );

  // 4. Unicode mode inserts direct symbol
  const unicodeRes = applyMathInsertion("Angle ", 6, 6, alpha, {
    mode: "unicode",
  });
  assert.equal(unicodeRes.value, "Angle α");
});

test("matchMathSlashQuery matches LaTeX macros and ignores Windows file paths", () => {
  assert.equal(matchMathSlashQuery("C:\\Users\\demo\\test", 18), null);
  assert.equal(matchMathSlashQuery("foo\\bar", 7), null);

  const fracMatch = matchMathSlashQuery("Compute \\fr", 11);
  assert.ok(fracMatch);
  assert.equal(fracMatch.query, "fr");
  assert.equal(fracMatch.matches[0]?.id, "frac");

  const completed = applyMathSlashCompletion(
    "Compute \\fr",
    11,
    fracMatch.matches[0]!,
  );
  assert.equal(completed.value, "Compute $\\frac{}{}$");
});

test("matrix insertion expands multi-digit slots without stray dollar delimiters or digits", () => {
  const rectangular = applyMathInsertion("", 0, 0, buildMatrixLatex(3, 4));
  assert.equal(
    rectangular.value,
    "$$\n\\begin{pmatrix}  &  &  &  \\\\  &  &  &  \\\\  &  &  &  \\end{pmatrix}\n$$",
  );
  assert.equal(rectangular.value.slice(0, rectangular.selectionStart), "$$\n\\begin{pmatrix} ");

  const largest = applyMathInsertion("x", 0, 1, buildMatrixLatex(5, 5));
  assert.doesNotMatch(largest.value, /\d|\$\d|\u0000/);
  assert.equal(largest.value.match(/\$/g)?.length, 4);
  assert.equal(largest.value.match(/&/g)?.length, 20);
  assert.equal(largest.value.slice(0, largest.selectionStart), "$$\n\\begin{pmatrix} x & ");
});

test("selected formula text is inserted literally without replacement-string expansion", () => {
  const frac = MATH_ITEMS.find((item) => item.id === "frac")!;
  const selected = "\\text{\\$2} + $&";
  const result = applyMathInsertion(selected, 0, selected.length, frac);
  assert.equal(result.value, `$\\frac{${selected}}{}$`);
});

test("jumpNextMathSlot hops across braces, matrix cells, and exits the closing delimiter", () => {
  const text = "Result $\\frac{a}{b}$ done";
  // Caret after `a` (index 15): next slot is `{b}` (index 17)
  const slot2 = jumpNextMathSlot(text, 15, 15);
  assert.deepEqual(slot2, { selectionStart: 17, selectionEnd: 17 });

  // Caret after `b` (index 18): no more `{`, jumps right past closing `$` (index 20)
  const exit = jumpNextMathSlot(text, 18, 18);
  assert.deepEqual(exit, { selectionStart: 20, selectionEnd: 20 });

  // Outside math mode: returns null so normal Tab navigation is untouched
  assert.equal(jumpNextMathSlot(text, 22, 22), null);

  const matrixItem = buildMatrixLatex(2, 3, "bmatrix");
  assert.match(matrixItem.latex, /\\begin\{bmatrix\}.*&.*\\\\.*\\end\{bmatrix\}/);
});

test("wrapSelectionWithDollar and extractMathExpressions validate live formulas", () => {
  const wrapped = wrapSelectionWithDollar("Solve x^2 + 1 = 0", 6, 17);
  assert.ok(wrapped);
  assert.equal(wrapped.value, "Solve $x^2 + 1 = 0$");

  const validList = extractMathExpressions(
    "Given $E = mc^2$ and $$\\int_0^1 x^2 \\,\\mathrm{d}x$$",
    10,
  );
  assert.equal(validList.length, 2);
  assert.equal(validList[0]?.isCurrent, true);
  assert.equal(validList[0]?.errorHint, null);
  assert.equal(validList[1]?.displayMode, true);
  assert.equal(validList[1]?.errorHint, null);

  assert.equal(
    validateLatexSyntax("\\frac{1}{2", false),
    "Missing closing brace (})",
  );
  assert.equal(
    validateLatexSyntax("x + 1", true),
    "Unclosed formula delimiter ($)",
  );
});

test("toMathliveSnippet, sanitizeMathliveLatex, decoratePreviewLatex, and applyRawLatexInsertion power visual WYSIWYG editing", () => {
  const nthroot = MATH_ITEMS.find((item) => item.id === "nthroot")!;
  assert.equal(toMathliveSnippet(nthroot), "\\sqrt[#?]{#?}");

  assert.equal(
    sanitizeMathliveLatex("\\sqrt[3]{\\placeholder{}} + x"),
    "\\sqrt[3]{} + x",
  );

  // Empty brackets in `\sqrt[]{}` render visible placeholder boxes, highlighting the active caret slot
  const decoratedIndexCaret = decoratePreviewLatex("\\sqrt[]{}", 6);
  assert.match(decoratedIndexCaret, /\\boxed/);
  assert.match(decoratedIndexCaret, /\\square/);

  // Inserting and replacing an existing `$...$` span from visual editor
  const inserted = applyRawLatexInsertion("Find ", 5, 5, "\\sqrt[3]{x^2+1}");
  assert.equal(inserted.value, "Find $\\sqrt[3]{x^2+1}$");

  const replaced = applyRawLatexInsertion(
    "Find $\\sqrt[]{}$ now",
    0,
    0,
    "\\sqrt[3]{27}",
    { replaceRange: { start: 5, end: 16 } },
  );
  assert.equal(replaced.value, "Find $\\sqrt[3]{27}$ now");
});
