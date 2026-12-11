import assert from "node:assert/strict";
import test from "node:test";
import { healStreamingTailMarkdown } from "@/lib/stream-markdown-healer";

test("heals unterminated inline code, bold, math, link, and table separator during streaming", () => {
  assert.equal(
    healStreamingTailMarkdown("Use `compute_loss"),
    "Use `compute_loss`",
  );
  assert.equal(
    healStreamingTailMarkdown("注意 **梯度下降"),
    "注意 **梯度下降**",
  );
  assert.equal(
    healStreamingTailMarkdown("设 $P(A\\mid B) = \\frac{1}{2}"),
    "设 $P(A\\mid B) = \\frac{1}{2}$",
  );
  assert.equal(
    healStreamingTailMarkdown("参见 [原论文](https://arxiv.org/abs/2401"),
    "参见 原论文",
  );
  assert.equal(
    healStreamingTailMarkdown("| 变量 | 含义 |\n| --- | --"),
    "| 变量 | 含义 |\n| --- | --- |",
  );
});

test("leaves currency, unbalanced math braces, and open code fences untouched", () => {
  assert.equal(healStreamingTailMarkdown("售价 $100 左右"), "售价 $100 左右");
  assert.equal(
    healStreamingTailMarkdown("计算 $\\frac{a}{b"),
    "计算 $\\frac{a}{b",
  );
  const openFence = "```python\nprint('hello **unclosed";
  assert.equal(healStreamingTailMarkdown(openFence), openFence);
});

test("closes nested delimiters inside the last cell after hiding an incomplete URL", () => {
  const header = "| A | B |\n| --- | --- |\n";
  assert.equal(healStreamingTailMarkdown(header + "| a | **see *[p. 2](https://example"),
    header + "| a | **see *p. 2*** |");
  assert.equal(healStreamingTailMarkdown("**use `a*b"), "**use `a*b`**");
  assert.equal(healStreamingTailMarkdown("*derive $x*y"), "*derive $x*y$*");
  assert.equal(healStreamingTailMarkdown("**bold *italic***"), "**bold *italic***");
  assert.equal(healStreamingTailMarkdown(header + "| a | **unfinished |"), header + "| a | **unfinished** |");
  assert.equal(healStreamingTailMarkdown("**open `[x](url"), "**open `[x](url`**");
});
