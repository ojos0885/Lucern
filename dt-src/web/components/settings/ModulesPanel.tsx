"use client";

import { ChevronDown, RefreshCw } from "lucide-react";
import { useTranslation } from "react-i18next";
import QuietLoading from "@/components/common/QuietLoading";
import { useModuleDiagnostics } from "@/hooks/useModules";
import { registryButton } from "./RegistryControls";

export default function ModulesPanel() {
  const { t } = useTranslation();
  const { modules, error, reload } = useModuleDiagnostics();

  return (
    <details className="group my-6 rounded-2xl border border-[var(--border)] bg-[var(--card)] px-5 py-4">
      <summary className="flex cursor-pointer list-none items-center justify-between gap-3 rounded-md text-sm font-semibold text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]">
        <div>
          <span>{t("Modules")}</span>
          <span className="ml-2 text-xs font-normal text-[var(--muted-foreground)]">
            {t("Optional capability modules & installation diagnostics")}
          </span>
        </div>
        <ChevronDown
          size={16}
          className="shrink-0 text-[var(--muted-foreground)] transition-transform group-open:rotate-180"
        />
      </summary>
      <div className="mt-4 border-t border-border/60 pt-3">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <p className="text-xs text-[var(--muted-foreground)]">
            {t("Close Lucern before changing modules. Disabling a module keeps your saved data.")}
          </p>
          {error && (
            <button
              type="button"
              onClick={reload}
              className={registryButton}
            >
              <RefreshCw size={13} />
              {t("Retry")}
            </button>
          )}
        </div>
        {!modules && !error && <QuietLoading />}
        {modules && (
          <div className="overflow-x-auto rounded-xl border border-[var(--border)]">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[var(--border)] bg-muted/40 text-[11px] text-[var(--muted-foreground)]">
                  <th className="px-3 py-2.5 font-medium">{t("Module")}</th>
                  <th className="px-3 py-2.5 font-medium">{t("Installed")}</th>
                  <th className="px-3 py-2.5 font-medium">{t("Enabled")}</th>
                  <th className="px-3 py-2.5 font-medium">{t("Ready")}</th>
                  <th className="px-3 py-2.5 font-medium">{t("Command")}</th>
                </tr>
              </thead>
              <tbody>
                {modules.map((module) => (
                  <tr
                    key={module.id}
                    className="border-t border-border/60 align-top"
                  >
                    <td className="px-3 py-2.5">
                      <code className="font-mono text-xs font-medium">
                        {module.id}
                      </code>
                      {module.issues.map((issue) => (
                        <p
                          key={issue}
                          className="mt-0.5 max-w-md text-[11px] text-[var(--muted-foreground)]"
                        >
                          {issue}
                        </p>
                      ))}
                    </td>
                    {[module.installed, module.enabled, module.ready].map(
                      (value, index) => (
                        <td className="px-3 py-2.5" key={index}>
                          {value ? t("Yes") : t("No")}
                        </td>
                      ),
                    )}
                    <td className="px-3 py-2.5 text-[var(--muted-foreground)]">
                      <code className="font-mono text-[11px]">
                        {module.id === "core"
                          ? "—"
                          : `deeptutor module ${
                              !module.installed
                                ? "install"
                                : !module.enabled
                                  ? "enable"
                                  : "disable"
                            } ${module.id}`}
                      </code>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </details>
  );
}
