/** The stored turn snapshot is available even after its responder is retired. */
export function useConsultationReference(config?: Record<string, unknown>) {
  const group = config?.partner_discussion_group_id;
  const kind = typeof group === "string" && group ? "partner_group" : "partner";
  const id = kind === "partner_group" ? group : config?.consult_partner_id;
  if (typeof id !== "string" || !id) return null;
  return { id, kind, name: id };
}
