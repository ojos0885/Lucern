import { stripMathDelimitersToPlainText } from "@/lib/math-plain-text";

// Remove only whole coaching requests at the edge. Keep mathematical
// constraints ("不要用洛必达法则") and all interior clauses verbatim.
const coachingClause = /^(?:(?:请|麻烦)?(?:帮我|帮忙|给我|陪我|带我)?(?:先|只)?(?:拆(?:一下|解)?(?:这道)?题|(?:给我|给出|给|讲)?(?:第一步|一点|一个)?(?:思路|提示|引导)|讲一下第一步)|(?:请)?(?:先)?(?:不要|别|不用)(?:直接)?(?:告诉我|给我|给出|给|说出|公布)?(?:最终|最后的?)?(?:答案|结果)|(?:please\s+)?(?:(?:give me |show me )?(?:only |just )?(?:a hint|the first step)(?: only)?|(?:do not|don't|don’t) (?:give|show|reveal)(?: me)? (?:the )?(?:final )?answer))$/iu;

export function lectureQuestionStem(raw?: string | null): string {
  const parts = (raw ?? "").trim().split(/(?<=[，。！？；,;!?\n])|(?<=\.)(?=\s)/u);
  const coaching = (s: string) =>
    coachingClause.test(s.trim().replace(/[，。！？；,;.!?]+$/u, "").trim());
  while (parts.length && coaching(parts.at(-1)!)) parts.pop();
  while (parts.length && coaching(parts[0])) parts.shift();
  return parts.join("").trim().replace(/[，；,;]$/u, "").trim();
}

/** A display-only title. Never cut a formula or use the summary as the exercise. */
export function lectureHeading(title?: string | null, question?: string | null): string {
  const cleanTitle = lectureQuestionStem(title);
  const source = cleanTitle || lectureQuestionStem(question);
  if (!cleanTitle && /[\\$]/.test(source)) return "";
  return stripMathDelimitersToPlainText(source);
}
