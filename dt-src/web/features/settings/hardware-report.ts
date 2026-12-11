export type HardwareProfile = {
  profile_id: string;
  tier: string;
  backend: string;
  dtype: string;
  readiness: "insufficient_resources" | "resources_unknown" | "needs_validation";
  embedding: { model: string; dimensions: number; max_input_tokens: number; source: string };
  reranker: { model: string; pair_max_input_tokens: number } | null;
  reasons: string[];
  verified: boolean;
};

export type HardwareReport = {
  schema_version: number;
  observed_at: string;
  status: string;
  warnings: { code: string }[];
  hardware: {
    cpu: { name: string | null; physical_cores: number | null; logical_cores: number | null };
    memory: { installed_bytes: number | null; total_bytes: number | null; available_bytes: number | null };
    gpus: { name: string | null; memory_kind: string; total_bytes: number | null; available_bytes: number | null }[];
    disk: { available_bytes: number | null };
  };
  capacity: { highest_tier: string | null; unit: string };
  recommended: HardwareProfile | null;
  alternatives: HardwareProfile[];
  current_configuration?: {
    status: string;
    embedding?: {
      model: string | null;
      dimensions: number | null;
      batch_size: number | null;
    } | null;
  };
};

export function validateHardwareReport(value: unknown): HardwareReport {
  const report = value as HardwareReport | null;
  if (!report || report.schema_version !== 1 || !report.hardware?.memory ||
      !report.hardware?.cpu || !report.hardware?.disk ||
      !Array.isArray(report.hardware.gpus) || !Array.isArray(report.warnings) ||
      !Array.isArray(report.alternatives) || !report.capacity ||
      !Object.hasOwn(report, "recommended")) {
    throw new Error("Invalid hardware report");
  }
  return report;
}

export function officialModelUrl(url: string): string | undefined {
  try {
    const parsed = new URL(url);
    if (parsed.protocol === "https:" && parsed.hostname === "huggingface.co" &&
        !parsed.username && !parsed.password) return parsed.href;
  } catch { /* A missing source does not prevent reading the recommendation. */ }
  return undefined;
}
