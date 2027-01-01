import React from "react";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import enApp from "../locales/en/app.json";
import zhApp from "../locales/zh/app.json";

const mocks = vi.hoisted(() => ({
  push: vi.fn(),
  replace: vi.fn(),
  searchParams: new URLSearchParams(),
  routeParams: {} as { kbName?: string },
  useKnowledgeBases: vi.fn(),
  listKnowledgeBaseFiles: vi.fn(),
  listReadingLibraryMaterials: vi.fn(),
  ensureReadingMaterial: vi.fn(),
  openOrReuseReadingWorkspace: vi.fn(),
  getEngineModelOptions: vi.fn(),
  getLlamaIndexConfig: vi.fn(),
  getNativePipelineConfig: vi.fn(),
  listRagProviders: vi.fn(),
  listKnowledgeBases: vi.fn(),
  updateKnowledgeBaseSubject: vi.fn(),
  listWorkspaces: vi.fn(),
  notify: vi.fn(),
  apiFetch: vi.fn(),
  locale: "en" as "en" | "zh",
}));

const WORKER2_EN: Record<string, string> = {
  "materialsLibrary.title": "Materials Library",
  "materialsLibrary.description":
    "Manage your textbooks, handouts, and study materials to read or ask questions anytime.",
  "materialsLibrary.importBtn": "Import textbook / pack",
  "materialsLibrary.dropHint":
    "Drop PDF textbooks or handouts here to create and index a pack automatically",
  "materialsLibrary.dropActive": "Release to import into Materials Library",
  "materialsLibrary.searchPlaceholder": "Search textbooks, packs, or filenames…",
  "materialsLibrary.filterAll": "All",
  "materialsLibrary.subject.math": "Math",
  "materialsLibrary.subject.physics": "Physics",
  "materialsLibrary.subject.chemistry": "Chemistry",
  "materialsLibrary.subject.biology": "Biology",
  "materialsLibrary.subject.general": "General",
  "materialsLibrary.subjectLabel": "Subject",
  "materialsLibrary.emptyTitle": "No textbooks or materials yet",
  "materialsLibrary.emptyDesc":
    "Drop a PDF textbook here or click Import to read with citations and ask grounded questions.",
  "materialsLibrary.noFilterMatches":
    "No materials match the current subject or search.",
  "materialsLibrary.clearFilters": "Reset filters",
  "materialsLibrary.fileCount": "{{count}} files",
  "materialsLibrary.fileCountOne": "1 file",
  "materialsLibrary.pageCount": "{{count}} pages",
  "materialsLibrary.extraFilesSummary": "{{first}} · {{total}} files",
  "materialsLibrary.statusReady": "Ready to ask",
  "materialsLibrary.statusParsingPercent": "Parsing {{percent}}%",
  "materialsLibrary.statusParsingIndeterminate": "Parsing…",
  "materialsLibrary.statusRepair": "Needs repair · View reason",
  "materialsLibrary.statusRepairShort": "Needs repair",
  "materialsLibrary.statusEmpty": "No files yet",
  "materialsLibrary.actionRead": "Open reader",
  "materialsLibrary.actionAsk": "Ask about book",
  "materialsLibrary.actionManage": "Manage materials",
  "materialsLibrary.repairIndex": "Repair index",
  "materialsLibrary.openModelSettings": "Open AI model settings",
  "materialsLibrary.defaultFailureReason":
    "Indexing did not finish cleanly. Check your model settings or retry indexing.",
  "materialsLibrary.noReadableFile":
    "Add a PDF, Markdown, EPUB, or Office file first to open the reader.",
  "materialsLibrary.createModalTitle": "Import textbook / material pack",
  "materialsLibrary.createNameLabel": "Material pack name",
  "materialsLibrary.createNamePlaceholder": "e.g. Calculus I / Mechanics Notes",
  "materialsLibrary.createModeUploadHint":
    "Drop textbooks, slides, or notes to parse and organize them automatically.",
  "materialsLibrary.detailAdvancedFold":
    "Advanced: External sources, index versions & task logs",
  "materialsLibrary.detailTechInfoFold": "Technical details (Advanced)",
  "materialsLibrary.settingsEnginesFold":
    "Advanced: Retrieval & indexing engines ({{count}})",
  "materialsLibrary.settingsEnginesDesc":
    "Optional retrieval engines and external note vaults used when querying your Materials Library.",
  "materialsLibrary.backToParsingSettings": "Back to Knowledge & PDF Parsing",
  "materialsLibrary.errModelUnavailable":
    "The embedding or indexing model is unavailable. Check your model settings and retry.",
  "materialsLibrary.errAuthFailed":
    "Model authentication failed. Verify your API key in AI Model settings.",
  "materialsLibrary.errRateLimited":
    "The model service is temporarily rate-limited. Wait a moment and retry.",
  "materialsLibrary.errEndpointFailed":
    "Could not reach the configured model endpoint. Check network or proxy settings.",
  "materialsLibrary.detailAddBtn": "Add materials",
  "materialsLibrary.emptyFileRejected":
    "Empty (0-byte) files cannot be auto-imported. Choose a non-empty file.",
};

const WORKER2_ZH: Record<string, string> = {
  "materialsLibrary.title": "教材与资料库",
  "materialsLibrary.description":
    "管理导入的教材、讲义与学习资料，随时打开阅读或基于内容提问。",
  "materialsLibrary.importBtn": "导入教材 / 资料组",
  "materialsLibrary.dropHint": "将 PDF 教材或讲义拖到此处，自动建组并开始解析",
  "materialsLibrary.dropActive": "松开即可导入教材与资料库",
  "materialsLibrary.searchPlaceholder": "搜索书名、资料组或文件名…",
  "materialsLibrary.filterAll": "全部",
  "materialsLibrary.subject.math": "数学",
  "materialsLibrary.subject.physics": "物理",
  "materialsLibrary.subject.chemistry": "化学",
  "materialsLibrary.subject.biology": "生物",
  "materialsLibrary.subject.general": "通用资料",
  "materialsLibrary.subjectLabel": "所属学科",
  "materialsLibrary.emptyTitle": "还没有导入教材或资料",
  "materialsLibrary.emptyDesc":
    "拖入 PDF 教材或点击上方导入，即可在阅读器中研读并结合原页向 AI 提问。",
  "materialsLibrary.noFilterMatches": "没有符合当前学科或关键词的资料。",
  "materialsLibrary.clearFilters": "清除筛选",
  "materialsLibrary.fileCount": "{{count}} 份资料",
  "materialsLibrary.fileCountOne": "1 份资料",
  "materialsLibrary.pageCount": "{{count}} 页",
  "materialsLibrary.extraFilesSummary": "《{{first}}》等 {{total}} 份资料",
  "materialsLibrary.statusReady": "可检索提问",
  "materialsLibrary.statusParsingPercent": "正在解析 {{percent}}%",
  "materialsLibrary.statusParsingIndeterminate": "正在解析…",
  "materialsLibrary.statusRepair": "索引需修复 · 查看原因",
  "materialsLibrary.statusRepairShort": "索引需修复",
  "materialsLibrary.statusEmpty": "待添加资料",
  "materialsLibrary.actionRead": "打开阅读",
  "materialsLibrary.actionAsk": "基于本书提问",
  "materialsLibrary.actionManage": "管理资料",
  "materialsLibrary.repairIndex": "修复索引",
  "materialsLibrary.openModelSettings": "前往 AI 模型设置",
  "materialsLibrary.defaultFailureReason":
    "资料解析未能顺利完成，请检查模型配置后重试解析。",
  "materialsLibrary.noReadableFile":
    "请先向该资料组添加 PDF、Markdown 或文档后再打开阅读。",
  "materialsLibrary.createModalTitle": "导入教材 / 资料组",
  "materialsLibrary.createNameLabel": "教材 / 资料组名称",
  "materialsLibrary.createNamePlaceholder": "例如：高数上册 / 力学讲义",
  "materialsLibrary.createModeUploadHint":
    "拖入教材、讲义或笔记，自动完成解析与整理。",
  "materialsLibrary.detailAdvancedFold":
    "高级：外部数据源、索引版本与任务日志",
  "materialsLibrary.detailTechInfoFold": "技术信息（高级）",
  "materialsLibrary.settingsEnginesFold": "高级：知识检索与索引引擎 ({{count}})",
  "materialsLibrary.settingsEnginesDesc":
    "管理教材与资料库在检索问答时使用的底层索引引擎与外部笔记库。",
  "materialsLibrary.backToParsingSettings": "返回知识与 PDF 解析设置",
  "materialsLibrary.errModelUnavailable":
    "当前向量或解析模型不可用，请前往「设置 → AI 模型」检查配置后重试。",
  "materialsLibrary.errAuthFailed":
    "模型密钥校验失败，请在「设置 → AI 模型」核对 API Key 后重试。",
  "materialsLibrary.errRateLimited": "模型服务请求过于频繁，请稍候片刻再重试。",
  "materialsLibrary.errEndpointFailed":
    "无法连接到已配置的模型地址，请检查网络或代理后重试。",
  "materialsLibrary.detailAddBtn": "添加资料",
  "materialsLibrary.emptyFileRejected":
    "无法自动导入 0 字节空文件，请选择有效的非空文件。",
};

function translate(key: string, opts?: Record<string, unknown>): string {
  const dict =
    mocks.locale === "zh"
      ? { ...WORKER2_ZH, ...(zhApp as Record<string, string>) }
      : { ...WORKER2_EN, ...(enApp as Record<string, string>) };
  const template =
    dict[key] ??
    (typeof opts?.defaultValue === "string" ? opts.defaultValue : key);
  return template.replace(/\{\{\s*(\w+)\s*\}\}/g, (_, name: string) =>
    String(opts?.[name] ?? `{{${name}}}`),
  );
}

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: translate,
    i18n: { language: mocks.locale },
  }),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mocks.push, replace: mocks.replace }),
  useParams: () => mocks.routeParams,
  useSearchParams: () => mocks.searchParams,
}));

vi.mock("@/hooks/useKnowledgeBases", () => ({
  useKnowledgeBases: () => mocks.useKnowledgeBases(),
}));

vi.mock("@/features/knowledge/api/files", async () => ({
  ...(await vi.importActual("@/features/knowledge/api/files")),
  listKnowledgeBaseFiles: (...args: unknown[]) =>
    mocks.listKnowledgeBaseFiles(...args),
}));

vi.mock("@/lib/reading-workspace-api", async () => ({
  ...(await vi.importActual("@/lib/reading-workspace-api")),
  listReadingLibraryMaterials: (...args: unknown[]) =>
    mocks.listReadingLibraryMaterials(...args),
  ensureReadingMaterial: (...args: unknown[]) =>
    mocks.ensureReadingMaterial(...args),
}));

vi.mock("@/lib/reading-workspace-reuse", () => ({
  openOrReuseReadingWorkspace: (...args: unknown[]) =>
    mocks.openOrReuseReadingWorkspace(...args),
}));

vi.mock("@/features/knowledge/api/engines", async () => ({
  ...(await vi.importActual("@/features/knowledge/api/engines")),
  getEngineModelOptions: (...args: unknown[]) =>
    mocks.getEngineModelOptions(...args),
  getLlamaIndexConfig: (...args: unknown[]) =>
    mocks.getLlamaIndexConfig(...args),
  getNativePipelineConfig: (...args: unknown[]) =>
    mocks.getNativePipelineConfig(...args),
}));

vi.mock("@/lib/workspaces-api", async () => ({
  ...(await vi.importActual("@/lib/workspaces-api")),
  listWorkspaces: (...args: unknown[]) => mocks.listWorkspaces(...args),
}));

vi.mock("@/features/knowledge/api/catalog", async () => ({
  ...(await vi.importActual("@/features/knowledge/api/catalog")),
  listRagProviders: (...args: unknown[]) => mocks.listRagProviders(...args),
  listKnowledgeBases: (...args: unknown[]) => mocks.listKnowledgeBases(...args),
  updateKnowledgeBaseSubject: (...args: unknown[]) =>
    mocks.updateKnowledgeBaseSubject(...args),
}));

vi.mock("@/lib/notifications", () => ({
  notify: (...args: unknown[]) => mocks.notify(...args),
}));

vi.mock("@/lib/api", () => ({
  apiUrl: (p: string) => p,
  apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
}));

vi.mock("@/hooks/useEmbeddingModels", () => ({
  useEmbeddingModels: () => ({
    options: [{ profile_id: "p1", profile_name: "Default", model_id: "m1", label: "bge-m3", detail: "" }],
    selection: { profile_id: "p1", model_id: "m1" },
    setSelection: vi.fn(),
    loading: false,
    error: null,
  }),
}));

vi.mock("@/features/settings/store/SettingsStore", () => ({
  useSettings: () => ({ applying: false, draftRevision: 0 }),
}));

vi.mock("@/features/settings/store/useStagedSettings", () => ({
  useStagedSettings: <T,>(
    _key: string,
    live: T,
    setLive: React.Dispatch<React.SetStateAction<T>>,
  ) => [live, setLive] as const,
}));

vi.mock("@/features/settings/sections/ImageDescriptionModelSetting", () => ({
  ImageDescriptionModelSetting: () => <div data-testid="mock-img-desc" />,
}));

vi.mock("@/components/settings/MinerUEngineSettings", () => ({
  MinerUEngineSettings: () => <div data-testid="mock-mineru" />,
}));

vi.mock("@/components/knowledge/KbFilesTab", () => ({
  default: () => <div data-testid="mock-kb-files-tab">Files Tab</div>,
}));

vi.mock("@/components/knowledge/KbIndexingRun", () => ({
  default: () => <div data-testid="mock-kb-indexing-run" />,
}));

vi.mock("@/components/layout/instance-crumbs", () => ({
  KnowledgeBaseCrumb: () => <div data-testid="mock-kb-crumb" />,
}));

import KnowledgePage from "@/components/knowledge/KnowledgePage";
import KnowledgeBaseDetail from "@/components/knowledge/KnowledgeBaseDetail";
import CreateKbModal from "@/components/knowledge/CreateKbModal";
import KbSettingsSection from "@/components/knowledge/KbSettingsSection";
import KbIndexFailureBanner from "@/components/knowledge/KbIndexFailureBanner";
import EmbeddingModelSelector from "@/components/knowledge/EmbeddingModelSelector";
import DocumentParsingSettingsPage from "@/features/settings/sections/DocumentParsingSettingsSection";
import { DEFAULT_UPLOAD_POLICY, type KnowledgeBase } from "@/lib/knowledge-helpers";
import { inferMaterialSubject } from "@/lib/material-subjects";

function createDefaultKbHook(overrides?: Record<string, unknown>) {
  return {
    kbs: [],
    providers: [
      { id: "native", name: "Native Hybrid", description: "Vector + FTS5", configured: true },
      { id: "lightrag", name: "LightRAG", description: "Graph", configured: true },
      { id: "pageindex-oss", name: "PageIndex OSS", description: "Tree", configured: true },
    ],
    uploadPolicy: {
      extensions: [".pdf", ".md"],
      accept: ".pdf,.md",
      max_file_size_bytes: 50 * 1024 * 1024,
      allow_any_extension: false,
    },
    loading: false,
    error: null,
    setError: vi.fn(),
    tasksByKb: {},
    historyByKb: {},
    clearHistory: vi.fn(),
    refresh: vi.fn().mockResolvedValue(undefined),
    createKb: vi.fn().mockResolvedValue({ id: "account:kb:Calculus", task_id: "t-1" }),
    uploadFiles: vi.fn().mockResolvedValue({ task_id: "t-2" }),
    setDefault: vi.fn().mockResolvedValue(undefined),
    reindex: vi.fn().mockResolvedValue({}),
    retry: vi.fn().mockResolvedValue({}),
    deleteKb: vi.fn().mockResolvedValue(undefined),
    connectObsidian: vi.fn().mockResolvedValue(undefined),
    connectLinkedFolder: vi.fn().mockResolvedValue(undefined),
    linkFolder: vi.fn().mockResolvedValue(undefined),
    unlinkFolder: vi.fn().mockResolvedValue(undefined),
    syncLinkedFolder: vi.fn().mockResolvedValue(undefined),
    ...overrides,
  };
}

describe("Item ⑦ Materials & Knowledge Library Complete Redesign", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.localStorage.clear();
    window.history.replaceState({}, "", "/knowledge-bases");
    mocks.locale = "en";
    mocks.searchParams = new URLSearchParams();
    mocks.routeParams = {};
    mocks.listKnowledgeBaseFiles.mockResolvedValue([]);
    mocks.listReadingLibraryMaterials.mockResolvedValue({
      materials: [],
      counts: null,
    });
    mocks.ensureReadingMaterial.mockResolvedValue({
      available: true,
      material_id: "mat-1",
      reason: "",
      detail: "",
      reused: true,
    });
    mocks.openOrReuseReadingWorkspace.mockResolvedValue({
      workspace_id: "ws-read-1",
    });
    mocks.getEngineModelOptions.mockResolvedValue({
      embedding: {
        active: { profile_id: "p1", model_id: "m1" },
        options: [{ profile_id: "p1", model_id: "m1", label: "bge-m3", profile_name: "Default", model: "bge-m3", detail: "" }],
      },
    });
    mocks.listRagProviders.mockResolvedValue([
      { id: "native", name: "Native Hybrid", description: "Vector + FTS5", configured: true },
      { id: "lightrag", name: "LightRAG", description: "Graph", configured: true },
      { id: "pageindex-oss", name: "PageIndex OSS", description: "Tree", configured: true },
    ]);
    mocks.listKnowledgeBases.mockResolvedValue([]);
    mocks.updateKnowledgeBaseSubject.mockResolvedValue({
      kb_id: "account:kb:test",
      kb_name: "test",
      subject_id: "u_prob",
      subject_source: "user_override",
      rag_provider: "native",
      provenance_label: "",
    });
    const nativeCfg = {
      retrieval_profile: "hybrid",
      top_k: 5,
      chunk_size: 512,
      chunk_overlap: 50,
    };
    mocks.getLlamaIndexConfig.mockResolvedValue(nativeCfg);
    mocks.getNativePipelineConfig.mockResolvedValue(nativeCfg);
    mocks.listWorkspaces.mockResolvedValue([]);
    mocks.useKnowledgeBases.mockReturnValue(createDefaultKbHook());
  });

  afterEach(() => {
    cleanup();
  });

  it("P1-06 hides first-use guidance and retries when the initial shelf load fails", async () => {
    const refresh = vi.fn();
    mocks.useKnowledgeBases.mockReturnValue(createDefaultKbHook({ error: "Offline", hasLoaded: false, refresh }));
    render(<KnowledgePage />);
    expect(await screen.findByText("Offline")).toBeVisible();
    expect(screen.queryByTestId("materials-library-dropzone")).toBeNull();
    expect(screen.queryByText("Dismiss")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(refresh).toHaveBeenCalledWith({ force: true, showSpinner: true });
  });

  it.each([undefined, 0, 68])("P1-06 only fills the reported progress (%s)", async percentage => {
    const kbs = [{ name: "Mechanics", status: "processing", statistics: { raw_documents: 1 },
      progress: { stage: "processing_documents", progress_percent: percentage } }];
    mocks.useKnowledgeBases.mockReturnValue(createDefaultKbHook({ kbs }));
    mocks.listKnowledgeBaseFiles.mockResolvedValue([{ name: "notes.pdf", type: "file" }]);
    render(<KnowledgePage />);
    await screen.findByText("notes.pdf");
    if (percentage === undefined) {
      expect(screen.queryByRole("progressbar")).toBeNull();
    } else {
      const bar = screen.getByRole("progressbar");
      expect(bar).toHaveAttribute("aria-valuenow", String(percentage));
      expect((bar.firstElementChild as HTMLElement).style.width).toBe(`${percentage}%`);
    }
  });

  it("renders Materials Library in Chinese/English with zero engine tab and zero alpaca raster icons", async () => {
    mocks.locale = "zh";
    mocks.useKnowledgeBases.mockReturnValue(
      createDefaultKbHook({
        kbs: [
          {
            id: "account:kb:高数教材",
            name: "高数教材",
            status: "ready",
            is_default: true,
            statistics: { raw_documents: 1, rag_provider: "llamaindex" },
          },
        ],
      }),
    );
    mocks.listKnowledgeBaseFiles.mockResolvedValue([
      { name: "高等数学上册.pdf", size: 2048000, type: "file" },
    ]);
    mocks.listReadingLibraryMaterials.mockResolvedValue({
      materials: [
        {
          material_id: "mat-calc",
          filename: "高等数学上册.pdf",
          title: "高等数学上册",
          unit_count: 328,
          knowledge_base: "account:kb:高数教材",
        },
      ],
      counts: null,
    });

    const { container } = render(<KnowledgePage />);

    expect(
      screen.getByRole("heading", { name: "教材与资料库", level: 1 }),
    ).toBeInTheDocument();
    expect(screen.getByTestId("materials-import-btn")).toHaveTextContent(
      "导入教材 / 资料组",
    );
    expect(screen.queryByRole("tab", { name: /Knowledge engines|知识引擎/i })).toBeNull();
    expect(container.querySelector('img[src*="llamaindex.png"]')).toBeNull();
    expect(container.querySelector('img[src*="knowledge-engine-icons"]')).toBeNull();

    await waitFor(() => {
      expect(screen.getByText("高等数学上册.pdf")).toBeInTheDocument();
      expect(screen.getByText("328 页")).toBeInTheDocument();
    });
    expect(screen.getByTestId("work-card-subject-account:kb:高数教材")).toHaveTextContent("大学·高等数学");
    expect(screen.getByText("全文可检索")).toBeInTheDocument();
    expect(screen.getByTestId("work-card-read-account:kb:高数教材")).toHaveTextContent("打开阅读");
    expect(screen.getByTestId("work-card-ask-account:kb:高数教材")).toHaveTextContent("基于本书提问");
    expect(screen.getByTestId("work-card-manage-account:kb:高数教材")).toHaveTextContent("管理资料");
  });

  it("supports parsing progress, inline failure explanation with /settings/llm link, subject filters, and filename search", async () => {
    const retry = vi.fn().mockResolvedValue({});
    const kbs: KnowledgeBase[] = [
      {
        id: "account:kb:Mechanics Pack",
        name: "Mechanics Pack",
        status: "processing",
        statistics: { raw_documents: 1 },
        progress: { stage: "processing_documents", progress_percent: 68 },
      },
      {
        id: "account:kb:Organic Notes",
        name: "Organic Notes",
        status: "error",
        statistics: { raw_documents: 1 },
        progress: {
          stage: "error",
          error_code: "graphrag_embedding_endpoint_failed",
          error: "raw traceback should stay hidden",
        },
      },
    ];
    mocks.useKnowledgeBases.mockReturnValue(createDefaultKbHook({ kbs, retry }));
    mocks.listKnowledgeBaseFiles.mockImplementation(async (kbRef: string) => {
      if (kbRef === "account:kb:Mechanics Pack") {
        return [{ name: "mechanics_lecture.pdf", size: 1024, type: "file" }];
      }
      return [{ name: "organic_reactions.pdf", size: 2048, type: "file" }];
    });

    render(<KnowledgePage />);

    await waitFor(() => {
      expect(screen.getByText("mechanics_lecture.pdf")).toBeInTheDocument();
      expect(screen.getByText("organic_reactions.pdf")).toBeInTheDocument();
    });

    expect(screen.getByText("Parsing 68%")).toBeInTheDocument();
    const repairTrigger = screen.getByRole("button", {
      name: "Needs repair · View reason",
    });
    fireEvent.click(repairTrigger);
    expect(
      screen.getByText(
        "Could not reach the configured model endpoint. Check network or proxy settings.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/raw traceback/)).toBeNull();
    expect(
      screen.getByRole("link", { name: "Open AI model settings" }),
    ).toHaveAttribute("href", "/settings/llm");

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Repair index" }));
    });
    expect(retry).toHaveBeenCalledWith("account:kb:Organic Notes");

    // Subject filter
    fireEvent.click(screen.getByTestId("materials-filter-physics_general"));
    expect(screen.getByText("Mechanics Pack")).toBeInTheDocument();
    expect(screen.queryByText("Organic Notes")).toBeNull();

    // Reset filter & search by filename
    fireEvent.click(screen.getByTestId("materials-filter-all"));
    fireEvent.change(screen.getByTestId("materials-search-input"), {
      target: { value: "organic_reactions" },
    });
    expect(screen.getByText("Organic Notes")).toBeInTheDocument();
    expect(screen.queryByText("Mechanics Pack")).toBeNull();
  });

  it("opens reader and navigates to /chat?kb=... from work card action buttons", async () => {
    mocks.useKnowledgeBases.mockReturnValue(
      createDefaultKbHook({
        kbs: [
          {
            id: "account:kb:Linear Algebra",
            name: "Linear Algebra",
            status: "ready",
            statistics: { raw_documents: 1 },
          },
        ],
      }),
    );
    mocks.listKnowledgeBaseFiles.mockResolvedValue([
      { name: "Strang_Linear_Algebra.pdf", size: 4096, type: "file" },
    ]);

    render(<KnowledgePage />);
    await waitFor(() => {
      expect(screen.getByText("Strang_Linear_Algebra.pdf")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByTestId("work-card-ask-account:kb:Linear Algebra"));
    expect(mocks.push).toHaveBeenCalledWith(
      expect.stringMatching(/^\/chat\?kb=account%3Akb%3ALinear(%20|\+)Algebra/),
    );

    const readBtn = screen.getByTestId("work-card-read-account:kb:Linear Algebra");
    await act(async () => {
      fireEvent.click(readBtn);
    });
    expect(mocks.ensureReadingMaterial).toHaveBeenCalledWith({
      kb_name: "account:kb:Linear Algebra",
      document_key: "Strang_Linear_Algebra.pdf",
      title: "Strang_Linear_Algebra.pdf",
    });
    expect(mocks.push).toHaveBeenCalledWith(
      expect.stringContaining("/learning/reading/ws-read-1?material=mat-1"),
    );
  });

  it("auto-imports dropped PDFs and preserves ?create=textbook Escape URL cleanup", async () => {
    const createKb = vi
      .fn()
      .mockResolvedValue({ id: "account:kb:Electromagnetism", task_id: "t-9" });
    mocks.useKnowledgeBases.mockReturnValue(createDefaultKbHook({ createKb }));

    const { rerender } = render(<KnowledgePage />);
    const dropzone = screen.getByTestId("materials-library-dropzone");
    const pdf = new File(["pdf-bytes"], "Electromagnetism.pdf", {
      type: "application/pdf",
    });

    await act(async () => {
      fireEvent.drop(dropzone, {
        dataTransfer: {
          types: ["Files"],
          files: [pdf],
        },
      });
    });

    await waitFor(() => {
      expect(createKb).toHaveBeenCalledWith(
        expect.objectContaining({
          name: "Electromagnetism",
          provider: "native",
          files: [pdf],
        }),
      );
      expect(createKb.mock.calls[0][0].storageWorkspaceId).toBeUndefined();
    });

    // ?create=textbook contract
    mocks.searchParams = new URLSearchParams("create=textbook");
    rerender(<KnowledgePage />);
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toBeInTheDocument();
    fireEvent.keyDown(dialog, { key: "Escape" });
    expect(mocks.replace).toHaveBeenCalledWith("/knowledge-bases", {
      scroll: false,
    });
  });

  it("redirects legacy ?section=engines and ?engine=... URLs to /settings/knowledge?advanced=engines", async () => {
    mocks.searchParams = new URLSearchParams("section=engines");
    const first = render(<KnowledgePage />);

    await waitFor(() => {
      expect(mocks.replace).toHaveBeenCalledWith(
        "/settings/knowledge?advanced=engines",
        { scroll: false },
      );
    });

    first.unmount();
    mocks.replace.mockClear();
    mocks.searchParams = new URLSearchParams("engine=llamaindex");
    render(<KnowledgePage />);

    await waitFor(() => {
      expect(mocks.replace).toHaveBeenCalledWith(
        "/settings/knowledge?advanced=engines",
        { scroll: false },
      );
    });
  });

  it("keeps advanced sources and versions collapsed by default in KnowledgeBaseDetail", async () => {
    mocks.listKnowledgeBaseFiles.mockResolvedValue([
      { name: "Calculus.pdf", size: 1000, type: "file" },
    ]);
    mocks.listReadingLibraryMaterials.mockResolvedValue({
      materials: [
        {
          material_id: "mat-2",
          filename: "Calculus.pdf",
          title: "Calculus",
          unit_count: 210,
          knowledge_base: "account:kb:Calculus",
        },
      ],
      counts: null,
    });

    render(
      <KnowledgeBaseDetail
        kb={{
          id: "account:kb:Calculus",
          name: "Calculus",
          status: "ready",
          statistics: { raw_documents: 1, rag_provider: "llamaindex" },
        }}
        uploadPolicy={DEFAULT_UPLOAD_POLICY}
        history={[]}
        onCreate={vi.fn()}
        onUpload={vi.fn()}
        onLinkFolder={vi.fn()}
        onUnlinkFolder={vi.fn()}
        onSyncFolder={vi.fn()}
        onReindex={vi.fn()}
        onRetry={vi.fn()}
        onSetDefault={vi.fn()}
        onDelete={vi.fn()}
        onClearHistory={vi.fn()}
        onBack={vi.fn()}
      />,
    );

    expect(
      screen.getByRole("button", { name: "Materials Library" }),
    ).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByText(/210 pages/)).toBeInTheDocument();
    });
    expect(screen.queryByText(/llamaindex/i)).toBeNull();
    expect(screen.queryByText(/chunks/i)).toBeNull();

    const advanced = screen.getByTestId(
      "kb-detail-advanced",
    ) as HTMLDetailsElement;
    expect(advanced.open).toBe(false);
    expect(
      within(advanced).getByRole("button", { name: "Index versions", hidden: true }),
    ).toBeInTheDocument();
  });

  it("houses Knowledge Engines in DocumentParsingSettingsSection under a default-collapsed fold and auto-opens on ?advanced=engines, ?engines=1, or #retrieval-engines", async () => {
    mocks.apiFetch.mockResolvedValue({
      ok: true,
      json: async () => ({
        engine: "text_only",
        image_description_model: null,
        engines: {},
        available_engines: [
          { id: "text_only", name: "Text-only", description: "", needs_local_models: false, available: true },
          { id: "mineru", name: "MinerU", description: "", needs_local_models: true, available: false },
        ],
        readiness: {},
        installable: ["mineru"],
        mineru: { api_token_set: false },
      }),
    });

    const firstRender = render(<DocumentParsingSettingsPage />);
    const fold = await screen.findByTestId("settings-knowledge-engines-fold");
    expect((fold as HTMLDetailsElement).open).toBe(false);
    expect(mocks.listRagProviders).not.toHaveBeenCalled();

    firstRender.unmount();
    window.history.replaceState({}, "", "/settings/knowledge?advanced=engines");

    const secondRender = render(<DocumentParsingSettingsPage />);
    const autoOpenFold = await screen.findByTestId(
      "settings-knowledge-engines-fold",
    );
    expect((autoOpenFold as HTMLDetailsElement).open).toBe(true);
    await waitFor(() => {
      expect(screen.getByTestId("retrieval-engines-panel")).toBeInTheDocument();
    });
    expect(mocks.listRagProviders).toHaveBeenCalled();

    // Legacy ?engines=1 fallback auto-open
    secondRender.unmount();
    mocks.listRagProviders.mockClear();
    window.history.replaceState({}, "", "/settings/knowledge?engines=1");
    const legacyParamRender = render(<DocumentParsingSettingsPage />);
    const legacyFold = await screen.findByTestId(
      "settings-knowledge-engines-fold",
    );
    expect((legacyFold as HTMLDetailsElement).open).toBe(true);
    await waitFor(() => {
      expect(mocks.listRagProviders).toHaveBeenCalled();
    });

    // Hash #retrieval-engines fallback auto-open
    legacyParamRender.unmount();
    mocks.listRagProviders.mockClear();
    window.history.replaceState({}, "", "/settings/knowledge#retrieval-engines");
    render(<DocumentParsingSettingsPage />);
    const hashFold = await screen.findByTestId(
      "settings-knowledge-engines-fold",
    );
    expect((hashFold as HTMLDetailsElement).open).toBe(true);
    await waitFor(() => {
      expect(mocks.listRagProviders).toHaveBeenCalled();
    });
  });

  it("removes TARN copy, folds advanced engine options in CreateKbModal, and folds technical paths in KbSettingsSection", async () => {
    const onCreate = vi.fn().mockResolvedValue(undefined);
    render(
      <CreateKbModal
        isOpen
        onClose={vi.fn()}
        providers={[
          { id: "llamaindex", name: "LlamaIndex", description: "Vector", configured: true },
        ]}
        uploadPolicy={DEFAULT_UPLOAD_POLICY}
        onCreate={onCreate}
        onConnectLinkedFolder={vi.fn()}
        onConnectObsidian={vi.fn()}
        initialFiles={[new File(["x"], "Quantum_Physics.pdf", { type: "application/pdf" })]}
      />,
    );

    expect(screen.queryByText(/TARN/i)).toBeNull();
    expect(screen.getByPlaceholderText("e.g. Calculus I / Mechanics Notes")).toHaveValue(
      "Quantum_Physics",
    );
    expect(screen.getByRole("textbox", { name: "Material pack name" })).toHaveValue("Quantum_Physics");
    // Opening CreateKbModal must NOT eagerly preload native pipeline config while folded.
    expect(mocks.getNativePipelineConfig).not.toHaveBeenCalled();
    const advancedDetails = screen
      .getByText(/Advanced: Retrieval engine/i)
      .closest("details") as HTMLDetailsElement;
    expect(advancedDetails).toBeTruthy();
    expect(advancedDetails.open).toBe(false);
    advancedDetails.open = true;
    fireEvent(advancedDetails, new Event("toggle"));
    await waitFor(() => {
      expect(mocks.getNativePipelineConfig).toHaveBeenCalled();
    });

    render(
      <KbSettingsSection
        kb={{
          id: "account:kb:Quantum_Physics",
          name: "Quantum_Physics",
          path: "/data/kbs/quantum",
          statistics: { rag_provider: "llamaindex" },
        }}
        onSetDefault={vi.fn()}
        onDelete={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(mocks.listWorkspaces).toHaveBeenCalled();
    });
    const techFold = screen.getByTestId("kb-settings-tech-info") as HTMLDetailsElement;
    expect(techFold.open).toBe(false);
    expect(within(techFold).getByText("/data/kbs/quantum")).toBeInTheDocument();
  });

  it("preserves kbDocCount fallback, Ask, and Open reader when listKnowledgeBaseFiles rejects", async () => {
    mocks.useKnowledgeBases.mockReturnValue(
      createDefaultKbHook({
        kbs: [
          {
            id: "account:kb:Physics",
            name: "Physics",
            status: "ready",
            statistics: { raw_documents: 3 },
          },
        ],
      }),
    );
    mocks.listKnowledgeBaseFiles.mockRejectedValue(
      new Error("files endpoint 500"),
    );
    mocks.listReadingLibraryMaterials.mockResolvedValue({
      materials: [
        {
          material_id: "mat-physics",
          filename: "University_Physics.pdf",
          title: "University Physics",
          unit_count: 120,
          knowledge_base: "account:kb:Physics",
        },
      ],
      counts: null,
    });

    render(<KnowledgePage />);

    await waitFor(() => {
      expect(screen.getByText("120 pages")).toBeInTheDocument();
    });
    expect(screen.getByText("Full text ready")).toBeInTheDocument();
    expect(screen.getByText("3 files")).toBeInTheDocument();
    expect(screen.queryByText("No files yet")).toBeNull();

    const askBtn = screen.getByTestId("work-card-ask-account:kb:Physics");
    const readBtn = screen.getByTestId("work-card-read-account:kb:Physics");
    expect(askBtn).toBeEnabled();
    expect(readBtn).toBeEnabled();

    await act(async () => {
      fireEvent.click(readBtn);
    });
    expect(mocks.openOrReuseReadingWorkspace).toHaveBeenCalledWith({
      title: "Physics",
      material_ids: ["mat-physics"],
    });
    expect(mocks.push).toHaveBeenCalledWith(
      expect.stringContaining("/learning/reading/ws-read-1?material=mat-physics"),
    );
  });

  it("blocks 0-byte PDF quick import, notifies user, and filters 0-byte files from mixed drops", async () => {
    const createKb = vi
      .fn()
      .mockResolvedValue({ id: "account:kb:real", task_id: "t-10" });
    mocks.useKnowledgeBases.mockReturnValue(createDefaultKbHook({ createKb }));

    const { unmount } = render(<KnowledgePage />);
    const dropzone = screen.getByTestId("materials-library-dropzone");
    const emptyPdf = new File([], "empty.pdf", { type: "application/pdf" });

    await act(async () => {
      fireEvent.drop(dropzone, {
        dataTransfer: {
          types: ["Files"],
          files: [emptyPdf],
        },
      });
    });

    expect(createKb).not.toHaveBeenCalled();
    expect(mocks.notify).toHaveBeenCalledWith(
      "Empty (0-byte) files cannot be auto-imported. Choose a non-empty file.",
      { tone: "info" },
    );
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toBeInTheDocument();
    expect(
      within(dialog).getByPlaceholderText("e.g. Calculus I / Mechanics Notes"),
    ).toHaveValue("");
    expect(within(dialog).queryByText("empty.pdf")).toBeNull();

    unmount();
    vi.clearAllMocks();
    mocks.listKnowledgeBaseFiles.mockResolvedValue([]);
    mocks.listReadingLibraryMaterials.mockResolvedValue({
      materials: [],
      counts: null,
    });
    mocks.useKnowledgeBases.mockReturnValue(createDefaultKbHook({ createKb }));

    render(<KnowledgePage />);
    const mixedDropzone = screen.getByTestId("materials-library-dropzone");
    const realPdf = new File(["real-data"], "real.pdf", {
      type: "application/pdf",
    });

    await act(async () => {
      fireEvent.drop(mixedDropzone, {
        dataTransfer: {
          types: ["Files"],
          files: [emptyPdf, realPdf],
        },
      });
    });

    expect(mocks.notify).toHaveBeenCalledWith(
      "Empty (0-byte) files cannot be auto-imported. Choose a non-empty file.",
      { tone: "info" },
    );
    await waitFor(() => {
      expect(createKb).toHaveBeenCalledWith(
        expect.objectContaining({
          name: "real",
          provider: "native",
          files: [realPdf],
        }),
      );
    });
  });

  it("renders detailAddBtn and /settings/llm links on KbIndexFailureBanner and EmbeddingModelSelector", async () => {
    mocks.locale = "zh";
    mocks.listKnowledgeBaseFiles.mockResolvedValue([]);
    mocks.listReadingLibraryMaterials.mockResolvedValue({
      materials: [],
      counts: null,
    });

    const { unmount } = render(
      <KnowledgeBaseDetail
        kb={{
          id: "account:kb:Math",
          name: "Math",
          status: "ready",
          statistics: { raw_documents: 0, rag_provider: "llamaindex" },
        }}
        uploadPolicy={DEFAULT_UPLOAD_POLICY}
        history={[]}
        onCreate={vi.fn()}
        onUpload={vi.fn()}
        onLinkFolder={vi.fn()}
        onUnlinkFolder={vi.fn()}
        onSyncFolder={vi.fn()}
        onReindex={vi.fn()}
        onRetry={vi.fn()}
        onSetDefault={vi.fn()}
        onDelete={vi.fn()}
        onClearHistory={vi.fn()}
        onBack={vi.fn()}
      />,
    );

    expect(screen.getByTestId("kb-detail-add-btn")).toHaveTextContent("添加资料");

    unmount();
    mocks.locale = "en";

    render(
      <div>
        <KbIndexFailureBanner
          kb={{
            id: "account:kb:Broken",
            name: "Broken",
            status: "error",
            progress: {
              stage: "error",
              error_code: "graphrag_embedding_endpoint_failed",
            },
          }}
        />
        <EmbeddingModelSelector
          catalog={{
            options: [],
            selection: null,
            setSelection: vi.fn(),
            loading: false,
            error: null,
          }}
        />
      </div>,
    );

    expect(
      screen.getByRole("link", { name: "Open AI model settings" }),
    ).toHaveAttribute("href", "/settings/llm");
    expect(
      screen.getByRole("link", {
        name: "Configure an embedding model in Settings first.",
      }),
    ).toHaveAttribute("href", "/settings/llm?service=embedding");
  });

  it("classifies Zhejiang probability textbook as u_prob, hides ghost provenance on personal KBs, supports 1-click inline subject picker, and renders honest 3-state readiness badges", async () => {
    mocks.locale = "zh";
    mocks.useKnowledgeBases.mockReturnValue(
      createDefaultKbHook({
        kbs: [
          {
            id: "account:kb:概率论与数理统计(浙大四版)",
            name: "概率论与数理统计(浙大四版)",
            status: "ready",
            assigned: false,
            provenance_label: "初中数学",
            metadata: {
              rag_provider: "native",
              readiness_state: "smart_toc_ready",
              searchable_text_ratio: 0.01,
              outline_count: 14,
            },
            statistics: { raw_documents: 1, rag_provider: "native" },
          },
          {
            id: "account:kb:ScannedUnindexed",
            name: "扫描讲义",
            status: "ready",
            metadata: {
              rag_provider: "native",
              readiness_state: "scan_unindexed",
              searchable_text_ratio: 0.0,
              outline_count: 0,
            },
            statistics: { raw_documents: 1, rag_provider: "native" },
          },
        ],
      }),
    );
    mocks.listKnowledgeBaseFiles.mockResolvedValue([
      { name: "概率论与数理统计(浙大四版).pdf", size: 4096, type: "file" },
    ]);

    const { unmount } = render(<KnowledgePage />);

    const probBadge = await screen.findByTestId(
      "work-card-subject-account:kb:概率论与数理统计(浙大四版)",
    );
    expect(probBadge).toHaveTextContent("大学·概率统计");
    expect(probBadge.textContent).not.toContain("初中数学");

    const tocBadge = screen.getByTestId(
      "work-card-readiness-account:kb:概率论与数理统计(浙大四版)",
    );
    expect(tocBadge).toHaveAttribute("data-readiness-state", "smart_toc_ready");
    expect(tocBadge).toHaveTextContent("智能目录已就绪");

    const scanBadge = screen.getByTestId(
      "work-card-readiness-account:kb:ScannedUnindexed",
    );
    expect(scanBadge).toHaveAttribute("data-readiness-state", "scan_unindexed");
    expect(scanBadge).toHaveTextContent("扫描版未建目录");
    expect(screen.queryByText("全文可检索")).toBeNull();

    unmount();

    const onUpdateSubject = vi.fn().mockResolvedValue(undefined);
    render(
      <KnowledgeBaseDetail
        kb={{
          id: "account:kb:概率论与数理统计(浙大四版)",
          name: "概率论与数理统计(浙大四版)",
          status: "ready",
          assigned: false,
          provenance_label: "初中数学",
          metadata: {
            rag_provider: "native",
            readiness_state: "smart_toc_ready",
            searchable_text_ratio: 0.01,
            outline_count: 14,
          },
          statistics: { raw_documents: 1, rag_provider: "native" },
        }}
        uploadPolicy={DEFAULT_UPLOAD_POLICY}
        history={[]}
        onCreate={vi.fn()}
        onUpload={vi.fn()}
        onLinkFolder={vi.fn()}
        onUnlinkFolder={vi.fn()}
        onSyncFolder={vi.fn()}
        onReindex={vi.fn()}
        onRetry={vi.fn()}
        onSetDefault={vi.fn()}
        onDelete={vi.fn()}
        onUpdateSubject={onUpdateSubject}
        onClearHistory={vi.fn()}
        onBack={vi.fn()}
      />,
    );

    // Personal KB with assigned: false MUST NOT display ghost provenance pill
    expect(screen.queryByTestId("kb-detail-provenance-badge")).toBeNull();
    expect(screen.queryByText("初中数学")).toBeNull();

    // Header subject pill opens grouped picker and persists 1-click update
    const pickerBtn = screen.getByTestId("kb-detail-subject-picker-btn");
    expect(pickerBtn).toHaveTextContent("大学·概率统计");
    fireEvent.click(pickerBtn);
    const menu = screen.getByTestId("kb-detail-subject-picker-menu");
    expect(menu).toBeInTheDocument();

    await act(async () => {
      fireEvent.click(screen.getByTestId("kb-subject-option-u_calc"));
    });
    expect(onUpdateSubject).toHaveBeenCalledWith(
      "account:kb:概率论与数理统计(浙大四版)",
      "u_calc",
    );
    expect(screen.getByTestId("kb-detail-subject-picker-btn")).toHaveTextContent(
      "大学·高等数学",
    );
  });

  it("classifies non-math junior/high school textbooks without being swallowed by bare grade or curriculum tokens", () => {
    expect(inferMaterialSubject("高中物理必修一")).toBe("h_phys");
    expect(inferMaterialSubject("高一物理")).toBe("h_phys");
    expect(inferMaterialSubject("选择性必修一物理")).toBe("h_phys");
    expect(inferMaterialSubject("高二化学")).toBe("h_chem");
    expect(inferMaterialSubject("高中生物必修一")).toBe("h_bio");
    expect(inferMaterialSubject("初二物理")).toBe("j_phys");
    expect(inferMaterialSubject("初三化学")).toBe("j_chem");

    expect(inferMaterialSubject("高中数学")).toBe("h_math");
    expect(inferMaterialSubject("高一数学")).toBe("h_math");
    expect(inferMaterialSubject("人教A版数学必修一")).toBe("h_math");
    expect(inferMaterialSubject("必修一")).toBe("h_math");
    expect(inferMaterialSubject("初中数学七年级上册")).toBe("j_math");
    expect(inferMaterialSubject("概率论与数理统计(浙大四版)")).toBe("u_prob");
    expect(inferMaterialSubject("高等数学(同济七版)")).toBe("u_calc");
    expect(inferMaterialSubject("线性代数(居余马)")).toBe("u_linalg");
    expect(inferMaterialSubject("未知自定义资料")).toBe("general");
  });

  it("renders scan_unindexed readiness without repair false alarm and routes repair by KB state (reindex vs retry)", async () => {
    const retry = vi.fn().mockResolvedValue({});
    const reindex = vi.fn().mockResolvedValue({});
    const kbs: KnowledgeBase[] = [
      {
        id: "account:kb:ProbScanClean",
        name: "ProbScanClean",
        status: "ready",
        metadata: {
          rag_provider: "native",
          readiness_state: "scan_unindexed",
          searchable_text_ratio: 0,
        },
        statistics: {
          raw_documents: 1,
          rag_provider: "native",
          needs_reindex: false,
        },
      },
      {
        id: "account:kb:MismatchNeedsReindex",
        name: "MismatchNeedsReindex",
        status: "ready",
        metadata: {
          rag_provider: "native",
          embedding_mismatch: true,
        },
        statistics: {
          raw_documents: 2,
          rag_provider: "native",
          needs_reindex: true,
        },
      },
      {
        id: "account:kb:ErroredKb",
        name: "ErroredKb",
        status: "error",
        metadata: {
          rag_provider: "native",
        },
        statistics: {
          raw_documents: 1,
          rag_provider: "native",
        },
      },
    ];

    mocks.useKnowledgeBases.mockReturnValue(
      createDefaultKbHook({ kbs, retry, reindex }),
    );
    mocks.listKnowledgeBaseFiles.mockResolvedValue([
      { name: "textbook.pdf", size: 4096, type: "file" },
    ]);

    render(<KnowledgePage />);

    // 1. Clean scanned KB shows scan_unindexed readiness button and NO repair state.
    const cleanCard = await screen.findByTestId(
      "textbook-work-card-account:kb:ProbScanClean",
    );
    const scanBtn = await within(cleanCard).findByTestId(
      "work-card-readiness-account:kb:ProbScanClean",
    );
    expect(scanBtn).toHaveAttribute("data-readiness-state", "scan_unindexed");
    expect(within(cleanCard).queryByText("Needs repair · View reason")).toBeNull();

    // 2. Ready KB with embedding_mismatch + needs_reindex shows model-unavailable reason + settings link,
    // and clicking "Repair index" routes to reindex() instead of retry() (avoiding /retry 409 deadlock).
    const mismatchCard = screen.getByTestId(
      "textbook-work-card-account:kb:MismatchNeedsReindex",
    );
    fireEvent.click(
      within(mismatchCard).getByRole("button", { name: /Needs repair/i }),
    );
    expect(
      within(mismatchCard).getByText(
        "The embedding or indexing model is unavailable. Check your model settings and retry.",
      ),
    ).toBeInTheDocument();
    expect(
      within(mismatchCard).getByRole("link", { name: "Open AI model settings" }),
    ).toHaveAttribute("href", "/settings/llm");

    await act(async () => {
      fireEvent.click(
        within(mismatchCard).getByRole("button", { name: "Repair index" }),
      );
    });
    expect(reindex).toHaveBeenCalledWith("account:kb:MismatchNeedsReindex", undefined, undefined);
    expect(retry).not.toHaveBeenCalled();

    // 3. True error-state KB clicking "Repair index" still routes to retry().
    const errorCard = screen.getByTestId("textbook-work-card-account:kb:ErroredKb");
    fireEvent.click(
      within(errorCard).getByRole("button", { name: /Needs repair/i }),
    );
    await act(async () => {
      fireEvent.click(
        within(errorCard).getByRole("button", { name: "Repair index" }),
      );
    });
    expect(retry).toHaveBeenCalledWith("account:kb:ErroredKb");
    expect(reindex).toHaveBeenCalledTimes(1);
  });
});
