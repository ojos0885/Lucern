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
  AUTH_STATUS_UPDATED_EVENT,
  cachedAuthStatusSnapshot,
  fetchAuthStatus,
  invalidateAuthStatusCache,
  notifyAuthPrincipalChanged,
  type FamilyProfileSummary,
} from "@/lib/auth";
import { useAuthStatus } from "@/hooks/useAuthStatus";
import {
  FamilyProfilesClientError,
  manageFamilyProfiles,
} from "@/features/family-profiles/transport/family-profiles-client";
import { FamilyProfileSwitcher } from "@/features/family-profiles/components/FamilyProfileSwitcher";
import { FamilyProfilesSettingsCard } from "@/features/family-profiles/components/FamilyProfilesSettingsCard";
import LoginPage from "@/app/(auth)/login/page";

const mocks = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  apiRequest: vi.fn(),
  notify: vi.fn(),
  routerReplace: vi.fn(),
  searchParamsGet: vi.fn<(key: string) => string | null>(() => null),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({
    replace: mocks.routerReplace,
    push: vi.fn(),
    back: vi.fn(),
    forward: vi.fn(),
    refresh: vi.fn(),
    prefetch: vi.fn(),
  }),
  useSearchParams: () => ({
    get: (key: string) => mocks.searchParamsGet(key),
  }),
}));

vi.mock("@/shared/api/client", async (orig) => {
  const actual = await orig<typeof import("@/shared/api/client")>();
  return {
    ...actual,
    apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
    apiUrl: (p: string) => p,
  };
});

vi.mock("@/lib/api", async (orig) => {
  const actual = await orig<typeof import("@/lib/api")>();
  return {
    ...actual,
    apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
    apiUrl: (p: string) => p,
  };
});

vi.mock("@/shared/api/typed-client", () => ({
  apiRequest: (...args: unknown[]) => mocks.apiRequest(...args),
}));

vi.mock("@/lib/notifications", () => ({
  notify: (...args: unknown[]) => mocks.notify(...args),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) => {
      if (opts && typeof opts.provider === "string") {
        return `${key}:${opts.provider}`;
      }
      if (opts && typeof opts.seconds === "number") {
        return `${key}:${opts.seconds}`;
      }
      return typeof opts?.defaultValue === "string" ? opts.defaultValue : key;
    },
    i18n: { language: "en" },
  }),
}));

const TWO_PROFILES: FamilyProfileSummary[] = [
  {
    id: "local-admin",
    name: "Default",
    grade_band: "",
    avatar_color: "terracotta",
    is_default: true,
  },
  {
    id: "fp_a1b2c3d4e5f6",
    name: "Alex",
    grade_band: "junior_high",
    avatar_color: "sage",
    is_default: false,
  },
];

function AuthStatusProbe() {
  const auth = useAuthStatus();
  return (
    <div data-testid="auth-probe">
      {JSON.stringify({
        loading: auth.loading,
        statusAvailable: auth.statusAvailable,
        enabled: auth.enabled,
        userId: auth.userId,
        oidcEnabled: auth.oidcEnabled,
        oidcProviderLabel: auth.oidcProviderLabel,
        familyProfilesEnabled: auth.familyProfilesEnabled,
        activeFamilyProfileId: auth.activeFamilyProfileId,
        profileCount: auth.familyProfiles.length,
        guardianPinSet: auth.guardianPinSet,
      })}
    </div>
  );
}

describe("Batch X2 Track T4 — Family Profiles & OIDC UI", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.searchParamsGet.mockImplementation(() => null);
    invalidateAuthStatusCache();
  });

  afterEach(() => {
    cleanup();
    invalidateAuthStatusCache();
  });

  it("fetchAuthStatus preserves OIDC & family profile fields and useAuthStatus refreshes on notifyAuthPrincipalChanged", async () => {
    mocks.apiRequest
      .mockResolvedValueOnce({
        enabled: false,
        authenticated: true,
        user_id: "local-admin",
        username: "Default",
        role: "admin",
        oidc_enabled: false,
        oidc_provider_label: null,
        family_profiles_enabled: true,
        active_family_profile_id: "local-admin",
        family_profiles: TWO_PROFILES,
        guardian_pin_set: true,
        learning_policy: null,
      })
      .mockResolvedValueOnce({
        enabled: false,
        authenticated: true,
        user_id: "fp_a1b2c3d4e5f6",
        username: "Alex",
        role: "admin",
        oidc_enabled: false,
        oidc_provider_label: null,
        family_profiles_enabled: true,
        active_family_profile_id: "fp_a1b2c3d4e5f6",
        family_profiles: TWO_PROFILES,
        guardian_pin_set: true,
        learning_policy: null,
      });

    const first = await fetchAuthStatus({ force: true });
    expect(first?.family_profiles_enabled).toBe(true);
    expect(first?.active_family_profile_id).toBe("local-admin");
    expect(first?.family_profiles).toHaveLength(2);
    expect(first?.guardian_pin_set).toBe(true);

    render(<AuthStatusProbe />);
    await waitFor(() => {
      expect(screen.getByTestId("auth-probe").textContent).toContain(
        '"activeFamilyProfileId":"local-admin"',
      );
    });

    const eventSpy = vi.fn();
    window.addEventListener(AUTH_STATUS_UPDATED_EVENT, eventSpy);
    act(() => {
      notifyAuthPrincipalChanged();
    });
    expect(cachedAuthStatusSnapshot()).toBeNull();
    expect(eventSpy).toHaveBeenCalled();
    window.removeEventListener(AUTH_STATUS_UPDATED_EVENT, eventSpy);

    await waitFor(() => {
      expect(screen.getByTestId("auth-probe").textContent).toContain(
        '"activeFamilyProfileId":"fp_a1b2c3d4e5f6"',
      );
    });
  });

  it("useAuthStatus re-fetches when invalidateAuthStatusCache fires while an initial request is in flight", async () => {
    let resolveFirst!: (val: unknown) => void;
    const firstPromise = new Promise((resolve) => {
      resolveFirst = resolve;
    });

    mocks.apiRequest
      .mockReturnValueOnce(firstPromise)
      .mockResolvedValueOnce({
        enabled: false,
        authenticated: true,
        user_id: "fp_a1b2c3d4e5f6",
        username: "Alex",
        role: "admin",
        family_profiles_enabled: true,
        active_family_profile_id: "fp_a1b2c3d4e5f6",
        family_profiles: TWO_PROFILES,
        guardian_pin_set: false,
        learning_policy: null,
      });

    render(<AuthStatusProbe />);
    expect(mocks.apiRequest).toHaveBeenCalledTimes(1);

    // Invalidate while the first request is still pending
    act(() => {
      invalidateAuthStatusCache();
    });

    // Superseded first request settles; hook must trigger fresh fetch rather than sticking on statusAvailable: false
    await act(async () => {
      resolveFirst({
        enabled: false,
        authenticated: true,
        user_id: "local-admin",
        username: "Default",
        role: "admin",
        family_profiles: TWO_PROFILES,
        learning_policy: null,
      });
      await Promise.resolve();
    });

    await waitFor(() => {
      expect(screen.getByTestId("auth-probe").textContent).toContain(
        '"statusAvailable":true',
      );
      expect(screen.getByTestId("auth-probe").textContent).toContain(
        '"activeFamilyProfileId":"fp_a1b2c3d4e5f6"',
      );
    });
    expect(mocks.apiRequest).toHaveBeenCalledTimes(2);
  });

  it("manageFamilyProfiles posts to /api/auth/family-profiles, refreshes cache & webdav pill on success, and parses real backend 403 PIN errors", async () => {
    mocks.apiFetch.mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          ok: true,
          action: "switch",
          active_profile_id: "fp_a1b2c3d4e5f6",
        }),
        { status: 200 },
      ),
    );

    const authSpy = vi.fn();
    const webdavSpy = vi.fn();
    window.addEventListener(AUTH_STATUS_UPDATED_EVENT, authSpy);
    window.addEventListener("lucern:webdav-sync-updated", webdavSpy);
    const res = await manageFamilyProfiles({
      action: "switch",
      profile_id: "fp_a1b2c3d4e5f6",
    });
    window.removeEventListener(AUTH_STATUS_UPDATED_EVENT, authSpy);
    window.removeEventListener("lucern:webdav-sync-updated", webdavSpy);

    expect(res.ok).toBe(true);
    expect(authSpy).toHaveBeenCalledTimes(1);
    expect(webdavSpy).toHaveBeenCalledTimes(1);
    expect(mocks.apiFetch).toHaveBeenCalledWith(
      "/api/auth/family-profiles",
      expect.objectContaining({
        method: "POST",
        skipAuthRedirect: true,
      }),
    );

    // Real backend HTTPException shape from auth.py:1093-1100 (no detail.message)
    mocks.apiFetch.mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          detail: {
            error_code: "GUIDANCE_PIN_INVALID",
            message_zh: "家长 PIN 校验失败",
            retry_after_seconds: null,
          },
        }),
        { status: 403 },
      ),
    );

    let caught: unknown = null;
    try {
      await manageFamilyProfiles({
        action: "delete",
        profile_id: "fp_a1b2c3d4e5f6",
        guardian_pin: "0000",
      });
    } catch (err) {
      caught = err;
    }
    expect(caught).toBeInstanceOf(FamilyProfilesClientError);
    expect((caught as FamilyProfilesClientError).errorCode).toBe(
      "GUIDANCE_PIN_INVALID",
    );
    expect((caught as FamilyProfilesClientError).messageZh).toBe(
      "家长 PIN 校验失败",
    );
    expect((caught as FamilyProfilesClientError).retryAfterSeconds).toBe(0);
  });

  it("FamilyProfileSwitcher renders null in single-user or auth-enabled mode and opens accessible menu for 2+ profiles", async () => {
    // Case 1: single profile -> null
    mocks.apiRequest.mockResolvedValueOnce({
      enabled: false,
      authenticated: true,
      user_id: "local-admin",
      username: "Default",
      role: "admin",
      family_profiles_enabled: false,
      active_family_profile_id: "local-admin",
      family_profiles: [TWO_PROFILES[0]],
    });
    const { container } = render(<FamilyProfileSwitcher />);
    await waitFor(() => expect(mocks.apiRequest).toHaveBeenCalledTimes(1));
    expect(container.firstChild).toBeNull();
    cleanup();

    // Case 2: auth enabled -> null
    invalidateAuthStatusCache();
    mocks.apiRequest.mockResolvedValueOnce({
      enabled: true,
      authenticated: true,
      user_id: "u-1",
      username: "Admin",
      role: "admin",
      family_profiles_enabled: true,
      active_family_profile_id: "local-admin",
      family_profiles: TWO_PROFILES,
    });
    const { container: authContainer } = render(<FamilyProfileSwitcher />);
    await waitFor(() => expect(mocks.apiRequest).toHaveBeenCalledTimes(2));
    expect(authContainer.firstChild).toBeNull();
    cleanup();

    // Case 3: 2 profiles in local mode -> switcher opens menu and switches profile
    invalidateAuthStatusCache();
    mocks.apiRequest
      .mockResolvedValueOnce({
        enabled: false,
        authenticated: true,
        user_id: "local-admin",
        username: "Default",
        role: "admin",
        family_profiles_enabled: true,
        active_family_profile_id: "local-admin",
        family_profiles: TWO_PROFILES,
      })
      .mockResolvedValueOnce({
        enabled: false,
        authenticated: true,
        user_id: "fp_a1b2c3d4e5f6",
        username: "Alex",
        role: "admin",
        family_profiles_enabled: true,
        active_family_profile_id: "fp_a1b2c3d4e5f6",
        family_profiles: TWO_PROFILES,
      });
    mocks.apiFetch.mockResolvedValueOnce(
      new Response(JSON.stringify({ ok: true, action: "switch" }), {
        status: 200,
      }),
    );

    render(<FamilyProfileSwitcher />);
    const trigger = await screen.findByTestId("family-profile-switcher-trigger");
    expect(trigger).toHaveTextContent("Default");

    fireEvent.click(trigger);
    const menu = screen.getByTestId("family-profile-switcher-menu");
    expect(menu).toHaveAttribute("role", "menu");
    expect(screen.queryByRole("dialog")).toBeNull();

    const link = screen.getByTestId("family-profile-manage-link");
    expect(link).toHaveAttribute("href", "/settings/appearance");

    fireEvent.click(screen.getByTestId("family-profile-option-fp_a1b2c3d4e5f6"));
    await waitFor(() => {
      expect(mocks.apiFetch).toHaveBeenCalledWith(
        "/api/auth/family-profiles",
        expect.objectContaining({
          method: "POST",
          body: JSON.stringify({
            action: "switch",
            profile_id: "fp_a1b2c3d4e5f6",
          }),
        }),
      );
    });
  });

  it("FamilyProfilesSettingsCard enforces boundary note, protects default profile, and uses inline 4-digit PIN (no dialog)", async () => {
    mocks.apiRequest.mockResolvedValue({
      enabled: false,
      authenticated: true,
      user_id: "local-admin",
      username: "Default",
      role: "admin",
      family_profiles_enabled: true,
      active_family_profile_id: "local-admin",
      family_profiles: TWO_PROFILES,
      guardian_pin_set: true,
    });
    mocks.apiFetch.mockResolvedValue(
      new Response(JSON.stringify({ ok: true }), { status: 200 }),
    );

    render(<FamilyProfilesSettingsCard />);

    expect(
      await screen.findByTestId("family-profiles-settings-section"),
    ).toBeInTheDocument();
    expect(screen.getByTestId("family-profiles-boundary-note")).toHaveTextContent(
      "familyProfiles.boundaryNote",
    );
    expect(screen.getByTestId("family-profiles-pin-hint")).toHaveTextContent(
      "familyProfiles.pinRequiredHint",
    );

    // Default profile cannot be deleted
    expect(screen.queryByTestId("family-profile-delete-local-admin")).toBeNull();
    expect(
      screen.getByTestId("family-profile-delete-fp_a1b2c3d4e5f6"),
    ).toBeInTheDocument();

    // Open inline create form with 4-digit guardian PIN input
    fireEvent.click(screen.getByTestId("family-profile-add-btn"));
    expect(screen.queryByRole("dialog")).toBeNull();

    fireEvent.change(screen.getByTestId("family-profile-create-name"), {
      target: { value: "Sam" },
    });
    fireEvent.change(screen.getByTestId("family-profile-create-grade"), {
      target: { value: "primary" },
    });
    const pinInput = screen.getByTestId(
      "family-profile-guardian-pin-input",
    ) as HTMLInputElement;
    expect(pinInput.type).toBe("password");
    expect(pinInput.inputMode).toBe("numeric");
    expect(pinInput.maxLength).toBe(4);
    fireEvent.change(pinInput, { target: { value: "12ab34" } });
    expect(pinInput.value).toBe("1234");

    fireEvent.click(screen.getByTestId("family-profile-create-save"));
    await waitFor(() => {
      expect(mocks.apiFetch).toHaveBeenCalledWith(
        "/api/auth/family-profiles",
        expect.objectContaining({
          method: "POST",
          body: JSON.stringify({
            action: "create",
            name: "Sam",
            grade_band: "primary",
            avatar_color: "terracotta",
            guardian_pin: "1234",
          }),
        }),
      );
    });

    // Inline delete with guardian PIN (no dialog)
    fireEvent.click(screen.getByTestId("family-profile-delete-fp_a1b2c3d4e5f6"));
    expect(screen.queryByRole("dialog")).toBeNull();
    const deletePin = screen.getByTestId("family-profile-delete-pin-input");
    fireEvent.change(deletePin, { target: { value: "1234" } });
    fireEvent.click(
      screen.getByTestId("family-profile-confirm-delete-fp_a1b2c3d4e5f6"),
    );

    await waitFor(() => {
      expect(mocks.apiFetch).toHaveBeenCalledWith(
        "/api/auth/family-profiles",
        expect.objectContaining({
          method: "POST",
          body: JSON.stringify({
            action: "delete",
            profile_id: "fp_a1b2c3d4e5f6",
            guardian_pin: "1234",
          }),
        }),
      );
    });

    // Real backend 403 PIN errors render localized i18n keys instead of raw error_code
    mocks.apiFetch
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            detail: {
              error_code: "GUIDANCE_PIN_INVALID",
              message_zh: "家长 PIN 校验失败",
              retry_after_seconds: null,
            },
          }),
          { status: 403 },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            detail: {
              error_code: "GUIDANCE_PIN_LOCKED_COOLDOWN",
              message_zh: "连续输错过多，请稍后再试",
              retry_after_seconds: 45,
            },
          }),
          { status: 403 },
        ),
      );

    fireEvent.click(screen.getByTestId("family-profile-delete-fp_a1b2c3d4e5f6"));
    fireEvent.change(screen.getByTestId("family-profile-delete-pin-input"), {
      target: { value: "0000" },
    });
    fireEvent.click(
      screen.getByTestId("family-profile-confirm-delete-fp_a1b2c3d4e5f6"),
    );

    const invalidAlert = await screen.findByTestId("family-profiles-error");
    expect(invalidAlert).toHaveTextContent("b2b.guidance.pinInvalidError");
    expect(invalidAlert.textContent).not.toContain("GUIDANCE_PIN_INVALID");

    fireEvent.click(
      screen.getByTestId("family-profile-confirm-delete-fp_a1b2c3d4e5f6"),
    );
    await waitFor(() => {
      expect(screen.getByTestId("family-profiles-error")).toHaveTextContent(
        "b2b.guidance.pinCooldownError:45",
      );
    });
  });

  it("LoginPage renders 0 OIDC nodes when disabled and renders OIDC link when enabled", async () => {
    mocks.apiFetch.mockResolvedValue(
      new Response(JSON.stringify({ is_first_user: false }), { status: 200 }),
    );
    mocks.apiRequest.mockResolvedValueOnce({
      enabled: true,
      authenticated: false,
      oidc_enabled: false,
      oidc_provider_label: null,
    });

    render(<LoginPage />);
    await waitFor(() => expect(mocks.apiRequest).toHaveBeenCalledTimes(1));
    expect(screen.queryByTestId("login-oidc-button")).toBeNull();
    cleanup();

    invalidateAuthStatusCache();
    mocks.searchParamsGet.mockImplementation((key) =>
      key === "next" ? "/chat" : null,
    );
    mocks.apiRequest.mockResolvedValueOnce({
      enabled: true,
      authenticated: false,
      oidc_enabled: true,
      oidc_provider_label: "Campus SSO",
    });

    render(<LoginPage />);
    const oidcBtn = await screen.findByTestId("login-oidc-button");
    expect(oidcBtn).toHaveAttribute("href", "/api/auth/oidc/login?next=%2Fchat");
    expect(oidcBtn).toHaveTextContent("auth.oidcSignIn:Campus SSO");
  });
});
