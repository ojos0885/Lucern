"use client";

import Link from "next/link";
import { useEffect } from "react";
import { AlertTriangle, RefreshCw, Home } from "lucide-react";
import { useTranslation } from "react-i18next";

export default function AppErrorBoundary({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  const { t } = useTranslation();

  useEffect(() => {
    console.error("[Lucern] Route error boundary caught:", error);
  }, [error]);

  return (
    <div className="flex min-h-[60vh] w-full items-center justify-center px-6 py-12">
      <div className="w-full max-w-md rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6 text-center shadow-sm">
        <div className="mx-auto mb-3 inline-flex size-11 items-center justify-center rounded-2xl bg-destructive/10 text-[var(--destructive)]">
          <AlertTriangle size={20} aria-hidden="true" />
        </div>
        <h1 className="text-base font-semibold text-[var(--foreground)]">
          {t("Something went wrong loading this page")}
        </h1>
        <p className="mt-1.5 text-xs leading-relaxed text-[var(--muted-foreground)]">
          {t("Your study progress and local data remain safely stored on this device. Try reloading this page or returning home.")}
        </p>
        {error?.message ? (
          <p className="mt-3 truncate rounded-lg bg-[var(--muted)] px-2.5 py-1.5 font-mono text-[11px] text-[var(--muted-foreground)]">
            {error.message}
          </p>
        ) : null}
        <div className="mt-5 flex flex-wrap items-center justify-center gap-2">
          <button
            type="button"
            onClick={() => reset()}
            className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-[var(--primary)] px-4 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-95"
          >
            <RefreshCw size={13.5} aria-hidden="true" />
            <span>{t("Retry loading")}</span>
          </button>
          <Link
            prefetch={false}
            href="/chat"
            className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]"
          >
            <Home size={13.5} aria-hidden="true" />
            <span>{t("Return home")}</span>
          </Link>
        </div>
      </div>
    </div>
  );
}
