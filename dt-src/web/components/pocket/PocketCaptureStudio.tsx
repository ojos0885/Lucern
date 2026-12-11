"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { apiRequest } from "@/shared/api/typed-client";
import { browserStorage } from "@/shared/storage";
import { createPocketCapture, uploadSyncBlob } from "@/lib/deterministic-sync";
import {
  getPracticeQueue,
  getPracticeReference,
  type PracticeQuestion,
  type PracticeReference,
} from "@/lib/practice-api";
import { randomUuid } from "@/lib/random-uuid";

type PocketMode = "capture" | "flashcards";
type PocketGrade = "again" | "hard" | "good" | "easy";

export type OfflineRevlogEntry = {
  request_id: string;
  entry_id: number;
  sync_key?: string;
  rating: PocketGrade;
  reviewed_at: number;
  answer: string;
  outcome_json: string;
};

function toSyncDeltaRevlogItem(entry: OfflineRevlogEntry): {
  request_id: string;
  entry_id: number;
  sync_key?: string;
  rating: PocketGrade;
  reviewed_at: number;
  answer: string;
  outcome_json: string;
} {
  return {
    request_id: entry.request_id,
    entry_id: entry.entry_id,
    ...(entry.sync_key ? { sync_key: entry.sync_key } : {}),
    rating: entry.rating,
    reviewed_at: entry.reviewed_at,
    answer: entry.answer,
    outcome_json: entry.outcome_json,
  };
}

export const POCKET_OFFLINE_REVLOG_KEY = "lucern.pocket.offline_revlog.v1";
const POCKET_OFFLINE_IDB_NAME = "lucern_pocket_offline_db";
const POCKET_OFFLINE_IDB_STORE = "revlog_queue";
const MAX_OFFLINE_REVLOG_ITEMS = 500;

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

function readLocalStorageQueue(): OfflineRevlogEntry[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = browserStorage.readRaw("local", POCKET_OFFLINE_REVLOG_KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(
      (item): item is OfflineRevlogEntry =>
        Boolean(item) &&
        typeof item === "object" &&
        typeof (item as OfflineRevlogEntry).request_id === "string" &&
        typeof (item as OfflineRevlogEntry).entry_id === "number",
    );
  } catch {
    return [];
  }
}

function writeLocalStorageQueue(items: OfflineRevlogEntry[]): void {
  if (typeof window === "undefined") return;
  try {
    const bounded =
      items.length > MAX_OFFLINE_REVLOG_ITEMS
        ? items.slice(-MAX_OFFLINE_REVLOG_ITEMS)
        : items;
    if (bounded.length === 0) {
      browserStorage.removeRaw("local", POCKET_OFFLINE_REVLOG_KEY);
    } else {
      browserStorage.writeRaw("local", POCKET_OFFLINE_REVLOG_KEY, JSON.stringify(bounded));
    }
  } catch {
    // Ignore storage quota / private mode errors
  }
}

function openOfflineIdb(): Promise<IDBDatabase | null> {
  if (typeof indexedDB === "undefined") return Promise.resolve(null);
  return new Promise((resolve) => {
    try {
      const req = indexedDB.open(POCKET_OFFLINE_IDB_NAME, 1);
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains(POCKET_OFFLINE_IDB_STORE)) {
          db.createObjectStore(POCKET_OFFLINE_IDB_STORE, { keyPath: "request_id" });
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => resolve(null);
    } catch {
      resolve(null);
    }
  });
}

async function readOfflineRevlogQueue(): Promise<OfflineRevlogEntry[]> {
  const db = await openOfflineIdb();
  if (!db) return readLocalStorageQueue();
  try {
    const items = await new Promise<OfflineRevlogEntry[]>((resolve) => {
      const tx = db.transaction(POCKET_OFFLINE_IDB_STORE, "readonly");
      const store = tx.objectStore(POCKET_OFFLINE_IDB_STORE);
      const req = store.getAll();
      req.onsuccess = () =>
        resolve(Array.isArray(req.result) ? (req.result as OfflineRevlogEntry[]) : []);
      req.onerror = () => resolve([]);
    });
    db.close();
    if (items.length > 0) {
      return items.sort((a, b) => a.reviewed_at - b.reviewed_at);
    }
    return readLocalStorageQueue();
  } catch {
    db.close();
    return readLocalStorageQueue();
  }
}

async function writeOfflineRevlogQueue(items: OfflineRevlogEntry[]): Promise<void> {
  const bounded =
    items.length > MAX_OFFLINE_REVLOG_ITEMS
      ? items.slice(-MAX_OFFLINE_REVLOG_ITEMS)
      : items;
  writeLocalStorageQueue(bounded);
  const db = await openOfflineIdb();
  if (!db) return;
  try {
    await new Promise<void>((resolve) => {
      const tx = db.transaction(POCKET_OFFLINE_IDB_STORE, "readwrite");
      const store = tx.objectStore(POCKET_OFFLINE_IDB_STORE);
      store.clear();
      for (const item of bounded) {
        store.put(item);
      }
      tx.oncomplete = () => resolve();
      tx.onerror = () => resolve();
    });
  } catch {
    // localStorage mirror already persisted
  } finally {
    db.close();
  }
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

export function PocketCaptureStudio() {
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

  const enqueueOfflineItem = useCallback(async (item: OfflineRevlogEntry) => {
    const existing = await readOfflineRevlogQueue();
    if (existing.some((entry) => entry.request_id === item.request_id)) {
      setQueuedCount(existing.length);
      return;
    }
    const next = [...existing, item];
    await writeOfflineRevlogQueue(next);
    setQueuedCount(Math.min(next.length, MAX_OFFLINE_REVLOG_ITEMS));
  }, []);

  const flushOfflineQueue = useCallback(async () => {
    if (flushingRef.current) return;
    const pending = await readOfflineRevlogQueue();
    setQueuedCount(pending.length);
    if (pending.length === 0) return;
    if (typeof navigator !== "undefined" && navigator.onLine === false) return;

    flushingRef.current = true;
    setFlushingQueue(true);
    setSyncNotice("");
    setSyncNoticeIsError(false);
    try {
      const resp = await apiRequest("post", "/api/sync/delta", {
        body: {
          device_id: "pocket-web",
          capture_cursor: 0,
          captures: [],
          fsrs_revlog: pending.map(toSyncDeltaRevlogItem),
        },
      });
      const ackedRaw = resp?.fsrs_and_meta?.revlog_acked_ids;
      const ackedSet = new Set(Array.isArray(ackedRaw) ? ackedRaw : []);
      const remaining = pending.filter((item) => !ackedSet.has(item.request_id));
      const syncedCount = pending.length - remaining.length;
      await writeOfflineRevlogQueue(remaining);
      setQueuedCount(remaining.length);
      if (remaining.length === 0 && syncedCount > 0) {
        setSyncNotice(t("pocket.syncQueuedOk", { count: syncedCount }));
        setSyncNoticeIsError(false);
      } else if (remaining.length > 0) {
        setSyncNotice(t("pocket.syncQueuedFailed"));
        setSyncNoticeIsError(true);
      }
    } catch {
      setSyncNotice(t("pocket.syncQueuedFailed"));
      setSyncNoticeIsError(true);
    } finally {
      flushingRef.current = false;
      setFlushingQueue(false);
    }
  }, [t]);

  useEffect(() => {
    let activeMount = true;
    void readOfflineRevlogQueue().then((items) => {
      if (activeMount) setQueuedCount(items.length);
    });
    const onOnline = () => {
      void flushOfflineQueue();
    };
    if (typeof window !== "undefined") {
      window.addEventListener("online", onOnline);
    }
    return () => {
      activeMount = false;
      if (typeof window !== "undefined") {
        window.removeEventListener("online", onOnline);
      }
    };
  }, [flushOfflineQueue]);

  async function loadFlashcards(force = false) {
    if (queueLoading) return;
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
    if (submittingGrade) return;
    setSubmittingGrade(true);
    setGradeError("");
    setSyncNotice("");
    setSyncNoticeIsError(false);
    try {
      const syncKey = await computeEntrySyncKey(entry);
      const requestId = `pocket:${randomUuid()}`;
      const revlogItem: OfflineRevlogEntry = {
        request_id: requestId,
        entry_id: entry.id,
        ...(syncKey ? { sync_key: syncKey } : {}),
        rating,
        reviewed_at: Math.floor(Date.now() / 1000),
        answer: "",
        outcome_json: buildL1PocketOutcomeJson(),
      };

      const isOffline =
        typeof navigator !== "undefined" && navigator.onLine === false;
      if (isOffline) {
        await enqueueOfflineItem(revlogItem);
        setFlipped(false);
        setRefError("");
        setCardIndex((prev) => prev + 1);
        return;
      }

      try {
        const resp = await apiRequest("post", "/api/sync/delta", {
          body: {
            device_id: "pocket-web",
            capture_cursor: 0,
            captures: [],
            fsrs_revlog: [toSyncDeltaRevlogItem(revlogItem)],
          },
        });
        const ackedIds = resp?.fsrs_and_meta?.revlog_acked_ids;
        if (!Array.isArray(ackedIds) || !ackedIds.includes(requestId)) {
          await enqueueOfflineItem(revlogItem);
        }
      } catch {
        await enqueueOfflineItem(revlogItem);
      }

      setFlipped(false);
      setRefError("");
      setCardIndex((prev) => prev + 1);
    } catch (err) {
      setGradeError(
        err instanceof Error ? err.message : t("Could not save review grade. Try again."),
      );
    } finally {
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
          onClick={() => handleSelectMode("flashcards")}
          className="flex-1"
        >
          {t("Due Flashcards")}
        </button>
      </div>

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
