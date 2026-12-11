import { requestJson } from "@/shared/api/client";
import { scopedUrl } from "@/lib/workspace-scope";
import type {
  DrillAnswerRequest,
  DrillAnswerResponse,
  DrillOptInMemoryRequest,
  DrillOptInMemoryResponse,
  SocraticDrillPublicView,
  StartDrillRequest,
} from "../model/socratic-drill";

export function startSocraticDrill(
  materialId: string,
  payload: StartDrillRequest,
  workspaceId?: string,
): Promise<SocraticDrillPublicView> {
  const path = `/api/reading/materials/${encodeURIComponent(materialId)}/socratic-drills`;
  return requestJson<SocraticDrillPublicView>(
    workspaceId === undefined ? path : scopedUrl(path, workspaceId),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
}

export function getSocraticDrill(
  drillId: string,
  workspaceId?: string,
): Promise<SocraticDrillPublicView> {
  const path = `/api/reading/socratic-drills/${encodeURIComponent(drillId)}`;
  return requestJson<SocraticDrillPublicView>(
    workspaceId === undefined ? path : scopedUrl(path, workspaceId),
    { cache: "no-store" },
  );
}

export function submitDrillAnswer(
  drillId: string,
  payload: DrillAnswerRequest,
  workspaceId?: string,
): Promise<DrillAnswerResponse> {
  const path = `/api/reading/socratic-drills/${encodeURIComponent(drillId)}/answer`;
  return requestJson<DrillAnswerResponse>(
    workspaceId === undefined ? path : scopedUrl(path, workspaceId),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
}

export function optInDrillMemory(
  drillId: string,
  payload: DrillOptInMemoryRequest,
  workspaceId?: string,
): Promise<DrillOptInMemoryResponse> {
  const path = `/api/reading/socratic-drills/${encodeURIComponent(drillId)}/opt-in-memory`;
  return requestJson<DrillOptInMemoryResponse>(
    workspaceId === undefined ? path : scopedUrl(path, workspaceId),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
}
