import { apiFetch, apiUrl } from "@/lib/api";

export async function loadDefaultTextbook(): Promise<string> {
  const response = await apiFetch(apiUrl("/api/settings"));
  if (!response.ok) throw new Error("Could not load textbook settings");
  const payload = await response.json() as { ui?: { default_knowledge_base?: string } };
  return String(payload.ui?.default_knowledge_base ?? "").trim();
}

export async function saveDefaultTextbook(name: string): Promise<void> {
  const response = await apiFetch(apiUrl("/api/settings/default-knowledge-base"), {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
  if (!response.ok) throw new Error("Default textbook was not saved");
}
