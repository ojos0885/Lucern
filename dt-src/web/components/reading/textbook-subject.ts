import type { StemSubjectCatalogItem } from "@/features/pedagogy/data/stem-atlas-catalog";
import type { TextbookKcLinkResponse } from "@/lib/learning-api";

const aliases: Partial<Record<StemSubjectCatalogItem["subjectId"], RegExp>> = {
  u_calc: /高数(?!学)|微积分|高等数学|\bcalculus\b/i,
  u_linalg: /线性代数|线代|\blinear[ _-]+algebra\b/i,
  u_prob: /概率论|数理统计|\bprobability\b/i,
};

type PageLink = Pick<TextbookKcLinkResponse, "subject_id" | "locator_from" | "locator_to">;

/** Never guess the school level from a word like "physics" alone. */
export function textbookSubject(
  subjects: readonly StemSubjectCatalogItem[],
  links: readonly PageLink[],
  page: number,
  title: string,
  focus: string,
): string {
  const known = (id: string) => subjects.some((s) => s.subjectId === id);
  const attached = links.filter((l) => known(l.subject_id));
  const onPage = attached.find((l) => l.locator_from <= page && page <= l.locator_to);
  if (onPage) return onPage.subject_id;
  if (attached.length && attached.every((l) => l.subject_id === attached[0].subject_id)) {
    return attached[0].subject_id;
  }
  const normalized = title.replace(/[_-]+/g, " ").toLowerCase();
  const matches = subjects.filter((s) =>
    s.nameZh.split("/").some((name) => normalized.includes(name)) ||
    normalized.includes(s.nameEn.toLowerCase()) ||
    aliases[s.subjectId]?.test(normalized),
  );
  if (matches.length === 1) return matches[0].subjectId;
  return known(focus) ? focus : "";
}
