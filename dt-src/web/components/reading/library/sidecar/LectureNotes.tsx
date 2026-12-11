"use client";

import { CheckCircle2, Clock, Layers, Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { formatClock, type SidecarNote, type SubtitleLine } from "./lecture-view";

interface LectureActions {
  onSeek: (seconds: number) => Promise<void>;
  onSave: (id: string, text: string, seconds: number, frameUrl?: string) => Promise<void>;
}

export function LectureNotes({ notes, cardBusyId, onSeek, onSave }: LectureActions & { notes: SidecarNote[]; cardBusyId: string | null }) {
  const { t } = useTranslation();
  return (
    <div className="space-y-2.5">
      {notes.length === 0 ? (
        <p className="text-xs text-[var(--muted-foreground)]">
          {t("No timestamped notes yet. Capture a blackboard frame or type a takeaway below.")}
        </p>
      ) : (
        notes.map((n) => (
          <div
            key={n.id}
            className="rounded-xl border border-border bg-[var(--card)] p-2.5 text-xs"
          >
            <div className="flex items-center justify-between gap-2">
              <button
                type="button"
                onClick={() => void onSeek(n.seconds)}
                className="inline-flex items-center gap-1 rounded bg-secondary px-1.5 py-0.5 font-mono text-[10.5px] font-medium text-[var(--primary)] hover:underline"
              >
                <Clock size={10} />
                {formatClock(n.seconds)}
              </button>
              {n.cardSaved ? (
                <span className="inline-flex items-center gap-1 text-[10.5px] text-[var(--success-foreground)]">
                  <CheckCircle2 size={11} />
                  {t("Saved to spaced review")}
                </span>
              ) : (
                <button
                  type="button"
                  disabled={cardBusyId === n.id}
                  onClick={() => void onSave(n.id, n.text, n.seconds, n.frameUrl)}
                  className="inline-flex items-center gap-1 rounded-md border border-primary/30 bg-primary/10 px-2 py-0.5 text-[10.5px] font-medium text-[var(--primary)] hover:bg-primary/15"
                >
                  <Sparkles size={10} />
                  <span>{t("To review card")}</span>
                </button>
              )}
            </div>
            {n.frameUrl && (
              /* eslint-disable-next-line @next/next/no-img-element */
              <img
                src={n.frameUrl}
                alt={t("Captured blackboard")}
                className="mt-1.5 max-h-28 w-full rounded-lg border border-border object-cover"
              />
            )}
            <div className="mt-1.5 whitespace-pre-wrap text-[var(--foreground)]">
              <InlineMathText text={n.text} />
            </div>
          </div>
        ))
      )}
    </div>
  );
}

export function LectureSubtitles({ subtitles, onSeek, onSave }: LectureActions & { subtitles: SubtitleLine[] }) {
  const { t } = useTranslation();
  return (
    <div className="space-y-1.5">
      {subtitles.length === 0 ? (
        <div className="space-y-2 rounded-xl border border-dashed border-border p-3 text-xs leading-relaxed text-[var(--muted-foreground)]">
          <p>
            {t(
              "Turn on CC / AI subtitles in the left player — played lines are collected passively here with clickable timestamps.",
            )}
          </p>
          <p>
            {t(
              "For MOOC or Cloud Drive lectures without captions, click Live ASR above to transcribe tab audio directly.",
            )}
          </p>
        </div>
      ) : (
        subtitles.map((line) => (
          <div
            key={line.id}
            className="flex items-start gap-2 rounded-lg border border-border/60 bg-[var(--card)] px-2.5 py-1.5 text-xs"
          >
            <button
              type="button"
              onClick={() => void onSeek(line.seconds)}
              className="mt-0.5 shrink-0 font-mono text-[10.5px] text-[var(--primary)] hover:underline"
            >
              {formatClock(line.seconds)}
            </button>
            <span className="min-w-0 flex-1 text-[var(--foreground)]">{line.text}</span>
            <button
              type="button"
              aria-label={t("Turn into flashcard")}
              onClick={() => void onSave(line.id, line.text, line.seconds)}
              className="shrink-0 rounded p-1 text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--primary)]"
            >
              <Layers size={11} />
            </button>
          </div>
        ))
      )}
    </div>
  );
}
