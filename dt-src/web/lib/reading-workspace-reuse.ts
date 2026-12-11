import {
  createReadingWorkspace,
  type ReadingWorkspace,
} from "@/lib/reading-workspace-api";
import { activeWorkspaceId } from "@/lib/workspace-scope";
import { apiRequest } from "@/shared/api/typed-client";

export interface OpenReadingWorkspacePayload {
  title: string;
  description?: string;
  color?: string;
  material_ids?: string[];
  request_id?: string;
}

function tabMaterialIds(workspace: ReadingWorkspace): Set<string> {
  const ids = new Set<string>();
  for (const tab of workspace.tabs ?? []) {
    const id = String(tab?.material?.material_id ?? "").trim();
    if (id) ids.add(id);
  }
  return ids;
}

export function selectReusableReadingWorkspace(
  workspaces: readonly ReadingWorkspace[],
  materialIds: readonly string[],
): ReadingWorkspace | null {
  const requested = Array.from(
    new Set(materialIds.map((id) => String(id).trim()).filter(Boolean)),
  );
  if (!requested.length) return null;

  const primaryId = requested[0];
  const candidates = workspaces.filter((ws) => {
    if (!ws?.workspace_id) return false;
    const ids = tabMaterialIds(ws);
    return requested.every((id) => ids.has(id));
  });
  if (!candidates.length) return null;

  candidates.sort((a, b) => {
    const aTabs = tabMaterialIds(a);
    const bTabs = tabMaterialIds(b);
    const aExact = aTabs.size === requested.length ? 1 : 0;
    const bExact = bTabs.size === requested.length ? 1 : 0;
    if (aExact !== bExact) return bExact - aExact;

    const aActive = a.active_material_id === primaryId ? 1 : 0;
    const bActive = b.active_material_id === primaryId ? 1 : 0;
    if (aActive !== bActive) return bActive - aActive;

    const studiedDiff =
      Number(b.last_studied_at ?? 0) - Number(a.last_studied_at ?? 0);
    if (studiedDiff !== 0) return studiedDiff;

    const updatedDiff = Number(b.updated_at ?? 0) - Number(a.updated_at ?? 0);
    if (updatedDiff !== 0) return updatedDiff;

    if (aTabs.size !== bTabs.size) return aTabs.size - bTabs.size;
    return String(a.workspace_id).localeCompare(String(b.workspace_id));
  });

  return candidates[0] ?? null;
}

export async function openOrReuseReadingWorkspace(
  payload: OpenReadingWorkspacePayload,
  contentWorkspaceId = activeWorkspaceId(),
  signal?: AbortSignal,
): Promise<ReadingWorkspace> {
  const requestedIds = Array.from(
    new Set((payload.material_ids ?? []).map((id) => String(id).trim()).filter(Boolean)),
  );

  if (requestedIds.length > 0) {
    let existing: ReadingWorkspace[] = [];
    try {
      const result = await apiRequest("get", "/api/reading/workspaces", {
        query: { navigation: true },
        workspaceId: contentWorkspaceId,
        cache: "no-store",
        signal,
      });
      existing = Array.isArray(result?.workspaces)
        ? (result.workspaces as unknown as ReadingWorkspace[])
        : [];
    } catch (error) {
      if (signal?.aborted) throw error;
      existing = [];
    }

    const match = selectReusableReadingWorkspace(existing, requestedIds);
    if (match) {
      const targetMaterialId = requestedIds[0];
      if (targetMaterialId && match.active_material_id !== targetMaterialId) {
        try {
          const activated = await apiRequest(
            "put",
            "/api/reading/workspaces/{workspace_id}/materials/{material_id}/active",
            {
              path: {
                workspace_id: match.workspace_id,
                material_id: targetMaterialId,
              },
              workspaceId: contentWorkspaceId,
              cache: "no-store",
              signal,
            },
          );
          if (activated?.workspace) {
            return activated.workspace as unknown as ReadingWorkspace;
          }
        } catch (error) {
          if (signal?.aborted) throw error;
        }
      }
      return match;
    }
  }

  return createReadingWorkspace(payload, contentWorkspaceId, signal);
}
