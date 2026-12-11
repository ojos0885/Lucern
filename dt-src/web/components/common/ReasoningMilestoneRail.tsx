"use client";

import type { ReasoningMilestone } from "@/lib/reasoning-milestones";

interface ReasoningMilestoneRailProps {
  milestones: ReasoningMilestone[];
  className?: string;
  onExpand?: () => void;
  expandLabel?: string;
}

function CompletedMilestoneIcon() {
  return (
    <svg
      width="15"
      height="15"
      viewBox="0 0 16 16"
      fill="none"
      aria-hidden="true"
      className="mt-[2px] shrink-0 text-muted-foreground/65"
    >
      <circle cx="8" cy="8" r="6.25" stroke="currentColor" strokeWidth="1.25" />
      <path
        d="M5.4 8.2L7.15 9.95L10.7 6.35"
        stroke="currentColor"
        strokeWidth="1.3"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

function ActiveMilestoneIcon() {
  return (
    <svg
      width="15"
      height="15"
      viewBox="0 0 16 16"
      fill="none"
      aria-hidden="true"
      className="mt-[2px] shrink-0 text-foreground/80"
    >
      <circle cx="5.4" cy="5.4" r="1.55" fill="currentColor" className="dt-checklist__dot dt-checklist__dot--1" />
      <circle cx="10.6" cy="5.4" r="1.55" fill="currentColor" className="dt-checklist__dot dt-checklist__dot--2" />
      <circle cx="5.4" cy="10.6" r="1.55" fill="currentColor" className="dt-checklist__dot dt-checklist__dot--3" />
      <circle cx="10.6" cy="10.6" r="1.55" fill="currentColor" className="dt-checklist__dot dt-checklist__dot--4" />
    </svg>
  );
}

/**
 * Minimalist reasoning progress checklist:
 *  - Completed milestones: thin circled checkmark + muted ink
 *  - Current active milestone: gently pulsing 2x2 dot matrix + high-contrast ink
 */
export default function ReasoningMilestoneRail({
  milestones,
  className = "",
  onExpand,
  expandLabel,
}: ReasoningMilestoneRailProps) {
  if (milestones.length === 0) return null;

  const list = (
    <ul
      data-testid="reasoning-milestone-rail"
      className={`m-0 list-none space-y-2 p-0 ${className}`}
    >
      {milestones.map((item) => {
        const active = item.status === "in_progress";
        return (
          <li
            key={item.id}
            data-milestone-status={item.status}
            data-milestone-kind={item.kind ?? "think"}
            className="flex items-start gap-2.5 text-[12.5px] leading-[1.45]"
          >
            {active ? <ActiveMilestoneIcon /> : <CompletedMilestoneIcon />}
            <span
              className={
                active
                  ? "min-w-0 flex-1 font-medium text-[var(--foreground)]"
                  : "min-w-0 flex-1 font-normal text-muted-foreground/80"
              }
            >
              {item.label}
            </span>
            {item.durationLabel && (
              <span
                data-testid="milestone-duration-badge"
                className="shrink-0 font-mono text-[10.5px] tabular-nums text-muted-foreground/60"
              >
                {item.durationLabel}
              </span>
            )}
          </li>
        );
      })}
    </ul>
  );

  if (!onExpand) return list;

  return (
    <div
      onClick={onExpand}
      data-expand-label={expandLabel}
      className="block w-full cursor-pointer rounded-lg text-left transition hover:bg-muted/35"
    >
      {list}
    </div>
  );
}
