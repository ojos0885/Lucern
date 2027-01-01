/** Speech users can invoke a control by its visible text, even when its action is more specific. */
export function controlName(visible: string, action: string) {
  if (!visible || action.toLowerCase().includes(visible.toLowerCase())) return action;
  return action ? `${visible} · ${action}` : visible;
}
