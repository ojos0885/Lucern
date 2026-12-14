import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import { resolveScholarGreeting } from "@/lib/scholar-greeting";
import { UserAvatar } from "@/components/UserAvatar";
import ProfilePage from "@/app/(utility)/profile/page";
import { ChatWelcomeStage } from "@/features/chat/components/ChatWelcomeStage";

initI18n("zh");

const mocks = vi.hoisted(() => ({
  replace: vi.fn(),
  push: vi.fn(),
  fetchAuthStatus: vi.fn(),
  fetchAllProgress: vi.fn(),
  updateAccount: vi.fn(async (_patch?: unknown) => null),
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

vi.mock("@/features/pedagogy/store/cognitive-profile-store", () => ({
  useCognitiveProfile: () => ({
    data: null,
    loading: false,
    saving: false,
    error: null,
    initialized: true,
    effectiveBand: "undergrad_exam",
    effectiveSubBand: "default",
    effectiveUiPreset: "exam_prep",
    focusSpoilerLock: false,
    autoAdaptMastery: true,
    preferredName: "",
    useNameInTutor: true,
    studyGoal: "",
    localAvatar: "watercolor:owl",
    refresh: vi.fn(),
    hydrateFromSummary: vi.fn(),
    updateAccount: mocks.updateAccount,
    updateWorkspace: vi.fn(),
    clearWorkspaceOverride: vi.fn(),
  }),
  updateAccountLearningProfile: (patch: unknown) => mocks.updateAccount(patch),
}));

describe("v1.2.5 Watercolor Avatar Studio, Scholar Greeting & Profile Desk", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.localStorage.clear();
    mocks.fetchAuthStatus.mockResolvedValue({ enabled: false, authenticated: false });
    mocks.fetchAllProgress.mockResolvedValue({ summaries: [], errors: [] });
  });

  afterEach(() => {
    cleanup();
  });

  it("formats time-of-day greetings cleanly and falls back to null when name is unset", () => {
    const t = (key: string, opts?: Record<string, unknown>) =>
      `${key}:${String(opts?.name ?? "")}`;
    expect(resolveScholarGreeting("", t, 20)).toBeNull();
    expect(resolveScholarGreeting("   ", t, 9)).toBeNull();
    expect(resolveScholarGreeting("阿明", t, 2)).toBe("greeting.lateNight:阿明");
    expect(resolveScholarGreeting("阿明", t, 7)).toBe("greeting.earlyMorning:阿明");
    expect(resolveScholarGreeting("阿明", t, 10)).toBe("greeting.morning:阿明");
    expect(resolveScholarGreeting("阿明", t, 13)).toBe("greeting.noon:阿明");
    expect(resolveScholarGreeting("阿明", t, 16)).toBe("greeting.afternoon:阿明");
    expect(resolveScholarGreeting("阿明", t, 21)).toBe("greeting.evening:阿明");
  });

  it("renders watercolor bookplate and monogram seal avatars cleanly", () => {
    const { container, rerender } = render(
      <UserAvatar username="阿明" avatar="watercolor:lantern" size={48} />,
    );
    const img = container.querySelector("img");
    expect(img).toHaveAttribute("src", "/avatars/watercolor/lantern.webp");

    rerender(<UserAvatar username="阿明" avatar="seal:cinnabar" size={48} />);
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toContain("阿");
  });

  it("persists watercolor avatar, monogram seal, study goal, and nickname to localStorage + backend account profile", async () => {
    render(<ProfilePage />);
    await screen.findByTestId("profile-identity-hero");

    fireEvent.click(screen.getByTestId("profile-watercolor-fox"));
    await waitFor(() =>
      expect(window.localStorage.getItem("deeptutor.scholar.localAvatar")).toBe("watercolor:fox"),
    );
    expect(mocks.updateAccount).toHaveBeenCalledWith({ local_avatar: "watercolor:fox" });

    fireEvent.click(screen.getByTestId("profile-seal-bamboo"));
    await waitFor(() =>
      expect(window.localStorage.getItem("deeptutor.scholar.localAvatar")).toBe("seal:bamboo"),
    );

    fireEvent.click(screen.getByTestId("profile-edit-local-name-btn"));
    fireEvent.change(screen.getByTestId("profile-local-name-input"), {
      target: { value: "阿明" },
    });
    fireEvent.click(screen.getByTestId("profile-local-name-save"));
    expect(screen.getByTestId("profile-display-name")).toHaveTextContent("阿明");
    expect(screen.getByTestId("profile-greeting-preview")).toHaveTextContent("阿明");
    expect(mocks.updateAccount).toHaveBeenCalledWith({ preferred_name: "阿明" });

    const goalInput = screen.getByTestId("profile-study-goal-input");
    fireEvent.change(goalInput, { target: { value: "概率论期末" } });
    fireEvent.blur(goalInput);
    expect(mocks.updateAccount).toHaveBeenCalledWith({ study_goal: "概率论期末" });
  });

  it("lets learner set preferred name inline on ChatWelcomeStage and immediately updates the headline", async () => {
    render(<ChatWelcomeStage needsModelSetup={false} minimalHome showReadingHistory={false} />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      /Start with a book|从教材开始学习/,
    );

    const trigger = await screen.findByTestId("home-set-name-trigger");
    fireEvent.click(trigger);
    fireEvent.change(screen.getByTestId("home-set-name-input"), {
      target: { value: "阿明" },
    });
    fireEvent.click(screen.getByTestId("home-set-name-save"));

    await waitFor(() =>
      expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("阿明"),
    );
    expect(window.localStorage.getItem("deeptutor.scholar.localName")).toBe("阿明");
  });
});
