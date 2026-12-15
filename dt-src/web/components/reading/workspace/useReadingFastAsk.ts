"use client";

import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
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

export interface SubmitFastAskOptions {
  question: string;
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

  useEffect(() => {
    turnsRef.current = turns;
  }, [turns]);

  // Sync external AbortController when materialId changes (zero setState inside effect).
  useEffect(() => {
    const prevMid = activeMaterialRef.current;
    activeMaterialRef.current = currentMaterialId;
    if (prevMid !== currentMaterialId) {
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
    async (opts: SubmitFastAskOptions) => {
      const cleanQuestion = opts.question.trim();
      if (!cleanQuestion) return;

      if (abortRef.current) {
        abortRef.current.abort();
        abortRef.current = null;
      }
      const seq = ++requestSeqRef.current;
      const targetMaterialId = currentMaterialId;
      activeMaterialRef.current = targetMaterialId;
      const controller = new AbortController();
      abortRef.current = controller;

      const turnId = `fast-${Date.now().toString(36)}-${seq}`;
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
          turns: [...baseTurns, initialTurn],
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
            material_id: targetMaterialId || null,
            locator: initialTurn.locator,
            analogy_directive: opts.analogyDirective || null,
            image_base64: opts.imageBase64 || null,
            image_mime_type: opts.imageMimeType ?? "image/png",
            language,
          },
          {
            signal: controller.signal,
            onMeta: (meta) => {
              if (isStale()) return;
              if (typeof meta?.analogy_applied === "boolean") {
                updateTurn((item) => ({
                  ...item,
                  analogyApplied: meta.analogy_applied,
                }));
              }
            },
            onDelta: (chunk) => {
              if (isStale()) return;
              updateTurn((item) => ({ ...item, answer: item.answer + chunk }));
            },
            onDone: (done) => {
              if (isStale()) return;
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
    cancelFastAsk,
    rateTurn,
    clearTurns,
  };
}
