import { apiRequest } from "@/shared/api/typed-client";

export interface PageOcrBlock {
  text: string;
  bbox: [number, number, number, number];
}

export interface PageOcrBlocksResponse {
  material_id: string;
  locator: number;
  blocks: PageOcrBlock[];
}

type UntypedOcrRequest = (
  method: "get",
  route: string,
  options?: {
    path?: Record<string, string | number>;
    signal?: AbortSignal;
    workspaceId?: string;
    skipAuthRedirect?: boolean;
    timeoutMs?: number;
  },
) => Promise<unknown>;

const requestOcrBlocksApi = apiRequest as unknown as UntypedOcrRequest;

function normalizeBbox(raw: unknown): [number, number, number, number] | null {
  if (!Array.isArray(raw) || raw.length !== 4) return null;
  const nums = raw.map((v) => Number(v));
  if (nums.some((n) => !Number.isFinite(n))) return null;
  const x0 = Math.max(0, Math.min(1000, nums[0]));
  const y0 = Math.max(0, Math.min(1000, nums[1]));
  const x1 = Math.max(0, Math.min(1000, nums[2]));
  const y1 = Math.max(0, Math.min(1000, nums[3]));
  if (x1 <= x0 || y1 <= y0) return null;
  return [x0, y0, x1, y1];
}

export async function fetchPageOcrBlocks(
  materialId: string,
  locator: number,
  options?: { signal?: AbortSignal; workspaceId?: string },
): Promise<PageOcrBlocksResponse> {
  const cleanId = (materialId || "").trim();
  if (!cleanId || !Number.isFinite(locator) || locator < 1) {
    return { material_id: cleanId, locator, blocks: [] };
  }
  try {
    const raw = (await requestOcrBlocksApi(
      "get",
      "/api/reading/materials/{material_id}/pages/{locator}/ocr-blocks",
      {
        path: { material_id: cleanId, locator: Math.floor(locator) },
        signal: options?.signal,
        workspaceId: options?.workspaceId,
        skipAuthRedirect: true,
        timeoutMs: 4000,
      },
    )) as { material_id?: string; locator?: number; blocks?: Array<{ text?: unknown; bbox?: unknown }> } | null;
    if (!raw || !Array.isArray(raw.blocks)) {
      return { material_id: cleanId, locator, blocks: [] };
    }
    const blocks: PageOcrBlock[] = [];
    for (const item of raw.blocks) {
      const text = typeof item?.text === "string" ? item.text.trim() : "";
      const bbox = normalizeBbox(item?.bbox);
      if (text && bbox) {
        blocks.push({ text, bbox });
      }
    }
    return {
      material_id: typeof raw.material_id === "string" ? raw.material_id : cleanId,
      locator: typeof raw.locator === "number" ? raw.locator : Math.floor(locator),
      blocks,
    };
  } catch {
    return { material_id: cleanId, locator, blocks: [] };
  }
}
