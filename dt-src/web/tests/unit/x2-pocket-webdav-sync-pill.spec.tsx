import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import React from "react";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  computeEntrySyncKey,
  POCKET_OFFLINE_REVLOG_KEY,
  PocketCaptureStudio,
} from "@/components/pocket/PocketCaptureStudio";
import { WebDavSettings } from "@/features/settings/sections/mobile-sync/WebDavSettings";
import { LocalVoicePacksCard } from "@/features/settings/sections/models/LocalVoicePacksCard";
import {
  TopbarSyncStatusPill,
  WEBDAV_SYNC_UPDATED_EVENT,
} from "@/features/sync-status/components/TopbarSyncStatusPill";

function makeJsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const mocks = vi.hoisted(() => ({
  apiRequest: vi.fn(),
  apiFetch: vi.fn(),
  getPracticeQueue: vi.fn(),
  getPracticeReference: vi.fn(),
  fetchVoiceLocalPacksV2: vi.fn(),
  useAuthStatus: vi.fn(),
  notify: vi.fn(),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) => {
      if (opts && "count" in opts) return `${key}:${String(opts.count)}`;
      if (opts && "time" in opts) return `${key}:${String(opts.time)}`;
      return typeof opts?.defaultValue === "string" ? opts.defaultValue : key;
    },
    i18n: { language: "en" },
  }),
}));

vi.mock("@/shared/api/typed-client", () => ({
  apiRequest: (...args: unknown[]) => mocks.apiRequest(...args),
}));

vi.mock("@/shared/api/client", () => ({
  apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
  apiUrl: (p: string) => p,
}));

vi.mock("@/lib/api", () => ({
  apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
  apiUrl: (p: string) => p,
}));

vi.mock("@/lib/practice-api", () => ({
  getPracticeQueue: (...args: unknown[]) => mocks.getPracticeQueue(...args),
  getPracticeReference: (...args: unknown[]) => mocks.getPracticeReference(...args),
}));

vi.mock("@/lib/deterministic-sync", () => ({
  createPocketCapture: vi.fn(),
  uploadSyncBlob: vi.fn(),
}));

vi.mock("@/features/settings/transport/local-packs-client", () => ({
  fetchVoiceLocalPacksV2: (...args: unknown[]) => mocks.fetchVoiceLocalPacksV2(...args),
}));

vi.mock("@/hooks/useAuthStatus", () => ({
  useAuthStatus: () => mocks.useAuthStatus(),
}));

vi.mock("@/lib/notifications", () => ({
  notify: (...args: unknown[]) => mocks.notify(...args),
}));

vi.mock("@/lib/beta-telemetry", () => ({
  recordBetaEvent: vi.fn(),
}));

vi.mock("@/lib/feedback-sound", () => ({
  playSubtleFoley: vi.fn(),
}));

function makeCard(id: number, question: string, originRef = "mat-1", questionId = `q-${id}`) {
  return {
    entry: {
      id,
      origin_ref: originRef,
      question_id: questionId,
      question,
      material_title: "Algebra",
      kc_label: "Quadratics",
      created_at: 1700000000,
    },
    state: {},
  };
}

describe("Track T3: Pocket Offline Queue, WebDAV LAN Toggle, Topbar Sync Pill & Voice Packs Filter", () => {
  beforeEach(() => {
    mocks.apiRequest.mockReset();
    mocks.apiFetch.mockReset();
    mocks.getPracticeQueue.mockReset();
    mocks.getPracticeReference.mockReset();
    mocks.fetchVoiceLocalPacksV2.mockReset();
    mocks.fetchVoiceLocalPacksV2.mockResolvedValue([]);
    mocks.useAuthStatus.mockReturnValue({
      enabled: false,
      authenticated: false,
      isAdmin: false,
      userId: "local-admin",
      activeFamilyProfileId: "local-admin",
      statusAvailable: true,
      loading: false,
      learningPolicy: null,
    });
    mocks.notify.mockReset();
    window.localStorage.clear();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("computes deterministic sync_key matching Python entry_sync_key with and without crypto.subtle", async () => {
    const sample = {
      origin_ref: "  session-abc  ",
      question_id: "q-42",
      question: "  Solve x^2 - 4 = 0 for all real roots.  ",
    };
    const expected = crypto
      .createHash("sha256")
      .update("session-abc|q-42|Solve x^2 - 4 = 0 for all real roots.")
      .digest("hex")
      .slice(0, 24);

    expect(await computeEntrySyncKey(sample)).toBe(expected);
    expect(
      await computeEntrySyncKey({ ...sample, sync_key: "custom_sync_key_123456" }),
    ).toBe("custom_sync_key_123456");

    // Simulate non-HTTPS LAN origin where crypto.subtle is undefined
    const origCrypto = globalThis.crypto;
    vi.stubGlobal("crypto", {
      getRandomValues: origCrypto.getRandomValues.bind(origCrypto),
    });
    expect(await computeEntrySyncKey(sample)).toBe(expected);
    vi.unstubAllGlobals();
  });

  it("forces L1_flashcard outcome_json, queues offline failures, and prunes only revlog_acked_ids on flush", async () => {
    const card1 = makeCard(101, "What is 2 + 2?");
    const card2 = makeCard(102, "What is 3 + 3?");
    mocks.getPracticeQueue.mockResolvedValue([card1, card2]);
    mocks.getPracticeReference.mockResolvedValue({
      correct_answer: "4",
      explanation: "",
    });
    // First submission succeeds online; second fails (network outage); flush acks only card2's request_id after first partial ack test
    mocks.apiRequest
      .mockResolvedValueOnce({ fsrs_and_meta: { revlog_acked_ids: [] } }) // ignored unless queued? Wait: let's fail card2 directly
      .mockRejectedValueOnce(new Error("Network offline"));

    render(<PocketCaptureStudio />);
    fireEvent.click(screen.getByTestId("pocket-tab-flashcards"));
    expect(await screen.findByText("What is 2 + 2?")).toBeInTheDocument();

    // Grade card 1 online
    fireEvent.click(screen.getByTestId("pocket-flashcard-flip-btn"));
    await screen.findByTestId("pocket-grade-good");
    // Override mock for card 1 to succeed with its request_id acked
    mocks.apiRequest.mockReset();
    mocks.apiRequest.mockImplementationOnce(async (_method: string, _route: string, opts: { body: { fsrs_revlog: Array<{ request_id: string }> } }) => ({
      fsrs_and_meta: { revlog_acked_ids: [opts.body.fsrs_revlog[0].request_id] },
    }));
    fireEvent.click(screen.getByTestId("pocket-grade-good"));

    await waitFor(() =>
      expect(screen.getByText("What is 3 + 3?")).toBeInTheDocument(),
    );

    const firstCallBody = mocks.apiRequest.mock.calls[0]?.[2]?.body;
    expect(firstCallBody.fsrs_revlog).toHaveLength(1);
    const sentItem = firstCallBody.fsrs_revlog[0];
    expect(sentItem.entry_id).toBe(101);
    expect(sentItem.sync_key).toBe(await computeEntrySyncKey(card1.entry));
    expect(sentItem.request_id).toMatch(/^pocket:/);
    expect(JSON.parse(sentItem.outcome_json)).toEqual({
      self_report: true,
      review_source: "pocket_flashcard",
      trust_tier: "L1_flashcard",
    });

    // Grade card 2 while offline/failing -> should queue and advance card
    mocks.apiRequest.mockRejectedValueOnce(new Error("Offline"));
    fireEvent.click(screen.getByTestId("pocket-flashcard-flip-btn"));
    await screen.findByTestId("pocket-grade-again");
    fireEvent.click(screen.getByTestId("pocket-grade-again"));

    const banner = await screen.findByTestId("pocket-offline-queue-banner");
    expect(banner).toHaveTextContent("pocket.offlineQueuedBanner:1");
    expect(screen.getByTestId("pocket-flashcards-empty")).toBeInTheDocument();

    const rawQueued = window.localStorage.getItem(POCKET_OFFLINE_REVLOG_KEY);
    expect(rawQueued).not.toBeNull();
    const parsedQueue = JSON.parse(rawQueued!) as Array<{ request_id: string }>;
    expect(parsedQueue).toHaveLength(1);
    const queuedReqId = parsedQueue[0].request_id;
    expect(queuedReqId).toMatch(/^pocket:/);

    // Partial/empty ack or missing revlog_acked_ids must NOT prune unacknowledged item
    mocks.apiRequest.mockResolvedValueOnce({
      fsrs_and_meta: { revlog_acked_ids: ["unrelated-id"] },
    });
    fireEvent.click(screen.getByTestId("pocket-offline-sync-now-btn"));
    await waitFor(() =>
      expect(screen.getByTestId("pocket-offline-queue-banner")).toHaveTextContent(
        "pocket.syncQueuedFailed",
      ),
    );
    expect(JSON.parse(window.localStorage.getItem(POCKET_OFFLINE_REVLOG_KEY)!)).toHaveLength(1);

    // HTTP 200 with missing fsrs_and_meta must NOT assume ack either
    mocks.apiRequest.mockResolvedValueOnce({});
    fireEvent.click(screen.getByTestId("pocket-offline-sync-now-btn"));
    await waitFor(() =>
      expect(JSON.parse(window.localStorage.getItem(POCKET_OFFLINE_REVLOG_KEY)!)).toHaveLength(1),
    );

    // Window online event flushes and prunes when revlog_acked_ids matches
    mocks.apiRequest.mockResolvedValueOnce({
      fsrs_and_meta: { revlog_acked_ids: [queuedReqId] },
    });
    await act(async () => {
      window.dispatchEvent(new Event("online"));
    });
    await waitFor(() =>
      expect(screen.getByTestId("pocket-offline-queue-banner")).toHaveTextContent(
        "pocket.syncQueuedOk:1",
      ),
    );
    expect(window.localStorage.getItem(POCKET_OFFLINE_REVLOG_KEY)).toBeNull();
  });

  it("WebDavSettings renders allow_lan_webdav toggle, v3 badge, last_sync_at, and dispatches lucern:webdav-sync-updated", async () => {
    const baseConfig = {
      enabled: true,
      auto_sync: false,
      preset: "alist",
      base_url: "http://192.168.1.50:5244/dav/",
      remote_folder: "Lucern",
      username: "alice",
      password: "",
      has_password: true,
      allow_lan_webdav: false,
      schema_version: "lucern.sync.v3",
      last_sha256: "",
      last_sync_at: 1700000100,
      last_push_at: 1700000100,
      last_pull_at: null,
      last_status: "ok",
      rolling_backups: [],
    };
    let savedConfig = { ...baseConfig };
    mocks.apiFetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/config") && (!init?.method || init.method === "GET")) {
        return makeJsonResponse(savedConfig);
      }
      if (url.endsWith("/config") && init?.method === "PUT") {
        const parsed = JSON.parse(String(init.body)) as Record<string, unknown>;
        savedConfig = { ...savedConfig, ...parsed };
        return makeJsonResponse(savedConfig);
      }
      if (url.endsWith("/test") && init?.method === "POST") {
        return makeJsonResponse({ ok: true, status: "connected" });
      }
      if (url.endsWith("/push") && init?.method === "POST") {
        return makeJsonResponse({
          ok: true,
          card_count: 12,
          event_count: 20,
          bytes_uploaded: 512,
          pushed_at: 1700000200,
        });
      }
      return makeJsonResponse({});
    });

    const syncEvents: Event[] = [];
    window.addEventListener(WEBDAV_SYNC_UPDATED_EVENT, (ev) => syncEvents.push(ev));

    render(<WebDavSettings />);

    await waitFor(() =>
      expect(screen.getByTestId("webdav-url-input")).toHaveValue(
        "http://192.168.1.50:5244/dav/",
      ),
    );
    expect(screen.getByTestId("webdav-schema-badge")).toHaveTextContent(
      "mobileSync.schemaV3Badge",
    );
    expect(screen.getByTestId("webdav-last-sync-label").textContent).toContain(
      "mobileSync.lastSyncedAt",
    );

    const lanToggle = screen.getByTestId("webdav-allow-lan-toggle");
    expect(lanToggle).toHaveAttribute("aria-checked", "false");
    fireEvent.click(lanToggle);
    expect(lanToggle).toHaveAttribute("aria-checked", "true");

    fireEvent.click(screen.getByTestId("webdav-save-btn"));
    await waitFor(() => expect(syncEvents.length).toBeGreaterThanOrEqual(1));

    const putCall = mocks.apiFetch.mock.calls.find(
      (c) => String(c[0]).endsWith("/config") && c[1]?.method === "PUT",
    );
    expect(JSON.parse(String(putCall?.[1]?.body))).toMatchObject({
      allow_lan_webdav: true,
    });

    fireEvent.click(screen.getByTestId("webdav-test-btn"));
    await waitFor(() =>
      expect(
        mocks.apiFetch.mock.calls.some(
          (c) => String(c[0]).endsWith("/test") && c[1]?.method === "POST",
        ),
      ).toBe(true),
    );
    const testCall = mocks.apiFetch.mock.calls.find(
      (c) => String(c[0]).endsWith("/test") && c[1]?.method === "POST",
    );
    expect(JSON.parse(String(testCall?.[1]?.body))).toMatchObject({
      allow_lan_webdav: true,
    });

    fireEvent.click(screen.getByTestId("webdav-push-btn"));
    await waitFor(() => expect(syncEvents.length).toBeGreaterThanOrEqual(2));
  });

  it("TopbarSyncStatusPill gates on admin/single-user, hides when disabled, refreshes on profile switch, and handles 404 pull -> push cleanly", async () => {
    // 1. Non-admin in multi-user mode must NOT fetch config
    mocks.useAuthStatus.mockReturnValue({
      enabled: true,
      authenticated: true,
      isAdmin: false,
      userId: "student-1",
      activeFamilyProfileId: null,
      statusAvailable: true,
      loading: false,
      learningPolicy: null,
    });
    const { rerender } = render(<TopbarSyncStatusPill />);
    expect(screen.queryByTestId("topbar-sync-status-pill")).toBeNull();
    expect(mocks.apiFetch).not.toHaveBeenCalled();

    // 2. Local single-user with WebDAV disabled -> null
    mocks.useAuthStatus.mockReturnValue({
      enabled: false,
      authenticated: false,
      isAdmin: false,
      userId: "local-admin",
      activeFamilyProfileId: "local-admin",
      statusAvailable: true,
      loading: false,
      learningPolicy: null,
    });
    mocks.apiFetch.mockResolvedValueOnce(
      makeJsonResponse({ enabled: false, last_sync_at: null }),
    );
    rerender(<TopbarSyncStatusPill />);
    await waitFor(() => expect(mocks.apiFetch).toHaveBeenCalledTimes(1));
    expect(screen.queryByTestId("topbar-sync-status-pill")).toBeNull();

    // 3. Enabled WebDAV -> renders pill, re-fetches on profile switch & lucern:webdav-sync-updated, click runs pull (404 tolerated) -> push -> refreshes, and handles errors gently
    cleanup();
    mocks.apiFetch.mockReset();
    let currentTs = Math.floor(Date.now() / 1000) - 180; // 3m ago
    let failPull = false;
    mocks.apiFetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/config") && (!init?.method || init.method === "GET")) {
        return makeJsonResponse({
          enabled: true,
          last_sync_at: currentTs,
        });
      }
      if (url.endsWith("/pull") && init?.method === "POST") {
        if (failPull) {
          return makeJsonResponse({ detail: "WebDAV unreachable" }, 500);
        }
        return makeJsonResponse(
          { detail: "No remote Lucern snapshot exists yet" },
          404,
        );
      }
      if (url.endsWith("/push") && init?.method === "POST") {
        currentTs = Math.floor(Date.now() / 1000);
        return makeJsonResponse({
          ok: true,
          card_count: 3,
          event_count: 3,
          bytes_uploaded: 256,
          pushed_at: currentTs,
        });
      }
      return makeJsonResponse({});
    });

    const view = render(<TopbarSyncStatusPill />);

    const pill = await screen.findByTestId("topbar-sync-status-pill");
    expect(pill).toHaveTextContent("syncStatus.minutesAgo:3");

    // Switching family profile immediately re-fetches WebDAV config for the new profile
    const configCallsBeforeSwitch = mocks.apiFetch.mock.calls.filter(
      (c) => String(c[0]).endsWith("/config"),
    ).length;
    mocks.useAuthStatus.mockReturnValue({
      enabled: false,
      authenticated: false,
      isAdmin: false,
      userId: "fp_child01",
      activeFamilyProfileId: "fp_child01",
      statusAvailable: true,
      loading: false,
      learningPolicy: null,
    });
    view.rerender(<TopbarSyncStatusPill />);
    await waitFor(() =>
      expect(
        mocks.apiFetch.mock.calls.filter((c) => String(c[0]).endsWith("/config"))
          .length,
      ).toBeGreaterThan(configCallsBeforeSwitch),
    );

    // External update event refreshes relative time
    currentTs = Math.floor(Date.now() / 1000) - 7200; // 2h ago
    await act(async () => {
      window.dispatchEvent(new Event(WEBDAV_SYNC_UPDATED_EVENT));
    });
    await waitFor(() =>
      expect(screen.getByTestId("topbar-sync-status-pill")).toHaveTextContent(
        "syncStatus.hoursAgo:2",
      ),
    );

    // Click triggers pull (404 non-fatal) -> push -> refreshes config
    fireEvent.click(screen.getByTestId("topbar-sync-status-pill"));
    await waitFor(() =>
      expect(screen.getByTestId("topbar-sync-status-pill")).toHaveTextContent(
        "syncStatus.justNow",
      ),
    );
    const urlsCalled = mocks.apiFetch.mock.calls.map((c) => String(c[0]));
    expect(urlsCalled).toContain("/api/question-notebook/practice/sync/webdav/pull");
    expect(urlsCalled).toContain("/api/question-notebook/practice/sync/webdav/push");

    // Non-404 pull failure transitions gently to syncFailed
    failPull = true;
    fireEvent.click(screen.getByTestId("topbar-sync-status-pill"));
    await waitFor(() =>
      expect(screen.getByTestId("topbar-sync-status-pill")).toHaveTextContent(
        "syncStatus.syncFailed",
      ),
    );
  });

  it("LocalVoicePacksCard filters out non-voice domains and sorts qwen3-tts first and kokoro second", async () => {
    mocks.apiRequest.mockResolvedValue({
      packs: [
        {
          pack_id: "lucern-tutor-4b",
          asset_domain: "local_llm",
          display_name: { zh: "Tutor 4B", en: "Lucern-Tutor-4B" },
          license_spdx: "Apache-2.0",
          total_bytes: 2_000_000_000,
          sample_rate: 0,
          languages: ["en"],
          runtime_state: { status: "not_installed", downloaded_bytes: 0 },
        },
        {
          pack_id: "kokoro-v1.1-zh-q8",
          asset_domain: "voice_tts",
          display_name: { zh: "Kokoro", en: "Kokoro v1.1" },
          license_spdx: "Apache-2.0",
          total_bytes: 100_000_000,
          sample_rate: 24000,
          languages: ["zh", "en"],
          runtime_state: { status: "not_installed", downloaded_bytes: 0 },
        },
        {
          pack_id: "qwen3-tts-12hz-0.6b",
          asset_domain: "voice_tts",
          display_name: { zh: "Qwen3 TTS", en: "Qwen3 TTS" },
          license_spdx: "Apache-2.0",
          total_bytes: 600_000_000,
          sample_rate: 24000,
          languages: ["zh", "en"],
          runtime_state: { status: "not_installed", downloaded_bytes: 0 },
        },
      ],
      onnx_runtime_available: true,
      os_native_available: true,
    });
    mocks.fetchVoiceLocalPacksV2.mockResolvedValue([
      {
        pack_id: "lucern-vl-8b",
        asset_domain: "local_vlm",
        display_name: { zh: "VL 8B", en: "Lucern-VL-8B" },
        license_spdx: "Apache-2.0",
        total_bytes: 4_000_000_000,
        sample_rate: 0,
        languages: ["en"],
        runtime_state: { status: "not_installed", downloaded_bytes: 0 },
      },
      {
        pack_id: "ocr-formula-v1",
        asset_domain: "ocr_formula",
        display_name: { zh: "OCR", en: "OCR Formula" },
        license_spdx: "MIT",
        total_bytes: 200_000_000,
        sample_rate: 0,
        languages: ["en"],
        runtime_state: { status: "not_installed", downloaded_bytes: 0 },
      },
      {
        pack_id: "briefing-audio-en",
        asset_domain: "audio_briefings",
        display_name: { zh: "Briefing Audio", en: "Briefing Audio" },
        license_spdx: "Apache-2.0",
        total_bytes: 50_000_000,
        sample_rate: 24000,
        languages: ["en"],
        runtime_state: { status: "ready", downloaded_bytes: 50_000_000 },
      },
    ]);

    render(<LocalVoicePacksCard />);

    await screen.findByTestId("local-voice-pack-qwen3-tts-12hz-0.6b");
    expect(screen.queryByTestId("local-voice-pack-lucern-tutor-4b")).toBeNull();
    expect(screen.queryByTestId("local-voice-pack-lucern-vl-8b")).toBeNull();
    expect(screen.queryByTestId("local-voice-pack-ocr-formula-v1")).toBeNull();
    expect(screen.getByTestId("local-voice-pack-kokoro-v1.1-zh-q8")).toBeInTheDocument();
    expect(screen.getByTestId("local-voice-pack-briefing-audio-en")).toBeInTheDocument();

    const cards = screen.getAllByTestId(/^local-voice-pack-(?!error|awaiting|mutex|download|retry)/);
    expect(cards.map((el) => el.getAttribute("data-testid"))).toEqual([
      "local-voice-pack-qwen3-tts-12hz-0.6b",
      "local-voice-pack-kokoro-v1.1-zh-q8",
      "local-voice-pack-briefing-audio-en",
    ]);
  });

  it("enforces zero banned patterns across all T3 production files", () => {
    const webRoot = process.cwd();
    const t3Files = [
      "components/pocket/PocketCaptureStudio.tsx",
      "features/settings/sections/mobile-sync/WebDavSettings.tsx",
      "features/settings/sections/models/LocalVoicePacksCard.tsx",
      "features/sync-status/components/TopbarSyncStatusPill.tsx",
      "features/sync-status/transport/webdav-sync-client.ts",
    ];
    const bannedPatterns = [
      /\bdark:/,
      /\btransition-all\b/,
      /#FFDD00/i,
      /\bas\s+any\b/,
      /@ts-ignore\b/,
      /@ts-expect-error\b/,
      /role=["']dialog["']/,
      /role=["']tooltip["']/,
      /\btext-\[(?:9|10|11)px\]/,
    ];

    for (const rel of t3Files) {
      const content = fs.readFileSync(path.join(webRoot, rel), "utf8");
      for (const pattern of bannedPatterns) {
        expect(content, `${rel} matched ${pattern}`).not.toMatch(pattern);
      }
    }
  });
});
