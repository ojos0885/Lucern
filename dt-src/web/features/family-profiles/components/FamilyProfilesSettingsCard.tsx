"use client";

import { Check, Pencil, Plus, ShieldCheck, Trash2, Users } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import {
  inputClass,
  selectClass,
  selectOptionClass,
  SettingSection,
  subPanelClass,
} from "@/components/settings/shared";
import {
  FamilyProfilesClientError,
  manageFamilyProfiles,
} from "@/features/family-profiles/transport/family-profiles-client";
import { useAuthStatus } from "@/hooks/useAuthStatus";
import { changeFamilyPrincipal } from "@/lib/recovery-principal";
import { notifyAuthPrincipalChanged, type FamilyProfileSummary } from "@/lib/auth";

const AVATAR_COLOR_IDS = [
  "terracotta",
  "sage",
  "cobalt",
  "ochre",
  "sand",
] as const;

interface AvatarToneStyle {
  backgroundColor: string;
  color: string;
  borderColor: string;
}

const AVATAR_TONES: Record<string, AvatarToneStyle> = {
  terracotta: {
    backgroundColor: "var(--accent)",
    color: "var(--accent-foreground)",
    borderColor: "var(--primary)",
  },
  sage: {
    backgroundColor: "var(--success-surface)",
    color: "var(--success-foreground)",
    borderColor: "var(--success)",
  },
  cobalt: {
    backgroundColor: "var(--info-surface)",
    color: "var(--info-foreground)",
    borderColor: "var(--info)",
  },
  ochre: {
    backgroundColor: "var(--warning-surface)",
    color: "var(--warning-foreground)",
    borderColor: "var(--warning)",
  },
  sand: {
    backgroundColor: "var(--muted)",
    color: "var(--foreground)",
    borderColor: "var(--border)",
  },
};

function avatarToneStyle(color: string): AvatarToneStyle {
  return AVATAR_TONES[color] ?? AVATAR_TONES.terracotta;
}

function profileInitial(name: string): string {
  const trimmed = name.trim();
  return trimmed ? Array.from(trimmed)[0].toUpperCase() : "L";
}

function gradeBandLabel(
  t: (key: string) => string,
  gradeBand: string,
): string {
  switch (gradeBand) {
    case "primary":
      return t("familyProfiles.grade.primary");
    case "junior_high":
      return t("familyProfiles.grade.junior_high");
    case "senior_high":
      return t("familyProfiles.grade.senior_high");
    case "university":
      return t("familyProfiles.grade.university");
    default:
      return t("familyProfiles.grade.general");
  }
}

function formatFamilyProfileError(
  err: unknown,
  t: (key: string, opts?: Record<string, unknown>) => string,
  fallback: string,
): string {
  if (err instanceof FamilyProfilesClientError) {
    if (err.errorCode === "GUIDANCE_PIN_LOCKED_COOLDOWN") {
      return t("b2b.guidance.pinCooldownError", {
        seconds: Math.max(1, err.retryAfterSeconds),
      });
    }
    if (err.errorCode === "GUIDANCE_PIN_REQUIRED") {
      return t("familyProfiles.pinRequiredHint");
    }
    if (err.errorCode === "GUIDANCE_PIN_INVALID") {
      return t("b2b.guidance.pinInvalidError");
    }
    if (err.errorCode === "GUIDANCE_PIN_INVALID_FORMAT") {
      return t("b2b.guidance.pinFormatError");
    }
    return err.messageZh || err.message || fallback;
  }
  return err instanceof Error && err.message ? err.message : fallback;
}

export function FamilyProfilesSettingsCard() {
  const { t } = useTranslation();
  const {
    enabled,
    loading,
    statusAvailable,
    familyProfiles,
    activeFamilyProfileId,
    userId,
    guardianPinSet,
  } = useAuthStatus();

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [createOpen, setCreateOpen] = useState(false);
  const [createName, setCreateName] = useState("");
  const [createGradeBand, setCreateGradeBand] = useState("");
  const [createAvatarColor, setCreateAvatarColor] = useState<string>("terracotta");
  const [createPin, setCreatePin] = useState("");

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editName, setEditName] = useState("");
  const [editGradeBand, setEditGradeBand] = useState("");
  const [editAvatarColor, setEditAvatarColor] = useState<string>("terracotta");
  const [editPin, setEditPin] = useState("");

  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deletePin, setDeletePin] = useState("");

  if (enabled || loading || !statusAvailable) {
    return null;
  }

  const activeId = activeFamilyProfileId || userId;

  function openCreate() {
    setError(null);
    setEditingId(null);
    setConfirmDeleteId(null);
    setCreateName("");
    setCreateGradeBand("");
    setCreateAvatarColor("terracotta");
    setCreatePin("");
    setCreateOpen(true);
  }

  function startEdit(profile: FamilyProfileSummary) {
    setError(null);
    setCreateOpen(false);
    setConfirmDeleteId(null);
    setEditingId(profile.id);
    setEditName(profile.name);
    setEditGradeBand(profile.grade_band || "");
    setEditAvatarColor(profile.avatar_color || "terracotta");
    setEditPin("");
  }

  function startDelete(profileId: string) {
    setError(null);
    setCreateOpen(false);
    setEditingId(null);
    setConfirmDeleteId(profileId);
    setDeletePin("");
  }

  async function handleSwitch(profileId: string) {
    if (profileId === activeId) return;
    setError(null);
    setBusy(true);
    try {
      await changeFamilyPrincipal(() => manageFamilyProfiles({
        action: "switch",
        profile_id: profileId,
      }), notifyAuthPrincipalChanged);
    } catch (err) {
      setError(formatFamilyProfileError(err, t, t("familyProfiles.cardTitle")));
    } finally {
      setBusy(false);
    }
  }

  async function handleCreateSubmit(event: FormEvent) {
    event.preventDefault();
    const trimmed = createName.trim();
    if (!trimmed) return;
    setError(null);
    setBusy(true);
    try {
      await manageFamilyProfiles({
        action: "create",
        name: trimmed,
        grade_band: createGradeBand,
        avatar_color: createAvatarColor,
        ...(guardianPinSet ? { guardian_pin: createPin.trim() } : {}),
      });
      setCreateOpen(false);
      setCreateName("");
      setCreatePin("");
    } catch (err) {
      setError(formatFamilyProfileError(err, t, t("familyProfiles.addBtn")));
    } finally {
      setBusy(false);
    }
  }

  async function handleEditSubmit(event: FormEvent, profileId: string) {
    event.preventDefault();
    const trimmed = editName.trim();
    if (!trimmed) return;
    setError(null);
    setBusy(true);
    try {
      await manageFamilyProfiles({
        action: "update",
        profile_id: profileId,
        name: trimmed,
        grade_band: editGradeBand,
        avatar_color: editAvatarColor,
        ...(guardianPinSet ? { guardian_pin: editPin.trim() } : {}),
      });
      setEditingId(null);
      setEditPin("");
    } catch (err) {
      setError(formatFamilyProfileError(err, t, t("familyProfiles.editBtn")));
    } finally {
      setBusy(false);
    }
  }

  async function handleConfirmDelete(profileId: string) {
    setError(null);
    setBusy(true);
    try {
      await changeFamilyPrincipal(() => manageFamilyProfiles({
        action: "delete",
        profile_id: profileId,
        ...(guardianPinSet ? { guardian_pin: deletePin.trim() } : {}),
      }), notifyAuthPrincipalChanged);
      setConfirmDeleteId(null);
      setDeletePin("");
      setEditingId(null);
      setEditName("");
      setEditPin("");
    } catch (err) {
      setError(formatFamilyProfileError(err, t, t("familyProfiles.deleteBtn")));
    } finally {
      setBusy(false);
    }
  }

  return (
    <SettingSection
      title={t("familyProfiles.cardTitle")}
      description={t("familyProfiles.cardDesc")}
      data-testid="family-profiles-settings-section"
    >
      <div className="space-y-4 py-4">
        <div
          data-testid="family-profiles-boundary-note"
          className="flex items-start gap-2.5 rounded-xl border border-[var(--border)] bg-[var(--secondary)] px-3.5 py-2.5 text-[12.5px] leading-relaxed text-[var(--foreground-secondary)]"
        >
          <Users
            size={15}
            strokeWidth={1.75}
            className="mt-0.5 shrink-0 text-[var(--primary)]"
            aria-hidden="true"
          />
          <span>{t("familyProfiles.boundaryNote")}</span>
        </div>

        {guardianPinSet && (
          <div
            data-testid="family-profiles-pin-hint"
            className="flex items-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-[12.5px] text-[var(--muted-foreground)]"
          >
            <ShieldCheck
              size={14}
              strokeWidth={1.8}
              className="shrink-0 text-[var(--primary)]"
              aria-hidden="true"
            />
            <span>{t("familyProfiles.pinRequiredHint")}</span>
          </div>
        )}

        {error && (
          <div
            role="alert"
            data-testid="family-profiles-error"
            className="rounded-lg border border-[var(--danger-text)] bg-[var(--card)] px-3.5 py-2.5 text-[13px] text-[var(--danger-text)]"
          >
            {error}
          </div>
        )}

        <div className="space-y-2.5">
          {familyProfiles.map((profile) => {
            const isActive = profile.id === activeId;
            const isEditing = editingId === profile.id;
            const isDeleting = confirmDeleteId === profile.id;
            const tone = avatarToneStyle(profile.avatar_color);

            return (
              <div
                key={profile.id}
                data-testid={`family-profile-card-${profile.id}`}
                className={`rounded-xl border p-3.5 transition-colors ${
                  isActive
                    ? "border-[var(--primary)] bg-[var(--card)]"
                    : "border-[var(--border)] bg-[var(--card)]"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex min-w-0 items-center gap-3">
                    <span
                      aria-hidden="true"
                      className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full border text-[14px] font-semibold"
                      style={tone}
                    >
                      {profileInitial(profile.name)}
                    </span>
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="truncate text-[14px] font-medium text-[var(--foreground)]">
                          {profile.name}
                        </span>
                        {isActive && (
                          <span
                            data-testid={`family-profile-active-badge-${profile.id}`}
                            className="inline-flex items-center gap-1 rounded-full bg-[var(--accent)] px-2 py-0.5 text-[12px] font-medium text-[var(--accent-foreground)]"
                          >
                            <Check size={12} strokeWidth={2.2} aria-hidden="true" />
                            <span>{t("familyProfiles.activeBadge")}</span>
                          </span>
                        )}
                        {profile.is_default && (
                          <span className="inline-flex items-center rounded-full border border-[var(--border)] bg-[var(--secondary)] px-2 py-0.5 text-[12px] text-[var(--foreground-secondary)]">
                            {t("familyProfiles.defaultBadge")}
                          </span>
                        )}
                      </div>
                      <div className="mt-0.5 text-[12.5px] text-[var(--muted-foreground)]">
                        {gradeBandLabel(t, profile.grade_band)}
                      </div>
                    </div>
                  </div>

                  <div className="flex shrink-0 flex-wrap items-center gap-2">
                    {!isActive && (
                      <button
                        type="button"
                        data-testid={`family-profile-switch-${profile.id}`}
                        disabled={busy}
                        onClick={() => void handleSwitch(profile.id)}
                        className="rounded-lg border border-[var(--primary)] bg-[var(--primary)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-50"
                      >
                        {t("familyProfiles.switchBtn")}
                      </button>
                    )}

                    <button
                      type="button"
                      data-testid={`family-profile-edit-${profile.id}`}
                      disabled={busy}
                      onClick={() =>
                        isEditing ? setEditingId(null) : startEdit(profile)
                      }
                      className="inline-flex items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] disabled:opacity-50"
                    >
                      <Pencil size={12.5} aria-hidden="true" />
                      <span>{t("familyProfiles.editBtn")}</span>
                    </button>

                    {!profile.is_default && (
                      <button
                        type="button"
                        data-testid={`family-profile-delete-${profile.id}`}
                        disabled={busy}
                        onClick={() =>
                          isDeleting
                            ? setConfirmDeleteId(null)
                            : startDelete(profile.id)
                        }
                        className="inline-flex items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1.5 text-[12.5px] font-medium text-[var(--danger-text)] transition-colors hover:bg-[var(--muted)] disabled:opacity-50"
                      >
                        <Trash2 size={12.5} aria-hidden="true" />
                        <span>{t("familyProfiles.deleteBtn")}</span>
                      </button>
                    )}
                  </div>
                </div>

                {isEditing && (
                  <form
                    data-testid={`family-profile-edit-form-${profile.id}`}
                    onSubmit={(event) => void handleEditSubmit(event, profile.id)}
                    className={`mt-3 space-y-3 p-3 ${subPanelClass}`}
                  >
                    <div className="grid gap-3 sm:grid-cols-2">
                      <label className="block space-y-1">
                        <span className="block text-[12.5px] font-medium text-[var(--foreground)]">
                          {t("familyProfiles.nameLabel")}
                        </span>
                        <input
                          type="text"
                          required
                          maxLength={64}
                          value={editName}
                          onChange={(event) => setEditName(event.target.value)}
                          placeholder={t("familyProfiles.namePlaceholder")}
                          className={inputClass}
                        />
                      </label>
                      <label className="block space-y-1">
                        <span className="block text-[12.5px] font-medium text-[var(--foreground)]">
                          {t("familyProfiles.gradeBandLabel")}
                        </span>
                        <select
                          value={editGradeBand}
                          onChange={(event) => setEditGradeBand(event.target.value)}
                          className={selectClass}
                        >
                          <option value="" className={selectOptionClass}>
                            {t("familyProfiles.grade.general")}
                          </option>
                          <option value="primary" className={selectOptionClass}>
                            {t("familyProfiles.grade.primary")}
                          </option>
                          <option value="junior_high" className={selectOptionClass}>
                            {t("familyProfiles.grade.junior_high")}
                          </option>
                          <option value="senior_high" className={selectOptionClass}>
                            {t("familyProfiles.grade.senior_high")}
                          </option>
                          <option value="university" className={selectOptionClass}>
                            {t("familyProfiles.grade.university")}
                          </option>
                        </select>
                      </label>
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div className="flex items-center gap-2">
                        {AVATAR_COLOR_IDS.map((colorId) => {
                          const swatch = avatarToneStyle(colorId);
                          const selected = editAvatarColor === colorId;
                          return (
                            <button
                              key={colorId}
                              type="button"
                              aria-label={colorId}
                              aria-pressed={selected}
                              onClick={() => setEditAvatarColor(colorId)}
                              className={`h-6 w-6 rounded-full border-2 transition-transform ${
                                selected ? "scale-110" : "opacity-80 hover:opacity-100"
                              }`}
                              style={{
                                backgroundColor: swatch.backgroundColor,
                                borderColor: selected
                                  ? swatch.borderColor
                                  : "var(--border)",
                              }}
                            />
                          );
                        })}
                      </div>

                      {guardianPinSet && (
                        <label className="flex items-center gap-2">
                          <span className="text-[12.5px] font-medium text-[var(--foreground)]">
                            {t("familyProfiles.pinLabel")}
                          </span>
                          <input
                            type="password"
                            inputMode="numeric"
                            maxLength={4}
                            required
                            data-testid={`family-profile-edit-pin-${profile.id}`}
                            value={editPin}
                            onChange={(event) =>
                              setEditPin(event.target.value.replace(/\D+/g, "").slice(0, 4))
                            }
                            placeholder={t("familyProfiles.pinPlaceholder")}
                            className={`${inputClass} w-36`}
                          />
                        </label>
                      )}
                    </div>

                    <div className="flex items-center justify-end gap-2">
                      <button
                        type="button"
                        onClick={() => setEditingId(null)}
                        className="rounded-lg border border-[var(--border)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
                      >
                        {t("familyProfiles.cancelBtn")}
                      </button>
                      <button
                        type="submit"
                        disabled={busy || !editName.trim()}
                        data-testid={`family-profile-edit-save-${profile.id}`}
                        className="rounded-lg bg-[var(--primary)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--primary-foreground)] hover:opacity-90 disabled:opacity-50"
                      >
                        {t("familyProfiles.saveBtn")}
                      </button>
                    </div>
                  </form>
                )}

                {isDeleting && !profile.is_default && (
                  <div
                    data-testid={`family-profile-delete-confirm-${profile.id}`}
                    className={`mt-3 flex flex-wrap items-center justify-between gap-3 p-3 ${subPanelClass}`}
                  >
                    {guardianPinSet ? (
                      <label className="flex flex-wrap items-center gap-2">
                        <span className="text-[12.5px] font-medium text-[var(--foreground)]">
                          {t("familyProfiles.pinLabel")}
                        </span>
                        <input
                          type="password"
                          inputMode="numeric"
                          maxLength={4}
                          data-testid="family-profile-delete-pin-input"
                          value={deletePin}
                          onChange={(event) =>
                            setDeletePin(event.target.value.replace(/\D+/g, "").slice(0, 4))
                          }
                          placeholder={t("familyProfiles.pinPlaceholder")}
                          className={`${inputClass} w-40`}
                        />
                      </label>
                    ) : (
                      <span className="text-[12.5px] text-[var(--muted-foreground)]">
                        {profile.name}
                      </span>
                    )}
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => {
                          setConfirmDeleteId(null);
                          setDeletePin("");
                        }}
                        className="rounded-lg border border-[var(--border)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
                      >
                        {t("familyProfiles.cancelBtn")}
                      </button>
                      <button
                        type="button"
                        data-testid={`family-profile-confirm-delete-${profile.id}`}
                        disabled={busy || (guardianPinSet && deletePin.trim().length !== 4)}
                        onClick={() => void handleConfirmDelete(profile.id)}
                        className="rounded-lg bg-[var(--destructive)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--destructive-foreground)] hover:opacity-90 disabled:opacity-50"
                      >
                        {t("familyProfiles.confirmDelete")}
                      </button>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>

        {!createOpen ? (
          <button
            type="button"
            data-testid="family-profile-add-btn"
            onClick={openCreate}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3.5 py-2 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]"
          >
            <Plus size={14} strokeWidth={2} aria-hidden="true" />
            <span>{t("familyProfiles.addBtn")}</span>
          </button>
        ) : (
          <form
            data-testid="family-profile-create-form"
            onSubmit={(event) => void handleCreateSubmit(event)}
            className={`space-y-3 p-4 ${subPanelClass}`}
          >
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="block space-y-1">
                <span className="block text-[12.5px] font-medium text-[var(--foreground)]">
                  {t("familyProfiles.nameLabel")}
                </span>
                <input
                  type="text"
                  required
                  maxLength={64}
                  data-testid="family-profile-create-name"
                  value={createName}
                  onChange={(event) => setCreateName(event.target.value)}
                  placeholder={t("familyProfiles.namePlaceholder")}
                  className={inputClass}
                />
              </label>

              <label className="block space-y-1">
                <span className="block text-[12.5px] font-medium text-[var(--foreground)]">
                  {t("familyProfiles.gradeBandLabel")}
                </span>
                <select
                  data-testid="family-profile-create-grade"
                  value={createGradeBand}
                  onChange={(event) => setCreateGradeBand(event.target.value)}
                  className={selectClass}
                >
                  <option value="" className={selectOptionClass}>
                    {t("familyProfiles.grade.general")}
                  </option>
                  <option value="primary" className={selectOptionClass}>
                    {t("familyProfiles.grade.primary")}
                  </option>
                  <option value="junior_high" className={selectOptionClass}>
                    {t("familyProfiles.grade.junior_high")}
                  </option>
                  <option value="senior_high" className={selectOptionClass}>
                    {t("familyProfiles.grade.senior_high")}
                  </option>
                  <option value="university" className={selectOptionClass}>
                    {t("familyProfiles.grade.university")}
                  </option>
                </select>
              </label>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                {AVATAR_COLOR_IDS.map((colorId) => {
                  const swatch = avatarToneStyle(colorId);
                  const selected = createAvatarColor === colorId;
                  return (
                    <button
                      key={colorId}
                      type="button"
                      aria-label={colorId}
                      aria-pressed={selected}
                      onClick={() => setCreateAvatarColor(colorId)}
                      className={`h-6 w-6 rounded-full border-2 transition-transform ${
                        selected ? "scale-110" : "opacity-80 hover:opacity-100"
                      }`}
                      style={{
                        backgroundColor: swatch.backgroundColor,
                        borderColor: selected
                          ? swatch.borderColor
                          : "var(--border)",
                      }}
                    />
                  );
                })}
              </div>

              {guardianPinSet && (
                <label className="flex items-center gap-2">
                  <span className="text-[12.5px] font-medium text-[var(--foreground)]">
                    {t("familyProfiles.pinLabel")}
                  </span>
                  <input
                    type="password"
                    inputMode="numeric"
                    maxLength={4}
                    required
                    data-testid="family-profile-guardian-pin-input"
                    value={createPin}
                    onChange={(event) =>
                      setCreatePin(event.target.value.replace(/\D+/g, "").slice(0, 4))
                    }
                    placeholder={t("familyProfiles.pinPlaceholder")}
                    className={`${inputClass} w-40`}
                  />
                </label>
              )}
            </div>

            <div className="flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => {
                  setCreateOpen(false);
                  setCreatePin("");
                }}
                className="rounded-lg border border-[var(--border)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
              >
                {t("familyProfiles.cancelBtn")}
              </button>
              <button
                type="submit"
                disabled={
                  busy ||
                  !createName.trim() ||
                  (guardianPinSet && createPin.trim().length !== 4)
                }
                data-testid="family-profile-create-save"
                className="rounded-lg bg-[var(--primary)] px-3.5 py-1.5 text-[12.5px] font-medium text-[var(--primary-foreground)] hover:opacity-90 disabled:opacity-50"
              >
                {t("familyProfiles.saveBtn")}
              </button>
            </div>
          </form>
        )}
      </div>
    </SettingSection>
  );
}
