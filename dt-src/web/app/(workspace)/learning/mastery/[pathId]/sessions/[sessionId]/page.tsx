"use client";

import { useParams, useSearchParams } from "next/navigation";

import { MasteryStudy } from "@/components/space/learning/MasteryStudy";

export default function MasteryStudySessionPage() {
  const params = useParams<{ pathId: string; sessionId: string }>();
  const searchParams = useSearchParams();
  const courseId = searchParams.get("course")?.trim() ?? "";
  const initialKcId = searchParams.get("kc")?.trim() ?? "";
  const rawStage = searchParams.get("stage")?.trim().toLowerCase() ?? "";
  const initialStage =
    rawStage === "learn"
      ? "learn"
      : rawStage === "practice" || rawStage === "review"
        ? "practice"
        : undefined;
  const directorSessionId = searchParams.get("director")?.trim() ?? "";
  const directorItemId = searchParams.get("item")?.trim() ?? "";
  const bossId = searchParams.get("boss")?.trim() ?? "";
  const step0 = searchParams.get("step0")?.trim() ?? "";

  return (
    <MasteryStudy
      pathId={String(params.pathId || "")}
      routeSessionId={String(params.sessionId || "")}
      courseId={courseId}
      initialKcId={initialKcId || undefined}
      initialStage={initialStage}
      directorSessionId={directorSessionId || undefined}
      directorItemId={directorItemId || undefined}
      bossId={bossId || undefined}
      step0={step0 || undefined}
    />
  );
}
