"use client";
import { useEffect, type ReactNode } from "react";
import { X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { isImeComposing } from "@/lib/ime";
import { TONE_CLS, type CalloutTone } from "./SemanticCallout";
import { cn } from "./styles";
export interface BannerAction { label: string; onClick: () => void; disabled?: boolean }
export interface DockedComposerBannerProps {
  tone?: CalloutTone; title: ReactNode; description?: ReactNode;
  primaryAction?: BannerAction; secondaryAction?: BannerAction;
  onDismiss?: () => void; dismissLabel?: string; className?: string;
}
export function DockedComposerBanner({
  tone = "info", title, description, primaryAction: pa, secondaryAction: sa, onDismiss, dismissLabel, className,
}: DockedComposerBannerProps) {
  const { t } = useTranslation();
  useEffect(() => {
    if (!onDismiss) return;
    const onKey = (e: KeyboardEvent) => { if (!e.defaultPrevented && !isImeComposing(e) && e.key === "Escape") { e.preventDefault(); onDismiss(); } };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onDismiss]);
  const b = "rounded-[var(--dt-radius-sm)] px-2.5 py-1 text-[12.5px] font-medium disabled:opacity-50";
  return (
    <div role={tone === "danger" ? "alert" : "status"} className={cn("flex flex-wrap items-center justify-between gap-2 rounded-[var(--dt-radius-lg)] border px-3 py-2 text-[13px]", TONE_CLS[tone], className)}>
      <div className="min-w-0 flex-1"><p className="truncate font-medium">{title}</p>{description && <p className="mt-0.5 text-[12.5px] opacity-85">{description}</p>}</div>
      <div className="flex shrink-0 items-center gap-1.5">
        {sa && <button type="button" disabled={sa.disabled} onClick={sa.onClick} className={cn(b, "border border-border bg-card text-foreground hover:bg-muted")}>{sa.label}</button>}
        {pa && <button type="button" disabled={pa.disabled} onClick={pa.onClick} className={cn(b, "bg-primary text-primary-foreground hover:opacity-90")}>{pa.label}</button>}
        {onDismiss && <button type="button" onClick={onDismiss} aria-label={dismissLabel ?? t("Dismiss")} className="inline-flex size-7 items-center justify-center rounded-[var(--dt-radius-sm)] opacity-75 hover:bg-muted hover:opacity-100"><X size={13} aria-hidden="true" /></button>}
      </div>
    </div>
  );
}
