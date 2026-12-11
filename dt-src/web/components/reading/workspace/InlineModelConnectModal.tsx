"use client";

import dynamic from "next/dynamic";
import { useEffect } from "react";
import { recordBetaEvent } from "@/lib/beta-telemetry";
import { Dialog } from "@/shared/ui/Dialog";
import { useTranslation } from "react-i18next";

const FirstRunModelWizard = dynamic(
  () => import("@/components/chat/home/FirstRunModelWizard"),
  { ssr: false },
);

export function InlineModelConnectModal({
  open,
  initialTab = "apikey",
  onClose,
  onReady,
}: {
  open: boolean;
  initialTab?: "apikey" | "local" | "sample";
  onClose: () => void;
  onReady?: () => void;
}) {
  const { t } = useTranslation();

  useEffect(() => { if (open) void recordBetaEvent("model_connect_opened", { meta: { surface: "reading" } }); }, [open]);

  return (
    <Dialog open={open} onClose={onClose} title={t("wizard.title")} size="lg" closeLabel={t("Close")}>
      <div data-testid="inline-model-connect-modal">
        <FirstRunModelWizard
          embedded
          initialTab={initialTab}
          onDismiss={onClose}
          onReady={() => {
            onReady?.();
            onClose();
          }}
        />
      </div>
    </Dialog>
  );
}
