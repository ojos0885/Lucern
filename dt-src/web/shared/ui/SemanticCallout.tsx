import type { HTMLAttributes, ReactNode } from "react";
import { AlertCircle, CheckCircle2, Info, TriangleAlert } from "lucide-react";
import { cn } from "./styles";
export type CalloutTone = "info" | "warning" | "success" | "danger";
export const TONE_CLS: Record<CalloutTone, string> = {
  info: "border-info/25 bg-info-surface text-info-foreground",
  success: "border-success/25 bg-success-surface text-success-foreground",
  warning: "border-warning/25 bg-warning-surface text-warning-foreground",
  danger: "border-destructive/25 bg-destructive/10 text-destructive",
};
const ICON = { info: Info, success: CheckCircle2, warning: TriangleAlert, danger: AlertCircle };
export interface SemanticCalloutProps extends Omit<HTMLAttributes<HTMLDivElement>, "title"> {
  tone?: CalloutTone; title?: ReactNode; action?: ReactNode;
}
export function SemanticCallout({ tone = "info", title, action, children, className, ...rest }: SemanticCalloutProps) {
  const Icon = ICON[tone];
  return (
    <div role={tone === "danger" ? "alert" : "status"} className={cn("flex flex-wrap items-start gap-2.5 rounded-[var(--dt-radius-lg)] border px-3.5 py-2.5 text-[13px]", TONE_CLS[tone], className)} {...rest}>
      <Icon aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0" />
      <div className="min-w-[180px] flex-1 leading-5">{title && <p className="font-semibold">{title}</p>}<div className={title ? "mt-0.5 opacity-90" : undefined}>{children}</div></div>
      {action && <div className="max-w-full shrink-0">{action}</div>}
    </div>
  );
}
