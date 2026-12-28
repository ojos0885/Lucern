"use client";

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import {
  getServerReadingAskGear,
  readLocalSelfRatings,
  readReadingAskGear,
  streamFastAsk,
  subscribeReadingAskGear,
  writeLocalSelfRating,
  writeReadingAskGear,
  type FastAskAnchorRef,
  type FastAskSelfRating,
  type FastAskTurn,
  type ReadingAskGear,
} from "@/lib/reading-fast-ask";
import {
  EXPERIENCE_CHAPTER_HOOKS,
  isExperienceChapterKind,
  type SampleKind,
} from "./sample-material-helpers";

// Resolve references, not chat history. Only page numbers confirmed by
// the server and cited in the immediately preceding answer are eligible.
function citedFollowUpPages(question: string, previous: FastAskTurn | undefined) {
  if (!previous?.referenceLocators?.length || previous.status !== "ok" || previous.streaming) return [];
  if (!/(?:[这那][两几]组|[这那]些|两者|二者|它们|上[述面]|刚才|前[者面]|后者|同一(?:时段|组)|\b(?:these|those|the same|the two|both of them|the former|the latter|what if)\b)/i.test(question)) return [];
  const cited = new Set(Array.from(previous.answer.matchAll(/\[p\.\s*(\d+)\]/gi), (m) => Number(m[1])));
  return previous.referenceLocators.filter((page) => cited.has(page)).slice(0, 4);
}

export interface SubmitFastAskOptions {
  question: string;
  includeBook?: boolean;
  contextExcerpt?: string;
  locator: number;
  anchor?: FastAskAnchorRef | null;
  imageBase64?: string;
  imageMimeType?: "image/png" | "image/jpeg" | "image/webp";
  imagePreviewDataUrl?: string;
  analogyDirective?: string;
}

export function useReadingAskGear(): {
  gear: ReadingAskGear;
  setGear: (next: ReadingAskGear) => void;
} {
  const storedGear = useSyncExternalStore(
    subscribeReadingAskGear,
    readReadingAskGear,
    getServerReadingAskGear,
  );
  const [fallbackGear, setFallbackGear] = useState<ReadingAskGear | null>(null);
  const gear = fallbackGear ?? storedGear;

  const setGear = useCallback((next: ReadingAskGear) => {
    writeReadingAskGear(next);
    setFallbackGear(readReadingAskGear() === next ? null : next);
  }, []);

  return { gear, setGear };
}

function matchLocalExperienceFallback(
  sampleKind: SampleKind | null,
  question: string,
  lang: "zh" | "en",
) {
  if (!isExperienceChapterKind(sampleKind)) return null;
  const hooks = EXPERIENCE_CHAPTER_HOOKS[sampleKind];
  const lower = question.toLowerCase();
  const matched =
    hooks.find((h) => {
      const target = `${h.promptZh} ${h.promptEn} ${h.highlightQuoteZh} ${h.highlightQuoteEn}`.toLowerCase();
      return (
        lower.includes(h.id) ||
        (lower.length >= 6 && target.includes(lower.slice(0, 12))) ||
        (h.id === "mvt-auxiliary" && /辅助函数|g\(x\)|auxiliary/.test(lower)) ||
        (h.id === "mvt-counterexample" && /反例|失效|尖点|counterexample/.test(lower)) ||
        (h.id === "eigen-det" && /det|特征方程|行列式|characteristic/.test(lower)) ||
        (h.id === "eigen-defective" && /不能对角化|反例|shear|defective/.test(lower)) ||
        (h.id === "clt-sqrt-n" && /√n|sqrt|分母|denominator/.test(lower)) ||
        (h.id === "clt-failure" && /失效|柯西|cauchy|fail/.test(lower))
      );
    }) ?? hooks[0];
  return {
    answer: lang === "zh" ? matched.fallbackAnswerZh : matched.fallbackAnswerEn,
    prereqConcepts: lang === "zh" ? matched.prereqsZh : matched.prereqsEn,
  };
}

interface ScopedFastAskState {
  materialId: string;
  turns: FastAskTurn[];
  isStreaming: boolean;
}

export function useReadingFastAsk({
  materialId,
  parentSessionId,
  language,
  sampleKind,
  fallbackErrorText,
}: {
  materialId: string | null | undefined;
  parentSessionId: string | null | undefined;
  language: "zh" | "en";
  sampleKind: SampleKind | null;
  fallbackErrorText: string;
}) {
  const { gear, setGear: writeGear } = useReadingAskGear();
  const currentMaterialId = materialId ?? "";
  const [scopedState, setScopedState] = useState<ScopedFastAskState>(() => ({
    materialId: currentMaterialId,
    turns: [],
    isStreaming: false,
  }));

  const turns = useMemo(
    () => (scopedState.materialId === currentMaterialId ? scopedState.turns : []),
    [currentMaterialId, scopedState.materialId, scopedState.turns],
  );
  const isStreaming =
    scopedState.materialId === currentMaterialId ? scopedState.isStreaming : false;

  const abortRef = useRef<AbortController | null>(null);
  const requestSeqRef = useRef(0);
  const activeMaterialRef = useRef<string>(currentMaterialId);
  const turnsRef = useRef<FastAskTurn[]>(turns);
  // Ephemeral only. The page and book scope at submission can differ from
  // both the current reader state and the first page referenced in a reply.
  const requests = useRef(new Map<string, SubmitFastAskOptions>());

  const cancelFastAsk = useCallback(() => {
    requestSeqRef.current += 1;
    if (abortRef.current) {
      abortRef.current.abort();
      abortRef.current = null;
    }
    setScopedState((prev) => ({
      materialId: activeMaterialRef.current,
      isStreaming: false,
      turns:
        prev.materialId === activeMaterialRef.current
          ? prev.turns.map((turn) =>
              turn.streaming
                ? { ...turn, streaming: false, status: turn.answer ? "ok" : "error" }
                : turn,
            )
          : [],
    }));
  }, []);

  const setGear = useCallback(
    (next: ReadingAskGear) => {
      if (next !== gear && abortRef.current) {
        cancelFastAsk();
      }
      writeGear(next);
    },
    [cancelFastAsk, gear, writeGear],
  );

  // Retry and rating are interactive as soon as the new card is painted.
  // Do not let a fast click read the previous (still streaming) turn.
  useLayoutEffect(() => {
    turnsRef.current = turns;
  }, [turns]);

  // Sync external AbortController when materialId changes (zero setState inside effect).
  useEffect(() => {
    const prevMid = activeMaterialRef.current;
    activeMaterialRef.current = currentMaterialId;
    if (prevMid !== currentMaterialId) {
      requests.current.clear();
      requestSeqRef.current += 1;
      if (abortRef.current) {
        abortRef.current.abort();
        abortRef.current = null;
      }
    }
  }, [currentMaterialId]);

  useEffect(() => {
    return () => {
      requestSeqRef.current += 1;
      abortRef.current?.abort();
      abortRef.current = null;
    };
  }, []);

  const submitFastAsk = useCallback(
    async (opts: SubmitFastAskOptions, replaceId?: string) => {
      const cleanQuestion = opts.question.trim();
      if (!cleanQuestion) return;

      if (abortRef.current) {
        abortRef.current.abort();
        abortRef.current = null;
      }
      const seq = ++requestSeqRef.current;
      const targetMaterialId = currentMaterialId;
      const previous = turnsRef.current.at(-1);
      const recent = targetMaterialId && activeMaterialRef.current === targetMaterialId &&
        previous && !replaceId && !opts.anchor && !opts.contextExcerpt && !opts.imageBase64 &&
        opts.includeBook !== false
        ? citedFollowUpPages(cleanQuestion, previous)
        : [];
      activeMaterialRef.current = targetMaterialId;
      const controller = new AbortController();
      abortRef.current = controller;

      const turnId = replaceId ?? `fast-${Date.now().toString(36)}-${seq}`;
      requests.current.set(turnId, opts);
      const persistedRatings = targetMaterialId
        ? readLocalSelfRatings(targetMaterialId)
        : {};
      const initialTurn: FastAskTurn = {
        id: turnId,
        question: cleanQuestion,
        contextExcerpt: opts.contextExcerpt?.trim() || undefined,
        locator: Math.max(1, Math.floor(opts.locator || 1)),
        answer: "",
        streaming: true,
        prereqConcepts: [],
        status: "streaming",
        selfRating: persistedRatings[turnId] ?? null,
        anchor: opts.anchor ?? null,
        imageBase64: opts.imageBase64,
        imageMimeType: opts.imageMimeType,
        imagePreviewDataUrl: opts.imagePreviewDataUrl,
      };

      setScopedState((prev) => {
        const baseTurns =
          prev.materialId === targetMaterialId
            ? prev.turns.map((item) =>
                item.streaming
                  ? {
                      ...item,
                      streaming: false,
                      status: item.answer ? ("ok" as const) : ("error" as const),
                    }
                  : item,
              )
            : [];
        return {
          materialId: targetMaterialId,
          isStreaming: true,
          turns: replaceId
            ? baseTurns.map((item) => (item.id === replaceId ? initialTurn : item))
            : [...baseTurns, initialTurn],
        };
      });

      const isStale = () =>
        seq !== requestSeqRef.current ||
        activeMaterialRef.current !== targetMaterialId ||
        controller.signal.aborted;

      const updateTurn = (
        updater: (item: FastAskTurn) => FastAskTurn,
        streamingNext?: boolean,
      ) => {
        setScopedState((prev) => {
          if (prev.materialId !== targetMaterialId) return prev;
          return {
            materialId: targetMaterialId,
            isStreaming: streamingNext ?? prev.isStreaming,
            turns: prev.turns.map((item) => (item.id === turnId ? updater(item) : item)),
          };
        });
      };

      try {
        await streamFastAsk(
          {
            question: cleanQuestion,
            context_excerpt: opts.contextExcerpt?.trim() || null,
            parent_session_id: parentSessionId || null,
            material_id: opts.includeBook === false ? null : targetMaterialId || null,
            search_scope: opts.includeBook !== false && targetMaterialId
              ? { scope: "book", ...(recent.length ? { recent_pages: recent } : {}) }
              : undefined,
            locator: opts.includeBook === false ? null : initialTurn.locator,
            analogy_directive: opts.analogyDirective || null,
            image_base64: opts.imageBase64 || null,
            image_mime_type: opts.imageMimeType ?? "image/png",
            language,
          },
          {
            signal: controller.signal,
            onMeta: (meta) => {
              if (isStale()) return;
              updateTurn((item) => {
                const page = meta?.locator;
                const locator = page && Number.isSafeInteger(page) && page > 0 ? page : item.locator;
                return {
                  ...item,
                  locator,
                  referenceLocators: opts.includeBook === false
                    ? []
                    : Array.isArray(meta?.reference_locators)
                      ? meta.reference_locators.filter((n) => Number.isSafeInteger(n) && n > 0).slice(0, 4)
                      : undefined,
                  // A rectangle on the original page never belongs to a different page.
                  anchor: item.anchor?.locator === locator ? item.anchor : null,
                  analogyApplied: meta?.analogy_applied ?? item.analogyApplied,
                };
              });
            },
            onDelta: (chunk) => {
              if (isStale()) return;
              updateTurn((item) => ({ ...item, answer: item.answer + chunk }));
            },
            onDone: (done) => {
              if (isStale()) return;
              if (done.status !== "error") requests.current.delete(turnId);
              if (abortRef.current === controller) abortRef.current = null;
              updateTurn(
                (item) => ({
                  ...item,
                  answer: done.answer || item.answer,
                  streaming: false,
                  prereqConcepts: Array.isArray(done.prereq_concepts)
                    ? done.prereq_concepts
                    : [],
                  status: done.status,
                  source: done.source,
                  copyablePrompt: done.copyable_prompt || undefined,
                }),
                false,
              );
            },
            onError: (message, copyablePrompt) => {
              if (isStale()) return;
              const expFallback = matchLocalExperienceFallback(
                sampleKind,
                cleanQuestion,
                language,
              );
              if (abortRef.current === controller) abortRef.current = null;
              if (expFallback) {
                updateTurn(
                  (item) => ({
                    ...item,
                    answer: expFallback.answer,
                    prereqConcepts: expFallback.prereqConcepts,
                    streaming: false,
                    status: "ok",
                    source: "prebaked_offline",
                  }),
                  false,
                );
                return;
              }
              updateTurn(
                (item) => ({
                  ...item,
                  streaming: false,
                  status: "error",
                  errorMessage: message || fallbackErrorText,
                  copyablePrompt,
                }),
                false,
              );
            },
          },
        );
      } catch (err) {
        if (isStale() || (err instanceof DOMException && err.name === "AbortError")) {
          return;
        }
        const expFallback = matchLocalExperienceFallback(
          sampleKind,
          cleanQuestion,
          language,
        );
        if (abortRef.current === controller) abortRef.current = null;
        if (expFallback) {
          updateTurn(
            (item) => ({
              ...item,
              answer: expFallback.answer,
              prereqConcepts: expFallback.prereqConcepts,
              streaming: false,
              status: "ok",
              source: "prebaked_offline",
            }),
            false,
          );
          return;
        }
        updateTurn(
          (item) => ({
            ...item,
            streaming: false,
            status: "error",
            errorMessage: fallbackErrorText,
          }),
          false,
        );
      }
    },
    [currentMaterialId, fallbackErrorText, language, parentSessionId, sampleKind],
  );

  const retryFastAsk = useCallback(
    (id: string) => {
      if (abortRef.current || activeMaterialRef.current !== currentMaterialId) return;
      const failed = turnsRef.current.find((item) => item.id === id && item.status === "error");
      const request = requests.current.get(id);
      if (!failed || !request) return;
      // Keep partial work visible. Reuse the original card only if it is empty.
      void submitFastAsk(request, failed.answer.trim() ? undefined : id);
    },
    [currentMaterialId, submitFastAsk],
  );

  const rateTurn = useCallback(
    (turnId: string, rating: FastAskSelfRating) => {
      const targetMid = activeMaterialRef.current;
      const existingTurn = turnsRef.current.find((item) => item.id === turnId);
      const nextRating: FastAskSelfRating =
        existingTurn && existingTurn.selfRating === rating ? null : rating;
      setScopedState((prev) => {
        if (prev.materialId !== targetMid) return prev;
        return {
          ...prev,
          turns: prev.turns.map((item) =>
            item.id === turnId ? { ...item, selfRating: nextRating } : item,
          ),
        };
      });
      if (targetMid) {
        writeLocalSelfRating(targetMid, turnId, nextRating);
      }
    },
    [],
  );

  const clearTurns = useCallback(() => {
    requests.current.clear();
    requestSeqRef.current += 1;
    if (abortRef.current) {
      abortRef.current.abort();
      abortRef.current = null;
    }
    setScopedState({
      materialId: activeMaterialRef.current,
      turns: [],
      isStreaming: false,
    });
  }, []);

  return {
    gear,
    setGear,
    turns,
    isStreaming,
    submitFastAsk,
    retryFastAsk,
    cancelFastAsk,
    rateTurn,
    clearTurns,
  };
}
