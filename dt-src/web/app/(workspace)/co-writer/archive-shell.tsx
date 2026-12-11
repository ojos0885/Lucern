"use client";

import Link from "next/link";
import { useTranslation } from "react-i18next";

export function CoWriterArchiveShell({ docId }: { docId?: string }) {
  const { t } = useTranslation();

  return (
    <main className="mx-auto flex min-h-[60vh] max-w-xl flex-col items-start justify-center gap-4 px-6 py-12 text-sm text-[var(--foreground)]">
      <div className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6 space-y-3">
        <h1 className="font-serif text-lg font-semibold text-[var(--foreground)]">
          {t("coWriter.archivedTitle")}
        </h1>
        <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
          {t("coWriter.archivedBody")}
          {docId ? ` (${docId})` : null}
        </p>
        <div className="flex flex-wrap gap-2.5 pt-2">
          <Link
            href="/notebooks"
            className="inline-flex items-center rounded-lg bg-[var(--primary)] px-3.5 py-2 text-xs font-medium text-[var(--primary-foreground)] hover:opacity-90"
          >
            {t("coWriter.openNotebooks")}
          </Link>
          <Link
            href="/learning/reading/materials"
            className="inline-flex items-center rounded-lg border border-[var(--border)] bg-[var(--background)] px-3.5 py-2 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
          >
            {t("coWriter.openReading")}
          </Link>
        </div>
      </div>
    </main>
  );
}
