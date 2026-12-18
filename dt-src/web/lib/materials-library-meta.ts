import { activeWorkspaceId } from "@/lib/workspace-scope";
import { readingMaterialDisplay } from "./reading-material-display";
import type { KnowledgeBaseFile } from "@/features/knowledge/api/files";
import { isReadableKbDocument } from "@/lib/kb-chat-handoff";
import {
  kbDocCount,
  kbEmbeddingUnavailable,
  kbHasLiveProgress,
  kbNeedsReindex,
  knowledgeBaseRef,
  knownProgressPercent,
  resolveKbStatus,
  resolveKnowledgeIndexFailure,
  type KnowledgeBase,
} from "@/lib/knowledge-helpers";
import type { ReadingLibraryMaterial } from "@/lib/reading-workspace-api";
export {
  MATERIAL_SUBJECTS,
  MATERIAL_SUBJECT_GROUPS,
  SUBJECT_META,
  getStoredKbSubject,
  inferMaterialSubject,
  isMaterialSubject,
  normalizeSubjectId,
  readStoredSubjects,
  resolveKbSubject,
  setStoredKbSubject,
  type MaterialSubject,
  type MaterialSubjectGroup,
  type MaterialSubjectId,
  type MaterialSubjectSource,
  type SubjectStyleMeta,
} from "./material-subjects";

export interface MaterialWorkSummary {
  files: KnowledgeBaseFile[];
  fileCount: number;
  totalBytes: number;
  pageCount: number | null;
  primaryReadableFile: KnowledgeBaseFile | null;
  primaryMaterialId: string | null;
  primary?: ReturnType<typeof readingMaterialDisplay>;
}

function readablePriority(filename: string): number {
  const lower = filename.toLowerCase();
  if (lower.endsWith(".pdf")) return 0;
  if (lower.endsWith(".epub")) return 1;
  if (lower.endsWith(".md") || lower.endsWith(".markdown")) return 2;
  return 3;
}

export function buildMaterialWorkSummary(
  kb: KnowledgeBase,
  kbFiles: readonly KnowledgeBaseFile[] | undefined,
  readingMaterials: readonly ReadingLibraryMaterial[],
  workspaceId = activeWorkspaceId(),
): MaterialWorkSummary {
  const kbRef = knowledgeBaseRef(kb);
  const actualFiles = Array.isArray(kbFiles)
    ? kbFiles.filter((item) => item.type !== "folder" && Boolean(item.name))
    : [];

  const fileCount = Array.isArray(kbFiles)
    ? actualFiles.length
    : (kbDocCount(kb) ?? 0);

  const totalBytes = actualFiles.reduce(
    (sum, item) => sum + (typeof item.size === "number" ? item.size : 0),
    0,
  );

  const readableFiles = actualFiles
    .filter((item) => isReadableKbDocument(item.name))
    .slice()
    .sort((a, b) => readablePriority(a.name) - readablePriority(b.name));
  const primaryReadableFile = readableFiles[0] ?? null;

  // A filename cannot establish ownership. Only disambiguate within an
  // explicit KB relation in this workspace, then navigate by material ID.
  const linked = readingMaterials.filter((row) =>
    row.material_id && row.knowledge_base?.trim() === kbRef &&
    (row.content_workspace_id == null || row.content_workspace_id === workspaceId),
  );
  const matching = primaryReadableFile
    ? linked.filter((row) => row.filename === primaryReadableFile.name)
    : linked;
  const ids = new Set(matching.map((row) => row.material_id));
  const material = ids.size === 1 ? matching[0] : undefined;
  const primary = material && readingMaterialDisplay(material);
  const primaryMaterialId = material?.material_id ?? null;
  return {
    files: actualFiles,
    fileCount,
    totalBytes,
    primary,
    pageCount: primary?.pages ? primary.count : null,
    primaryReadableFile,
    primaryMaterialId,
  };
}

export type WorkCardStatusKind = "ready" | "parsing" | "repair" | "empty";

export interface WorkCardStatus {
  kind: WorkCardStatusKind;
  percent?: number;
  reasonKey: string;
  requiresModelSettings: boolean;
}

export function mapFailureReasonKey(
  code?: string,
  embeddingStatus?: string,
  indexingModelUnavailable?: boolean,
  embeddingMismatch?: boolean,
): { reasonKey: string; requiresModelSettings: boolean } {
  const normalized = (code ?? "").toLowerCase();
  if (
    embeddingStatus === "missing" ||
    embeddingStatus === "changed" ||
    embeddingStatus === "unconfigured" ||
    embeddingMismatch ||
    indexingModelUnavailable ||
    normalized.includes("model_incompatible") ||
    normalized.includes("model_unavailable") ||
    normalized.includes("embedding_dimension") ||
    normalized.includes("embedding_incompatible") ||
    normalized.includes("provider_unsupported") ||
    normalized === "reindex_required"
  ) {
    return {
      reasonKey: "materialsLibrary.errModelUnavailable",
      requiresModelSettings: true,
    };
  }
  if (normalized.includes("authentication_failed") || normalized.includes("auth")) {
    return {
      reasonKey: "materialsLibrary.errAuthFailed",
      requiresModelSettings: true,
    };
  }
  if (normalized.includes("rate_limit") || normalized.includes("429")) {
    return {
      reasonKey: "materialsLibrary.errRateLimited",
      requiresModelSettings: false,
    };
  }
  if (normalized.includes("endpoint_failed") || normalized.includes("connection")) {
    return {
      reasonKey: "materialsLibrary.errEndpointFailed",
      requiresModelSettings: true,
    };
  }
  return {
    reasonKey: "materialsLibrary.defaultFailureReason",
    requiresModelSettings: false,
  };
}

export function resolveWorkCardStatus(
  kb: KnowledgeBase,
  fileCountKnown?: number,
): WorkCardStatus {
  if (kbHasLiveProgress(kb)) {
    const progress = kb.progress ?? kb.statistics?.progress;
    return {
      kind: "parsing",
      percent: knownProgressPercent(progress),
      reasonKey: "",
      requiresModelSettings: false,
    };
  }

  const count = fileCountKnown ?? kbDocCount(kb);
  const isExternalVault =
    kb.metadata?.type === "obsidian" ||
    kb.metadata?.type === "marginnote4" ||
    kb.metadata?.type === "kiwix";
  const hasExplicitProgressError = Boolean(
    kb.progress?.error_code || kb.statistics?.progress?.error_code,
  );
  if (!isExternalVault && fileCountKnown === 0 && !hasExplicitProgressError) {
    return {
      kind: "empty",
      reasonKey: "",
      requiresModelSettings: false,
    };
  }

  const status = resolveKbStatus(kb);
  const needsReindex = kbNeedsReindex(kb);
  const embeddingMismatch = Boolean(kb.metadata?.embedding_mismatch);
  const embeddingUnavailable = kbEmbeddingUnavailable(kb);
  const indexingModelUnavailable = Boolean(kb.metadata?.indexing_model_unavailable);

  if (
    status === "error" ||
    needsReindex ||
    embeddingMismatch ||
    embeddingUnavailable ||
    indexingModelUnavailable
  ) {
    const failure = resolveKnowledgeIndexFailure(kb);
    const mapped = mapFailureReasonKey(
      failure?.code,
      kb.metadata?.embedding_status,
      indexingModelUnavailable,
      embeddingMismatch,
    );
    return {
      kind: "repair",
      reasonKey: mapped.reasonKey,
      requiresModelSettings:
        Boolean(failure?.requiresModelChange) || mapped.requiresModelSettings,
    };
  }

  if (!isExternalVault && count === 0) {
    return {
      kind: "empty",
      reasonKey: "",
      requiresModelSettings: false,
    };
  }

  return {
    kind: "ready",
    reasonKey: "",
    requiresModelSettings: false,
  };
}
