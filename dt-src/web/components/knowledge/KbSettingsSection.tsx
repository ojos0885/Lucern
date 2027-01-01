"use client";

import { useTranslation } from "react-i18next";
import { useEffect, useState } from "react";
import { ArrowRight, Star, Trash2 } from "lucide-react";
import { knowledgeBaseRef } from "@/lib/knowledge-helpers";
import {
  listWorkspaces,
  previewKnowledgeMove,
  type ChatWorkspaceRegistration,
  type KnowledgeMovePreview,
} from "@/lib/workspaces-api";
import {
  formatKnowledgeTimestamp,
  isMarginNoteKb,
  providerUsesEmbeddingMetadata,
  type KnowledgeBase,
} from "@/lib/knowledge-helpers";
import {
  MATERIAL_SUBJECT_GROUPS,
  SUBJECT_META,
  resolveKbSubject,
  setStoredKbSubject,
  type MaterialSubject,
} from "@/lib/materials-library-meta";
import { updateKnowledgeBaseSubject } from "@/features/knowledge/api/catalog";

interface KbSettingsSectionProps {
  kb: KnowledgeBase;
  onSetDefault: () => Promise<void>;
  onDelete: () => Promise<void>;
  onMove?: (targetWorkspaceId: string) => Promise<void>;
  onUpdateSubject?: (subjectId: MaterialSubject) => Promise<void>;
}

export default function KbSettingsSection({
  kb,
  onSetDefault,
  onDelete,
  onMove,
  onUpdateSubject,
}: KbSettingsSectionProps) {
  const { t } = useTranslation();
  const [workspaces, setWorkspaces] = useState<ChatWorkspaceRegistration[]>([]);
  const [targetWorkspaceId, setTargetWorkspaceId] = useState("");
  const [movePreview, setMovePreview] = useState<KnowledgeMovePreview | null>(
    null,
  );
  const [moveBusy, setMoveBusy] = useState(false);
  const [moveError, setMoveError] = useState<string | null>(null);
  const sourceId = knowledgeBaseRef(kb);
  const [subject, setSubject] = useState<MaterialSubject>(() =>
    resolveKbSubject(sourceId, kb.name, [], kb.metadata?.subject_id),
  );
  const sourceWorkspaceId = sourceId.startsWith("account:kb:")
    ? ""
    : sourceId.startsWith("workspace:")
      ? sourceId.slice("workspace:".length).split(":kb:")[0]
      : null;

  useEffect(() => {
    setSubject(resolveKbSubject(sourceId, kb.name, [], kb.metadata?.subject_id));
  }, [kb.metadata?.subject_id, kb.name, sourceId]);

  useEffect(() => {
    let cancelled = false;
    void listWorkspaces()
      .then((rows) => {
        if (!cancelled) setWorkspaces(rows);
      })
      .catch(() => {
        if (!cancelled) setWorkspaces([]);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const reviewMove = async () => {
    setMoveBusy(true);
    setMoveError(null);
    try {
      setMovePreview(await previewKnowledgeMove(sourceId, targetWorkspaceId));
    } catch (error) {
      setMoveError(error instanceof Error ? error.message : String(error));
    } finally {
      setMoveBusy(false);
    }
  };

  const commitMove = async () => {
    setMoveBusy(true);
    setMoveError(null);
    try {
      await onMove?.(targetWorkspaceId);
    } catch (error) {
      setMoveError(error instanceof Error ? error.message : String(error));
    } finally {
      setMoveBusy(false);
    }
  };

  const meta = kb.metadata || {};
  const isMarginNote = isMarginNoteKb(kb);
  const rawProvider = kb.statistics?.rag_provider || meta.rag_provider || "native";
  const provider = isMarginNote
    ? t("MarginNote 4")
    : rawProvider === "native" || rawProvider === "llamaindex"
      ? t("Native Hybrid")
      : rawProvider;
  const pageIndexProvider =
    isMarginNote || !providerUsesEmbeddingMetadata(rawProvider);
  const embeddingLabel = meta.embedding_model
    ? typeof meta.embedding_dim === "number"
      ? `${meta.embedding_model} · ${meta.embedding_dim}${t("d")}`
      : meta.embedding_model
    : t("Default embedding");
  const created = formatKnowledgeTimestamp(meta.created_at);
  const updated = formatKnowledgeTimestamp(meta.last_updated);
  const lastIndexed = formatKnowledgeTimestamp(meta.last_indexed_at);

  return (
    <div className="space-y-5">
      {/* Subject classification */}
      <section className="space-y-3 rounded-lg border border-[var(--border)] bg-[var(--card)] p-4">
        <div className="text-[13px] font-medium text-[var(--foreground)]">
          {t("materialsLibrary.subjectLabel", { defaultValue: "Subject" })}
        </div>
        <div className="space-y-2.5">
          {MATERIAL_SUBJECT_GROUPS.map((group) => (
            <div key={group.id} className="space-y-1.5">
              <div className="text-xs font-medium text-[var(--muted-foreground)]">
                {t(group.labelKey, { defaultValue: group.defaultLabel })}
              </div>
              <div className="flex flex-wrap gap-1.5">
                {group.subjects.map((item) => {
                  const active = subject === item;
                  return (
                    <button
                      key={item}
                      type="button"
                      disabled={Boolean(kb.read_only)}
                      aria-pressed={active}
                      onClick={() => {
                        setSubject(item);
                        setStoredKbSubject(sourceId, item);
                        setStoredKbSubject(kb.name, item);
                        if (onUpdateSubject) {
                          void onUpdateSubject(item);
                        } else {
                          void updateKnowledgeBaseSubject(sourceId, item).catch(
                            () => undefined,
                          );
                        }
                      }}
                      className={`inline-flex min-h-[32px] items-center rounded-full border px-3 py-1 text-xs font-medium transition-colors disabled:opacity-60 ${
                        active
                          ? `border-[var(--primary)] ${SUBJECT_META[item].badgeClass}`
                          : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground-secondary)] hover:border-[var(--ring)]"
                      }`}
                    >
                      {t(SUBJECT_META[item].labelKey, {
                        defaultValue: SUBJECT_META[item].defaultLabel,
                      })}
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="space-y-3 rounded-lg border border-[var(--border)] bg-[var(--card)] p-4">
        <div>
          <div className="text-[13px] font-medium text-[var(--foreground)]">
            {t("Default knowledge base")}
          </div>
          <p className="mt-0.5 text-xs text-[var(--muted-foreground)]">
            {t("The default KB is selected automatically in chat & partners.")}
          </p>
        </div>
        {kb.is_default ? (
          <span className="inline-flex items-center gap-1.5 rounded-md bg-[var(--accent)] px-2.5 py-1 text-xs font-medium text-[var(--accent-foreground)]">
            <Star className="h-3 w-3" fill="currentColor" />
            {t("Currently default")}
          </span>
        ) : (
          <button
            type="button"
            onClick={() => void onSetDefault()}
            className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]"
          >
            <Star className="h-3 w-3" />
            {t("Set as default")}
          </button>
        )}
      </section>

      {!kb.read_only && onMove && sourceWorkspaceId !== null && (
        <section className="space-y-3 rounded-lg border border-[var(--border)] bg-[var(--card)] p-4">
          <div>
            <div className="text-[13px] font-medium text-[var(--foreground)]">
              {t("Move knowledge base")}
            </div>
            <p className="mt-0.5 text-xs text-[var(--muted-foreground)]">
              {t(
                "Move this knowledge base with its documents, settings, and indexes. Existing workspace assignments are updated.",
              )}
            </p>
          </div>
          <select
            aria-label={t("Move knowledge base")}
            value={targetWorkspaceId}
            onChange={(event) => {
              setTargetWorkspaceId(event.target.value);
              setMovePreview(null);
            }}
            disabled={moveBusy}
            className="w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1.5 text-xs"
          >
            <option value="" disabled={sourceWorkspaceId === ""}>
              {t("Account library")}
            </option>
            {workspaces
              .filter(
                (row) =>
                  row.kind === "workspace" &&
                  !row.archived &&
                  row.status === "ready" &&
                  row.workspace_id !== sourceWorkspaceId,
              )
              .map((row) => (
                <option key={row.workspace_id} value={row.workspace_id}>
                  {row.display_name}
                </option>
              ))}
          </select>
          <button
            type="button"
            disabled={moveBusy || targetWorkspaceId === sourceWorkspaceId}
            onClick={() => void reviewMove()}
            className="rounded-md border border-[var(--border)] px-2.5 py-1 text-xs disabled:opacity-50"
          >
            {t("Review move")}
          </button>
          {movePreview && (
            <div className="space-y-2 text-xs text-[var(--muted-foreground)]">
              <p>
                {t("{{count}} files · {{bytes}} bytes", {
                  count: movePreview.files,
                  bytes: movePreview.bytes,
                })}
              </p>
              {movePreview.assignments.length > 0 && (
                <p>
                  {t("Assignments updated: {{names}}", {
                    names: movePreview.assignments
                      .map((row) => row.display_name)
                      .join(", "),
                  })}
                </p>
              )}
              {movePreview.blockers.map((blocker) => (
                <p
                  key={blocker}
                  role="alert"
                  className="text-[var(--danger-text)]"
                >
                  {blocker}
                </p>
              ))}
              {movePreview.blockers.length === 0 && (
                <button
                  type="button"
                  disabled={moveBusy}
                  onClick={() => void commitMove()}
                  className="inline-flex items-center gap-1 rounded-md bg-[var(--primary)] px-2.5 py-1 text-xs font-medium text-[var(--primary-foreground)] disabled:opacity-50"
                >
                  <ArrowRight className="h-3 w-3" />
                  {t("Move knowledge base")}
                </button>
              )}
            </div>
          )}
          {moveError && (
            <p role="alert" className="text-xs text-[var(--danger-text)]">
              {moveError}
            </p>
          )}
        </section>
      )}

      {/* Technical info folded by default */}
      <details
        data-testid="kb-settings-tech-info"
        className="rounded-lg border border-[var(--border)] bg-[var(--secondary)] px-4 py-3"
      >
        <summary className="cursor-pointer select-none text-xs font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]">
          {t("materialsLibrary.detailTechInfoFold", {
            defaultValue: "Technical details (Advanced)",
          })}
        </summary>
        <dl className="mt-3 grid gap-3 sm:grid-cols-2">
          <Field label={t("RAG provider")}>{provider}</Field>
          {!pageIndexProvider && (
            <Field label={t("Embedding")}>{embeddingLabel}</Field>
          )}
          <Field label={t("Created")}>{created || "—"}</Field>
          <Field label={t("Updated")}>{updated || "—"}</Field>
          {!isMarginNote && (
            <Field label={t("Last indexed")}>{lastIndexed || "—"}</Field>
          )}
          {isMarginNote
            ? meta.db_path && (
                <Field label={t("Synced store")} className="sm:col-span-2">
                  <span className="break-all font-mono text-xs text-[var(--muted-foreground)]">
                    {meta.db_path}
                  </span>
                </Field>
              )
            : kb.path && (
                <Field label={t("On-disk path")} className="sm:col-span-2">
                  <span className="break-all font-mono text-xs text-[var(--muted-foreground)]">
                    {kb.path}
                  </span>
                </Field>
              )}
        </dl>
      </details>

      <section className="space-y-3 rounded-lg border border-[var(--border)] bg-[var(--card)] p-4">
        <div>
          <div className="text-[13px] font-medium text-[var(--danger-text)]">
            {t("Danger zone")}
          </div>
          <p className="mt-0.5 text-xs text-[var(--muted-foreground)]">
            {isMarginNote
              ? t(
                  "Deleting this library removes its synced objects and unpairs every device. Nothing in MarginNote 4 itself is touched.",
                )
              : t(
                  "Deleting a knowledge base permanently removes its raw documents and index versions.",
                )}
          </p>
        </div>
        <button
          type="button"
          onClick={() => void onDelete()}
          className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-xs font-medium text-[var(--danger-text)] transition-colors hover:border-[var(--danger-text)]"
        >
          <Trash2 className="h-3 w-3" />
          {t("Delete knowledge base")}
        </button>
      </section>
    </div>
  );
}

function Field({
  label,
  children,
  className = "",
}: {
  label: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={className}>
      <dt className="text-xs font-medium text-[var(--muted-foreground)]">
        {label}
      </dt>
      <dd className="mt-1 text-[12.5px] text-[var(--foreground)]">
        {children}
      </dd>
    </div>
  );
}
