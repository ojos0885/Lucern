import { ApiError } from "@/shared/api/errors";
import { act, render, renderHook, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { consult, saveNote, type Schema } from "@/features/course-study/api";
import { courseLink, readerUrl, selection } from "@/features/course-study/core";
import { readingContext, useQuestions } from "@/features/course-study/useQuestions";
import { Meter, NoteList } from "@/features/course-study/References";

vi.mock("@/features/course-study/api", () => ({ consult: vi.fn(), saveNote: vi.fn() }));
vi.mock("@/shared/ui/InlineMathText", () => ({ InlineMathText: ({ text }: { text: string }) => <span>{text}</span> }));
vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key, i18n: { language: "en" } }),
}));

const scope = { courseId: "signals", workspaceId: "work" };
const current = { material_id: "slide-A", revision: 2, role: "lecture" as const };
const lecture = selection(current, 33);
const page = readingContext(lecture);
const answer = { lookup_id: "first", matches: [], citations: [], searched: [], status: "excerpt" as const };
const other = readingContext(selection(current, 34));

beforeEach(() => vi.resetAllMocks());

it("limits a passage to one page, removes role/year from the request and omits private text from URLs", () => {
  const linked = { ...current, year: 2024 };
  const marked = selection(linked, 3, "private");
  expect(marked).toEqual({ material_id: "slide-A", revision: 2, locator: 3, quote: "private" });
  expect(courseLink({ ...current, year: 2024 }).year).toBeNull();
  const url = readerUrl(marked, scope.workspaceId);
  expect(url).toContain("unit=3");
  expect(url).toContain("dt_workspace=work");
  expect(url).not.toContain("private");
});

it("keeps responses and unsent drafts on the correct page, material and revision", async () => {
  const { result } = renderHook(() => useQuestions(scope, vi.fn()));
  const at = (context = page) => result.current.forContext(context);
  const pending = Promise.withResolvers<typeof answer>();
  vi.mocked(consult).mockReturnValueOnce(pending.promise);
  act(() => at().patch({ text: "Aliasing", explain: true }));
  let action!: Promise<void>;
  act(() => { action = at().ask("zh"); });
  expect(consult).toHaveBeenCalledWith(scope, expect.objectContaining({ sources: [lecture], explain: true }), expect.any(AbortSignal), false);
  act(() => at(other).patch({ text: "next page" }));
  expect(at(other).entry.pending).toBeUndefined();
  await act(async () => { pending.resolve(answer); await action; });
  expect(at(other).entry.text).toBe("next page");
  expect(at(other).entry.reply).toBeUndefined();
  expect(at().entry.reply?.response.lookup_id).toBe("first");
  expect(at().entry.explain).toBe(false);
  expect(at(readingContext({ ...lecture, revision: 3 })).entry.reply).toBeUndefined();
  expect(at(readingContext({ ...lecture, material_id: "slide-B" })).entry.reply).toBeUndefined();
});

it("rechecks consent when replacing a selection, aborts on exit and controls double submissions", async () => {
  const { result, unmount } = renderHook(() => useQuestions(scope, vi.fn()));
  const ask = () => result.current.forContext(page);
  const pending = Promise.withResolvers<typeof answer>();
  vi.mocked(consult).mockReturnValueOnce(pending.promise);
  act(() => ask().patch({ text: "Explain", explain: true }));
  act(() => ask().select(selection(current, 33, "Only selection")));
  expect(ask().entry.explain).toBe(false);
  act(() => { void ask().ask("zh"); void ask().ask("zh"); });
  expect(consult).toHaveBeenCalledTimes(1);
  const [, body, signal] = vi.mocked(consult).mock.calls[0];
  expect(body.sources[0].quote).toBe("Only selection");
  expect(body.explain).toBe(false);
  unmount();
  expect(signal.aborted).toBe(true);
  pending.resolve(answer);
});

it("recovers a lost response using the same request id and saves from that lookup after a source switch", async () => {
  const add = vi.fn();
  const { result } = renderHook(() => useQuestions(scope, add));
  const at = () => result.current.forContext(page);
  vi.mocked(consult).mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce(answer);
  act(() => at().patch({ text: "Explain" }));
  await act(() => at().ask("en"));
  await act(() => at().ask("en", true));
  expect(vi.mocked(consult).mock.calls[1][1]).toEqual(vi.mocked(consult).mock.calls[0][1]);
  expect(vi.mocked(consult).mock.calls[1][3]).toBe(true);
  act(() => at().patch({ sources: [other.initial], note: "My note" }));
  vi.mocked(saveNote).mockResolvedValue({ citations: [], note_id: "note", saved_at: 0, text: "My note", question: "Explain", explanation: "" });
  await act(() => at().remember());
  expect(saveNote).toHaveBeenCalledWith(scope, expect.objectContaining({ lookup_id: "first", text: "My note" }));
  expect(add).toHaveBeenCalledTimes(1);
});

it("unavailable sources cannot expose cached private excerpts and unknown cost is distinct from zero", () => {
  const notes: Schema["StudyNote"][] = [{
    note_id: "n1", saved_at: 1, text: "private", question: "private", explanation: "private", citations: [], unavailable: true,
  }];
  const { rerender } = render(<NoteList materials={[]} notes={notes} onJump={vi.fn()} />);
  expect(screen.queryByText(/private/)).toBeNull();
  expect(screen.getByText("study.noteHeld")).toBeTruthy();
  rerender(<Meter usage={[{ status: "ok", tokens: 30 }]} complete />);
  expect(screen.getByText(/study.priceUnknown/)).toBeTruthy();
  rerender(<Meter usage={[{ status: "ok", tokens: 30, currency: "USD", cost_low: 0, cost_high: 0 }]} complete />);
  expect(screen.getByText(/USD 0/)).toBeTruthy();
  expect(screen.queryByText(/study.priceUnknown/)).toBeNull();
});

it("keeps the draft, clears consent and only looks up an existing answer after stop", async () => {
  const {result} = renderHook(() => useQuestions(scope, vi.fn()));
  const at = () => result.current.forContext(page);
  const pending = Promise.withResolvers<typeof answer>();
  vi.mocked(consult).mockReturnValueOnce(pending.promise);
  act(() => at().patch({text:"My draft",explain:true}));
  let writing: Promise<void>;
  act(()=>{writing=at().ask("en")});
  act(()=>at().stop());
  await act(async()=>{pending.resolve(answer);await writing});
  expect(at().entry).toMatchObject({text:"My draft",explain:false,error:"study.stopped"});
  vi.mocked(consult).mockRejectedValueOnce(new ApiError({
    code:"missing", message:"lookup_not_started", status:409, retryable:false, scope:"turn"
  }));
  await act(()=>at().ask("en",true));
  expect(vi.mocked(consult).mock.calls.at(-1)?.[3]).toBe(true);
  expect(at().entry).toMatchObject({text:"My draft",explain:false,error:"study.notReceived"});
  expect(at().entry.retry).toBeUndefined();
  await act(()=>at().ask("en",true));
  expect(consult).toHaveBeenCalledTimes(2);
});
