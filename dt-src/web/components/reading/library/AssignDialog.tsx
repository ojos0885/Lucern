"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";
import { Loader2 } from "lucide-react";
import { Button, Dialog } from "@/shared/ui";
import { readingMaterialRoute } from "@/lib/learning-routes";
import { addReadingWorkspaceMaterial, type ReadingLibraryMaterial, type ReadingWorkspace } from "@/lib/reading-workspace-api";
import { listKnowledgeBases, type KnowledgeBaseSummary } from "@/features/knowledge/api/client";
import { mountReadingMaterialInKnowledgeBase } from "@/lib/reading-workspace-api";
import { AddMaterialsDialog } from "./AddMaterialsDialog";

export function AssignDialog({
  material,
  collections,
  onClose,
  onAssigned,
}: {
  material: ReadingLibraryMaterial;
  collections: ReadingWorkspace[];
  onClose: () => void;
  onAssigned: () => Promise<void>;
}) {
  const { t } = useTranslation();
  const router = useRouter();
  const [working, setWorking] = useState("");
  const [error, setError] = useState("");
  const [creating, setCreating] = useState(false);
  const [knowledgeBases, setKnowledgeBases] = useState<KnowledgeBaseSummary[]>([]);
  useEffect(() => {
    let active = true;
    void listKnowledgeBases({workspaceId: material.content_workspace_id ?? ""})
      .then(items => {
        if (active) setKnowledgeBases(items.filter(kb =>
          !kb.read_only && kb.available !== false && !["obsidian","linked"].includes(String(kb.metadata?.kb_type ?? ""))
        ));
      }).catch(() => {});
    return () => { active = false; };
  }, [material.content_workspace_id]);

  const held = new Set(
    (material.collections ?? []).map(row => row.workspace_id)
  );
  const available = collections.filter(
    collection => !held.has(collection.workspace_id)
  );

  if (creating) {
    return (
      <AddMaterialsDialog
        mode="create"
        initialMaterial={material}
        onClose={() => setCreating(false)}
        onDone={({ workspace }) => {
          if (workspace) {
            router.push(
              readingMaterialRoute(
                workspace.workspace_id,
                material.material_id,
                material.content_workspace_id ?? "",
              ),
            );
          }
        }}
      />
    );
  }

  return (
    <Dialog open size="sm" title={t("Add to a collection")} description={material.title}
      closeLabel={t("Close")} busy={Boolean(working)} onClose={onClose}>
        <div className="min-h-0 flex-1 overflow-y-auto p-2">
          {available.length ? (
            available.map(collection => (
              <button
                key={collection.workspace_id}
                type="button"
                disabled={Boolean(working)}
                onClick={() => {
                  setWorking(collection.workspace_id);
                  setError("");
                  void addReadingWorkspaceMaterial(
                    collection.workspace_id,
                    material.material_id,
                    true,
                    material.content_workspace_id ?? collection.content_workspace_id ?? "",
                  )
                    .then(onAssigned)
                    .catch(caught =>
                      setError(
                        caught instanceof Error
                          ? caught.message
                          : t("Save failed.")
                      )
                    )
                    .finally(() => setWorking(""));
                }}
                className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2.5 text-left hover:bg-[var(--muted)] disabled:opacity-60"
              >
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-serif text-[13px] font-semibold">
                    {collection.title}
                  </span>
                  <span className="block truncate text-[10.5px] text-[var(--muted-foreground)]">
                    {t("{{count}} materials", {
                      count: collection.tabs.length,
                    })}
                  </span>
                </span>
                {working === collection.workspace_id && (
                  <Loader2 size={13} className="animate-spin" />
                )}
              </button>
            ))
          ) : (
            <p className="px-3 py-6 text-center text-[11.5px] text-[var(--muted-foreground)]">
              {collections.length
                ? t("It is already in every collection you have.")
                : t("You have no collections yet.")}
            </p>
          )}
          {knowledgeBases.length > 0 && (
            <div className="mt-2 border-t border-border pt-2">
              <h3 className="px-3 py-1 text-xs font-semibold">{t("Knowledge bases")}</h3>
              {knowledgeBases.map(kb => (
                <button key={kb.id ?? kb.name} type="button" disabled={Boolean(working)}
                  className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2.5 text-left text-sm hover:bg-muted disabled:opacity-60"
                  onClick={() => {
                    setWorking("kb:" + kb.name);
                    setError("");
                    void mountReadingMaterialInKnowledgeBase(material.material_id, kb.id ?? kb.name, material.content_workspace_id ?? "")
                      .then(onAssigned)
                      .catch(caught => setError(caught instanceof Error ? caught.message : t("Save failed.")))
                      .finally(() => setWorking(""));
                  }}>
                  <span className="flex-1 truncate">{kb.name}</span>
                  {working === "kb:"+kb.name && <Loader2 size={13} className="animate-spin" />}
                </button>
              ))}
            </div>
          )}
        </div>
        {error && (
          <p className="px-5 pb-1 text-[11px] text-[var(--danger-text)]">
            {error}
          </p>
        )}
        <div className="flex items-center justify-between gap-2 border-t border-[var(--border)] px-5 py-3.5">
          <Button variant="ghost" size="sm" disabled={Boolean(working)} onClick={() => setCreating(true)}>
            {t("New collection…")}
          </Button>
          <Button variant="secondary" size="sm" disabled={Boolean(working)} onClick={onClose}>{t("Cancel")}</Button>
        </div>
    </Dialog>
  );
}
