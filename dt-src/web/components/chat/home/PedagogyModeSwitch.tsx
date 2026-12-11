"use client";

import { Brain, GraduationCap, Zap } from "lucide-react";
import { useTranslation } from "react-i18next";
import Tooltip from "@/shared/ui/Tooltip";
import { usePedagogyMode, type PedagogyMode } from "@/lib/closed-loop-events";

export function PedagogyModeSwitch({ compact = false }: { compact?: boolean }) {
  const { t } = useTranslation();
  const [mode, setMode] = usePedagogyMode();

  const items: Array<{
    id: PedagogyMode;
    label: string;
    desc: string;
    Icon: typeof Zap;
  }> = [
    {
      id: "auto",
      label: t("closedLoop.pedagogyAuto"),
      desc: t("closedLoop.pedagogyAutoDesc"),
      Icon: Brain,
    },
    {
      id: "direct",
      label: t("closedLoop.pedagogyDirect"),
      desc: t("closedLoop.pedagogyDirectDesc"),
      Icon: Zap,
    },
    {
      id: "coach",
      label: t("closedLoop.pedagogyCoach"),
      desc: t("closedLoop.pedagogyCoachDesc"),
      Icon: GraduationCap,
    },
  ];

  return (
    <div
      role="group"
      aria-label={t("closedLoop.cockpitTitle")}
      data-testid="pedagogy-mode-switch"
      className="inline-flex shrink-0 items-center rounded-full border border-[var(--border)] bg-secondary/70 p-0.5"
    >
      {items.map(({ id, label, desc, Icon }) => {
        const active = mode === id;
        return (
          <Tooltip key={id} label={label} description={desc} side="top">
            <button
              type="button"
              data-testid={`pedagogy-mode-${id}`}
              aria-pressed={active}
              onClick={() => void setMode(id)}
              className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full font-medium transition-colors ${
                compact ? "h-6 px-2 text-[11px]" : "h-7 px-2.5 text-[11.5px]"
              } ${
                active
                  ? "bg-[var(--card)] text-[var(--foreground)] shadow-xs ring-1 ring-[var(--border)]"
                  : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
              }`}
            >
              <Icon size={compact ? 11.5 : 12.5} aria-hidden="true" />
              <span>{label}</span>
            </button>
          </Tooltip>
        );
      })}
    </div>
  );
}
