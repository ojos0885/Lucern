"use client";

import { useEffect, useEffectEvent, useRef } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";
import { fetchAuthStatus } from "@/lib/auth";
import { notify, dismissNotification } from "@/lib/notifications";
import { recoveryPrincipal, RECOVERY_PRINCIPAL_CHANGED } from "@/lib/recovery-principal";

export default function BillingBudgetNotifier() {
  const onLoginPage = usePathname().startsWith("/login");
  const router = useRouter();
  const { t } = useTranslation();
  const seen = useRef(new Set<string>());
  const toastIds = useRef(new Set<number>());
  const showReminder = useEffectEvent((message: string, key: string) => {
    toastIds.current.add(notify(t(message), {
      tone: "info", durationMs: 0, dedupeKey: key,
      action: { label: t("View learning bill"), onClick: () => router.push("/settings/usage") },
    }));
  });

  useEffect(() => {
    if (onLoginPage) return;
    let running: AbortController | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let dormant = false;

    async function check() {
      if (running || dormant || document.visibilityState === "hidden") return;
      clearTimeout(timer);
      const request = new AbortController();
      running = request;
      const principal = recoveryPrincipal();
      try {
        const auth = await fetchAuthStatus();
        if (request.signal.aborted || !auth || auth.role !== "admin" || (auth.enabled && !auth.authenticated)) return;
        const { fetchBudgetStatus, budgetMessage } = await import("@/lib/billing");
        if (request.signal.aborted) return;
        const status = await fetchBudgetStatus(request.signal);
        if (request.signal.aborted || recoveryPrincipal() !== principal || (auth.enabled && status.account_id !== auth.user_id)) return;
        if (status.status === "not_configured" || status.status === "no_budget") {
          dormant = true;
          return;
        }
        if (!["estimated_exceeded", "possibly_exceeded", "estimated_near_limit", "possibly_near_limit"].includes(status.status)) return;
        const key = `billing:${principal}:${status.month}:${status.version}:${status.status}`;
        if (!seen.current.has(key)) {
          seen.current.add(key);
          showReminder(budgetMessage[status.status], key);
        }
      } catch {
        // Keep the next check scheduled after a transient failure.
      } finally {
        if (running === request) {
          running = null;
          if (!dormant) timer = setTimeout(check, 60_000);
        }
      }
    }

    function wake() {
      running?.abort();
      running = null;
      dormant = false;
      clearTimeout(timer);
      void check();
    }
    function principalChanged() {
      seen.current.clear();
      for (const id of toastIds.current) dismissNotification(id);
      toastIds.current.clear();
      wake();
    }

    void check();
    window.addEventListener("focus", check);
    document.addEventListener("visibilitychange", check);
    window.addEventListener("deeptutor:billing-policy-changed", wake);
    window.addEventListener(RECOVERY_PRINCIPAL_CHANGED, principalChanged);
    return () => {
      running?.abort();
      running = null;
      clearTimeout(timer);
      window.removeEventListener("focus", check);
      document.removeEventListener("visibilitychange", check);
      window.removeEventListener("deeptutor:billing-policy-changed", wake);
      window.removeEventListener(RECOVERY_PRINCIPAL_CHANGED, principalChanged);
    };
  }, [onLoginPage]);
  return null;
}
