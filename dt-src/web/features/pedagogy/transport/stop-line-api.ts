import { requestJson } from "@/shared/api/client";
import type {
  StopLineSpec,
  ToggleStopLineCriterionRequest,
  VerifyStopLineRequest,
  VerifyStopLineResponse,
} from "../model/stop-line";

export function toggleStopLineCriterion(
  bookId: string,
  moduleId: string,
  payload: ToggleStopLineCriterionRequest,
): Promise<StopLineSpec> {
  return requestJson<StopLineSpec>(
    `/api/mastery-paths/${encodeURIComponent(bookId)}/modules/${encodeURIComponent(moduleId)}/stop-line`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
}

export function verifyModuleStopLine(
  bookId: string,
  moduleId: string,
  payload: VerifyStopLineRequest,
): Promise<VerifyStopLineResponse> {
  return requestJson<VerifyStopLineResponse>(
    `/api/mastery-paths/${encodeURIComponent(bookId)}/modules/${encodeURIComponent(moduleId)}/stop-line/verify`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
}
