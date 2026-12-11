import { expect, test } from "@playwright/test";
import { mockUiRuntime } from "./fixtures/ui-runtime";

/** Build a real valid 24 kHz mono 16-bit PCM WAV buffer in pure JS (zero external deps). */
function buildTestWavBuffer(durationSec = 2.0, sampleRate = 24000): Buffer {
  const numSamples = Math.floor(sampleRate * durationSec);
  const dataBytes = numSamples * 2;
  const buf = Buffer.alloc(44 + dataBytes);
  buf.write("RIFF", 0);
  buf.writeUInt32LE(36 + dataBytes, 4);
  buf.write("WAVE", 8);
  buf.write("fmt ", 12);
  buf.writeUInt32LE(16, 16); // PCM chunk size
  buf.writeUInt16LE(1, 20); // PCM format
  buf.writeUInt16LE(1, 22); // mono
  buf.writeUInt32LE(sampleRate, 24);
  buf.writeUInt32LE(sampleRate * 2, 28); // byte rate
  buf.writeUInt16LE(2, 32); // block align
  buf.writeUInt16LE(16, 34); // bits per sample
  buf.write("data", 36);
  buf.writeUInt32LE(dataBytes, 40);
  for (let i = 0; i < numSamples; i += 1) {
    const sample = Math.round(Math.sin((2 * Math.PI * 440 * i) / sampleRate) * 4000);
    buf.writeInt16LE(sample, 44 + i * 2);
  }
  return buf;
}

const E2E_MANIFEST = {
  schema_version: 1,
  episode_id: "ep_e2e12345",
  title: "Eigenvalues & Diagonalization",
  language: "en",
  pedagogy_mode: "dialogue",
  source_kind: "reading_range",
  duration_ms: 2000,
  sample_rate: 24000,
  audio_filename: "ep_e2e12345.wav",
  audio_mime: "audio/wav",
  voice_engine: "os_native:Microsoft Zira Desktop",
  voice_degraded: true,
  voice_degraded_notice:
    "Single OS voice detected; differentiating Host/Tutor via 1.0x vs 1.07x pace and 650ms pauses.",
  speakers: {
    host: { label: "Host", voice_id: "Microsoft Zira Desktop" },
    expert: { label: "Tutor", voice_id: "Microsoft Zira Desktop" },
  },
  sources: [
    {
      source_id: "S1",
      material_id: "rm_lin_alg",
      workspace_id: "ws_lin_alg",
      title: "Linear Algebra Done Right.pdf",
      page_or_timestamp: "p.142",
      locator_href: "/learning/reading/ws_lin_alg?material=rm_lin_alg&unit=142",
    },
  ],
  segments: [
    {
      index: 0,
      id: "seg_000",
      speaker: "host",
      kind: "dialogue",
      start_ms: 0,
      end_ms: 900,
      pause_after_ms: 200,
      display_text: "When does $Av = \\lambda v$ diagonalize a matrix?",
      spoken_text: "When does A v equal lambda v diagonalize a matrix?",
      citations: [
        {
          source_id: "S1",
          material_id: "rm_lin_alg",
          page_or_timestamp: "p.142",
          locator_href: "/learning/reading/ws_lin_alg?material=rm_lin_alg&unit=142",
          grounded_verified: true,
        },
      ],
    },
    {
      index: 1,
      id: "seg_001",
      speaker: "expert",
      kind: "dialogue",
      start_ms: 1100,
      end_ms: 1950,
      pause_after_ms: 50,
      display_text: "Whenever eigenvectors form a basis: $P^{-1}AP = D$.",
      spoken_text: "Whenever eigenvectors form a basis: P inverse A P equals D.",
      citations: [],
    },
  ],
};

test.describe("ADR-AUDIO-2.0 Quiet AudioOverviewPlayer & Local Voice Packs E2E Audit", () => {
  for (const cfg of [
    { name: "mobile-390-light", width: 390, height: 844, theme: "light" as const },
    { name: "desktop-1280-dark", width: 1280, height: 800, theme: "dark" as const },
  ]) {
    test(`renders AudioOverviewPlayer in /chat with 206 Range WAV, KaTeX, Pause & Ask prefill, Pocket ZIP & zero CLS (${cfg.name})`, async ({
      page,
      context,
    }) => {
      await page.setViewportSize({ width: cfg.width, height: cfg.height });
      await mockUiRuntime(context, { theme: cfg.theme, language: "en" });

      const wavBytes = buildTestWavBuffer(2.0, 24000);

      // Register specific session & media routes AFTER mockUiRuntime so they take priority
      await page.route(/\/api\/sessions\/sess_audio_audit(?:\?|$)/, (route) =>
        route.fulfill({
          json: {
            session_id: "sess_audio_audit",
            title: "Eigenvalues Podcast",
            status: "idle",
            messages: [
              {
                id: 101,
                role: "user",
                content: "Create a concise audio overview of eigenvalues.",
                capability: "audio_overview",
                created_at: 1730000000,
              },
              {
                id: 102,
                role: "assistant",
                parent_message_id: 101,
                content: "Your grounded Audio Overview is ready.",
                capability: "audio_overview",
                created_at: 1730000005,
                attachments: [
                  {
                    type: "file",
                    id: "att_wav",
                    filename: "ep_e2e12345.wav",
                    title: "Eigenvalues & Diagonalization",
                    mime_type: "audio/wav",
                    url: "/files/audio-audit/ep_e2e12345.wav",
                    generated: true,
                  },
                  {
                    type: "file",
                    id: "att_manifest",
                    filename: "ep_e2e12345.manifest.json",
                    mime_type: "application/json",
                    url: "/files/audio-audit/ep_e2e12345.manifest.json",
                    generated: true,
                  },
                ],
              },
            ],
          },
        }),
      );

      await page.route(/\/files\/audio-audit\/ep_e2e12345\.manifest\.json/, (route) =>
        route.fulfill({ json: E2E_MANIFEST }),
      );

      await page.route(/\/files\/audio-audit\/ep_e2e12345\.wav/, (route) => {
        const rangeHeader = route.request().headers()["range"];
        if (rangeHeader && /^bytes=\d+-\d*$/.test(rangeHeader)) {
          const [startStr, endStr] = rangeHeader.replace("bytes=", "").split("-");
          const start = Number(startStr);
          const end = endStr ? Math.min(Number(endStr), wavBytes.length - 1) : wavBytes.length - 1;
          const slice = wavBytes.subarray(start, end + 1);
          return route.fulfill({
            status: 206,
            headers: {
              "Content-Type": "audio/wav",
              "Accept-Ranges": "bytes",
              "Content-Range": `bytes ${start}-${end}/${wavBytes.length}`,
              "Content-Length": String(slice.length),
            },
            body: slice,
          });
        }
        return route.fulfill({
          status: 200,
          headers: {
            "Content-Type": "audio/wav",
            "Accept-Ranges": "bytes",
            "Content-Length": String(wavBytes.length),
          },
          body: wavBytes,
        });
      });

      await page.goto("/chat/sess_audio_audit");

      const player = page.getByTestId("audio-overview-player");
      await expect(player).toBeVisible();
      await expect(page.getByTestId("audio-transcript-seg-0")).toBeVisible();

      // 1. Synchronous KaTeX rendering without errors
      expect(await player.locator(".katex").count()).toBeGreaterThanOrEqual(2);
      expect(await player.locator(".katex-error").count()).toBe(0);

      // 2. Primary Play button respects >= 44x44px coarse pointer touch target
      const playBox = await page.getByTestId("audio-player-play-btn").boundingBox();
      expect(playBox?.width ?? 0).toBeGreaterThanOrEqual(44);
      expect(playBox?.height ?? 0).toBeGreaterThanOrEqual(44);

      // 3. Zero horizontal overflow
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect(overflow).toBeLessThanOrEqual(1);

      // 4. Audio element loads real WAV metadata
      await expect
        .poll(async () =>
          page.evaluate(() => {
            const el = document.querySelector<HTMLAudioElement>(
              '[data-testid="audio-overview-element"]',
            );
            return el ? el.duration : 0;
          }),
        )
        .toBeGreaterThan(1.5);

      // 5. Observe player-owned CLS during interactive controls (speed menu + seek + ask)
      await page.evaluate(() => {
        const w = window as unknown as { __audioCls: number };
        w.__audioCls = 0;
        if ("PerformanceObserver" in window) {
          const po = new PerformanceObserver((list) => {
            for (const entry of list.getEntries()) {
              const ls = entry as PerformanceEntry & {
                value?: number;
                hadRecentInput?: boolean;
              };
              if (!ls.hadRecentInput && typeof ls.value === "number") {
                w.__audioCls += ls.value;
              }
            }
          });
          po.observe({ type: "layout-shift" });
        }
      });

      // Open playback speed AnchoredMenu & pick 1.25x
      await page.getByTestId("audio-player-rate-btn").click();
      await expect(page.getByTestId("audio-player-rate-menu")).toBeVisible();
      await page.getByRole("menuitemradio", { name: "1.25×" }).click();
      await expect(page.getByTestId("audio-player-rate-btn")).toContainText("1.25×");

      // Citation link + hidden Pocket ZIP + Tier 0 non-blocking banner
      await expect(page.getByTestId("audio-citation-0-0")).toHaveAttribute(
        "href",
        "/learning/reading/ws_lin_alg?material=rm_lin_alg&unit=142",
      );
      await expect(page.getByTestId("audio-export-pocket-btn")).toHaveCount(0);
      await expect(page.getByTestId("audio-tier0-upgrade-banner")).toBeVisible();

      // Click "Pause & Ask Tutor" on segment 1 -> prefills real /chat composer without auto-sending
      await page.getByTestId("audio-ask-seg-1").click();
      const composerTextarea = page.locator("textarea").first();
      await expect(composerTextarea).toHaveValue(/P\^\{-1\}AP = D/);

      const savedResume = await page.evaluate(() =>
        window.localStorage.getItem("lucern:audio:resume:ep_e2e12345"),
      );
      expect(Number(savedResume)).toBeGreaterThanOrEqual(1100);

      const cls = await page.evaluate(
        () => (window as unknown as { __audioCls: number }).__audioCls,
      );
      expect(cls).toBeLessThanOrEqual(0.005);
    });
  }

  test("renders LocalVoicePacksCard on /settings/voice cleanly with zero overflow", async ({
    page,
    context,
  }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await mockUiRuntime(context, { theme: "light", language: "en" });
    await page.route(/\/api\/voice\/local-packs(?:\?|$)/, (route) =>
      route.fulfill({
        json: {
          packs: [
            {
              pack_id: "kokoro-v1.1-zh-q8",
              display_name: {
                zh: "Kokoro 双语离线语音包 (v1.1-zh)",
                en: "Kokoro Bilingual Offline Voice Pack (v1.1-zh)",
              },
              license_spdx: "Apache-2.0",
              total_bytes: 130_495_025,
              sample_rate: 24000,
              languages: ["zh", "en"],
              runtime_state: {
                status: "not_installed",
                downloaded_bytes: 0,
              },
            },
          ],
          onnx_runtime_available: true,
          os_native_available: true,
        },
      }),
    );

    await page.goto("/settings/voice");
    await expect(page.getByTestId("local-voice-packs-card")).toBeVisible();
    await expect(page.getByTestId("local-voice-pack-kokoro-v1.1-zh-q8")).toContainText(
      "Apache-2.0",
    );
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(1);
  });
});
