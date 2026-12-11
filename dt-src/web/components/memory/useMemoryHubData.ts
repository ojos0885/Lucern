import { useCallback, useEffect, useRef, useState } from "react";
import { memoryRequest } from "@/lib/memory-hub-api";

export function useMemoryHubData<T>(path: string, epoch: number) {
  const [data, setData] = useState<T>();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const active = useRef<AbortController | null>(null);
  const reload = useCallback(async () => {
    active.current?.abort();
    const request = new AbortController();
    active.current = request;
    setLoading(true);
    setError("");
    try {
      const result = await memoryRequest<T>(path, "GET", undefined, request.signal);
      if (!request.signal.aborted) setData(result);
    } catch (reason) {
      if (!request.signal.aborted) setError(reason instanceof Error ? reason.message : "Action failed");
    } finally {
      if (!request.signal.aborted) setLoading(false);
    }
  }, [path]);
  useEffect(() => {
    void reload();
    return () => active.current?.abort();
  }, [reload, epoch]);
  return { data, loading, error, reload, setData };
}
