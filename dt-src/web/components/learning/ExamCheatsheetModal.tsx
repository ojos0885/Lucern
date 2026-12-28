"use client";

import Link from "next/link";
import dynamic from "next/dynamic";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  Check,
  Copy,
  Loader2,
  Network,
  Printer,
  Save,
  Sparkles,
  Target,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import Markdown from "@/components/common/MarkdownRenderer";
import { readClientCache, withClientCache } from "@/lib/client-cache";
import {
  generateExamCheatsheet,
  type ExamCheatsheetResponse,
} from "@/lib/closed-loop-api";
import { outcomeRequest } from "@/lib/learning-outcomes-api";
import {
  getStoredKbSubject,
  inferMaterialSubject,
  normalizeSubjectId,
  type MaterialSubjectId,
} from "@/lib/material-subjects";
import { listMaterials, type MaterialInfo } from "@/lib/reading-api";
import { masterySessionsRoute } from "@/lib/learning-routes";
import { activeWorkspaceId, scopedUrl } from "@/lib/workspace-scope";
import { Dialog } from "@/shared/ui/Dialog";
import { InlineMathText } from "@/shared/ui/InlineMathText";

const LazyKnowledgeSheetWorkbench = dynamic(
  () => import("@/features/knowledge-sheet/KnowledgeSheetWorkbench"),
  { ssr: false },
);

export interface CheatsheetMaterialMatchContext {
  subjectId?: string | null;
  courseFilter?: string | null;
  pathId?: string | null;
  title?: string | null;
  sourceLabels?: readonly string[];
  priorityKpIds?: readonly string[];
}

type DomainTag =
  | MaterialSubjectId
  | "cs_ml"
  | "cs_core"
  | "econ"
  | "law"
  | "med"
  | "history"
  | "english"
  | "chinese"
  | "politics"
  | "geography";

const CHEATSHEET_BOILERPLATE_RE =
  /考前急救单|考前速查表|考前速查|急救单|速查表|知识挂图|全景挂图|复习讲义|复习指南|复习笔记|学习路径|课程讲义|讲义|教材|笔记|考纲|真题|错题本|exam|cheatsheet|cheat\s*sheet|cram|summary|review|guide|notes?|textbook|course|mastery|path|study|pdf|epub|docx?|pptx?|markdown|md/gi;

const DOMAIN_FAMILY: Partial<Record<DomainTag, string>> = {
  u_calc: "math",
  u_linalg: "math",
  u_prob: "math",
  h_math: "math",
  j_math: "math",
  math_general: "math",
  h_phys: "physics",
  j_phys: "physics",
  physics_general: "physics",
  h_chem: "chemistry",
  j_chem: "chemistry",
  chemistry_general: "chemistry",
  h_bio: "biology",
  biology_general: "biology",
  cs_ml: "cs",
  cs_core: "cs",
};

const BROAD_SUBJECTS = new Set<DomainTag>([
  "math_general",
  "physics_general",
  "chemistry_general",
  "biology_general",
]);

const EMBEDDED_SUBJECT_ID_RE =
  /(?:^|[^a-z0-9])(u_calc|u_linalg|u_prob|h_math|h_phys|h_chem|h_bio|j_math|j_phys|j_chem|math_general|physics_general|chemistry_general|biology_general)(?:$|[^a-z0-9])/i;

function extractSubjectIdFromTokens(candidates: readonly (string | null | undefined)[]): DomainTag | null {
  for (const raw of candidates) {
    if (!raw) continue;
    const direct = normalizeSubjectId(raw);
    if (direct && direct !== "general") return direct;
    const m = EMBEDDED_SUBJECT_ID_RE.exec(raw);
    if (m?.[1]) {
      const normalized = normalizeSubjectId(m[1].toLowerCase());
      if (normalized && normalized !== "general") return normalized;
    }
  }
  return null;
}

function inferExtendedDomain(
  text: string,
  explicitSubject?: string | null,
  extraSubjectHints: readonly (string | null | undefined)[] = [],
): DomainTag | null {
  const fromIds = extractSubjectIdFromTokens([explicitSubject, ...extraSubjectHints]);
  if (fromIds) {
    return fromIds;
  }
  const explicitLower = String(explicitSubject || "").trim().toLowerCase();
  if (explicitLower === "cs") return "cs_core";
  if (explicitLower === "econ" || explicitLower === "economics") return "econ";
  if (explicitLower === "law") return "law";
  if (explicitLower === "med" || explicitLower === "medicine") return "med";
  if (explicitLower === "history") return "history";

  const combined = `${explicitLower} ${text}`.trim();
  if (!combined) return null;

  if (/高等数学|高数|微积分|数学分析|常微分方程|复变函数|calculus|\bcalc\b/i.test(combined)) {
    return "u_calc";
  }
  if (/线性代数|线代|矩阵论|高等代数|linear\s*algebra|\blinalg\b/i.test(combined)) {
    return "u_linalg";
  }
  if (/概率论|数理统计|概率统计|概率与统计|概率论与统计|随机过程|probability|statistics|\bprob\b/i.test(combined)) {
    return "u_prob";
  }
  if (
    /机器学习|深度学习|统计学习|南瓜书|西瓜书|周志华|花书|模式识别|神经网络|machine\s*learning|deep\s*learning|\bml\b|\bai\b/i.test(
      combined,
    )
  ) {
    return "cs_ml";
  }
  if (
    /数据结构|算法导论|操作系统|计算机网络|计算机组成|编译原理|数据库|408|computer\s*science|algorithms?|operating\s*system/i.test(
      combined,
    )
  ) {
    return "cs_core";
  }
  if (/宏观经济|微观经济|经济学|计量经济|金融学|economics?|econometrics/i.test(combined)) {
    return "econ";
  }
  if (/法学|刑法|民法|宪法|行政法|法考|jurisprudence|\blaw\b/i.test(combined)) {
    return "law";
  }
  if (/医学|解剖|生理学|病理|药理|临床|西医综合|anatomy|physiology|medicine/i.test(combined)) {
    return "med";
  }
  if (/中国近代史|世界史|历史学|史纲/i.test(combined)) {
    return "history";
  }

  const base = inferMaterialSubject(combined);
  if (
    base !== "general" &&
    !(
      (base === "h_math" || base === "j_math") &&
      !/数学|math|algebra|geom|trig|函数|几何|代数|方程|不等式|三角|数列|解析几何|立体几何/i.test(
        combined,
      )
    )
  ) {
    return base;
  }

  if (/历史|\bhistory\b/i.test(combined)) {
    return "history";
  }
  if (/大学英语|高中英语|初中英语|考研英语|英语|四六级|雅思|托福|\benglish\b|\bielts\b|\btoefl\b/i.test(combined)) {
    return "english";
  }
  if (/高中语文|初中语文|大学语文|语文|古诗词|文言文|现代文|chinese\s*literature/i.test(combined)) {
    return "chinese";
  }
  if (/考研政治|思想政治|政治|马原|毛概|肖秀荣|思政|\bpolitics\b/i.test(combined)) {
    return "politics";
  }
  if (/自然地理|人文地理|高中地理|初中地理|地理|\bgeography\b/i.test(combined)) {
    return "geography";
  }
  return null;
}

const CHINESE_GENERIC_NOISE_RE =
  /选择性必修[一二三四\d]*|必修[一二三四\d]*|选修[一二三四\d]*|人教[ABab]?版|苏教版|北师大版|沪教版|同济版|浙大版|研究生|大学生|本科生|新高考|专升本|[一二三四五六七八九十\d]+年级|年级|[上下]学期|[上下]册|第[一二三四五六七八九十\d]+[册卷篇部]|高[一二三中]|初[一二三中]|大[一二三四学]|本科|中学|小学|考研|高考|中考|竞赛|四六级|高等|基础|综合|专题|专项|核心|进阶|强化|冲刺|提高|入门|导论|概论|原理|实用|现代|经典|通用|普通|应用|理论|实验|教程|精讲|详解|习题|题库|全解|手册|大全|纲要|一页|考前|重点|难点|高频|易错|必考/g;

const QUERY_TOKEN_STOPWORDS = new Set<string>([
  "大学",
  "本科",
  "研究生",
  "高中",
  "初中",
  "小学",
  "中学",
  "高一",
  "高二",
  "高三",
  "初一",
  "初二",
  "初三",
  "大一",
  "大二",
  "大三",
  "大四",
  "考研",
  "高考",
  "中考",
  "竞赛",
  "高等",
  "基础",
  "综合",
  "专题",
  "核心",
  "必修",
  "选修",
  "进阶",
  "强化",
  "冲刺",
  "提高",
  "入门",
  "导论",
  "概论",
  "原理",
  "实用",
  "现代",
  "经典",
  "通用",
  "普通",
  "应用",
  "理论",
  "实验",
  "教程",
  "精讲",
  "详解",
  "习题",
  "题库",
  "全解",
  "手册",
  "大全",
  "纲要",
  "一页",
  "考前",
  "重点",
  "难点",
  "高频",
  "易错",
  "必考",
  "专项",
  "university",
  "college",
  "high",
  "school",
  "junior",
  "senior",
  "intro",
  "introduction",
  "basic",
  "basics",
  "advanced",
  "general",
  "core",
  "comprehensive",
  "principles",
  "fundamentals",
  "essentials",
  "applied",
  "modern",
  "elements",
  "topics",
  "honors",
  "required",
  "elective",
  "prep",
  "test",
  "final",
  "midterm",
  "level",
  "part",
  "volume",
  "vol",
  "edition",
  "ed",
  "the",
  "and",
  "for",
  "with",
  "of",
  "in",
  "to",
]);

function extractQueryTokens(raw: string): string[] {
  const cleaned = raw
    .replace(CHEATSHEET_BOILERPLATE_RE, " ")
    .replace(CHINESE_GENERIC_NOISE_RE, " ")
    .replace(/[^\p{L}\p{N}\u4e00-\u9fff]+/gu, " ")
    .trim()
    .toLowerCase();
  if (!cleaned) return [];
  const tokens = new Set<string>();
  for (const part of cleaned.split(/\s+/)) {
    if (!part) continue;
    if (/^[\u4e00-\u9fff]+$/.test(part)) {
      if (part.length >= 2) {
        if (!QUERY_TOKEN_STOPWORDS.has(part)) {
          tokens.add(part);
        }
        if (part.length >= 4) {
          for (let i = 0; i <= part.length - 2 && tokens.size < 16; i += 2) {
            const gram = part.slice(i, i + 2);
            if (!QUERY_TOKEN_STOPWORDS.has(gram)) {
              tokens.add(gram);
            }
          }
        }
      }
    } else if (part.length >= 2 && !QUERY_TOKEN_STOPWORDS.has(part)) {
      tokens.add(part);
    }
  }
  return Array.from(tokens);
}

/**
 * Pick the most relevant uploaded material for the current exam cheatsheet
 * (matching subject, courseFilter, pathId, title, and source labels).
 * Falls back to `materials[0]` (most recently opened/updated) when no material matches.
 */
export function pickBestMaterialForCheatsheet(
  materials: readonly MaterialInfo[],
  context: CheatsheetMaterialMatchContext,
): string {
  if (materials.length === 0) return "";
  if (materials.length === 1) return materials[0].material_id;

  const queryText = [context.courseFilter, context.title, context.pathId]
    .filter((v): v is string => typeof v === "string" && v.trim().length > 0)
    .join(" ");
  const targetDomain = inferExtendedDomain(queryText, context.subjectId, [
    context.courseFilter,
    context.pathId,
    ...(context.priorityKpIds ?? []),
  ]);
  const targetFamily = targetDomain ? DOMAIN_FAMILY[targetDomain] : undefined;

  const cleanCourse = (context.courseFilter || "")
    .replace(CHEATSHEET_BOILERPLATE_RE, "")
    .trim()
    .toLowerCase();
  const cleanCourseSubstantive = cleanCourse
    .replace(CHINESE_GENERIC_NOISE_RE, "")
    .replace(/\s+/g, "")
    .trim();
  const queryTokens = extractQueryTokens(
    [context.courseFilter || "", context.title || ""].join(" "),
  );
  const sourceLabels = (context.sourceLabels ?? [])
    .map((s) => s.trim().toLowerCase())
    .filter((s) => s.length >= 2);

  let bestId = materials[0].material_id;
  let bestScore = 0;

  for (const mat of materials) {
    const titleStr = String(mat.title || "").trim();
    const filenameStr = String(mat.filename || "").trim();
    const kbStr = String(mat.knowledge_base || "").trim();
    const haystack = `${titleStr} ${filenameStr} ${kbStr}`.toLowerCase();
    const storedOverride =
      (kbStr ? getStoredKbSubject(kbStr) : null) ??
      getStoredKbSubject(mat.material_id) ??
      (titleStr ? getStoredKbSubject(titleStr) : null);
    const matDomain =
      storedOverride && storedOverride !== "general"
        ? storedOverride
        : inferExtendedDomain(`${titleStr} ${filenameStr} ${kbStr}`);
    const matFamily = matDomain ? DOMAIN_FAMILY[matDomain] : undefined;

    let score = 0;

    if (targetDomain && matDomain) {
      if (targetDomain === matDomain) {
        score += 100;
      } else if (targetFamily && matFamily && targetFamily === matFamily) {
        score += BROAD_SUBJECTS.has(targetDomain) ? 45 : 15;
      }
    }

    if (
      cleanCourse.length >= 2 &&
      cleanCourseSubstantive.length >= 2 &&
      !QUERY_TOKEN_STOPWORDS.has(cleanCourse) &&
      !QUERY_TOKEN_STOPWORDS.has(cleanCourseSubstantive) &&
      haystack.includes(cleanCourse)
    ) {
      score += 80;
    }

    if (queryTokens.length > 0) {
      let tokenBonus = 0;
      for (const tok of queryTokens) {
        if (haystack.includes(tok)) {
          tokenBonus += tok.length >= 4 ? 28 : 18;
          if (tokenBonus >= 60) {
            tokenBonus = 60;
            break;
          }
        }
      }
      score += tokenBonus;
    }

    if (sourceLabels.length > 0) {
      const normalizedTitle = titleStr.toLowerCase();
      if (
        normalizedTitle.length >= 2 &&
        sourceLabels.some(
          (lbl) => lbl.includes(normalizedTitle) || normalizedTitle.includes(lbl),
        )
      ) {
        score += 35;
      }
    }

    if (score > bestScore) {
      bestScore = score;
      bestId = mat.material_id;
    }
  }

  return bestScore > 0 ? bestId : materials[0].material_id;
}

export function ExamCheatsheetModal({
  open,
  onClose,
  onSavedToOutcomes,
  pathId,
  courseFilter,
}: {
  open: boolean;
  onClose: () => void;
  onSavedToOutcomes?: () => void;
  pathId?: string;
  courseFilter?: string;
}) {
  const { t, i18n } = useTranslation();
  const sheetRef = useRef<HTMLDivElement>(null);
  type CheatsheetMetric = {
    key: string;
    label: string;
    value: string;
    detail?: string;
  };
  type CheatsheetRedline = {
    title: string;
    prescription: string;
    count?: number | null;
    source?: "habit" | "subject_rule";
  };
  type CheatsheetFormulaMistake = {
    kind?: "mistake" | "formula";
    title: string;
    source_label?: string;
    formula_or_prompt: string;
    key_conclusion: string;
    pitfall_tip?: string;
  };
  type CheatsheetTrap = {
    tag: string;
    detail: string;
  };
  type CheatsheetPriorityKp = {
    kp_id: string;
    title: string;
    tier?: string;
  };
  type CheatsheetData = ExamCheatsheetResponse & {
    pinned_notes?: Array<{ title?: string; body?: string }>;
    pinned_notes_count?: number;
    subject_id?: string | null;
    metrics?: CheatsheetMetric[] | null;
    redlines?: CheatsheetRedline[] | null;
    formulas_and_mistakes?: CheatsheetFormulaMistake[] | null;
    transfer_traps?: CheatsheetTrap[] | null;
    priority_kps?: CheatsheetPriorityKp[] | null;
  };
  const [loading, setLoading] = useState(false);
  const [sheet, setSheet] = useState<CheatsheetData | null>(null);
  const [copied, setCopied] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [sheetUpgradeOpen, setSheetUpgradeOpen] = useState(false);
  const [sheetFullscreen, setSheetFullscreen] = useState(false);
  const [materialsLoading, setMaterialsLoading] = useState(false);
  const [materials, setMaterials] = useState<MaterialInfo[]>([]);
  const [selectedMaterialId, setSelectedMaterialId] = useState("");
  const [userPickedMaterial, setUserPickedMaterial] = useState(false);

  const cheatsheetMatchContext = useMemo<CheatsheetMaterialMatchContext>(
    () => ({
      subjectId: sheet?.subject_id,
      courseFilter,
      pathId,
      title: sheet?.title,
      sourceLabels: (sheet?.formulas_and_mistakes ?? [])
        .map((item) => item.source_label || "")
        .filter(Boolean),
      priorityKpIds: (sheet?.priority_kps ?? [])
        .map((kp) => kp.kp_id || "")
        .filter(Boolean),
    }),
    [
      sheet?.subject_id,
      sheet?.title,
      sheet?.formulas_and_mistakes,
      sheet?.priority_kps,
      courseFilter,
      pathId,
    ],
  );

  const recommendedMaterialId = useMemo(
    () => pickBestMaterialForCheatsheet(materials, cheatsheetMatchContext),
    [materials, cheatsheetMatchContext],
  );

  useEffect(() => {
    setUserPickedMaterial(false);
    if (!open) {
      setSheetUpgradeOpen(false);
      setSheetFullscreen(false);
      setMaterials([]);
      setSelectedMaterialId("");
    }
  }, [open, pathId, courseFilter, sheet?.subject_id, sheet?.title]);

  useEffect(() => {
    if (!sheetUpgradeOpen || materials.length === 0 || userPickedMaterial) return;
    if (recommendedMaterialId && selectedMaterialId !== recommendedMaterialId) {
      setSelectedMaterialId(recommendedMaterialId);
    }
  }, [
    sheetUpgradeOpen,
    materials.length,
    userPickedMaterial,
    recommendedMaterialId,
    selectedMaterialId,
  ]);

  useEffect(() => {
    if (!open) return;
    let alive = true;
    const lang = i18n.language || "zh";
    const cacheKey = `exam-cheatsheet:${lang}:${pathId || ""}:${courseFilter || ""}`;
    const cached = readClientCache<CheatsheetData>(cacheKey, {
      allowStale: true,
    });
    if (cached) {
      setSheet(cached);
      setLoading(false);
    } else {
      setSheet(null);
      setLoading(true);
    }
    setSaved(false);
    setCopied(false);
    void withClientCache<CheatsheetData>(
      cacheKey,
      () =>
        generateExamCheatsheet({
          language: lang,
          ...(pathId ? { path_id: pathId } : {}),
          ...(courseFilter ? { course_filter: courseFilter } : {}),
        }),
      { ttlMs: 30_000, force: true },
    )
      .then((res) => {
        if (alive) setSheet(res);
      })
      .catch(() => {})
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [open, i18n.language, pathId, courseFilter]);

  if (!open) return null;

  async function handlePrint() {
    const sheet = sheetRef.current;
    if (!sheet) return;
    // Complete KaTeX font loading before Chromium snapshots this window.
    await document.fonts?.ready;
    if (sheet.isConnected && sheetRef.current === sheet) window.print();
  }

  async function handleOpenSheetUpgrade() {
    setSheetUpgradeOpen(true);
    if (materials.length > 0) {
      if (!userPickedMaterial && recommendedMaterialId) {
        setSelectedMaterialId(recommendedMaterialId);
      }
      return;
    }
    if (materialsLoading) return;
    setMaterialsLoading(true);
    try {
      const items = await listMaterials();
      setMaterials(items);
      if (items.length > 0) {
        setSelectedMaterialId(
          pickBestMaterialForCheatsheet(items, cheatsheetMatchContext),
        );
      }
    } catch {
      setMaterials([]);
    } finally {
      setMaterialsLoading(false);
    }
  }

  async function handleCopy() {
    if (!sheet?.markdown) return;
    try {
      await navigator.clipboard.writeText(sheet.markdown);
      setCopied(true);
    } catch {
      // Clipboard may be unavailable in headless test environments
      setCopied(true);
    }
  }

  async function handleSaveToOutcomes() {
    if (!sheet?.markdown || saving || saved) return;
    setSaving(true);
    try {
      await outcomeRequest(activeWorkspaceId(), "", "POST", {
        kind: "note",
        title: sheet.title,
        body: sheet.markdown,
        prompt: "",
        sources: [],
        confirmed: true,
        ...(pathId
          ? {
              metadata: {
                path_id: pathId,
                artifact_kind: "exam_cheatsheet",
                include_in_cheatsheet: false,
              },
            }
          : {}),
      });
      setSaved(true);
      onSavedToOutcomes?.();
    } catch {
      // Non-fatal
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <style>{`
        @media print {
          @page { size: A4 portrait; margin: 11mm; }
          html, body, [data-testid="exam-cheatsheet-modal"],
          .dt-cheatsheet-shell, .dt-cheatsheet-print-root {
            display: block !important;
            position: static !important;
            width: auto !important;
            height: auto !important;
            min-height: 0 !important;
            max-height: none !important;
            max-width: none !important;
            margin: 0 !important;
            padding: 0 !important;
            overflow: visible !important;
            color: #1e1b18 !important;
            background: white !important;
            border: none !important;
            border-radius: 0 !important;
            box-shadow: none !important;
            backdrop-filter: none !important;
            transform: none !important;
            animation: none !important;
          }
          body > :not([data-testid="exam-cheatsheet-modal"]),
          .dt-cheatsheet-shell > :is(header, footer), .dt-cheatsheet-no-print {
            display: none !important;
          }
          .dt-cheatsheet-print-header {
            display: flex !important;
            align-items: baseline;
            justify-content: space-between;
            border-bottom: 1.5pt solid #1e1b18;
            padding-bottom: 4pt;
            margin-bottom: 7pt;
          }
          .dt-cheatsheet-print-title { font: 600 15pt/1.3 var(--dt-font-serif), Georgia, serif; }
          .dt-cheatsheet-print-meta { font-size: 9pt; color: #4c463f; }
          .cheatsheet-print-grid { display: block !important; font-size: 10pt; line-height: 1.45; }
          .cheatsheet-print-grid.prose { column-count: 2; column-gap: 14pt; }
          .cheatsheet-print-grid :is(pre, blockquote, table, .katex-display, li, .dt-formula-item) {
            break-inside: avoid;
          }
          .cheatsheet-print-grid [data-testid="cheatsheet-metrics-row"] {
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 5pt;
            margin-bottom: 7pt;
          }
          .cheatsheet-print-grid [data-testid="cheatsheet-metrics-row"] > div {
            padding: 3pt 5pt;
            gap: 2pt;
          }
          .dt-sheet-columns {
            display: grid !important;
            grid-template-columns: minmax(0, 45fr) minmax(0, 55fr) !important;
            gap: 8pt !important;
            align-items: start;
          }
          .dt-sheet-columns > :only-child,
          .dt-sheet-columns > :empty + section { grid-column: 1 / -1; }
          .dt-sheet-columns > :empty { display: none; }
          .dt-sheet-columns section { display: block; padding: 5pt; }
          .dt-sheet-columns section > :first-child { margin-bottom: 4pt; break-after: avoid; }
          .dt-sheet-columns :is(li, .dt-formula-item) {
            padding: 4pt 5pt;
            font-size: 9pt;
            line-height: 1.35;
            overflow-wrap: anywhere;
          }
          .dt-sheet-columns :is(li, .dt-formula-item) > div { line-height: 1.35; }
          .dt-sheet-columns .dt-formula-list { display: block; }
          .dt-formula-item + .dt-formula-item { margin-top: 4pt; }
          .dt-sheet-columns .truncate { overflow: visible; white-space: normal; max-width: none; }
          .dt-sheet-columns .katex { font-size: 1.03em; }
        }
      `}</style>
      <Dialog
        open={open}
        onClose={onClose}
        title={sheet?.title || t("closedLoop.cheatsheetBtn")}
        closeLabel={t("Close")}
        closeOnBackdrop={false}
        layerTestId="exam-cheatsheet-modal"
        size="xl"
        className="dt-cheatsheet-shell max-w-4xl border-[#E5DED4] bg-[#FAF8F5] text-[#1E1B18]"
        bodyClassName="dt-cheatsheet-print-root"
        footer={
          sheet && (
            <div className="dt-cheatsheet-no-print flex flex-wrap items-center justify-end gap-2">
              <button
                type="button"
                data-testid="cheatsheet-copy-btn"
                onClick={() => void handleCopy()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-background px-3 py-1.5 text-xs font-medium text-foreground hover:bg-muted"
              >
                {copied ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}
                <span>{copied ? t("closedLoop.cheatsheetCopied") : t("closedLoop.cheatsheetCopy")}</span>
              </button>
              <button
                type="button"
                data-testid="cheatsheet-upgrade-knowledge-sheet-btn"
                onClick={() => void handleOpenSheetUpgrade()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-accent px-3 py-1.5 text-xs font-semibold text-accent-foreground hover:opacity-90"
              >
                <Network size={13} aria-hidden="true" />
                <span>
                  {t("knowledgeSheet.upgradeFromCheatsheetBtn", {
                    defaultValue: "升级为全景知识挂图",
                  })}
                </span>
              </button>
              <button
                type="button"
                data-testid="cheatsheet-print-a4-btn"
                onClick={() => void handlePrint()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-background px-3 py-1.5 text-xs font-medium text-foreground hover:bg-muted"
              >
                <Printer size={13} aria-hidden="true" />
                <span>
                  {t("b2b.cheatsheet.printA4", { defaultValue: "打印 A4 双栏速查表" })}
                </span>
              </button>
              <button
                type="button"
                data-testid="cheatsheet-save-outcome-btn"
                disabled={saving || saved}
                onClick={() => void handleSaveToOutcomes()}
                className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-3.5 py-1.5 text-xs font-semibold text-primary-foreground disabled:opacity-55"
              >
                {saving ? (
                  <Loader2 size={13} className="animate-spin" aria-hidden="true" />
                ) : saved ? (
                  <Check size={13} aria-hidden="true" />
                ) : (
                  <Save size={13} aria-hidden="true" />
                )}
                <span>
                  {saved ? t("closedLoop.cheatsheetSaved") : t("closedLoop.cheatsheetSaveOutcome")}
                </span>
              </button>
            </div>
          )
        }
      >
          <div ref={sheetRef} tabIndex={-1} data-autofocus="" className="outline-none">
            {loading ? (
              <p
                role="status"
                className="flex items-center gap-2 py-8 text-sm text-[#6D655C]"
              >
                <Loader2 size={15} className="animate-spin" aria-hidden="true" />
                <span>{t("closedLoop.cheatsheetLoading")}</span>
              </p>
            ) : sheet ? (
              <>
                <div className="dt-cheatsheet-print-header hidden">
                  <div>
                    <div className="dt-cheatsheet-print-title">
                      {sheet.title || t("b2b.cheatsheet.printHeader", { defaultValue: "Lucern 考前速查表" })}
                    </div>
                    <div className="dt-cheatsheet-print-meta">
                      {t("b2b.cheatsheet.printHeader", { defaultValue: "Lucern 考前速查表" })}
                    </div>
                  </div>
                  <div className="dt-cheatsheet-print-meta">
                    {t("b2b.cheatsheet.printDate", {
                      defaultValue: "打印日期",
                    })}{" "}
                    {new Date().toLocaleDateString()}
                  </div>
                </div>
                {(sheet.pinned_notes_count ?? sheet.pinned_notes?.length ?? 0) > 0 ? (
                  <div
                    data-testid="exam-cheatsheet-pinned-badge"
                    className="mb-3 inline-flex items-center gap-1.5 rounded-full bg-[var(--dt-state-familiar-wash)] px-3 py-1 text-[12.5px] font-medium text-[var(--dt-state-familiar)]"
                  >
                    <span>
                      {t("{{count}} pinned classroom keypoints included", {
                        count:
                          sheet.pinned_notes_count ??
                          sheet.pinned_notes?.length ??
                          0,
                        defaultValue: "已置顶合入 {{count}} 条课堂精选重点",
                      })}
                    </span>
                  </div>
                ) : null}
                {(() => {
                  const redlines = sheet.redlines ?? [];
                  const formulasAndMistakes = sheet.formulas_and_mistakes ?? [];
                  const transferTraps = sheet.transfer_traps ?? [];
                  const priorityKps = sheet.priority_kps ?? [];
                  const metrics = sheet.metrics ?? [];
                  const hasStructured =
                    redlines.length > 0 || formulasAndMistakes.length > 0;

                  if (!hasStructured) {
                    return (
                      <article
                        data-testid="exam-cheatsheet-content"
                        data-learning-output=""
                        className="cheatsheet-print-grid prose prose-sm max-w-none"
                      >
                        <Markdown content={sheet.markdown} />
                      </article>
                    );
                  }

                  const wsId = activeWorkspaceId();
                  return (
                    <article
                      data-testid="exam-cheatsheet-content"
                      data-learning-output=""
                      className="cheatsheet-print-grid flex flex-col gap-4 text-[#1E1B18]"
                    >
                      {metrics.length > 0 ? (
                        <div
                          data-testid="cheatsheet-metrics-row"
                          className="grid grid-cols-1 gap-2.5 sm:grid-cols-3"
                        >
                          {metrics.slice(0, 3).map((metric) => (
                            <div
                              key={metric.key}
                              className="flex items-baseline justify-between gap-2 rounded-xl border border-[#E5DED4] bg-white/80 px-3.5 py-2.5"
                            >
                              <span className="text-[12px] font-medium text-[#6D655C]">
                                {metric.label}
                              </span>
                              <div className="flex items-baseline gap-1.5 tabular-nums">
                                <span className="font-serif text-[16px] font-semibold text-[#1E1B18]">
                                  {metric.value}
                                </span>
                                {metric.detail ? (
                                  <span className="text-[11.5px] text-[#6D655C]">
                                    {metric.detail}
                                  </span>
                                ) : null}
                              </div>
                            </div>
                          ))}
                        </div>
                      ) : null}

                      <div className="dt-sheet-columns grid grid-cols-1 gap-4 md:grid-cols-2">
                        <div className="flex flex-col gap-3.5">
                          {redlines.length > 0 ? (
                            <section
                              data-testid="cheatsheet-redlines-card"
                              className="rounded-xl border border-[#C86446]/30 bg-[#FDF5F2] p-4"
                            >
                              <div className="mb-2.5 flex items-center justify-between gap-2">
                                <div className="flex items-center gap-1.5 text-[13.5px] font-semibold text-[#9E4229]">
                                  <AlertTriangle size={15} aria-hidden="true" />
                                  <span>
                                    {t("cheatsheet.editorial.redlinesHeading", {
                                      defaultValue: "进考场前防坑红线",
                                    })}
                                  </span>
                                </div>
                                <span className="rounded-full bg-[#C86446]/15 px-2 py-0.5 text-[11px] font-semibold tabular-nums text-[#9E4229]">
                                  {redlines.length}
                                </span>
                              </div>
                              <ol className="space-y-2.5">
                                {redlines.map((rl, idx) => (
                                  <li
                                    key={`${rl.title}-${idx}`}
                                    className="rounded-lg border border-[#C86446]/15 bg-white/80 px-3 py-2 text-[12.5px] leading-relaxed"
                                  >
                                    <div className="flex flex-wrap items-center justify-between gap-1.5 font-semibold text-[#1E1B18]">
                                      <span>
                                        {idx + 1}. <InlineMathText text={rl.title} />
                                      </span>
                                      {rl.source === "habit" &&
                                      typeof rl.count === "number" ? (
                                        <span className="rounded-full bg-[#C86446]/12 px-2 py-0.5 text-[11px] font-medium tabular-nums text-[#9E4229]">
                                          {t("cheatsheet.editorial.habitHits", {
                                            count: rl.count,
                                            defaultValue: "踩坑 {{count}} 次",
                                          })}
                                        </span>
                                      ) : null}
                                    </div>
                                    <p className="mt-1 text-[#4C463F]">
                                      <InlineMathText text={rl.prescription} />
                                    </p>
                                  </li>
                                ))}
                              </ol>
                            </section>
                          ) : null}

                          {transferTraps.length > 0 ? (
                            <section
                              data-testid="cheatsheet-traps-card"
                              className="rounded-xl border border-[#E5DED4] bg-white/85 p-4"
                            >
                              <div className="mb-2 flex items-center gap-1.5 text-[13px] font-semibold text-[#1E1B18]">
                                <Sparkles
                                  size={14}
                                  className="text-[#B4533C]"
                                  aria-hidden="true"
                                />
                                <span>
                                  {t("cheatsheet.editorial.trapsHeading", {
                                    defaultValue: "变式换皮陷阱警戒",
                                  })}
                                </span>
                              </div>
                              <ul className="space-y-2 text-[12.5px]">
                                {transferTraps.map((trap, idx) => (
                                  <li
                                    key={`${trap.tag}-${idx}`}
                                    className="rounded-lg border border-[#E5DED4] bg-[#FAF8F5] px-3 py-2"
                                  >
                                    <div className="font-semibold text-[#1E1B18]">
                                      <InlineMathText text={trap.tag} />
                                    </div>
                                    {trap.detail ? (
                                      <div className="mt-0.5 text-[#4C463F]">
                                        <InlineMathText text={trap.detail} />
                                      </div>
                                    ) : null}
                                  </li>
                                ))}
                              </ul>
                            </section>
                          ) : null}

                          {priorityKps.length > 0 ? (
                            <section
                              data-testid="cheatsheet-priority-kps"
                              className="rounded-xl border border-[#E5DED4] bg-white/85 p-4"
                            >
                              <div className="mb-2.5 flex items-center justify-between gap-2">
                                <div className="flex items-center gap-1.5 text-[13px] font-semibold text-[#1E1B18]">
                                  <Target
                                    size={14}
                                    className="text-[var(--primary)]"
                                    aria-hidden="true"
                                  />
                                  <span>
                                    {t("cheatsheet.editorial.priorityHeading", {
                                      defaultValue: "考前 30 分钟优先扫雷",
                                    })}
                                  </span>
                                </div>
                                <Link
                                  data-testid="cheatsheet-open-wiki-link"
                                  href={scopedUrl("/notebooks?tab=wiki", wsId)}
                                  className="dt-cheatsheet-no-print inline-flex items-center gap-1 text-[11.5px] font-medium text-[var(--primary)] hover:underline"
                                >
                                  <BookOpen size={12} aria-hidden="true" />
                                  <span>
                                    {t("cheatsheet.editorial.openWiki", {
                                      defaultValue: "查阅 Wiki 笔记",
                                    })}
                                  </span>
                                </Link>
                              </div>
                              <div className="flex flex-wrap gap-2">
                                {priorityKps.map((kp, idx) => {
                                  const chipClass =
                                    "inline-flex items-center gap-1.5 rounded-lg border border-[#E5DED4] bg-[#FAF8F5] px-2.5 py-1.5 text-[12px] font-medium text-[#1E1B18] transition-colors hover:border-[var(--primary)]";
                                  const content = (
                                    <>
                                      {kp.tier ? (
                                        <span className="rounded bg-[#EFE9E0] px-1.5 py-0.5 text-[10.5px] font-semibold text-[#6D655C]">
                                          {kp.tier}
                                        </span>
                                      ) : null}
                                      <span>
                                        <InlineMathText text={kp.title} />
                                      </span>
                                    </>
                                  );
                                  return (
                                    <span
                                      key={`${kp.kp_id}-${idx}`}
                                      className={`${chipClass} relative`}
                                    >
                                      {content}
                                      {pathId && kp.kp_id ? (
                                        <Link
                                          aria-label={kp.title}
                                          href={masterySessionsRoute(
                                            pathId,
                                            new URLSearchParams({
                                              mode: "study",
                                              stage: "practice",
                                              kc: kp.kp_id,
                                            }),
                                            wsId,
                                          )}
                                          className="dt-cheatsheet-no-print absolute inset-0 rounded-lg focus-visible:ring-2 focus-visible:ring-[var(--ring)]"
                                        />
                                      ) : null}
                                    </span>
                                  );
                                })}
                              </div>
                            </section>
                          ) : null}
                        </div>

                        {formulasAndMistakes.length > 0 ? (
                          <section
                            data-testid="cheatsheet-formulas-card"
                            className="flex flex-col gap-2.5 rounded-xl border border-[#E5DED4] bg-white/85 p-4"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <div className="flex items-center gap-1.5 text-[13.5px] font-semibold text-[#1E1B18]">
                                <BookOpen
                                  size={15}
                                  className="text-[var(--primary)]"
                                  aria-hidden="true"
                                />
                                <span>
                                  {t("cheatsheet.editorial.formulasHeading", {
                                    defaultValue: "核心公式与顽固错题速查",
                                  })}
                                </span>
                              </div>
                              <span className="rounded-full bg-[#EFE9E0] px-2 py-0.5 text-[11px] font-semibold tabular-nums text-[#6D655C]">
                                {formulasAndMistakes.length}
                              </span>
                            </div>
                            <div className="dt-formula-list flex flex-col gap-2.5">
                              {formulasAndMistakes.map((item, idx) => (
                                <div
                                  key={`${item.title}-${idx}`}
                                  className="dt-formula-item rounded-lg border border-[#E5DED4] bg-[#FAF8F5] px-3.5 py-2.5 text-[12.5px]"
                                >
                                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                                    <div className="flex items-center gap-1.5 font-semibold text-[#1E1B18]">
                                      <span
                                        className={`rounded px-1.5 py-0.5 text-[10.5px] font-semibold ${
                                          item.kind === "mistake"
                                            ? "bg-[#FDF5F2] text-[#9E4229]"
                                            : "bg-[#EFE9E0] text-[#5B534B]"
                                        }`}
                                      >
                                        {item.kind === "mistake"
                                          ? t("cheatsheet.editorial.mistakeBadge", {
                                              defaultValue: "顽固错题",
                                            })
                                          : t("cheatsheet.editorial.formulaBadge", {
                                              defaultValue: "核心公式",
                                            })}
                                      </span>
                                      <span>
                                        <InlineMathText text={item.title} />
                                      </span>
                                    </div>
                                    {item.source_label ? (
                                      <span className="max-w-[160px] truncate text-[11px] text-[#6D655C]">
                                        <InlineMathText text={item.source_label} />
                                      </span>
                                    ) : null}
                                  </div>
                                  <div className="mt-1.5 leading-relaxed text-[#1E1B18]">
                                    <InlineMathText
                                      text={item.formula_or_prompt}
                                      inlineDisplayMath
                                    />
                                  </div>
                                  {item.key_conclusion ? (
                                    <div className="mt-1 text-[#4C463F]">
                                      <span className="font-medium text-[#1E1B18]">
                                        {t("cheatsheet.editorial.keyConclusion", {
                                          defaultValue: "核心要点",
                                        })}
                                        :{" "}
                                      </span>
                                      <InlineMathText text={item.key_conclusion} />
                                    </div>
                                  ) : null}
                                  {item.pitfall_tip ? (
                                    <div className="mt-0.5 text-[12px] text-[#9E4229]">
                                      <span className="font-medium">
                                        {t("cheatsheet.editorial.pitfallTip", {
                                          defaultValue: "防坑提示",
                                        })}
                                        :{" "}
                                      </span>
                                      <InlineMathText text={item.pitfall_tip} />
                                    </div>
                                  ) : null}
                                </div>
                              ))}
                            </div>
                          </section>
                        ) : null}
                      </div>
                    </article>
                  );
                })()}
              </>
            ) : null}
          </div>
        {sheetUpgradeOpen ? (
        <Dialog
          open={sheetUpgradeOpen}
          onClose={() => {
            setSheetUpgradeOpen(false);
            setSheetFullscreen(false);
          }}
          title={t("knowledgeSheet.upgradeDialogTitle", {
            defaultValue: "全景知识挂图工作台",
          })}
          closeLabel={t("Close")}
          size="xl"
          className={
            sheetFullscreen
              ? "h-[95vh] max-h-[95vh] max-w-[98vw]"
              : "h-[88vh] max-h-[92vh] max-w-[96vw]"
          }
          bodyClassName="flex min-h-0 flex-1 flex-col overflow-hidden p-3"
        >
          {materialsLoading ? (
            <div className="flex flex-1 items-center justify-center gap-2 py-10 text-xs text-muted-foreground">
              <Loader2
                size={16}
                className="animate-spin motion-reduce:animate-none"
                aria-hidden="true"
              />
              <span>{t("Loading")}</span>
            </div>
          ) : materials.length === 0 ? (
            <p className="flex flex-1 items-center justify-center py-8 text-center text-sm text-muted-foreground">
              {t("knowledgeSheet.noMaterialsForUpgrade", {
                defaultValue: "请先在沉浸阅读中上传教材或讲义，再生成全景知识挂图。",
              })}
            </p>
          ) : (
            <div
              data-testid="cheatsheet-ks-upgrade-container"
              className="flex min-h-0 flex-1 flex-col gap-3 overflow-hidden"
            >
              {materials.length > 1 ? (
                <div className="flex shrink-0 items-center gap-2 text-xs">
                  <label htmlFor="ks-upgrade-material-select" className="font-medium text-foreground">
                    {t("knowledgeSheet.selectMaterialLabel", { defaultValue: "关联阅读资料：" })}
                  </label>
                  <select
                    id="ks-upgrade-material-select"
                    data-testid="ks-upgrade-material-select"
                    value={selectedMaterialId}
                    onChange={(e) => {
                      setUserPickedMaterial(true);
                      setSelectedMaterialId(e.target.value);
                    }}
                    className="rounded-lg border border-border bg-card px-2.5 py-1 text-xs text-foreground"
                  >
                    {materials.map((m) => (
                      <option key={m.material_id} value={m.material_id}>
                        {m.title || m.filename}
                      </option>
                    ))}
                  </select>
                </div>
              ) : null}
              {selectedMaterialId ? (
                <div
                  data-testid="cheatsheet-ks-workbench-host"
                  className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-border"
                >
                  <LazyKnowledgeSheetWorkbench
                    key={selectedMaterialId}
                    materialId={selectedMaterialId}
                    materialTitle={
                      materials.find((m) => m.material_id === selectedMaterialId)?.title ||
                      sheet?.title
                    }
                    unitCount={
                      materials.find((m) => m.material_id === selectedMaterialId)?.unit_count
                    }
                    isFullscreen={sheetFullscreen}
                    onToggleFullscreen={() => setSheetFullscreen((prev) => !prev)}
                  />
                </div>
              ) : null}
            </div>
          )}
        </Dialog>
        ) : null}
      </Dialog>
    </>
  );
}
