/**
 * Static /space hub section metadata. Loaders use dynamic imports so breadcrumbs,
 * sidebar shelves, and the Cmd+K palette never statically pull API clients.
 */
import {
  BookOpen,
  Brain,
  ClipboardList,
  History,
  NotebookPen,
  UserRound,
  Wand2,
  type LucideIcon,
} from "lucide-react";

export type Lang = { zh: string; en: string };

export type DashKey =
  | "knowledge"
  | "memory"
  | "chat_history"
  | "notebooks"
  | "journal"
  | "question_bank"
  | "personas"
  | "skills";

export interface DashboardItem {
  key: DashKey;
  href: string;
  icon: LucideIcon;
  title: Lang;
  blurb: Lang;
  unit?: Lang;
  tile: string;
  load?: () => Promise<number>;
  credit?: string;
  requiresCapability?: string;
  geekExtension?: boolean;
}

export interface DashboardGroup {
  label: Lang;
  items: DashboardItem[];
}

export const DASHBOARD_GROUPS: DashboardGroup[] = [
  {
    label: { zh: "数据与检索索引", en: "Data & Retrieval Indexes" },
    items: [
      {
        key: "knowledge",
        href: "/learning/reading/materials?view=packs",
        icon: BookOpen,
        title: { zh: "教材与资料库", en: "Materials Library" },
        blurb: {
          zh: "管理导入的教材、讲义与学习资料，随时打开阅读或基于内容提问。",
          en: "Manage your textbooks, handouts, and study materials to read or ask questions anytime.",
        },
        unit: { zh: "份资料组", en: "material packs" },
        tile: "bg-[var(--info-surface)] text-[var(--info)]",
        load: async () =>
          (await (await import("@/features/knowledge/api/catalog")).listKnowledgeBases({ library: true })).length,
      },
      {
        key: "question_bank",
        href: "/learning/practice",
        icon: ClipboardList,
        title: { zh: "题库总表", en: "Question Bank" },
        blurb: {
          zh: "跨会话检索、批量整理与导出测验题目及错题卡。",
          en: "Search, organize, and export quiz questions and cards across sessions.",
        },
        unit: { zh: "道题", en: "questions" },
        tile: "bg-[var(--success-surface)] text-[var(--success)]",
        load: async () =>
          (await (await import("@/lib/notebook-api")).listNotebookEntries({ limit: 1 })).total,
      },
      {
        key: "chat_history",
        href: "/space/chat-history",
        icon: History,
        title: { zh: "聊天历史", en: "Chat History" },
        blurb: {
          zh: "回顾并继续此前的对话。",
          en: "Review and reopen previous conversations.",
        },
        unit: { zh: "段对话", en: "conversations" },
        tile: "bg-[var(--info-surface)] text-[var(--info-foreground)]",
        load: async () =>
          (await (await import("@/lib/session-api")).listSessions(200, 0, { force: true })).length,
      },
      {
        key: "journal",
        href: "/notebooks?tab=journal",
        icon: NotebookPen,
        title: { zh: "学习日志", en: "Learning journal" },
        blurb: {
          zh: "查看当前目标、上次会话交接和已确认的学习记录。",
          en: "Inspect your mission, session handoff and confirmed records.",
        },
        tile: "bg-[var(--warning-surface)] text-[var(--warning)]",
      },
    ],
  },
];

export const PERSONALIZATION_GROUPS: DashboardGroup[] = [
  {
    label: { zh: "个性化", en: "Personalization" },
    items: [
      {
        key: "personas",
        href: "/space/personas",
        icon: UserRound,
        title: { zh: "回答风格与角色库", en: "Response styles" },
        blurb: {
          zh: "设定语气、回答长度和帮助方式，再到聊天“偏好”中选用。",
          en: "Behavior presets you can apply per chat turn.",
        },
        unit: { zh: "个预设", en: "personas" },
        tile: "bg-[var(--accent)] text-[var(--accent-foreground)]",
        load: async () => (await (await import("@/lib/personas-api")).listPersonas()).length,
      },
      {
        key: "skills",
        href: "/space/skills",
        icon: Wand2,
        title: { zh: "技能", en: "Skills" },
        blurb: {
          zh: "模型按需读取的能力手册。",
          en: "Capability playbooks the model reads on demand.",
        },
        unit: { zh: "个技能", en: "skills" },
        tile: "bg-[var(--secondary)] text-[var(--primary)]",
        load: async () => (await (await import("@/lib/skills-api")).listSkills()).length,
      },
      {
        key: "memory",
        href: "/memory",
        icon: Brain,
        title: { zh: "记忆", en: "Memory" },
        blurb: {
          zh: "查看与整理导师记住的偏好和学习经历。",
          en: "Review what your tutor remembers about you.",
        },
        tile: "bg-[var(--accent)] text-[var(--accent-foreground)]",
      },
    ],
  },
];

const MEMORY_ITEM = PERSONALIZATION_GROUPS[0].items.find((item) => item.key === "memory");

export const UNIFIED_SPACE_GROUPS: DashboardGroup[] = [
  {
    label: { zh: "学习数据与长期记忆", en: "Learning Data & Memory" },
    items: [
      ...DASHBOARD_GROUPS[0].items,
      ...(MEMORY_ITEM ? [MEMORY_ITEM] : []),
    ],
  },
  {
    label: { zh: "进阶扩展与回答预设", en: "Extensions & Response Presets" },
    items: PERSONALIZATION_GROUPS[0].items.filter(
      (item) => item.key !== "memory",
    ),
  },
  ...DASHBOARD_GROUPS.slice(1),
];

export const ALL_ITEMS = [
  ...DASHBOARD_GROUPS,
  ...PERSONALIZATION_GROUPS,
].flatMap((g) => g.items);

export function visibleGroups(
  groups: DashboardGroup[],
  isAvailable: ((name: string) => boolean) | null,
  options?: { hideGeekExtensions?: boolean },
): DashboardGroup[] {
  return groups
    .map((group) => ({
      ...group,
      items: group.items.filter(
        (item) =>
          !(options?.hideGeekExtensions && item.geekExtension) &&
          (!item.requiresCapability ||
            (isAvailable?.(item.requiresCapability) ?? false)),
      ),
    }))
    .filter((group) => group.items.length > 0);
}
