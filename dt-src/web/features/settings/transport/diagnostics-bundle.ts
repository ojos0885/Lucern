import type { SchemaBundlePreview } from "@/contracts/generated/components";
import { apiFetch } from "@/shared/api/client";
import { apiRequest } from "@/shared/api/typed-client";

export interface DiagnosticsBundleOptions {
  include_beta_telemetry: boolean;
  include_logs: boolean;
}

export function fetchDiagnosticsBundlePreview(
  options: DiagnosticsBundleOptions,
): Promise<SchemaBundlePreview> {
  return apiRequest("get", "/api/settings/diagnostics/bundle/preview", {
    query: options,
    cache: "no-store",
  });
}

export async function exportDiagnosticsBundle(
  options: DiagnosticsBundleOptions,
): Promise<{ blob: Blob; filename: string }> {
  const res = await apiFetch("/api/settings/diagnostics/bundle/export", {
    method: "POST",
    cache: "no-store",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(options),
  });
  if (!res.ok) {
    throw new Error(String(res.status));
  }
  const filename =
    res.headers
      .get("content-disposition")
      ?.match(/lucern-diagnostics-\d{8}\.zip/i)?.[0] ??
    "lucern-diagnostics.zip";
  return {
    blob: await res.blob(),
    filename,
  };
}
