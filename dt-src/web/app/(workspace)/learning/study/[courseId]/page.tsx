"use client";

import dynamic from "next/dynamic";
import { useParams, useSearchParams } from "next/navigation";
import { useTranslation } from "react-i18next";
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
  const query = useSearchParams();
  return (
    <StudyWorkspace
      key={JSON.stringify([workspaceId, courseId])}
      workspaceId={workspaceId} courseId={courseId}
      startMode={query.get("mode") === "exam" ? "exam" : "reading"}
    />
  );
}
