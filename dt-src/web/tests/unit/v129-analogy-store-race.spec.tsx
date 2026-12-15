import React from "react";
import { act, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { LearningProfileResponse } from "@/features/pedagogy/model/types";

const transportMocks = vi.hoisted(() => ({
  fetchLearningProfile: vi.fn<() => Promise<LearningProfileResponse>>(),
  saveLearningProfile: vi.fn<() => Promise<LearningProfileResponse>>(),
}));

vi.mock("@/features/pedagogy/transport/learning-profile-api", () => ({
  fetchLearningProfile: () => transportMocks.fetchLearningProfile(),
  saveLearningProfile: () => transportMocks.saveLearningProfile(),
}));

import {
  subscribeLearningProfile,
  updateAccountLearningProfile,
  useCognitiveProfile,
} from "@/features/pedagogy/store/cognitive-profile-store";

function makeResp(presets: string[]): LearningProfileResponse {
  const wv = {
    preset: (presets[0] ?? "none") as "none",
    presets: presets as Array<"game_systems" | "music_acoustics">,
    custom_domain: "",
    analogy_strength: "auto" as const,
  };
  return {
    scope: "effective",
    account: {
      initialized: true,
      cognitive_band: "undergrad_exam",
      sub_band: "default",
      ui_surface_preset: "exam_prep",
      show_all_pro_tools: false,
      focus_spoiler_lock: false,
      auto_adapt_mastery: true,
      preferred_name: "",
      use_name_in_tutor: true,
      study_goal: "",
      local_avatar: "",
      learning_worldview: wv,
      pedagogy_rhythm: { feynman_first: "gentle", one_bite: "auto" },
    },
    workspace: {},
    effective: {
      initialized: true,
      cognitive_band: "undergrad_exam",
      sub_band: "default",
      ui_surface_preset: "exam_prep",
      show_all_pro_tools: false,
      focus_spoiler_lock: false,
      auto_adapt_mastery: true,
      preferred_name: "",
      use_name_in_tutor: true,
      study_goal: "",
      local_avatar: "",
      learning_worldview: wv,
      pedagogy_rhythm: { feynman_first: "gentle", one_bite: "auto" },
      has_workspace_override: false,
      source_scope: "account",
    },
  };
}

function StoreProbe({ workspaceId }: { workspaceId: string }) {
  const { worldviewPresets, saving } = useCognitiveProfile(workspaceId);
  return (
    <div>
      <span data-testid="probe-presets">{worldviewPresets.join(",")}</span>
      <span data-testid="probe-saving">{String(saving)}</span>
    </div>
  );
}

describe("cognitive-profile-store out-of-order mutation & refresh race protection", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("ignores stale out-of-order PUT responses and late initial GET so rapid 2-domain toggles never revert", async () => {
    let resolveGet!: (v: LearningProfileResponse) => void;
    let resolvePut1!: (v: LearningProfileResponse) => void;
    let resolvePut2!: (v: LearningProfileResponse) => void;

    transportMocks.fetchLearningProfile.mockImplementation(
      () =>
        new Promise<LearningProfileResponse>((resolve) => {
          resolveGet = resolve;
        }),
    );
    transportMocks.saveLearningProfile
      .mockImplementationOnce(
        () =>
          new Promise<LearningProfileResponse>((resolve) => {
            resolvePut1 = resolve;
          }),
      )
      .mockImplementationOnce(
        () =>
          new Promise<LearningProfileResponse>((resolve) => {
            resolvePut2 = resolve;
          }),
      );

    const ws = "ws-race-test";
    const unsub = subscribeLearningProfile(() => {});
    render(<StoreProbe workspaceId={ws} />);

    // Mount starts GET; immediately fire rapid PUT #1 (1 domain) and PUT #2 (2 domains)
    let p1!: Promise<LearningProfileResponse | null>;
    let p2!: Promise<LearningProfileResponse | null>;
    await act(async () => {
      p1 = updateAccountLearningProfile(
        { learning_worldview: { presets: ["game_systems"] } },
        ws,
      );
      p2 = updateAccountLearningProfile(
        { learning_worldview: { presets: ["game_systems", "music_acoustics"] } },
        ws,
      );
    });

    expect(screen.getByTestId("probe-saving")).toHaveTextContent("true");

    // PUT #2 finishes FIRST, then PUT #1 finishes SECOND (out-of-order), then stale GET finishes LAST
    await act(async () => {
      resolvePut2(makeResp(["game_systems", "music_acoustics"]));
      await p2;
    });

    expect(screen.getByTestId("probe-presets")).toHaveTextContent(
      "game_systems,music_acoustics",
    );
    // PUT #1 is still in flight, so saving stays true until it settles
    expect(screen.getByTestId("probe-saving")).toHaveTextContent("true");

    await act(async () => {
      resolvePut1(makeResp(["game_systems"]));
      await p1;
    });

    expect(screen.getByTestId("probe-saving")).toHaveTextContent("false");
    // Latest 2-domain state MUST NOT be clobbered by stale PUT #1
    expect(screen.getByTestId("probe-presets")).toHaveTextContent(
      "game_systems,music_acoustics",
    );

    // Late initial GET resolving with empty [] MUST NOT clobber newer mutation
    await act(async () => {
      resolveGet(makeResp([]));
      await Promise.resolve();
    });
    expect(screen.getByTestId("probe-presets")).toHaveTextContent(
      "game_systems,music_acoustics",
    );
    unsub();
  });
});
