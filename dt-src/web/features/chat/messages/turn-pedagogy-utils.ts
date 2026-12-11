const _MATH_OR_CODE_RE =
  /(?:\$[^$]+\$|\\(?:int|frac|sum|lim|sqrt|begin)|∫|```|^\s*(?:def|class|function)\s+\w+)/m;
const _SOLVE_VERB_RE =
  /(?:求解|求导|计算.*(?:值|积分|导数|极限|特征值|行列式)|化简|证明|\bsolve\b|\bevaluate\b|\bdifferentiate\b|\bimplement\b)/i;
const _CONCEPT_QUERY_RE =
  /(?:什么是|何为|何谓|怎么理解|直观理解|为什么|原理|区别|本质|定义|概念|含义|\bwhat\s+(?:is|are)\b|\bwhy\b|\bexplain\b|\bdefine\b)/i;
const _TEACHING_STRUCTURE_RE =
  /(?:^#{1,4}\s+|^\s*(?:\d+[.)、]|[-*])\s+|步骤\s*\d|Step\s*\d|因为|因此|定理|性质|\[p\.\d+\]|\[原文\])/m;

export function shouldShowTurnPedagogyBar(
  userPrompt?: string,
  assistantAnswer?: string,
): boolean {
  const ans = (assistantAnswer || "").trim();
  if (!ans) return false;
  const combined = `${userPrompt || ""}\n${ans}`;
  if (_MATH_OR_CODE_RE.test(combined) || _SOLVE_VERB_RE.test(userPrompt || "")) {
    return ans.length >= 10;
  }
  if (_CONCEPT_QUERY_RE.test(userPrompt || "") && ans.length >= 40) {
    return true;
  }
  if (ans.length >= 110) return true;
  if (ans.length >= 60 && _TEACHING_STRUCTURE_RE.test(ans)) return true;
  return false;
}

export function isProblemOrCodeExplanation(
  userPrompt?: string,
  assistantAnswer?: string,
): boolean {
  const combined = `${userPrompt || ""}\n${assistantAnswer || ""}`;
  return _MATH_OR_CODE_RE.test(combined) || _SOLVE_VERB_RE.test(userPrompt || "");
}
