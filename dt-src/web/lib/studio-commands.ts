import type { TFunction } from "i18next";
import { LEARNING_HUB } from "@/lib/learning-routes";
import { chooseQuickTheme } from "@/lib/quick-theme-preference";
import { getLastStudyPath } from "@/lib/startup-view";
import {
  getPdfInkModeSnapshot,
  getZenModeSnapshot,
  togglePdfInkMode,
  toggleZenMode,
} from "@/lib/studio-chrome";
import {
  getStoredThemePreference,
  type ThemePreference,
} from "@/lib/theme";
import { scopedUrl } from "@/lib/workspace-scope";

export type StudioActionKind =
  | "theme"
  | "zen"
  | "pdfInk"
  | "notebook"
  | "lab"
  | "mastery"
  | "practice"
  | "parsing"
  | "help"
  | "appearance"
  | "resume";

export interface StudioActionDescriptor {
  id: string;
  label: string;
  detail?: string;
  keywords: string;
  kind: StudioActionKind;
  run: () => void;
}

const STUDIO_THEME_ENTRIES: ReadonlyArray<{
  id: ThemePreference;
  labelKey: string;
  keywords: string;
}> = [
  {
    id: "light",
    labelKey: "Warm Paper",
    keywords: "warm paper light theme 暖纸 澄灯 日间 浅色 主题",
  },
  {
    id: "dark",
    labelKey: "Dark",
    keywords: "dark night theme 深色 暗色 主题",
  },
  {
    id: "system",
    labelKey: "System",
    keywords: "system auto theme 系统 自动 主题",
  },
];

export function buildStudioActions({
  t,
  navigate,
  allowedSurfaces = null,
  labsExtensions = false,
  studyStyle = "pure",
}: {
  t: TFunction;
  navigate: (href: string) => void;
  allowedSurfaces?: readonly string[] | null;
  labsExtensions?: boolean;
  studyStyle?: "pure" | "partner";
}): StudioActionDescriptor[] {
  const activePref = getStoredThemePreference() ?? "system";
  const zen = getZenModeSnapshot();
  const pdfInk = getPdfInkModeSnapshot();
  const canChat =
    allowedSurfaces === null || allowedSurfaces.includes("chat");

  const modeActions: StudioActionDescriptor[] = [
    {
      id: "studio-resume-study",
      label: t("studio.cmd.resumeStudy"),
      detail: t("navigation.learning"),
      keywords: "resume continue last study reading practice 继续 续学 上次 学习 阅读 刷题",
      kind: "resume",
      run: () => {
        navigate(getLastStudyPath());
      },
    },
    ...(canChat
      ? [
          {
            id: "studio-open-stem-atlas",
            label: t("pedagogy.stem.catalogTitle", {
              defaultValue: "10-Subject STEM Mastery",
            }),
            detail: t("Mastery Path"),
            keywords:
              "stem 10 subjects mastery atlas math physics chemistry biology calculus linear algebra probability 十科 强化学习 精通之路 初中 高中 大学 数学 物理 化学 生物 高数 线代 概统",
            kind: "mastery" as const,
            run: () => navigate(scopedUrl(`${LEARNING_HUB}/new#stem-atlas`)),
          },
        ]
      : []),
    {
      id: "studio-toggle-zen",
      label: t("studio.cmd.toggleZen"),
      detail: zen ? t("studio.state.on") : t("studio.state.off"),
      keywords: "zen focus mode reading sidebar hide 专注 模式 禅定",
      kind: "zen",
      run: () => {
        toggleZenMode();
      },
    },
    {
      id: "studio-toggle-pdf-ink",
      label: t("studio.cmd.togglePdfInk"),
      detail:
        pdfInk === "adaptive"
          ? t("studio.cmd.pdfAdaptive")
          : t("studio.cmd.pdfPaper"),
      keywords: "pdf paper dark ink invert reader 纸面 暗色 护眼",
      kind: "pdfInk",
      run: () => {
        togglePdfInkMode();
      },
    },
  ];

  const shortcutActions: StudioActionDescriptor[] = [
    {
      id: "studio-open-lab",
      label: t("studio.cmd.openLab", {
        defaultValue: "Open Formula & Interactive Lab",
      }),
      detail: t("studio.learningLab"),
      keywords:
        "formula lab math visualization plot function derivative integral slider sympy pyodide stem 公式实验室 公式 可视化 互动实验室 函数 图像 滑块 导数 积分",
      kind: "lab",
      run: () => navigate(scopedUrl(`${LEARNING_HUB}/lab`)),
    },
    {
      id: "studio-open-notebooks",
      label: t("studio.cmd.newNotebook"),
      detail: t("Notebooks"),
      keywords: "notebook notes favorites 笔记本 收藏",
      kind: "notebook",
      run: () => navigate(scopedUrl("/notebooks")),
    },
    ...(canChat
      ? [
          {
            id: "studio-open-practice",
            label: t("studio.cmd.openPractice", {
              defaultValue: "Open Practice & A4 Worksheet",
            }),
            detail: t("Practice"),
            keywords:
              "practice fsrs anki apkg export worksheet a4 练习 错题 重做卷 复习",
            kind: "practice" as const,
            run: () => navigate(scopedUrl(`${LEARNING_HUB}/practice`)),
          },
        ]
      : []),
    {
      id: "studio-open-parsing",
      label: t("studio.cmd.openParsing", {
        defaultValue: "文档解析引擎场景速选（MinerU / Docling / LiteParse）",
      }),
      detail: t("Settings"),
      keywords:
        "document parsing pdf ocr mineru docling liteparse markitdown 文档 解析 引擎 公式 扫描",
      kind: "parsing",
      run: () => navigate("/settings/knowledge"),
    },
    {
      id: "studio-open-help",
      label: t("studio.cmd.openHelp", {
        defaultValue: "使用指南与重放新手功能提示",
      }),
      detail: t("Help"),
      keywords: "help guide onboarding spotlight sample pack 帮助 指南 新手 体验包 提示",
      kind: "help",
      run: () => navigate("/help"),
    },
    {
      id: "studio-open-appearance",
      label: t("studio.cmd.openAppearance"),
      detail: t("Settings"),
      keywords: "appearance typography font settings 外观 排版 设置",
      kind: "appearance",
      run: () => navigate("/settings/general#appearance"),
    },
  ];

  const themeActions: StudioActionDescriptor[] = STUDIO_THEME_ENTRIES.map(
    (entry) => ({
      id: `studio-theme-${entry.id}`,
      label: t("studio.cmd.switchTheme", { name: t(entry.labelKey) }),
      detail: activePref === entry.id ? t("studio.state.active") : t("Theme"),
      keywords: `${entry.keywords} ${entry.id}`,
      kind: "theme",
      run: () => chooseQuickTheme(entry.id),
    }),
  );

  return [...modeActions, ...shortcutActions, ...themeActions];
}
