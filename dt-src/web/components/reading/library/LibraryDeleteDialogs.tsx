"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Button, Dialog } from "@/shared/ui";
import { deleteReadingMaterial, deleteReadingWorkspace, type ReadingLibraryMaterial, type ReadingWorkspace } from "@/lib/reading-workspace-api";

function LibraryDeleteDialog({ title, description, onClose, onConfirm }: {
  title: string;
  description: string;
  onClose: () => void;
  onConfirm: () => Promise<void>;
}) {
  const { t } = useTranslation();
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");

  async function remove() {
    setWorking(true);
    setError("");
    try {
      await onConfirm();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("Delete failed"));
    } finally {
      setWorking(false);
    }
  }

  return (
    <Dialog open alert size="sm" title={title} description={description} closeLabel={t("Close")} busy={working} onClose={onClose}
      footer={<>
        <Button variant="secondary" disabled={working} onClick={onClose} data-autofocus>{t("Cancel")}</Button>
        <Button variant="danger" loading={working} onClick={() => void remove()}>{t("Delete")}</Button>
      </>}
    >
      {error && <p role="alert" className="text-sm text-[var(--danger-text)]">{error}</p>}
    </Dialog>
  );
}

export function DeleteMaterialDialog({
  material,
  onClose,
  onDeleted,
}: {
  material: ReadingLibraryMaterial;
  onClose: () => void;
  onDeleted: () => Promise<void>;
}) {
  const { t } = useTranslation();
  const collections = material.collections ?? [];
  return (
    <LibraryDeleteDialog
      title={t("Delete material")}
      description={collections.length
            ? t(
                "“{{title}}” is used by {{where}}. Deleting it removes it from those collections, along with its annotations.",
                {
                  title: material.title,
                  where: collections.map(row => row.title).join("、"),
                }
              )
            : t("“{{title}}” and its annotations will be deleted.", {
                title: material.title,
              })}
      onClose={onClose}
      onConfirm={async () => {
        await deleteReadingMaterial(material.material_id, material.content_workspace_id ?? "");
        await onDeleted();
      }}
    />
  );
}

export function DeleteCollectionDialog({
  collection,
  onClose,
  onDeleted,
}: {
  collection: ReadingWorkspace;
  onClose: () => void;
  onDeleted: () => Promise<void>;
}) {
  const { t } = useTranslation();
  return (
    <LibraryDeleteDialog
      title={t("Delete collection")}
      description={t(
            "“{{title}}” and its reading conversations will be deleted. The {{count}} materials in it stay in your library.",
            {
              title: collection.title,
              count: collection.tabs.length,
            }
          )}
      onClose={onClose}
      onConfirm={async () => {
        await deleteReadingWorkspace(collection.workspace_id, collection.content_workspace_id ?? "");
        await onDeleted();
      }}
    />
  );
}
