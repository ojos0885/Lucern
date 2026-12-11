import type { components } from "@/contracts/generated/api";
import { apiFetch, apiUrl } from "@/lib/api";
import { withClientCache } from "@/lib/client-cache";
import { browserStorage } from "@/shared/storage";

export type ContinueLearningResponse =
  components["schemas"]["ContinueLearningResponse"];
export type ContinueLearningResume = NonNullable<
  ContinueLearningResponse["resume"]
>;
export type ContinueLearningProgress = NonNullable<
  ContinueLearningResume["progress"]
>;

export const CONTINUE_DISMISS_KEY = "dt:continue-learning:dismissed";

export function continueCacheKey(owner: string): string {
  return `navigation:continue-learning:${owner}`;
}

export async function fetchContinueLearning(
  owner: string,
): Promise<ContinueLearningResponse> {
  return withClientCache(
    continueCacheKey(owner),
    async () => {
      const response = await apiFetch(
        apiUrl("/api/dashboard/continue-learning"),
        { cache: "no-store", signal: AbortSignal.timeout(10000) },
      );
      if (!response.ok) throw new Error("Resume request failed");
      return (await response.json()) as ContinueLearningResponse;
    },
    { ttlMs: 15000 },
  );
}

/** Format seconds into padded `MM:SS` (`01:04`, `00:00`) or `H:MM:SS`. */
export function formatResumeSeconds(seconds: number): string {
  const total = Math.max(0, Math.floor(Number(seconds) || 0));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  const mm = String(minutes).padStart(2, "0");
  const ss = String(secs).padStart(2, "0");
  return hours > 0 ? `${hours}:${mm}:${ss}` : `${mm}:${ss}`;
}

/** Unique signature differentiating saved timestamps inside the same subtitle segment. */
export function continueSignature(data: ContinueLearningResponse): string {
  const resume = data.resume;
  if (!resume) return `none:${data.session?.session_id ?? ""}`;
  const progress = resume.progress;
  const progressPart = progress
    ? progress.kind === "time"
      ? `t:${Math.floor(progress.seconds)}:${progress.duration_seconds ?? ""}`
      : progress.kind === "page"
        ? `p:${progress.page}:${progress.total_pages}`
        : `u:${progress.unit}:${progress.locator}:${progress.total_units}`
    : `raw:${resume.saved_at ?? ""}:${resume.material.page}`;
  return [
    resume.material.material_id,
    progressPart,
    resume.saved_at ?? "",
    data.session?.session_id ?? "",
  ].join(":");
}

export function isContinueDismissed(data: ContinueLearningResponse): boolean {
  if (!data.resume) return false;
  try {
    const stored = JSON.parse(
      browserStorage.readRaw("local", CONTINUE_DISMISS_KEY) || "null",
    );
    return (
      stored?.sig === continueSignature(data) &&
      typeof stored.at === "number" &&
      Date.now() - stored.at < 86_400_000
    );
  } catch {
    return false;
  }
}

export function clearContinueDismissed(): void {
  browserStorage.writeRaw("local", CONTINUE_DISMISS_KEY, "null");
}

export function continueResumeHref(resume: ContinueLearningResume): string {
  if (!resume.workspace_id) return "/learning/reading/materials";
  const base = `/learning/reading/${encodeURIComponent(resume.workspace_id)}`;
  const params = new URLSearchParams();
  params.set("material", resume.material.material_id);
  const isPdf =
    resume.progress?.kind === "page" ||
    (resume.progress === undefined &&
      (resume.material.render_mode === "pdf" || !resume.material.render_mode) &&
      resume.saved_at != null);
  if (isPdf) {
    const page =
      resume.progress?.kind === "page"
        ? resume.progress.page
        : resume.material.page;
    if (page > 0) params.set("unit", String(page));
  }
  return `${base}?${params.toString()}`;
}

export function continueActionLabelKey(resume: ContinueLearningResume): string {
  if (resume.saved_at == null && resume.progress == null) {
    return "Start learning";
  }
  return "Continue learning";
}

export function continueProgressLabel(
  resume: ContinueLearningResume,
  t: (key: string, values?: Record<string, unknown>) => string,
): string {
  const progress = resume.progress;
  if (progress?.kind === "time") {
    const current = formatResumeSeconds(progress.seconds);
    const total =
      progress.duration_seconds != null && progress.duration_seconds > 0
        ? formatResumeSeconds(progress.duration_seconds)
        : "";
    return total ? `${current} / ${total}` : current;
  }
  if (progress?.kind === "page") {
    return progress.total_pages > 0
      ? t("Page {{page}} of {{total}}", {
          page: progress.page,
          total: progress.total_pages,
        })
      : t("Page {{page}}", { page: progress.page });
  }
  if (progress?.kind === "unit") {
    const unitLabel = t(
      progress.unit === "chapter"
        ? "Chapter"
        : progress.unit === "slide"
          ? "Slide"
          : "Section",
    );
    return progress.total_units > 0
      ? t("{{unit}} {{n}} / {{total}}", {
          unit: unitLabel,
          n: progress.locator,
          total: progress.total_units,
        })
      : t("{{unit}} {{locator}}", {
          unit: unitLabel,
          locator: progress.locator,
        });
  }
  // B02 rule: `progress: null` omits unit/time anchor; only legacy cached responses
  // lacking the `progress` key altogether (`undefined`) fall back on known PDFs.
  if (
    progress === undefined &&
    resume.saved_at != null &&
    (resume.material.render_mode === "pdf" || !resume.material.render_mode)
  ) {
    return resume.material.total_pages > 0
      ? t("Page {{page}} of {{total}}", {
          page: resume.material.page,
          total: resume.material.total_pages,
        })
      : t("Page {{page}}", { page: resume.material.page });
  }
  return "";
}
