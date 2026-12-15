import { apiFetch, apiUrl } from "@/lib/api";
import { activeWorkspaceId } from "@/lib/workspace-scope";
import type { PrereqConcept } from "@/lib/reading-fast-ask";
import type {
  DrillActionKind,
  DrillBudgetInfo,
  DrillExportResult,
  DrillTreeNode,
} from "../model/types";

export class DrillApiError extends Error {
  statusCode: number;
  isRateLimited: boolean;
  isNetworkError: boolean;

  constructor(
    message: string,
    opts: { statusCode?: number; isNetworkError?: boolean } = {},
  ) {
    super(message);
    this.name = "DrillApiError";
    this.statusCode = opts.statusCode ?? 0;
    this.isRateLimited = this.statusCode === 429;
    this.isNetworkError = Boolean(opts.isNetworkError);
  }
}

function buildHeaders(workspaceId?: string, accept?: string): Record<string, string> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (accept) headers.Accept = accept;
  const ws = workspaceId || activeWorkspaceId();
  if (ws) headers["X-Workspace-Id"] = ws;
  return headers;
}

function parseSseFrame(rawFrame: string): { event: string; data: unknown } | null {
  const lines = rawFrame.split(/\r?\n/);
  let eventName = "message";
  const dataLines: string[] = [];
  for (const line of lines) {
    if (!line || line.startsWith(":")) continue;
    if (line.startsWith("event:")) {
      eventName = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice(5).trim());
    }
  }
  if (!dataLines.length) return null;
  const joined = dataLines.join("\n");
  try {
    return { event: eventName, data: JSON.parse(joined) };
  } catch {
    return { event: eventName, data: { text: joined } };
  }
}

export interface DrillTreeListResponse {
  session_id: string;
  workspace_id: string;
  nodes: DrillTreeNode[];
  total_count: number;
  max_depth: number;
}

export async function fetchDrillTree(opts: {
  sessionId: string;
  workspaceId?: string;
  materialId?: string;
  signal?: AbortSignal;
}): Promise<DrillTreeListResponse> {
  const params = new URLSearchParams({ session_id: opts.sessionId });
  if (opts.workspaceId) params.set("workspace_id", opts.workspaceId);
  if (opts.materialId) params.set("material_id", opts.materialId);

  const response = await apiFetch(apiUrl(`/api/chat/btw/drill-tree?${params.toString()}`), {
    method: "GET",
    headers: buildHeaders(opts.workspaceId),
    signal: opts.signal,
    skipAuthRedirect: true,
  });
  if (!response.ok) {
    throw new DrillApiError(`Failed to load drill tree (${response.status})`, {
      statusCode: response.status,
    });
  }
  return (await response.json()) as DrillTreeListResponse;
}

export async function upsertDrillNode(opts: {
  sessionId: string;
  workspaceId?: string;
  materialId?: string;
  parentId?: string | null;
  nodeId?: string;
  anchorQuote?: string;
  pageNumber?: number | null;
  question: string;
  answerMarkdown: string;
  actionKind?: DrillActionKind;
  prereqConcepts?: PrereqConcept[];
  status?: "streaming" | "ok" | "no_llm_configured" | "error";
  source?: "llm" | "prebaked_offline" | "fallback" | "synced";
  idempotencyKey?: string;
  language: "zh" | "en";
}): Promise<{ node: DrillTreeNode; created: boolean }> {
  const response = await apiFetch(apiUrl("/api/chat/btw/drill-tree/nodes"), {
    method: "POST",
    headers: buildHeaders(opts.workspaceId),
    body: JSON.stringify({
      session_id: opts.sessionId,
      workspace_id: opts.workspaceId ?? "",
      material_id: opts.materialId ?? "",
      parent_id: opts.parentId ?? null,
      node_id: opts.nodeId ?? null,
      anchor_quote: (opts.anchorQuote ?? "").slice(0, 1200),
      page_number: opts.pageNumber ?? null,
      question: opts.question.trim().slice(0, 1000),
      answer_markdown: opts.answerMarkdown.slice(0, 20000),
      action_kind: opts.actionKind ?? "root",
      prereq_concepts: opts.prereqConcepts ?? [],
      status: opts.status ?? "ok",
      source: opts.source ?? "synced",
      idempotency_key: opts.idempotencyKey ?? null,
      language: opts.language,
    }),
    skipAuthRedirect: true,
  });
  if (!response.ok) {
    throw new DrillApiError(`Failed to persist drill node (${response.status})`, {
      statusCode: response.status,
    });
  }
  return (await response.json()) as { node: DrillTreeNode; created: boolean };
}

export interface DrillStreamMetaEvent {
  node_id: string;
  parent_id: string | null;
  depth: number;
  session_id: string;
  workspace_id: string;
  page_number: number | null;
  anchor_quote: string;
  action_kind: DrillActionKind;
  question: string;
  reused: boolean;
  budget: DrillBudgetInfo;
}

export interface DrillStreamDoneEvent {
  node: DrillTreeNode;
  prereq_concepts: PrereqConcept[];
  latency_ms: number;
  ttft_ms: number;
  status: "ok" | "no_llm_configured" | "error";
  source: "llm" | "prebaked_offline" | "fallback" | "synced";
  copyable_prompt: string;
  budget: DrillBudgetInfo;
}

export async function streamDrillNode(
  payload: {
    session_id: string;
    workspace_id?: string;
    material_id?: string;
    parent_id?: string | null;
    anchor_quote?: string;
    page_number?: number | null;
    question: string;
    context_excerpt?: string | null;
    action_kind: DrillActionKind;
    language: "zh" | "en";
    idempotency_key?: string | null;
    allow_duplicate?: boolean;
  },
  callbacks: {
    signal?: AbortSignal;
    onMeta?: (meta: DrillStreamMetaEvent) => void;
    onDelta?: (nodeId: string, text: string) => void;
    onDone?: (done: DrillStreamDoneEvent) => void;
    onError?: (message: string, copyablePrompt?: string) => void;
  },
): Promise<void> {
  let response: Response;
  try {
    response = await apiFetch(apiUrl("/api/chat/btw/drill-tree/stream"), {
      method: "POST",
      headers: buildHeaders(payload.workspace_id, "text/event-stream"),
      body: JSON.stringify({
        ...payload,
        workspace_id: payload.workspace_id ?? "",
        material_id: payload.material_id ?? "",
        anchor_quote: (payload.anchor_quote ?? "").trim().slice(0, 1200),
        question: payload.question.trim().slice(0, 1000),
        context_excerpt: payload.context_excerpt
          ? payload.context_excerpt.trim().slice(0, 3000)
          : null,
      }),
      signal: callbacks.signal,
      skipAuthRedirect: true,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new DrillApiError("Network connection interrupted while streaming drill node", {
      isNetworkError: true,
    });
  }

  if (!response.ok) {
    throw new DrillApiError(`Drill stream failed (${response.status})`, {
      statusCode: response.status,
    });
  }

  const reader = response.body?.getReader();
  if (!reader) {
    throw new DrillApiError("Streaming response body is unavailable", {
      isNetworkError: true,
    });
  }

  const decoder = new TextDecoder("utf-8");
  let buffer = "";
  let receivedTerminal = false;

  const dispatchFrame = (rawFrame: string) => {
    const parsed = parseSseFrame(rawFrame);
    if (!parsed) return;
    const data = parsed.data as Record<string, unknown>;
    if (parsed.event === "meta") {
      callbacks.onMeta?.(data as unknown as DrillStreamMetaEvent);
    } else if (parsed.event === "delta") {
      const text = typeof data.text === "string" ? data.text : "";
      const nodeId = typeof data.node_id === "string" ? data.node_id : "";
      if (text) callbacks.onDelta?.(nodeId, text);
    } else if (parsed.event === "done") {
      receivedTerminal = true;
      callbacks.onDone?.(data as unknown as DrillStreamDoneEvent);
    } else if (parsed.event === "error") {
      receivedTerminal = true;
      callbacks.onError?.(
        typeof data.message === "string" ? data.message : "Drill stream error",
        typeof data.copyable_prompt === "string" ? data.copyable_prompt : undefined,
      );
    }
  };

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split(/\r?\n\r?\n/);
      buffer = parts.pop() ?? "";
      for (const part of parts) dispatchFrame(part);
    }
    buffer += decoder.decode(new Uint8Array(), { stream: false });
    if (buffer.trim()) dispatchFrame(buffer);
    if (!receivedTerminal && !callbacks.signal?.aborted) {
      throw new DrillApiError("Drill stream ended unexpectedly before completion", {
        isNetworkError: true,
      });
    }
  } finally {
    try {
      reader.releaseLock();
    } catch {
      // Stream already released.
    }
  }
}

export async function deleteDrillTreeNode(opts: {
  nodeId: string;
  sessionId: string;
  workspaceId?: string;
}): Promise<{ deleted_count: number }> {
  const params = new URLSearchParams({ session_id: opts.sessionId });
  if (opts.workspaceId) params.set("workspace_id", opts.workspaceId);
  const response = await apiFetch(
    apiUrl(`/api/chat/btw/drill-tree/nodes/${encodeURIComponent(opts.nodeId)}?${params.toString()}`),
    {
      method: "DELETE",
      headers: buildHeaders(opts.workspaceId),
      skipAuthRedirect: true,
    },
  );
  if (!response.ok) {
    throw new DrillApiError(`Failed to delete drill node (${response.status})`, {
      statusCode: response.status,
    });
  }
  return (await response.json()) as { deleted_count: number };
}

export async function clearDrillTreeSession(opts: {
  sessionId: string;
  workspaceId?: string;
}): Promise<{ deleted_count: number }> {
  const params = new URLSearchParams({ session_id: opts.sessionId });
  if (opts.workspaceId) params.set("workspace_id", opts.workspaceId);
  const response = await apiFetch(apiUrl(`/api/chat/btw/drill-tree?${params.toString()}`), {
    method: "DELETE",
    headers: buildHeaders(opts.workspaceId),
    skipAuthRedirect: true,
  });
  if (!response.ok) {
    throw new DrillApiError(`Failed to clear drill tree (${response.status})`, {
      statusCode: response.status,
    });
  }
  return (await response.json()) as { deleted_count: number };
}

export async function exportDrillTreeMarkdownApi(opts: {
  sessionId: string;
  workspaceId?: string;
  rootNodeId?: string | null;
  title?: string;
  language: "zh" | "en";
  saveToNotebook?: boolean;
  notebookId?: string;
  notebookName?: string;
}): Promise<DrillExportResult> {
  const response = await apiFetch(apiUrl("/api/chat/btw/drill-tree/export-markdown"), {
    method: "POST",
    headers: buildHeaders(opts.workspaceId),
    body: JSON.stringify({
      session_id: opts.sessionId,
      workspace_id: opts.workspaceId ?? "",
      root_node_id: opts.rootNodeId ?? null,
      title: opts.title ?? null,
      language: opts.language,
      save_to_notebook: Boolean(opts.saveToNotebook),
      notebook_id: opts.notebookId ?? null,
      notebook_name: opts.notebookName ?? null,
    }),
    skipAuthRedirect: true,
  });
  if (!response.ok) {
    throw new DrillApiError(`Failed to export drill tree (${response.status})`, {
      statusCode: response.status,
    });
  }
  return (await response.json()) as DrillExportResult;
}
