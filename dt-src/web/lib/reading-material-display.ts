import type { ReadingLibraryMaterial } from "./reading-workspace-api";

export const UNIFIED_BOOK_DOC_EXT_RE =
  /\.(pdf|epub|ppt|pptx|doc|docx|txt|md|markdown|html|htm)$/i;

/** Reading units belong to one document. Index status belongs to its pack. */
export function readingMaterialDisplay(material: ReadingLibraryMaterial) {
  const pages = material.render_mode === "pdf" || (!material.render_mode && /\.pdf$/i.test(material.filename));
  const count = Number.isSafeInteger(material.unit_count) && Number(material.unit_count) > 0
    ? material.unit_count! : null;
  const state = material.status === "ready"
    ? (material.last_opened_at > 0 ? "library.readBefore" : "library.readyToRead")
    : material.status === "failed" ? "Failed"
    : material.status === "processing" || material.status === "queued" ? "library.preparing" : null;
  return {
    title: material.title?.trim() || material.filename,
    count, pages, state,
  };
}
