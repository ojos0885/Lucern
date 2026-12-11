'use client';

import dynamic from 'next/dynamic';
import { useState, type RefObject } from 'react';
import type { MaterialDetail } from '@/lib/reading-api';
import type { SearchScopeRange } from '@/lib/search-scope';
import {
  OPEN_SOCRATIC_DRILL_EVENT,
  type OpenSocraticDrillDetail,
} from '@/features/pedagogy/model/socratic-drill';

const Dialog = dynamic(() => import('./ChapterStudyDialog'), {ssr: false});

export function useChapterStudyState(query: string, setQuery: (value: string) => void) {
  const [showChapterStudy, setShow] = useState(() => Boolean(new URLSearchParams(typeof window === 'undefined' ? '' : window.location.search).get('study')));
  return {
    showChapterStudy, requestedStudy: new URLSearchParams(query).get('study') ?? undefined,
    openChapterStudy: () => setShow(true),
    closeChapterStudy: () => {
      setShow(false);
      const url = new URL(window.location.href); url.searchParams.delete('study');
      window.history.replaceState(window.history.state, '', `${url.pathname}${url.search}`);
      setQuery(url.search);
    },
  };
}

/** Lazy form boundary; the reader shell keeps ownership of its panels. */
export function ChapterStudyEntry({workspaceId, sessionId, material, range, locator, studyId, onClose, onOpenCompanion, prefill}: {
  workspaceId: string; sessionId: string; material: MaterialDetail; range: SearchScopeRange | null;
  locator: number; studyId?: string; onClose: () => void; onOpenCompanion: () => void;
  prefill: RefObject<((text: string) => void) | null>;
}) {
  return <Dialog workspaceId={workspaceId} sessionId={sessionId}
    materialId={material.material_id} revision={material.revision ?? 1}
    pageFrom={range?.pageFrom ?? locator} pageTo={range?.pageTo ?? locator} locator={locator}
    title={material.outline.filter(row => row.locator <= locator).at(-1)?.title || material.title}
    studyId={studyId} onClose={onClose} onDiscuss={prompt => {
      onClose(); onOpenCompanion();
      window.requestAnimationFrame(() => prefill.current?.(prompt));
    }} onStartDrill={() => {
      onClose();
      onOpenCompanion();
      window.requestAnimationFrame(() => {
        window.dispatchEvent(
          new CustomEvent<OpenSocraticDrillDetail>(OPEN_SOCRATIC_DRILL_EVENT, {
            detail: {
              pageFrom: range?.pageFrom ?? locator,
              pageTo: range?.pageTo ?? locator,
            },
          }),
        );
      });
    }} />;
}
