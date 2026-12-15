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
import { ensureLanguage, initI18n } from "@/i18n/init";
import { AnalogyFeedbackStrip } from "@/features/pedagogy/components/AnalogyFeedbackStrip";
import { CognitiveBandOnboardingStrip } from "@/features/pedagogy/components/CognitiveBandOnboardingStrip";
import { LearningProfileSettingsSection } from "@/features/pedagogy/components/LearningProfileSettingsSection";
import { TurnPostActionBar } from "@/features/chat/messages/TurnPostActionBar";
import ProfilePage from "@/app/(utility)/profile/page";
import type {
  AnalogyFeedbackAction,
  LearningProfileResponse,
  LearningWorldviewPrefs,
} from "@/features/pedagogy/model/types";

const i18n = initI18n("zh");

const mocks = vi.hoisted(() => ({
  replace: vi.fn(),
  push: vi.fn(),
  fetchAuthStatus: vi.fn(),
  fetchAllProgress: vi.fn(),
  updateAccount: vi.fn(async (_patch?: unknown) => null as LearningProfileResponse | null),
  profileState: {
    data: null as LearningProfileResponse | null,
    loading: false,
    saving: false,
    error: null as string | null,
    initialized: true,
    effectiveBand: "undergrad_exam" as const,
    effectiveSubBand: "default" as const,
    effectiveUiPreset: "exam_prep" as const,
    focusSpoilerLock: false,
    autoAdaptMastery: true,
    preferredName: "阿明",
    useNameInTutor: true,
    studyGoal: "",
    localAvatar: "watercolor:owl",
  },
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: mocks.replace, push: mocks.push }),
  usePathname: () => "/profile",
}));

vi.mock("@/lib/auth", () => ({
  AUTH_STATUS_UPDATED_EVENT: "dt:auth-status-updated",
  fetchAuthStatus: () => mocks.fetchAuthStatus(),
  invalidateAuthStatusCache: vi.fn(),
  logout: vi.fn(async () => undefined),
}));

vi.mock("@/hooks/useAuthStatus", () => ({
  useAuthStatus: () => null,
}));

vi.mock("@/lib/profile-api", () => ({
  getProfile: vi.fn(),
  setAvatarMarker: vi.fn(),
  uploadAvatarImage: vi.fn(),
  removeAvatarImage: vi.fn(),
  changeOwnPassword: vi.fn(),
  avatarImageUrl: () => "",
}));

vi.mock("@/lib/learning-api", () => ({
  fetchAllProgress: () => mocks.fetchAllProgress(),
}));

vi.mock("@/features/pedagogy/transport/atlas-packs-api", () => ({
  fetchAtlasPackCatalog: vi.fn(async () => ({ packs: [] })),
  isAtlasPackTaskTerminal: () => true,
  recommendedPacksForBand: () => [],
}));

vi.mock("@/features/pedagogy/hooks/useAtlasPackInstaller", () => ({
  useAtlasPackInstaller: () => ({
    tasksBySubject: {},
    startInstall: vi.fn(),
  }),
}));

vi.mock("@/features/pedagogy/store/cognitive-profile-store", () => ({
  useCognitiveProfile: () => ({
    ...mocks.profileState,
    worldviewPresets:
      mocks.profileState.data?.account?.learning_worldview?.presets ?? [],
    worldviewCustomDomain:
      mocks.profileState.data?.account?.learning_worldview?.custom_domain ?? "",
    analogyStrength:
      mocks.profileState.data?.account?.learning_worldview?.analogy_strength ??
      "auto",
    analogyTelemetry:
      mocks.profileState.data?.account?.learning_worldview?.analogy_telemetry ??
      {},
    refresh: vi.fn(),
    hydrateFromSummary: vi.fn(),
    updateAccount: mocks.updateAccount,
    updateWorkspace: vi.fn(),
    clearWorkspaceOverride: vi.fn(),
  }),
  updateAccountLearningProfile: (patch: unknown) => mocks.updateAccount(patch),
}));

function makeProfileData(
  worldview: LearningWorldviewPrefs = {},
): LearningProfileResponse {
  const effective: LearningProfileResponse["effective"] = {
    initialized: true,
    cognitive_band: "undergrad_exam",
    sub_band: "default",
    ui_surface_preset: "exam_prep",
    show_all_pro_tools: false,
    focus_spoiler_lock: false,
    auto_adapt_mastery: true,
    preferred_name: "阿明",
    use_name_in_tutor: true,
    study_goal: "",
    local_avatar: "watercolor:owl",
    learning_worldview: worldview,
    pedagogy_rhythm: { feynman_first: "gentle", one_bite: "auto" },
    has_workspace_override: false,
    source_scope: "account",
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
      preferred_name: "阿明",
      use_name_in_tutor: true,
      study_goal: "",
      local_avatar: "watercolor:owl",
      learning_worldview: worldview,
      pedagogy_rhythm: { feynman_first: "gentle", one_bite: "auto" },
    },
    workspace: {},
    effective,
  };
}

describe("v1.2.9 Cognitive Analogy Bridge UI", () => {
  beforeEach(async () => {
    vi.clearAllMocks();
    window.localStorage.clear();
    await ensureLanguage("zh");
    await ensureLanguage("en");
    await i18n.changeLanguage("zh");
    mocks.profileState.data = makeProfileData({});
    mocks.fetchAuthStatus.mockResolvedValue({
      enabled: false,
      authenticated: false,
    });
    mocks.fetchAllProgress.mockResolvedValue({ summaries: [], errors: [] });
    // Even if backend save never resolves, local 0-API preview must still switch immediately
    mocks.updateAccount.mockImplementation(() => new Promise(() => {}));
  });

  afterEach(() => {
    cleanup();
  });

  it("CognitiveBandOnboardingStrip switches 0-API local structural analogy preview instantaneously (<150ms) across domains, enforces 2-domain cap, and supports 1-click skip", async () => {
    render(<CognitiveBandOnboardingStrip />);

    expect(
      screen.getByTestId("onboarding-analogy-bridge-step"),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId("onboarding-analogy-preview-idle"),
    ).toBeInTheDocument();

    // 1. Click game_systems -> instant local preview for Eigenvectors + breakdown boundary
    const t0 = performance.now();
    fireEvent.click(screen.getByTestId("onboarding-analogy-domain-game_systems"));
    const elapsed1 = performance.now() - t0;
    expect(elapsed1).toBeLessThan(150);
    expect(
      screen.getByTestId("onboarding-analogy-preview-card"),
    ).toHaveAttribute("data-preview-domain", "game_systems");
    expect(
      screen.getByTestId("onboarding-analogy-preview-concept"),
    ).toHaveTextContent("特征向量");
    expect(
      screen.getByTestId("onboarding-analogy-preview-text").textContent,
    ).toContain("特征向量");
    expect(
      screen.getByTestId("onboarding-analogy-preview-boundary").textContent,
    ).toContain("失效边界");
    expect(screen.getByTestId("onboarding-analogy-count")).toHaveTextContent(
      "1/2",
    );

    // 2. Click music_acoustics -> instant local preview switches to Fourier Transform (2/2)
    const t1 = performance.now();
    fireEvent.click(
      screen.getByTestId("onboarding-analogy-domain-music_acoustics"),
    );
    expect(performance.now() - t1).toBeLessThan(150);
    expect(
      screen.getByTestId("onboarding-analogy-preview-concept"),
    ).toHaveTextContent("傅里叶变换");
    expect(screen.getByTestId("onboarding-analogy-count")).toHaveTextContent(
      "2/2",
    );
    expect(mocks.updateAccount).toHaveBeenLastCalledWith({
      learning_worldview: {
        preset: "game_systems",
        presets: ["game_systems", "music_acoustics"],
        custom_domain: "",
        analogy_strength: "auto",
      },
    });

    // 3. Click 3rd domain (sports_tactics) -> still previews Markov Chains locally,
    //    blocks adding a 3rd domain, and surfaces calm limit hint without extra save
    const callsBeforeLimit = mocks.updateAccount.mock.calls.length;
    fireEvent.click(
      screen.getByTestId("onboarding-analogy-domain-sports_tactics"),
    );
    expect(
      screen.getByTestId("onboarding-analogy-preview-concept"),
    ).toHaveTextContent("马尔可夫链");
    expect(
      screen.getByTestId("onboarding-analogy-limit-hint"),
    ).toBeInTheDocument();
    expect(screen.getByTestId("onboarding-analogy-count")).toHaveTextContent(
      "2/2",
    );
    expect(mocks.updateAccount.mock.calls.length).toBe(callsBeforeLimit);

    // 4. Switch language to English and verify bilingual local preview parity
    await act(async () => {
      await i18n.changeLanguage("en");
    });
    await waitFor(() => {
      expect(
        screen.getByTestId("onboarding-analogy-preview-concept"),
      ).toHaveTextContent("Markov Chains");
    });
    expect(
      screen.getByTestId("onboarding-analogy-preview-boundary").textContent,
    ).toContain("Where it breaks down:");

    // 5. Deselect music_acoustics, select custom -> reveals 60-char input
    fireEvent.click(
      screen.getByTestId("onboarding-analogy-domain-music_acoustics"),
    );
    fireEvent.click(screen.getByTestId("onboarding-analogy-domain-custom"));
    const customInput = screen.getByTestId("onboarding-analogy-custom-input");
    fireEvent.change(customInput, { target: { value: "Sourdough baking" } });
    fireEvent.blur(customInput);
    expect(mocks.updateAccount).toHaveBeenLastCalledWith({
      learning_worldview: {
        preset: "game_systems",
        presets: ["game_systems", "custom"],
        custom_domain: "Sourdough baking",
        analogy_strength: "auto",
      },
    });

    // 6. One-click skip hides optional analogy step cleanly without collapsing onboarding
    fireEvent.click(screen.getByTestId("onboarding-analogy-skip"));
    expect(
      screen.queryByTestId("onboarding-analogy-bridge-step"),
    ).toBeNull();
    expect(
      screen.getByTestId("cognitive-band-card-undergrad_exam"),
    ).toBeInTheDocument();
  });

  it("/profile renders warm multi-select analogy workbench with max-2 cap, custom 60-char input, and 3-tier frequency switch", async () => {
    mocks.updateAccount.mockResolvedValue(null);
    render(<ProfilePage />);
    await screen.findByTestId("profile-learning-prefs");

    expect(
      screen.getByTestId("profile-analogy-domain-workbench"),
    ).toBeInTheDocument();
    expect(screen.getByTestId("profile-analogy-domain-count")).toHaveTextContent(
      "0/2",
    );

    // Select 2 familiar domains
    fireEvent.click(
      screen.getByTestId("profile-analogy-domain-pill-photography_visual"),
    );
    fireEvent.click(
      screen.getByTestId("profile-analogy-domain-pill-finance_strategy"),
    );
    expect(screen.getByTestId("profile-analogy-domain-count")).toHaveTextContent(
      "2/2",
    );
    expect(mocks.updateAccount).toHaveBeenLastCalledWith({
      initialized: true,
      learning_worldview: {
        preset: "photography_visual",
        presets: ["photography_visual", "finance_strategy"],
        custom_domain: "",
        analogy_strength: "auto",
      },
    });

    // Attempting 3rd domain triggers limit hint and never persists 3 items
    const callsBefore3rd = mocks.updateAccount.mock.calls.length;
    fireEvent.click(
      screen.getByTestId("profile-analogy-domain-pill-cooking_everyday"),
    );
    expect(
      screen.getByTestId("profile-analogy-domain-limit-hint"),
    ).toBeInTheDocument();
    expect(mocks.updateAccount.mock.calls.length).toBe(callsBefore3rd);

    // Toggle 3-tier analogy strength switch: frequent -> off -> auto
    fireEvent.click(screen.getByTestId("profile-analogy-strength-frequent"));
    expect(
      screen.getByTestId("profile-analogy-strength-frequent"),
    ).toHaveAttribute("aria-checked", "true");
    expect(mocks.updateAccount).toHaveBeenLastCalledWith({
      initialized: true,
      learning_worldview: {
        preset: "photography_visual",
        presets: ["photography_visual", "finance_strategy"],
        custom_domain: "",
        analogy_strength: "frequent",
      },
    });

    fireEvent.click(screen.getByTestId("profile-analogy-strength-off"));
    expect(screen.getByTestId("profile-analogy-strength-off")).toHaveAttribute(
      "aria-checked",
      "true",
    );
    expect(mocks.updateAccount).toHaveBeenLastCalledWith({
      initialized: true,
      learning_worldview: {
        preset: "photography_visual",
        presets: ["photography_visual", "finance_strategy"],
        custom_domain: "",
        analogy_strength: "off",
      },
    });
  });

  it("LearningProfileSettingsSection displays legacy preset cleanly and persists custom domain + frequency switch", async () => {
    mocks.updateAccount.mockResolvedValue(null);
    mocks.profileState.data = makeProfileData({
      preset: "cafe_ops",
      custom_domain: "",
      analogy_strength: "auto",
    });

    render(<LearningProfileSettingsSection />);

    // Legacy cafe_ops chip is surfaced cleanly so old users never lose sight of their saved domain
    const legacyChip = screen.getByTestId(
      "settings-analogy-domain-pill-cafe_ops",
    );
    expect(legacyChip).toHaveAttribute("aria-pressed", "true");
    expect(
      screen.getByTestId("settings-analogy-domain-count"),
    ).toHaveTextContent("1/2");

    // Add custom as 2nd domain and commit custom text
    fireEvent.click(screen.getByTestId("settings-analogy-domain-pill-custom"));
    const input = screen.getByTestId("settings-analogy-custom-domain-input");
    fireEvent.change(input, { target: { value: "爵士鼓节拍" } });
    fireEvent.keyDown(input, { key: "Enter" });

    await waitFor(() =>
      expect(mocks.updateAccount).toHaveBeenLastCalledWith({
        initialized: true,
        learning_worldview: {
          preset: "cafe_ops",
          presets: ["cafe_ops", "custom"],
          custom_domain: "爵士鼓节拍",
          analogy_strength: "auto",
        },
      }),
    );
  });

  it("AnalogyFeedbackStrip fires all 3 chip callbacks cleanly, tracks pressed state, and respects disabled/controlled props", async () => {
    const onFeedback = vi.fn<(action: AnalogyFeedbackAction) => void>();
    const onHelpful = vi.fn();
    const onSwapAnalogy = vi.fn();
    const onSwitchPureMath = vi.fn();

    const { rerender } = render(
      <AnalogyFeedbackStrip
        onFeedback={onFeedback}
        onHelpful={onHelpful}
        onSwapAnalogy={onSwapAnalogy}
        onSwitchPureMath={onSwitchPureMath}
      />,
    );

    const helpfulBtn = screen.getByTestId("analogy-feedback-helpful");
    const swapBtn = screen.getByTestId("analogy-feedback-swap");
    const pureMathBtn = screen.getByTestId("analogy-feedback-pure_math");

    expect(helpfulBtn).toHaveTextContent("秒懂");
    expect(swapBtn).toHaveTextContent("换个类比");
    expect(pureMathBtn).toHaveTextContent("切回纯数学");

    fireEvent.click(helpfulBtn);
    expect(onFeedback).toHaveBeenCalledWith("helpful");
    expect(onHelpful).toHaveBeenCalledTimes(1);
    expect(helpfulBtn).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("analogy-feedback-status")).toBeInTheDocument();

    fireEvent.click(swapBtn);
    expect(onFeedback).toHaveBeenCalledWith("swap");
    expect(onSwapAnalogy).toHaveBeenCalledTimes(1);
    expect(swapBtn).toHaveAttribute("aria-pressed", "true");
    expect(helpfulBtn).toHaveAttribute("aria-pressed", "false");

    fireEvent.click(pureMathBtn);
    expect(onFeedback).toHaveBeenCalledWith("pure_math");
    expect(onSwitchPureMath).toHaveBeenCalledTimes(1);
    expect(pureMathBtn).toHaveAttribute("aria-pressed", "true");

    // Disabled state blocks clicks
    vi.clearAllMocks();
    rerender(
      <AnalogyFeedbackStrip
        selectedAction="pure_math"
        disabled
        compact
        onFeedback={onFeedback}
        onSwitchPureMath={onSwitchPureMath}
      />,
    );
    fireEvent.click(screen.getByTestId("analogy-feedback-helpful"));
    expect(onFeedback).not.toHaveBeenCalled();
    expect(
      screen.getByTestId("analogy-feedback-pure_math"),
    ).toHaveAttribute("aria-pressed", "true");
  });

  it("/profile surfaces backend validation errors, supports radiogroup arrow keys, and lets users recover after a rejected custom domain", async () => {
    mocks.updateAccount.mockResolvedValue(null);
    mocks.profileState.error = "custom_domain must not contain angle brackets";
    render(<ProfilePage />);
    await screen.findByTestId("profile-learning-prefs");

    expect(screen.getByTestId("profile-analogy-error")).toHaveTextContent(
      "custom_domain must not contain angle brackets",
    );

    // Arrow key navigation moves radiogroup selection cleanly: auto -> frequent -> off
    const autoRadio = screen.getByTestId("profile-analogy-strength-auto");
    autoRadio.focus();
    fireEvent.keyDown(autoRadio, { key: "ArrowRight" });
    expect(
      screen.getByTestId("profile-analogy-strength-frequent"),
    ).toHaveAttribute("aria-checked", "true");

    // Select custom, submit bad value, then clear back to "" and blur -> must still submit recovery payload
    fireEvent.click(screen.getByTestId("profile-analogy-domain-pill-custom"));
    const input = screen.getByTestId("profile-analogy-custom-domain-input");
    fireEvent.change(input, { target: { value: "<bad>" } });
    fireEvent.blur(input);
    const callsAfterBad = mocks.updateAccount.mock.calls.length;
    fireEvent.change(input, { target: { value: "" } });
    fireEvent.blur(input);
    expect(mocks.updateAccount.mock.calls.length).toBe(callsAfterBad + 1);
    expect(mocks.updateAccount).toHaveBeenLastCalledWith(
      expect.objectContaining({
        learning_worldview: expect.objectContaining({
          custom_domain: "",
        }),
      }),
    );

    mocks.profileState.error = null;
  });

  it("CognitiveBandOnboardingStrip flushes unsaved custom domain draft when clicking a band card directly", async () => {
    mocks.updateAccount.mockResolvedValue(makeProfileData({}));
    render(<CognitiveBandOnboardingStrip />);

    fireEvent.click(screen.getByTestId("onboarding-analogy-domain-custom"));
    const customInput = screen.getByTestId("onboarding-analogy-custom-input");
    // Type without blurring, then click band card immediately
    fireEvent.change(customInput, { target: { value: "手冲咖啡" } });
    fireEvent.click(screen.getByTestId("cognitive-band-card-undergrad_exam"));

    await waitFor(() =>
      expect(mocks.updateAccount).toHaveBeenLastCalledWith(
        expect.objectContaining({
          initialized: true,
          cognitive_band: "undergrad_exam",
          learning_worldview: expect.objectContaining({
            presets: ["custom"],
            custom_domain: "手冲咖啡",
          }),
        }),
      ),
    );
  });

  it("TurnPostActionBar mounts AnalogyFeedbackStrip only when analogy_bridge_enabled is true and dispatches telemetry + followups", () => {
    const onPedagogyAction = vi.fn();
    const baseMeta = {
      stage: "direct" as const,
      feynman_skippable: false,
      feynman_skipped: false,
      one_bite_step_index: 0,
      one_bite_estimated_total: null,
      one_bite_has_more: false,
      one_bite_overflow: false,
      next_bite_label: "",
      suppress_micro_check_bar: false,
      effective_band: "undergrad_exam" as const,
      effective_sub_band: "default" as const,
      topic_mastery_level: "intermediate" as const,
      is_cross_domain: false,
      pace_delta: 0,
      suggest_default_update: false,
      suggested_direction: null,
      analogy_bridge_enabled: false,
    };

    const { rerender } = render(
      <TurnPostActionBar
        assistantAnswer={"梯度指向函数增长最快的方向。".repeat(8)}
        isLastAssistant
        turnPedagogyMeta={baseMeta}
        onPedagogyAction={onPedagogyAction}
      />,
    );
    expect(screen.queryByTestId("analogy-feedback-strip")).toBeNull();

    rerender(
      <TurnPostActionBar
        assistantAnswer={"梯度指向函数增长最快的方向。".repeat(8)}
        isLastAssistant
        turnPedagogyMeta={{ ...baseMeta, analogy_bridge_enabled: true }}
        onPedagogyAction={onPedagogyAction}
      />,
    );
    expect(screen.getByTestId("analogy-feedback-strip")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("analogy-feedback-helpful"));
    expect(mocks.updateAccount).toHaveBeenCalledWith({
      analogy_feedback: "helpful",
    });

    fireEvent.click(screen.getByTestId("analogy-feedback-swap"));
    expect(mocks.updateAccount).toHaveBeenCalledWith({
      analogy_feedback: "swap",
    });
    expect(onPedagogyAction).toHaveBeenLastCalledWith(
      expect.objectContaining({
        pedagogyTurn: expect.objectContaining({
          cognitive_lens: "analogy",
          explanation_move: "plain_analogy",
        }),
      }),
    );

    fireEvent.click(screen.getByTestId("analogy-feedback-pure_math"));
    expect(mocks.updateAccount).toHaveBeenCalledWith({
      analogy_feedback: "pure_math",
    });
    expect(onPedagogyAction).toHaveBeenLastCalledWith(
      expect.objectContaining({
        pedagogyTurn: expect.objectContaining({
          explanation_move: "strict_textbook",
        }),
      }),
    );
  });
});
