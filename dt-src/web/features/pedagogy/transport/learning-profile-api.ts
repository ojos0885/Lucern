import type { SchemaLearningProfileUpdate } from "@/contracts/generated/components";
import { apiRequest } from "@/shared/api/typed-client";
import type {
  LearningProfileResponse,
  LearningProfileUpdate,
} from "../model/types";

export function fetchLearningProfile(
  scope: "account" | "workspace" | "effective" = "effective",
  workspaceId?: string,
): Promise<LearningProfileResponse> {
  return apiRequest("get", "/api/settings/learning-profile", {
    query: { scope },
    skipAuthRedirect: true,
    ...(workspaceId !== undefined ? { workspaceId } : {}),
  }) as Promise<LearningProfileResponse>;
}

export function saveLearningProfile(
  payload: LearningProfileUpdate,
  workspaceId?: string,
): Promise<LearningProfileResponse> {
  return apiRequest("put", "/api/settings/learning-profile", {
    body: payload as unknown as SchemaLearningProfileUpdate,
    ...(workspaceId !== undefined ? { workspaceId } : {}),
  }) as Promise<LearningProfileResponse>;
}
