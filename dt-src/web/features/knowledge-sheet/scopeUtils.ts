import type { OutlineRow } from "@/lib/reading-api";
import type { KnowledgeSheetScopeMode } from "./types";

export const LARGE_TEXTBOOK_FOCUS_THRESHOLD = 30;

const EXPLICIT_BODY_CHAPTER_RE =
  /^(?:第\s*(?:[1-9]\d*|[一二三四五六七八九十百千]+)\s*[章篇讲单元课回节]|(?:chapter|unit|part|lecture|lesson|module)\s+(?:[1-9]\d*|[ivx]+)(?:\b|[.:：])|[1-9]\d*(?:\.\d+)*\s+)/i;

const ZERO_CHAPTER_PREFIX_RE =
  /^(?:第\s*0\s*[章篇讲单元课回节]|(?:chapter|unit|part|lecture|lesson|module)\s+0(?:\b|[.:：]))[\s:：·\-—]*/i;

const TRAILING_PAREN_NOTE_RE = /(?:\s*[（(][^()（）]{1,24}[）)]|\s+\d+\s*\/\s*\d+)+$/;
const LEADING_DECOR_RE = /^[\s·•\-—_*#0-9.、]+/;

const ZH_FRONT_MATTER_EXACT_RE =
  /^(?:第[一二三四五六七八九十\d]+版|再版|新版|中文版|原版|译者|作者|编者|出版|本书|名家推荐|专家推荐|推荐|编辑|总|自|代)?(?:前言|序言|序|自序|译者序|再版序|编者按|致谢|鸣谢|谢辞|献辞|凡例)(?:[一二三四五六七八九十\d]+|[：:·\-—\s].*)?$/;
const ZH_TOC_EXACT_RE = /^(?:总|简明|详细|全书)?目录$/;
const ZH_FRONT_MATTER_PHRASE_RE =
  /(?:使用说明|使用指南|阅读指南|阅读说明|阅读路线|阅读建议|复习路线|备考指南|卷种说明|致读者|写给读者|给读者的话|出版者的话|编辑推荐|体例说明|编写说明|出版说明|版权页|版权声明|图书在版编目|作者简介|内容简介|内容提要|符号表|符号说明|常用符号|符号约定|符号与记号|记号表|记号说明|记号约定|记号与符号|缩略语|缩写表|封面|扉页|勘误表)/;

const EN_FRONT_MATTER_EXACT_RE =
  /^(?:(?:[ivxlcdm]+|0(?:\.\d+)*)\.?\s+)?(?:(?:(?:author'?s|translator'?s|editor'?s|publisher'?s|first|second|third|fourth|fifth|\d+(?:st|nd|rd|th)|new|revised)\s+(?:edition\s+)?)?(?:preface(?:\b.*)?|foreword(?:\b.*)?|prologue(?:\b.*)?)|acknowledg?ments?(?:\b.*)?|(?:brief\s+|detailed\s+|short\s+)?table\s+of\s+contents|(?:brief\s+|detailed\s+)?contents|(?:list\s+of\s+|common\s+|mathematical\s+|summary\s+of\s+|glossary\s+of\s+|table\s+of\s+)?(?:notations?|symbols|abbreviations|nomenclature)(?:\s+(?:and|&)\s+(?:notations?|symbols|abbreviations|conventions))?|list\s+of\s+(?:figures|tables)(?:\s+(?:and|&)\s+(?:figures|tables))?|copyright(?:\s+page|\s+notice)?|title\s+page|cover(?:\s+page)?|dedication|about\s+the\s+authors?|how\s+to\s+(?:use|read)\s+this\s+(?:book|guide|manual)(?:\b.*)?|reading\s+(?:guide|roadmap|plan)(?:\b.*)?|study\s+guide|conventions|front\s*matter|errata)$/i;

const FRONT_MATTER_SEP_RE =
  /\s*(?:[·•:：—–|]|\s+\/\s*|\s*\/\s+|\s+-\s*|\s*-\s+|(?<![A-Za-z])-(?![A-Za-z]))\s*/;
const FRONT_MATTER_CONJ_RE =
  /\s*(?:,\s*(?:(?:and|&)\s+)?|\s+(?:and|&)\s+|\s*&\s*|(?<!\d)\/(?!\d)|与|和|及|、)\s*/i;

export interface ClassifiedOutlineChapter {
  nodeId: string;
  index: number;
  title: string;
  level: number;
  locator: number;
  endLocator: number;
  isFrontMatter: boolean;
}

function isFrontMatterAtom(seg: string): boolean {
  const cleaned = seg
    .replace(TRAILING_PAREN_NOTE_RE, "")
    .trim()
    .replace(/^[·•\-*#\s]+|[·•\-*#\s]+$/g, "");
  if (!cleaned) return false;
  if (EXPLICIT_BODY_CHAPTER_RE.test(cleaned)) return false;

  const candidateEn = cleaned.replace(ZERO_CHAPTER_PREFIX_RE, "").trim() || cleaned;
  const compact = candidateEn.replace(/(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])/g, "");
  const compactNoZero = /^0(?:\.\d+)*\b/.test(compact)
    ? compact.replace(LEADING_DECOR_RE, "")
    : compact;

  if (
    ZH_FRONT_MATTER_EXACT_RE.test(compact) ||
    ZH_FRONT_MATTER_EXACT_RE.test(compactNoZero) ||
    ZH_TOC_EXACT_RE.test(compact) ||
    ZH_TOC_EXACT_RE.test(compactNoZero) ||
    ZH_FRONT_MATTER_PHRASE_RE.test(compact)
  ) {
    return true;
  }
  return EN_FRONT_MATTER_EXACT_RE.test(candidateEn);
}

function isFrontMatterSegment(seg: string): boolean {
  if (isFrontMatterAtom(seg)) return true;
  const parts = seg
    .split(FRONT_MATTER_CONJ_RE)
    .map((p) => p.trim())
    .filter(Boolean);
  return parts.length >= 2 && parts.every((part) => isFrontMatterAtom(part));
}

export function isFrontMatterTitle(title: string): boolean {
  const raw = String(title || "").trim();
  if (!raw) return false;
  const cleaned = raw
    .replace(TRAILING_PAREN_NOTE_RE, "")
    .trim()
    .replace(/^[·•\-*#\s]+|[·•\-*#\s]+$/g, "");
  if (!cleaned) return false;
  if (EXPLICIT_BODY_CHAPTER_RE.test(cleaned)) return false;

  const segments = cleaned
    .split(FRONT_MATTER_SEP_RE)
    .map((s) => s.trim())
    .filter(Boolean);
  if (segments.some((seg) => EXPLICIT_BODY_CHAPTER_RE.test(seg))) return false;
  if (isFrontMatterSegment(cleaned)) return true;
  if (segments.length >= 2 && segments.slice(1).some((seg) => isFrontMatterSegment(seg))) {
    return true;
  }
  return false;
}

export function classifyOutlineForScope(
  outline: readonly OutlineRow[],
  unitCount: number,
): ClassifiedOutlineChapter[] {
  const uMax = Math.max(1, Math.floor(unitCount || 1));
  const entries: ClassifiedOutlineChapter[] = [];
  let fmAncestorLevel: number | null = null;

  for (let idx = 0; idx < outline.length; idx += 1) {
    const row = outline[idx];
    const title = String(row?.title || `Section ${idx + 1}`).trim().slice(0, 120);
    const level = Math.max(1, Math.min(4, Math.floor(Number(row?.level) || 1)));
    const locator = Math.max(1, Math.min(uMax, Math.floor(Number(row?.locator) || 1)));

    let isFm = false;
    if (fmAncestorLevel !== null && level > fmAncestorLevel) {
      isFm = true;
    } else {
      fmAncestorLevel = null;
      isFm = isFrontMatterTitle(title);
      if (isFm) {
        fmAncestorLevel = level;
      }
    }

    entries.push({
      nodeId: `toc_${idx + 1}`,
      index: idx,
      title,
      level,
      locator,
      endLocator: uMax,
      isFrontMatter: isFm,
    });
  }

  for (let i = 0; i < entries.length; i += 1) {
    const curLevel = entries[i].level;
    const curLoc = entries[i].locator;
    let endLoc = uMax;
    for (let j = i + 1; j < entries.length; j += 1) {
      if (entries[j].level <= curLevel) {
        const nxtLoc = entries[j].locator;
        endLoc = Math.max(curLoc, Math.min(uMax, nxtLoc > curLoc ? nxtLoc - 1 : curLoc));
        break;
      }
    }
    entries[i].endLocator = endLoc;
  }

  return entries;
}

function unwrapDocumentRootOutline(
  classified: readonly ClassifiedOutlineChapter[],
): readonly ClassifiedOutlineChapter[] {
  let cur = classified;
  while (cur.length >= 3) {
    const minLevel = Math.min(...cur.map((entry) => entry.level));
    const topAll = cur.filter((entry) => entry.level === minLevel);
    if (
      topAll.length === 1 &&
      !topAll[0].isFrontMatter &&
      !EXPLICIT_BODY_CHAPTER_RE.test(topAll[0].title.trim())
    ) {
      const deeper = cur.filter((entry) => entry.level > minLevel);
      if (deeper.length >= 2) {
        cur = deeper;
        continue;
      }
    }
    break;
  }
  return cur;
}

export function getSelectableChapters(
  classified: readonly ClassifiedOutlineChapter[],
  includeFrontMatter: boolean,
): ClassifiedOutlineChapter[] {
  const effective = unwrapDocumentRootOutline(classified);
  const rawFiltered = includeFrontMatter
    ? effective
    : effective.filter((entry) => !entry.isFrontMatter);
  const filtered = includeFrontMatter
    ? rawFiltered
    : unwrapDocumentRootOutline(rawFiltered);
  if (filtered.length === 0) return [];
  const minLevel = Math.min(...filtered.map((entry) => entry.level));
  const top = filtered.filter((entry) => entry.level === minLevel);
  return top.length > 0 ? top : [...filtered];
}

export function findCurrentBodyChapter(
  classified: readonly ClassifiedOutlineChapter[],
  currentLocator?: number,
): ClassifiedOutlineChapter | null {
  const bodyChapters = getSelectableChapters(classified, false);
  if (bodyChapters.length === 0) return null;
  if (typeof currentLocator !== "number" || !Number.isFinite(currentLocator) || currentLocator < 1) {
    return bodyChapters[0];
  }
  const loc = Math.floor(currentLocator);
  const firstBodyLoc = bodyChapters[0].locator;
  if (loc < firstBodyLoc) {
    return bodyChapters[0];
  }
  let matched = bodyChapters[0];
  for (const chapter of bodyChapters) {
    if (loc >= chapter.locator && loc <= chapter.endLocator) {
      return chapter;
    }
    if (chapter.locator <= loc) {
      matched = chapter;
    }
  }
  return matched;
}

export function resolveDefaultScopeMode(
  unitCount: number,
  currentLocator?: number,
  bodyChapterCount = 0,
): KnowledgeSheetScopeMode {
  const hasLocator =
    typeof currentLocator === "number" && Number.isFinite(currentLocator) && currentLocator >= 1;
  if (hasLocator && (unitCount > LARGE_TEXTBOOK_FOCUS_THRESHOLD || bodyChapterCount >= 2)) {
    return "current_chapter";
  }
  return "full";
}
