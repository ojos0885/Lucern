"use client";

import dynamic from "next/dynamic";
import { useParams, useSearchParams } from "next/navigation";
import { useTranslation } from "react-i18next";
import { useRecoveryPrincipal } from "@/hooks/useRecoveryPrincipal";
import { useActiveWorkspaceId } from "@/hooks/useActiveWorkspaceId";

function Opening() {
  const { t } = useTranslation();
  return <p role="status" className="p-6 text-sm text-muted-foreground">{t("Loading course")}</p>;
}

const StudyWorkspace = dynamic(() => import("@/features/course-study/StudyWorkspace"), {
  ssr: false, loading: Opening,
});

export default function CourseStudyPage() {
  const { courseId } = useParams<{ courseId: string }>();
  const workspaceId = useActiveWorkspaceId();
  const owner = useRecoveryPrincipal();
  const query = useSearchParams();
  const resume = query.get("resume") ?? "";
  const rawMode = query.get("mode");
  const startMode = rawMode === "exam" ? "exam" : rawMode === "playbook" ? "playbook" : "reading";
  return (
    <StudyWorkspace
      key={JSON.stringify([owner, workspaceId, courseId, resume])}
      resume={/^[a-zA-Z0-9_.-]{1,120}$/.test(resume) ? resume : undefined}
      workspaceId={workspaceId} courseId={courseId}
      startMode={startMode}
    />
  );
}
