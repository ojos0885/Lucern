'use client'

import dynamic from 'next/dynamic'
import { useTranslation } from 'react-i18next'

function DocumentLoading() {
  const { t } = useTranslation();
  return (
    <div
      role="status"
      aria-label={t("Loading")}
      className="mx-auto my-4 flex min-h-[560px] w-full max-w-[720px] flex-col gap-3 rounded-xl border border-[var(--border)] bg-[var(--card)] p-6"
    >
      <div className="h-5 w-1/2 rounded-lg bg-[var(--secondary)]" />
      <div className="h-4 w-5/6 rounded-lg bg-[var(--secondary)]" />
      <div className="min-h-[420px] flex-1 rounded-xl bg-[var(--secondary)]" />
      <span className="sr-only">{t("Loading")}</span>
    </div>
  );
}

function AnnotationListSkeleton() {
  return (
    <div aria-hidden="true" className="min-h-[240px] space-y-2.5 p-3">
      <div className="h-14 rounded-xl border border-[var(--border)] bg-[var(--card)]" />
      <div className="h-14 rounded-xl border border-[var(--border)] bg-[var(--card)]" />
      <div className="h-14 rounded-xl border border-[var(--border)] bg-[var(--card)]" />
    </div>
  );
}

function ParseComparePanelSkeleton() {
  return (
    <div
      aria-hidden="true"
      className="min-h-[160px] space-y-2.5 rounded-xl border border-[var(--border)] bg-[var(--card)] p-4"
    >
      <div className="h-4 w-1/3 rounded bg-[var(--secondary)]" />
      <div className="h-24 rounded-lg bg-[var(--secondary)]" />
    </div>
  );
}

function CompactStripSkeleton() {
  return (
    <div
      aria-hidden="true"
      className="h-[44px] rounded-xl border border-[var(--border)] bg-[var(--card)]"
    />
  );
}

export const PdfDocumentView = dynamic(
  () => import("./PdfDocumentView").then(module => module.PdfDocumentView),
  { ssr: false, loading: DocumentLoading },
);

export const EpubDocumentView = dynamic(
  () => import("./EpubDocumentView").then(module => module.EpubDocumentView),
  { ssr: false, loading: DocumentLoading },
);

export const TextUnitView = dynamic(
  () => import("./TextUnitView").then(module => module.TextUnitView),
  { ssr: false, loading: DocumentLoading },
);

export const AnnotationList = dynamic(
  () => import("./AnnotationList").then(module => module.AnnotationList),
  { ssr: false, loading: () => <AnnotationListSkeleton /> },
);

export const AnnotationActions = dynamic(
  () => import("./AnnotationActions").then(module => module.AnnotationActions),
  { ssr: false },
);

export const AnnotationPopover = dynamic(
  () => import("./AnnotationPopover").then(module => module.AnnotationPopover),
  { ssr: false },
);

export const FeatureSpotlight = dynamic(
  () => import("@/components/help/FeatureSpotlight").then(module => module.FeatureSpotlight),
  { ssr: false },
);

export const ParseComparePanel = dynamic(
  () => import("./ParseComparePanel").then(module => module.ParseComparePanel),
  { ssr: false, loading: () => <ParseComparePanelSkeleton /> },
);

export const PdfVisionOcrBanner = dynamic(
  () => import("./PdfVisionOcrBanner").then(module => module.PdfVisionOcrBanner),
  { ssr: false, loading: () => <CompactStripSkeleton /> },
);

export const StickyPinTray = dynamic(
  () => import("./StickyPinTray").then(module => module.StickyPinTray),
  { ssr: false, loading: () => <CompactStripSkeleton /> },
);

export const OrbitMicroQuizBar = dynamic(
  () =>
    import("@/features/reading-orbit/components/OrbitMicroQuizBar").then(
      (module) => module.OrbitMicroQuizBar,
    ),
  { ssr: false, loading: () => <CompactStripSkeleton /> },
);

/** Event the reader dispatches to prefill the composer from a selection. */
