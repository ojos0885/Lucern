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
  });
}

export function saveLearningProfile(
  payload: LearningProfileUpdate,
  workspaceId?: string,
): Promise<LearningProfileResponse> {
  return apiRequest("put", "/api/settings/learning-profile", {
    body: payload,
    ...(workspaceId !== undefined ? { workspaceId } : {}),
  });
}
