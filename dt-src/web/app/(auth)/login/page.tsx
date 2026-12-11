"use client";

import { Suspense, useCallback, useState, useEffect } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { useTranslation } from "react-i18next";
import { TarnLogoMark } from "@/components/common/TarnLogoMark";
import { login, fetchAuthStatus, checkIsFirstUser } from "@/lib/auth";
import {
  inheritLoginHash,
  normalizeInternalReturnPath,
} from "@/shared/auth/return-url";

function LoginPageContent() {
  const { t } = useTranslation();
  const router = useRouter();
  const searchParams = useSearchParams();
  const next = normalizeInternalReturnPath(searchParams.get("next"));
  const resolvedNext = useCallback(
    () =>
      inheritLoginHash(
        next,
        typeof window === "undefined" ? "" : window.location.hash,
      ),
    [next],
  );

  const registered = searchParams.get("registered") === "1";

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [oidcEnabled, setOidcEnabled] = useState(false);
  const [oidcProviderLabel, setOidcProviderLabel] = useState<string | null>(
    null,
  );

  useEffect(() => {
    let alive = true;
    // If already authenticated, skip login
    fetchAuthStatus().then((status) => {
      if (!alive) return;
      if (status?.authenticated) {
        router.replace(resolvedNext());
        return;
      }
      setOidcEnabled(Boolean(status?.oidc_enabled));
      setOidcProviderLabel(
        typeof status?.oidc_provider_label === "string" &&
          status.oidc_provider_label.trim()
          ? status.oidc_provider_label
          : null,
      );
      // No users registered yet — send straight to the registration page
      checkIsFirstUser().then((first) => {
        if (alive && first) router.replace("/register");
      });
    });
    return () => {
      alive = false;
    };
  }, [router, resolvedNext]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setLoading(true);

    const result = await login(username, password);

    if (result.ok) {
      // A password an admin assigned is temporary by definition — send the
      // owner straight to the form rather than letting them settle in with it.
      router.replace(
        result.mustChangePassword ? "/profile?change=1" : resolvedNext(),
      );
    } else {
      setError(result.error ?? t("Login failed"));
      setLoading(false);
    }
  }

  return (
    <div className="w-full max-w-sm">
      {/* Logo / Title */}
      <div className="text-center mb-8">
        <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center">
          <TarnLogoMark size={44} />
        </div>
        <h1 className="font-serif text-2xl font-semibold text-[var(--foreground)] tracking-[0.06em]">
          {t("brand.name")}
        </h1>
        <p className="mt-1 text-sm text-[var(--muted-foreground)]">
          {t("Sign in to your account")}
        </p>
      </div>

      {/* Registered success notice */}
      {registered && (
        <div className="mb-4 rounded-lg border border-green-500/30 bg-green-500/10 px-4 py-3 text-sm text-green-600 dark:text-green-400">
          {t("Account created! Sign in to continue.")}
        </div>
      )}

      {/* Card */}
      <div className="bg-[var(--card)] border border-[var(--border)] rounded-2xl shadow-sm px-8 py-8">
        <form onSubmit={handleSubmit} className="space-y-5">
          {/* Email or username */}
          <div>
            <label
              htmlFor="username"
              className="block text-sm font-medium text-[var(--foreground)] mb-1.5"
            >
              {t("Email or username")}
            </label>
            <input
              id="username"
              type="text"
              autoComplete="username"
              required
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="w-full px-3.5 py-2.5 rounded-lg border border-[var(--border)]
                         bg-[var(--background)] text-[var(--foreground)]
                         placeholder:text-[var(--muted-foreground)]
                         focus:outline-none focus:ring-2 focus:ring-[var(--primary)] focus:border-transparent
                         transition-shadow text-sm"
              placeholder={t("you@example.com")}
            />
          </div>

          {/* Password */}
          <div>
            <label
              htmlFor="password"
              className="block text-sm font-medium text-[var(--foreground)] mb-1.5"
            >
              {t("Password")}
            </label>
            <input
              id="password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full px-3.5 py-2.5 rounded-lg border border-[var(--border)]
                         bg-[var(--background)] text-[var(--foreground)]
                         placeholder:text-[var(--muted-foreground)]
                         focus:outline-none focus:ring-2 focus:ring-[var(--primary)] focus:border-transparent
                         transition-shadow text-sm"
              placeholder="••••••••"
            />
          </div>

          {/* Error message */}
          {error && (
            <p className="text-sm text-red-500 bg-red-500/10 rounded-lg px-3 py-2">
              {error}
            </p>
          )}

          {/* Submit */}
          <button
            type="submit"
            disabled={loading}
            className="w-full py-2.5 px-4 rounded-lg font-medium text-sm
                       bg-[var(--primary)] text-[var(--primary-foreground)]
                       hover:opacity-90 active:opacity-80
                       disabled:opacity-50 disabled:cursor-not-allowed
                       transition-opacity"
          >
            {loading ? t("Signing in…") : t("Sign in")}
          </button>
        </form>

        {oidcEnabled && (
          <div className="mt-5">
            <div className="relative my-4 flex items-center">
              <div className="flex-1 border-t border-[var(--border)]" />
              <span className="px-3 text-xs text-[var(--muted-foreground)]">
                {t("auth.oidcDivider")}
              </span>
              <div className="flex-1 border-t border-[var(--border)]" />
            </div>
            <a
              href={`/api/auth/oidc/login?next=${encodeURIComponent(resolvedNext())}`}
              data-testid="login-oidc-button"
              className="flex w-full items-center justify-center rounded-lg border border-[var(--border)] bg-[var(--secondary)] px-4 py-2.5 text-sm font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]"
            >
              {t("auth.oidcSignIn", {
                provider: oidcProviderLabel || "OIDC",
              })}
            </a>
          </div>
        )}
      </div>

      <p className="mt-6 text-center text-sm text-[var(--muted-foreground)]">
        {t("Don't have an account?")}{" "}
        <Link
          href="/register"
          className="text-[var(--primary)] hover:underline font-medium"
        >
          {t("Create one")}
        </Link>
      </p>

      <p className="mt-3 text-center text-xs text-[var(--muted-foreground)]">
        {t("brand.name")}
      </p>
    </div>
  );
}

export default function LoginPage() {
  const { t } = useTranslation();
  return (
    <Suspense
      fallback={
        <div className="w-full max-w-sm text-center text-sm text-[var(--muted-foreground)]">
          {t("Loading sign in...")}
        </div>
      }
    >
      <LoginPageContent />
    </Suspense>
  );
}
