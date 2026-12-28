"use client";

import { useEffect, useState, type ComponentProps } from "react";
import { Skeleton } from "@/shared/ui/Skeleton";
import { Button } from "@/shared/ui/Button";
import { recordBetaEvent } from "@/lib/beta-telemetry";
import { Dialog } from "@/shared/ui/Dialog";
import { useTranslation } from "react-i18next";

type Wizard = typeof import("@/components/chat/home/FirstRunModelWizard").default;

function ReaderModelSetup(props: ComponentProps<Wizard>) {
  const { t } = useTranslation();
  const [Form, setForm] = useState<Wizard | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let open = true;
    void import("@/components/chat/home/FirstRunModelWizard")
      .then((mod) => {
        if (open) setForm(() => mod.default);
      })
      .catch(() => {
        if (open) setFailed(true);
      });
    return () => { open = false; };
  }, [attempt]);

  if (Form) return <Form {...props} />;
  if (failed) {
    return (
      <div role="alert" className="flex min-h-32 items-center justify-center gap-3 text-sm">
        {t("wizard.readerLoadFailed")}
        <Button type="button" onClick={() => { setFailed(false); setAttempt((n) => n + 1); }}>
          {t("Retry")}
        </Button>
      </div>
    );
  }
  return (
    <div role="status" aria-busy="true" className="space-y-4 px-1 py-4 text-sm text-muted-foreground">
      {t("wizard.readerLoading")}
      <Skeleton className="h-10 w-2/3" />
      <Skeleton className="h-24 w-full" />
      <Skeleton className="h-10 w-full" />
    </div>
  );
}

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
        {open && <ReaderModelSetup
          embedded
          initialTab={initialTab}
          onDismiss={onClose}
          onReady={() => {
            onReady?.();
            onClose();
          }}
        />}
      </div>
    </Dialog>
  );
}
