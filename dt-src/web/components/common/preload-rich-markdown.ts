let pending: Promise<typeof import("./RichMarkdownRenderer")> | undefined;

export function preloadRichMarkdownRenderer() {
  pending ??= import("./RichMarkdownRenderer").catch(error => {
    pending = undefined;
    throw error;
  });
  return pending;
}
