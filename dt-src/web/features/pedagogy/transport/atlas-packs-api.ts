import { apiRequest, type ResponseData } from "@/shared/api/typed-client";

export type AtlasPackCatalogResponse = ResponseData<
  "get",
  "/api/mastery-paths/atlas-packs/catalog"
>;
export type AtlasPackCatalogItem = NonNullable<
  AtlasPackCatalogResponse["packs"]
>[number];
export type AtlasPackTask = ResponseData<
  "post",
  "/api/mastery-paths/atlas-packs/{subject_id}/install"
>;
export type AtlasPackUninstallResponse = ResponseData<
  "delete",
  "/api/mastery-paths/atlas-packs/{subject_id}"
>;

export type AtlasPackTaskStatus = AtlasPackTask["status"];

export function isAtlasPackTaskTerminal(status: AtlasPackTaskStatus): boolean {
  return (
    status === "completed" || status === "failed" || status === "cancelled"
  );
}

export function formatPackSizeMb(bytes: number | null | undefined): string {
  const value = bytes ?? 0;
  if (!Number.isFinite(value) || value <= 0) return "0.0 MB";
  const mb = value / (1024 * 1024);
  return `${mb < 0.1 ? mb.toFixed(2) : mb.toFixed(1)} MB`;
}

/**
 * Recommended 1-3 subjects pre-fetched in background when selecting a learning stage
 * during Step 1 onboarding.
 */
export const GRADE_BAND_RECOMMENDED_PACKS: Record<string, readonly string[]> = {
  junior_high: ["j_math", "j_phys", "j_chem"],
  senior_high: ["h_math", "h_phys", "h_chem"],
  undergrad_exam: ["u_calc", "u_linalg", "u_prob"],
  research_pro: ["u_calc", "u_linalg"],
};

export function recommendedPacksForBand(
  band: string,
  subBand?: string | null,
): readonly string[] {
  if (band === "foundational") {
    return subBand === "senior_high"
      ? GRADE_BAND_RECOMMENDED_PACKS.senior_high
      : GRADE_BAND_RECOMMENDED_PACKS.junior_high;
  }
  return GRADE_BAND_RECOMMENDED_PACKS[band] ?? [];
}

export function fetchAtlasPackCatalog(
  refresh = false,
): Promise<AtlasPackCatalogResponse> {
  return apiRequest("get", "/api/mastery-paths/atlas-packs/catalog", {
    query: refresh ? { refresh: true } : undefined,
    fallbackMessage: "Failed to load curriculum pack catalog",
  });
}

export function installAtlasPack(
  subjectId: string,
  refresh = false,
): Promise<AtlasPackTask> {
  return apiRequest(
    "post",
    "/api/mastery-paths/atlas-packs/{subject_id}/install",
    {
      path: { subject_id: subjectId },
      query: refresh ? { refresh: true } : undefined,
      fallbackMessage: "Failed to start curriculum pack download",
    },
  );
}

export function fetchAtlasPackTask(taskId: string): Promise<AtlasPackTask> {
  return apiRequest("get", "/api/mastery-paths/atlas-packs/tasks/{task_id}", {
    path: { task_id: taskId },
    fallbackMessage: "Failed to check curriculum pack task progress",
  });
}

export function cancelAtlasPackTask(taskId: string): Promise<AtlasPackTask> {
  return apiRequest(
    "post",
    "/api/mastery-paths/atlas-packs/tasks/{task_id}/cancel",
    {
      path: { task_id: taskId },
      fallbackMessage: "Failed to cancel curriculum pack download",
    },
  );
}

export function uninstallAtlasPack(
  subjectId: string,
): Promise<AtlasPackUninstallResponse> {
  return apiRequest("delete", "/api/mastery-paths/atlas-packs/{subject_id}", {
    path: { subject_id: subjectId },
    fallbackMessage: "Failed to uninstall curriculum pack",
  });
}
