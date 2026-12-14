import type {
  MicroCheckCommitResult,
  ReadingActiveBriefResponse,
  ReadingUnitCheckpointResponse,
} from "@/lib/closed-loop-api";

const initial = {
  note: "",
  savingNote: false,
  noteFailed: false,
  open: false,
  loading: false,
  error: "",
  brief: null as ReadingActiveBriefResponse | null,
  selectedChoice: null as string | null,
  clozeInput: "",
  clozeSubmitted: false,
  gateSubmitting: false,
  gateCommitResult: null as MicroCheckCommitResult | null,
  syncFailed: false,
  capturing: false,
  captured: false,
  captureFailed: false,
  unitSync: null as ReadingUnitCheckpointResponse | null,
};

type State = typeof initial;

/** The mounted reader owns these snapshots. No user data in a module cache
 * or browser storage. Late results update only the page that requested them. */
export function createBriefSession(workspace = "") {
  const pages = new Map<string, State>();
  const listeners = new Set<() => void>();
  function subscribe(callback: () => void) {
    listeners.add(callback);
    return () => { listeners.delete(callback); };
  }
  return (identity: string) => {
    const key = JSON.stringify([workspace, identity]);
    const read = () => pages.get(key) ?? initial;
    const update = (change: Partial<State>) => {
      const next = { ...read(), ...change };
      pages.delete(key);
      pages.set(key, next);
      if (pages.size > 16) {
        for (const [id, page] of pages) {
          if (pages.size <= 16) break;
          if (key !== id && !page.note && !page.savingNote && !page.loading && !page.gateSubmitting && !page.capturing) pages.delete(id);
        }
      }
      listeners.forEach(notify => notify());
    };
    return { subscribe, read, update, start: () => {
      const { note, savingNote, noteFailed } = read();
      update({ ...initial, open: true, loading: true, note, savingNote, noteFailed });
    } };
  };
}

export type BriefSession = ReturnType<typeof createBriefSession>;
