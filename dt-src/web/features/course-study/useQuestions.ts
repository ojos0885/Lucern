import { useCallback, useEffect, useRef, useState } from "react";
import type { QuestionLocation } from "./attempts";
import { randomUuid } from "@/lib/random-uuid";
import { consult, saveNote, type Note, type Schema, type Scope, type Selection } from "./api";
import { sourceKey, studyError } from "./core";

export type PlaybookQuote = {
  text: string;
  knowledgePoint: string;
  anchorLabel?: string;
};

type Request = Schema["StudyConsultation"];
type Reply = { request: Request; response: Schema["StudyLookup"]; saved?: boolean; savedText?: string };
type Entry = {
  anchor?: Selection;
  location?: QuestionLocation;
  text?: string;
  sources?: readonly Selection[];
  explain?: boolean;
  responseStyle?: "default" | "four_step";
  playbookQuote?: PlaybookQuote | null;
  reply?: Reply;
  note?: string;
  error?: string;
  saving?: boolean;
  pending?: Request;
  retry?: Request;
};

export type QuestionContext = {
  key: string;
  initial: Selection;
  location?: QuestionLocation;
  questionId?: string;
  step?: string;
  responseStyle?: "default" | "four_step";
  knowledgePoint?: string;
};

export function useQuestions(scope: Scope, onNote: (note: Note) => void) {
  const [pages, setPages] = useState<Record<string, Entry>>({});
  const active = useRef(new Map<string, AbortController>());
  const saving = useRef(new Set<string>());
  const patch = useCallback((key: string, next: Partial<Entry>) => {
    setPages(prev => ({ ...prev, [key]: { ...prev[key], ...next } }));
  }, []);

  useEffect(() => {
    const requests = active.current;
    return () => {
      requests.forEach(controller => controller.abort());
      requests.clear();
    };
  }, []);

  function selectPassage(context: QuestionContext, selected: Selection) {
    const { key } = context;
    if (active.current.has(key)) return;
    setPages(prev => {
      const existing = prev[key];
      const old = existing?.sources ?? [];
      const activeStyle = existing?.responseStyle ?? context.responseStyle;
      return {
        ...prev,
        [key]: {
          ...existing,
          anchor: context.initial,
          location: context.location,
          sources: [selected, ...old.filter(item => item.material_id !== selected.material_id)].slice(0, 8),
          error: "",
          explain: activeStyle === "four_step",
          retry: undefined,
        },
      };
    });
  }

  function quotePlaybook(context: QuestionContext, quote: PlaybookQuote | null, sourceOverride?: Selection) {
    const { key, responseStyle } = context;
    if (active.current.has(key)) return;
    setPages(prev => {
      const existing = prev[key];
      const currentStyle = existing?.responseStyle ?? responseStyle;
      const isFourStep = currentStyle === "four_step";
      return {
        ...prev,
        [key]: {
          ...existing,
          anchor: sourceOverride ?? context.initial,
          location: context.location,
          playbookQuote: quote,
          ...(sourceOverride ? { sources: [sourceOverride] } : {}),
          ...(quote && isFourStep
            ? { explain: true, responseStyle: "four_step" }
            : !isFourStep && sourceOverride
              ? { explain: false }
              : {}),
          error: "",
          retry: undefined,
        },
      };
    });
  }

  async function ask(context: QuestionContext, language: "zh" | "en", retry = false) {
    const { key, initial, questionId, step, responseStyle, knowledgePoint } = context;
    const entry = pages[key];
    const question = entry?.text?.trim();
    if (!question || active.current.has(key) || (retry && !entry.retry)) return;
    const sources = entry.sources ?? [initial];
    const includeStep = sources.some(s => s.material_id === initial.material_id &&
      s.revision === initial.revision && (!s.locator || s.locator === initial.locator) && !s.quote);
    const activeStyle = entry.responseStyle ?? responseStyle;
    const explainRequested = entry.explain ?? (activeStyle === "four_step");
    const activeExcerpt = entry.playbookQuote?.text?.trim();
    const activeKp = (entry.playbookQuote?.knowledgePoint ?? knowledgePoint)?.trim();
    const request: Request = (retry && entry.retry) || {
      request_id: randomUuid(), question,
      sources, explain: explainRequested, language,
      ...(questionId && includeStep ? { question_id: questionId } : {}),
      ...(step && includeStep ? { step } : {}),
      ...(activeStyle === "four_step" ? { response_style: "four_step" } : {}),
      ...(activeExcerpt ? { playbook_excerpt: activeExcerpt.slice(0, 2000) } : {}),
      ...(activeKp ? { knowledge_point: activeKp.slice(0, 160) } : {}),
    };
    if (!request.sources.length) return;
    const controller = new AbortController();
    active.current.set(key, controller);
    patch(key, { pending: request, error: "", retry: undefined });
    try {
      const response = await consult(scope, request, controller.signal, retry);
      controller.signal.throwIfAborted();
      patch(key, {
        reply: { request, response }, text: "", note: "",
        explain: activeStyle === "four_step" ? true : false,
        error: "", retry: undefined,
      });
    } catch (error) {
      const reason = controller.signal.aborted ? "study.stopped" : studyError(error);
      const finished = reason === "study.interrupted" || reason === "study.notReceived";
      patch(key, { error: reason, explain: activeStyle === "four_step" ? explainRequested : false, retry: finished ? undefined : request });
    } finally {
      active.current.delete(key);
      patch(key, { pending: undefined });
    }
  }

  async function remember(key: string) {
    const entry = pages[key];
    const reply = entry?.reply;
    if (!reply || saving.current.has(key) || reply.saved) return;
    const { response } = reply;
    saving.current.add(key);
    patch(key, { saving: true, error: "" });
    try {
      const note = await saveNote(scope, {
        lookup_id: response.lookup_id, request_id: randomUuid(), text: entry.note ?? "",
        include_explanation: response.status === "explained",
      });
      onNote(note);
      patch(key, { reply: { ...reply, saved: true, savedText: note.text }, note: "" });
    } catch (error) {
      patch(key, { error: studyError(error) });
    } finally {
      saving.current.delete(key);
      patch(key, { saving: false });
    }
  }

  function forContext(context: QuestionContext) {
    const { key, initial } = context;
    const entry = pages[key] ?? {};
    const drafts = Object.entries(pages).filter(([k, item]) =>
      k !== key && (item.text?.trim() || item.pending || item.note?.trim()));
    const elsewhere = drafts.flatMap(([, item]) => item.anchor && !item.location ? [item.anchor] : []);
    const practiceDrafts = drafts.flatMap(([k, { anchor, location }]) =>
      anchor && location ? [{ key: k, location, anchor }] : []);
    return {
      entry, elsewhere, practiceDrafts, sources: entry.sources ?? [initial],
      patch: (next: Partial<Entry>) => patch(key, { anchor: initial, location: context.location, ...next }),
      select: (selected: Selection) => selectPassage(context, selected),
      quotePlaybook: (quote: PlaybookQuote | null, sourceOverride?: Selection) => quotePlaybook(context, quote, sourceOverride),
      ask: (language: "zh" | "en", retry?: boolean) => ask(context, language, retry),
      stop: () => active.current.get(key)?.abort(),
      remember: () => remember(key),
    };
  }

  const stopAll = useCallback(() => {
    active.current.forEach(controller => controller.abort());
  }, []);
  return { forContext, selectPassage, quotePlaybook, stopAll, hasPending: Object.values(pages).some(item => item.pending || item.saving) };
}

export type Questions = ReturnType<ReturnType<typeof useQuestions>["forContext"]>;
export const readingContext = (target: Selection): QuestionContext => ({
  key: sourceKey(target), initial: target,
});
