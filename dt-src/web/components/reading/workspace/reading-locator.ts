import { getReadingTurnState, setReadingViewport, subscribeReadingViewport } from "@/lib/reading-turn-state";

/** Bind viewport access to the active document so a stale pane cannot move a new book. */
export function createReadingLocator(workspaceId: string, materialId: string | null) {
  function ownsViewport(state: ReturnType<typeof getReadingTurnState>) {
    return state.workspaceId === workspaceId && state.materialId === materialId;
  }
  return {
    get() {
      const state = getReadingTurnState();
      return ownsViewport(state) ? Math.max(1, state.locator) : 1;
    },
    set(locator: number) {
      if (Number.isSafeInteger(locator) && locator > 0 && ownsViewport(getReadingTurnState())) {
        setReadingViewport({ locator });
      }
    },
    subscribe: subscribeReadingViewport,
  };
}

export type ReadingLocatorStore = ReturnType<typeof createReadingLocator>;
