"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { useTranslation } from "react-i18next";
import RouteLoading from "@/components/common/RouteLoading";
import { MaterialLibraryPage } from "@/components/reading/library/MaterialLibrary";
import { READING_MATERIALS } from "@/lib/learning-routes";
import { scopedUrl } from "@/lib/workspace-scope";

const LazyReadingLibraryPage = dynamic(
  () =>
    import("@/components/reading/library/ReadingLibrary").then(
      (mod) => mod.ReadingLibraryPage,
    ),
  { ssr: false, loading: () => <RouteLoading /> },
);

const LazyKnowledgePage = dynamic(
  () => import("@/components/knowledge/KnowledgePage"),
  { ssr: false, loading: () => <RouteLoading /> },
);

const LazyVideoLearningHub = dynamic(
  () =>
    import("@/components/watching/VideoLearningHub").then(
      (mod) => mod.VideoLearningHub,
    ),
  { ssr: false, loading: () => <RouteLoading /> },
);

function EmbeddedLibraryTabs({ active }: { active: "packs" | "video" }) {
  const { t } = useTranslation();
  const tabs: Array<{ id: string; href: string; label: string; isActive: boolean }> = [
    {
      id: "materials",
      href: scopedUrl(READING_MATERIALS),
      label: t("Material library"),
      isActive: false,
    },
    {
      id: "collections",
      href: scopedUrl(`${READING_MATERIALS}?view=collections`),
      label: t("Collections"),
      isActive: false,
    },
    {
      id: "packs",
      href: scopedUrl(`${READING_MATERIALS}?view=packs`),
      label: t("materialsLibrary.tabs.knowledgeBases"),
      isActive: active === "packs",
    },
    {
      id: "video",
      href: scopedUrl(`${READING_MATERIALS}?view=video`),
      label: t("Video learning"),
      isActive: active === "video",
    },
  ];
  return (
    <nav
      data-testid="unified-library-tabs"
      aria-label={t("Material library")}
      className="flex flex-wrap gap-1 border-b border-[var(--border)] bg-[var(--card)] px-4 pt-2 sm:px-6"
    >
      {tabs.map((tab) => (
        <Link
          key={tab.id}
          href={tab.href}
          aria-current={tab.isActive ? "page" : undefined}
          className={`-mb-px flex items-center gap-1.5 border-b-2 px-3 pb-2.5 pt-2 text-[12.5px] transition-colors ${
            tab.isActive
              ? "border-[var(--primary)] font-semibold text-[var(--foreground)]"
              : "border-transparent text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
          }`}
        >
          {tab.label}
        </Link>
      ))}
    </nav>
  );
}

function UnifiedLibraryRoute() {
  const searchParams = useSearchParams();
  const view = searchParams.get("view")?.trim() ?? "";
  const tab = searchParams.get("tab")?.trim() ?? "";
  const hasVideoUrl = Boolean(searchParams.get("url")?.trim());

  if (view === "collections") {
    return <LazyReadingLibraryPage />;
  }
  if (view === "packs") {
    return (
      <div className="flex h-full min-h-0 flex-col">
        <EmbeddedLibraryTabs active="packs" />
        <div className="min-h-0 flex-1 overflow-y-auto">
          <LazyKnowledgePage />
        </div>
      </div>
    );
  }
  if (view === "video" || tab === "browser" || hasVideoUrl) {
    return (
      <div className="flex h-full min-h-0 flex-col">
        <EmbeddedLibraryTabs active="video" />
        <div className="min-h-0 flex-1 overflow-y-auto">
          <LazyVideoLearningHub />
        </div>
      </div>
    );
  }
  return <MaterialLibraryPage />;
}

export default function ReadingMaterialsRoute() {
  return (
    <Suspense fallback={<RouteLoading />}>
      <UnifiedLibraryRoute />
    </Suspense>
  );
}
