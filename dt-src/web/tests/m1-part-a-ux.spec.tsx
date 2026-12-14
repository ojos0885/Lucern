import React from "react";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";

const routerReplace = vi.fn();
const routerPush = vi.fn();

const mockState = vi.hoisted(() => ({
  authStatus: {
    enabled: false,
    authenticated: false,
  } as {
    enabled: boolean;
    authenticated: boolean;
    user_id?: string;
    username?: string;
    role?: string;
    avatar?: string;
  },
  profileInfo: {
    id: "user-1",
    username: "alice",
    role: "student",
    avatar: "icon:compass:teal",
    must_change_password: false,
    can_change_password: true,
    created_at: "2026-01-01T00:00:00Z",
  },
  progressSummaries: [] as Array<{
    topic_id: string;
    title: string;
    subject_id?: string | null;
    kp_count: number;
    avg_mastery_pct: number;
    updated_at: string;
  }>,
  apiRequest: vi.fn(),
  setAvatarMarker: vi.fn(async (marker: string) => marker),
  getProfile: vi.fn(),
  logout: vi.fn(async () => undefined),
  notify: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: routerPush, replace: routerReplace }),
  usePathname: () => "/profile",
}));

vi.mock("next/link", () => ({
  default: ({
    href,
    prefetch: _prefetch,
    children,
    ...props
  }: React.AnchorHTMLAttributes<HTMLAnchorElement> & {
    href: string;
    prefetch?: boolean;
  }) => (
    <a href={href} {...props}>
      {children}
    </a>
  ),
}));

vi.mock("@/lib/auth", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/auth")>();
  return {
    ...actual,
    fetchAuthStatus: vi.fn(async () => mockState.authStatus),
    invalidateAuthStatusCache: vi.fn(),
    logout: mockState.logout,
  };
});

vi.mock("@/lib/profile-api", () => ({
  getProfile: () => mockState.getProfile(),
  setAvatarMarker: (marker: string) => mockState.setAvatarMarker(marker),
  uploadAvatarImage: vi.fn(),
  removeAvatarImage: vi.fn(),
  changeOwnPassword: vi.fn(),
  avatarImageUrl: (userId: string, marker: string) => `/api/auth/avatar/${userId}?v=${marker}`,
}));

vi.mock("@/lib/learning-api", () => ({
  fetchAllProgress: vi.fn(async () => ({
    summaries: mockState.progressSummaries,
    errors: [],
  })),
}));

vi.mock("@/features/pedagogy/store/cognitive-profile-store", () => ({
  useCognitiveProfile: () => ({
    effectiveBand: "foundational",
    effectiveSubBand: "senior_high",
    effectiveUiPreset: "exam_prep",
  }),
}));

vi.mock("@/shared/api/typed-client", () => ({
  apiRequest: (...args: unknown[]) => mockState.apiRequest(...args),
}));

vi.mock("@/lib/notifications", () => ({
  notify: (...args: unknown[]) => mockState.notify(...args),
}));

vi.mock("@/lib/feedback-sound", () => ({
  playFeedbackTone: vi.fn(),
}));

import ProfilePage from "@/app/(utility)/profile/page";
import { StudioAccountMenu } from "@/components/sidebar/StudioAccountMenu";
import { LocalVoicePacksCard } from "@/features/settings/sections/models/LocalVoicePacksCard";
import { PdfSnipActions } from "@/components/reading/PdfSnipActions";
import SlideDeckPreview from "@/components/chat/preview/previewers/SlideDeckPreview";

beforeEach(async () => {
  localStorage.clear();
  vi.clearAllMocks();
  mockState.authStatus = { enabled: false, authenticated: false };
  mockState.progressSummaries = [];
  mockState.getProfile.mockResolvedValue(mockState.profileInfo);
  await initI18n("en");
});

afterEach(() => {
  cleanup();
});

describe("M1 Part A — /profile Scholar Profile, StudioAccountMenu, LocalVoicePacksCard & Asset-Studio Strip", () => {
  it("opens /profile in standalone mode without redirecting, edits local nickname & emblem, and hides auth controls", async () => {
    render(<ProfilePage />);

    const hero = await screen.findByTestId("profile-identity-hero");
    expect(hero).toBeInTheDocument();
    expect(routerReplace).not.toHaveBeenCalled();

    expect(screen.getByTestId("profile-avatar-studio")).toBeInTheDocument();
    expect(screen.getByTestId("profile-mastery-overview")).toBeInTheDocument();
    expect(screen.getByTestId("profile-data-sovereignty")).toBeInTheDocument();
    expect(screen.getByTestId("profile-learning-prefs")).toBeInTheDocument();
    expect(screen.getByTestId("profile-watercolor-owl")).toBeInTheDocument();
    expect(screen.getByTestId("profile-seal-cinnabar")).toBeInTheDocument();
    expect(screen.getByTestId("profile-manage-backups-link")).toHaveAttribute(
      "href",
      "/settings/data",
    );
    expect(screen.queryByTestId("profile-auth-session-card")).toBeNull();

    // Edit and persist local scholar nickname in localStorage without calling auth APIs
    fireEvent.click(screen.getByTestId("profile-edit-local-name-btn"));
    const input = screen.getByTestId("profile-local-name-input");
    fireEvent.change(input, { target: { value: "Ada Lovelace" } });
    fireEvent.click(screen.getByTestId("profile-local-name-save"));

    expect(screen.getByTestId("profile-display-name")).toHaveTextContent("Ada Lovelace");
    expect(localStorage.getItem("deeptutor.scholar.localName")).toBe("Ada Lovelace");

    // Pick geometric emblem icon & color locally without calling /api/auth/profile
    fireEvent.click(screen.getByTestId("profile-emblem-icon-compass"));
    fireEvent.click(screen.getByTestId("profile-emblem-color-teal"));
    await waitFor(() => {
      expect(localStorage.getItem("deeptutor.scholar.localAvatar")).toBe("icon:compass:teal");
    });
    expect(mockState.setAvatarMarker).not.toHaveBeenCalled();
  });

  it("mounts auth controls progressively on /profile when auth.enabled is true and redirects unauthenticated users to /login", async () => {
    mockState.authStatus = { enabled: true, authenticated: false };
    render(<ProfilePage />);
    await waitFor(() => {
      expect(routerReplace).toHaveBeenCalledWith("/login");
    });

    cleanup();
    vi.clearAllMocks();
    mockState.authStatus = {
      enabled: true,
      authenticated: true,
      user_id: "user-1",
      username: "alice",
      role: "student",
    };
    mockState.progressSummaries = [
      {
        topic_id: "topic-1",
        title: "High School Math",
        subject_id: "h_math",
        kp_count: 12,
        avg_mastery_pct: 80,
        updated_at: "2026-12-01T00:00:00Z",
      },
    ];

    render(<ProfilePage />);
    await screen.findByTestId("profile-auth-session-card");
    expect(screen.getByTestId("profile-display-name")).toHaveTextContent("alice");
    expect(screen.getByTestId("profile-mastery-overview")).toHaveTextContent("1 active learning paths");
    expect(screen.getByTestId("profile-learning-prefs")).toBeInTheDocument();
  });

  it("portals StudioAccountMenu to document.body outside clipped .dt-studio-rail with /profile first and zero /settings link", async () => {
    render(
      <aside className="dt-studio-rail" data-testid="studio-rail-shell">
        <StudioAccountMenu />
      </aside>,
    );

    const rail = screen.getByTestId("studio-rail-shell");
    fireEvent.click(screen.getByTestId("studio-account-menu-trigger"));

    const menu = await screen.findByTestId("studio-account-menu");
    expect(menu.parentElement).toBe(document.body);
    expect(rail.contains(menu)).toBe(false);
    expect(menu.className).toContain("fixed");

    const items = within(menu).getAllByRole("menuitem");
    expect(items[0]).toHaveAttribute("href", "/profile");
    expect(menu.querySelector('a[href="/settings"]')).toBeNull();
  });

  it("surfaces plain-language errors + Retry on LocalVoicePacksCard for backend error_code and silent drops, while ignoring user cancel", async () => {
    const packBase = {
      pack_id: "kokoro_v1_bilingual",
      display_name: { zh: "Kokoro 双语神经语音包", en: "Kokoro Bilingual Neural Pack" },
      license_spdx: "Apache-2.0",
      total_bytes: 320 * 1024 * 1024,
      sample_rate: 24000,
      languages: ["zh", "en"],
    };

    // 1. Backend returns error_code="insufficient_disk_space" -> plain language, zero raw snake_case, Retry CTA works
    mockState.apiRequest.mockImplementation(async (method: string, route: string) => {
      if (method === "get" && route === "/api/voice/local-packs") {
        return {
          onnx_runtime_available: true,
          os_native_available: true,
          packs: [
            {
              ...packBase,
              runtime_state: {
                status: "not_installed",
                downloaded_bytes: 0,
                error_code: "insufficient_disk_space",
              },
            },
          ],
        };
      }
      if (method === "post" && route === "/api/voice/local-packs/{pack_id}/install") {
        return { ok: true };
      }
      return {};
    });

    render(<LocalVoicePacksCard />);
    const errEl = await screen.findByTestId("local-voice-pack-error-kokoro_v1_bilingual");
    expect(errEl).toHaveAttribute("role", "alert");
    expect(errEl.textContent).not.toMatch(/insufficient_disk_space|download_failed|size_mismatch/);
    expect(errEl.textContent).toMatch(/disk space/i);

    const retryBtn = screen.getByTestId("local-voice-pack-retry-kokoro_v1_bilingual");
    fireEvent.click(retryBtn);
    await waitFor(() => {
      expect(mockState.apiRequest).toHaveBeenCalledWith(
        "post",
        "/api/voice/local-packs/{pack_id}/install",
        { path: { pack_id: "kokoro_v1_bilingual" } },
      );
    });

    // 2. Silent drop: downloading -> not_installed with error_code=null without user cancel
    cleanup();
    vi.clearAllMocks();
    vi.useFakeTimers();
    let pollStep = 0;
    mockState.apiRequest.mockImplementation(async (method: string, route: string) => {
      if (method === "get" && route === "/api/voice/local-packs") {
        pollStep += 1;
        return {
          onnx_runtime_available: true,
          os_native_available: true,
          packs: [
            {
              ...packBase,
              runtime_state:
                pollStep === 1
                  ? { status: "downloading", downloaded_bytes: 1024, error_code: null }
                  : { status: "not_installed", downloaded_bytes: 0, error_code: null },
            },
          ],
        };
      }
      return {};
    });

    render(<LocalVoicePacksCard />);
    await act(async () => {
      await Promise.resolve();
    });
    expect(screen.queryByTestId("local-voice-pack-error-kokoro_v1_bilingual")).toBeNull();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1300);
    });
    const dropErr = screen.getByTestId("local-voice-pack-error-kokoro_v1_bilingual");
    expect(dropErr.textContent).toMatch(/network or proxy/i);
    expect(dropErr.textContent).not.toContain("download_failed");
    expect(screen.getByTestId("local-voice-pack-retry-kokoro_v1_bilingual")).toBeInTheDocument();

    // 3. Explicit user cancel: downloading -> not_installed with error_code=null stays silent
    cleanup();
    vi.clearAllMocks();
    let cancelledOnServer = false;
    mockState.apiRequest.mockImplementation(async (method: string, route: string) => {
      if (method === "get" && route === "/api/voice/local-packs") {
        return {
          onnx_runtime_available: true,
          os_native_available: true,
          packs: [
            {
              ...packBase,
              runtime_state: cancelledOnServer
                ? { status: "not_installed", downloaded_bytes: 0, error_code: null }
                : { status: "downloading", downloaded_bytes: 2048, error_code: null },
            },
          ],
        };
      }
      if (method === "post" && route === "/api/voice/local-packs/{pack_id}/cancel") {
        cancelledOnServer = true;
        return { ok: true };
      }
      return {};
    });

    render(<LocalVoicePacksCard />);
    await act(async () => {
      await Promise.resolve();
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(screen.queryByTestId("local-voice-pack-error-kokoro_v1_bilingual")).toBeNull();
    vi.useRealTimers();

    // 4. loadPacks failure sanitizes /api/... and snake_case and surfaces Retry CTA
    cleanup();
    vi.clearAllMocks();
    mockState.apiRequest.mockRejectedValueOnce(new Error("GET /api/voice/local-packs download_failed"));
    render(<LocalVoicePacksCard />);
    const loadErr = await screen.findByTestId("local-voice-packs-load-error");
    expect(loadErr.textContent).not.toContain("/api/");
    expect(loadErr.textContent).not.toContain("download_failed");
    expect(screen.getByTestId("local-voice-packs-retry-load")).toBeInTheDocument();
  });

  it("removes snip-to-studio-btn from PdfSnipActions while preserving the 6 pure learning snip actions", () => {
    render(
      <PdfSnipActions
        materialId="mat-1"
        materialTitle="Calculus I"
        materialKind="general"
        onSaveExcerpt={vi.fn(async () => true)}
        onDismiss={vi.fn()}
        initialCapture={{
          locator: 12,
          screenRect: { left: 120, top: 180, width: 200, height: 80 },
          normRect: [0.1, 0.2, 0.6, 0.4],
          bbox: [100, 200, 600, 400],
          dataUrl: "data:image/png;base64,iVBORw0KGgo=",
        }}
      />,
    );

    expect(screen.getByTestId("pdf-area-snip-bar")).toBeInTheDocument();
    expect(screen.getByTestId("snip-ask-companion")).toBeInTheDocument();
    expect(screen.getByTestId("snip-academic-translate")).toBeInTheDocument();
    expect(screen.getByTestId("snip-pin-figure")).toBeInTheDocument();
    expect(screen.getByTestId("snip-save-excerpt")).toBeInTheDocument();
    expect(screen.getByTestId("snip-harvest-fsrs")).toBeInTheDocument();
    expect(screen.getByTestId("snip-make-occlusion")).toBeInTheDocument();
    expect(screen.queryByTestId("snip-to-studio-btn")).toBeNull();
    expect(screen.queryByTestId("snip-to-studio-menu")).toBeNull();
  });

  it("renders SlideDeckPreview cleanly without calling getAssetEnvelope or /api/asset-studio/*", () => {
    render(
      <SlideDeckPreview
        filename="physics_lesson.pptx"
        initialSpec={{
          scenario: "paper_journal_club",
          deck_title: "Kinematics",
          slides: [
            {
              index: 1,
              layout: "bullets",
              title: "Uniform Acceleration",
              bullets: ["$v = v_0 + at$"],
              speaker_notes: "Emphasize vector signs.",
              anchors: [],
            },
          ],
        }}
      />,
    );

    expect(screen.getByTestId("slide-deck-stage")).toHaveTextContent("Slide 1 of 1");
    expect(screen.getByTestId("slide-deck-stage")).toHaveTextContent("Uniform Acceleration");
    expect(mockState.apiRequest).not.toHaveBeenCalled();
  });
});
