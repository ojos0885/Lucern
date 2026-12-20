import type {
  SchemaRevealFeedbackFolderReceipt,
  SchemaRevealFeedbackFolderRequest,
  SchemaSubmitFeedbackReceipt,
  SchemaSubmitFeedbackRequest,
} from "@/contracts/generated/api";
import { requestJson } from "@/shared/api/client";

// Internal host actions have generated payload types but are not public JSON routes.
export type FeedbackSubmitResult = SchemaSubmitFeedbackReceipt;

export function submitSystemFeedback(body: SchemaSubmitFeedbackRequest) {
  return requestJson<FeedbackSubmitResult>("/api/system/feedback", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function revealFeedbackFolder(body: SchemaRevealFeedbackFolderRequest) {
  return requestJson<SchemaRevealFeedbackFolderReceipt>("/api/system/feedback/reveal", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}
