import { apiRequest } from "@/shared/api/typed-client";
import type {
  StructureQuestionRequest,
  StructureQuestionResponse,
  VoiceCapabilitiesResponse,
} from "../model/types";

export function fetchVoiceCapabilities(): Promise<VoiceCapabilitiesResponse> {
  return apiRequest("get", "/api/voice/capabilities", {
    skipAuthRedirect: true,
    timeoutMs: 3000,
  });
}

export function structureVoiceQuestion(
  payload: StructureQuestionRequest,
): Promise<StructureQuestionResponse> {
  return apiRequest("post", "/api/voice/structure-question", {
    body: payload,
    timeoutMs: 6500,
  });
}
