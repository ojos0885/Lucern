import { apiFetch, apiUrl } from "@/lib/api";
import { activeWorkspaceId } from "@/lib/workspace-scope";

export type BrowserStrategy = "auto" | "app_gateway" | "system" | "direct" | "local_proxy";

export type LectureProvider =
  | "youtube"
  | "bilibili"
  | "mooc"
  | "baidu_pan"
  | "quark_pan"
  | "xuetangx"
  | "chaoxing"
  | "coursera"
  | "edx"
  | "yuketang"
  | "ocw"
  | "open163"
  | "smartedu"
  | "trusted"
  | "local";

export function isSplitScreenOnlyProvider(provider?: string | null): boolean {
  return (
    provider === "bilibili" ||
    provider === "mooc" ||
    provider === "baidu_pan" ||
    provider === "quark_pan" ||
    provider === "xuetangx" ||
    provider === "chaoxing" ||
    provider === "coursera" ||
    provider === "edx" ||
    provider === "yuketang" ||
    provider === "ocw" ||
    provider === "open163" ||
    provider === "smartedu" ||
    provider === "trusted"
  );
}

export interface BrowserDiagnosticCheck {
  id: "backend_auth" | "gateway_service" | "local_proxy" | "youtube_reachability";
  status: "ok" | "warn" | "error";
  latency_ms?: number | null;
  detail_code: string;
}

export interface BrowserDiagnostics {
  overall: "healthy" | "degraded" | "unreachable";
  strategy: BrowserStrategy;
  active_route: "system_proxy" | "local_proxy" | "direct";
  active_port?: number | null;
  fallback_active?: boolean;
  latency_ms?: number | null;
  error_code?: string | null;
  local_proxy_ports: number[];
  system_proxy_configured: boolean;
  gateway_mode: "inherit" | "direct" | "local_proxy" | "smart_domestic_direct";
  checks: BrowserDiagnosticCheck[];
}

export interface BrowserRepairResponse {
  repaired: boolean;
  actions_taken: string[];
  diagnostics: BrowserDiagnostics;
}

export interface LearningBrowserVideo {
  lectureKey?: string;
  navigationId?: number;
  boardGeneration?: number;
  url: string;
  seconds: number;
  provider?: LectureProvider;
  bvid?: string;
  episode?: number;
}

export interface LearningBrowserState {
  url: string;
  title: string;
  loading: boolean;
  canGoBack: boolean;
  canGoForward: boolean;
  error: string;
  errorDetail?: string;
  network: string;
  activeRoute?: string;
  activePort?: number | null;
  fallbackActive?: boolean;
  filteredCount?: number;
  academicProtectedCount?: number;
  focusMode?: boolean;
  focusAutoFallback?: boolean;
  resourceGuardLevel?: "NORMAL" | "PRESSURE" | "CRITICAL" | "SUSPENDED" | string;
  intranetActive?: boolean;
  pendingSsoHost?: string;
  pendingSsoUrl?: string;
  trustedSites?: Array<{ host: string; routing: "auto" | "direct" | "follow" }>;
  campusIntranetSites?: Array<{ origin: string; protocol: string; host: string; port: number }>;
  autoBoardEnabled?: boolean;
  filters?: { focusMode?: boolean; politics?: boolean; entertainment?: boolean; reveal?: boolean };
  video: LearningBrowserVideo | null;
}

export interface LearningBrowserFrame {
  base64: string;
  mimeType: string;
  dataUrl: string;
  seconds?: number;
  subtitleText?: string;
  cropMode?: "video" | "iframe" | "viewport";
}

export interface LearningBrowserAudioChunk {
  base64: string;
  mimeType: string;
  startSeconds: number;
  endSeconds: number;
  captureSource?: "video_stream" | "desktop_loopback";
}

export interface LearningBrowserPlayerState {
  playing: boolean;
  currentTime: number;
  duration: number;
  subtitleText?: string;
}

export interface LearningBrowserResult {
  ok: boolean;
  seconds?: number;
  reason?: "not_ready" | "target_changed" | "user_scrubbed" | "timeout";
  error?: string;
  state?: LearningBrowserState;
  video?: LearningBrowserVideo & { title: string };
  frame?: LearningBrowserFrame;
  audio?: LearningBrowserAudioChunk;
  player?: LearningBrowserPlayerState;
  title?: string;
  diagnostics?: BrowserDiagnostics;
  repair?: BrowserRepairResponse;
}

export interface BrowserSidecarContext {
  workspace_id: string;
  material_id: string;
  provider: LectureProvider;
  bvid: string;
  episode: number;
  title: string;
  canonical_url: string;
}

export interface LectureSegment {
  start: number;
  end?: number;
  clock?: string;
  text: string;
  source?: string;
}

export interface LectureChapter {
  index: number;
  start_seconds: number;
  end_seconds: number;
  clock: string;
  end_clock: string;
  title: string;
  summary: string;
  key_points: string[];
  keywords: string[];
  segment_count?: number;
}

export interface LectureConceptNode {
  id: string;
  label: string;
  summary?: string;
  kind: "root" | "chapter" | "concept" | "blackboard";
  timestamp_seconds: number;
  clock: string;
}

export interface LectureConceptMap {
  title: string;
  nodes: LectureConceptNode[];
  edges: Array<{ source: string; target: string }>;
  mermaid: string;
}

export interface LectureDigestResponse {
  title: string;
  provider: LectureProvider;
  segment_count: number;
  duration_seconds: number;
  duration_clock: string;
  executive_summary: string;
  key_takeaways: string[];
  chapters: LectureChapter[];
  concept_map: LectureConceptMap;
  segments: LectureSegment[];
  llm_enhanced: boolean;
  generation_mode?: "llm_structured" | "deterministic_fallback" | string;
}

export interface LectureTranscribeChunkResponse {
  ok: boolean;
  engine: string;
  text: string;
  segments: LectureSegment[];
  message: string;
}

export interface LectureGenerateCardsResponse {
  staged_count: number;
  created_count: number;
  origin_ref?: string;
  cards: Array<{
    draft_id: string;
    question_id: string;
    timestamp_seconds: number;
    clock: string;
    section_title: string;
    question: string;
    correct_answer: string;
    explanation: string;
  }>;
  practice_href: string;
  llm_enhanced: boolean;
}

export interface LectureBlackboardToCardResponse {
  ok: boolean;
  saved: boolean;
  vision_used: boolean;
  vision_required: boolean;
  timestamp_seconds: number;
  clock: string;
  extracted_ocr: string;
  card: {
    question_id: string;
    timestamp_seconds: number;
    clock: string;
    section_title: string;
    question: string;
    correct_answer: string;
    explanation: string;
  } | null;
  practice_href?: string;
  message: string;
}

export interface LectureSaveToLibraryResponse {
  ok: boolean;
  material_id: string;
  workspace_id: string;
  title: string;
  char_count: number;
  chapter_count: number;
  segment_count: number;
  read_href: string;
}

type BrowserStudyBindingRequest = {
  url: string;
  title?: string;
  provider?: LectureProvider;
  bvid?: string;
  episode?: number;
};
export async function openBrowserSidecarStudy(payload: BrowserStudyBindingRequest & { create: false }): Promise<BrowserSidecarContext | null>;
export async function openBrowserSidecarStudy(payload: BrowserStudyBindingRequest & { create?: true }): Promise<BrowserSidecarContext>;
export async function openBrowserSidecarStudy(payload: BrowserStudyBindingRequest & { create?: boolean }): Promise<BrowserSidecarContext | null> {
  const res = await apiFetch(apiUrl("/api/reading/browser-sidecar/open"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (res.status === 404 && payload.create === false) return null;
  if (!res.ok) {
    throw new Error("browser_sidecar_open_failed");
  }
  return (await res.json()) as BrowserSidecarContext;
}

export async function transcribeLectureAudioChunk(payload: {
  audio_base64: string;
  mime_type?: string;
  start_seconds?: number;
  language?: string;
}): Promise<LectureTranscribeChunkResponse> {
  const res = await apiFetch(apiUrl("/api/reading/browser-sidecar/transcribe-chunk"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw new Error("lecture_transcribe_failed");
  }
  return (await res.json()) as LectureTranscribeChunkResponse;
}

export async function buildLectureDigest(payload: {
  workspace_id?: string;
  include_saved?: boolean;
  expected_updated_at?: number;
  title: string;
  provider?: LectureProvider;
  material_id?: string;
  segments?: LectureSegment[];
  raw_transcript?: string;
  blackboard_notes?: Array<{
    timestamp_seconds: number;
    text?: string;
    ocr_text?: string;
    context_transcript?: string;
  }>;
  board_timestamps?: number[];
  window_seconds?: number;
  language?: string;
  enhance_with_llm?: boolean;
}): Promise<LectureDigestResponse> {
  const res = await apiFetch(apiUrl("/api/reading/browser-sidecar/digest"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw new Error("lecture_digest_failed");
  }
  return (await res.json()) as LectureDigestResponse;
}

export async function generateLectureFsrsCards(payload: {
  title: string;
  source_url?: string;
  provider?: LectureProvider;
  material_id?: string;
  chapters?: LectureChapter[];
  segments?: LectureSegment[];
  raw_transcript?: string;
  blackboard_notes?: Array<{
    timestamp_seconds: number;
    text?: string;
    ocr_text?: string;
    context_transcript?: string;
  }>;
  limit?: number;
  language?: string;
  use_llm?: boolean;
}): Promise<LectureGenerateCardsResponse> {
  const res = await apiFetch(apiUrl("/api/reading/browser-sidecar/generate-cards"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw new Error("lecture_generate_cards_failed");
  }
  return (await res.json()) as LectureGenerateCardsResponse;
}

export async function captureBlackboardToCard(payload: {
  title: string;
  source_url?: string;
  provider?: LectureProvider;
  material_id?: string;
  timestamp_seconds: number;
  image_base64: string;
  context_transcript?: string;
  save_to_fsrs?: boolean;
  language?: string;
}): Promise<LectureBlackboardToCardResponse> {
  const res = await apiFetch(apiUrl("/api/reading/browser-sidecar/blackboard-to-card"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw new Error("lecture_blackboard_to_card_failed");
  }
  return (await res.json()) as LectureBlackboardToCardResponse;
}

export async function saveLectureToLibrary(payload: {
  include_saved?: boolean;
  expected_updated_at?: number;
  title: string;
  source_url?: string;
  provider?: LectureProvider;
  workspace_id?: string;
  source_material_id?: string;
  chapters?: LectureChapter[];
  segments?: LectureSegment[];
  raw_transcript?: string;
  blackboard_notes?: Array<{
    timestamp_seconds: number;
    text?: string;
    ocr_text?: string;
  }>;
  concept_map?: LectureConceptMap | null;
  language?: string;
}): Promise<LectureSaveToLibraryResponse> {
  const res = await apiFetch(apiUrl("/api/reading/browser-sidecar/save-to-library"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new Error(body?.detail?.stage === "workspace" ? "lecture_workspace_pending" : "lecture_save_to_library_failed");
  }
  const result = (await res.json()) as LectureSaveToLibraryResponse;
  if (!result.ok || !result.read_href || !result.material_id ||
      (payload.workspace_id && result.workspace_id !== payload.workspace_id)) {
    throw new Error("lecture_save_to_library_failed");
  }
  return result;
}

export function cleanBrowserAddressInput(raw: string): string {
  const text = (raw || "").trim();
  if (!text) return "";
  const urlMatch = text.match(/https?:\/\/[^\s<>'"\u3000]+/i);
  if (urlMatch) {
    return urlMatch[0].replace(/[.,;!?)\]}'"\u3002\uff0c\uff1b\uff01\uff1f\u3011\u300d]+$/g, "");
  }
  if (/^BV[0-9A-Za-z]{10}$/.test(text)) {
    return `https://www.bilibili.com/video/${text}/`;
  }
  return /^https?:\/\//i.test(text) ? text : `https://${text}`;
}

export interface LearningBrowserShortcutEvent {
  ok?: boolean;
  seconds?: number;
  reason?: LearningBrowserResult["reason"];
  action: "toggle-play" | "capture-board-frame" | "crop-board-frame" | "seek-delta" | "set-rate" | "focus-note";
  delta?: number;
  rate?: number;
  player?: LearningBrowserPlayerState | null;
}

export interface LearningBrowserBridgeEvent {
  lectureKey?: string;
  navigationId?: number;
  boardGeneration?: number;
  type:
    | "focus-auto-fallback"
    | "resource-guard-level"
    | "power-suspend"
    | "power-resume"
    | "sso-approval-needed"
    | "subtitle-cue"
    | "auto-board-frame";
  hostname?: string;
  level?: string;
  host?: string;
  url?: string;
  text?: string;
  seconds?: number;
  source?: string;
  frame?: LearningBrowserFrame;
}

export interface LearningBrowser {
  command: (action: string, payload?: unknown) => Promise<LearningBrowserResult>;
  onLesson?: (callback: (url: string) => void) => () => void;
  onState: (callback: (state: LearningBrowserState) => void) => () => void;
  onShortcut?: (callback: (event: LearningBrowserShortcutEvent) => void) => () => void;
  onEvent?: (callback: (event: LearningBrowserBridgeEvent) => void) => () => void;
}

declare global {
  interface Window {
    learningBrowser?: LearningBrowser;
  }
}

export const browserRoute = (url?: string, seconds?: number, openSidecar?: boolean) => {
  const qs = new URLSearchParams();
  qs.set("view", "video");
  qs.set("tab", "browser");
  if (url) qs.set("url", url);
  if (typeof seconds === "number" && seconds > 0) qs.set("t", String(Math.floor(seconds)));
  if (openSidecar) qs.set("sidecar", "1");
  return `/learning/reading/materials?${qs.toString()}`;
};

export interface LectureSidecarPersistedState {
  found: boolean;
  updated_at: number | null;
  notes: Array<{
    id: string;
    seconds: number;
    text: string;
    frameUrl?: string;
    cardSaved?: boolean;
  }>;
  subtitles: Array<{
    id: string;
    seconds: number;
    text: string;
    source?: string;
  }>;
  messages: Array<{
    id: string;
    role: "user" | "assistant";
    content: string;
    seconds?: number;
    frameUrl?: string;
  }>;
  digest: LectureDigestResponse | null;
  raw_transcript: string;
}

export type SidecarSnapshot = Omit<LectureSidecarPersistedState, "found" | "updated_at">;

export type SidecarRead =
  | { status: "loaded" | "uncreated"; state: LectureSidecarPersistedState }
  | { status: "load_failed" };

// Keep the tail alive across collapse and A -> B -> A. A read must wait for
// pending saves, but separate editors must never share a precondition.
const sidecarWrites = new Map<string, Promise<void>>();

export async function loadLectureSidecarState(
  workspaceId: string,
  materialId: string,
): Promise<SidecarRead> {
  try {
    const scope = activeWorkspaceId();
    await sidecarWrites.get(materialId);
    if (scope !== activeWorkspaceId()) return { status: "load_failed" };
    const qs = new URLSearchParams({ workspace_id: workspaceId, material_id: materialId });
    const res = await apiFetch(apiUrl(`/api/reading/browser-sidecar/state?${qs.toString()}`), {
      cache: "no-store",
    });
    if (!res.ok) return { status: "load_failed" };
    const state = (await res.json()) as LectureSidecarPersistedState;
    if (typeof state?.found !== "boolean" ||
        (state.found && (!Number.isFinite(state.updated_at) || Number(state.updated_at) <= 0 ||
          ![state.notes, state.subtitles, state.messages].every(rows =>
            Array.isArray(rows) && rows.every(row => typeof row?.id === "string"))))) {
      return { status: "load_failed" };
    }
    return { status: state.found ? "loaded" : "uncreated", state };
  } catch {
    return { status: "load_failed" };
  }
}

// These limits mirror the server. Never trim a submitted note, message or source text.
export function exceedsSidecarQuota(snapshot: SidecarSnapshot): boolean {
  return snapshot.notes.length > 150 || snapshot.messages.length > 100 ||
    (snapshot.raw_transcript.length > 150000 && Array.from(snapshot.raw_transcript).length > 150000) ||
    [...snapshot.notes, ...snapshot.messages].some(row => (row.frameUrl?.length ?? 0) > 260000);
}

export function saveLectureSidecarState(
  context: BrowserSidecarContext,
  snapshot: SidecarSnapshot,
  version: { current: number | null; quota?: boolean },
): Promise<boolean> {
  const { workspace_id, material_id } = context;
  const scope = activeWorkspaceId();
  const run = async () => {
    if (version.current === null || scope !== activeWorkspaceId()) return false;
    version.quota = exceedsSidecarQuota(snapshot);
    if (version.quota) {
      version.current = null;
      return false;
    }
    try {
      const res = await apiFetch(apiUrl("/api/reading/browser-sidecar/state"), {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ...snapshot, subtitles: snapshot.subtitles.slice(-240),
          workspace_id, material_id, expected_updated_at: version.current,
        }),
      });
      if (!res.ok) {
        version.quota = res.status === 413 || res.status === 422;
        throw new Error("sidecar_save_failed");
      }
      const saved = await res.json();
      if (saved?.ok !== true || saved.material_id !== material_id || saved.workspace_id !== workspace_id ||
          !Number.isFinite(saved.updated_at) || saved.updated_at <= version.current) {
        throw new Error("invalid_sidecar_receipt");
      }
      version.current = saved.updated_at;
      return true;
    } catch {
      // Even a lost response may represent a committed update. Read before retrying.
      version.current = null;
      return false;
    }
  };
  const result = (sidecarWrites.get(material_id) ?? Promise.resolve()).then(run);
  const tail = result.then(() => {});
  sidecarWrites.set(material_id, tail);
  void tail.then(() => {
    if (sidecarWrites.get(material_id) === tail) sidecarWrites.delete(material_id);
  });
  return result;
}

export interface LectureSourceAnchor {
  url: string;
  clock: string;
  seconds: number;
  href: string;
}

/**
 * Extract a clickable video lecture jump-back anchor from a card explanation
 * (format emitted by R77/R78 lecture workbench: `Source: https://... @ mm:ss`).
 */
export function parseLectureSourceAnchor(text?: string | null): LectureSourceAnchor | null {
  const raw = String(text || "");
  if (!raw) return null;
  const match = raw.match(/Source:\s*(https?:\/\/[^\s]+)\s*@\s*(?:(\d{1,2}):)?(\d{1,2}):(\d{2})/i);
  if (!match) return null;
  const url = match[1].trim();
  const h = Number(match[2] || 0);
  const m = Number(match[3] || 0);
  const s = Number(match[4] || 0);
  const seconds = Math.max(0, h * 3600 + m * 60 + s);
  const clock = match[2]
    ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`
    : `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  return {
    url,
    clock,
    seconds,
    href: browserRoute(url, seconds, true),
  };
}

export async function fetchBrowserDiagnostics(refresh = true, targetUrl = ""): Promise<BrowserDiagnostics> {
  const bridge = typeof window !== "undefined" ? window.learningBrowser : undefined;
  if (bridge) {
    try {
      const res = await bridge.command("diagnose", { refresh, url: targetUrl });
      if (res?.ok && res.diagnostics) {
        return res.diagnostics;
      }
    } catch {
      // Fall back to direct HTTP API if an older desktop bridge does not handle 'diagnose'.
    }
  }
  const response = await apiFetch(
    apiUrl("/api/reading/browser-diagnostics?" + new URLSearchParams({ refresh: String(refresh), target_url: (URL.canParse(targetUrl) ? new URL(targetUrl).origin : "") })),
    { cache: "no-store" },
  );
  if (!response.ok) {
    throw new Error("browser_diagnostics_failed");
  }
  return (await response.json()) as BrowserDiagnostics;
}

export async function runBrowserRepair(options?: {
  strategy?: BrowserStrategy;
  localPort?: number;
  url?: string;
}): Promise<{ repair: BrowserRepairResponse; state?: LearningBrowserState }> {
  const bridge = typeof window !== "undefined" ? window.learningBrowser : undefined;
  if (bridge) {
    const res = await bridge.command("repair", options ?? {});
    if (!res?.ok) {
      throw new Error(res?.error || "browser_repair_failed");
    }
    if (res.repair) {
      return { repair: res.repair, state: res.state };
    }
  }

  const body: Record<string, unknown> = {};
  if (options?.strategy) body.strategy = options.strategy;
  if (typeof options?.localPort === "number") body.local_port = options.localPort;

  const response = await apiFetch(apiUrl("/api/reading/browser-repair"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    throw new Error("browser_repair_failed");
  }
  const repair = (await response.json()) as BrowserRepairResponse;

  let nextState: LearningBrowserState | undefined;
  if (bridge) {
    const reloadRes = await bridge.command(
      options?.url ? "open" : "reload",
      options?.url ? { url: options.url } : undefined,
    );
    nextState = reloadRes?.state;
  }
  return { repair, state: nextState };
}
