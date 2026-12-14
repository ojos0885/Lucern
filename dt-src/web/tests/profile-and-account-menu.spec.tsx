import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import { StudioAccountMenu } from "@/components/sidebar/StudioAccountMenu";
import ProfilePage from "@/app/(utility)/profile/page";

initI18n("en");

const mocks = vi.hoisted(() => ({
  replace: vi.fn(),
  push: vi.fn(),
  fetchAuthStatus: vi.fn(),
  getProfile: vi.fn(),
  setAvatarMarker: vi.fn(),
  fetchAllProgress: vi.fn(),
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
  getProfile: () => mocks.getProfile(),
  setAvatarMarker: (m: string) => mocks.setAvatarMarker(m),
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
    effectiveBand: "foundational",
    effectiveSubBand: "senior_high",
    effectiveUiPreset: "focused_study",
  }),
}));

describe("Item 5: StudioAccountMenu portal & /profile Scholar Profile", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.localStorage.clear();
    mocks.fetchAuthStatus.mockResolvedValue({ enabled: false, authenticated: false });
    mocks.fetchAllProgress.mockResolvedValue({ summaries: [], errors: [] });
  });

  afterEach(() => {
    cleanup();
  });

  it("portals StudioAccountMenu outside .dt-studio-rail with /profile as first menuitem and no /settings", async () => {
    render(
      <div className="dt-studio-rail" style={{ width: 62, overflowY: "auto" }}>
        <StudioAccountMenu />
      </div>,
    );

    await waitFor(() => expect(mocks.fetchAuthStatus).toHaveBeenCalled());
    fireEvent.click(screen.getByTestId("studio-account-menu-trigger"));
    const menu = await screen.findByTestId("studio-account-menu");
    expect(menu).toBeInTheDocument();
    expect(menu.closest(".dt-studio-rail")).toBeNull();
    expect(menu.className).toContain("fixed");

    const items = menu.querySelectorAll('[role="menuitem"]');
    expect(items.length).toBeGreaterThanOrEqual(3);
    expect(items[0].getAttribute("href")).toBe("/profile");
    expect(menu.innerHTML).not.toContain('href="/settings"');
  });

  it("opens /profile in standalone mode without redirecting, saves local nickname & geometric emblem, and hides auth controls", async () => {
    mocks.fetchAuthStatus.mockResolvedValue({ enabled: false, authenticated: false });

    render(<ProfilePage />);

    expect(await screen.findByTestId("profile-identity-hero")).toBeInTheDocument();
    expect(mocks.replace).not.toHaveBeenCalled();

    // Edit and persist local nickname
    fireEvent.click(screen.getByTestId("profile-edit-local-name-btn"));
    fireEvent.change(screen.getByTestId("profile-local-name-input"), {
      target: { value: "Ada Lovelace" },
    });
    fireEvent.click(screen.getByTestId("profile-local-name-save"));
    expect(screen.getByTestId("profile-display-name")).toHaveTextContent("Ada Lovelace");
    expect(window.localStorage.getItem("deeptutor.scholar.localName")).toBe("Ada Lovelace");

    // Pick geometric emblem without calling /api/auth/profile
    fireEvent.click(screen.getByTestId("profile-emblem-icon-compass"));
    await waitFor(() =>
      expect(window.localStorage.getItem("deeptutor.scholar.localAvatar")).toContain("icon:compass:"),
    );
    expect(mocks.setAvatarMarker).not.toHaveBeenCalled();

    // Mastery overview + Data Sovereignty + Learning Preferences + Upload visible; auth controls hidden
    expect(screen.getByTestId("profile-mastery-overview")).toBeInTheDocument();
    expect(screen.getByTestId("profile-manage-backups-link")).toHaveAttribute("href", "/settings/data");
    expect(screen.getByTestId("profile-learning-prefs")).toBeInTheDocument();
    expect(screen.getByTestId("profile-upload-avatar-btn")).toBeInTheDocument();
    expect(screen.queryByTestId("profile-auth-session-card")).toBeNull();
  });

  it("progressively mounts password & session controls when auth.enabled is true", async () => {
    mocks.fetchAuthStatus.mockResolvedValue({ enabled: true, authenticated: true });
    mocks.getProfile.mockResolvedValue({
      id: "u1",
      username: "euler",
      role: "student",
      avatar: "icon:star:slate",
      created_at: "2026-01-01T00:00:00Z",
      can_change_password: true,
      must_change_password: false,
    });

    render(<ProfilePage />);

    expect(await screen.findByTestId("profile-auth-session-card")).toBeInTheDocument();
    expect(screen.getByTestId("profile-display-name")).toHaveTextContent("euler");
    expect(screen.getByTestId("profile-learning-prefs")).toBeInTheDocument();
  });
});
