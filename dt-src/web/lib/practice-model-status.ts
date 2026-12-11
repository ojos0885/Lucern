export type PracticeModelFailure = "model_required" | "model_timeout" | "provider_error" | "invalid_model_output" | "verification_failed";

// Two 45s drafts may each require a 30s independent solve. Include response overhead.
export const VARIANT_TIMEOUT_MS = 160_000;
export const SPLIT_PREVIEW_TIMEOUT_MS = 100_000;

export function practiceModelErrorMessage(status: string | undefined) {
  switch (status) {
    case "model_required": return "A model is required";
    case "model_timeout": return "Agent response timed out. Please try again.";
    case "provider_error": return "The provider returned an error. Check the address or try again later.";
    default: return "Could not verify this exercise";
  }
}
