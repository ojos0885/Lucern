/**
 * Deterministic client-side STEM grader for Lucern Playground.
 * Zero DOM dependencies, zero eval()/new Function(), runs in Browser & Node.
 */

function stripMathDelimiters(raw) {
  let s = String(raw ?? "").trim();
  if (s.startsWith("$$") && s.endsWith("$$") && s.length >= 4) {
    s = s.slice(2, -2).trim();
  } else if (s.startsWith("$") && s.endsWith("$") && s.length >= 2) {
    s = s.slice(1, -1).trim();
  } else if (s.startsWith("\\(") && s.endsWith("\\)") && s.length >= 4) {
    s = s.slice(2, -2).trim();
  } else if (s.startsWith("\\[") && s.endsWith("\\]") && s.length >= 4) {
    s = s.slice(2, -2).trim();
  }
  return s;
}

export function normalizeLatexExpression(raw) {
  let s = stripMathDelimiters(raw);
  s = s
    .replace(/[\uFF10-\uFF19]/g, (ch) => String.fromCharCode(ch.charCodeAt(0) - 0xFF10 + 0x30))
    .replace(/[−\uFF0D\u2013\u2014]/g, "-")
    .replace(/\uFF0B/g, "+")
    .replace(/[\uFF0F÷]/g, "/")
    .replace(/[×·\uFF0A]/g, "*")
    .replace(/\uFF1D/g, "=")
    .replace(/\uFF08/g, "(")
    .replace(/\uFF09/g, ")")
    .replace(/\uFF3B/g, "[")
    .replace(/\uFF3D/g, "]")
    .replace(/\uFF5B/g, "{")
    .replace(/\uFF5D/g, "}")
    .replace(/\uFF0C/g, ",")
    .replace(/\uFF3E/g, "^")
    .replace(/\uFF0E/g, ".")
    .replace(/\\(?:d|t)?frac/g, "\\frac")
    .replace(/\\left\s*/g, "")
    .replace(/\\right\s*/g, "")
    .replace(/\\(?:,|;|:|!|quad|qquad)/g, " ")
    .replace(/π/g, "\\pi")
    .replace(/∞/g, "\\infty")
    .replace(/∪/g, "\\cup")
    .replace(/\s+/g, " ")
    .trim();
  return s;
}

function stripOptionalUnit(raw, unitSuffix = "") {
  let s = normalizeLatexExpression(raw);
  if (unitSuffix) {
    const cleanUnit = normalizeLatexExpression(unitSuffix).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    s = s.replace(new RegExp(`\\s*${cleanUnit}$`, "i"), "").trim();
  }
  // Strip common trailing physics/chem units when followed after a number/expression
  s = s
    .replace(/\s*(?:m\/s\^2|m\/s\^\{2\}|m\/s|km\/h|rad\/s|mol\/L|g\/mol|kg|mol|Hz|Pa|Ω)$/i, "")
    .trim();
  return s;
}

function readBalancedBraces(str, openIdx) {
  if (str[openIdx] !== "{") return null;
  let depth = 0;
  for (let i = openIdx; i < str.length; i++) {
    if (str[i] === "{") depth++;
    else if (str[i] === "}") {
      depth--;
      if (depth === 0) {
        return { inner: str.slice(openIdx + 1, i), endIdx: i };
      }
    }
  }
  return null;
}

function skipSpaces(str, idx) {
  let i = idx;
  while (i < str.length && /\s/.test(str[i])) i++;
  return i;
}

function expandLatexFracAndSqrt(input) {
  let out = "";
  let i = 0;
  while (i < input.length) {
    if (input.startsWith("\\frac", i) && !/[A-Za-z]/.test(input[i + 5] || "")) {
      const idx1 = skipSpaces(input, i + 5);
      const arg1 = readBalancedBraces(input, idx1);
      if (arg1) {
        const idx2 = skipSpaces(input, arg1.endIdx + 1);
        const arg2 = readBalancedBraces(input, idx2);
        if (arg2) {
          out += `((${expandLatexFracAndSqrt(arg1.inner)})/(${expandLatexFracAndSqrt(arg2.inner)}))`;
          i = arg2.endIdx + 1;
          continue;
        }
      }
    }
    if (input.startsWith("\\sqrt", i) && !/[A-Za-z]/.test(input[i + 5] || "")) {
      const idx1 = skipSpaces(input, i + 5);
      const arg1 = readBalancedBraces(input, idx1);
      if (arg1) {
        out += `sqrt(${expandLatexFracAndSqrt(arg1.inner)})`;
        i = arg1.endIdx + 1;
        continue;
      }
    }
    if (input[i] === "^") {
      const idx1 = skipSpaces(input, i + 1);
      const arg1 = readBalancedBraces(input, idx1);
      if (arg1) {
        out += `^(${expandLatexFracAndSqrt(arg1.inner)})`;
        i = arg1.endIdx + 1;
        continue;
      }
    }
    out += input[i];
    i++;
  }
  return out;
}

function preprocessMathString(raw, unitSuffix = "") {
  let s = stripOptionalUnit(raw, unitSuffix);
  if (!s) return "";

  // Convert percentage like 25% -> (25/100)
  if (/^[-+]?\d+(?:\.\d+)?%$/.test(s)) {
    return String(parseFloat(s.slice(0, -1)) / 100);
  }

  s = expandLatexFracAndSqrt(s);

  s = s
    .replace(/\\times/g, "*")
    .replace(/\\cdot/g, "*")
    .replace(/\\div/g, "/")
    .replace(/\\pi\b/g, "pi")
    .replace(/\\ln\b/g, "ln")
    .replace(/\\log\b/g, "log")
    .replace(/\*\*/g, "^")
    .replace(/\{([^{}]+)\}/g, "($1)")
    .replace(/\s+/g, "");

  return s;
}

function tokenizeMath(expr) {
  const tokens = [];
  let i = 0;
  while (i < expr.length) {
    const ch = expr[i];
    if (/\d/.test(ch) || (ch === "." && i + 1 < expr.length && /\d/.test(expr[i + 1]))) {
      let j = i;
      while (j < expr.length && /[\d.]/.test(expr[j])) j++;
      // Scientific notation e.g. 1.5e-3 or 2e4
      if (j < expr.length && (expr[j] === "e" || expr[j] === "E")) {
        let k = j + 1;
        if (k < expr.length && (expr[k] === "+" || expr[k] === "-")) k++;
        if (k < expr.length && /\d/.test(expr[k])) {
          while (k < expr.length && /\d/.test(expr[k])) k++;
          j = k;
        }
      }
      const num = Number(expr.slice(i, j));
      if (!Number.isFinite(num)) return null;
      tokens.push({ type: "num", value: num });
      i = j;
      continue;
    }
    if (/[A-Za-z]/.test(ch)) {
      let j = i;
      while (j < expr.length && /[A-Za-z]/.test(expr[j])) j++;
      tokens.push({ type: "ident", value: expr.slice(i, j) });
      i = j;
      continue;
    }
    if ("+-*/^()".includes(ch)) {
      tokens.push({ type: "op", value: ch });
      i++;
      continue;
    }
    return null;
  }

  // Insert implicit multiplication: e.g. 2pi, 2sqrt(3), 2(3+1), )(, pi(2)
  const expanded = [];
  for (let idx = 0; idx < tokens.length; idx++) {
    const cur = tokens[idx];
    if (idx > 0) {
      const prev = tokens[idx - 1];
      const prevIsVal =
        prev.type === "num" ||
        (prev.type === "ident" && (prev.value === "pi" || prev.value === "e")) ||
        (prev.type === "op" && prev.value === ")");
      const curIsValStart =
        cur.type === "num" ||
        cur.type === "ident" ||
        (cur.type === "op" && cur.value === "(");
      if (prevIsVal && curIsValStart) {
        expanded.push({ type: "op", value: "*" });
      }
    }
    expanded.push(cur);
  }
  return expanded;
}

/**
 * Safely parse and evaluate a numeric/math expression string without eval().
 * Supports fractions, scientific notation, pi, e, sqrt(), +, -, *, /, ^.
 */
export function parseNumericValue(raw, unitSuffix = "") {
  const s = normalizeLatexExpression(raw);
  if (!s) return null;
  if (/^(?:-|\\-)?(?:inf|\\infty)$/i.test(s.replace(/\s+/g, ""))) return -Infinity;
  if (/^(?:\+)?(?:inf|\\infty)$/i.test(s.replace(/\s+/g, ""))) return Infinity;

  const expr = preprocessMathString(raw, unitSuffix);
  if (!expr) return null;

  const tokens = tokenizeMath(expr);
  if (!tokens || tokens.length === 0) return null;

  let pos = 0;
  const peek = () => tokens[pos] ?? null;
  const consume = () => tokens[pos++];

  function parseExpr() {
    let left = parseTerm();
    if (left === null) return null;
    while (peek()?.type === "op" && (peek().value === "+" || peek().value === "-")) {
      const op = consume().value;
      const right = parseTerm();
      if (right === null) return null;
      left = op === "+" ? left + right : left - right;
    }
    return left;
  }

  function parseTerm() {
    let left = parsePower();
    if (left === null) return null;
    while (peek()?.type === "op" && (peek().value === "*" || peek().value === "/")) {
      const op = consume().value;
      const right = parsePower();
      if (right === null) return null;
      if (op === "/") {
        if (Math.abs(right) < 1e-15) return null;
        left = left / right;
      } else {
        left = left * right;
      }
    }
    return left;
  }

  function parsePower() {
    const base = parseUnary();
    if (base === null) return null;
    if (peek()?.type === "op" && peek().value === "^") {
      consume();
      const exp = parsePower();
      if (exp === null) return null;
      const res = Math.pow(base, exp);
      return Number.isFinite(res) ? res : null;
    }
    return base;
  }

  function parseUnary() {
    if (peek()?.type === "op" && (peek().value === "+" || peek().value === "-")) {
      const op = consume().value;
      const val = parseUnary();
      if (val === null) return null;
      return op === "-" ? -val : val;
    }
    return parsePrimary();
  }

  function parsePrimary() {
    const tok = peek();
    if (!tok) return null;
    if (tok.type === "num") {
      consume();
      return tok.value;
    }
    if (tok.type === "op" && tok.value === "(") {
      consume();
      const inner = parseExpr();
      if (inner === null || peek()?.type !== "op" || peek().value !== ")") return null;
      consume();
      return inner;
    }
    if (tok.type === "ident") {
      consume();
      const id = tok.value.toLowerCase();
      if (id === "pi") return Math.PI;
      if (id === "e") return Math.E;
      if (id === "sqrt" || id === "abs" || id === "sin" || id === "cos" || id === "tan" || id === "ln" || id === "log" || id === "exp") {
        if (peek()?.type !== "op" || peek().value !== "(") return null;
        consume();
        const arg = parseExpr();
        if (arg === null || peek()?.type !== "op" || peek().value !== ")") return null;
        consume();
        if (id === "sqrt") return arg >= 0 ? Math.sqrt(arg) : null;
        if (id === "abs") return Math.abs(arg);
        if (id === "sin") return Math.sin(arg);
        if (id === "cos") return Math.cos(arg);
        if (id === "tan") return Math.tan(arg);
        if (id === "ln" || id === "log") return arg > 0 ? Math.log(arg) : null;
        if (id === "exp") return Math.exp(arg);
      }
      return null;
    }
    return null;
  }

  const result = parseExpr();
  if (result === null || pos !== tokens.length || !Number.isFinite(result)) {
    return null;
  }
  return result;
}

export function numericEqual(a, b, { absTol = 1e-3, relTol = 1e-3 } = {}) {
  if (a === b) return true;
  if (!Number.isFinite(a) || !Number.isFinite(b)) return false;
  const diff = Math.abs(a - b);
  return diff <= Math.max(absTol, relTol * Math.max(Math.abs(a), Math.abs(b)));
}

function parseSingleIntervalSegment(seg) {
  const m = seg.trim().match(/^([(\[])\s*(.+?)\s*,\s*(.+?)\s*([)\]])$/);
  if (!m) return null;
  const leftOpen = m[1] === "(";
  const rightOpen = m[4] === ")";
  const leftVal = parseNumericValue(m[2]);
  const rightVal = parseNumericValue(m[3]);
  if (leftVal === null || rightVal === null) return null;
  if (leftVal === Infinity || rightVal === -Infinity) return null;
  if (leftVal === -Infinity && !leftOpen) return null;
  if (rightVal === Infinity && !rightOpen) return null;
  if (Number.isFinite(leftVal) && Number.isFinite(rightVal)) {
    if (leftVal > rightVal + 1e-9) return null;
    if (numericEqual(leftVal, rightVal, { absTol: 1e-9, relTol: 1e-9 }) && (leftOpen || rightOpen)) {
      return null;
    }
  }
  return { left: leftVal, right: rightVal, leftOpen, rightOpen };
}

function canonicalizeIntervals(segments) {
  const sorted = [...segments].sort((a, b) => {
    if (a.left !== b.left) return a.left - b.left;
    if (a.leftOpen !== b.leftOpen) return a.leftOpen ? 1 : -1;
    if (a.right !== b.right) return a.right - b.right;
    return a.rightOpen ? -1 : 1;
  });
  const merged = [];
  for (const seg of sorted) {
    if (merged.length === 0) {
      merged.push({ ...seg });
      continue;
    }
    const last = merged[merged.length - 1];
    const touches =
      last.right === Infinity ||
      seg.left < last.right - 1e-9 ||
      (numericEqual(seg.left, last.right, { absTol: 1e-6, relTol: 1e-6 }) && (!last.rightOpen || !seg.leftOpen));
    if (touches) {
      if (seg.right > last.right + 1e-9) {
        last.right = seg.right;
        last.rightOpen = seg.rightOpen;
      } else if (numericEqual(seg.right, last.right, { absTol: 1e-6, relTol: 1e-6 })) {
        last.rightOpen = last.rightOpen && seg.rightOpen;
      }
    } else {
      merged.push({ ...seg });
    }
  }
  return merged;
}

/**
 * Parse canonical sets (`{1, -1}`, `\{0, \pi\}`) or interval unions (`(-inf, 2) U [3, 5]`).
 */
export function parseCanonicalSetOrInterval(raw) {
  const s = normalizeLatexExpression(raw);
  if (!s) return null;

  // Check finite set notation: { ... } or \{ ... \}
  const setMatch = s.match(/^(?:\\?\{)\s*(.*?)\s*(?:\\?\})$/);
  if (setMatch) {
    const inner = setMatch[1].trim();
    if (!inner || inner === "\\emptyset" || inner === "∅") {
      return { kind: "set", items: [] };
    }
    const rawParts = inner.split(",").map((x) => x.trim()).filter(Boolean);
    const items = [];
    for (const part of rawParts) {
      const num = parseNumericValue(part);
      if (num !== null && Number.isFinite(num)) {
        if (!items.some((x) => x.type === "num" && numericEqual(x.value, num))) {
          items.push({ type: "num", value: num });
        }
      } else {
        const cleanStr = normalizeLatexExpression(part).replace(/\s+/g, "");
        if (!items.some((x) => x.type === "str" && x.value === cleanStr)) {
          items.push({ type: "str", value: cleanStr });
        }
      }
    }
    items.sort((a, b) => {
      if (a.type !== b.type) return a.type.localeCompare(b.type);
      if (a.type === "num") return a.value - b.value;
      return a.value.localeCompare(b.value);
    });
    return { kind: "set", items };
  }

  // Check interval or union of intervals: (...) U [...]
  if (/^[(\[]/.test(s) && /[)\]]$/.test(s)) {
    const parts = s.split(/\s*(?:\\cup|\bU\b|\bor\b)\s*/i).map((p) => p.trim()).filter(Boolean);
    const segments = [];
    for (const part of parts) {
      const seg = parseSingleIntervalSegment(part);
      if (!seg) return null;
      segments.push(seg);
    }
    if (segments.length > 0) {
      return { kind: "interval", segments: canonicalizeIntervals(segments) };
    }
  }

  return null;
}

export function setOrIntervalEqual(parsedA, parsedB) {
  if (!parsedA || !parsedB || parsedA.kind !== parsedB.kind) return false;
  if (parsedA.kind === "set") {
    if (parsedA.items.length !== parsedB.items.length) return false;
    for (let i = 0; i < parsedA.items.length; i++) {
      const a = parsedA.items[i];
      const b = parsedB.items[i];
      if (a.type !== b.type) return false;
      if (a.type === "num" && !numericEqual(a.value, b.value)) return false;
      if (a.type === "str" && a.value !== b.value) return false;
    }
    return true;
  }
  if (parsedA.kind === "interval") {
    if (parsedA.segments.length !== parsedB.segments.length) return false;
    for (let i = 0; i < parsedA.segments.length; i++) {
      const sa = parsedA.segments[i];
      const sb = parsedB.segments[i];
      if (sa.leftOpen !== sb.leftOpen || sa.rightOpen !== sb.rightOpen) return false;
      if (!numericEqual(sa.left, sb.left) || !numericEqual(sa.right, sb.right)) return false;
    }
    return true;
  }
  return false;
}

function normalizeSymbolicCompare(raw) {
  return normalizeLatexExpression(raw)
    .replace(/\s+/g, "")
    .replace(/^\{(.*)\}$/, "$1")
    .toLowerCase();
}

export function gradeAnswer(spec, userInput, lang = "zh") {
  const inputRaw = String(userInput ?? "").trim();
  const expectedRaw = String(spec?.expected_answer ?? spec?.expected ?? "").trim();
  const answerType = String(spec?.answer_type ?? (spec?.options && Object.keys(spec.options).length > 0 ? "choice" : "numeric")).toLowerCase();
  const unitSuffix = String(spec?.unit_suffix ?? "");
  const options = spec?.options && typeof spec.options === "object" ? spec.options : {};
  const miscFeedback = spec?.misconception_feedback && typeof spec.misconception_feedback === "object" ? spec.misconception_feedback : {};
  const distractorCodes = spec?.distractor_misconceptions && typeof spec.distractor_misconceptions === "object" ? spec.distractor_misconceptions : {};

  if (!inputRaw) {
    return {
      correct: false,
      empty: true,
      kind: answerType,
      misconceptionCode: "",
      feedbackZh: "请先输入或选择一个答案再提交。",
      feedbackEn: "Please enter or select an answer before checking.",
      bridgeZh: "",
      bridgeEn: "",
    };
  }

  // 1. MCQ grading
  if (answerType === "choice" && Object.keys(options).length > 0) {
    const upperInput = inputRaw.toUpperCase();
    let selectedKey = upperInput in options ? upperInput : "";
    if (!selectedKey) {
      const normIn = normalizeSymbolicCompare(inputRaw);
      for (const [k, v] of Object.entries(options)) {
        if (normalizeSymbolicCompare(v) === normIn) {
          selectedKey = k;
          break;
        }
      }
    }
    const expectedUpper = expectedRaw.toUpperCase();
    const expectedKey = expectedUpper in options ? expectedUpper : (() => {
      const normExp = normalizeSymbolicCompare(expectedRaw);
      for (const [k, v] of Object.entries(options)) {
        if (normalizeSymbolicCompare(v) === normExp) return k;
      }
      return expectedRaw;
    })();

    const isCorrect = selectedKey !== "" && selectedKey === expectedKey;
    if (isCorrect) {
      return {
        correct: true,
        empty: false,
        kind: "choice",
        selectedKey,
        misconceptionCode: "",
        feedbackZh: "回答正确！继续下一步或查看思路拆解。",
        feedbackEn: "Correct! Proceed to the next step or review the intuition.",
        bridgeZh: "",
        bridgeEn: "",
      };
    }

    const fb = miscFeedback[selectedKey] || {};
    const mcode = fb.code || distractorCodes[selectedKey] || "";
    return {
      correct: false,
      empty: false,
      kind: "choice",
      selectedKey,
      misconceptionCode: mcode,
      feedbackZh: fb.reason_zh || fb.tag_zh || "该选项存在常见思路偏差，请再核对条件或查看提示。",
      feedbackEn: fb.reason_en || fb.tag_en || "This option reflects a common misconception. Check the conditions or open a hint.",
      bridgeZh: fb.bridge_zh || "",
      bridgeEn: fb.bridge_en || "",
    };
  }

  // 2. Canonical Set / Interval grading
  const expectedSetInt = parseCanonicalSetOrInterval(expectedRaw);
  const inputSetInt = parseCanonicalSetOrInterval(inputRaw);
  if (expectedSetInt !== null) {
    const isCorrect = inputSetInt !== null && setOrIntervalEqual(expectedSetInt, inputSetInt);
    return {
      correct: isCorrect,
      empty: false,
      kind: expectedSetInt.kind,
      misconceptionCode: "",
      feedbackZh: isCorrect
        ? "集合/区间表示完全正确！"
        : "集合或区间端点、开闭括号或元素尚不匹配，请检查是否遗漏端点或开闭符号。",
      feedbackEn: isCorrect
        ? "Exact canonical set/interval match!"
        : "Set elements or interval endpoints/brackets do not match yet. Check open vs closed bounds.",
      bridgeZh: "",
      bridgeEn: "",
    };
  }

  // 3. Numeric tolerance grading (fractions, sci notation, constants)
  const expectedNum = parseNumericValue(expectedRaw, unitSuffix);
  const inputNum = parseNumericValue(inputRaw, unitSuffix);
  if (expectedNum !== null && inputNum !== null) {
    const isCorrect = numericEqual(expectedNum, inputNum);
    if (isCorrect) {
      return {
        correct: true,
        empty: false,
        kind: "numeric",
        misconceptionCode: "",
        feedbackZh: "数值结果在允许误差内，回答正确！",
        feedbackEn: "Numeric result is within tolerance — correct!",
        bridgeZh: "",
        bridgeEn: "",
      };
    }
    // Check if input matches any known numeric distractor for targeted misconception feedback
    for (const [dValStr, fb] of Object.entries(miscFeedback)) {
      const dNum = parseNumericValue(dValStr, unitSuffix);
      if (dNum !== null && numericEqual(dNum, inputNum)) {
        return {
          correct: false,
          empty: false,
          kind: "numeric",
          misconceptionCode: fb.code || "",
          feedbackZh: fb.reason_zh || fb.tag_zh || "结果与常见错解一致，请核对符号或系数。",
          feedbackEn: fb.reason_en || fb.tag_en || "This value matches a common pitfall. Double-check signs or factors.",
          bridgeZh: fb.bridge_zh || "",
          bridgeEn: fb.bridge_en || "",
        };
      }
    }
    return {
      correct: false,
      empty: false,
      kind: "numeric",
      misconceptionCode: "",
      feedbackZh: "数值尚不匹配，可尝试分数（如 3/4）、科学计数法（如 1.5e-3）或常数（如 2\\pi），也可先看提示。",
      feedbackEn: "Numeric value does not match yet. Fractions (3/4), scientific notation (1.5e-3), and constants (2\\pi) are supported.",
      bridgeZh: "",
      bridgeEn: "",
    };
  }

  // 4. Normalized symbolic / text comparison
  const normExpected = normalizeSymbolicCompare(expectedRaw);
  const normInput = normalizeSymbolicCompare(inputRaw);
  const isSymCorrect = normExpected !== "" && normInput === normExpected;
  return {
    correct: isSymCorrect,
    empty: false,
    kind: "symbolic",
    misconceptionCode: "",
    feedbackZh: isSymCorrect
      ? "表达式正确！"
      : (lang === "zh" ? "表达式形式或数值与目标尚有差异，请核对符号与括号后重试。" : "Expression does not match yet; check signs and notation."),
    feedbackEn: isSymCorrect
      ? "Expression matches!"
      : "Expression does not match yet; check signs, coefficients, and notation.",
    bridgeZh: "",
    bridgeEn: "",
  };
}

export function gradeStep(step, userInput, lang = "zh") {
  const res = gradeAnswer(step, userInput, lang);
  if (!res.correct && !res.empty && step?.hints?.length) {
    const h0 = step.hints[0];
    res.hintZh = h0.prompt_zh || "";
    res.hintEn = h0.prompt_en || "";
  }
  return res;
}
