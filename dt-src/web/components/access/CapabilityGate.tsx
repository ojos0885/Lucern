"use client";

import { useModules, moduleRouteAvailable } from "@/hooks/useModules";
import { useTranslation } from "react-i18next";
import { usePathname } from "next/navigation";

import { capabilityForPath } from "@/lib/capability-routes";

import { RequireCapability } from "./RequireCapability";
import QuietLoading from '@/components/common/QuietLoading';

/**
 * Route-level gate: derives the required model capability from the current
 * pathname and locks the page when the user lacks it. Mounted once per authed
 * layout group, so direct-URL access to a gated feature is covered too.
 */
export default function CapabilityGate({
  children,
}: {
  children: React.ReactNode;
}) {
  const pathname = usePathname() ?? "";
  const capability = capabilityForPath(pathname);
  const { modules, error, reload } = useModules();
  const { t } = useTranslation();
  if (error) {
    return (
      <section className="flex h-full min-h-0 flex-1 flex-col items-center justify-center gap-4 p-6 text-center">
        <p role="alert" className="max-w-md text-sm leading-relaxed text-foreground">
          {t("Could not load the list of available features.")}
        </p>
        <button
          type="button"
          onClick={reload}
          className="min-h-10 rounded-lg bg-primary px-5 py-2 text-sm font-medium text-primary-foreground hover:bg-primary/90 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-primary"
        >
          {t("Retry")}
        </button>
      </section>
    );
  }
  if (!modules) {
    return (
      <div
        data-workspace-gate-pending="true"
        className="flex h-full min-h-0 w-full flex-1 flex-col"
      >
        <QuietLoading fill />
      </div>
    );
  }
  if (!moduleRouteAvailable(pathname, modules)) {
    return <p className="p-6">{t("This module is not installed or is disabled.")}</p>;
  }
  return (
    <RequireCapability capability={capability}>{children}</RequireCapability>
  );
}
