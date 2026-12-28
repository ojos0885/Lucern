import test from "node:test";
import assert from "node:assert/strict";
import {
  hasBareLatexTrigger,
  hasInlineMathCandidate,
  normalizeMathMarkup,
} from "../lib/latex-normalize";
import { hasMarkdownMath } from "../lib/latex";

// ---------------------------------------------------------------------------
// formulas the model did not delimit at all
// ---------------------------------------------------------------------------

test("bare LaTeX in Chinese prose is wrapped", () => {
  assert.equal(
    normalizeMathMarkup("反演律 \\overline{A+B}=\\bar{A}\\bar{B} 必须熟练。"),
    "反演律 $\\overline{A+B}=\\bar{A}\\bar{B}$ 必须熟练。",
  );
  assert.equal(
    normalizeMathMarkup("则 \\frac{a}{b} = c 成立。"),
    "则 $\\frac{a}{b} = c$ 成立。",
  );
  assert.equal(
    normalizeMathMarkup("答案是 \\boxed{42}。"),
    "答案是 $\\boxed{42}$。",
  );
});

test("bare LaTeX stops at the first English word", () => {
  assert.equal(
    normalizeMathMarkup("The value \\alpha is large here."),
    "The value $\\alpha$ is large here.",
  );
});

test("a bare environment is promoted to display math exactly once", () => {
  const result = normalizeMathMarkup(
    "\\begin{aligned}\na &= b \\\\\nc &= d\n\\end{aligned}",
  );

  assert.ok(result.includes("$$\n\\begin{aligned}"));
  assert.ok(
    !result.includes("$\\begin{aligned}$"),
    "the environment must not also be wrapped as inline math",
  );
});

test("bare LaTeX inside a table cell stays inside its cell", () => {
  assert.equal(
    normalizeMathMarkup("| 公式 | 说明 |\n| --- | --- |\n| \\sqrt{x^2+1} | 模长 |"),
    "| 公式 | 说明 |\n| --- | --- |\n| $\\sqrt{x^2+1}$ | 模长 |",
  );
});

// ---------------------------------------------------------------------------
// formulas the model put in a code span
// ---------------------------------------------------------------------------

test("a code span holding only LaTeX becomes maths", () => {
  assert.equal(
    normalizeMathMarkup("反演律 `\\overline{A+B}=\\bar{A}\\bar{B}` 必须熟练。"),
    "反演律 $\\overline{A+B}=\\bar{A}\\bar{B}$ 必须熟练。",
  );
  assert.equal(
    normalizeMathMarkup("公式 `$\\bar{A}$` 如上。"),
    "公式 $\\bar{A}$ 如上。",
  );
});

test("a code span holding code stays code", () => {
  for (const input of [
    "用 `$PATH` 变量。",
    "运行 `npm run dev` 启动。",
    "注意 `a[i] = b + 1` 这一行。",
  ]) {
    assert.equal(normalizeMathMarkup(input), input);
  }
});

// ---------------------------------------------------------------------------
// backslashes that are not maths
// ---------------------------------------------------------------------------

test("paths, regexes and Markdown escapes are left alone", () => {
  for (const input of [
    "把文件放到 C:\\Users\\frank\\Desktop 目录。",
    "用 \\d+ 匹配数字。",
    "字面 \\*星号\\* 与 \\_下划线\\_。",
    "参考文献 \\[1\\] 指出该结论。",
  ]) {
    assert.equal(normalizeMathMarkup(input), input);
  }
});

test("fenced code is never rewritten", () => {
  const input = "```tex\n\\(x+y\\)\n```";
  assert.equal(normalizeMathMarkup(input), input);
});

test("an info-bearing inner fence line does not close the block", () => {
  // The inner ```tex line carries an info string, so per CommonMark it is code
  // content, not a closing fence. The whole input is one code block and must
  // pass through untouched.
  const input = "```text\n```tex\n\\(x+y\\)\n```";
  assert.equal(normalizeMathMarkup(input), input);
});

// ---------------------------------------------------------------------------
// delimiters the model chose instead of $
// ---------------------------------------------------------------------------

test("backslash delimiters become dollars without padding", () => {
  assert.equal(
    normalizeMathMarkup("由此可得 \\( x + y = z \\) 成立。"),
    "由此可得 $x + y = z$ 成立。",
  );
  assert.equal(
    normalizeMathMarkup("由 \\(a\\) 到 \\(b\\)，再到 \\(c\\)。"),
    "由 $a$ 到 $b$，再到 $c$。",
  );
});

test("a doubly-escaped delimiter is repaired", () => {
  assert.equal(
    normalizeMathMarkup("由此可得 \\\\(x+y\\\\) 成立。"),
    "由此可得 $x+y$ 成立。",
  );
});

test("an inline paren formula never merges two table cells", () => {
  const input = "| \\(a | b\\) |\n| --- |\n| x |";
  assert.equal(normalizeMathMarkup(input), input);
});

test("a loose $ pair is tightened rather than dropped", () => {
  assert.equal(
    normalizeMathMarkup("由此 $ x + y $ 成立。"),
    "由此 $x + y$ 成立。",
  );
});

// ---------------------------------------------------------------------------
// dollars that are money
// ---------------------------------------------------------------------------

test("currency is escaped so remark-math cannot swallow it", () => {
  assert.equal(
    normalizeMathMarkup("价格 $100 起，另加 $20 运费和 $5 税。"),
    "价格 \\$100 起，另加 \\$20 运费和 $5 税。",
  );
  assert.equal(
    normalizeMathMarkup("It costs $5 and the value of $x$ is 2."),
    "It costs \\$5 and the value of $x$ is 2.",
  );
});

test("real formulas survive the same pass", () => {
  for (const input of [
    "设 $x^2+y^2=z^2$ 成立。",
    "设 $x$ 为变量，$y$ 为常量。",
    "$\\text{速度} = \\frac{s}{t}$",
    "已知 $速度 = 路程/时间$ 求解。",
    "$$\n\\overline{A+B}=\\bar{A}\\bar{B}\n$$",
  ]) {
    assert.equal(normalizeMathMarkup(input), input);
  }
});

test("explicit compact variable products stay math in routing and normalization", () => {
  for (const body of [
    "uvw", "abcd", "xyzabc", "abc+def", "2uvw", "abc/def", "(abc+def)", "abc=def",
  ]) {
    const input = `The product $${body}$ is explicitly delimited.`;
    assert.equal(hasInlineMathCandidate(input), true, body);
    assert.equal(hasMarkdownMath(input), true, body);
    assert.equal(normalizeMathMarkup(input), input, body);
    assert.equal(normalizeMathMarkup(normalizeMathMarkup(input)), input, body);
  }
});

test("compact products do not consume ordinary prose or separate prices", () => {
  for (const [input, expected] of [
    ["Tickets cost $5 and $10.", "Tickets cost \\$5 and $10."],
    ["价格 $100 起，另加 $20 运费。", "价格 \\$100 起，另加 $20 运费。"],
    ["Write $ordinary prose$ literally.", "Write \\$ordinary prose$ literally."],
    ["Write $ uvw $ loosely.", "Write \\$ uvw $ loosely."],
  ]) {
    assert.equal(hasMarkdownMath(input), false, input);
    assert.equal(normalizeMathMarkup(input), expected, input);
  }
});

test("escaped product delimiters, unpaired dollars and fenced code remain literal", () => {
  for (const input of [
    "Write \\$uvw\\$ literally.",
    "The price is $25.",
    "The variable is $PATH.",
  ]) {
    assert.equal(normalizeMathMarkup(input), input, input);
    assert.equal(hasMarkdownMath(input), false, input);
  }
  // Routing may already choose the rich renderer for math-looking code; the
  // normalizer must preserve the actual fenced content, just as for `$x$`.
  const fenced = "```text\n$uvw$ and $abc+def$\n```";
  assert.equal(normalizeMathMarkup(fenced), fenced);
});

test("compact alphabetic spans honor explicit math delimiters without a word whitelist", () => {
  // Within tight delimiters letters are mathematical symbols. Literal words
  // can escape their dollar signs; no language-specific dictionary is guessed.
  const input = "Symbols $word$; literal \\$word\\$.";
  assert.equal(normalizeMathMarkup(input), input);
  assert.equal(hasMarkdownMath(input), true);
});

test("an unfinished formula is left alone while streaming", () => {
  assert.equal(normalizeMathMarkup("设 $x^2"), "设 $x^2");
});

// ---------------------------------------------------------------------------
// invariants
// ---------------------------------------------------------------------------

test("normalisation is idempotent", () => {
  for (const input of [
    "反演律 \\overline{A+B}=\\bar{A}\\bar{B} 必须熟练。",
    "价格 $100 起，另加 $20 运费。",
    "由此可得 \\(x+y\\) 成立。",
    "\\begin{aligned}\na &= b\n\\end{aligned}",
    "反演律 `\\bar{A}` 如上。",
  ]) {
    const once = normalizeMathMarkup(input);
    assert.equal(normalizeMathMarkup(once), once, input);
  }
});

test("routing agrees with what normalisation produces", () => {
  const shouldRender = [
    "反演律 \\overline{A+B}=\\bar{A}\\bar{B} 必须熟练。",
    "反演律 `\\overline{A+B}` 必须熟练。",
    "由此 $ x + y $ 成立。",
    "答案是 \\boxed{42}。",
  ];
  for (const input of shouldRender) {
    assert.equal(hasMarkdownMath(input), true, input);
    assert.notEqual(normalizeMathMarkup(input), input, input);
  }

  const shouldNot = [
    "价格是 $5 和 $10。",
    "把文件放到 C:\\Users\\frank\\Desktop 目录。",
    "运行 `npm run dev` 启动。",
  ];
  for (const input of shouldNot) {
    assert.equal(hasMarkdownMath(input), false, input);
  }
});

test("the routing predicates answer on their own terms", () => {
  assert.equal(hasInlineMathCandidate("设 $x=1$ 成立"), true);
  assert.equal(hasInlineMathCandidate("Tickets cost $5 and $10."), false);
  assert.equal(hasInlineMathCandidate("no dollars here"), false);

  assert.equal(hasBareLatexTrigger("用 \\overline{A} 表示"), true);
  assert.equal(hasBareLatexTrigger("C:\\Users\\frank"), false);
  assert.equal(hasBareLatexTrigger("no backslash"), false);
});

test("repairs doubled generated commands in math without changing code or matrix line breaks", () => {
  const generated = String.raw`设 $X \\sim N(\\mu,\\sigma^2)$，取 $Z=\\frac{X-\\mu}{\\sigma}$。`;
  const expected = String.raw`设 $X \sim N(\mu,\sigma^2)$，取 $Z=\frac{X-\mu}{\sigma}$。`;
  assert.equal(normalizeMathMarkup(generated), expected);
  assert.equal(normalizeMathMarkup(expected), expected);
  for (const unchanged of [String.raw`$\begin{matrix} a & b \\ c & d \end{matrix}$`, String.raw`$a\\b$`, '```tex\n' + generated + '\n```']) {
    assert.equal(normalizeMathMarkup(unchanged), unchanged);
  }
  assert.ok(normalizeMathMarkup(String.raw`$x \\unknowncommand y$`).includes(String.raw`\\unknowncommand`));
});

test("wraps unambiguous bare ASCII polynomial equations and prime derivatives safely", () => {
  const closedBook =
    "【24h 无提示闭卷验收】已知 f(x) = x^3 - 3x^2 + 2，请不看提示直接计算 f'(2) 的值。";
  const expected =
    "【24h 无提示闭卷验收】已知 $f(x) = x^3 - 3x^2 + 2$，请不看提示直接计算 $f'(2)$ 的值。";
  assert.equal(normalizeMathMarkup(closedBook), expected);
  assert.equal(normalizeMathMarkup(expected), expected);
  assert.equal(hasMarkdownMath(closedBook), true);

  // English prose + equations
  assert.equal(
    normalizeMathMarkup("Given f(x) = x^3 - 3x^2 + 2, compute f'(2) directly."),
    "Given $f(x) = x^3 - 3x^2 + 2$, compute $f'(2)$ directly.",
  );

  // Zero false positives on contractions, footnotes, URLs, and code spans
  for (const unchanged of [
    "Don't touch it's value or user's input.",
    "See footnote[^1] for details.",
    "Visit https://example.com/a^2/f'(2) directly.",
    "Use `f(x) = x^3` in Python.",
  ]) {
    assert.equal(normalizeMathMarkup(unchanged), unchanged, unchanged);
    assert.equal(hasMarkdownMath(unchanged), false, unchanged);
  }
});

test("unclosed $$ does not double-flip dollar parity or swallow trailing prose (#3336)", () => {
  const truncated = [
    "所以",
    "",
    "$$\\{\\tau<\\infty\\}=\\Big\\{\\max_{t\\ge 0}\\big(S(t)-ct\\big)>u\\Big\\### 2（续）把破产改写成「一个随机变量的分布」",
    "",
    "定义最大总损失",
    "",
    "$$L=\\max_{t\\ge 0}\\big(S(t)-ct\\big)\\ \\ge 0 .$$",
    "",
    "破产概率就是 $L$ 的生存函数。",
  ].join("\n");
  const result = normalizeMathMarkup(truncated);
  assert.ok(result.includes("\\$\\$\\{\\tau<\\infty\\}"), result);
  assert.ok(result.includes("$$L=\\max"), result);
  assert.ok(result.includes("破产概率就是 $L$ 的生存函数。"), result);
  assert.equal(normalizeMathMarkup(result), result, "idempotent");

  // Mid-line unclosed $$ must keep bare ASCII exponent protection active
  const midLine = "提示 $$x^2 + y";
  assert.equal(normalizeMathMarkup(midLine), midLine);
});

test("bare LaTeX trigger inside an open group or script does not split formulas (#3332)", () => {
  assert.equal(normalizeMathMarkup("{\\alpha}"), "{\\alpha}");
  assert.equal(normalizeMathMarkup("x^{\\alpha}"), "x^{\\alpha}");
  assert.equal(normalizeMathMarkup("x^{(\\tau)}"), "x^{(\\tau)}");
  assert.equal(normalizeMathMarkup("x^\\tau"), "x^\\tau");
  assert.equal(normalizeMathMarkup("x^{2\\tau}"), "x^{2\\tau}");
  assert.equal(
    normalizeMathMarkup("\\t p_x^{(\\tau)}=\\prod_j \\t p_x'^{(j)}"),
    "\\t p_x^{(\\tau)}=$\\prod_j \\t p_x'^{(j)}$",
  );
});

test("abbreviations, long number lists, and bracket statistics notation render as math (#3521 #3391 #3372)", () => {
  for (const input of [
    "$MSE$",
    "$MSE(x)$",
    "$SST=SSE+SSR$",
    "$SST = SSE + SSR$",
    "$SST/(n-1)=0.148/4=0.037$",
    "方差 $Var (N)$ 与 $Cov(X, Y)$。",
    "方差 $Var[X]=9$。",
    "$Cov[X, Y]$ 与 $Prob[X > 0]$。",
    String.raw`$120,\ 145,\ 160,\ 178,\ 195,\ 210,\ 228,\ 240,\ 265,\ 290,\ 310,\ 340$`,
  ]) {
    assert.equal(normalizeMathMarkup(input), input, input);
    assert.equal(hasInlineMathCandidate(input), true, input);
  }
  assert.equal(normalizeMathMarkup("$THIS IS PROSE$"), "\\$THIS IS PROSE$");
  assert.equal(
    normalizeMathMarkup("Standard: $5 USD + TAX OR $10 USD + TAX."),
    "Standard: \\$5 USD + TAX OR $10 USD + TAX.",
  );
  assert.equal(
    hasInlineMathCandidate("$50 и ещё очень длинный русский текст без латинских букв до следующего $100"),
    false,
  );
});

test("bare subscripts in mastery card options recover without breaking identifiers (#3339)", () => {
  const option =
    "ψ(u)=P(L>u)=1-F_L(u)，ψ(0)=1/(1+θ)，且 N 服从参数为 θ/(1+θ) 的几何分布";
  assert.equal(hasMarkdownMath(option), true);
  assert.equal(
    normalizeMathMarkup(option),
    "ψ(u)=P(L>u)=1-$F_L$(u)，ψ(0)=1/(1+θ)，且 N 服从参数为 θ/(1+θ) 的几何分布",
  );
  assert.equal(
    normalizeMathMarkup("选项：a_1 + x_i = 0"),
    "选项：$a_1$ + $x_i$ = 0",
  );
  for (const literal of [
    "call f_0() now",
    "call E_1() and X_1()",
    "type-D_1",
    "X_1/foo",
    "user_id report_2026 MAX_LEN snake_case",
  ]) {
    assert.equal(normalizeMathMarkup(literal), literal, literal);
    assert.equal(hasMarkdownMath(literal), false, literal);
  }
});

test("abandoned $$ fences, open TeX groups, and multi-backtick code spans stay uncorrupted across passes", () => {
  // #3336 + #3339: an escaped abandoned $$ line must not have bare subscripts wrapped inside it,
  // while trailing prose below the blank line still recovers bare subscripts.
  const abandonedWithSub = "$$\\frac{1}{2} + a_1\n\n后续 a_2";
  const normalizedAbandoned = normalizeMathMarkup(abandonedWithSub);
  assert.equal(normalizedAbandoned, "\\$\\$\\frac{1}{2} + a_1\n\n后续 $a_2$");
  assert.equal(normalizeMathMarkup(normalizedAbandoned), normalizedAbandoned, "idempotent");

  // #3332 + #3339: a bare subscript inside an open TeX script/command group must not split the group.
  assert.equal(normalizeMathMarkup("x^{2 + a_1 + \\alpha}"), "x^{2 + a_1 + \\alpha}");
  assert.equal(normalizeMathMarkup("x^{a_1 + \\alpha}"), "x^{a_1 + \\alpha}");
  assert.equal(normalizeMathMarkup("B_{0.707} + C_1"), "$B_{0.707}$ + $C_1$");

  // #3433: multi-backtick inline code spans containing backticks must survive intact.
  const multiCode1 = "Use `` \\alpha `x` `` here";
  assert.equal(normalizeMathMarkup(multiCode1), multiCode1);
  const multiCode2 = "Use `` `$x + y$` `` here";
  assert.equal(normalizeMathMarkup(multiCode2), multiCode2);
});


test("standalone signs render as math without merging a pair of prices", () => {
  const signs = "一个括号里是 $+$，另一个是 $-$。";
  assert.equal(normalizeMathMarkup(signs), signs);
  assert.equal(normalizeMathMarkup("$5-$10"), "\\$5-$10");
});

test("a multiline display may close on its final expression without swallowing the next one", () => {
  const expression = "$$\\begin{aligned}\na &= b \\\\\nc &= d\n\\end{aligned}$$";
  assert.equal(normalizeMathMarkup(expression).trim(), expression);
  assert.equal(normalizeMathMarkup(expression + "\n正文").trim(), expression + "\n正文");
  const separate = "$$a_1\n\n$$x^2$$";
  assert.equal(normalizeMathMarkup(separate), "\\$\\$a_1\n\n$$x^2$$");
});
