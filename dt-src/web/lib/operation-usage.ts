/** Server-owned evidence for an HTTP action or an explicit semantic review. */
export interface OperationUsageCall {
  call_id?: string;
  model?: string | null;
  requested_model?: string | null;
  reported_model?: string | null;
  provider?: string | null;
  status?: string;
  estimated?: boolean;
  total_tokens?: number;
  profile_id?: string | null;
  model_id?: string | null;
  selection_origin?: string | null;
  fallback_reason?: string | null;
}

export interface OperationUsageReceipt {
  schema_version: 1;
  operation_id: string;
  task_kind: string;
  status: string;
  session_id?: string | null;
  prompt_version?: string | null;
  source_reference?: { material_id?: string; locator?: number; revision?: number } | null;
  call_details: OperationUsageCall[];
  total_calls?: number;
  pending_calls?: number;
  complete?: boolean;
  requested_model?: string | null;
  reported_model?: string | null;
  usage?: Record<string, unknown> | null;
}

export function readOperationUsageReceipt(value: unknown): OperationUsageReceipt | undefined {
  if (!value || typeof value !== "object") return undefined;
  const receipt = value as Partial<OperationUsageReceipt>;
  if (receipt.schema_version !== 1 || typeof receipt.operation_id !== "string" ||
      typeof receipt.task_kind !== "string" || !Array.isArray(receipt.call_details)) return undefined;
  return { ...receipt, call_details: receipt.call_details.filter(call => call && typeof call === "object") } as OperationUsageReceipt;
}

/** Explicit null means unbound. Only legacy absence may use the captured origin. */
export function receiptSessionId(receipt: OperationUsageReceipt | undefined, captured: string | null | undefined): string {
  return receipt && "session_id" in receipt ? receipt.session_id || "" : captured || "";
}

export function errorUsageReceipt(error: unknown): OperationUsageReceipt | undefined {
  return readOperationUsageReceipt(error && typeof error === "object" && "usageReceipt" in error ? error.usageReceipt : undefined);
}
