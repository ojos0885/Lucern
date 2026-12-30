/** Keep delayed work within the lifetime of its owning chat or session. */
export function createChatTimers() {
  const pending = new Map<number, (() => void) | undefined>();
  return {
    schedule(run: () => void, delay: number, onCancel?: () => void) {
      const id = window.setTimeout(() => {
        pending.delete(id);
        run();
      }, delay);
      pending.set(id, onCancel);
    },
    clear() {
      for (const [id, cancel] of pending) {
        window.clearTimeout(id);
        cancel?.();
      }
      pending.clear();
    },
  };
}
