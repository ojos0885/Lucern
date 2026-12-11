export const SAMPLE_ENABLE_SNIP_EVENT = "lucern:enable-reader-snip";
export const SAMPLE_FORMULA_SNIP_EVENT = "lucern:sample-formula-snip";

export type SampleKind = "stem" | "humanities" | "business";

export interface SampleSnipDemoPayload {
  locator: number;
  imageDataUrl?: string;
  ts: number;
}

let lastSampleSnipPayload: SampleSnipDemoPayload | null = null;

export function publishSampleFormulaSnip(payload: SampleSnipDemoPayload): void {
  lastSampleSnipPayload = payload;
  if (typeof window !== "undefined") {
    window.dispatchEvent(
      new CustomEvent<SampleSnipDemoPayload>(SAMPLE_FORMULA_SNIP_EVENT, {
        detail: payload,
      }),
    );
  }
}

export function getRecentSampleFormulaSnip(maxAgeMs = 15000): SampleSnipDemoPayload | null {
  if (!lastSampleSnipPayload) return null;
  if (Date.now() - lastSampleSnipPayload.ts > maxAgeMs) return null;
  return lastSampleSnipPayload;
}

export function detectSampleMaterialKind(
  filename?: string | null,
  title?: string | null,
): SampleKind | null {
  const fn = filename || "";
  const ti = title || "";
  const isSample =
    fn.startsWith("Lucern_Sample_") ||
    ti.startsWith("【体验包】") ||
    ti.startsWith("[Sample]");
  if (!isSample) return null;
  if (
    fn.includes("Causal") ||
    fn.includes("Humanities") ||
    ti.includes("因果") ||
    ti.includes("Causal") ||
    ti.includes("历史") ||
    ti.includes("History")
  ) {
    return "humanities";
  }
  if (
    fn.includes("Marginal") ||
    fn.includes("Business") ||
    fn.includes("ExamCert") ||
    ti.includes("边际") ||
    ti.includes("Marginal") ||
    ti.includes("商业") ||
    ti.includes("Business")
  ) {
    return "business";
  }
  return "stem";
}
