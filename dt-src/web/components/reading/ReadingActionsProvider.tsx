"use client";

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { fetchAuthStatus } from "@/lib/auth";
import { getOwnLearnerProfile } from "@/lib/profile-api";
import {
  primaryReadingActionRank,
  resolveReadingAgeMode,
  type ReadingAgeMode,
} from "@/lib/reading-age-presentation";
import {
  listReadingExtensions,
  runReadingExtension,
  type ReadingExtensionManifest,
} from "@/lib/reading-api";
import { CHAT_ROUTED_READING_ACTIONS } from "@/lib/reading-passage-prompts";
import { notify } from "@/lib/notifications";
import { randomUuid } from "@/lib/random-uuid";
import { errorUsageReceipt } from "@/lib/operation-usage";
import { builtInActionLabel } from "./reading-extension-labels";
import { useReadAloudRequest } from "./use-read-aloud-request";
import { useReadAloudSpeech } from "./use-read-aloud-speech";
import {
  ReadingActionsContext,
  type ReadingActionCard,
  type ReadingActionEntry,
  type ReadingActionsValue,
} from "./reading-actions-context";

const MAX_CARDS = 6;

/**
 * Reading actions for a whole workspace: one catalog, one place results land.
 *
 * The reader's selection popover starts them, the companion column shows
 * them, the header's read-aloud button speaks through them. Before this they
 * were a strip of chips above the page that owned its own results, and a
 * learner had two different places an AI answer could appear depending on
 * which button they had pressed.
 */
export interface ReadingLocatorSubscription {
  get: () => number;
  subscribe: (listener: () => void) => () => void;
}

export function ReadingActionsProvider({
  materialId,
  locator = 1,
  locatorStore,
  sessionId,
  onStart,
  children,
}: {
  /** The material open in the reader; actions run against it. */
  materialId: string | null;
  /** The viewport locator, used when an action has no selection of its own. */
  locator?: number;
  /** Optional locator store read lazily in `run()` so page turns do not re-render children. */
  locatorStore?: ReadingLocatorSubscription;
  sessionId?: string | null;
  /** A result is on its way — the workspace opens the companion for it. */
  onStart?: () => void;
  children: React.ReactNode;
}) {
  const { i18n, t } = useTranslation();
  const [extensions, setExtensions] = useState<ReadingExtensionManifest[]>([]);
  const [ageMode, setAgeMode] = useState<ReadingAgeMode>("default");
  const [cards, setCards] = useState<ReadingActionCard[]>([]);
  const [busy, setBusy] = useState<{ key: string; id: string } | null>(null);
  const busyKey = busy?.key || "";
  const scope = JSON.stringify([materialId, sessionId || ""]);
  const [activeScope, setActiveScope] = useState(scope);
  const requestGeneration = useRef(0);
  // Reset only action state; remounting the provider would also reset the reader.
  if (activeScope !== scope) {
    setActiveScope(scope);
    setCards([]);
    setBusy(null);
  }
  useLayoutEffect(() => {
    requestGeneration.current += 1;
    return () => { requestGeneration.current += 1; };
  }, [scope]);
  const { speak, speaking, stop } = useReadAloudSpeech();
  const { begin, complete, cancel, waiting } = useReadAloudRequest();
  const stopSpeaking = useCallback(() => {
    cancel();
    stop();
    setBusy((current) => current?.key === "read_aloud:read" ? null : current);
  }, [cancel, stop]);
  const onStartRef = useRef(onStart);
  onStartRef.current = onStart;
  const locatorRef = useRef(locator);
  locatorRef.current = locator;
  const locatorStoreRef = useRef(locatorStore);
  locatorStoreRef.current = locatorStore;
  const prevStoreLocatorRef = useRef<number | null>(locatorStore ? locatorStore.get() : null);

  useEffect(() => {
    let active = true;
    void listReadingExtensions()
      .then((rows) => {
        if (active) setExtensions(rows);
      })
      .catch(() => {
        // No catalog means no actions; reading and chat still work.
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
    void fetchAuthStatus().then(async (status) => {
      const learnerMode =
        status?.preset === "learner" || Boolean(status?.learning_policy);
      if (!learnerMode) return;
      const profile = await getOwnLearnerProfile().catch(() => null);
      if (active) {
        setAgeMode(
          resolveReadingAgeMode({
            learnerMode,
            profileAge: profile?.age,
            policyAgeBand: status?.learning_policy?.age_band,
          }),
        );
      }
    });
    return () => {
      active = false;
    };
  }, []);

  // Speech stops the moment the reader leaves the passage being read, the
  // same promise the standalone toolbar makes.
  useEffect(() => stopSpeaking, [locator, materialId, sessionId, stopSpeaking]);
  useEffect(() => {
    if (!locatorStore) {
      prevStoreLocatorRef.current = null;
      return;
    }
    prevStoreLocatorRef.current = locatorStore.get();
    return locatorStore.subscribe(() => {
      const next = locatorStore.get();
      if (next !== prevStoreLocatorRef.current) {
        prevStoreLocatorRef.current = next;
        stopSpeaking();
      }
    });
  }, [locatorStore, materialId, sessionId, stopSpeaking]);

  const actions = useMemo<ReadingActionEntry[]>(
    () =>
      extensions
        .flatMap((extension) =>
          extension.actions
            .filter(
              (action) =>
                !CHAT_ROUTED_READING_ACTIONS.has(
                  `${extension.id}:${action.id}`,
                ),
            )
            .map((action) => {
              const key = `${extension.id}:${action.id}`;
              const builtIn = builtInActionLabel(extension.id, action.id);
              return {
                key,
                extension,
                action,
                label: builtIn ? t(builtIn) : action.label,
                needsSelection: action.requires.includes("selection"),
              };
            }),
        )
        .sort((left, right) => {
          const leftRank = primaryReadingActionRank(left.key);
          const rightRank = primaryReadingActionRank(right.key);
          return (
            (leftRank < 0 ? 3 : leftRank) - (rightRank < 0 ? 3 : rightRank)
          );
        }),
    [extensions, t],
  );

  const run = useCallback<ReadingActionsValue["run"]>(
    async (entry, target = {}) => {
      if (!materialId) return;
      const selection = (target.selection || "").trim();
      const requestedLocator =
        target.locator ??
        (locatorStoreRef.current ? locatorStoreRef.current.get() : locatorRef.current);
      const speech = entry.key === "read_aloud:read";
      const cardId = randomUuid();
      const generation = requestGeneration.current;
      const signal = speech ? begin() : undefined;
      const isCurrent = () =>
        generation === requestGeneration.current &&
        !signal?.aborted;
      const card: ReadingActionCard = {
        id: cardId,
        key: entry.key,
        label: entry.label,
        quote: selection,
        locator: requestedLocator,
        materialId,
        sessionId: sessionId || "",
        status: "running",
      };
      const open = (row: ReadingActionCard) => {
        onStartRef.current?.();
        setCards((current) => [...current, row].slice(-MAX_CARDS));
      };
      setBusy({ key: entry.key, id: cardId });
      // Read-aloud has nothing to show but the header's stop button, so it
      // only gets a card when it fails — silence would read as "it worked".
      if (!speech) open(card);
      const settle = (patch: Partial<ReadingActionCard>) => {
        if (!isCurrent()) return;
        if (speech) {
          if (patch.status === "error") open({ ...card, ...patch });
          return;
        }
        setCards((current) =>
          current.map((row) => (row.id === cardId ? { ...row, ...patch } : row)),
        );
      };
      const playbackFailed = (message: string) => {
        if (!isCurrent()) return;
        notify(message, {
          tone: "error",
          dedupeKey: "read-aloud-unavailable",
          action: {
            label: t("voice.openVoiceSettings"),
            onClick: () => window.location.assign("/settings/voice"),
          },
        });
        settle({ status: "error", error: message });
      };
      try {
        const next = await runReadingExtension(
          materialId,
          entry.extension.id,
          entry.action.id,
          {
            locator: requestedLocator,
            selection,
            locale: i18n.language,
            session_id: sessionId || "",
          },
          ...(signal ? [signal] : []),
        );
        if (!isCurrent()) return;
        if (next.type === "browser_speech") {
          const text = String(next.payload.text || "");
          if (!text.trim()) {
            const message = t("reading.readAloudNoText", {
              defaultValue:
                "No readable text found on this page. For scanned PDFs, run OCR or select a passage first.",
            });
            notify(message, { tone: "error", dedupeKey: "read-aloud-unavailable" });
            settle({ status: "error", error: message });
            return;
          }
          const played = await speak({
            materialId,
            locator: requestedLocator,
            locale: String(next.payload.locale || i18n.language),
            fallbackText: text,
            ttsConfigured: next.payload.tts_configured !== false,
            onPlaybackError: () => {
              playbackFailed(t("reading.readAloudFailed"));
            },
          });
          if (!played) {
            playbackFailed(t("No speech voice is available in this browser."));
          }
          return;
        }
        settle({ status: "done", result: next });
      } catch (error) {
        if (!isCurrent()) return;
        const message = error instanceof Error ? error.message : String(error);
        if (speech) {
          notify(message, { tone: "error", dedupeKey: "read-aloud-unavailable" });
        }
        settle({
          status: "error",
          error: message,
          usageReceipt: errorUsageReceipt(error),
        });
      } finally {
        if (signal) complete(signal);
        if (isCurrent()) setBusy((current) => current?.id === cardId ? null : current);
      }
    },
    [begin, complete, i18n.language, materialId, sessionId, speak, t],
  );

  const dismiss = useCallback((cardId: string) => {
    setCards((current) => current.filter((card) => card.id !== cardId));
  }, []);

  const value = useMemo<ReadingActionsValue>(
    () => ({
      ageMode,
      actions,
      cards,
      speaking: waiting || speaking,
      busyKey,
      run,
      stopSpeaking,
      dismiss,
    }),
    [actions, ageMode, busyKey, cards, dismiss, run, speaking, stopSpeaking, waiting],
  );

  return (
    <ReadingActionsContext.Provider value={value}>
      {children}
    </ReadingActionsContext.Provider>
  );
}
