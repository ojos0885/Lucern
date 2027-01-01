"use client";

import { useState } from "react";
import {
  Camera,
  Clock,
  Crop,
  MessageSquare,
  Pin,
  PinOff,
  Sparkles,
  Trash2,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { apiUrl } from "@/lib/api";
import { InlineMathText } from "@/shared/ui/InlineMathText";

export interface TimelineKeyframeItem {
  id: string;
  timestamp: number;
  time_label: string;
  locator: number;
  caption: string;
  kind: string;
  sharpness: number;
  image_url: string | null;
  full_image_url?: string | null;
  pinned?: boolean;
  archived?: boolean;
  card_linked?: boolean;
  ocr_text?: string;
  revisited_timestamps?: number[];
}

export interface LectureTimelineViewProps {
  keyframes: TimelineKeyframeItem[];
  autoBoardEnabled: boolean;
  autoOcrPinnedEnabled: boolean;
  onToggleAutoBoard: (enabled: boolean) => void;
  onToggleAutoOcrPinned: (enabled: boolean) => void;
  onSeek: (seconds: number) => Promise<void>;
  onTogglePin: (item: TimelineKeyframeItem) => Promise<void>;
  onDeleteFrame: (item: TimelineKeyframeItem) => Promise<void>;
  onSaveCaption: (item: TimelineKeyframeItem, caption: string) => Promise<void>;
  onAskFrame: (item: TimelineKeyframeItem) => void;
  onCropFrame: (item: TimelineKeyframeItem) => void;
  onBatchOcrFrames: (items: TimelineKeyframeItem[]) => Promise<void>;
  batchOcrBusy?: boolean;
}

function formatSec(sec: number): string {
  const s = Math.max(0, Math.floor(sec || 0));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
}

/**
 * ADR-VID-200 V2-P2 §4.2 & D-VID-3: Editable auto-board & timeline view.
 *
 * Strictly enforces 0-Token default: automatic board capture NEVER spends Vision tokens
 * unless the user clicks Ask/OCR or explicitly opts into the default-OFF pinned auto-OCR toggle.
 */
export function LectureTimelineView({
  keyframes,
  autoBoardEnabled,
  autoOcrPinnedEnabled,
  onToggleAutoBoard,
  onToggleAutoOcrPinned,
  onSeek,
  onTogglePin,
  onDeleteFrame,
  onSaveCaption,
  onAskFrame,
  onCropFrame,
  onBatchOcrFrames,
  batchOcrBusy = false,
}: LectureTimelineViewProps) {
  const { t } = useTranslation();
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draftCaption, setDraftCaption] = useState("");
  const [pinnedOnly, setPinnedOnly] = useState(false);

  const visibleFrames = pinnedOnly ? keyframes.filter((k) => k.pinned) : keyframes;
  const unOcredTargets = visibleFrames.filter((k) => !k.ocr_text && (k.full_image_url || k.image_url));
  const estSeconds = Math.max(2, unOcredTargets.length * 3);

  return (
    <div data-testid="lecture-timeline-view" className="space-y-3 text-xs">
      {/* D-VID-3 Control Strip: Auto-Board ON/Paused + Default-OFF Opt-in Auto-OCR */}
      <div className="space-y-2 rounded-xl border border-[var(--border)] bg-[var(--card)] p-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <label className="inline-flex cursor-pointer items-center gap-1.5 font-medium text-[var(--foreground)]">
            <input
              type="checkbox"
              data-testid="timeline-auto-board-toggle"
              checked={autoBoardEnabled}
              onChange={(e) => onToggleAutoBoard(e.target.checked)}
            />
            <span>{t("Auto-capture board flips (0-token)")}</span>
          </label>
          <label className="inline-flex cursor-pointer items-center gap-1.5 text-[11px] text-[var(--muted-foreground)]">
            <input
              type="checkbox"
              checked={pinnedOnly}
              onChange={(e) => setPinnedOnly(e.target.checked)}
            />
            <span>{t("Pinned only")}</span>
          </label>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border)] pt-2">
          <label className="inline-flex cursor-pointer items-center gap-1.5 text-[11px] text-[var(--muted-foreground)]">
            <input
              type="checkbox"
              data-testid="timeline-optin-auto-ocr-toggle"
              checked={autoOcrPinnedEnabled}
              onChange={(e) => onToggleAutoOcrPinned(e.target.checked)}
            />
            <span>{t("Auto-OCR pinned frames (uses Vision tokens)")}</span>
          </label>

          {unOcredTargets.length > 0 && (
            <button
              type="button"
              data-testid="timeline-batch-ocr-btn"
              disabled={batchOcrBusy}
              onClick={() => void onBatchOcrFrames(unOcredTargets)}
              className="inline-flex items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2 py-1 text-[10.5px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)] disabled:opacity-45"
            >
              <Sparkles className="size-3 text-[var(--primary)]" aria-hidden="true" />
              <span>
                {t("OCR {{count}} frames (~{{sec}}s)", {
                  count: unOcredTargets.length,
                  sec: estSeconds,
                })}
              </span>
            </button>
          )}
        </div>
      </div>

      {visibleFrames.length === 0 ? (
        <div className="rounded-xl border border-dashed border-[var(--border)] p-4 text-center text-[var(--muted-foreground)]">
          <Camera className="mx-auto mb-1.5 size-5 opacity-60" aria-hidden="true" />
          <p>
            {t("Board snapshots appear automatically as slides change, or press Alt+S anytime.")}
          </p>
        </div>
      ) : (
        <div className="space-y-2.5">
          {visibleFrames.map((item) => {
            const imgSrc = item.image_url ? apiUrl(item.image_url) : "";
            const isEditing = editingId === item.id;
            return (
              <article
                key={item.id}
                data-testid={`timeline-board-${item.id}`}
                className="space-y-2 rounded-xl border border-[var(--border)] bg-[var(--card)] p-2.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => void onSeek(item.timestamp)}
                      className="inline-flex items-center gap-1 rounded bg-[var(--muted)] px-1.5 py-0.5 font-mono text-[10.5px] font-medium tabular-nums text-[var(--primary)] hover:underline"
                    >
                      <Clock className="size-2.5" aria-hidden="true" />
                      <span>{item.time_label}</span>
                    </button>
                    {(item.revisited_timestamps ?? []).slice(0, 3).map((rt) => (
                      <button
                        key={rt}
                        type="button"
                        onClick={() => void onSeek(rt)}
                        className="rounded border border-[var(--border)] px-1.5 py-0.5 font-mono text-[10px] tabular-nums text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                      >
                        ↺ {formatSec(rt)}
                      </button>
                    ))}
                  </div>
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      aria-label={item.pinned ? t("Unpin board") : t("Pin board")}
                      onClick={() => void onTogglePin(item)}
                      className="rounded p-1 text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
                    >
                      {item.pinned ? (
                        <PinOff className="size-3.5 text-[var(--primary)]" aria-hidden="true" />
                      ) : (
                        <Pin className="size-3.5" aria-hidden="true" />
                      )}
                    </button>
                    <button
                      type="button"
                      aria-label={t("Crop blackboard region")}
                      onClick={() => onCropFrame(item)}
                      className="rounded p-1 text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
                    >
                      <Crop className="size-3.5" aria-hidden="true" />
                    </button>
                    <button
                      type="button"
                      aria-label={t("Ask board")}
                      onClick={() => onAskFrame(item)}
                      className="rounded p-1 text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--primary)]"
                    >
                      <MessageSquare className="size-3.5" aria-hidden="true" />
                    </button>
                    <button
                      type="button"
                      aria-label={t("Delete board frame")}
                      onClick={() => void onDeleteFrame(item)}
                      className="rounded p-1 text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--destructive)]"
                    >
                      <Trash2 className="size-3.5" aria-hidden="true" />
                    </button>
                  </div>
                </div>

                {imgSrc && (
                  /* eslint-disable-next-line @next/next/no-img-element */
                  <img
                    src={imgSrc}
                    alt={item.caption || item.time_label}
                    loading="lazy"
                    className="max-h-36 w-full rounded-lg border border-[var(--border)] object-cover"
                  />
                )}

                {isEditing ? (
                  <div className="flex items-center gap-1.5">
                    <input
                      aria-label={t("Click to add board caption…")}
                      type="text"
                      value={draftCaption}
                      onChange={(e) => setDraftCaption(e.target.value)}
                      className="h-7 min-w-0 flex-1 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 text-xs text-[var(--foreground)]"
                    />
                    <button
                      type="button"
                      onClick={() => {
                        void onSaveCaption(item, draftCaption);
                        setEditingId(null);
                      }}
                      className="rounded-md bg-[var(--primary)] px-2 py-1 text-[11px] font-medium text-[var(--primary-foreground)]"
                    >
                      {t("Save")}
                    </button>
                  </div>
                ) : (
                  <button
                    type="button"
                    onClick={() => {
                      setEditingId(item.id);
                      setDraftCaption(item.caption || "");
                    }}
                    className="block w-full text-left text-[11.5px] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                  >
                    {item.caption ? (
                      <InlineMathText text={item.caption} inlineDisplayMath />
                    ) : (
                      t("Click to add board caption…")
                    )}
                  </button>
                )}

                {item.ocr_text && (
                  <div className="rounded-md bg-[var(--muted)] px-2 py-1 text-[10.5px] leading-relaxed text-[var(--foreground)]">
                    <InlineMathText text={item.ocr_text} />
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
