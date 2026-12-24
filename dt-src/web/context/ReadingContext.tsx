"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  publishAnnotationsChange,
  subscribeToAnnotationsChange,
} from "@/lib/reading-annotation-sync";
import {
  deleteAnnotation as deleteAnnotationApi,
  getMaterial,
  listAnnotations,
  saveAnnotation,
  type AnnotationDraft,
  type AnnotationItem,
  type MaterialDetail,
  type MaterialInfo,
} from "@/lib/reading-api";
import {
  setReadingMaterial,
  setReadingViewport,
} from "@/lib/reading-turn-state";

/**
 * The open document and its annotations, owned above the chat page.
 *
 * This provider lives in the workspace layout, NOT inside the chat page, and
 * that placement is the whole point: sending the first message of a session
 * changes the URL from `/chat` to `/chat/<id>`, which remounts the page
 * component. State held inside the reader pane died with it, so the document
 * vanished the moment the user asked their first question. The layout persists
 * across that navigation — which is exactly why the chat runtime sits there
 * too.
 *
 * The viewport (scroll position, selection) is deliberately NOT state: it
 * changes on every scroll tick and nothing renders from it, so it goes straight
 * into the module cell in `reading-turn-state` and is read once when a turn is
 * sent. Keeping it out of here is what stops scrolling the PDF from re-rendering
 * the message list.
 */
export interface ReadingContextValue {
  material: MaterialDetail | null;
  annotations: AnnotationItem[];
  loading: boolean;
  openFailedFor?: string | null;
  /** Last failure worth showing the user; cleared by `dismissError`. */
  error: string | null;
  openMaterial: (
    candidate: MaterialDetail | MaterialInfo | string,
  ) => Promise<boolean>;
  /** Silently re-fetch the active material detail (e.g. after Smart TOC or OCR) without resetting reader state. */
  refreshMaterial?: (materialId?: string) => Promise<boolean>;
  closeMaterial: () => void;
  /** Insert or update an annotation, optimistically. */
  saveMark: (
    draft: AnnotationDraft,
    optimistic: AnnotationItem,
    onSaved?: (annotation: AnnotationItem) => void,
  ) => Promise<boolean>;
  /** Remove an annotation, optimistically. Resolves false if the delete failed. */
  removeMark: (annotation: AnnotationItem) => Promise<boolean>;
  /** Accept a mark the assistant just made (arrives via a tool result). */
  mergeMark: (annotation: AnnotationItem) => void;
  /** Advance in-memory revision after single-cue subtitle proofreading succeeds. */
  updateMaterialRevision?: (materialId: string, revision: number) => void;
  dismissError: () => void;
  setError: (message: string) => void;
  /** Report scroll position / selection. Does not trigger a render. */
  reportViewport: (next: {
    locator?: number;
    selection?: string;
    timeSeconds?: number | null;
  }) => void;
}

const noop = () => {};

const ReadingContext = createContext<ReadingContextValue>({
  material: null,
  annotations: [],
  loading: false,
  openFailedFor: null,
  error: null,
  openMaterial: async () => false,
  refreshMaterial: async () => false,
  closeMaterial: noop,
  saveMark: async () => false,
  removeMark: async () => false,
  mergeMark: noop,
  dismissError: noop,
  setError: noop,
  reportViewport: noop,
});

export function ReadingProvider({ children }: { children: ReactNode }) {
  const [material, setMaterial] = useState<MaterialDetail | null>(null);
  const [annotations, setAnnotations] = useState<AnnotationItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [openFailedFor, setOpenFailedFor] = useState<string | null>(null);
  const [error, setErrorState] = useState<string | null>(null);
  // Guards against a slow open landing after the user opened something else.
  const materialRef = useRef<MaterialDetail | null>(null);
  materialRef.current = material;
  const openTokenRef = useRef(0);
  const annotationScopeRef = useRef(0);
  const pendingWritesRef = useRef<Set<string>>(new Set());
  const pendingResolversRef = useRef<
    Map<string, Set<(createdId: string | null) => void>>
  >(new Map());
  const annotationsRef = useRef<AnnotationItem[]>([]);
  useEffect(() => {
    annotationsRef.current = annotations;
  }, [annotations]);
  const deletedIdsRef = useRef<Set<string>>(new Set());
  const refreshSeqRef = useRef(0);
  const localMutationSeqRef = useRef(0);
  useEffect(() => () => {
    openTokenRef.current += 1;
    annotationScopeRef.current += 1;
  }, []);

  // Mirror the open document into the turn-state cell, which is what the chat
  // reads when it sends. One effect rather than writes scattered through the
  // mutators, so the two can never disagree.
  useEffect(() => {
    setReadingMaterial(
      material?.material_id ?? null,
      material?.revision ?? null,
    );
  }, [material]);

  const openMaterial = useCallback(
    async (candidate: MaterialDetail | MaterialInfo | string) => {
      const candidateId =
        typeof candidate === "string" ? candidate : candidate.material_id;
      const candidateRevision =
        typeof candidate === "string" ? undefined : candidate.revision;
      const current = materialRef.current;
      if (
        current &&
        current.material_id === candidateId &&
        (candidateRevision === undefined || current.revision === candidateRevision)
      ) {
        return true;
      }
      const token = ++openTokenRef.current;
      setLoading(true);
      setOpenFailedFor(null);
      setErrorState(null);
      try {
        const detail =
          typeof candidate === "string"
            ? await getMaterial(candidate)
            : "outline" in candidate
              ? (candidate as MaterialDetail)
              : await getMaterial(candidate.material_id);
        if (token !== openTokenRef.current) return false;
        const marks = await listAnnotations(detail.material_id);
        if (token !== openTokenRef.current) return false;
        annotationScopeRef.current += 1;
        deletedIdsRef.current.clear();
        pendingWritesRef.current.clear();
        setMaterial(detail);
        setAnnotations(marks);
        return true;
      } catch (caught) {
        if (token !== openTokenRef.current) return false;
        setOpenFailedFor(typeof candidate === "string" ? candidate : candidate.material_id);
        setErrorState(
          caught instanceof Error
            ? caught.message
            : "This document could not be opened.",
        );
        return false;
      } finally {
        if (token === openTokenRef.current) setLoading(false);
      }
    },
    [],
  );

  const refreshMaterial = useCallback(async (targetId?: string) => {
    const resolvedId = targetId ?? materialRef.current?.material_id;
    if (!resolvedId) return false;
    const token = openTokenRef.current;
    try {
      const detail = await getMaterial(resolvedId);
      if (token !== openTokenRef.current) return false;
      if (!materialRef.current || materialRef.current.material_id !== resolvedId) {
        return false;
      }
      setMaterial(detail);
      return true;
    } catch {
      return false;
    }
  }, []);

  const closeMaterial = useCallback(() => {
    // Bump the token so an open still in flight cannot resurrect the document.
    openTokenRef.current += 1;
    annotationScopeRef.current += 1;
    deletedIdsRef.current.clear();
    pendingWritesRef.current.clear();
    setMaterial(null);
    setLoading(false);
    setOpenFailedFor(null);
    setAnnotations([]);
    setErrorState(null);
    setReadingViewport({ locator: 0, selection: "" });
  }, []);

  const materialId = material?.material_id ?? null;

  const refreshMarks = useCallback((): Promise<boolean> => {
    if (!materialId) return Promise.resolve(false);
    const seq = ++refreshSeqRef.current;
    const scope = annotationScopeRef.current;
    const mutation = localMutationSeqRef.current;
    return listAnnotations(materialId)
      .then((rows) => {
        if (scope !== annotationScopeRef.current) return false;
        if (seq !== refreshSeqRef.current) return false;
        if (mutation !== localMutationSeqRef.current) return refreshMarks();
        const deleted = new Set(deletedIdsRef.current);
        const pending = new Set(pendingWritesRef.current);
        setAnnotations((current) => {
          const keep = current.filter((row) => pending.has(row.annotation_id));
          return [
            ...rows.filter(
              (row) =>
                !deleted.has(row.annotation_id) &&
                !keep.some((k) => k.annotation_id === row.annotation_id),
            ),
            ...keep.filter((row) => !deleted.has(row.annotation_id)),
          ];
        });
        return true;
      })
      .catch(() => false);
  }, [materialId]);

  const saveMark = useCallback(
    async (draft: AnnotationDraft, optimistic: AnnotationItem, onSaved?: (annotation: AnnotationItem) => void) => {
      const targetMaterialId = material?.material_id;
      if (!targetMaterialId) return false;
      const token = openTokenRef.current;
      localMutationSeqRef.current += 1;
      pendingWritesRef.current.add(optimistic.annotation_id);
      const listeners = new Set<(createdId: string | null) => void>();
      pendingResolversRef.current.set(optimistic.annotation_id, listeners);
      const previous = annotations.find(
        (row) => row.annotation_id === optimistic.annotation_id,
      );
      setAnnotations((current) =>
        previous
          ? current.map((row) =>
              row.annotation_id === optimistic.annotation_id ? optimistic : row,
            )
          : [...current, optimistic],
      );
      try {
        const saved = await saveAnnotation(targetMaterialId, draft);
        if (token === openTokenRef.current) {
          setAnnotations((current) =>
            current.map((row) =>
              row.annotation_id === optimistic.annotation_id ? saved : row,
            ),
          );
        }
        pendingWritesRef.current.delete(optimistic.annotation_id);
        for (const listener of pendingResolversRef.current.get(
          optimistic.annotation_id,
        ) ?? []) {
          listener(saved.annotation_id);
        }
        pendingResolversRef.current.delete(optimistic.annotation_id);
        localMutationSeqRef.current += 1;
        publishAnnotationsChange(targetMaterialId);
        if (token === openTokenRef.current) onSaved?.(saved);
        return true;
      } catch (caught) {
        pendingWritesRef.current.delete(optimistic.annotation_id);
        for (const listener of pendingResolversRef.current.get(
          optimistic.annotation_id,
        ) ?? []) {
          listener(null);
        }
        pendingResolversRef.current.delete(optimistic.annotation_id);
        localMutationSeqRef.current += 1;
        if (token !== openTokenRef.current) return false;
        setErrorState(
          caught instanceof Error
            ? caught.message
            : "That annotation could not be saved.",
        );
        const reconciled = await refreshMarks();
        if (token !== openTokenRef.current) return false;
        if (!reconciled) {
          setAnnotations((current) =>
            previous
              ? current.map((row) =>
                  row.annotation_id === optimistic.annotation_id
                    ? previous
                    : row,
                )
              : current.filter(
                  (row) => row.annotation_id !== optimistic.annotation_id,
                ),
          );
        }
        return false;
      }
    },
    [material, annotations, refreshMarks],
  );

  const waitForPendingWrite = useCallback(
    (optimisticId: string): Promise<string | null> => {
      if (!pendingWritesRef.current.has(optimisticId)) {
        return Promise.resolve(optimisticId);
      }
      return new Promise<string | null>((resolve) => {
        const listeners = pendingResolversRef.current.get(optimisticId);
        if (!listeners) {
          resolve(optimisticId);
          return;
        }
        listeners.add(resolve);
      });
    },
    [],
  );

  const removeMark = useCallback(
    async (annotation: AnnotationItem): Promise<boolean> => {
      if (!materialId) return false;
      const scope = annotationScopeRef.current;
      let target = annotation;
      if (pendingWritesRef.current.has(annotation.annotation_id)) {
        const createdId = await waitForPendingWrite(annotation.annotation_id);
        if (scope !== annotationScopeRef.current) return false;
        if (!createdId) return false;
        const created = annotationsRef.current.find(
          (row) => row.annotation_id === createdId,
        );
        target = created ?? { ...annotation, annotation_id: createdId };
      }
      const id = target.annotation_id;
      deletedIdsRef.current.add(id);
      localMutationSeqRef.current += 1;
      setAnnotations((current) =>
        current.filter((row) => row.annotation_id !== id),
      );
      try {
        await deleteAnnotationApi(materialId, id);
        deletedIdsRef.current.delete(id);
        localMutationSeqRef.current += 1;
        publishAnnotationsChange(materialId);
        return true;
      } catch {
        deletedIdsRef.current.delete(id);
        localMutationSeqRef.current += 1;
        if (scope !== annotationScopeRef.current) return false;
        setErrorState("That annotation could not be removed.");
        const reconciled = await refreshMarks();
        if (scope !== annotationScopeRef.current) return false;
        if (!reconciled) {
          setAnnotations((current) =>
            current.some((row) => row.annotation_id === id)
              ? current
              : [...current, target],
          );
        }
        return false;
      }
    },
    [materialId, refreshMarks, waitForPendingWrite],
  );

  const mergeMark = useCallback(
    (annotation: AnnotationItem) => {
      if (!annotation?.annotation_id) return;
      localMutationSeqRef.current += 1;
      setAnnotations((current) => [
        ...current.filter(
          (row) => row.annotation_id !== annotation.annotation_id,
        ),
        annotation,
      ]);
      if (materialId) publishAnnotationsChange(materialId);
    },
    [materialId],
  );

  useEffect(() => {
    if (!materialId) return;
    return subscribeToAnnotationsChange(materialId, () => {
      void refreshMarks();
    });
  }, [materialId, refreshMarks]);

  const reportViewport = useCallback(
    (next: {
      locator?: number;
      selection?: string;
      timeSeconds?: number | null;
    }) => setReadingViewport(next),
    [],
  );

  const dismissError = useCallback(() => setErrorState(null), []);
  const setError = useCallback((message: string) => setErrorState(message), []);
  const updateMaterialRevision = useCallback((materialId: string, revision: number) => {
    setMaterial((current) =>
      current && current.material_id === materialId && current.revision !== revision
        ? { ...current, revision }
        : current,
    );
  }, []);

  const value = useMemo<ReadingContextValue>(
    () => ({
      material,
      annotations,
      loading,
      openFailedFor,
      error,
      openMaterial,
      refreshMaterial,
      closeMaterial,
      saveMark,
      removeMark,
      mergeMark,
      updateMaterialRevision,
      dismissError,
      setError,
      reportViewport,
    }),
    [
      material,
      annotations,
      loading,
      openFailedFor,
      error,
      openMaterial,
      refreshMaterial,
      closeMaterial,
      saveMark,
      removeMark,
      mergeMark,
      updateMaterialRevision,
      dismissError,
      setError,
      reportViewport,
    ],
  );

  return (
    <ReadingContext.Provider value={value}>{children}</ReadingContext.Provider>
  );
}

export function useReading(): ReadingContextValue {
  return useContext(ReadingContext);
}
