"use client";

import { FeaturePage, PageHeader } from "@/components/layout/FeaturePage";
import dynamic from "next/dynamic";
import {
  createElement,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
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
  Sparkles,
  Trash2,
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
  extractSealMonogram,
  fallbackAvatarFor,
  SEAL_COLOR_NAMES,
  SEAL_COLORS,
  UserAvatar,
  WATERCOLOR_AVATAR_IDS,
  watercolorAvatarSrc,
} from "@/components/UserAvatar";
import { parseAvatarMarker, type WatercolorAvatarId } from "@/lib/avatar";
import { formatDate, type Language } from "@/lib/datetime";
import { accountRoleLabelKey } from "@/lib/account-role";
import { playFeedbackTone } from "@/lib/feedback-sound";
import {
  clearLocalScholarAvatarImage,
  DEFAULT_LOCAL_SCHOLAR_AVATAR,
  getLocalScholarAvatarMarker,
  getLocalScholarName,
  LOCAL_SCHOLAR_AVATAR_EVENT,
  LOCAL_SCHOLAR_NAME_EVENT,
  setLocalScholarAvatarImage,
  setLocalScholarAvatarMarker,
  setLocalScholarName,
} from "@/lib/scholar-avatar-marker";
import { resolveScholarGreeting } from "@/lib/scholar-greeting";
import { useCognitiveProfile } from "@/features/pedagogy/store/cognitive-profile-store";
import { STEM_ATLAS_SUBJECTS } from "@/features/pedagogy/data/stem-atlas-catalog";
import type {
  CognitiveBand,
  CognitiveSubBand,
  FeynmanRhythm,
  OneBiteRhythm,
  WorldviewPreset,
} from "@/features/pedagogy/model/types";
import { fetchAllProgress, type ProgressSummary } from "@/lib/learning-api";
import { Toggle } from "@/components/settings/Toggle";

const WeeklyFocusSummaryCardLazy = dynamic(
  () => import("@/features/focus-ledger/components/WeeklyFocusSummaryCard"),
  { ssr: false },
);

const AVATAR_OUTPUT_SIZE = 256;
const MAX_SOURCE_BYTES = 20 * 1024 * 1024;

const WATERCOLOR_LABEL_KEYS: Record<WatercolorAvatarId, string> = {
  owl: "profile.avatarWatercolor.owl",
  cat: "profile.avatarWatercolor.cat",
  fox: "profile.avatarWatercolor.fox",
  shiba: "profile.avatarWatercolor.shiba",
  lantern: "profile.avatarWatercolor.lantern",
  compass: "profile.avatarWatercolor.compass",
  fern: "profile.avatarWatercolor.fern",
  quill: "profile.avatarWatercolor.quill",
};

const SEAL_LABEL_KEYS: Record<string, string> = {
  cinnabar: "profile.sealColor.cinnabar",
  ink: "profile.sealColor.ink",
  ochre: "profile.sealColor.ochre",
  cobalt: "profile.sealColor.cobalt",
  bamboo: "profile.sealColor.bamboo",
  indigo: "profile.sealColor.indigo",
};

const STAGE_CHOICES: ReadonlyArray<{
  id: string;
  band: CognitiveBand;
  subBand: CognitiveSubBand;
  labelKey: string;
}> = [
  {
    id: "junior_high",
    band: "foundational",
    subBand: "junior_high",
    labelKey: "cognitive.band.foundationalJunior.label",
  },
  {
    id: "senior_high",
    band: "foundational",
    subBand: "senior_high",
    labelKey: "cognitive.band.foundationalSenior.label",
  },
  {
    id: "undergrad_exam",
    band: "undergrad_exam",
    subBand: "default",
    labelKey: "cognitive.band.undergradExam.title",
  },
  {
    id: "research_pro",
    band: "research_pro",
    subBand: "default",
    labelKey: "cognitive.band.researchPro.title",
  },
];

const WORLDVIEW_CHOICES: ReadonlyArray<{
  value: WorldviewPreset;
  labelKey: string;
}> = [
  { value: "none", labelKey: "cognitive.worldview.none" },
  { value: "game_systems", labelKey: "cognitive.worldview.game_systems" },
  { value: "software_architecture", labelKey: "cognitive.worldview.software_architecture" },
  { value: "cafe_ops", labelKey: "cognitive.worldview.cafe_ops" },
  { value: "clinical_triage", labelKey: "cognitive.worldview.clinical_triage" },
  { value: "logistics_supply", labelKey: "cognitive.worldview.logistics_supply" },
  { value: "custom", labelKey: "cognitive.worldview.custom" },
];

const FEYNMAN_CHOICES: ReadonlyArray<{
  value: FeynmanRhythm;
  labelKey: string;
}> = [
  { value: "gentle", labelKey: "profile.rhythm.feynmanGentle" },
  { value: "strict", labelKey: "profile.rhythm.feynmanStrict" },
  { value: "off", labelKey: "profile.rhythm.feynmanOff" },
];

const ONE_BITE_CHOICES: ReadonlyArray<{
  value: OneBiteRhythm;
  labelKey: string;
}> = [
  { value: "auto", labelKey: "profile.rhythm.oneBiteAuto" },
  { value: "always", labelKey: "profile.rhythm.oneBiteAlways" },
  { value: "off", labelKey: "profile.rhythm.oneBiteOff" },
];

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

function blobToDataUrl(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") resolve(reader.result);
      else reject(new Error("Could not read image"));
    };
    reader.onerror = () => reject(new Error("Could not read image"));
    reader.readAsDataURL(blob);
  });
}

export default function ProfilePage() {
  const router = useRouter();
  const { t, i18n } = useTranslation();
  const zh = Boolean(i18n.language?.toLowerCase().startsWith("zh"));

  const [authEnabled, setAuthEnabled] = useState(false);
  const [profile, setProfile] = useState<ProfileInfo | null>(null);
  const [localAvatar, setLocalAvatar] = useState<string>(DEFAULT_LOCAL_SCHOLAR_AVATAR);
  const [localName, setLocalName] = useState<string>("");
  const [editingName, setEditingName] = useState(false);
  const [nameDraft, setNameDraft] = useState("");
  const [progressSummaries, setProgressSummaries] = useState<ProgressSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [goalDraft, setGoalDraft] = useState("");
  const [customDomainDraft, setCustomDomainDraft] = useState("");

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [passwordBusy, setPasswordBusy] = useState(false);
  const [passwordNotice, setPasswordNotice] = useState<string | null>(null);
  const [passwordError, setPasswordError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const cognitive = useCognitiveProfile();
  const effectiveBand = cognitive?.effectiveBand ?? "undergrad_exam";
  const effectiveSubBand = cognitive?.effectiveSubBand ?? "default";
  const updateAccount = cognitive?.updateAccount;
  const accountData = cognitive?.data?.account;
  const effectiveData = cognitive?.data?.effective;
  const persistedGoal = accountData?.study_goal ?? cognitive?.studyGoal ?? "";
  const useNameInTutor = accountData?.use_name_in_tutor ?? cognitive?.useNameInTutor ?? true;
  const worldviewPreset: WorldviewPreset =
    accountData?.learning_worldview?.preset ??
    effectiveData?.learning_worldview?.preset ??
    "none";
  const persistedCustomDomain =
    accountData?.learning_worldview?.custom_domain ??
    effectiveData?.learning_worldview?.custom_domain ??
    "";
  const feynmanFirst: FeynmanRhythm =
    accountData?.pedagogy_rhythm?.feynman_first ??
    effectiveData?.pedagogy_rhythm?.feynman_first ??
    "gentle";
  const oneBite: OneBiteRhythm =
    accountData?.pedagogy_rhythm?.one_bite ??
    effectiveData?.pedagogy_rhythm?.one_bite ??
    "auto";

  const [prevGoal, setPrevGoal] = useState(persistedGoal);
  if (persistedGoal !== prevGoal) {
    setPrevGoal(persistedGoal);
    setGoalDraft(persistedGoal);
  }
  const [prevCustomDomain, setPrevCustomDomain] = useState(persistedCustomDomain);
  if (persistedCustomDomain !== prevCustomDomain) {
    setPrevCustomDomain(persistedCustomDomain);
    setCustomDomainDraft(persistedCustomDomain);
  }

  useEffect(() => {
    const syncAvatar = () => setLocalAvatar(getLocalScholarAvatarMarker());
    const syncName = () => setLocalName(getLocalScholarName());
    const initTimer = window.setTimeout(() => {
      syncAvatar();
      syncName();
    }, 0);
    window.addEventListener(LOCAL_SCHOLAR_AVATAR_EVENT, syncAvatar);
    window.addEventListener(LOCAL_SCHOLAR_NAME_EVENT, syncName);
    return () => {
      window.clearTimeout(initTimer);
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
          if (typeof updateAccount === "function" && !marker.startsWith("local-img:")) {
            void updateAccount({ local_avatar: marker });
          }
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
    [authEnabled, updateAccount],
  );

  const handleSaveLocalName = useCallback(() => {
    const trimmed = nameDraft.trim().slice(0, 48);
    setLocalScholarName(trimmed);
    setLocalName(trimmed);
    setEditingName(false);
    if (typeof updateAccount === "function") {
      void updateAccount({ preferred_name: trimmed });
    }
  }, [nameDraft, updateAccount]);

  const handleUpload = useCallback(
    async (file: File) => {
      setBusy(true);
      setError(null);
      try {
        if (file.size > MAX_SOURCE_BYTES) {
          throw new Error(t("Image is too large"));
        }
        const blob = await cropToSquareBlob(file);
        if (!authEnabled) {
          const dataUrl = await blobToDataUrl(blob);
          const ok = setLocalScholarAvatarImage(dataUrl);
          if (!ok) {
            throw new Error(t("Image is too large"));
          }
          setLocalAvatar(getLocalScholarAvatarMarker());
          playFeedbackTone("hit", true);
          return;
        }
        const marker = await uploadAvatarImage(blob);
        setProfile((prev) => (prev ? { ...prev, avatar: marker } : prev));
        invalidateAuthStatusCache();
        playFeedbackTone("hit", true);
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
    setBusy(true);
    setError(null);
    try {
      if (!authEnabled) {
        clearLocalScholarAvatarImage();
        const nextMarker = getLocalScholarAvatarMarker();
        setLocalAvatar(nextMarker);
        if (typeof updateAccount === "function") {
          void updateAccount({ local_avatar: nextMarker });
        }
        return;
      }
      await removeAvatarImage();
      setProfile((prev) => (prev ? { ...prev, avatar: "" } : prev));
      invalidateAuthStatusCache();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }, [authEnabled, updateAccount]);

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
  const effectivePreferredName =
    authEnabled && profile ? profile.username : localName || cognitive?.preferredName || "";
  const displayName = effectivePreferredName || defaultScholarName;
  const activeAvatarMarker =
    authEnabled && profile ? profile.avatar : localAvatar;
  const descriptor = parseAvatarMarker(activeAvatarMarker);
  const hasImage =
    (authEnabled && descriptor.kind === "image") ||
    (!authEnabled && descriptor.kind === "local-image");
  const selectedWatercolor =
    descriptor.kind === "watercolor" ? descriptor.preset : null;
  const selectedSeal = descriptor.kind === "seal" ? descriptor.color : null;
  const fallback = fallbackAvatarFor(displayName);
  const selectedIcon = descriptor.kind === "icon" ? descriptor.icon : null;
  const selectedColor = descriptor.kind === "icon" ? descriptor.color : null;
  const activeColorForClick =
    descriptor.kind === "icon" ? descriptor.color : fallback.color;
  const sealGlyph = extractSealMonogram(effectivePreferredName);

  const isAdmin = authEnabled && profile?.role === "admin";
  const lang: Language = zh ? "zh" : "en";
  const joinedDate =
    authEnabled && profile?.created_at ? new Date(profile.created_at) : null;
  const joined =
    joinedDate && !Number.isNaN(joinedDate.getTime())
      ? formatDate(joinedDate, lang)
      : null;

  const greetingPreview =
    resolveScholarGreeting(effectivePreferredName, t) ?? t("Start with a book");

  const activeStageId =
    effectiveBand === "foundational"
      ? effectiveSubBand === "senior_high"
        ? "senior_high"
        : "junior_high"
      : effectiveBand;

  const stageSubjects = useMemo(() => {
    const targetGrade =
      effectiveBand === "foundational"
        ? effectiveSubBand === "senior_high"
          ? "high_school"
          : "junior_high"
        : "university";
    return STEM_ATLAS_SUBJECTS.filter((s) => s.gradeBand === targetGrade);
  }, [effectiveBand, effectiveSubBand]);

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

  const handleStageSelect = useCallback(
    (band: CognitiveBand, subBand: CognitiveSubBand) => {
      if (typeof updateAccount !== "function") return;
      void updateAccount({
        initialized: true,
        cognitive_band: band,
        sub_band: band === "foundational" ? subBand : "default",
      });
    },
    [updateAccount],
  );

  const commitGoal = useCallback(
    (raw: string) => {
      const trimmed = raw.trim().slice(0, 80);
      setGoalDraft(trimmed);
      if (trimmed === persistedGoal || typeof updateAccount !== "function") return;
      void updateAccount({ study_goal: trimmed });
    },
    [persistedGoal, updateAccount],
  );

  const commitCustomDomain = useCallback(
    (raw: string) => {
      const trimmed = raw.trim().slice(0, 60);
      setCustomDomainDraft(trimmed);
      if (
        (trimmed === persistedCustomDomain && worldviewPreset === "custom") ||
        typeof updateAccount !== "function"
      ) {
        return;
      }
      void updateAccount({
        initialized: true,
        learning_worldview: {
          preset: "custom",
          custom_domain: trimmed,
        },
      });
    },
    [persistedCustomDomain, updateAccount, worldviewPreset],
  );

  const readyToRender = !loading && (!authEnabled || Boolean(profile));

  return (
    <FeaturePage>
      <PageHeader
        title={t("profile.pageTitle", { defaultValue: "Scholar Profile" })}
        description={t("profile.deskPageDesc", {
          defaultValue:
            "Shape how Lucern greets you, choose a bookplate avatar, and tune how your tutor explains.",
        })}
      />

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
          {/* Primary Identity Hero: Left Identity + Inline Stage, Right Live Greeting Preview */}
          <section
            data-testid="profile-identity-hero"
            className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6"
          >
            <div className="grid grid-cols-1 items-center gap-5 lg:grid-cols-12">
              <div className="flex min-w-0 items-start gap-5 lg:col-span-7">
                <UserAvatar
                  username={displayName}
                  userId={authEnabled ? profile?.id : undefined}
                  avatar={activeAvatarMarker}
                  role={authEnabled ? profile?.role : undefined}
                  size={76}
                  suppressTitle
                />

                <div className="min-w-0 flex-1 space-y-2.5">
                  {!authEnabled && editingName ? (
                    <div className="flex flex-wrap items-center gap-2">
                      <input
                        type="text"
                        value={nameDraft}
                        maxLength={48}
                        autoFocus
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
                        placeholder={t("profile.nicknamePlaceholder", {
                          defaultValue: "e.g. Alex, Ada",
                        })}
                        data-testid="profile-local-name-input"
                        className="h-9 min-w-[180px] rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 text-sm text-[var(--foreground)] outline-none focus:border-[var(--ring)]"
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
                            setNameDraft(effectivePreferredName);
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
                          {isAdmin && (
                            <ShieldCheck size={12} strokeWidth={2} aria-hidden="true" />
                          )}
                          {isAdmin ? t("Administrator") : t(accountRoleLabelKey(profile.role))}
                        </span>
                      )}
                    </div>
                  )}

                  {/* In-place Study Stage selector */}
                  <div
                    data-testid="profile-study-stage"
                    className="flex flex-wrap items-center gap-1.5"
                    role="group"
                    aria-label={t("profile.studyStagePrefix", {
                      defaultValue: "Current study stage",
                    })}
                  >
                    {STAGE_CHOICES.map((choice) => {
                      const active = choice.id === activeStageId;
                      return (
                        <button
                          key={choice.id}
                          type="button"
                          data-testid={`profile-stage-${choice.id}`}
                          aria-pressed={active}
                          onClick={() => handleStageSelect(choice.band, choice.subBand)}
                          className={`inline-flex h-7 items-center whitespace-nowrap rounded-full border px-2.5 text-xs font-medium transition-colors [@media(pointer:coarse)]:min-h-[36px] ${
                            active
                              ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                              : "border-[var(--border)] bg-[var(--background)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                          }`}
                        >
                          {t(choice.labelKey)}
                        </button>
                      );
                    })}
                    {joined && (
                      <span className="ml-1 inline-flex items-center gap-1 text-xs text-[var(--muted-foreground)]">
                        <span>{t("Joined")}</span>
                        <span className="tabular-nums">{joined}</span>
                      </span>
                    )}
                  </div>
                </div>
              </div>

              {/* Right 5 cols inside Hero: Live Home Greeting Preview + Tutor Name Toggle */}
              <div
                data-testid="profile-greeting-preview"
                className="flex flex-col gap-3 rounded-xl border border-[var(--border)] bg-[var(--secondary)] px-4 py-3.5 lg:col-span-5"
              >
                <div>
                  <p className="text-xs font-medium text-[var(--muted-foreground)]">
                    {t("profile.greetingPreviewLabel", {
                      defaultValue: "Home greeting preview",
                    })}
                  </p>
                  <p className="mt-1 truncate font-serif text-lg font-semibold leading-snug text-[var(--foreground)]">
                    {greetingPreview}
                  </p>
                  {!effectivePreferredName && (
                    <p className="mt-0.5 text-xs text-[var(--muted-foreground)]">
                      {t("profile.greetingUnsetHint", {
                        defaultValue:
                          "Add a name above so Lucern can greet you warmly by time of day.",
                      })}
                    </p>
                  )}
                </div>

                <div className="flex items-center justify-between gap-3 border-t border-[var(--border)] pt-2.5">
                  <span className="text-xs text-[var(--foreground)]">
                    {t("profile.useNameInTutorLabel", {
                      defaultValue: "Let tutor address me naturally",
                    })}
                  </span>
                  <Toggle
                    checked={useNameInTutor}
                    onChange={(next) => {
                      if (typeof updateAccount === "function") {
                        void updateAccount({ use_name_in_tutor: next });
                      }
                    }}
                    aria-label={t("profile.useNameInTutorLabel", {
                      defaultValue: "Let tutor address me naturally",
                    })}
                  />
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
            {/* Left 7 Columns: Watercolor Avatar Studio + Active Study Path Progress */}
            <div className="space-y-5 lg:col-span-7">
              <section
                data-testid="profile-avatar-studio"
                className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <h2 className="text-sm font-semibold text-[var(--foreground)]">
                      {t("profile.avatarStudioTitle", {
                        defaultValue: "Study Avatar Studio",
                      })}
                    </h2>
                    <p className="mt-0.5 text-xs text-[var(--muted-foreground)]">
                      {t("profile.avatarStudioDesc", {
                        defaultValue:
                          "Choose a warm-paper watercolor bookplate, a mineral-ink monogram seal, or upload your own photo.",
                      })}
                    </p>
                  </div>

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
                      data-testid="profile-upload-avatar-btn"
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
                        data-testid="profile-remove-avatar-btn"
                        onClick={() => void handleRemoveImage()}
                        disabled={busy}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 py-1.5 text-xs text-[var(--muted-foreground)] transition-colors hover:text-[var(--danger-text)] disabled:opacity-50 [@media(pointer:coarse)]:min-h-[44px]"
                      >
                        <Trash2 size={14} aria-hidden="true" />
                        {t("Remove photo")}
                      </button>
                    )}
                  </div>
                </div>

                {/* Tier 1: 8 Watercolor Bookplate Avatars (perfect 4x2 / 8x1 symmetry) */}
                <div className="mt-5 border-t border-[var(--border)] pt-4">
                  <p className="mb-2.5 text-xs font-semibold text-[var(--foreground)]">
                    {t("profile.avatarWatercolorHeading", {
                      defaultValue: "Watercolor bookplates",
                    })}
                  </p>
                  <div className="grid grid-cols-4 gap-3 sm:grid-cols-8">
                    {WATERCOLOR_AVATAR_IDS.map((id) => {
                      const active = !hasImage && selectedWatercolor === id;
                      const label = t(WATERCOLOR_LABEL_KEYS[id]);
                      return (
                        <button
                          key={id}
                          type="button"
                          data-testid={`profile-watercolor-${id}`}
                          onClick={() => void applyMarker(`watercolor:${id}`)}
                          disabled={busy}
                          aria-label={label}
                          aria-pressed={active}
                          className="group flex flex-col items-center gap-1.5 disabled:opacity-50"
                        >
                          <span
                            className={`flex h-12 w-12 items-center justify-center overflow-hidden rounded-full transition-transform group-hover:scale-105 ${
                              active
                                ? "ring-2 ring-[var(--primary)] ring-offset-2 ring-offset-[var(--card)]"
                                : "ring-1 ring-[var(--border)]"
                            }`}
                          >
                            {/* eslint-disable-next-line @next/next/no-img-element */}
                            <img
                              src={watercolorAvatarSrc(id)}
                              alt=""
                              aria-hidden="true"
                              width={48}
                              height={48}
                              className="h-full w-full object-cover"
                            />
                          </span>
                          <span
                            className={`max-w-full truncate text-xs ${
                              active
                                ? "font-medium text-[var(--foreground)]"
                                : "text-[var(--muted-foreground)]"
                            }`}
                          >
                            {label}
                          </span>
                        </button>
                      );
                    })}
                  </div>

                  {/* Tier 2: Paper-Ink Monogram Seals (6 mineral inks) */}
                  <div className="mt-5 border-t border-[var(--border)] pt-4">
                    <div className="mb-2.5 flex flex-wrap items-baseline justify-between gap-2">
                      <p className="text-xs font-semibold text-[var(--foreground)]">
                        {t("profile.avatarSealHeading", {
                          defaultValue: "Paper-ink monogram seal",
                        })}
                      </p>
                      <span className="text-xs text-[var(--muted-foreground)]">
                        {t("profile.avatarSealDesc", {
                          defaultValue: "Generated from the first character of your name",
                        })}
                      </span>
                    </div>
                    <div className="flex flex-wrap gap-2.5">
                      {SEAL_COLOR_NAMES.map((colorName) => {
                        const active = !hasImage && selectedSeal === colorName;
                        const label = t(SEAL_LABEL_KEYS[colorName]);
                        return (
                          <button
                            key={colorName}
                            type="button"
                            data-testid={`profile-seal-${colorName}`}
                            onClick={() => void applyMarker(`seal:${colorName}`)}
                            disabled={busy}
                            aria-label={label}
                            aria-pressed={active}
                            className={`relative flex h-10 w-10 items-center justify-center rounded-full font-serif text-base font-semibold text-white transition-transform hover:scale-105 disabled:opacity-50 [@media(pointer:coarse)]:h-11 [@media(pointer:coarse)]:w-11 ${
                              active
                                ? "ring-2 ring-[var(--foreground)] ring-offset-2 ring-offset-[var(--card)]"
                                : "opacity-90 hover:opacity-100"
                            }`}
                            style={{ backgroundColor: SEAL_COLORS[colorName] }}
                          >
                            <span
                              aria-hidden="true"
                              className="pointer-events-none absolute inset-[3px] rounded-full border border-white/40"
                            />
                            <span>{sealGlyph}</span>
                          </button>
                        );
                      })}
                    </div>
                  </div>

                  {/* Tier 3: Minimal Geometric Emblems (symmetric 8x2 grid, zero orphan row) */}
                  <div className="mt-5 border-t border-[var(--border)] pt-4">
                    <p className="mb-2.5 text-xs font-semibold text-[var(--foreground)]">
                      {t("profile.emblemHeading", {
                        defaultValue: "Minimal geometric emblems",
                      })}
                    </p>
                    <div className="grid max-w-[360px] grid-cols-8 gap-2">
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

                    <div className="mt-3 flex flex-wrap items-center gap-2">
                      <span className="mr-1 text-xs text-[var(--muted-foreground)]">
                        {t("Color")}
                      </span>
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
                            className={`h-6 w-6 rounded-full transition-colors disabled:opacity-50 [@media(pointer:coarse)]:h-10 [@media(pointer:coarse)]:w-10 ${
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
                </div>
              </section>

              {/* My Study Progress (Focused on active paths & current stage; no 0% / 2254 pressure wall or broken CJK wraps) */}
              <section
                data-testid="profile-mastery-overview"
                className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <h2 className="text-sm font-semibold text-[var(--foreground)]">
                      {t("profile.myPathsTitle", {
                        defaultValue: "My Study Paths",
                      })}
                    </h2>
                    <p className="mt-0.5 text-xs text-[var(--muted-foreground)]">
                      {activePathCount > 0
                        ? averageMasteryPct > 0
                          ? t("profile.masteryOverviewActiveSummary", {
                              defaultValue:
                                "{{paths}} active learning paths · {{points}} checkpoints · {{pct}}% average mastery",
                              paths: activePathCount,
                              points: totalStudiedPoints,
                              pct: averageMasteryPct,
                            })
                          : t("profile.masteryOverviewWarmSummary", {
                              defaultValue:
                                "{{paths}} active learning paths ready on your desk",
                              paths: activePathCount,
                            })
                        : t("profile.masteryOverviewCalmEmpty", {
                            defaultValue:
                              "No structured path started yet. Download an on-demand subject pack or begin from any textbook whenever you are ready.",
                          })}
                    </p>
                  </div>

                  <Link
                    href={activePathCount > 0 ? "/learning/mastery" : "/learning/mastery"}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 py-1.5 text-xs font-medium text-[var(--primary-foreground)] transition-colors hover:opacity-90 [@media(pointer:coarse)]:min-h-[44px]"
                  >
                    <BookOpen size={13} aria-hidden="true" />
                    <span>
                      {activePathCount > 0
                        ? t("profile.openMasteryPathsCta", {
                            defaultValue: "Open Mastery Path",
                          })
                        : t("profile.exploreCoursesCta", {
                            defaultValue: "Browse Courses",
                          })}
                    </span>
                  </Link>
                </div>

                {activePathCount > 0 ? (
                  <div className="mt-4 flex flex-wrap gap-2 border-t border-[var(--border)] pt-4">
                    {progressSummaries.slice(0, 8).map((item, idx) => {
                      const pathId = item.book_id || `path-${idx}`;
                      const label = item.name || pathId;
                      return (
                        <Link
                          key={pathId}
                          href={`/learning/mastery/${encodeURIComponent(pathId)}`}
                          className="inline-flex items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--secondary)] px-3 py-2 text-xs text-[var(--foreground)] transition-colors hover:border-[var(--primary)]"
                        >
                          <span className="whitespace-nowrap font-medium">{label}</span>
                          {item.avg_mastery_pct > 0 && (
                            <span className="tabular-nums text-[var(--muted-foreground)]">
                              {Math.round(item.avg_mastery_pct)}%
                            </span>
                          )}
                        </Link>
                      );
                    })}
                  </div>
                ) : (
                  <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-[var(--border)] pt-4">
                    <span className="text-xs text-[var(--muted-foreground)]">
                      {t("profile.stageRecommendedSubjects", {
                        defaultValue: "Suggested for your stage:",
                      })}
                    </span>
                    {stageSubjects.map((subject) => (
                      <Link
                        key={subject.subjectId}
                        href={`/learning/mastery?subject=${encodeURIComponent(subject.subjectId)}`}
                        className="inline-flex items-center whitespace-nowrap rounded-full border border-[var(--border)] bg-[var(--secondary)] px-3 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                      >
                        {zh ? subject.nameZh : subject.nameEn}
                      </Link>
                    ))}
                  </div>
                )}
              </section>
            </div>

            {/* Right 5 Columns: Learning Preferences + Weekly Focus + Data Sovereignty + Auth */}
            <div className="space-y-5 lg:col-span-5">
              {/* Personalized Tutor Preferences (replaces dead placeholder slot with real backend-wired prefs) */}
              <section
                data-testid="profile-learning-prefs"
                className="space-y-4 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6"
              >
                <div className="flex items-start gap-3">
                  <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[var(--secondary)] text-[var(--primary)]">
                    <Sparkles size={17} aria-hidden="true" />
                  </div>
                  <div className="min-w-0">
                    <h2 className="text-sm font-semibold text-[var(--foreground)]">
                      {t("profile.learningPrefsTitle", {
                        defaultValue: "How I Learn Best",
                      })}
                    </h2>
                    <p className="mt-0.5 text-xs leading-relaxed text-[var(--muted-foreground)]">
                      {t("profile.learningPrefsDesc", {
                        defaultValue:
                          "Shapes your tutor's analogies, pacing, and quiet study goal without exam pressure.",
                      })}
                    </p>
                  </div>
                </div>

                {/* Current Study Goal / Pure Curiosity */}
                <div className="space-y-2 border-t border-[var(--border)] pt-3.5">
                  <div className="flex items-center justify-between gap-2">
                    <label
                      htmlFor="profile-study-goal-input"
                      className="text-xs font-medium text-[var(--foreground)]"
                    >
                      {t("profile.studyGoalLabel", {
                        defaultValue: "Current focus or goal (optional)",
                      })}
                    </label>
                    <button
                      type="button"
                      onClick={() =>
                        commitGoal(
                          t("profile.studyGoalCuriosityPreset", {
                            defaultValue: "Self-paced learning out of curiosity",
                          }),
                        )
                      }
                      className="text-xs font-medium text-[var(--primary)] hover:underline"
                    >
                      {t("profile.studyGoalCuriosityBtn", {
                        defaultValue: "Pure curiosity",
                      })}
                    </button>
                  </div>
                  <input
                    id="profile-study-goal-input"
                    data-testid="profile-study-goal-input"
                    type="text"
                    maxLength={80}
                    value={goalDraft}
                    onChange={(e) => setGoalDraft(e.target.value)}
                    onBlur={() => commitGoal(goalDraft)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && !e.nativeEvent.isComposing) {
                        e.preventDefault();
                        commitGoal(goalDraft);
                      }
                    }}
                    placeholder={t("profile.studyGoalPlaceholder", {
                      defaultValue: "e.g. Probability finals, or learning for fun",
                    })}
                    className="h-9 w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 text-xs text-[var(--foreground)] outline-none focus:border-[var(--ring)]"
                  />
                </div>

                {/* Familiar Analogy Worldview */}
                <div className="space-y-2 border-t border-[var(--border)] pt-3.5">
                  <p className="text-xs font-medium text-[var(--foreground)]">
                    {t("profile.worldviewLabel", {
                      defaultValue: "Familiar analogy world",
                    })}
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {WORLDVIEW_CHOICES.map((opt) => {
                      const active = worldviewPreset === opt.value;
                      return (
                        <button
                          key={opt.value}
                          type="button"
                          aria-pressed={active}
                          onClick={() => {
                            if (typeof updateAccount !== "function") return;
                            void updateAccount({
                              initialized: true,
                              learning_worldview: {
                                preset: opt.value,
                                custom_domain:
                                  opt.value === "custom" ? customDomainDraft.trim() : "",
                              },
                            });
                          }}
                          className={`inline-flex h-7 items-center whitespace-nowrap rounded-full border px-2.5 text-xs transition-colors ${
                            active
                              ? "border-[var(--primary)] bg-[var(--accent)] font-medium text-[var(--accent-foreground)]"
                              : "border-[var(--border)] bg-[var(--background)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                          }`}
                        >
                          {t(opt.labelKey)}
                        </button>
                      );
                    })}
                  </div>
                  {worldviewPreset === "custom" && (
                    <input
                      type="text"
                      maxLength={60}
                      value={customDomainDraft}
                      onChange={(e) => setCustomDomainDraft(e.target.value)}
                      onBlur={() => commitCustomDomain(customDomainDraft)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" && !e.nativeEvent.isComposing) {
                          e.preventDefault();
                          commitCustomDomain(customDomainDraft);
                        }
                      }}
                      placeholder={t("cognitive.worldview.customPlaceholder", {
                        defaultValue: "e.g. photography, music theory, basketball",
                      })}
                      className="h-9 w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 text-xs text-[var(--foreground)] outline-none focus:border-[var(--ring)]"
                    />
                  )}
                </div>

                {/* Explanation Rhythm */}
                <div className="space-y-2.5 border-t border-[var(--border)] pt-3.5">
                  <div>
                    <p className="mb-1.5 text-xs font-medium text-[var(--foreground)]">
                      {t("profile.rhythm.feynmanLabel", {
                        defaultValue: "Questioning rhythm",
                      })}
                    </p>
                    <div className="flex flex-wrap gap-1.5">
                      {FEYNMAN_CHOICES.map((opt) => {
                        const active = feynmanFirst === opt.value;
                        return (
                          <button
                            key={opt.value}
                            type="button"
                            aria-pressed={active}
                            onClick={() => {
                              if (typeof updateAccount !== "function") return;
                              void updateAccount({
                                initialized: true,
                                pedagogy_rhythm: {
                                  feynman_first: opt.value,
                                  one_bite: oneBite,
                                },
                              });
                            }}
                            className={`inline-flex h-7 items-center whitespace-nowrap rounded-full border px-2.5 text-xs transition-colors ${
                              active
                                ? "border-[var(--primary)] bg-[var(--accent)] font-medium text-[var(--accent-foreground)]"
                                : "border-[var(--border)] bg-[var(--background)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                            }`}
                          >
                            {t(opt.labelKey)}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                  <div>
                    <p className="mb-1.5 text-xs font-medium text-[var(--foreground)]">
                      {t("profile.rhythm.oneBiteLabel", {
                        defaultValue: "Explanation depth per turn",
                      })}
                    </p>
                    <div className="flex flex-wrap gap-1.5">
                      {ONE_BITE_CHOICES.map((opt) => {
                        const active = oneBite === opt.value;
                        return (
                          <button
                            key={opt.value}
                            type="button"
                            aria-pressed={active}
                            onClick={() => {
                              if (typeof updateAccount !== "function") return;
                              void updateAccount({
                                initialized: true,
                                pedagogy_rhythm: {
                                  feynman_first: feynmanFirst,
                                  one_bite: opt.value,
                                },
                              });
                            }}
                            className={`inline-flex h-7 items-center whitespace-nowrap rounded-full border px-2.5 text-xs transition-colors ${
                              active
                                ? "border-[var(--primary)] bg-[var(--accent)] font-medium text-[var(--accent-foreground)]"
                                : "border-[var(--border)] bg-[var(--background)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                            }`}
                          >
                            {t(opt.labelKey)}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </div>
              </section>

              <WeeklyFocusSummaryCardLazy />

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
