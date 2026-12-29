import { useCallback, useRef, useState } from "react";

/** An independently cancellable read may overlap another page tool. */
export function useReadAloudRequest() {
  const current = useRef<AbortController | null>(null);
  const [waiting, setWaiting] = useState(false);

  const begin = useCallback(() => {
    current.current?.abort();
    current.current = new AbortController();
    setWaiting(true);
    return current.current.signal;
  }, []);
  const complete = useCallback((signal: AbortSignal) => {
    if (signal === current.current?.signal) setWaiting(false);
  }, []);
  const cancel = useCallback(() => {
    current.current?.abort();
    current.current = null;
    setWaiting(false);
  }, []);

  return { begin, complete, cancel, waiting };
}
