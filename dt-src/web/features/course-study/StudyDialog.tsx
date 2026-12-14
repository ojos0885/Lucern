"use client";

import { type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Dialog } from "@/shared/ui/Dialog";

export default function StudyDialog({ title, busy, children, onClose, footer, wide }: {
  title: string; busy?: boolean; children: ReactNode; onClose: () => void; footer?: ReactNode; wide?: boolean;
}) {
  const { t } = useTranslation();
  return (
    <Dialog open title={title} closeLabel={t("Close")} busy={busy} onClose={onClose}
      size={wide ? "xl" : "lg"} className="dt-study"
      footer={footer && <div className="flex w-full flex-wrap items-center justify-end gap-2">{footer}</div>}>
      {children}
    </Dialog>
  );
}
