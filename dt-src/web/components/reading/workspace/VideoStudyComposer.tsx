"use client";
import { ArrowUp, Camera, ImagePlus, MessageSquareQuote, Square, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useChatStateAdapter } from "@/features/chat/ChatStateAdapter";
import { useVideoLearningText } from "@/hooks/useVideoLearningText";
import { setReadingViewport } from "@/lib/reading-turn-state";
import {
  readImageFileAsFreezeFrame,
  VIDEO_FREEZE_FRAME_EVENT,
  type VideoFreezeFrameAttachment,
} from "@/lib/video-frame-capture";
import { subscribeVisualizePrompt } from "@/lib/visual-artifact-bridge";

export function VideoStudyComposer({
  linked,
  clear,
  prefill,
  selection,
  onRemoveSelection,
}: {
  linked: string[];
  clear: () => void;
  prefill?: React.MutableRefObject<((s: string) => void) | null>;
  selection?: { quote: string; locator: number } | null;
  onRemoveSelection?: () => void;
}) {
  const { state, sendMessage, cancelStreamingTurn } = useChatStateAdapter();
  const text = useVideoLearningText();
  const [draft, setDraft] = useState("");
  const [frame, setFrame] = useState<VideoFreezeFrameAttachment | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const field = useRef<HTMLTextAreaElement>(null);
  const imageInput = useRef<HTMLInputElement>(null);
  const prefillRef = prefill;

  async function attachImageFile(file: Blob | null | undefined) {
    if (!file) return;
    const attached = await readImageFileAsFreezeFrame(file, "");
    if (attached) {
      setFrame(attached);
      field.current?.focus();
    }
  }

  function handlePaste(e: React.ClipboardEvent<HTMLFormElement | HTMLTextAreaElement>) {
    const items = e.clipboardData?.items;
    if (items) {
      for (let i = 0; i < items.length; i += 1) {
        const item = items[i];
        if (item.type?.startsWith("image/")) {
          const blob = item.getAsFile();
          if (blob) {
            e.preventDefault();
            void attachImageFile(blob);
            return;
          }
        }
      }
    }
    const files = e.clipboardData?.files;
    if (files && files.length > 0) {
      const imageFile = Array.from(files).find((f) => f.type?.startsWith("image/"));
      if (imageFile) {
        e.preventDefault();
        void attachImageFile(imageFile);
      }
    }
  }

  function handleDrop(e: React.DragEvent<HTMLFormElement>) {
    e.preventDefault();
    setDragOver(false);
    const files = e.dataTransfer?.files;
    if (!files || files.length === 0) return;
    const imageFile = Array.from(files).find((f) => f.type?.startsWith("image/"));
    if (imageFile) void attachImageFile(imageFile);
  }

  useEffect(() => {
    if (!prefillRef) return;
    prefillRef.current = (value) => {
      setDraft(value);
      field.current?.focus();
    };
    return () => {
      prefillRef.current = null;
    };
  }, [prefillRef]);

  useEffect(
    () =>
      subscribeVisualizePrompt((formatted) => {
        setDraft(formatted);
        field.current?.focus();
      }),
    [],
  );

  useEffect(() => {
    const onFreezeFrame = (event: Event) => {
      const captured = (event as CustomEvent<VideoFreezeFrameAttachment>).detail;
      if (!captured?.base64) return;
      setFrame(captured);
      field.current?.focus();
    };
    window.addEventListener(VIDEO_FREEZE_FRAME_EVENT, onFreezeFrame);
    return () => window.removeEventListener(VIDEO_FREEZE_FRAME_EVENT, onFreezeFrame);
  }, []);

  const canSend = Boolean(draft.trim() || frame);

  function submit() {
    if (!canSend || state.isStreaming) return;
    if (selection) {
      setReadingViewport({
        locator: selection.locator,
        selection: selection.quote,
      });
    }
    const content = draft.trim() || (frame ? text("ask_frame_default_prompt") : "");
    const attachments = frame
      ? [
          {
            type: "image",
            filename: frame.filename,
            base64: frame.base64,
            mime_type: frame.mimeType,
          },
        ]
      : undefined;
    void sendMessage(content, attachments, undefined, undefined, linked);
    setDraft("");
    setFrame(null);
    clear();
    window.setTimeout(() => setReadingViewport({ selection: "" }), 0);
  }

  const frameLabel =
    frame && frame.timeLabel && frame.timeLabel !== "board"
      ? text("freeze_frame_attached", { time: frame.timeLabel })
      : text("freeze_frame_pasted");

  return (
    <form
      data-video-composer
      className={`m-3 flex flex-col gap-2 rounded-xl border bg-[var(--card)] p-2 transition-colors ${
        dragOver ? "border-primary ring-2 ring-primary/25" : "border-[var(--border)]"
      }`}
      onPaste={handlePaste}
      onDragOver={(e) => {
        if (Array.from(e.dataTransfer?.types || []).includes("Files")) {
          e.preventDefault();
          if (!dragOver) setDragOver(true);
        }
      }}
      onDragLeave={() => setDragOver(false)}
      onDrop={handleDrop}
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      {dragOver && (
        <div className="rounded-lg border border-dashed border-primary/50 bg-primary/5 px-2.5 py-1.5 text-center text-xs text-[var(--primary)]">
          {text("drop_frame_hint")}
        </div>
      )}
      {(frame || selection) && (
        <div className="flex flex-col gap-1.5 border-b border-border/60 px-1.5 pb-2 pt-0.5">
          {frame && (
            <div
              data-testid="video-freeze-frame-chip"
              className="flex items-center gap-2.5 rounded-lg border border-primary/25 bg-primary/5 p-1.5"
            >
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={frame.previewUrl}
                alt={frameLabel}
                className="h-9 w-16 shrink-0 rounded object-cover ring-1 ring-border/60"
              />
              <div className="min-w-0 flex-1">
                <p className="inline-flex items-center gap-1 text-xs font-medium text-[var(--primary)]">
                  <Camera size={12} aria-hidden="true" />
                  <span className="truncate">{frameLabel}</span>
                </p>
              </div>
              <button
                type="button"
                aria-label={text("freeze_frame_remove")}
                onClick={() => setFrame(null)}
                className="rounded-md p-1 text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
              >
                <X size={13} />
              </button>
            </div>
          )}
          {selection && (
            <div
              data-testid="video-quoted-segment"
              className="flex items-start gap-2 rounded-lg bg-muted/55 px-2.5 py-1.5 text-xs"
            >
              <MessageSquareQuote
                size={13}
                className="mt-0.5 shrink-0 text-[var(--primary)]"
                aria-hidden="true"
              />
              <p className="line-clamp-2 min-w-0 flex-1 leading-relaxed text-[var(--muted-foreground)]">
                {selection.quote}
              </p>
              <button
                type="button"
                aria-label={text("clear_quoted_segment")}
                onClick={() => {
                  onRemoveSelection?.();
                  setReadingViewport({ selection: "" });
                }}
                className="rounded-md p-0.5 text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
              >
                <X size={12} />
              </button>
            </div>
          )}
        </div>
      )}

      <div className="flex items-end gap-1.5">
        <input
          ref={imageInput}
          type="file"
          accept="image/*"
          className="hidden"
          aria-label={text("paste_or_upload_frame")}
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file) void attachImageFile(file);
            e.target.value = "";
          }}
        />
        <button
          type="button"
          data-testid="video-composer-upload-frame-btn"
          aria-label={text("paste_or_upload_frame")}
          disabled={state.isStreaming}
          onClick={() => imageInput.current?.click()}
          className="grid size-10 shrink-0 place-items-center rounded-lg border border-transparent text-[var(--muted-foreground)] transition-colors hover:border-[var(--border)] hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:opacity-40"
        >
          <ImagePlus size={16} aria-hidden="true" />
        </button>
        <textarea
          ref={field}
          rows={2}
          className="min-w-0 flex-1 resize-none bg-transparent p-2 text-sm leading-6 outline-none"
          aria-label={text("ask_video")}
          placeholder={frame ? text("ask_frame_placeholder") : text("ask_video")}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              submit();
            }
          }}
        />
        {state.isStreaming ? (
          <button
            key="stop"
            type="button"
            className="grid size-11 shrink-0 place-items-center rounded-lg bg-muted"
            aria-label={text("stop_answer")}
            onClick={(event) => {
              event.preventDefault();
              void cancelStreamingTurn();
            }}
          >
            <Square size={14} />
          </button>
        ) : (
          <button
            key="send"
            type="submit"
            disabled={!canSend}
            className="grid size-11 shrink-0 place-items-center rounded-lg bg-primary text-primary-foreground disabled:opacity-40"
            aria-label={text("send_answer")}
          >
            <ArrowUp size={17} />
          </button>
        )}
      </div>
    </form>
  );
}
