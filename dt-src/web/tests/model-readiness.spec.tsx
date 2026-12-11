import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { invalidateLLMOptionsCache } from "@/lib/llm-options";
import { useHasConfiguredModel } from "@/components/reading/workspace/sample-demo-engine";
import { useLLMOptions } from "@/hooks/useLLMOptions";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("@/lib/api", () => ({ apiUrl: (path: string) => path, apiFetch: request }));
afterEach(() => { cleanup(); invalidateLLMOptionsCache(); request.mockReset(); });

it("chat and reading share catalog changes even if the previous account's response arrives late", async () => {
  let release!: (value: Response) => void;
  request.mockImplementationOnce(() => new Promise<Response>(resolve => { release = resolve; }));
  const { result } = renderHook(() => ({ ready: useHasConfiguredModel(), chat: useLLMOptions() }));
  expect(result.current.ready).toBeNull();
  expect(request).toHaveBeenCalledTimes(1);

  request.mockResolvedValueOnce(Response.json({ active: null, options: [] }));
  act(() => invalidateLLMOptionsCache());
  await waitFor(() => expect(result.current.ready).toBe(false));
  await act(async () => release(Response.json({ active: null, options: [{ model_id: "previous" }] })));
  expect(result.current.ready).toBe(false);
  expect(result.current.chat.options).toEqual([]);

  request.mockResolvedValueOnce(Response.json({ active: null, options: [{ model_id: "current" }] }));
  act(() => invalidateLLMOptionsCache());
  await waitFor(() => expect(result.current.ready).toBe(true));
  expect(result.current.chat.options[0].model_id).toBe("current");
  expect(request.mock.calls.map(([url]) => url)).toEqual(Array(3).fill("/api/settings/llm-options"));
});
