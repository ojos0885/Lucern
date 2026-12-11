import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) => {
      if (!opts) return key;
      return Object.entries(opts).reduce(
        (acc, [k, v]) => acc.replaceAll(`{{${k}}}`, String(v)),
        key,
      );
    },
    i18n: { language: "en" },
  }),
}));

vi.mock("@/lib/notifications", () => ({
  notify: vi.fn(),
}));

const mockApiRequest = vi.fn();
vi.mock("@/shared/api/typed-client", () => ({
  apiRequest: (...args: unknown[]) => mockApiRequest(...args),
}));

import { AudioOverviewPlayer } from "@/components/voice/AudioOverviewPlayer";
import {
  buildSocraticSegmentPrompt,
  findActiveSegmentIndex,
  formatAudioTimestamp,
  pairAudioWithManifests,
  readResumePositionMs,
  writeResumePositionMs,
  type EpisodeManifest,
} from "@/components/voice/audio-player-types";
import { claimActivePlayback } from "@/components/voice/SpeechButton";
import NoteAudioOptions from "@/components/voice/NoteAudioOptions";
import NoteResult from "@/components/voice/NoteResult";
import {
  buildChecklistFromTurn,
  labelForStage,
} from "@/features/chat/stages/step-checklist-selector";

const SAMPLE_MANIFEST: EpisodeManifest = {
  schema_version: 1,
  episode_id: "ep_test123456",
  title: "Eigenvalues and Diagonalization",
  language: "en",
  pedagogy_mode: "dialogue",
  source_kind: "reading_range",
  duration_ms: 15_000,
  sample_rate: 24_000,
  audio_filename: "ep_test123456.wav",
  audio_mime: "audio/wav",
  voice_engine: "os_native:Microsoft Huihui Desktop",
  voice_degraded: true,
  voice_degraded_notice:
    "Single OS voice detected; differentiating Host/Tutor with 1.0x vs 1.07x pace and 650ms pauses.",
  speakers: {
    host: { label: "Host", voice_id: "Microsoft Huihui Desktop" },
    expert: { label: "Tutor", voice_id: "Microsoft Huihui Desktop" },
  },
  sources: [
    {
      source_id: "S1",
      title: "Linear Algebra Done Right.pdf",
      page_or_timestamp: "p.142",
      locator_href: "/learning/reading/ws_lin_alg?material=rm_1&unit=142",
    },
  ],
  segments: [
    {
      index: 0,
      id: "seg_000",
      speaker: "host",
      kind: "dialogue",
      start_ms: 0,
      end_ms: 6_000,
      pause_after_ms: 650,
      display_text: "When does $Av = \\lambda v$ make a matrix diagonalizable?",
      citations: [
        {
          source_id: "S1",
          page_or_timestamp: "p.142",
          locator_href: "/learning/reading/ws_lin_alg?material=rm_1&unit=142",
          grounded_verified: true,
        },
      ],
    },
    {
      index: 1,
      id: "seg_001",
      speaker: "expert",
      kind: "dialogue",
      start_ms: 6_650,
      end_ms: 14_500,
      pause_after_ms: 500,
      display_text: "Exactly when eigenvectors span the space: $P^{-1}AP = D$.",
      citations: [],
    },
  ],
};

describe("ADR-AUDIO-2.0 Phase 3 AudioOverviewPlayer & convergence", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.localStorage.clear();
  });

  it("binary-searches active segment, formats timestamps, pairs companion manifests, and builds Socratic prompts", () => {
    expect(findActiveSegmentIndex(SAMPLE_MANIFEST.segments, 0)).toBe(0);
    expect(findActiveSegmentIndex(SAMPLE_MANIFEST.segments, 6200)).toBe(0);
    expect(findActiveSegmentIndex(SAMPLE_MANIFEST.segments, 7000)).toBe(1);
    expect(findActiveSegmentIndex(SAMPLE_MANIFEST.segments, 99999)).toBe(1);
    expect(formatAudioTimestamp(65_000)).toBe("01:05");
    expect(formatAudioTimestamp(3_661_000)).toBe("1:01:01");

    const paired = pairAudioWithManifests([
      { filename: "ep_abc123.wav", mime_type: "audio/wav", url: "/files/ep_abc123.wav" },
      {
        filename: "ep_abc123.manifest.json",
        mime_type: "application/json",
        url: "/files/ep_abc123.manifest.json",
      },
      { filename: "notes.md", mime_type: "text/markdown", url: "/files/notes.md" },
    ]);
    expect(paired.manifestByAudioIndex.get(0)?.filename).toBe("ep_abc123.manifest.json");
    expect(paired.consumedManifestIndices.has(1)).toBe(true);
    expect(paired.consumedManifestIndices.has(2)).toBe(false);

    const prompt = buildSocraticSegmentPrompt({
      episodeTitle: SAMPLE_MANIFEST.title,
      segment: SAMPLE_MANIFEST.segments[0],
      sources: SAMPLE_MANIFEST.sources,
      t: (key, opts) => `${key}:${JSON.stringify(opts ?? {})}`,
    });
    expect(prompt).toContain("$Av = \\lambda v$");
    expect(prompt).toContain("Linear Algebra Done Right.pdf p.142");
  });

  it("renders KaTeX transcript, Tier 0 banner, manual scroll lock, playback mutex, and Pause & Ask Tutor without Pocket ZIP link", async () => {
    const onAsk = vi.fn();
    const otherStop = vi.fn();
    const pauseSpy = vi
      .spyOn(HTMLMediaElement.prototype, "pause")
      .mockImplementation(() => {});
    const playSpy = vi
      .spyOn(HTMLMediaElement.prototype, "play")
      .mockImplementation(async () => {});

    // Pre-claim global playback mutex from another component (e.g. SpeechButton)
    claimActivePlayback({}, otherStop);

    render(
      <AudioOverviewPlayer
        audioUrl="/files/ep_test123456.wav"
        manifest={SAMPLE_MANIFEST}
        onAskSegment={onAsk}
      />,
    );

    // 1. Synchronous KaTeX rendering without raw TeX fallback errors
    const player = screen.getByTestId("audio-overview-player");
    expect(player.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(2);

    // 2. Non-blocking Tier 0 degraded notice & hidden Pocket ZIP export link
    expect(screen.getByTestId("audio-tier0-upgrade-banner")).toHaveTextContent("1.07x");
    expect(screen.queryByTestId("audio-export-pocket-btn")).toBeNull();

    // 3. Citation jump href preserved
    const citeLink = screen.getByTestId("audio-citation-0-0") as HTMLAnchorElement;
    expect(citeLink.getAttribute("href")).toBe(
      "/learning/reading/ws_lin_alg?material=rm_1&unit=142",
    );

    // 4. Play claims global mutex and stops other audio
    fireEvent.click(screen.getByTestId("audio-player-play-btn"));
    await waitFor(() => expect(otherStop).toHaveBeenCalledTimes(1));
    expect(playSpy).toHaveBeenCalled();

    // 5. Manual wheel scroll locks auto-scroll and shows Jump-to-active CTA
    fireEvent.wheel(screen.getByTestId("audio-transcript-list"));
    expect(screen.getByTestId("audio-jump-active-btn")).toBeTruthy();
    fireEvent.click(screen.getByTestId("audio-jump-active-btn"));
    expect(screen.queryByTestId("audio-jump-active-btn")).toBeNull();

    // 6. Time update highlights segment 1 via binary search
    const audioEl = screen.getByTestId("audio-overview-element") as HTMLAudioElement;
    Object.defineProperty(audioEl, "currentTime", { value: 8.0, writable: true, configurable: true });
    fireEvent.timeUpdate(audioEl);
    expect(screen.getByTestId("audio-transcript-seg-1").getAttribute("data-active")).toBe("true");

    // 7. Pause & Ask Tutor pauses audio, saves localStorage resume position, and calls onAskSegment
    fireEvent.click(screen.getByTestId("audio-ask-seg-1"));
    expect(pauseSpy).toHaveBeenCalled();
    expect(onAsk).toHaveBeenCalledTimes(1);
    expect(onAsk.mock.calls[0][0]).toContain("$P^{-1}AP = D$");
    expect(readResumePositionMs("ep_test123456")).toBeGreaterThanOrEqual(6650);

    // 8. Keyboard shortcut 'a' triggers Pause & Ask, while IME composition ignores it
    fireEvent.keyDown(player, { key: "a", keyCode: 229 });
    expect(onAsk).toHaveBeenCalledTimes(1);
    fireEvent.keyDown(player, { key: "a" });
    expect(onAsk).toHaveBeenCalledTimes(2);

    writeResumePositionMs("ep_test123456", 0);
    pauseSpy.mockRestore();
    playSpy.mockRestore();
  });

  it("upgrades NoteAudioOptions away from free-text inputs and replaces bare NoteResult <audio controls>", async () => {
    mockApiRequest.mockResolvedValue({
      os_native_voices: [{ id: "Microsoft Huihui Desktop", label: "Microsoft Huihui Desktop" }],
      local_voice_packs: [],
    });

    const onChange = vi.fn();
    const { container } = render(
      <NoteAudioOptions value={{ target_minutes: 3 }} onChange={onChange} />,
    );
    // Physically zero free-text <input> boxes for voice IDs!
    expect(container.querySelectorAll("input").length).toBe(0);
    await waitFor(() =>
      expect(screen.getByTestId("note-audio-host_voice-select").textContent).toContain(
        "Microsoft Huihui Desktop",
      ),
    );
    fireEvent.change(screen.getByTestId("note-audio-mode-select"), {
      target: { value: "exam_drill" },
    });
    expect(onChange).toHaveBeenCalledWith(
      expect.objectContaining({ pedagogy_mode: "exam_drill" }),
    );

    const { container: resContainer } = render(
      <NoteResult
        payload={{
          workspace_items: [
            {
              url: "/files/ep_note1234.wav",
              mime_type: "audio/wav",
              filename: "ep_note1234.wav",
              title: "Lecture Podcast",
            },
            {
              url: "/files/ep_note1234.manifest.json",
              mime_type: "application/json",
              filename: "ep_note1234.manifest.json",
            },
          ],
        }}
      />,
    );
    expect(screen.getByTestId("audio-overview-player")).toBeTruthy();
    // Companion manifest link is paired into player, not duplicated as a raw link
    expect(resContainer.querySelectorAll("a[href*='manifest.json']").length).toBe(0);
    // No ugly native controls bar
    expect(resContainer.querySelector("audio[controls]")).toBeNull();
  });

  it("maps audio_overview 4-stage pipeline cleanly in both zh and en with zero raw underscores", () => {
    expect(labelForStage("retrieving", true)).toBe("整理学习资料与引文");
    expect(labelForStage("script_writing", true)).toBe("编写双人讲解脚本");
    expect(labelForStage("voice_generation", true)).toBe("逐句合成音频");
    expect(labelForStage("publishing", true)).toBe("对齐字幕时间戳并发布");
    expect(labelForStage("voice_generation", false)).toBe("Synthesizing audio lines");

    const steps = buildChecklistFromTurn({
      stageSteps: [{ name: "script_writing", startedAt: 1000, endedAt: null }],
      streaming: true,
      failed: false,
      zh: true,
      nowMs: 2500,
    });
    expect(steps.map((s) => s.title)).toEqual([
      "编写双人讲解脚本",
      "逐句合成音频",
      "对齐字幕时间戳并发布",
    ]);
    expect(steps.every((s) => !s.title.includes("_"))).toBe(true);
  });
});
