"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import { useParams, useSearchParams } from "next/navigation";
import { Loader2 } from "lucide-react";
import NotebookConsole, {
  type NotebookConsoleInitialSection,
  type NotebookCourseScope,
} from "@/components/notebook/NotebookConsole";
import { useTranslation } from "react-i18next";
import { listCourses } from "@/lib/courses-api";
import { activeWorkspaceId, workspaceIdOf } from "@/lib/workspace-scope";
import { Button } from "@/shared/ui/Button";
import { EmptyState } from "@/shared/ui/EmptyState";

// `/notebooks` is the Notebooks console. The Question Bank — a separate
// feature that happens to share the word in its API path — lives at
// `/space/questions`.

type CourseState =
  | { status: "unscoped" }
  | { status: "loading" }
  | { status: "error" }
  | { status: "resolved"; course: NotebookCourseScope };

function NotebookRoute() {
  const search = useSearchParams();
  const courseId = search.get("course")?.trim() ?? "";
  const workspaceId = workspaceIdOf(search) ?? activeWorkspaceId();
  // A new visit must not render even one frame of the previous scope while
  // waiting for an effect to reset the list, selection or unfinished link.
  return (
    <NotebookVisit
      key={JSON.stringify([workspaceId, courseId])}
      courseId={courseId}
      workspaceId={workspaceId}
    />
  );
}

function NotebookVisit({ courseId, workspaceId }: { courseId: string; workspaceId: string }) {
  const { t } = useTranslation();
  const routeParams = useParams<{ notebookId?: string }>();
  const searchParams = useSearchParams();
  const requested = routeParams.notebookId?.trim() || null;
  const [scope, setScope] = useState<CourseState>(
    courseId ? { status: "loading" } : { status: "unscoped" },
  );
  const [scopeVersion, setScopeVersion] = useState(0);
  const reloadScope = useCallback(() => {
    setScope({ status: "loading" });
    setScopeVersion((version) => version + 1);
  }, []);

  useEffect(() => {
    if (!courseId) return;
    let cancelled = false;
    void listCourses({ force: scopeVersion > 0 })
      .then((courses) => {
        if (cancelled) return;
        const course = courses.find((item) => item.id === courseId);
        if (!course || workspaceId !== activeWorkspaceId()) {
          setScope({ status: "error" });
          return;
        }
        setScope({
          status: "resolved",
          course: {
            id: courseId,
            workspaceId,
            name: course.name,
            notebookIds: course.resources
              .filter((resource) => resource.kind === "notebook")
              .map((resource) => resource.ref_id),
          },
        });
      })
      .catch(() => {
        if (!cancelled) setScope({ status: "error" });
      });
    return () => {
      cancelled = true;
    };
  }, [courseId, workspaceId, scopeVersion]);

  if (scope.status === "loading") {
    return (
      <div role="status" aria-busy="true" className="flex h-full items-center justify-center gap-2 text-muted-foreground">
        <Loader2 className="size-5 animate-spin motion-reduce:animate-none" aria-hidden="true" />
        {t("Loading…")}
      </div>
    );
  }
  if (scope.status === "error") {
    return (
      <div role="alert">
        <EmptyState
          title={t("notebooks.courseLoadFailed")}
          action={<Button onClick={reloadScope}>{t("Retry")}</Button>}
        />
      </div>
    );
  }

  const rawTab = searchParams.get("tab")?.trim() ?? "";
  const recordParam = searchParams.get("record")?.trim() || null;
  const createParam = searchParams.get("create") === "1";
  const kcParam = searchParams.get("kc")?.trim() || null;

  let requestedTab: NotebookConsoleInitialSection;
  if (rawTab === "highlights" || rawTab === "cheatsheets" || rawTab === "annotations" || rawTab === "outcomes") {
    requestedTab = "cheatsheets";
  } else if (rawTab === "mistakes") {
    requestedTab = "mistakes";
  } else if (rawTab === "journal") {
    requestedTab = "journal";
  } else if (rawTab === "notebooks") {
    requestedTab = "notebooks";
  } else if (rawTab === "wiki") {
    requestedTab = "wiki";
  } else if (!requested && !recordParam && !createParam && !courseId) {
    requestedTab = "wiki";
  } else {
    requestedTab = "notebooks";
  }

  return (
    <NotebookConsole
      initialNotebookId={requested}
      initialRecordId={recordParam}
      startCreating={createParam}
      initialSection={requestedTab}
      initialKcId={kcParam}
      courseScope={scope.status === "resolved" ? scope.course : null}
      onScopeChanged={reloadScope}
    />
  );
}

export default function NotebookPage() {
  return (
    <Suspense
      fallback={
        <div className="flex h-full items-center justify-center">
          <Loader2 className="h-5 w-5 animate-spin motion-reduce:animate-none text-[var(--muted-foreground)]" />
        </div>
      }
    >
      <NotebookRoute />
    </Suspense>
  );
}
