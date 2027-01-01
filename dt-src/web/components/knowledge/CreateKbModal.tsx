"use client";

import dynamic from "next/dynamic";
import { UNIFIED_BOOK_DOC_EXT_RE } from "@/lib/reading-material-display";
import Tooltip from "@/shared/ui/Tooltip";
import type { EmbeddingModelSelection } from "@/features/knowledge/model/types";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  AlertTriangle,
  BookOpen,
  Check,
  ChevronRight,
  FolderSearch,
  Link2,
  Loader2,
  Plus,
} from "lucide-react";
import { useEmbeddingModels } from "@/hooks/useEmbeddingModels";
import EmbeddingModelSelector from "./EmbeddingModelSelector";
import Modal from "@/components/common/Modal";
import { getNativePipelineConfig } from "@/features/knowledge/api/engines";
import {
  probeLinkedFolder,
  updateKnowledgeBaseSubject,
  type KnowledgeUploadPolicy,
  type LinkedFolderProbe,
  type RagProviderSummary,
} from "@/features/knowledge/api/catalog";
import {
  uploadPolicyForProvider,
  validateFiles,
} from "@/lib/knowledge-helpers";
import { forbiddenKbNameChars, isValidKbName } from "@/lib/kb-name";
import { suggestKbNameFromFiles } from "@/lib/kb-chat-handoff";
import {
  MATERIAL_SUBJECT_GROUPS,
  SUBJECT_META,
  inferMaterialSubject,
  setStoredKbSubject,
  type MaterialSubject,
} from "@/lib/materials-library-meta";
import FileDropZone from "./FileDropZone";
import KnowledgeEngineIcon from "./KnowledgeEngineIcon";

const ImportAndRead = dynamic(
  () => import("@/components/chat/home/onboarding/QuickPdfDropEntry").then(module => module.QuickPdfDropEntry),
  { ssr: false },
);

const OBSIDIAN_SOURCE = "obsidian";
const EXAMPLE_INDEX_PATH = "/Users/you/knowledge_bases/my-kb";
const EXAMPLE_VAULT_PATH = "/Users/you/Documents/MyVault";

type Mode = "new" | "link";

interface CreateKbModalProps {
  isOpen: boolean;
  onClose: () => void;
  providers: RagProviderSummary[];
  uploadPolicy: KnowledgeUploadPolicy;
  onCreate: (params: {
    name: string;
    provider: string;
    files: File[];
    storageWorkspaceId?: string;
    pageindexMode?: "flash" | "standard";
    searchMode?: string;
    embeddingModel?: EmbeddingModelSelection;
  }) => Promise<void>;
  onConnectLinkedFolder: (params: {
    name: string;
    folderPath: string;
    provider: string;
  }) => Promise<void>;
  onConnectObsidian: (params: {
    name: string;
    vaultPath: string;
  }) => Promise<void>;
  onConfigureProvider?: (providerId: string) => void;
  initialMode?: Mode;
  initialSource?: string;
  initialFiles?: File[];
  existingKbs?: Array<{ name: string; isEmpty?: boolean }>;
}

const EMPTY_FILES: File[] = [];
const EMPTY_KBS: NonNullable<CreateKbModalProps["existingKbs"]> = [];

export default function CreateKbModal({
  isOpen,
  onClose,
  providers,
  uploadPolicy,
  onCreate,
  onConnectLinkedFolder,
  onConnectObsidian,
  onConfigureProvider,
  initialMode = "new",
  initialSource,
  initialFiles = EMPTY_FILES,
  existingKbs = EMPTY_KBS,
}: CreateKbModalProps) {
  const { t } = useTranslation();
  const [mode, setMode] = useState<Mode>("new");
  const [name, setName] = useState("");
  const [subject, setSubject] = useState<MaterialSubject>("general");
  const [subjectPickedManually, setSubjectPickedManually] = useState(false);
  const [provider, setProvider] = useState("native");
  const [files, setFiles] = useState<File[]>([]);
  const [pageIndexMode, setPageIndexMode] = useState<"" | "flash" | "standard">(
    "",
  );
  const [retrievalMode, setRetrievalMode] = useState("");
  const [linkSource, setLinkSource] = useState(OBSIDIAN_SOURCE);
  const [folderPath, setFolderPath] = useState("");
  const [probe, setProbe] = useState<LinkedFolderProbe | null>(null);
  const [probing, setProbing] = useState(false);
  const [engineDefaultSummary, setEngineDefaultSummary] = useState<string[]>(
    [],
  );
  const [advancedEngineOpen, setAdvancedEngineOpen] = useState(false);
  const [creatingPack, setSubmitting] = useState(false);
  const [openingBook, setOpeningBook] = useState(false);
  const submitting = creatingPack || openingBook;
  const [error, setError] = useState<string | null>(null);
  const [defaultsRevision, setDefaultsRevision] = useState(0);

  const linkIsObsidian = linkSource === OBSIDIAN_SOURCE;

  useEffect(() => {
    if (!isOpen) return;
    const refresh = () => setDefaultsRevision((value) => value + 1);
    const onVisible = () => {
      if (document.visibilityState === "visible") refresh();
    };
    window.addEventListener("focus", refresh);
    window.addEventListener("pageshow", refresh);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      window.removeEventListener("focus", refresh);
      window.removeEventListener("pageshow", refresh);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [isOpen]);

  const firstLinkable = providers.find((p) => p.linkable)?.id;

  const nonEmptyExistingNames = useMemo(
    () => new Set(
      existingKbs
        .filter((item) => !item.isEmpty)
        .map((item) => item.name.trim().toLowerCase()),
    ),
    [existingKbs],
  );

  const suggestUniqueName = useCallback((candidateFiles: File[]) => {
    const base = suggestKbNameFromFiles(candidateFiles);
    if (!base) return "";
    let candidate = base;
    let suffix = 2;
    while (nonEmptyExistingNames.has(candidate.toLowerCase())) {
      candidate = `${base.slice(0, 42)} ${suffix}`;
      suffix += 1;
    }
    return candidate;
  }, [nonEmptyExistingNames]);

  const wasOpenRef = useRef(false);
  useEffect(() => {
    const justOpened = isOpen && !wasOpenRef.current;
    wasOpenRef.current = isOpen;
    if (!justOpened) return;
    const seededFiles = initialFiles.length > 0 ? initialFiles : [];
    const seededName = seededFiles.length > 0 ? suggestUniqueName(seededFiles) : "";
    setMode(initialMode);
    setName(seededName);
    setFiles(seededFiles);
    setSubject(
      seededFiles.length > 0
        ? inferMaterialSubject(seededName, seededFiles.map((file) => file.name))
        : "general",
    );
    setSubjectPickedManually(false);
    setPageIndexMode("");
    setRetrievalMode("");
    setError(null);
    const initialProvider = providers.find(
      (item) => item.id === initialSource,
    )?.id;
    const healthyProvider =
      providers.find((item) => item.configured !== false)?.id ||
      providers[0]?.id ||
      "native";
    setProvider(initialProvider || healthyProvider);
    setLinkSource(initialSource || firstLinkable || OBSIDIAN_SOURCE);
    setFolderPath("");
    setProbe(null);
    setProbing(false);
    setAdvancedEngineOpen(false);
  }, [isOpen, providers, firstLinkable, initialMode, initialSource, initialFiles, suggestUniqueName]);

  const activeProvider = providers.find((p) => p.id === provider);
  const providerNeedsKey =
    !!activeProvider?.requires_api_key && activeProvider?.configured === false;
  const providerUnavailable = activeProvider?.configured === false;

  useEffect(() => {
    // Do NOT preload retriever/pipeline config simply upon opening the KB modal;
    // fetch on demand only when the user opens Advanced settings (or when the
    // selected provider is unavailable and the panel auto-opens).
    if (!isOpen || mode !== "new" || (!advancedEngineOpen && !providerUnavailable)) {
      return;
    }
    let cancelled = false;

    const load = async () => {
      try {
        let summary: string[] = [];
        if (provider === "native" || provider === "llamaindex") {
          const config = await getNativePipelineConfig();
          summary = [
            `${t("Retrieval profile")}: ${config.retrieval_profile}`,
            `${t("Results per query")}: ${config.top_k}`,
            `${t("Chunk size")}: ${config.chunk_size} / ${t("Chunk overlap")}: ${config.chunk_overlap}`,
          ];
        } else if (provider === "pageindex-oss") {
          summary = [t("Uses the globally active chat model")];
        }
        if (!cancelled) setEngineDefaultSummary(summary);
      } catch {
        if (!cancelled) setEngineDefaultSummary([]);
      }
    };

    setEngineDefaultSummary([]);
    void load();
    return () => {
      cancelled = true;
    };
  }, [isOpen, mode, provider, t, defaultsRevision, advancedEngineOpen, providerUnavailable]);

  useEffect(() => {
    setProbe(null);
  }, [folderPath, linkSource]);

  const handleNameChange = (nextName: string) => {
    setName(nextName);
    if (!subjectPickedManually) {
      setSubject(
        inferMaterialSubject(
          nextName,
          files.map((file) => file.name),
        ),
      );
    }
  };

  const handleFilesChange = (nextFiles: File[]) => {
    setFiles(nextFiles);
    if (!name.trim() && nextFiles.length > 0) {
      setName(suggestUniqueName(nextFiles));
    }
    if (!subjectPickedManually) {
      setSubject(
        inferMaterialSubject(
          name,
          nextFiles.map((file) => file.name),
        ),
      );
    }
  };

  const isPageIndexOSS = provider === "pageindex-oss";
  const modeOptions = activeProvider?.modes ?? [];

  const policyForProvider = uploadPolicyForProvider(uploadPolicy, provider);
  const selection = validateFiles(files, policyForProvider, t);

  const trimmed = name.trim();
  const trimmedPath = folderPath.trim();
  const nameProblems = forbiddenKbNameChars(trimmed);
  const duplicateNonEmptyName =
    Boolean(trimmed) && nonEmptyExistingNames.has(trimmed.toLowerCase());

  const needsEmbedding = provider === "native" || provider === "llamaindex";
  const embeddingCatalog = useEmbeddingModels(
    undefined,
    isOpen && mode === "new" && needsEmbedding,
  );

  const canSubmit = (() => {
    if (submitting) return false;
    if (!trimmed) return false;
    if (!isValidKbName(trimmed)) return false;
    if (duplicateNonEmptyName) return false;
    if (mode === "new") {
      if (
        needsEmbedding &&
        (!embeddingCatalog.selection ||
          embeddingCatalog.loading ||
          embeddingCatalog.error)
      ) {
        return false;
      }
      return !providerUnavailable;
    }
    if (!trimmedPath) return false;
    if (linkIsObsidian) return true;
    return !!probe?.ok;
  })();

  const handleProbe = async () => {
    if (!trimmedPath || linkIsObsidian || probing) return;
    setProbing(true);
    setError(null);
    try {
      const result = await probeLinkedFolder({
        folderPath: trimmedPath,
        provider: linkSource,
      });
      setProbe(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setProbing(false);
    }
  };

  const handleSubmit = async () => {
    if (!canSubmit) return;
    setSubmitting(true);
    setError(null);
    try {
      if (mode === "new") {
        await onCreate({
          name: trimmed,
          provider,
          files: selection.validFiles,
          pageindexMode:
            isPageIndexOSS && pageIndexMode ? pageIndexMode : undefined,
          searchMode: retrievalMode || undefined,
          embeddingModel: needsEmbedding
            ? embeddingCatalog.selection || undefined
            : undefined,
        });
      } else if (linkIsObsidian) {
        await onConnectObsidian({ name: trimmed, vaultPath: trimmedPath });
      } else {
        await onConnectLinkedFolder({
          name: trimmed,
          folderPath: trimmedPath,
          provider: linkSource,
        });
      }
      const qualifiedRef = `account:kb:${trimmed}`;
      setStoredKbSubject(qualifiedRef, subject);
      setStoredKbSubject(trimmed, subject);
      await updateKnowledgeBaseSubject(qualifiedRef, subject).catch(
        () => undefined,
      );
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSubmitting(false);
    }
  };

  const singleBook = mode === "new" && provider === "native" && files.length === 1 &&
    selection.validFiles.length === 1 && UNIFIED_BOOK_DOC_EXT_RE.test(files[0].name) ? files[0] : null;
  const submitLabel =
    mode === "new"
      ? t("Create")
      : linkIsObsidian
        ? t("Connect")
        : t("Link");

  return (
    <Modal
      isOpen={isOpen}
      onClose={submitting ? () => {} : onClose}
      title={t("materialsLibrary.createModalTitle", {
        defaultValue: "Import textbook / material pack",
      })}
      titleIcon={<BookOpen size={16} />}
      width="lg"
      closeOnBackdrop={!submitting}
      closeOnEscape={!submitting}
      footer={
        <div className="flex flex-wrap items-center justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            className="rounded-md px-3 py-1.5 text-[12.5px] font-medium text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:opacity-40"
          >
            {t("Cancel")}
          </button>
          <button
            type="button"
            onClick={() => void handleSubmit()}
            disabled={!canSubmit}
            className={`inline-flex min-h-11 items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium disabled:opacity-40 ${
              singleBook ? "border border-border text-foreground hover:bg-muted" : "bg-primary text-primary-foreground"
            }`}
          >
            {creatingPack ? (
              <Loader2 className="h-3.5 w-3.5 motion-safe:animate-spin" />
            ) : mode === "new" ? (
              <Plus size={14} />
            ) : (
              <Link2 size={14} />
            )}
            {submitLabel}
          </button>
          {singleBook && (
            <ImportAndRead key={`${singleBook.name}:${singleBook.lastModified}`} selectedBook={{
              file: singleBook, title: trimmed, subject,
              disabled: submitting || !trimmed || !isValidKbName(trimmed) || duplicateNonEmptyName,
              onBusy: setOpeningBook,
            }} />
          )}
        </div>
      }
    >
      <div className="space-y-4 px-5 py-4">
        <ModeToggle
          mode={mode}
          onChange={setMode}
          disabled={submitting}
          t={t}
        />

        {mode === "new" ? (
          <NewModeFields
            providers={providers}
            provider={provider}
            setProvider={setProvider}
            submitting={submitting}
            providerUnavailable={providerUnavailable}
            providerNeedsKey={providerNeedsKey}
            onConfigureProvider={onConfigureProvider}
            activeProvider={activeProvider}
            engineDefaultSummary={engineDefaultSummary}
            modeOptions={modeOptions}
            retrievalMode={retrievalMode}
            setRetrievalMode={setRetrievalMode}
            isPageIndexOSS={isPageIndexOSS}
            pageIndexMode={pageIndexMode}
            setPageIndexMode={setPageIndexMode}
            files={files}
            setFiles={handleFilesChange}
            policyForProvider={policyForProvider}
            advancedEngineOpen={advancedEngineOpen}
            setAdvancedEngineOpen={setAdvancedEngineOpen}
            embeddingSection={
              needsEmbedding ? (
                <EmbeddingModelSelector
                  catalog={embeddingCatalog}
                  disabled={submitting}
                />
              ) : null
            }
            t={t}
          />
        ) : (
          <LinkModeFields
            providers={providers}
            linkSource={linkSource}
            setLinkSource={setLinkSource}
            linkIsObsidian={linkIsObsidian}
            folderPath={folderPath}
            setFolderPath={setFolderPath}
            submitting={submitting}
            probing={probing}
            probe={probe}
            onProbe={handleProbe}
            t={t}
          />
        )}

        <details className="space-y-3" open={mode !== "new" || nameProblems.length > 0 || duplicateNonEmptyName || undefined}>
          <summary className="cursor-pointer py-2 text-sm font-medium text-foreground">
            {t("library.organize")}{name.trim() ? ` · ${name.trim()}` : ""}
          </summary>
          <div>
            <label className="mb-1 block text-xs font-medium text-[var(--muted-foreground)]">
              {t("materialsLibrary.createNameLabel", {
                defaultValue: "Material pack name",
              })}
            </label>
            <input
              aria-label={t("materialsLibrary.createNameLabel")}
              value={name}
              onChange={(event) => handleNameChange(event.target.value)}
              disabled={submitting}
              placeholder={t("materialsLibrary.createNamePlaceholder", {
                defaultValue: "e.g. Calculus I / Mechanics Notes",
              })}
              aria-invalid={nameProblems.length > 0 || duplicateNonEmptyName}
              className="w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-[13px] text-[var(--foreground)] outline-none transition-colors focus:border-[var(--ring)] disabled:opacity-50"
            />
            {nameProblems.length > 0 && (
              <p className="mt-1 text-xs text-[var(--danger-text)]">
                {t(
                  "A knowledge base name cannot contain {{chars}} — these separate paths and URLs.",
                  { chars: nameProblems.join(" ") },
                )}
              </p>
            )}
            {nameProblems.length === 0 && duplicateNonEmptyName && (
              <p className="mt-1 text-xs text-[var(--danger-text)]">
                {t("materialsLibrary.duplicateNameError", {
                  name: trimmed,
                  defaultValue:
                    "A material pack named “{{name}}” already exists. Choose a different name or delete the existing pack first.",
                })}
              </p>
            )}
          </div>

          {/* Optional Subject selector */}
          <div>
            <div className="mb-1.5 text-xs font-medium text-[var(--muted-foreground)]">
              {t("materialsLibrary.subjectLabel", { defaultValue: "Subject" })}
            </div>
            <div className="space-y-2 rounded-xl border border-[var(--border)] bg-[var(--secondary)] p-2.5">
              {MATERIAL_SUBJECT_GROUPS.map((group) => (
                <div key={group.id} className="space-y-1">
                  <div className="text-xs font-medium text-[var(--muted-foreground)]">
                    {t(group.labelKey, { defaultValue: group.defaultLabel })}
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {group.subjects.map((item) => {
                      const selected = subject === item;
                      return (
                        <button
                          key={item}
                          type="button"
                          disabled={submitting}
                          aria-pressed={selected}
                          onClick={() => {
                            setSubject(item);
                            setSubjectPickedManually(true);
                          }}
                          className={`inline-flex min-h-[32px] items-center rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
                            selected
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
          </div>
        </details>

        {error && (
          <div className="rounded-lg border border-[var(--border)] bg-[var(--warning-surface)] px-3 py-2 text-xs text-[var(--danger-text)]">
            <pre className="whitespace-pre-wrap break-words font-mono text-xs leading-relaxed">
              {error}
            </pre>
          </div>
        )}
      </div>
    </Modal>
  );
}

type TFn = (key: string, options?: Record<string, unknown>) => string;

function ModeToggle({
  mode,
  onChange,
  disabled,
  t,
}: {
  mode: Mode;
  onChange: (mode: Mode) => void;
  disabled: boolean;
  t: TFn;
}) {
  const options: {
    id: Mode;
    label: string;
    hint: string;
    icon: typeof Plus;
  }[] = [
    {
      id: "new",
      label: t("Upload materials"),
      hint: t("materialsLibrary.createModeUploadHint", {
        defaultValue:
          "Drop textbooks, slides, or notes to parse and organize them automatically.",
      }),
      icon: Plus,
    },
    {
      id: "link",
      label: t("Link local notes"),
      hint: t(
        "Connect an Obsidian vault or existing local index folder without duplicating files.",
      ),
      icon: Link2,
    },
  ];
  return (
    <div className="grid grid-cols-2 gap-2">
      {options.map((opt) => {
        const selected = mode === opt.id;
        const Icon = opt.icon;
        return (
          <button
            key={opt.id}
            type="button"
            disabled={disabled}
            onClick={() => onChange(opt.id)}
            className={`flex flex-col gap-1 rounded-2xl border p-3 text-left transition-colors disabled:opacity-50 ${
              selected
                ? "border-[var(--primary)] bg-[var(--accent)]"
                : "border-[var(--border)] hover:border-[var(--ring)]"
            }`}
          >
            <span className="flex items-center gap-1.5 text-[13px] font-medium text-[var(--foreground)]">
              <Icon className="h-3.5 w-3.5" />
              {opt.label}
            </span>
            <span className="text-xs leading-snug text-[var(--muted-foreground)]">
              {opt.hint}
            </span>
          </button>
        );
      })}
    </div>
  );
}

function NewModeFields({
  providers,
  provider,
  setProvider,
  activeProvider,
  engineDefaultSummary,
  modeOptions,
  retrievalMode,
  setRetrievalMode,
  submitting,
  providerUnavailable,
  providerNeedsKey,
  onConfigureProvider,
  isPageIndexOSS,
  pageIndexMode,
  setPageIndexMode,
  files,
  setFiles,
  policyForProvider,
  advancedEngineOpen,
  setAdvancedEngineOpen,
  embeddingSection,
  t,
}: {
  providers: RagProviderSummary[];
  provider: string;
  setProvider: (id: string) => void;
  activeProvider?: RagProviderSummary;
  engineDefaultSummary: string[];
  modeOptions: string[];
  retrievalMode: string;
  setRetrievalMode: (mode: string) => void;
  submitting: boolean;
  providerUnavailable: boolean;
  providerNeedsKey: boolean;
  onConfigureProvider?: (providerId: string) => void;
  isPageIndexOSS: boolean;
  pageIndexMode: "" | "flash" | "standard";
  setPageIndexMode: (mode: "" | "flash" | "standard") => void;
  files: File[];
  setFiles: (files: File[]) => void;
  policyForProvider: KnowledgeUploadPolicy;
  advancedEngineOpen: boolean;
  setAdvancedEngineOpen: (open: boolean) => void;
  embeddingSection: React.ReactNode;
  t: TFn;
}) {
  const readinessReason = providers.find(
    (item) => item.id === provider,
  )?.readiness_reason;
  return (
    <>
      <div>
        <label className="mb-2 block text-xs font-medium text-[var(--muted-foreground)]">
          {t("Initial documents")}
          <span className="ml-1 text-[var(--muted-foreground)]">
            ({t("optional")})
          </span>
          {isPageIndexOSS && (
            <span className="ml-2 text-[var(--muted-foreground)]">
              · {t("PDF only")}
            </span>
          )}
        </label>
        <FileDropZone
          files={files}
          onChange={setFiles}
          uploadPolicy={policyForProvider}
          disabled={submitting}
        />
        <p className="mt-1.5 text-xs text-[var(--muted-foreground)]">
          {t(
            "Skip for now — you can add GitHub sources or upload documents after creation.",
          )}
        </p>
      </div>

      {embeddingSection && <div>{embeddingSection}</div>}

      <details
        open={advancedEngineOpen || providerUnavailable}
        onToggle={(event) => {
          setAdvancedEngineOpen(event.currentTarget.open);
        }}
        className="rounded-xl border border-[var(--border)] bg-[var(--secondary)] px-3 py-2.5"
      >
        <summary className="flex cursor-pointer select-none items-center justify-between gap-2 text-xs font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]">
          <span>
            {t("Advanced: Retrieval engine ({{name}})", {
              name: activeProvider?.name ?? provider,
            })}
          </span>
          <span className="text-xs font-normal text-[var(--muted-foreground)]">
            {t("Auto-selected")}
          </span>
        </summary>
        <div className="mt-3 space-y-3">
          <div>
            <label className="mb-1.5 block text-xs font-medium text-[var(--muted-foreground)]">
              {t("Index engine")}
            </label>
            <div className="grid gap-2 sm:grid-cols-2">
              {providers.map((p) => {
                const selected = provider === p.id;
                const unavailable = p.configured === false;
                return (
                  <button
                    key={p.id}
                    type="button"
                    disabled={submitting}
                    onClick={() => {
                      setProvider(p.id);
                      setRetrievalMode("");
                    }}
                    className={`group flex w-full flex-col gap-1 rounded-2xl border p-3 text-left transition-colors disabled:opacity-50 ${
                      selected
                        ? "border-[var(--primary)] bg-[var(--accent)]"
                        : "border-[var(--border)] hover:border-[var(--ring)]"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="flex min-w-0 items-center gap-2 text-[13px] font-medium text-[var(--foreground)]">
                        <KnowledgeEngineIcon engine={p.id} size={24} />
                        <span className="truncate">{p.name}</span>
                      </span>
                      {unavailable ? (
                        <span className="inline-flex items-center gap-1 rounded-full bg-[var(--muted)] px-2 py-0.5 text-xs font-medium text-[var(--muted-foreground)]">
                          {t("Not installed")}
                        </span>
                      ) : selected ? (
                        <Check className="h-3.5 w-3.5 text-[var(--primary)]" />
                      ) : null}
                    </div>
                    <span className="text-xs leading-snug text-[var(--muted-foreground)]">
                      {p.description}
                    </span>
                  </button>
                );
              })}
            </div>
            {providerUnavailable && (
              <div className="mt-2 flex items-center justify-between gap-2 rounded-lg border border-[var(--border)] bg-[var(--warning-surface)] px-3 py-2 text-xs text-[var(--warning-foreground)]">
                <span className="flex items-center gap-1.5">
                  <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                  {providerNeedsKey
                    ? t(
                        "This engine needs an API key. Configure it before creating.",
                      )
                    : t(
                        readinessReason ||
                          "This engine isn't ready on the server. Check its requirements before creating.",
                      )}
                </span>
                {onConfigureProvider && (
                  <button
                    type="button"
                    onClick={() => onConfigureProvider(provider)}
                    className="shrink-0 rounded-md px-2 py-1 text-xs font-medium text-[var(--warning-foreground)] underline-offset-2 hover:underline"
                  >
                    {t("Configure")}
                  </button>
                )}
              </div>
            )}
          </div>

          {activeProvider && (
            <div className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-3">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className="text-xs font-medium text-[var(--foreground)]">
                    {t("Engine defaults")}
                  </div>
                  <p className="mt-0.5 text-xs leading-relaxed text-[var(--muted-foreground)]">
                    {t(
                      "This knowledge base starts with the saved engine configuration.",
                    )}
                  </p>
                </div>
                {onConfigureProvider && (
                  <button
                    type="button"
                    onClick={() => onConfigureProvider(provider)}
                    className="inline-flex shrink-0 items-center gap-1 text-xs font-medium text-[var(--primary)] hover:underline"
                  >
                    {t("Edit defaults")}
                    <ChevronRight className="h-3 w-3" />
                  </button>
                )}
              </div>
              {engineDefaultSummary.length > 0 && (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {engineDefaultSummary.map((item) => (
                    <span
                      key={item}
                      className="rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-1 text-xs text-[var(--muted-foreground)]"
                    >
                      {item}
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}

          {modeOptions.length > 0 && (
            <div>
              <label className="mb-1 block text-xs font-medium text-[var(--muted-foreground)]">
                {t("Retrieval mode")}
              </label>
              <select
                aria-label={t("Retrieval mode")}
                value={retrievalMode}
                onChange={(event) => setRetrievalMode(event.target.value)}
                disabled={submitting}
                className="w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-[12.5px] text-[var(--foreground)] outline-none transition-colors focus:border-[var(--ring)] disabled:opacity-50"
              >
                <option value="">
                  {t("Use engine default: {{mode}}", {
                    mode: activeProvider?.default_mode || modeOptions[0],
                  })}
                </option>
                {modeOptions.map((item) => (
                  <option key={item} value={item}>
                    {item}
                  </option>
                ))}
              </select>
              <p className="mt-1 text-xs text-[var(--muted-foreground)]">
                {t(
                  "This override applies only to this knowledge base; the engine default stays unchanged.",
                )}
              </p>
            </div>
          )}

          {isPageIndexOSS && (
            <div>
              <label className="mb-1 block text-xs font-medium text-[var(--muted-foreground)]">
                {t("Index mode")}
                <span className="ml-2 text-[var(--muted-foreground)]">
                  · {t("optional")}
                </span>
              </label>
              <select
                aria-label={t("Index mode")}
                value={pageIndexMode}
                onChange={(event) =>
                  setPageIndexMode(event.target.value as "" | "flash" | "standard")
                }
                disabled={submitting}
                className="w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-[12.5px] text-[var(--foreground)] outline-none transition-colors focus:border-[var(--ring)] disabled:opacity-50"
              >
                <option value="">
                  {t("Default — Flash, summaries and full optimization")}
                </option>
                <option value="flash">{t("Flash")}</option>
                <option value="standard">{t("Standard")}</option>
              </select>
              <p className="mt-1 text-xs text-[var(--muted-foreground)]">
                {t(
                  "Uses the globally active LLM credential. Leaving this unset delegates to the PageIndex SDK default.",
                )}
              </p>
            </div>
          )}
        </div>
      </details>
    </>
  );
}

function LinkModeFields({
  providers,
  linkSource,
  setLinkSource,
  linkIsObsidian,
  folderPath,
  setFolderPath,
  submitting,
  probing,
  probe,
  onProbe,
  t,
}: {
  providers: RagProviderSummary[];
  linkSource: string;
  setLinkSource: (id: string) => void;
  linkIsObsidian: boolean;
  folderPath: string;
  setFolderPath: (value: string) => void;
  submitting: boolean;
  probing: boolean;
  probe: LinkedFolderProbe | null;
  onProbe: () => void;
  t: TFn;
}) {
  return (
    <>
      <div>
        <label className="mb-1.5 block text-xs font-medium text-[var(--muted-foreground)]">
          {t("Source")}
        </label>
        <div className="grid gap-2 sm:grid-cols-2">
          {providers.map((p) => {
            const selected = !linkIsObsidian && linkSource === p.id;
            const enabled = Boolean(p.linkable);
            const disabled = submitting || !enabled;
            return (
              <Tooltip
                key={p.id}
                label={
                  enabled
                    ? p.name
                    : t("This engine's index lives in the cloud and can't be linked.")
                }
                suppressed={enabled}
                side="top"
              >
                <button
                  type="button"
                  disabled={disabled}
                  onClick={() => setLinkSource(p.id)}
                  aria-label={p.name}
                  className={`group flex h-full w-full flex-col gap-1 rounded-2xl border p-3 text-left transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${
                    selected
                      ? "border-[var(--primary)] bg-[var(--accent)]"
                      : "border-[var(--border)] hover:border-[var(--ring)]"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="flex min-w-0 items-center gap-2 text-[13px] font-medium text-[var(--foreground)]">
                      <KnowledgeEngineIcon engine={p.id} size={24} />
                      <span className="truncate">{p.name}</span>
                    </span>
                    {selected ? (
                      <Check className="h-3.5 w-3.5 text-[var(--primary)]" />
                    ) : null}
                  </div>
                  <span className="text-xs leading-snug text-[var(--muted-foreground)]">
                    {p.description}
                  </span>
                </button>
              </Tooltip>
            );
          })}

          <button
            type="button"
            disabled={submitting}
            onClick={() => setLinkSource(OBSIDIAN_SOURCE)}
            className={`group flex flex-col gap-1 rounded-2xl border p-3 text-left transition-colors disabled:opacity-50 ${
              linkIsObsidian
                ? "border-[var(--primary)] bg-[var(--accent)]"
                : "border-[var(--border)] hover:border-[var(--ring)]"
            }`}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="flex items-center gap-2 text-[13px] font-medium text-[var(--foreground)]">
                <KnowledgeEngineIcon engine="obsidian" size={24} />
                {t("Obsidian")}
              </span>
              {linkIsObsidian && (
                <Check className="h-3.5 w-3.5 text-[var(--primary)]" />
              )}
            </div>
            <span className="text-xs leading-snug text-[var(--muted-foreground)]">
              {t(
                "A live Obsidian vault — browsed and edited in place, no index.",
              )}
            </span>
          </button>
        </div>
      </div>

      <div>
        <label className="mb-1 block text-xs font-medium text-[var(--muted-foreground)]">
          {linkIsObsidian ? t("Vault path") : t("Folder path")}
        </label>
        <div className="flex gap-2">
          <input
            aria-label={linkIsObsidian ? t("Vault path") : t("Folder path")}
            value={folderPath}
            onChange={(event) => setFolderPath(event.target.value)}
            disabled={submitting}
            placeholder={
              linkIsObsidian ? EXAMPLE_VAULT_PATH : EXAMPLE_INDEX_PATH
            }
            className="w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-2 font-mono text-[12.5px] text-[var(--foreground)] outline-none transition-colors focus:border-[var(--ring)] disabled:opacity-50"
          />
          {!linkIsObsidian && (
            <button
              type="button"
              onClick={onProbe}
              disabled={
                submitting || probing || folderPath.trim().length === 0
              }
              className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--ring)] disabled:cursor-not-allowed disabled:opacity-40"
            >
              {probing ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <FolderSearch className="h-3.5 w-3.5" />
              )}
              {t("Check folder")}
            </button>
          )}
        </div>
        <p className="mt-1 text-xs text-[var(--muted-foreground)]">
          {linkIsObsidian
            ? t("The absolute path to the vault folder on this machine.")
            : t(
                "The absolute path to a knowledge base folder on this machine — nothing is copied.",
              )}
        </p>
      </div>

      {!linkIsObsidian && probe && <ProbeVerdict probe={probe} t={t} />}
    </>
  );
}

function ProbeVerdict({ probe, t }: { probe: LinkedFolderProbe; t: TFn }) {
  if (!probe.ok) {
    return (
      <div className="rounded-lg border border-[var(--border)] bg-[var(--warning-surface)] px-3 py-2 text-xs text-[var(--danger-text)]">
        <span className="flex items-center gap-1.5 font-medium">
          <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
          {t("This folder can't be linked")}
        </span>
        {probe.error && <p className="mt-1 leading-relaxed">{probe.error}</p>}
      </div>
    );
  }

  const compatible = probe.embedding.compatible;
  return (
    <div className="space-y-2 rounded-lg border border-[var(--border)] bg-[var(--secondary)] px-3 py-2.5 text-xs">
      <div className="flex items-center gap-1.5 font-medium text-[var(--success-foreground)]">
        <Check className="h-3.5 w-3.5 shrink-0" />
        {t("Ready index found")}
      </div>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-[var(--muted-foreground)]">
        {probe.version && <span className="font-mono">{probe.version}</span>}
        {probe.doc_count != null && (
          <span>{t("{{count}} documents", { count: probe.doc_count })}</span>
        )}
        {compatible === true && (
          <span className="inline-flex items-center gap-1 text-[var(--success-foreground)]">
            <Check className="h-3 w-3" />
            {t("Embedding model matches")}
          </span>
        )}
      </div>
      {probe.warnings.map((warning, index) => (
        <p
          key={index}
          className="flex items-start gap-1.5 leading-relaxed text-[var(--warning-foreground)]"
        >
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span>{warning}</span>
        </p>
      ))}
    </div>
  );
}
