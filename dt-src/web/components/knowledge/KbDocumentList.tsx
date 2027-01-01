"use client";

import Tooltip from "@/shared/ui/Tooltip";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  Check,
  ChevronDown,
  ChevronRight,
  Folder,
  FolderPlus,
  Loader2,
  MoveRight,
  PanelLeftClose,
  PanelLeftOpen,
  RefreshCw,
  Trash2,
  X,
} from "lucide-react";
import { invalidateClientCache } from "@/lib/client-cache";
import { isImeComposing } from "@/lib/ime";
import {
  createKbFolder,
  deleteKbFile,
  listKnowledgeBaseFiles,
  moveKbFile,
  updateKbFileRole,
  type KbDocRole,
  type KnowledgeBaseFile,
} from "@/features/knowledge/api/files";
import { docIconFor, formatBytes } from "@/lib/doc-attachments";

const DOC_ROLES: readonly KbDocRole[] = [
  "syllabus",
  "past_exam",
  "slides",
  "textbook",
];

/** Cap DOM nodes for large course directories (>60 items) to avoid lag (#3587). */
export const KB_LIST_PAGE_SIZE = 60;

interface VisibleTreeRow {
  node: TreeNode;
  depth: number;
}

function flattenVisibleTree(
  nodes: TreeNode[],
  expanded: ReadonlySet<string>,
  depth = 0,
  out: VisibleTreeRow[] = [],
): VisibleTreeRow[] {
  for (const node of nodes) {
    out.push({ node, depth });
    if (node.type === "folder" && expanded.has(node.path) && node.children.length > 0) {
      flattenVisibleTree(node.children, expanded, depth + 1, out);
    }
  }
  return out;
}

function roleBadgeTone(role: KbDocRole): {
  bg: string;
  fg: string;
  border: string;
} {
  switch (role) {
    case "syllabus":
      return {
        bg: "var(--accent)",
        fg: "var(--accent-foreground)",
        border: "var(--primary)",
      };
    case "past_exam":
      return {
        bg: "var(--warning-surface)",
        fg: "var(--warning-foreground)",
        border: "var(--warning)",
      };
    case "slides":
      return {
        bg: "var(--success-surface)",
        fg: "var(--success-foreground)",
        border: "var(--success)",
      };
    case "textbook":
    default:
      return {
        bg: "var(--secondary)",
        fg: "var(--foreground-secondary)",
        border: "var(--border)",
      };
  }
}

interface KbDocumentListProps {
  kbName: string;
  /** Refresh trigger: bumping this prop forces a re-fetch (e.g. after upload). */
  refreshKey?: number;
  selectedFile: string | null;
  onSelect: (file: KnowledgeBaseFile | null) => void;
  collapsed: boolean;
  onToggleCollapsed: () => void;
  readOnly?: boolean;
  onFileRoleChanged?: (filename: string, nextRole: KbDocRole) => void;
  onFilesLoaded?: (files: KnowledgeBaseFile[]) => void;
}

interface TreeNode {
  name: string; // segment label
  path: string; // full POSIX path relative to raw/
  type: "file" | "folder";
  file?: KnowledgeBaseFile;
  children: TreeNode[];
}

function parentOf(path: string): string {
  const idx = path.lastIndexOf("/");
  return idx === -1 ? "" : path.slice(0, idx);
}

function buildTree(entries: KnowledgeBaseFile[]): {
  root: TreeNode[];
  folderPaths: string[];
} {
  const folders = new Map<string, TreeNode>();
  const root: TreeNode[] = [];
  const folderPaths: string[] = [];

  const ensureFolder = (path: string): TreeNode => {
    const existing = folders.get(path);
    if (existing) return existing;
    const node: TreeNode = {
      name: path.slice(path.lastIndexOf("/") + 1),
      path,
      type: "folder",
      children: [],
    };
    folders.set(path, node);
    folderPaths.push(path);
    const parent = parentOf(path);
    if (parent) ensureFolder(parent).children.push(node);
    else root.push(node);
    return node;
  };

  // Folders first so a file's parent always exists, and empty folders show.
  for (const entry of entries) {
    if (entry.type === "folder") ensureFolder(entry.name);
  }
  for (const entry of entries) {
    if (entry.type === "folder") continue;
    const node: TreeNode = {
      name: entry.name.slice(entry.name.lastIndexOf("/") + 1),
      path: entry.name,
      type: "file",
      file: entry,
      children: [],
    };
    const parent = parentOf(entry.name);
    if (parent) ensureFolder(parent).children.push(node);
    else root.push(node);
  }

  const sortNodes = (nodes: TreeNode[]) => {
    nodes.sort((a, b) => {
      if (a.type !== b.type) return a.type === "folder" ? -1 : 1;
      return a.name.toLowerCase().localeCompare(b.name.toLowerCase());
    });
    nodes.forEach((n) => n.children.length && sortNodes(n.children));
  };
  sortNodes(root);
  folderPaths.sort((a, b) => a.toLowerCase().localeCompare(b.toLowerCase()));
  return { root, folderPaths };
}

export default function KbDocumentList({
  kbName,
  refreshKey = 0,
  selectedFile,
  onSelect,
  collapsed,
  onToggleCollapsed,
  readOnly = false,
  onFileRoleChanged,
  onFilesLoaded,
}: KbDocumentListProps) {
  const { t } = useTranslation();
  const [files, setFiles] = useState<KnowledgeBaseFile[]>([]);
  const onFilesLoadedRef = useRef(onFilesLoaded);
  onFilesLoadedRef.current = onFilesLoaded;
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [newFolderOpen, setNewFolderOpen] = useState(false);
  const [newFolderName, setNewFolderName] = useState("");
  const [moveMenuFor, setMoveMenuFor] = useState<string | null>(null);
  const [roleMenuFor, setRoleMenuFor] = useState<string | null>(null);
  const [confirmDeleteFor, setConfirmDeleteFor] = useState<string | null>(null);
  const [dragPath, setDragPath] = useState<string | null>(null);
  const [dropTarget, setDropTarget] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [pageIndex, setPageIndex] = useState(0);
  const [collapsedRailLimit, setCollapsedRailLimit] = useState(KB_LIST_PAGE_SIZE);

  const load = useCallback(
    async (force = false) => {
      setLoading(true);
      setError(null);
      try {
        if (force) invalidateClientCache(`knowledge:files:${kbName}`);
        const next = await listKnowledgeBaseFiles(kbName, { force });
        setFiles(next);
        onFilesLoadedRef.current?.(next);
        // Default-expand every folder for small/medium KBs, but collapse folders
        // when a course archive has >60 items so initial render stays fast (#3587).
        setExpanded(
          next.length > KB_LIST_PAGE_SIZE
            ? new Set()
            : new Set(next.filter((e) => e.type === "folder").map((e) => e.name)),
        );
        setPageIndex(0);
        setCollapsedRailLimit(KB_LIST_PAGE_SIZE);
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      } finally {
        setLoading(false);
      }
    },
    [kbName],
  );

  useEffect(() => {
    void load(refreshKey > 0);
  }, [load, refreshKey]);

  useEffect(() => {
    if (!roleMenuFor) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setRoleMenuFor(null);
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [roleMenuFor]);

  const { root, folderPaths } = useMemo(() => buildTree(files), [files]);
  const fileEntries = useMemo(
    () => files.filter((e) => e.type !== "folder"),
    [files],
  );
  const visibleRows = useMemo(
    () => flattenVisibleTree(root, expanded),
    [root, expanded],
  );
  const totalPages = Math.max(1, Math.ceil(visibleRows.length / KB_LIST_PAGE_SIZE));
  const safePageIndex = Math.min(pageIndex, totalPages - 1);
  useEffect(() => {
    if (pageIndex > totalPages - 1) {
      setPageIndex(Math.max(0, totalPages - 1));
    }
  }, [pageIndex, totalPages]);
  const pagedRows = useMemo(() => {
    if (visibleRows.length <= KB_LIST_PAGE_SIZE) return visibleRows;
    const start = safePageIndex * KB_LIST_PAGE_SIZE;
    return visibleRows.slice(start, start + KB_LIST_PAGE_SIZE);
  }, [visibleRows, safePageIndex]);

  const toggleFolder = (path: string) =>
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(path)) next.delete(path);
      else next.add(path);
      return next;
    });

  const handleCreateFolder = async () => {
    const name = newFolderName.trim();
    if (!name) return;
    setBusy(true);
    try {
      await createKbFolder(kbName, name);
      setNewFolderName("");
      setNewFolderOpen(false);
      await load(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleMove = async (source: string, destFolder: string) => {
    setMoveMenuFor(null);
    setDropTarget(null);
    setDragPath(null);
    if (parentOf(source) === destFolder) return; // already there
    setBusy(true);
    try {
      await moveKbFile(kbName, source, destFolder);
      const basename = source.slice(source.lastIndexOf("/") + 1);
      const newPath = destFolder ? `${destFolder}/${basename}` : basename;
      await load(true);
      // Keep the preview pointed at the moved file if it was selected.
      if (selectedFile === source) {
        const moved = files.find((f) => f.name === source);
        onSelect({
          ...(moved ?? { name: newPath }),
          name: newPath,
          type: "file",
        });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const roleLabel = (role: KbDocRole) => {
    switch (role) {
      case "syllabus":
        return t("knowledge.docRole.syllabus", { defaultValue: "Syllabus" });
      case "past_exam":
        return t("knowledge.docRole.past_exam", { defaultValue: "Past exam" });
      case "slides":
        return t("knowledge.docRole.slides", { defaultValue: "Slides" });
      case "textbook":
      default:
        return t("knowledge.docRole.textbook", { defaultValue: "Textbook" });
    }
  };

  const handleChangeRole = async (path: string, nextRole: KbDocRole) => {
    setRoleMenuFor(null);
    if (readOnly) return;
    const prevFiles = files;
    setFiles((cur) =>
      cur.map((item) =>
        item.name === path
          ? { ...item, doc_role: nextRole, doc_role_source: "manual" }
          : item,
      ),
    );
    setBusy(true);
    try {
      await updateKbFileRole(kbName, path, nextRole);
      onFileRoleChanged?.(path, nextRole);
    } catch (err) {
      setFiles(prevFiles);
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (path: string) => {
    setConfirmDeleteFor(null);
    setBusy(true);
    try {
      await deleteKbFile(kbName, path);
      // Drop the preview if the deleted file was the one being shown.
      if (selectedFile === path) onSelect(null);
      await load(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  if (collapsed) {
    return (
      <div
        role="region"
        aria-label={t("Files")}
        className="flex h-full w-[44px] shrink-0 flex-col items-center gap-1 border-r border-[var(--border)] bg-card/40 py-2"
      >
        <Tooltip label={t("Expand")} side="top">
          <button
            type="button"
            onClick={onToggleCollapsed}
            aria-label={t("Expand")}
            className="flex h-7 w-7 items-center justify-center rounded-md text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
          >
            <PanelLeftOpen size={13} strokeWidth={1.7} />
          </button>
        </Tooltip>
        <div className="my-1 h-px w-6 bg-border/60" />
        <div className="flex w-full flex-1 flex-col items-center gap-0.5 overflow-y-auto pb-2">
          {fileEntries.slice(0, collapsedRailLimit).map((file) => {
            const spec = docIconFor(file.name);
            const Icon = spec.Icon;
            const active = selectedFile === file.name;
            return (
              <button
                key={file.name}
                type="button"
                onClick={() => onSelect(file)}

                aria-label={file.name}
                className={`relative flex h-8 w-8 shrink-0 items-center justify-center rounded-md transition-colors ${
                  active
                    ? "bg-primary/12 ring-1 ring-primary/40"
                    : "hover:bg-muted/60"
                }`}
              >
                {active && (
                  <span className="absolute -left-1 top-1/2 h-4 w-[2.5px] -translate-y-1/2 rounded-full bg-[var(--primary)]" />
                )}
                <Icon size={13} strokeWidth={1.6} className={spec.tint} />
              </button>
            );
          })}
          {fileEntries.length > collapsedRailLimit && (
            <button
              type="button"
              data-testid="kb-rail-load-more"
              aria-label={t("wave2Docs.listLoadMore", {
                count: Math.min(
                  KB_LIST_PAGE_SIZE,
                  fileEntries.length - collapsedRailLimit,
                ),
              })}
              onClick={() =>
                setCollapsedRailLimit((prev) => prev + KB_LIST_PAGE_SIZE)
              }
              className="mt-1 flex h-7 w-8 shrink-0 items-center justify-center rounded-md border border-[var(--border)] bg-[var(--card)] text-xs font-medium text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
            >
              +{Math.min(KB_LIST_PAGE_SIZE, fileEntries.length - collapsedRailLimit)}
            </button>
          )}
        </div>
      </div>
    );
  }

  const renderNode = (node: TreeNode, depth: number): React.ReactNode => {
    const indent = { paddingLeft: `${depth * 12 + 8}px` };
    if (node.type === "folder") {
      const open = expanded.has(node.path);
      const isDrop = dropTarget === node.path;
      return (
        <li key={`d:${node.path}`}>
          <div
            onClick={() => toggleFolder(node.path)}
            onDragOver={(e) => {
              e.preventDefault();
              e.stopPropagation();
              setDropTarget(node.path);
            }}
            onDragLeave={() =>
              setDropTarget((cur) => (cur === node.path ? null : cur))
            }
            onDrop={(e) => {
              e.preventDefault();
              e.stopPropagation();
              const src = e.dataTransfer.getData("text/plain");
              if (src) void handleMove(src, node.path);
            }}
            style={indent}
            className={`flex cursor-pointer items-center gap-1 rounded-md py-1.5 pr-2 text-left transition-colors ${
              isDrop
                ? "bg-primary/15 ring-1 ring-primary/40"
                : "hover:bg-muted/50"
            }`}
          >
            {open ? (
              <ChevronDown className="h-3 w-3 shrink-0 text-[var(--muted-foreground)]" />
            ) : (
              <ChevronRight className="h-3 w-3 shrink-0 text-[var(--muted-foreground)]" />
            )}
            <Folder className="h-3.5 w-3.5 shrink-0 text-[var(--muted-foreground)]" />
            <span className="truncate text-[12px] font-medium text-[var(--foreground)]">
              {node.name}
            </span>
          </div>
        </li>
      );
    }

    const spec = docIconFor(node.name);
    const Icon = spec.Icon;
    const active = selectedFile === node.path;
    const file = node.file!;
    const currentRole: KbDocRole = file.doc_role ?? "textbook";
    const badgeTone = roleBadgeTone(currentRole);
    return (
      <li key={`f:${node.path}`} className="group/row relative">
        <div
          draggable
          onDragStart={(e) => {
            e.dataTransfer.setData("text/plain", node.path);
            e.dataTransfer.effectAllowed = "move";
            setDragPath(node.path);
          }}
          onDragEnd={() => setDragPath(null)}
          style={indent}
          className={`relative flex items-start gap-1.5 rounded-md py-1.5 pr-1.5 text-left transition-colors ${
            active
              ? "bg-primary/10 text-[var(--foreground)]"
              : "hover:bg-muted/50"
          } ${dragPath === node.path ? "opacity-50" : ""}`}
        >
          <div className="min-w-0 flex-1">
            <Tooltip label={node.name}>
              <button
                type="button"
                onClick={() => onSelect(file)}
                aria-label={node.path}
                className="flex w-full min-w-0 items-center gap-1.5 text-left"
              >
                <Icon
                  size={13}
                  strokeWidth={1.6}
                  className={`shrink-0 ${spec.tint}`}
                />
                <span className="min-w-0 flex-1 truncate text-[12px] font-medium text-[var(--foreground)]">
                  {node.name}
                </span>
              </button>
            </Tooltip>
            <div className="mt-0.5 flex items-center gap-1.5 pl-5">
              <span className="min-w-0 truncate text-[10px] text-[var(--muted-foreground)]">
                {file.size ? formatBytes(file.size) : ""}
                {file.modified ? ` · ${formatRelative(file.modified)}` : ""}
              </span>
              <button
                type="button"
                disabled={readOnly || busy}
                data-testid={`kb-file-role-badge-${node.path}`}
                aria-haspopup="menu"
                aria-expanded={roleMenuFor === node.path}
                aria-label={t("knowledge.docRole.changeAria", {
                  name: node.name,
                  role: roleLabel(currentRole),
                  defaultValue: "Change document role for {{name}} ({{role}})",
                })}
                onClick={(e) => {
                  e.stopPropagation();
                  if (readOnly) return;
                  setMoveMenuFor(null);
                  setConfirmDeleteFor(null);
                  setRoleMenuFor((cur) => (cur === node.path ? null : node.path));
                }}
                style={{
                  backgroundColor: badgeTone.bg,
                  color: badgeTone.fg,
                  borderColor: badgeTone.border,
                }}
                className="inline-flex shrink-0 items-center rounded-full border px-1.5 py-0 text-xs font-medium leading-4 transition-opacity hover:opacity-85 disabled:cursor-default disabled:opacity-75"
              >
                {roleLabel(currentRole)}
              </button>
            </div>
          </div>
          {confirmDeleteFor === node.path ? (
            <div className="flex shrink-0 items-center gap-0.5 pr-0.5">
              <span className="px-0.5 text-[10px] font-medium text-destructive">
                {t("Delete?")}
              </span>
              <Tooltip label={t("Confirm delete")} side="top">
                <button
                  type="button"
                  onClick={() => void handleDelete(node.path)}
                  disabled={busy}
                  aria-label={t("Confirm delete")}
                  className="rounded p-1 text-destructive transition-colors hover:bg-destructive/15 disabled:opacity-40"
                >
                  <Check className="h-3.5 w-3.5" />
                </button>
              </Tooltip>
              <Tooltip label={t("Cancel")} side="top">
                <button
                  type="button"
                  onClick={() => setConfirmDeleteFor(null)}
                  aria-label={t("Cancel")}
                  className="rounded p-1 text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </Tooltip>
            </div>
          ) : (
            <div className="pointer-events-none absolute right-1 top-1 flex shrink-0 items-center rounded bg-[var(--background)] pl-1 opacity-0 transition-opacity group-focus-within/row:pointer-events-auto group-focus-within/row:opacity-100 group-hover/row:pointer-events-auto group-hover/row:opacity-100">
              <Tooltip label={t("Move to…")} side="top">
                <button
                  type="button"
                  onClick={() => {
                    setConfirmDeleteFor(null);
                    setMoveMenuFor((cur) =>
                      cur === node.path ? null : node.path,
                    );
                  }}
                  aria-label={t("Move to…")}
                  className="rounded p-1 text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
                >
                  <MoveRight className="h-3.5 w-3.5" />
                </button>
              </Tooltip>
              <Tooltip label={t("Delete file")} side="top">
                <button
                  type="button"
                  onClick={() => {
                    setMoveMenuFor(null);
                    setConfirmDeleteFor(node.path);
                  }}
                  aria-label={t("Delete file")}
                  className="rounded p-1 text-[var(--muted-foreground)] transition-colors hover:bg-destructive/15 hover:text-destructive"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </Tooltip>
            </div>
          )}
        </div>

        {roleMenuFor === node.path && !readOnly && (
          <>
            <div
              className="fixed inset-0 z-10"
              onClick={() => setRoleMenuFor(null)}
            />
            <div
              role="menu"
              data-testid={`kb-file-role-menu-${node.path}`}
              className="absolute right-1 top-8 z-20 w-36 rounded-lg border border-[var(--border)] bg-[var(--popover)] py-1 shadow-[var(--shadow-raised)]"
            >
              <div className="px-2.5 py-1 text-xs font-medium text-[var(--muted-foreground)]">
                {t("knowledge.docRole.menuHeading", {
                  defaultValue: "Document role",
                })}
              </div>
              {DOC_ROLES.map((r) => {
                const selected = currentRole === r;
                return (
                  <button
                    key={r}
                    type="button"
                    role="menuitemradio"
                    aria-checked={selected}
                    data-testid={`kb-file-role-option-${r}`}
                    onClick={() => void handleChangeRole(node.path, r)}
                    className="flex w-full items-center justify-between px-2.5 py-1.5 text-left text-xs text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]"
                  >
                    <span>{roleLabel(r)}</span>
                    {selected ? (
                      <Check
                        className="h-3.5 w-3.5 text-[var(--primary)]"
                        aria-hidden="true"
                      />
                    ) : null}
                  </button>
                );
              })}
            </div>
          </>
        )}

        {moveMenuFor === node.path && (
          <>
            <div
              className="fixed inset-0 z-10"
              onClick={() => setMoveMenuFor(null)}
            />
            <div className="absolute right-1 top-8 z-20 max-h-60 w-44 overflow-y-auto rounded-lg border border-[var(--border)] bg-[var(--card)] py-1 shadow-lg">
              <div className="px-2.5 py-1 text-xs text-[var(--muted-foreground)]">
                {t("Move to")}
              </div>
              {parentOf(node.path) !== "" && (
                <button
                  type="button"
                  onClick={() => void handleMove(node.path, "")}
                  className="block w-full truncate px-2.5 py-1.5 text-left text-[12px] text-[var(--foreground)] transition-colors hover:bg-muted/60"
                >
                  / {t("Root")}
                </button>
              )}
              {folderPaths
                .filter((p) => p !== parentOf(node.path))
                .map((p) => (
                  <button
                    key={p}
                    type="button"
                    onClick={() => void handleMove(node.path, p)}
                    className="block w-full truncate px-2.5 py-1.5 text-left text-[12px] text-[var(--foreground)] transition-colors hover:bg-muted/60"
                  >
                    {p}
                  </button>
                ))}
              {folderPaths.length === 0 && parentOf(node.path) === "" && (
                <div className="px-2.5 py-1.5 text-[11px] text-[var(--muted-foreground)]">
                  {t("No folders yet")}
                </div>
              )}
            </div>
          </>
        )}
      </li>
    );
  };

  return (
    <div
      role="region"
      aria-label={t("Files")}
      className="flex h-full w-[220px] shrink-0 flex-col border-r border-[var(--border)] bg-card/40"
    >
      <div className="flex items-center justify-between gap-1 px-2.5 pb-1.5 pt-2.5">
        <div className="flex min-w-0 items-center gap-1.5">
          <span className="text-[12px] font-medium text-[var(--foreground)]">
            {t("Files")}
          </span>
          <span className="rounded-full bg-[var(--muted)] px-1.5 py-0 text-[10px] text-[var(--muted-foreground)]">
            {fileEntries.length}
          </span>
        </div>
        <div className="flex shrink-0 items-center gap-0.5">
          <Tooltip label={t("New folder")} side="top">
            <button
              type="button"
              onClick={() => {
                setNewFolderOpen((v) => !v);
                setNewFolderName("");
              }}
              aria-label={t("New folder")}
              className="rounded-md p-1 text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
            >
              <FolderPlus size={13} strokeWidth={1.7} />
            </button>
          </Tooltip>
          <Tooltip label={t("Refresh")} side="top">
            <button
              type="button"
              onClick={() => void load(true)}
              aria-label={t("Refresh")}
              disabled={loading || busy}
              className="rounded-md p-1 text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:opacity-40"
            >
              {loading ? (
                <Loader2 className="h-3 w-3 animate-spin" />
              ) : (
                <RefreshCw className="h-3 w-3" />
              )}
            </button>
          </Tooltip>
          <Tooltip label={t("Collapse")} side="top">
            <button
              type="button"
              onClick={onToggleCollapsed}
              aria-label={t("Collapse")}
              className="rounded-md p-1 text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
            >
              <PanelLeftClose size={12} strokeWidth={1.7} />
            </button>
          </Tooltip>
        </div>
      </div>

      {newFolderOpen && (
        <div className="flex items-center gap-1 px-2.5 pb-1.5">
          <input
            aria-label={t("Folder name")}
            value={newFolderName}
            onChange={(e) => setNewFolderName(e.target.value)}
            onKeyDown={(e) => {
              if (isImeComposing(e)) return;
              if (e.key === "Enter") void handleCreateFolder();
              if (e.key === "Escape") setNewFolderOpen(false);
            }}
            autoFocus
            placeholder={t("Folder name")}
            className="min-w-0 flex-1 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-1 text-[12px] text-[var(--foreground)] outline-none focus:border-foreground/25"
          />
          <button
            type="button"
            onClick={() => void handleCreateFolder()}
            disabled={busy || !newFolderName.trim()}
            className="shrink-0 rounded-md bg-[var(--primary)] px-2 py-1 text-[11px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-40"
          >
            {t("Add")}
          </button>
        </div>
      )}

      <div
        className="flex-1 overflow-y-auto px-1.5 pb-2.5"
        onDragOver={(e) => {
          e.preventDefault();
          setDropTarget("");
        }}
        onDrop={(e) => {
          e.preventDefault();
          const src = e.dataTransfer.getData("text/plain");
          if (src) void handleMove(src, "");
        }}
      >
        {error ? (
          <div className="rounded-md border border-destructive/30 bg-destructive/10 px-2.5 py-2 text-[11px] text-destructive">
            {error}
            <button
              type="button"
              onClick={() => void load(true)}
              className="ml-1 underline"
            >
              {t("Retry")}
            </button>
          </div>
        ) : loading && !files.length ? (
          <div className="space-y-1">
            {[0, 1, 2].map((i) => (
              <div
                key={i}
                className="h-8 rounded-md bg-muted/50"
              />
            ))}
          </div>
        ) : fileEntries.length === 0 && folderPaths.length === 0 ? (
          <div className="px-2 py-6 text-center text-[11px] text-[var(--muted-foreground)]">
            <Folder className="mx-auto mb-1.5 h-3.5 w-3.5 opacity-50" />
            {t("No files yet. Add one using the Add Documents tab.")}
          </div>
        ) : (
          <>
            <ul className="space-y-px" data-testid="kb-document-tree">
              {pagedRows.map(({ node, depth }) => renderNode(node, depth))}
            </ul>
            {visibleRows.length > KB_LIST_PAGE_SIZE && (
              <div
                data-testid="kb-list-pagination"
                className="mt-2 flex flex-col gap-1.5 border-t border-[var(--border)] px-1 pt-2 text-xs text-[var(--muted-foreground)]"
              >
                <div className="flex items-center justify-between">
                  <span>
                    {t("wave2Docs.listShowingRange", {
                      shown: pagedRows.length,
                      total: visibleRows.length,
                    })}
                  </span>
                  <span className="tabular-nums">
                    {t("wave2Docs.listPageSummary", {
                      page: safePageIndex + 1,
                      pages: totalPages,
                    })}
                  </span>
                </div>
                <div className="flex items-center justify-between gap-1">
                  <button
                    type="button"
                    data-testid="kb-list-prev-page"
                    disabled={safePageIndex <= 0}
                    onClick={() => setPageIndex((p) => Math.max(0, p - 1))}
                    className="flex-1 rounded-md border border-[var(--border)] bg-[var(--card)] px-2 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    {t("wave2Docs.listPrevPage")}
                  </button>
                  <button
                    type="button"
                    data-testid="kb-list-next-page"
                    disabled={safePageIndex >= totalPages - 1}
                    onClick={() =>
                      setPageIndex((p) => Math.min(totalPages - 1, p + 1))
                    }
                    className="flex-1 rounded-md border border-[var(--border)] bg-[var(--card)] px-2 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    {t("wave2Docs.listNextPage")}
                  </button>
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}

function formatRelative(unixSeconds: number): string {
  const ts = unixSeconds * 1000;
  const diff = Date.now() - ts;
  if (diff < 60_000) return "just now";
  if (diff < 60 * 60_000) return `${Math.floor(diff / 60_000)}m ago`;
  if (diff < 24 * 60 * 60_000)
    return `${Math.floor(diff / (60 * 60_000))}h ago`;
  if (diff < 30 * 24 * 60 * 60_000)
    return `${Math.floor(diff / (24 * 60 * 60_000))}d ago`;
  return new Date(ts).toLocaleDateString();
}
