"use client";

import { useCallback, useEffect, useState } from "react";
import {
  DEFAULT_LOCAL_SCHOLAR_AVATAR,
  getLocalScholarAvatarMarker,
  getLocalScholarName,
  LOCAL_SCHOLAR_AVATAR_EVENT,
  LOCAL_SCHOLAR_NAME_EVENT,
  setLocalScholarAvatarMarker,
  setLocalScholarName,
} from "@/lib/scholar-avatar-marker";
import { updateAccountLearningProfile } from "@/features/pedagogy/store/cognitive-profile-store";

/**
 * Lightweight, SSR-safe local scholar identity hook.
 * Reads instant localStorage cache after mount (zero extra network calls on hot
 * chat paint) and stays automatically hydrated when cognitive_profile.json loads
 * or when /profile / onboarding updates the learner's name or avatar.
 */
export function useScholarIdentity() {
  const [preferredName, setPreferredNameState] = useState("");
  const [avatarMarker, setAvatarMarkerState] = useState(DEFAULT_LOCAL_SCHOLAR_AVATAR);
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    const syncName = () => setPreferredNameState(getLocalScholarName());
    const syncAvatar = () => setAvatarMarkerState(getLocalScholarAvatarMarker());
    const timer = window.setTimeout(() => {
      syncName();
      syncAvatar();
      setMounted(true);
    }, 0);
    window.addEventListener(LOCAL_SCHOLAR_NAME_EVENT, syncName);
    window.addEventListener(LOCAL_SCHOLAR_AVATAR_EVENT, syncAvatar);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener(LOCAL_SCHOLAR_NAME_EVENT, syncName);
      window.removeEventListener(LOCAL_SCHOLAR_AVATAR_EVENT, syncAvatar);
    };
  }, []);

  const savePreferredName = useCallback((raw: string) => {
    const trimmed = raw.trim().slice(0, 48);
    setLocalScholarName(trimmed);
    setPreferredNameState(trimmed);
    void updateAccountLearningProfile({ preferred_name: trimmed });
  }, []);

  const saveAvatarMarker = useCallback((marker: string) => {
    const trimmed = marker.trim() || DEFAULT_LOCAL_SCHOLAR_AVATAR;
    setLocalScholarAvatarMarker(trimmed);
    setAvatarMarkerState(trimmed);
    if (!trimmed.startsWith("local-img:")) {
      void updateAccountLearningProfile({ local_avatar: trimmed });
    }
  }, []);

  return {
    mounted,
    preferredName,
    avatarMarker,
    savePreferredName,
    saveAvatarMarker,
  };
}
