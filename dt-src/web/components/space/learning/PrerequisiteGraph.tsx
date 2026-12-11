"use client";

import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useTeachingTimeline } from "@/components/visualize/useTeachingTimeline";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import type { MapKnowledgePoint, MasteryMap } from "@/lib/learning-api";

export function PrerequisiteGraph({ point, map }: { point: MapKnowledgePoint; map: MasteryMap }) {
  const { t } = useTranslation();
  const chart = useRef<HTMLUListElement>(null);
  const [traced, setTraced] = useState(false);
  const { play } = useTeachingTimeline();
  const ids = new Set(point.prerequisite_ids);
  const prerequisites = map.modules.flatMap(module => module.knowledge_points).filter(p => ids.has(p.id));
  if (!prerequisites.length) return null;

  function trace() {
    const edges = chart.current?.querySelectorAll<SVGPathElement>("[data-prerequisite-edge]");
    if (!edges?.length) return;
    setTraced(false);
    const stagger = Math.min(120, 800 / Math.max(1, edges.length - 1));
    play(Array.from(edges, (target, index) => ({
      target,
      keyframes: [{ strokeDashoffset: "1", opacity: 1 }, { strokeDashoffset: "0", opacity: 1 }],
      timing: { duration: 450, delay: index * stagger, easing: "ease-in-out", fill: "both" },
    })), () => setTraced(true));
  }

  return (
    <figure className="my-2 px-2.5">
      <figcaption className="flex flex-wrap items-center justify-between gap-2 text-sm">
        {t("Prerequisites")}
        <button type="button" onClick={trace} className="rounded px-2 py-1 text-xs text-primary hover:underline">
          {t("Trace prerequisites")}
        </button>
      </figcaption>
      <ul ref={chart} aria-label={t("Prerequisites")} className="mt-1 space-y-1 text-sm">
        {prerequisites.map(source => (
          <li key={source.id} className="grid grid-cols-[1fr_3rem_1fr] items-center gap-2">
            <span className="break-words">
              <InlineMathText text={source.name} inlineDisplayMath />
            </span>
            <svg aria-hidden="true" viewBox="0 0 48 16" fill="none" className="w-full">
              <path d="M2 8H44m-6-5 6 5-6 5" stroke="currentColor" strokeWidth={traced ? 2 : 1} className={traced ? "text-primary" : "text-muted-foreground"} />
              <path data-prerequisite-edge d="M2 8H44m-6-5 6 5-6 5" pathLength="1" strokeDasharray="1" opacity="0" strokeWidth="2" stroke="currentColor" className="text-primary" />
            </svg>
            <span className="break-words">
              <InlineMathText text={point.name} inlineDisplayMath />
            </span>
          </li>
        ))}
      </ul>
    </figure>
  );
}
