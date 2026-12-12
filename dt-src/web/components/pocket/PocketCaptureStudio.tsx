"use client";

import { Suspense, useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { apiRequest } from "@/shared/api/typed-client";
import { useSearchParams } from "next/navigation";
import { useAuthStatus } from "@/hooks/useAuthStatus";
import { AUTH_STATUS_UPDATED_EVENT, cachedAuthStatusSnapshot } from "@/lib/auth";
import { activeWorkspaceId, workspaceIdOf } from "@/lib/workspace-scope";
import {
  enqueuePocketReview,
  flushPocketQueue,
  pocketPartition,
  PocketQueueFull,
  readPocketQueue,
  type OfflineRevlogEntry,
  type PocketQueue,
  type PocketScope,
} from "@/lib/pocket-review-queue";
import { createPocketCapture, uploadSyncBlob } from "@/lib/deterministic-sync";
import {
  getPracticeQueue,
  getPracticeReference,
  type PracticeQuestion,
  type PracticeReference,
} from "@/lib/practice-api";
import { randomUuid } from "@/lib/random-uuid";

export { POCKET_OFFLINE_REVLOG_KEY, type OfflineRevlogEntry } from "@/lib/pocket-review-queue";

type PocketMode = "capture" | "flashcards";
type PocketGrade = "again" | "hard" | "good" | "easy";

const SHA256_K = [
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
  0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
  0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
  0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
  0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
  0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
];

function rotr(value: number, bits: number): number {
  return (value >>> bits) | (value << (32 - bits));
}

function sha256BytesFallback(bytes: Uint8Array): string {
  const bitLen = bytes.length * 8;
  const paddedLen = Math.ceil((bytes.length + 9) / 64) * 64;
  const padded = new Uint8Array(paddedLen);
  padded.set(bytes);
  padded[bytes.length] = 0x80;
  const view = new DataView(padded.buffer);
  view.setUint32(paddedLen - 8, Math.floor(bitLen / 0x100000000), false);
  view.setUint32(paddedLen - 4, bitLen >>> 0, false);

  const h = [
    0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
    0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
  ];
  const w = new Uint32Array(64);

  for (let offset = 0; offset < paddedLen; offset += 64) {
    for (let i = 0; i < 16; i++) {
      w[i] = view.getUint32(offset + i * 4, false);
    }
    for (let i = 16; i < 64; i++) {
      const s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >>> 3);
      const s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >>> 10);
      w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
    }
    let [a, b, c, d, e, f, g, hh] = h;
    for (let i = 0; i < 64; i++) {
      const S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
      const ch = (e & f) ^ (~e & g);
      const temp1 = (hh + S1 + ch + SHA256_K[i] + w[i]) >>> 0;
      const S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
      const maj = (a & b) ^ (a & c) ^ (b & c);
      const temp2 = (S0 + maj) >>> 0;
      hh = g;
      g = f;
      f = e;
      e = (d + temp1) >>> 0;
      d = c;
      c = b;
      b = a;
      a = (temp1 + temp2) >>> 0;
    }
    h[0] = (h[0] + a) >>> 0;
    h[1] = (h[1] + b) >>> 0;
    h[2] = (h[2] + c) >>> 0;
    h[3] = (h[3] + d) >>> 0;
    h[4] = (h[4] + e) >>> 0;
    h[5] = (h[5] + f) >>> 0;
    h[6] = (h[6] + g) >>> 0;
    h[7] = (h[7] + hh) >>> 0;
  }

  return h.map((word) => word.toString(16).padStart(8, "0")).join("");
}

async function sha256Hex(text: string): Promise<string> {
  const bytes = new TextEncoder().encode(text);
  if (
    typeof crypto !== "undefined" &&
    crypto.subtle &&
    typeof crypto.subtle.digest === "function"
  ) {
    try {
      const inputBuffer = new Uint8Array(bytes).buffer;
      const digest = await crypto.subtle.digest("SHA-256", inputBuffer);
      return Array.from(new Uint8Array(digest))
        .map((b) => b.toString(16).padStart(2, "0"))
        .join("");
    } catch {
      // Fall back to pure-JS SHA-256 on non-HTTPS LAN origins or restricted contexts
    }
  }
  return sha256BytesFallback(bytes);
}

export async function computeEntrySyncKey(entry: {
  sync_key?: string;
  origin_ref?: string;
  question_id?: string;
  question?: string;
}): Promise<string> {
  const existing =
    typeof (entry as { sync_key?: string }).sync_key === "string"
      ? (entry as { sync_key?: string }).sync_key?.trim()
      : "";
  if (existing) return existing;
  const origin = String(entry.origin_ref ?? "").trim();
  const questionId = String(entry.question_id ?? "").trim();
  const questionText = Array.from(String(entry.question ?? "").trim())
    .slice(0, 180)
    .join("");
  const hex = await sha256Hex(`${origin}|${questionId}|${questionText}`);
  return hex.slice(0, 24);
}

function buildL1PocketOutcomeJson(): string {
  return JSON.stringify({
    self_report: true,
    review_source: "pocket_flashcard",
    trust_tier: "L1_flashcard",
  });
}

async function compressPhotoForUpload(file: File): Promise<Blob> {
  if (typeof createImageBitmap !== "function" && typeof Image === "undefined") {
    return file;
  }
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = () => reject(new Error("decode_failed"));
      el.src = url;
    });
    const maxDim = 1280;
    const scale = Math.min(1, maxDim / Math.max(img.width || 1, img.height || 1));
    const w = Math.max(1, Math.min(maxDim, Math.round(img.width * scale)));
    const h = Math.max(1, Math.min(maxDim, Math.round(img.height * scale)));
    const canvas = document.createElement("canvas");
    canvas.width = w;
    canvas.height = h;
    try {
      const ctx = canvas.getContext("2d");
      if (!ctx) return file;
      ctx.drawImage(img, 0, 0, w, h);
      const blob = await new Promise<Blob | null>((resolve) =>
        canvas.toBlob((b) => resolve(b), "image/jpeg", 0.85),
      );
      return blob ?? file;
    } finally {
      canvas.width = 0;
      canvas.height = 0;
    }
  } catch {
    return file;
  } finally {
    URL.revokeObjectURL(url);
  }
}

function ownerId(enabled: boolean, user?: string | null, profile?: string | null) {
  const id = enabled ? user : profile || user;
  return !enabled && id === "local-admin" ? "local" : id;
}

export function PocketCaptureStudio() {
  const { t } = useTranslation();
  return (
    <Suspense fallback={<p role="status">{t("Loading...")}</p>}>
      <ScopedPocketStudio />
    </Suspense>
  );
}

function ScopedPocketStudio() {
  const auth = useAuthStatus();
  const query = useSearchParams();
  const workspace = (query && workspaceIdOf(query)) ?? activeWorkspaceId();
  const owner = ownerId(auth.enabled, auth.userId, auth.activeFamilyProfileId);
  const ready = auth.statusAvailable && !auth.loading && (!auth.enabled || auth.authenticated);
  const scope = useMemo<PocketScope | null>(() => ready && owner ? Object.freeze({
    auth_mode: auth.enabled ? "authenticated" : "local",
    owner_id: owner,
    workspace_id: workspace,
  }) : null, [ready, owner, workspace, auth.enabled]);
  // Discard cards and references as well as the visible count on a scope switch.
  return <PocketSession key={scope ? pocketPartition(scope) : "unavailable"} scope={scope} />;
}

function PocketSession({ scope }: { scope: PocketScope | null }) {
  const { t } = useTranslation();
  const [mode, setMode] = useState<PocketMode>("capture");
  const [photo, setPhoto] = useState<File | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const active = useRef(false);
  const captureId = useRef("");
  const photoInput = useRef<HTMLInputElement>(null);

  const [queue, setQueue] = useState<PracticeQuestion[]>([]);
  const [queueLoaded, setQueueLoaded] = useState(false);
  const [queueLoading, setQueueLoading] = useState(false);
  const [queueError, setQueueError] = useState("");
  const [cardIndex, setCardIndex] = useState(0);
  const [flipped, setFlipped] = useState(false);
  const [refCache, setRefCache] = useState<Record<number, PracticeReference>>({});
  const [refLoadingId, setRefLoadingId] = useState<number | null>(null);
  const [refError, setRefError] = useState("");
  const [submittingGrade, setSubmittingGrade] = useState(false);
  const [gradeError, setGradeError] = useState("");
  const [queuedCount, setQueuedCount] = useState(0);
  const [flushingQueue, setFlushingQueue] = useState(false);
  const [syncNotice, setSyncNotice] = useState("");
  const [syncNoticeIsError, setSyncNoticeIsError] = useState(false);
  const flushingRef = useRef(false);

  const [unclaimed, setUnclaimed] = useState(false);
  const live = useRef(false);
  const grading = useRef(false);
  const current = useCallback(() =>
    Boolean(scope && live.current && activeWorkspaceId() === scope.workspace_id), [scope]);

  const displayQueue = useCallback((pending: PocketQueue) => {
    if (!current()) return;
    setQueuedCount(pending.items.length);
    setUnclaimed(pending.unclaimed);
  }, [current]);

  const refreshQueue = useCallback(async () => {
    if (!scope || !current()) return;
    try {
      displayQueue(await readPocketQueue(scope));
    } catch {
      if (!current()) return;
      setSyncNotice(t("pocket.queueStorageError"));
      setSyncNoticeIsError(true);
    }
  }, [current, displayQueue, scope, t]);

  const flushOfflineQueue = useCallback(async () => {
    if (flushingRef.current || !scope || !current()) return;
    flushingRef.current = true;
    setFlushingQueue(true);
    try {
      const result = await flushPocketQueue(scope, current, async (items) => {
        const body = {
          device_id: "pocket-web",
          capture_cursor: 0,
          captures: [],
          scope,
          fsrs_revlog: items.map(item => ({ ...item })),
        };
        const resp = await apiRequest("post", "/api/sync/delta", {
          workspaceId: scope.workspace_id, body,
        });
        const ids = resp?.fsrs_and_meta?.revlog_acked_ids;
        return Array.isArray(ids) ? ids : [];
      });
      if (!current()) return;
      if (!result) {
        await refreshQueue();
        return;
      }
      displayQueue(result.queue);
      setSyncNotice(result.partial ? t("pocket.syncQueuedFailed")
        : t("pocket.syncQueuedOk", { count: result.synced }));
      setSyncNoticeIsError(result.partial);
    } catch {
      if (current()) {
        setSyncNotice(t("pocket.syncQueuedFailed"));
        setSyncNoticeIsError(true);
        await refreshQueue();
      }
    } finally {
      flushingRef.current = false;
      setFlushingQueue(false);
    }
  }, [current, displayQueue, refreshQueue, scope, t]);

  useEffect(() => {
    if (!scope) return;
    live.current = true;
    const onPrincipal = () => {
      const status = cachedAuthStatusSnapshot();
      live.current = Boolean(status && (!status.enabled || status.authenticated) &&
        status.enabled === (scope.auth_mode === "authenticated") &&
        ownerId(status.enabled, status.user_id, status.active_family_profile_id) === scope.owner_id);
    };
    window.addEventListener(AUTH_STATUS_UPDATED_EVENT, onPrincipal);
    return () => {
      live.current = false;
      window.removeEventListener(AUTH_STATUS_UPDATED_EVENT, onPrincipal);
    };
  }, [scope]);

  useEffect(() => {
    if (!scope) return;
    void refreshQueue();
    const onOnline = () => { void flushOfflineQueue(); };
    const changed = (event: StorageEvent) => {
      if (event.key === pocketPartition(scope)) void refreshQueue();
    };
    window.addEventListener("storage", changed);
    window.addEventListener("online", onOnline);
    return () => {
      window.removeEventListener("storage", changed);
      window.removeEventListener("online", onOnline);
    };
  }, [flushOfflineQueue, refreshQueue, scope]);

  async function loadFlashcards(force = false) {
    if (queueLoading || !current()) return;
    if (queueLoaded && !force) return;
    setQueueLoading(true);
    setQueueError("");
    try {
      const items = await getPracticeQueue("", undefined, 20);
      setQueue(Array.isArray(items) ? items : []);
      setCardIndex(0);
      setFlipped(false);
      setGradeError("");
      setRefError("");
      setQueueLoaded(true);
    } catch (err) {
      setQueueError(
        err instanceof Error ? err.message : t("Could not load due flashcards."),
      );
    } finally {
      setQueueLoading(false);
    }
  }

  function handleSelectMode(next: PocketMode) {
    setMode(next);
    if (next === "flashcards") {
      void loadFlashcards(false);
    }
  }

  async function handleFlipCard(entryId: number) {
    const nextFlipped = !flipped;
    setFlipped(nextFlipped);
    setRefError("");
    setGradeError("");
    if (!nextFlipped || refCache[entryId]) return;
    setRefLoadingId(entryId);
    try {
      const ref = await getPracticeReference(entryId, undefined, "post_attempt_flip");
      setRefCache((prev) => ({ ...prev, [entryId]: ref }));
    } catch (err) {
      setRefError(
        err instanceof Error ? err.message : t("Could not load reference answer."),
      );
    } finally {
      setRefLoadingId((cur) => (cur === entryId ? null : cur));
    }
  }

  async function handleSubmitGrade(
    entry: PracticeQuestion["entry"],
    rating: PocketGrade,
  ) {
    if (grading.current || !scope || !current()) return;
    grading.current = true;
    setSubmittingGrade(true);
    setGradeError("");
    setSyncNotice("");
    setSyncNoticeIsError(false);
    try {
      const syncKey = await computeEntrySyncKey(entry);
      if (!current()) return;
      const requestId = `pocket:${randomUuid()}`;
      const revlogItem: OfflineRevlogEntry = {
        scope,
        request_id: requestId,
        entry_id: entry.id,
        ...(syncKey ? { sync_key: syncKey } : {}),
        rating,
        reviewed_at: Math.floor(Date.now() / 1000),
        answer: "",
        outcome_json: buildL1PocketOutcomeJson(),
      };

      // Write before sending. A lost response or closed tab reuses this same receipt.
      const pending = await enqueuePocketReview(revlogItem);
      if (!current()) return;
      displayQueue(pending);
      if (navigator.onLine !== false) await flushOfflineQueue();
      if (!current()) return;
      setFlipped(false);
      setRefError("");
      setCardIndex((prev) => prev + 1);
    } catch (err) {
      if (current()) {
        setGradeError(err instanceof PocketQueueFull
          ? t("pocket.queueFull") : t("pocket.queueStorageError"));
      }
    } finally {
      grading.current = false;
      setSubmittingGrade(false);
    }
  }

  async function send(event: FormEvent) {
    event.preventDefault();
    if (active.current || (!photo && !note.trim())) return;
    if (photo && photo.size > 12 * 1024 * 1024) {
      setNotice(t("Choose an image smaller than 12 MB."));
      return;
    }
    active.current = true;
    setBusy(true);
    setNotice("");
    try {
      captureId.current ||= randomUuid();
      const blob = photo
        ? await uploadSyncBlob(await compressPhotoForUpload(photo), photo.name)
        : undefined;
      await createPocketCapture({
        id: captureId.current,
        kind: photo ? "photo" : "quick_note",
        title: photo?.name ?? note.trim().slice(0, 100),
        content: note.trim(),
        blob_sha256: blob?.sha256,
        blob_mime: blob?.mime,
      });
      setPhoto(null);
      setNote("");
      captureId.current = "";
      if (photoInput.current) photoInput.current.value = "";
      setNotice(t("Sent to desktop."));
    } catch (error) {
      setNotice(error instanceof Error ? error.message : t("Could not send. Try again."));
    } finally {
      active.current = false;
      setBusy(false);
    }
  }

  const currentCard = cardIndex < queue.length ? queue[cardIndex] : null;
  const currentRef = currentCard ? refCache[currentCard.entry.id] : undefined;

  return (
    <div
      className="mx-auto max-w-lg space-y-5 px-5 py-8"
      data-testid="pocket-capture-studio"
    >
      <div
        role="radiogroup"
        aria-label={t("Pocket mode")}
        className="lk-seg w-full"
      >
        <button
          type="button"
          role="radio"
          data-testid="pocket-tab-capture"
          aria-checked={mode === "capture"}
          onClick={() => handleSelectMode("capture")}
          className="flex-1"
        >
          {t("Photo / Draft")}
        </button>
        <button
          type="button"
          role="radio"
          data-testid="pocket-tab-flashcards"
          aria-checked={mode === "flashcards"}
          disabled={!scope}
          onClick={() => handleSelectMode("flashcards")}
          className="flex-1"
        >
          {t("Due Flashcards")}
        </button>
      </div>

      {unclaimed && (
        <p role="status" className="text-sm" data-testid="pocket-unclaimed">
          {t("pocket.unclaimedReviews")}
        </p>
      )}

      {(queuedCount > 0 || syncNotice) && (
        <div
          data-testid="pocket-offline-queue-banner"
          role="status"
          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--secondary)] px-3.5 py-2.5 text-xs text-[var(--foreground)]"
        >
          <div className="space-y-0.5">
            {queuedCount > 0 && (
              <p>{t("pocket.offlineQueuedBanner", { count: queuedCount })}</p>
            )}
            {syncNotice && (
              <p className={syncNoticeIsError ? "text-[var(--destructive)]" : ""}>
                {syncNotice}
              </p>
            )}
          </div>
          {queuedCount > 0 && (
            <button
              type="button"
              data-testid="pocket-offline-sync-now-btn"
              disabled={flushingQueue}
              onClick={() => void flushOfflineQueue()}
              className="rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--muted)] disabled:opacity-50"
            >
              {t("pocket.syncNowBtn")}
            </button>
          )}
        </div>
      )}

      {mode === "capture" ? (
        <form onSubmit={send} className="space-y-5">
          <h1 className="text-2xl font-semibold">{t("Send a photo or draft")}</h1>
          <label className="block text-sm font-medium">
            {t("Photo of your work")}
            <input
              ref={photoInput}
              type="file"
              accept="image/*"
              capture="environment"
              disabled={busy}
              className="mt-2 block w-full"
              onChange={(event) => {
                setPhoto(event.target.files?.[0] ?? null);
                captureId.current = "";
              }}
            />
          </label>
          <label className="block text-sm font-medium">
            {t("Draft")}
            <textarea
              maxLength={8000}
              rows={6}
              value={note}
              disabled={busy}
              className="mt-2 block w-full rounded-md border border-border bg-background p-3"
              onChange={(event) => {
                setNote(event.target.value);
                captureId.current = "";
              }}
            />
          </label>
          <button
            type="submit"
            disabled={busy || (!photo && !note.trim())}
            className="rounded-md bg-primary px-4 py-2 text-sm text-primary-foreground disabled:opacity-50"
          >
            {t("Send to desktop")}
          </button>
          {notice && (
            <p role="status" className="text-sm">
              {notice}
            </p>
          )}
        </form>
      ) : (
        <section className="space-y-4" data-testid="pocket-flashcards-panel">
          <div className="flex items-center justify-between gap-2">
            <h1 className="text-xl font-semibold">{t("Daily Spaced Review")}</h1>
            {queue.length > 0 && currentCard && (
              <span className="rounded-full bg-[var(--muted)] px-2.5 py-0.5 text-xs tabular-nums text-[var(--muted-foreground)]">
                {`${cardIndex + 1} / ${queue.length}`}
              </span>
            )}
          </div>

          {queueLoading ? (
            <div
              role="status"
              className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6 text-center text-sm text-[var(--muted-foreground)]"
            >
              {t("Loading...")}
            </div>
          ) : queueError ? (
            <div
              role="alert"
              className="space-y-3 rounded-2xl border border-[var(--destructive)] bg-[var(--card)] p-5 text-sm"
            >
              <p className="text-[var(--destructive)]">{queueError}</p>
              <button
                type="button"
                onClick={() => void loadFlashcards(true)}
                className="rounded-lg bg-[var(--primary)] px-3.5 py-2 text-xs font-medium text-[var(--primary-foreground)]"
              >
                {t("Retry")}
              </button>
            </div>
          ) : !currentCard ? (
            <div
              data-testid="pocket-flashcards-empty"
              className="space-y-3 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6 text-center"
            >
              <p className="text-sm font-medium text-[var(--foreground)]">
                {queue.length > 0
                  ? t("All due flashcards reviewed!")
                  : t("No flashcards due right now.")}
              </p>
              <button
                type="button"
                data-testid="pocket-flashcards-refresh-btn"
                onClick={() => void loadFlashcards(true)}
                className="rounded-lg border border-[var(--border)] bg-[var(--background)] px-3.5 py-2 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
              >
                {t("Refresh queue")}
              </button>
            </div>
          ) : (
            <div
              data-testid="pocket-flashcard-card"
              className="space-y-4 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-5 shadow-sm"
            >
              <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--muted-foreground)]">
                {currentCard.entry.material_title && (
                  <span className="rounded-full bg-[var(--muted)] px-2.5 py-0.5 font-medium text-[var(--foreground-secondary)]">
                    {currentCard.entry.material_title}
                  </span>
                )}
                {currentCard.entry.kc_label && (
                  <span className="rounded-full bg-[var(--dt-state-familiar-wash)] px-2.5 py-0.5 font-medium text-[var(--dt-state-familiar)]">
                    {currentCard.entry.kc_label}
                  </span>
                )}
              </div>

              <div className="min-h-[96px] whitespace-pre-wrap text-[15px] leading-relaxed text-[var(--foreground)]">
                {currentCard.entry.question}
              </div>

              <button
                type="button"
                data-testid="pocket-flashcard-flip-btn"
                onClick={() => void handleFlipCard(currentCard.entry.id)}
                className="w-full rounded-xl border border-[var(--border)] bg-[var(--background)] px-4 py-2.5 text-sm font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]"
              >
                {flipped ? t("Hide answer") : t("Tap to flip & reveal")}
              </button>

              {flipped && (
                <div
                  data-testid="pocket-flashcard-back"
                  className="space-y-3 border-t border-[var(--border)] pt-4"
                >
                  {refLoadingId === currentCard.entry.id ? (
                    <p role="status" className="text-xs text-[var(--muted-foreground)]">
                      {t("Loading...")}
                    </p>
                  ) : refError ? (
                    <p role="alert" className="text-xs text-[var(--destructive)]">
                      {refError}
                    </p>
                  ) : (
                    <div className="space-y-2 rounded-xl border border-[var(--border)] bg-[var(--background)] p-3.5 text-sm">
                      <div>
                        <span className="text-xs font-semibold text-[var(--primary)]">
                          {t("Reference answer")}
                        </span>
                        <p className="mt-1 whitespace-pre-wrap font-medium text-[var(--foreground)]">
                          {currentRef?.correct_answer || t("No reference answer recorded.")}
                        </p>
                      </div>
                      {currentRef?.explanation && (
                        <div className="border-t border-[var(--border)] pt-2">
                          <span className="text-xs font-semibold text-[var(--muted-foreground)]">
                            {t("Explanation")}
                          </span>
                          <p className="mt-1 whitespace-pre-wrap text-xs leading-relaxed text-[var(--foreground-secondary)]">
                            {currentRef.explanation}
                          </p>
                        </div>
                      )}
                    </div>
                  )}

                  {gradeError && (
                    <p role="alert" className="text-xs text-[var(--destructive)]">
                      {gradeError}
                    </p>
                  )}

                  <div className="grid grid-cols-3 gap-2">
                    <button
                      type="button"
                      data-testid="pocket-grade-again"
                      disabled={submittingGrade}
                      onClick={() => void handleSubmitGrade(currentCard.entry, "again")}
                      className="min-h-[40px] rounded-xl border border-[var(--destructive)] bg-[var(--dt-state-decaying-wash)] px-3 py-2 text-xs font-semibold text-[var(--dt-state-decaying)] transition-opacity hover:opacity-90 disabled:opacity-50"
                    >
                      {t("Again")}
                    </button>
                    <button
                      type="button"
                      data-testid="pocket-grade-good"
                      disabled={submittingGrade}
                      onClick={() => void handleSubmitGrade(currentCard.entry, "good")}
                      className="min-h-[40px] rounded-xl border border-[var(--primary)] bg-[var(--accent)] px-3 py-2 text-xs font-semibold text-[var(--accent-foreground)] transition-opacity hover:opacity-90 disabled:opacity-50"
                    >
                      {t("Good")}
                    </button>
                    <button
                      type="button"
                      data-testid="pocket-grade-easy"
                      disabled={submittingGrade}
                      onClick={() => void handleSubmitGrade(currentCard.entry, "easy")}
                      className="min-h-[40px] rounded-xl border border-[var(--dt-state-verified)] bg-[var(--dt-state-verified-wash)] px-3 py-2 text-xs font-semibold text-[var(--dt-state-verified)] transition-opacity hover:opacity-90 disabled:opacity-50"
                    >
                      {t("Easy")}
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
