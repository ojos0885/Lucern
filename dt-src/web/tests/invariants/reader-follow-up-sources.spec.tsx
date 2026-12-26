import { act, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useReadingFastAsk } from "@/components/reading/workspace/useReadingFastAsk";
import * as streamApi from "@/lib/reading-fast-ask";

afterEach(() => vi.restoreAllMocks());

it("retains only cited, retrieved pages for a same-material follow-up", async () => {
  const submit = vi.spyOn(streamApi, "streamFastAsk").mockImplementation(async (_, cb) => {
    cb.onMeta?.({ locator: 2, reference_locators: [2, 3, 4], jump_anchor_id: null,
      mode: "fast_intuition", analogy_applied: false });
    cb.onDone?.({ answer: "The first [p.2] and second [p.3]. Unverified [p.9].",
      prereq_concepts: [], source: "llm", status: "ok",
      spoiler_guarded: false, spoiler_notice: "", copyable_prompt: "",
      latency_ms: 12, jump_anchor_id: null, core_memory_card_text: "",
    });
  });
  const api = renderHook(({ mid }) => useReadingFastAsk({
    materialId: mid, parentSessionId: null, language: "zh",
    sampleKind: null, fallbackErrorText: "Unavailable",
  }), { initialProps: { mid: "source-a" } });
  async function ask(question: string, includeBook = true) {
    await act(async () => { await api.result.current.submitFastAsk({ question, locator: 2, includeBook }); });
    return submit.mock.calls.at(-1)?.[0];
  }
  expect((await ask("比较两地的气温。"))?.search_scope).toEqual({ scope: "book" });
  const followup = await ask("能从这两组观测看出什么？");
  expect(followup?.search_scope).toEqual({ scope: "book", recent_pages: [2, 3] });
  expect(followup?.context_excerpt).toBeNull();
  expect((await ask("What about these two groups?"))?.search_scope?.recent_pages).toEqual([2, 3]);
  expect((await ask("换个问题，解释大气环流。"))?.search_scope).toEqual({ scope: "book" });
  expect((await ask("这两组记录呢？", false))?.search_scope).toBeUndefined();
  expect((await ask("那这两组呢？"))?.search_scope).toEqual({ scope: "book" });
  api.rerender({ mid: "source-b" });
  expect((await ask("那这两组呢？"))?.search_scope).toEqual({ scope: "book" });
});
