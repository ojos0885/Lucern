"use client";

import { useParams, useSearchParams } from "next/navigation";

import { MasteryStudy } from "@/components/space/learning/MasteryStudy";
import { normalizeMasteryMode } from "@/lib/mastery-mode";

export default function MasteryStudyPage() {
  const params = useParams<{ pathId: string }>();
  const search = useSearchParams();
  const courseId = search.get("course")?.trim() ?? "";
  // Only consulted when this route opens a *new* conversation; an existing
  // one carries the kind it was opened with.
  const requestedMode = normalizeMasteryMode(search.get("mode"));
  const initialKcId = search.get("kc")?.trim() ?? "";
  const rawStage = search.get("stage")?.trim().toLowerCase() ?? "";
  const initialStage =
    rawStage === "learn"
      ? "learn"
      : rawStage === "practice" || rawStage === "review"
        ? "practice"
        : undefined;
  const directorSessionId = search.get("director")?.trim() ?? "";
  const directorItemId = search.get("item")?.trim() ?? "";
  const bossId = search.get("boss")?.trim() ?? "";
  const step0 = search.get("step0")?.trim() ?? "";

  return (
    <MasteryStudy
      pathId={String(params.pathId || "")}
      courseId={courseId}
      requestedMode={requestedMode}
      initialKcId={initialKcId || undefined}
      initialStage={initialStage}
      directorSessionId={directorSessionId || undefined}
      directorItemId={directorItemId || undefined}
      bossId={bossId || undefined}
      step0={step0 || undefined}
    />
  );
}
