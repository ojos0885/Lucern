/**
 * CJK IME composition guard (Anti-Loop P0 UX-IME Invariant).
 *
 * Returns true while an Input Method Editor (Chinese, Japanese, Korean) is
 * composing candidate text so pressing Enter selects the candidate instead of
 * prematurely submitting raw pinyin/romaji.
 */
export function isImeComposing(
  event: {
    key?: string;
    keyCode?: number;
    isComposing?: boolean;
    nativeEvent?: { isComposing?: boolean; keyCode?: number } | null;
  },
): boolean {
  if (event.isComposing) return true;
  if (event.nativeEvent?.isComposing) return true;
  if (event.key === "Process") return true;
  if (event.keyCode === 229 || event.nativeEvent?.keyCode === 229) return true;
  return false;
}
