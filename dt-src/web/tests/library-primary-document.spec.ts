import { expect, it } from "vitest";
import { buildMaterialWorkSummary } from "@/lib/materials-library-meta";
import type { ReadingLibraryMaterial } from "@/lib/reading-workspace-api";

it("P1-05 uses one scoped book's material ID, title, pages and state even with identical filenames", () => {
  const book = { knowledge_base: "Analysis", content_workspace_id: "w1", material_id: "real",
    title: "Limits", filename: "notes.pdf", unit_count: 84, render_mode: "pdf",
    status: "ready", last_opened_at: 15 } as ReadingLibraryMaterial;
  const files = [{ name: "notes.pdf", size: 50, type: "file" as const }, { name: "extra.pdf", size: 20, type: "file" as const }];
  const others = [
    { ...book, material_id: "lost", knowledge_base: null },
    { ...book, material_id: "other", content_workspace_id: "w2" },
    { ...book, material_id: "extra", filename: "extra.pdf" },
  ];
  const summary = (rows: ReadingLibraryMaterial[]) => buildMaterialWorkSummary({ name: "Analysis" }, files, rows, "w1");
  expect(summary(others).primaryMaterialId).toBeNull();
  expect(summary([book, ...others])).toMatchObject({ primaryMaterialId: "real", pageCount: 84,
    primary: { title: "Limits", state: "library.readBefore" }, totalBytes: 70 });
  expect(summary([book, { ...book, material_id: "ambiguous" }]).pageCount).toBeNull();
});
