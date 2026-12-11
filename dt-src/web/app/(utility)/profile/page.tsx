"use client";

import { FeaturePage, PageHeader } from "@/components/layout/FeaturePage";
import dynamic from "next/dynamic";
import { createElement, useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Check,
  HardDrive,
  ImageUp,
  KeyRound,
  Lock,
  LogOut,
  Pencil,
  ShieldCheck,
  Trash2,
  Users,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { fetchAuthStatus, invalidateAuthStatusCache, logout } from "@/lib/auth";
import {
  changeOwnPassword,
  getProfile,
  removeAvatarImage,
  setAvatarMarker,
  uploadAvatarImage,
  type ProfileInfo,
} from "@/lib/profile-api";
import {
  AVATAR_COLOR_NAMES,
  AVATAR_COLORS,
  AVATAR_ICON_NAMES,
  AVATAR_ICONS,
  fallbackAvatarFor,
  UserAvatar,
} from "@/components/UserAvatar";
import { parseAvatarMarker } from "@/lib/avatar";
import { formatDate, type Language } from "@/lib/datetime";
import { accountRoleLabelKey } from "@/lib/account-role";
import { playFeedbackTone } from "@/lib/feedback-sound";
import {
  getLocalScholarAvatarMarker,
  getLocalScholarName,
  LOCAL_SCHOLAR_AVATAR_EVENT,
  LOCAL_SCHOLAR_NAME_EVENT,
  setLocalScholarAvatarMarker,
  setLocalScholarName,
} from "@/lib/scholar-avatar-marker";
import { useCognitiveProfile } from "@/features/pedagogy/store/cognitive-profile-store";
import {
  STEM_ATLAS_SUBJECTS,
  STEM_GRADE_BANDS,
} from "@/features/pedagogy/data/stem-atlas-catalog";
import { fetchAllProgress, type ProgressSummary } from "@/lib/learning-api";

const WeeklyFocusSummaryCardLazy = dynamic(
  () => import("@/features/focus-ledger/components/WeeklyFocusSummaryCard"),
  { ssr: false },
);

const AVATAR_OUTPUT_SIZE = 256;
const MAX_SOURCE_BYTES = 20 * 1024 * 1024;

/** Center-crop to a square and downscale; canvas re-encode also strips EXIF. */
async function cropToSquareBlob(file: File): Promise<Blob> {
  let source: CanvasImageSource;
  let width: number;
  let height: number;
  try {
    const bitmap = await createImageBitmap(file, {
      imageOrientation: "from-image",
    });
    source = bitmap;
    width = bitmap.width;
    height = bitmap.height;
  } catch {
    const url = URL.createObjectURL(file);
    try {
      const image = await new Promise<HTMLImageElement>((resolve, reject) => {
        const el = new Image();
        el.onload = () => resolve(el);
        el.onerror = () => reject(new Error("Could not decode image"));
        el.src = url;
      });
      source = image;
      width = image.naturalWidth;
      height = image.naturalHeight;
    } finally {
      URL.revokeObjectURL(url);
    }
  }
  if (!width || !height) throw new Error("Could not decode image");

  const side = Math.min(width, height);
  const canvas = document.createElement("canvas");
  canvas.width = AVATAR_OUTPUT_SIZE;
  canvas.height = AVATAR_OUTPUT_SIZE;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("Could not decode image");
  ctx.drawImage(
    source,
    (width - side) / 2,
    (height - side) / 2,
    side,
    side,
    0,
    0,
    AVATAR_OUTPUT_SIZE,
    AVATAR_OUTPUT_SIZE,
  );
  if (typeof ImageBitmap !== "undefined" && source instanceof ImageBitmap) {
    source.close();
  }

  const toBlob = (type: string, quality?: number) =>
    new Promise<Blob | null>((resolve) =>
      canvas.toBlob(resolve, type, quality),
    );
  const blob =
    (await toBlob("image/webp", 0.85)) ?? (await toBlob("image/png"));
  if (!blob) throw new Error("Could not encode image");
  return blob;
}

export default function ProfilePage() {
  const router = useRouter();
  const { t, i18n } = useTranslation();
  const zh = Boolean(i18n.language?.toLowerCase().startsWith("zh"));

  const [authEnabled, setAuthEnabled] = useState(false);
  const [profile, setProfile] = useState<ProfileInfo | null>(null);
  const [localAvatar, setLocalAvatar] = useState<string>("icon:sparkles:storybook");
  const [localName, setLocalName] = useState<string>("");
  const [editingName, setEditingName] = useState(false);
  const [nameDraft, setNameDraft] = useState("");
  const [progressSummaries, setProgressSummaries] = useState<ProgressSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [passwordBusy, setPasswordBusy] = useState(false);
  const [passwordNotice, setPasswordNotice] = useState<string | null>(null);
  const [passwordError, setPasswordError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const { effectiveBand, effectiveSubBand } = useCognitiveProfile();

  useEffect(() => {
    setLocalAvatar(getLocalScholarAvatarMarker());
    setLocalName(getLocalScholarName());
    const syncAvatar = () => setLocalAvatar(getLocalScholarAvatarMarker());
    const syncName = () => setLocalName(getLocalScholarName());
    window.addEventListener(LOCAL_SCHOLAR_AVATAR_EVENT, syncAvatar);
    window.addEventListener(LOCAL_SCHOLAR_NAME_EVENT, syncName);
    return () => {
      window.removeEventListener(LOCAL_SCHOLAR_AVATAR_EVENT, syncAvatar);
      window.removeEventListener(LOCAL_SCHOLAR_NAME_EVENT, syncName);
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [status, progressRes] = await Promise.all([
          fetchAuthStatus().catch(() => null),
          fetchAllProgress().catch(() => null),
        ]);
        if (cancelled) return;
        if (progressRes?.summaries) {
          setProgressSummaries(progressRes.summaries);
        }
        if (!status?.enabled) {
          setAuthEnabled(false);
          setLocalAvatar(getLocalScholarAvatarMarker());
          setLocalName(getLocalScholarName());
          return;
        }
        setAuthEnabled(true);
        if (!status.authenticated) {
          router.replace("/login");
          return;
        }
        const info = await getProfile();
        if (!cancelled) {
          setProfile(info);
        }
      } catch {
        if (!cancelled) setError(t("Failed to load profile"));
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [router, t]);

  const applyMarker = useCallback(
    async (marker: string) => {
      setBusy(true);
      setError(null);
      try {
        if (!authEnabled) {
          setLocalScholarAvatarMarker(marker);
          setLocalAvatar(marker);
          playFeedbackTone("hit", true);
          return;
        }
        const saved = await setAvatarMarker(marker);
        setProfile((prev) => (prev ? { ...prev, avatar: saved } : prev));
        setLocalScholarAvatarMarker(saved);
        setLocalAvatar(saved);
        invalidateAuthStatusCache();
        playFeedbackTone("hit", true);
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      } finally {
        setBusy(false);
      }
    },
    [authEnabled],
  );

  const handleSaveLocalName = useCallback(() => {
    const trimmed = nameDraft.trim().slice(0, 48);
    setLocalScholarName(trimmed);
    setLocalName(trimmed);
    setEditingName(false);
  }, [nameDraft]);

  const handleUpload = useCallback(
    async (file: File) => {
      if (!authEnabled) return;
      setBusy(true);
      setError(null);
      try {
        if (file.size > MAX_SOURCE_BYTES) {
          throw new Error(t("Image is too large"));
        }
        const blob = await cropToSquareBlob(file);
        const marker = await uploadAvatarImage(blob);
        setProfile((prev) => (prev ? { ...prev, avatar: marker } : prev));
        invalidateAuthStatusCache();
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      } finally {
        setBusy(false);
        if (fileInputRef.current) fileInputRef.current.value = "";
      }
    },
    [authEnabled, t],
  );

  const handleRemoveImage = useCallback(async () => {
    if (!authEnabled) return;
    setBusy(true);
    setError(null);
    try {
      await removeAvatarImage();
      setProfile((prev) => (prev ? { ...prev, avatar: "" } : prev));
      invalidateAuthStatusCache();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }, [authEnabled]);

  const handleSignOut = useCallback(async () => {
    await logout();
    router.replace("/login");
  }, [router]);

  const handleChangePassword = useCallback(async () => {
    setPasswordNotice(null);
    setPasswordError(null);
    if (newPassword.length < 8) {
      setPasswordError(t("Password must be at least 8 characters"));
      return;
    }
    if (newPassword !== confirmPassword) {
      setPasswordError(t("Passwords do not match"));
      return;
    }
    setPasswordBusy(true);
    try {
      await changeOwnPassword(currentPassword, newPassword);
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      setPasswordNotice(t("Password updated"));
      setProfile((previous) =>
        previous ? { ...previous, must_change_password: false } : previous,
      );
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      if (message === "Current password is incorrect") {
        setPasswordError(t("Current password is incorrect"));
      } else {
        setPasswordError(message || t("Failed to change password"));
      }
    } finally {
      setPasswordBusy(false);
    }
  }, [confirmPassword, currentPassword, newPassword, t]);

  const defaultScholarName = t("profile.localDefaultName", {
    defaultValue: "Local Scholar",
  });
  const displayName =
    authEnabled && profile ? profile.username : localName || defaultScholarName;
  const activeAvatarMarker =
    authEnabled && profile ? profile.avatar : localAvatar;
  const descriptor = parseAvatarMarker(activeAvatarMarker);
  const hasImage = authEnabled && descriptor.kind === "image";
  const fallback = fallbackAvatarFor(displayName);
  const selectedIcon =
    descriptor.kind === "icon"
      ? descriptor.icon
      : !hasImage
        ? fallback.icon
        : null;
  const selectedColor =
    descriptor.kind === "icon"
      ? descriptor.color
      : !hasImage
        ? fallback.color
        : null;
  const activeColorForClick =
    descriptor.kind === "icon" ? descriptor.color : fallback.color;

  const isAdmin = authEnabled && profile?.role === "admin";
  const lang: Language = zh ? "zh" : "en";
  const joinedDate =
    authEnabled && profile?.created_at ? new Date(profile.created_at) : null;
  const joined =
    joinedDate && !Number.isNaN(joinedDate.getTime())
      ? formatDate(joinedDate, lang)
      : null;

  const studyStageLabel = useMemo(() => {
    if (effectiveBand === "foundational") {
      return effectiveSubBand === "senior_high"
        ? `${t("cognitive.band.foundational.title")} · ${t("cognitive.band.foundationalSenior.label")}`
        : `${t("cognitive.band.foundational.title")} · ${t("cognitive.band.foundationalJunior.label")}`;
    }
    if (effectiveBand === "research_pro") {
      return t("cognitive.band.researchPro.title");
    }
    return t("cognitive.band.undergradExam.title");
  }, [effectiveBand, effectiveSubBand, t]);

  const activePathCount = progressSummaries.length;
  const totalStudiedPoints = progressSummaries.reduce(
    (sum, item) => sum + (item.kp_count || 0),
    0,
  );
  const averageMasteryPct =
    activePathCount > 0
      ? Math.round(
          progressSummaries.reduce(
            (sum, item) => sum + (item.avg_mastery_pct || 0),
            0,
          ) / activePathCount,
        )
      : 0;

  const readyToRender = !loading && (!authEnabled || Boolean(profile));

  return (
    <FeaturePage>
      <div>
        <Link
          href="/"
          className="mb-4 inline-flex items-center gap-1.5 text-sm text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
        >
          <ArrowLeft size={16} aria-hidden="true" />
          {t("Back")}
        </Link>
        <PageHeader
          title={t("profile.pageTitle", { defaultValue: "Scholar Profile" })}
          description={t("profile.pageDesc", {
            defaultValue:
              "Manage your local scholar identity, study stage, and ten-subject mastery overview.",
          })}
        />
      </div>

      {error && (
        <div
          role="alert"
          className="mb-4 rounded-xl border border-[var(--destructive)] bg-[var(--card)] px-4 py-3 text-sm text-[var(--danger-text)]"
        >
          {error}
        </div>
      )}

      {loading ? (
        <div className="flex items-center justify-center rounded-2xl border border-[var(--border)] bg-[var(--card)] py-16 text-sm text-[var(--muted-foreground)]">
          {t("Loading…")}
        </div>
      ) : !readyToRender ? null : (
        <div className="space-y-5">
          {/* Primary Identity Hero */}
          <section
            data-testid="profile-identity-hero"
            className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6 sm:p-7"
          >
            <div className="flex flex-wrap items-center justify-between gap-5">
              <div className="flex min-w-0 items-center gap-5">
                <UserAvatar
                  username={displayName}
                  userId={authEnabled ? profile?.id : undefined}
                  avatar={activeAvatarMarker}
                  role={authEnabled ? profile?.role : undefined}
                  size={72}
                  suppressTitle
                />

                <div className="min-w-0 space-y-1.5">
                  {!authEnabled && editingName ? (
                    <div className="flex flex-wrap items-center gap-2">
                      <input
                        type="text"
                        value={nameDraft}
                        maxLength={48}
                        onChange={(event) => setNameDraft(event.target.value)}
                        onKeyDown={(event) => {
                          if (event.key === "Enter" && !event.nativeEvent.isComposing) {
                            event.preventDefault();
                            handleSaveLocalName();
                          } else if (event.key === "Escape") {
                            setEditingName(false);
                          }
                        }}
                        aria-label={t("profile.nicknameLabel", {
                          defaultValue: "Scholar nickname",
                        })}
                        placeholder={defaultScholarName}
                        data-testid="profile-local-name-input"
                        className="h-9 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 text-sm text-[var(--foreground)] outline-none focus:border-[var(--ring)]"
                      />
                      <button
                        type="button"
                        onClick={handleSaveLocalName}
                        data-testid="profile-local-name-save"
                        aria-label={t("Save")}
                        className="inline-flex h-9 items-center gap-1 rounded-lg bg-[var(--primary)] px-3 text-xs font-medium text-[var(--primary-foreground)] transition-colors hover:opacity-90 [@media(pointer:coarse)]:min-h-[44px]"
                      >
                        <Check size={14} aria-hidden="true" />
                        <span>{t("Save")}</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => setEditingName(false)}
                        aria-label={t("Cancel")}
                        className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-[var(--border)] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] [@media(pointer:coarse)]:min-h-[44px] [@media(pointer:coarse)]:min-w-[44px]"
                      >
                        <X size={14} aria-hidden="true" />
                      </button>
                    </div>
                  ) : (
                    <div className="flex flex-wrap items-center gap-2">
                      <h2
                        data-testid="profile-display-name"
                        className="truncate text-lg font-semibold tracking-tight text-[var(--foreground)] sm:text-xl"
                      >
                        {displayName}
                      </h2>
                      {!authEnabled && (
                        <button
                          type="button"
                          onClick={() => {
                            setNameDraft(localName || defaultScholarName);
                            setEditingName(true);
                          }}
                          data-testid="profile-edit-local-name-btn"
                          aria-label={t("profile.editNickname", {
                            defaultValue: "Edit nickname",
                          })}
                          className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] px-2.5 text-xs font-medium text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)] [@media(pointer:coarse)]:min-h-[44px]"
                        >
                          <Pencil size={12} aria-hidden="true" />
                          <span>
                            {t("profile.editNickname", {
                              defaultValue: "Edit nickname",
                            })}
                          </span>
                        </button>
                      )}
                      {authEnabled && profile && (
                        <span
                          className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                            isAdmin
                              ? "bg-[var(--warning-surface)] text-[var(--warning-foreground)]"
                              : "bg-[var(--secondary)] text-[var(--muted-foreground)]"
                          }`}
                        >
                          {isAdmin && <ShieldCheck size={12} strokeWidth={2} aria-hidden="true" />}
                          {isAdmin ? t("Administrator") : t(accountRoleLabelKey(profile.role))}
                        </span>
                      )}
                    </div>
                  )}

                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-[var(--muted-foreground)]">
                    <span data-testid="profile-study-stage" className="inline-flex flex-wrap items-center gap-1.5">
                      <span>
                        {t("profile.studyStagePrefix", {
                          defaultValue: "Current study stage",
                        })}
                      </span>
                      <strong className="font-medium text-[var(--foreground)]">{studyStageLabel}</strong>
                    </span>
                    <Link
                      href="/settings/general"
                      className="font-medium text-[var(--primary)] hover:underline"
                    >
                      {t("cognitive.workspaceMenuAdjust", {
                        defaultValue: "Adjust stage",
                      })}
                    </Link>
                    {joined && (
                      <span className="inline-flex items-center gap-1">
                        <span>{t("Joined")}</span>
                        <span className="tabular-nums">{joined}</span>
                      </span>
                    )}
                  </div>
                </div>
              </div>
            </div>
          </section>

          {authEnabled && profile?.can_change_password && profile.must_change_password && (
            <div className="rounded-xl border border-[var(--warning)] bg-[var(--warning-surface)] px-4 py-3 text-sm text-[var(--warning-foreground)]">
              {t(
                "You are still using the password an administrator gave you. Please set your own below.",
              )}
            </div>
          )}

          <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-12">
            {/* Left 7 Columns: Geometric Emblem + 10-Subject Mastery Overview */}
            <div className="space-y-5 lg:col-span-7">
              <section
                data-testid="profile-avatar-studio"
                className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <h2 className="text-sm font-semibold text-[var(--foreground)]">
                      {t("profile.emblemHeading", {
                        defaultValue: "Geometric emblem",
                      })}
                    </h2>
                    <p className="mt-0.5 text-xs text-[var(--muted-foreground)]">
                      {t("profile.emblemDesc", {
                        defaultValue:
                          "Pick a minimal symbol and ink tone for your scholar avatar",
                      })}
                    </p>
                  </div>

                  {authEnabled && (
                    <div className="flex flex-wrap items-center gap-2">
                      <input
                        ref={fileInputRef}
                        type="file"
                        accept="image/png,image/jpeg,image/webp"
                        className="hidden"
                        onChange={(event) => {
                          const file = event.target.files?.[0];
                          if (file) void handleUpload(file);
                        }}
                      />
                      <button
                        type="button"
                        onClick={() => fileInputRef.current?.click()}
                        disabled={busy}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--secondary)] px-3 py-1.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] disabled:opacity-50 [@media(pointer:coarse)]:min-h-[44px]"
                      >
                        <ImageUp size={14} aria-hidden="true" />
                        {t("Upload image")}
                      </button>
                      {hasImage && (
                        <button
                          type="button"
                          onClick={() => void handleRemoveImage()}
                          disabled={busy}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 py-1.5 text-xs text-[var(--muted-foreground)] transition-colors hover:text-[var(--danger-text)] disabled:opacity-50 [@media(pointer:coarse)]:min-h-[44px]"
                        >
                          <Trash2 size={14} aria-hidden="true" />
                          {t("Remove photo")}
                        </button>
                      )}
                    </div>
                  )}
                </div>

                <div className="mt-5 border-t border-[var(--border)] pt-4">
                  <div className="flex flex-wrap gap-2">
                    {AVATAR_ICON_NAMES.map((name) => {
                      const active = !hasImage && name === selectedIcon;
                      return (
                        <button
                          key={name}
                          type="button"
                          data-testid={`profile-emblem-icon-${name}`}
                          onClick={() =>
                            void applyMarker(`icon:${name}:${activeColorForClick}`)
                          }
                          disabled={busy}
                          aria-label={name}
                          aria-pressed={active}
                          className={`flex h-9 w-9 items-center justify-center rounded-full text-white transition-colors disabled:opacity-50 [@media(pointer:coarse)]:h-11 [@media(pointer:coarse)]:w-11 ${
                            active
                              ? "ring-2 ring-[var(--foreground)] ring-offset-2 ring-offset-[var(--card)]"
                              : "opacity-85 hover:opacity-100"
                          }`}
                          style={{ backgroundColor: AVATAR_COLORS[activeColorForClick] }}
                        >
                          {createElement(AVATAR_ICONS[name], {
                            size: 16,
                            strokeWidth: 1.85,
                          })}
                        </button>
                      );
                    })}
                  </div>

                  <p className="mb-2 mt-4 text-xs font-semibold text-[var(--foreground)]">
                    {t("Color")}
                  </p>
                  <div className="flex flex-wrap gap-2">
                    {AVATAR_COLOR_NAMES.map((name) => {
                      const active = !hasImage && name === selectedColor;
                      const icon = selectedIcon ?? fallback.icon;
                      return (
                        <button
                          key={name}
                          type="button"
                          data-testid={`profile-emblem-color-${name}`}
                          onClick={() => void applyMarker(`icon:${icon}:${name}`)}
                          disabled={busy}
                          aria-label={name}
                          aria-pressed={active}
                          className={`h-7 w-7 rounded-full transition-colors disabled:opacity-50 [@media(pointer:coarse)]:h-11 [@media(pointer:coarse)]:w-11 ${
                            active
                              ? "ring-2 ring-[var(--foreground)] ring-offset-2 ring-offset-[var(--card)]"
                              : "opacity-85 hover:opacity-100"
                          }`}
                          style={{ backgroundColor: AVATAR_COLORS[name] }}
                        />
                      );
                    })}
                  </div>
                </div>
              </section>

              {/* Ten-Subject Mastery Overview */}
              <section
                data-testid="profile-mastery-overview"
                className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <h2 className="text-sm font-semibold text-[var(--foreground)]">
                      {t("profile.masteryOverviewTitle", {
                        defaultValue: "Ten-Subject Mastery Overview",
                      })}
                    </h2>
                    <p className="mt-0.5 text-xs text-[var(--muted-foreground)]">
                      {activePathCount > 0
                        ? t("profile.masteryOverviewActiveSummary", {
                            defaultValue:
                              "{{paths}} active learning paths · {{points}} checkpoints · {{pct}}% average mastery",
                            paths: activePathCount,
                            points: totalStudiedPoints,
                            pct: averageMasteryPct,
                          })
                        : t("profile.masteryOverviewEmpty", {
                            defaultValue:
                              "Start a structured study path across junior high, high school, and university STEM subjects.",
                          })}
                    </p>
                  </div>

                  <Link
                    href={activePathCount > 0 ? "/learning" : "/learning/new#stem-atlas"}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 py-1.5 text-xs font-medium text-[var(--primary-foreground)] transition-colors hover:opacity-90 [@media(pointer:coarse)]:min-h-[44px]"
                  >
                    <BookOpen size={13} aria-hidden="true" />
                    <span>
                      {activePathCount > 0
                        ? t("profile.openMasteryPathsCta", {
                            defaultValue: "Open Mastery Path",
                          })
                        : t("profile.exploreStemAtlasCta", {
                            defaultValue: "Explore 10-Subject Mastery",
                          })}
                    </span>
                  </Link>
                </div>

                <div className="mt-4 grid gap-2.5 border-t border-[var(--border)] pt-4 sm:grid-cols-3">
                  {STEM_GRADE_BANDS.map((band) => {
                    const subjectsInBand = STEM_ATLAS_SUBJECTS.filter(
                      (subject) => subject.gradeBand === band.id,
                    );
                    const names = subjectsInBand
                      .map((subject) => (zh ? subject.nameZh : subject.nameEn))
                      .join(" · ");
                    return (
                      <div
                        key={band.id}
                        className="rounded-xl border border-[var(--border)] bg-[var(--secondary)] px-3.5 py-3"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-xs font-semibold text-[var(--foreground)]">
                            {t(band.labelKey, {
                              defaultValue: zh ? band.defaultLabelZh : band.defaultLabelEn,
                            })}
                          </span>
                          <span className="text-xs text-[var(--muted-foreground)] tabular-nums">
                            {subjectsInBand.length}
                          </span>
                        </div>
                        <p className="mt-1 text-xs leading-relaxed text-[var(--muted-foreground)]">
                          {names}
                        </p>
                      </div>
                    );
                  })}
                </div>
              </section>

              <WeeklyFocusSummaryCardLazy />
            </div>

            {/* Right 5 Columns: Data Sovereignty, Local Switcher Slot, & Optional Auth Controls */}
            <div className="space-y-5 lg:col-span-5">
              <section
                data-testid="profile-data-sovereignty"
                className="space-y-4 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6"
              >
                <div className="flex items-start gap-3">
                  <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[var(--secondary)] text-[var(--primary)]">
                    <HardDrive size={17} aria-hidden="true" />
                  </div>
                  <div className="min-w-0">
                    <h2 className="text-sm font-semibold text-[var(--foreground)]">
                      {t("profile.dataSovereigntyTitle", {
                        defaultValue: "Local Backup & Data Sovereignty",
                      })}
                    </h2>
                    <p className="mt-0.5 text-xs leading-relaxed text-[var(--muted-foreground)]">
                      {t("profile.dataSovereigntyDesc", {
                        defaultValue:
                          "Your notes, study history, and progress stay on this device with zero required cloud login.",
                      })}
                    </p>
                  </div>
                </div>

                <Link
                  href="/settings/data"
                  data-testid="profile-manage-backups-link"
                  className="inline-flex w-full items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--secondary)] px-3.5 py-2.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] [@media(pointer:coarse)]:min-h-[44px]"
                >
                  <span>
                    {t("profile.manageBackupsCta", {
                      defaultValue: "Manage Local Backups",
                    })}
                  </span>
                  <ArrowRight size={13} aria-hidden="true" />
                </Link>
              </section>

              {!authEnabled && (
                <section
                  data-testid="profile-local-switcher-slot"
                  className="space-y-3 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6"
                >
                  <div className="flex items-start gap-3">
                    <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[var(--secondary)] text-[var(--primary)]">
                      <Users size={17} aria-hidden="true" />
                    </div>
                    <div className="min-w-0">
                      <h2 className="text-sm font-semibold text-[var(--foreground)]">
                        {t("profile.localProfilesSlotTitle", {
                          defaultValue: "Local Learner Profiles",
                        })}
                      </h2>
                      <p className="mt-0.5 text-xs leading-relaxed text-[var(--muted-foreground)]">
                        {t("profile.localProfilesSlotDesc", {
                          defaultValue:
                            "Active local profile: {{name}}. Password-free multi-learner switching on this device is reserved here for upcoming releases.",
                          name: displayName,
                        })}
                      </p>
                    </div>
                  </div>
                </section>
              )}

              {authEnabled && profile && (
                <>
                  {profile.can_change_password && (
                    <section className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6">
                      <h2 className="text-sm font-semibold text-[var(--foreground)]">
                        {t("Password")}
                      </h2>
                      <p className="mt-0.5 text-xs text-[var(--muted-foreground)]">
                        {t("Change your password")}
                      </p>

                      {passwordError && (
                        <div
                          role="alert"
                          className="mt-4 rounded-lg border border-[var(--destructive)] bg-[var(--card)] px-3.5 py-2.5 text-xs text-[var(--danger-text)]"
                        >
                          {passwordError}
                        </div>
                      )}
                      {passwordNotice && (
                        <div className="mt-4 rounded-lg border border-[var(--success)] bg-[var(--success-surface)] px-3.5 py-2.5 text-xs text-[var(--success-foreground)]">
                          {passwordNotice}
                        </div>
                      )}

                      <div className="mt-4 grid gap-3">
                        <label className="block text-xs text-[var(--muted-foreground)]">
                          {t("Current password")}
                          <input
                            type="password"
                            value={currentPassword}
                            onChange={(e) => setCurrentPassword(e.target.value)}
                            disabled={passwordBusy}
                            autoComplete="current-password"
                            className="mt-1 w-full rounded-lg border border-[var(--border)] bg-transparent px-3 py-2 text-sm text-[var(--foreground)] outline-none focus:border-[var(--ring)]"
                          />
                        </label>
                        <label className="block text-xs text-[var(--muted-foreground)]">
                          {t("New password")}
                          <input
                            type="password"
                            value={newPassword}
                            onChange={(e) => setNewPassword(e.target.value)}
                            disabled={passwordBusy}
                            autoComplete="new-password"
                            className="mt-1 w-full rounded-lg border border-[var(--border)] bg-transparent px-3 py-2 text-sm text-[var(--foreground)] outline-none focus:border-[var(--ring)]"
                          />
                        </label>
                        <label className="block text-xs text-[var(--muted-foreground)]">
                          {t("Confirm new password")}
                          <input
                            type="password"
                            value={confirmPassword}
                            onChange={(e) => setConfirmPassword(e.target.value)}
                            disabled={passwordBusy}
                            autoComplete="new-password"
                            className="mt-1 w-full rounded-lg border border-[var(--border)] bg-transparent px-3 py-2 text-sm text-[var(--foreground)] outline-none focus:border-[var(--ring)]"
                          />
                        </label>
                        <div className="pt-1">
                          <button
                            type="button"
                            onClick={() => void handleChangePassword()}
                            disabled={
                              passwordBusy ||
                              !currentPassword ||
                              !newPassword ||
                              !confirmPassword
                            }
                            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--secondary)] px-3.5 py-2 text-xs font-semibold text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] disabled:opacity-50 [@media(pointer:coarse)]:min-h-[44px]"
                          >
                            <Lock size={14} aria-hidden="true" />
                            {t("Update password")}
                          </button>
                        </div>
                      </div>
                    </section>
                  )}

                  <section
                    data-testid="profile-auth-session-card"
                    className="space-y-4 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6"
                  >
                    <div>
                      <h2 className="text-sm font-semibold text-[var(--foreground)]">
                        {t("profile.securityHeading", {
                          defaultValue: "Session & Device Access",
                        })}
                      </h2>
                      <p className="mt-0.5 text-xs text-[var(--muted-foreground)]">
                        {t("profile.securityDesc", {
                          defaultValue:
                            "Manage public-device sign-in handoff and active session",
                        })}
                      </p>
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--border)] bg-[var(--secondary)] p-3.5">
                      <div className="flex items-center gap-2.5 text-xs font-medium text-[var(--foreground)]">
                        <KeyRound size={15} className="text-[var(--primary)]" aria-hidden="true" />
                        <span>{t("Public device sign-in")}</span>
                      </div>
                      <Link
                        href="/session-handoff"
                        className="inline-flex items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] [@media(pointer:coarse)]:min-h-[44px]"
                      >
                        <span>{t("Public device sign-in")}</span>
                        <ArrowRight size={12} aria-hidden="true" />
                      </Link>
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border)] pt-4">
                      <div>
                        <p className="text-xs font-semibold text-[var(--foreground)]">
                          {t("Sign out")}
                        </p>
                        <p className="mt-0.5 text-xs text-[var(--muted-foreground)]">
                          {t("End your session on this device")}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => void handleSignOut()}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--destructive)] px-3.5 py-1.5 text-xs font-semibold text-[var(--danger-text)] transition-colors hover:bg-[var(--secondary)] [@media(pointer:coarse)]:min-h-[44px]"
                      >
                        <LogOut size={14} aria-hidden="true" />
                        {t("Sign out")}
                      </button>
                    </div>
                  </section>
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </FeaturePage>
  );
}
