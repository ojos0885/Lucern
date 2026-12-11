import i18n from "i18next";
import {
  completeBackgroundTask,
  registerBackgroundTask,
} from "@/lib/background-tasks";
import {
  generateAudioBrief,
  type AudioBriefResponse,
} from "@/lib/r83-batch4-api";
import { navigateTask } from "@/lib/workspace-scope";

type AudioBriefRequest = Parameters<typeof generateAudioBrief>[0];

const briefCache = new Map<string, AudioBriefResponse>();
const inFlight = new Map<string, Promise<AudioBriefResponse>>();
const activeModalKeys = new Set<string>();

export function audioBriefCacheKey(payload: Omit<AudioBriefRequest, "synthesize_audio">): string {
  const entryKey = payload.entry_ids?.length ? payload.entry_ids.join(",") : "";
  return [
    payload.mode,
    payload.material_id || "",
    payload.language || "zh",
    entryKey,
    payload.exam_date || "",
    payload.cram_only ? "1" : "0",
  ].join(":");
}

export function getCachedAudioBrief(
  payload: Omit<AudioBriefRequest, "synthesize_audio">,
): AudioBriefResponse | null {
  return briefCache.get(audioBriefCacheKey(payload)) ?? null;
}

export function markAudioBriefModalOpen(key: string, open: boolean): void {
  if (open) activeModalKeys.add(key);
  else activeModalKeys.delete(key);
}

export function startAudioBriefSynthesis(
  payload: Omit<AudioBriefRequest, "synthesize_audio">,
  options: {
    title: string;
    returnHref: string;
    onNavigate?: (href: string) => void;
  },
): Promise<AudioBriefResponse> {
  const key = audioBriefCacheKey(payload);
  const existing = inFlight.get(key);
  if (existing) return existing;

  const taskId = `audio:${key}`;
  const displayTitle =
    options.title.trim() ||
    i18n.t("audioPlayer.defaultTitle", { defaultValue: "3-Minute Audio Brief" });

  registerBackgroundTask({
    id: taskId,
    kind: "audio_brief",
    label: displayTitle,
    href: options.returnHref,
    startedAt: Date.now(),
    meta: { briefKey: key },
  });

  const handleNavigate = (href: string) => {
    if (options.onNavigate) {
      options.onNavigate(href);
    } else if (typeof window !== "undefined") {
      navigateTask(href, (target) => {
        window.location.assign(target);
      });
    }
  };

  const promise = generateAudioBrief({
    ...payload,
    synthesize_audio: true,
  })
    .then((res) => {
      const hasAudio = Boolean(res.audio_available && res.audio_url);
      if (hasAudio) {
        briefCache.set(key, res);
      }
      const viewing = activeModalKeys.has(key);
      if (!hasAudio) {
        completeBackgroundTask(taskId, {
          status: "error",
          label: res.title || displayTitle,
          href: options.returnHref,
          message: i18n.t("audioPlayer.synthFailedNotice", {
            title: res.title || displayTitle,
            defaultValue: 'Audio synthesis for "{{title}}" could not finish',
          }),
          actionLabel: i18n.t("studio.taskCompletedReturnBtn", {
            defaultValue: "Return to view",
          }),
          isViewing: viewing,
          onNavigate: handleNavigate,
        });
        return res;
      }
      completeBackgroundTask(taskId, {
        status: "completed",
        label: res.title || displayTitle,
        href: options.returnHref,
        message: i18n.t("studio.taskAudioBriefCompletedNotice", {
          title: res.title || displayTitle,
          defaultValue: '3-minute audio brief "{{title}}" is ready',
        }),
        actionLabel: i18n.t("studio.taskCompletedReturnBtn", {
          defaultValue: "Return to view",
        }),
        isViewing: viewing,
        onNavigate: handleNavigate,
      });
      return res;
    })
    .catch((err) => {
      const viewing = activeModalKeys.has(key);
      completeBackgroundTask(taskId, {
        status: "error",
        label: displayTitle,
        href: options.returnHref,
        message: i18n.t("audioPlayer.synthFailedNotice", {
          title: displayTitle,
          defaultValue: 'Audio synthesis for "{{title}}" could not finish',
        }),
        actionLabel: i18n.t("studio.taskCompletedReturnBtn", {
          defaultValue: "Return to view",
        }),
        isViewing: viewing,
        onNavigate: handleNavigate,
      });
      throw err;
    })
    .finally(() => {
      if (inFlight.get(key) === promise) {
        inFlight.delete(key);
      }
    });

  inFlight.set(key, promise);
  return promise;
}

export function resetAudioBriefTasksForTest(): void {
  briefCache.clear();
  inFlight.clear();
  activeModalKeys.clear();
}
