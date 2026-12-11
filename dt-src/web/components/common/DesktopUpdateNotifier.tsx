"use client";

import { useEffect, useEffectEvent, useRef } from "react";
import { usePathname } from "next/navigation";
import { useTranslation } from "react-i18next";
import {
  desktopUpdateIsActive,
  ensureDesktopRuntimeStaged,
  fetchDesktopUpdateStatus,
  getDesktopUpdateBridge,
  restartDesktopForUpdate,
  subscribeDesktopUpdateState,
  type DesktopUpdateState,
} from "@/lib/app-update";
import { dismissNotification, notify } from "@/lib/notifications";

export default function DesktopUpdateNotifier() {
  const onLoginPage = usePathname().startsWith("/login");
  const { t } = useTranslation();
  const notifiedVersion = useRef("");
  const toastId = useRef<number | null>(null);
  const pollingTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const restartingRef = useRef(false);

  const showReadyToast = useEffectEvent((state: DesktopUpdateState) => {
    const key = `${state.strategy || "installer"}:${state.version}`;
    if (notifiedVersion.current === key) return;
    notifiedVersion.current = key;
    if (toastId.current !== null) {
      dismissNotification(toastId.current);
      toastId.current = null;
    }
    const messageKey =
      state.strategy === "runtime"
        ? "privateUpdates.toastReadyRuntime"
        : "privateUpdates.toastReadyInstaller";
    const defaultMessage =
      state.strategy === "runtime"
        ? "Lucern {{version}} is installed. Restart to switch immediately."
        : "Lucern {{version}} is downloaded. Restart to upgrade silently.";
    toastId.current = notify(
      t(messageKey, { version: state.version, defaultValue: defaultMessage }),
      {
        tone: "info",
        durationMs: 0,
        dedupeKey: `desktop-update-ready:${key}`,
        action: {
          label: t("privateUpdates.restartNow", { defaultValue: "Restart now" }),
          onClick: () => {
            if (restartingRef.current) return;
            restartingRef.current = true;
            if (toastId.current !== null) {
              dismissNotification(toastId.current);
              toastId.current = null;
            }
            void restartDesktopForUpdate(state).catch((cause) => {
              restartingRef.current = false;
              notifiedVersion.current = "";
              notify(
                cause instanceof Error
                  ? t(cause.message)
                  : t("Unable to start the update."),
                { tone: "error", durationMs: 6000 },
              );
            });
          },
        },
      },
    );
  });

  const handleState = useEffectEvent((state: DesktopUpdateState) => {
    if (state.status === "staging" && state.strategy === "runtime" && state.manifest_path) {
      void ensureDesktopRuntimeStaged(state).catch(() => {});
    }
    if (state.status === "ready_to_restart") {
      showReadyToast(state);
    } else if (state.status === "restarting" || state.status === "idle") {
      if (toastId.current !== null) {
        dismissNotification(toastId.current);
        toastId.current = null;
      }
      if (state.status === "idle") {
        notifiedVersion.current = "";
        restartingRef.current = false;
      }
    }
  });

  useEffect(() => {
    if (onLoginPage) return;
    const bridge = getDesktopUpdateBridge();
    if (!bridge?.restartForUpdate && !bridge?.stageRuntimeUpdate) return;

    let cancelled = false;
    let currentStatus: DesktopUpdateState["status"] = "idle";

    const schedulePoll = () => {
      clearTimeout(pollingTimer.current);
      if (cancelled || !desktopUpdateIsActive(currentStatus)) return;
      pollingTimer.current = setTimeout(async () => {
        try {
          const next = await fetchDesktopUpdateStatus();
          if (cancelled) return;
          currentStatus = next.status;
          handleState(next);
          if (desktopUpdateIsActive(next.status)) schedulePoll();
        } catch {
          if (!cancelled && currentStatus !== "restarting") schedulePoll();
        }
      }, 800);
    };

    const unsubscribe = subscribeDesktopUpdateState((state) => {
      if (cancelled) return;
      currentStatus = state.status;
      handleState(state);
      if (desktopUpdateIsActive(state.status)) schedulePoll();
      else clearTimeout(pollingTimer.current);
    });

    void fetchDesktopUpdateStatus()
      .then((initial) => {
        if (cancelled) return;
        currentStatus = initial.status;
        handleState(initial);
        if (desktopUpdateIsActive(initial.status)) schedulePoll();
      })
      .catch(() => {});

    return () => {
      cancelled = true;
      clearTimeout(pollingTimer.current);
      unsubscribe();
    };
  }, [onLoginPage]);

  return null;
}
