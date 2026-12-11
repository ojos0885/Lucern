"use client";

import { useCallback } from "react";
import { recoveryPrincipal } from "@/lib/recovery-principal";
import { normalizeLearningDisplay, publishLearningDisplay } from "@/lib/learning-display";
import { apiFetch, apiUrl } from "@/lib/api";
import { asJsonOrThrow } from "@/shared/api/client";
import { invalidateLLMOptionsCache } from "@/lib/llm-options";
import { applyExtensionPayload } from "@/lib/settings-extensions";
import {
  firstIncompleteModel,
  modelTestKey,
  reconcileProviderSave,
  modelTestFingerprint,
} from "@/lib/model-settings";
import { reconcileRegistrySave, type RegistryEdit } from "@/lib/provider-registry";
import { type ServiceName, type Catalog } from "@/lib/model-catalog-types";
import { type UiSettings, type SystemStatus, type StoredDraft, cloneCatalog } from "./settings-model";
import type { useSettingsState } from "./settings-state";
import type { useAppearanceSettings } from "./appearance-store";

export function useSettingsActions(
  state: ReturnType<typeof useSettingsState>,
  appearance: ReturnType<typeof useAppearanceSettings>,
) {
  const {
    t,
    router,
    setStatus,
    serverDisplayLoadedRef,
    captureSettingsOwnership,
    displayOwnerRef,
    learningDisplay,
    setLearningDisplay,
    catalog,
    setCatalog,
    draft,
    setDraft,
    catalogEditable,
    setStoredDraft,
    setSavedSignature,
    setDraftRevision,
    setToast,
    setSaving,
    setApplying,
    setFocusModel,
    setModelTests,
    extensionsRef,
    pendingRef,
    clearPending,
    envelopeSignatureRef,
  } = state;
  const { applyUi } = appearance;
  const draftEnvelope = useCallback(
    () => ({
      catalog: catalogEditable ? draft : null,
      extensions: Object.fromEntries(pendingRef.current.entries()),
    }),
    [catalogEditable, draft, pendingRef],
  );
  /**
   * Save Draft — write everything unsaved to the draft store and stop there.
   *
   * Nothing here reaches the files the runtime resolves against, which is the
   * entire difference from Apply. It covers the pages that keep state outside
   * the catalog too; previously this button only ever wrote the catalog and
   * reported success for edits it had not touched.
   */
  const saveDraft = useCallback(async (): Promise<boolean | null> => {
    const isCurrent = captureSettingsOwnership();
    setSaving(true);
    const signature = envelopeSignatureRef.current;
    try {
      const response = await apiFetch(apiUrl("/api/settings"), {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pending: draftEnvelope() }),
      });
      if (!isCurrent()) return null;
      const payload = await asJsonOrThrow(response);
      if (!isCurrent()) return null;
      setStoredDraft(payload.pending ?? null);
      setSavedSignature(signature);
      setToast(t("Draft saved — not applied yet"));
      return true;
    } catch (err) {
      if (!isCurrent()) return null;
      setToast(
        t("Could not save the draft: {{message}}", {
          message: err instanceof Error ? err.message : String(err),
        }),
      );
      return false;
    } finally {
      if (isCurrent()) setSaving(false);
    }
  }, [
    captureSettingsOwnership, draftEnvelope, envelopeSignatureRef, setSavedSignature, setSaving,
    setStoredDraft, setToast, t,
  ]);
  /** Apply one model-service editor without promoting unrelated settings. */
  const applyService = useCallback(
    async (service: ServiceName): Promise<boolean> => {
      setApplying(true);
      try {
        const response = await apiFetch(apiUrl("/api/settings/apply/service"), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            service,
            config: draft.services[service],
          }),
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const payload = (await response.json()) as {
          catalog: Catalog;
          draft: StoredDraft | null;
        };
        const appliedService = cloneCatalog(payload.catalog).services[service];
        setCatalog(payload.catalog);
        setDraft((current) => {
          const next = cloneCatalog(current);
          if (JSON.stringify(current.services[service]) === JSON.stringify(draft.services[service]))
            next.services[service] = appliedService;
          return next;
        });
        setStoredDraft(payload.draft ?? null);
        // The remaining in-memory edits may or may not match an older stored
        // draft. Mark them unsaved rather than claiming more durability than
        // this service-scoped action provided.
        setSavedSignature(null);
        invalidateLLMOptionsCache();
        try {
          const statusResponse = await apiFetch(apiUrl("/api/system/status"));
          if (statusResponse.ok) {
            setStatus((await statusResponse.json()) as SystemStatus);
          }
        } catch {
          // The catalog is already live. A status refresh failure should not
          // turn a successful apply into a failure or keep the dialog open.
        }
        setToast(t("Applied"));
        return true;
      } catch (err) {
        setToast(
          t("Could not apply: {{message}}", {
            message: err instanceof Error ? err.message : String(err),
          }),
        );
        return false;
      } finally {
        setApplying(false);
      }
    },
    [draft.services, setApplying, setCatalog, setDraft, setSavedSignature, setStatus, setStoredDraft, setToast, t],
  );
  const saveRegistry = useCallback(
    async (edit: RegistryEdit): Promise<boolean> => {
      setApplying(true);
      try {
        const response = await apiFetch(apiUrl("/api/settings/apply/registry"), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(edit),
        });
        const payload = await response.json();
        if (!response.ok)
          throw new Error(typeof payload.detail === "string" ? payload.detail : `HTTP ${response.status}`);
        setCatalog(payload.catalog);
        setDraft((current) => reconcileRegistrySave(current, draft, payload.catalog, edit));
        const normalized = reconcileRegistrySave(draft, draft, payload.catalog, edit);
        setModelTests((current) => {
          const next = { ...current };
          for (const [key, result] of Object.entries(next)) {
            const [service, profileId, modelId] = JSON.parse(key) as [ServiceName, string, string | null];
            if (result.fingerprint === modelTestFingerprint(draft, service, profileId, modelId))
              next[key] = {
                ...result,
                fingerprint: modelTestFingerprint(normalized, service, profileId, modelId),
              };
          }
          return next;
        });
        setStoredDraft(payload.draft ?? null);
        setSavedSignature(null);
        invalidateLLMOptionsCache();
        setToast(t("Applied"));
        return true;
      } catch (error) {
        setToast(
          t("Could not apply: {{message}}", {
            message: error instanceof Error ? error.message : String(error),
          }),
        );
        return false;
      } finally {
        setApplying(false);
      }
    },
    [draft, setApplying, setCatalog, setDraft, setModelTests, setSavedSignature, setStoredDraft, setToast, t],
  );
  const saveProvider = useCallback(
    async (service: ServiceName, profileId: string): Promise<boolean> => {
      const profile = draft.services[service].profiles.find((item) => item.id === profileId);
      if (!profile) return false;
      const connection = draft.connections?.find((item) => item.id === profile.connection_id);
      const activate =
        draft.services[service].active_profile_id === profileId &&
        (service !== "task" || !["inherit", "reference"].includes(draft.services.task.mode ?? "profiles"));
      setApplying(true);
      try {
        const response = await apiFetch(apiUrl("/api/settings/apply/provider"), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            service,
            profile,
            connection,
            activate,
            active_model_id: draft.services[service].active_model_id,
          }),
        });
        const payload = await response.json();
        if (!response.ok)
          throw new Error(typeof payload.detail === "string" ? payload.detail : `HTTP ${response.status}`);
        const live = payload.catalog as Catalog;
        setCatalog(live);
        setDraft((current) => reconcileProviderSave(current, draft, live, service, profileId));
        // Saving masks credentials and normalizes fields. Keep tests valid for
        // that exact submission; subsequent user edits still invalidate them.
        const normalized = reconcileProviderSave(draft, draft, live, service, profileId);
        setModelTests((current) => {
          const next = { ...current };
          const modelIds = service === "search" ? [undefined] : profile.models.map((model) => model.id);
          for (const modelId of modelIds) {
            const key = modelTestKey(service, profileId, modelId);
            const result = next[key];
            if (result?.fingerprint === modelTestFingerprint(draft, service, profileId, modelId))
              next[key] = {
                ...result,
                fingerprint: modelTestFingerprint(normalized, service, profileId, modelId),
              };
          }
          return next;
        });
        setStoredDraft(payload.draft ?? null);
        setSavedSignature(null);
        invalidateLLMOptionsCache();
        setToast(t("Provider saved"));
        return true;
      } catch (error) {
        setToast(
          t("Could not apply: {{message}}", {
            message: error instanceof Error ? error.message : String(error),
          }),
        );
        return false;
      } finally {
        setApplying(false);
      }
    },
    [draft, setApplying, setCatalog, setDraft, setModelTests, setSavedSignature, setStoredDraft, setToast, t],
  );
  /** Apply — move everything into the live files and clear the draft. */
  const applyCatalogWithResult = useCallback(async (): Promise<boolean | null> => {
    const displayOwner = recoveryPrincipal();
    const isCurrent = captureSettingsOwnership();
    // Name the culprit and take the user to the field that can fix it. The
    // old check only threw a generic message, so a blank model created on
    // another page blocked Apply with nothing on screen to act on.
    if (catalogEditable) {
      const incomplete = firstIncompleteModel(draft);
      if (incomplete) {
        setToast(
          t("Add a model ID for {{name}} on the {{page}} page before applying changes.", {
            name: incomplete.name || t("New model"),
            page: t(incomplete.page.labelKey),
          }),
        );
        setFocusModel(incomplete);
        router.push(
          `${incomplete.page.path}?profile=${encodeURIComponent(incomplete.profileId)}&model=${encodeURIComponent(incomplete.modelId)}`,
        );
        return null;
      }
    }

    setApplying(true);
    // Save the payloads and callbacks represented by this Apply. Edits made
    // during a request remain a new draft, including on the same page.
    const applyingExtensions = Array.from(pendingRef.current, ([key, payload]) => {
      const ext = extensionsRef.current.get(key);
      return { key, payload, save: ext?.dirty ? ext.save : null };
    });
    try {
      const uiPayload = applyingExtensions.find(({ key }) => key === "ui")?.payload as
        Partial<UiSettings> | undefined;
      if (
        uiPayload &&
        ("content_font_scale" in uiPayload || "content_line_spacing" in uiPayload) &&
        displayOwnerRef.current !== undefined &&
        displayOwnerRef.current !== displayOwner
      ) {
        throw new Error(t("Your account changed. Reload settings before applying learning text."));
      }
      // Pages still on screen save themselves — they refresh their own local
      // state and surface their own errors. Everything else pending is
      // written straight to the endpoint that owns it.
      for (const { key, payload, save } of applyingExtensions) {
        if (!isCurrent()) return null;
        if (save) await save();
        else await applyExtensionPayload(key, payload);
        if (!isCurrent()) return null;
        if (key === "ui") applyUi(payload as UiSettings);
      }

      if (!isCurrent()) return null;
      if (catalogEditable) {
        const response = await apiFetch(apiUrl("/api/settings/apply"), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ catalog: draft }),
        });
        if (!isCurrent()) return null;
        const payload = await asJsonOrThrow(response);
        if (!isCurrent()) return null;
        if (!payload.catalog) throw new Error("Missing catalog in apply response");
        setCatalog(payload.catalog);
        setDraft(cloneCatalog(payload.catalog));
        invalidateLLMOptionsCache();
        try {
          const statusResponse = await apiFetch(apiUrl("/api/system/status"));
          if (!isCurrent()) return null;
          if (statusResponse.ok) {
            const status = (await statusResponse.json()) as SystemStatus;
            if (!isCurrent()) return null;
            setStatus(status);
          }
        } catch {
          if (!isCurrent()) return null;
          /* Applying succeeded; diagnostics can be retried independently. */
        }
      } else {
        const response = await apiFetch(apiUrl("/api/settings"), {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ pending: null }),
        });
        if (!isCurrent()) return null;
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
      }
      if (!isCurrent()) return null;
      const appliedUi = applyingExtensions.find(({ key }) => key === "ui")?.payload as
        Partial<UiSettings> | undefined;
      if (
        displayOwner === recoveryPrincipal() &&
        appliedUi &&
        ("content_font_scale" in appliedUi || "content_line_spacing" in appliedUi)
      ) {
        let display = normalizeLearningDisplay({
          ...learningDisplay,
          ...appliedUi,
        });
        if (!serverDisplayLoadedRef.current) {
          // A partial edit after a failed settings load must inherit the
          // omitted field from the server, never from a placeholder default.
          const response = await apiFetch(apiUrl("/api/settings/display"));
          if (!isCurrent()) return null;
          display = normalizeLearningDisplay(await asJsonOrThrow(response));
          if (!isCurrent()) return null;
          serverDisplayLoadedRef.current = true;
        }
        setLearningDisplay(display);
        publishLearningDisplay(display, displayOwner);
      }
      if (!isCurrent()) return null;
      clearPending(new Map(applyingExtensions.map(({ key, payload }) => [key, payload])));
      setStoredDraft(null);
      setSavedSignature(null);
      setDraftRevision((value) => value + 1);
      setToast(t("Applied"));
      return true;
    } catch (err) {
      if (!isCurrent()) return null;
      setToast(
        t("Could not apply: {{message}}", {
          message: err instanceof Error ? err.message : String(err),
        }),
      );
      return false;
    } finally {
      if (isCurrent()) setApplying(false);
    }
    return null;
  }, [
    captureSettingsOwnership, catalogEditable, setApplying, pendingRef, draft, setToast, t, setFocusModel,
    router, extensionsRef, displayOwnerRef, clearPending, setStoredDraft, setSavedSignature,
    setDraftRevision, applyUi, setCatalog, setDraft, setStatus, learningDisplay, serverDisplayLoadedRef,
    setLearningDisplay,
  ]);
  const applyCatalog = useCallback(async (): Promise<void> => {
    await applyCatalogWithResult();
  }, [applyCatalogWithResult]);
  /** Throw the draft away and go back to what is actually live. */
  const discardDraft = useCallback(async () => {
    const isCurrent = captureSettingsOwnership();
    setApplying(true);
    try {
      const response = await apiFetch(apiUrl("/api/settings"), {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pending: null }),
      });
      if (!isCurrent()) return;
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      clearPending();
      setStoredDraft(null);
      setSavedSignature(null);
      setDraft(cloneCatalog(catalog));
      setToast(t("Draft discarded"));
      // Pages holding their own copy of a discarded payload have to re-read.
      setDraftRevision((value) => value + 1);
    } catch (err) {
      if (!isCurrent()) return;
      setToast(
        t("Could not discard the draft: {{message}}", {
          message: err instanceof Error ? err.message : String(err),
        }),
      );
    } finally {
      if (isCurrent()) setApplying(false);
    }
  }, [
    captureSettingsOwnership, catalog, clearPending, setApplying, setDraft, setDraftRevision,
    setSavedSignature, setStoredDraft, setToast, t,
  ]);
  return {
    saveDraft,
    applyService,
    saveRegistry,
    saveProvider,
    applyCatalogWithResult,
    applyCatalog,
    discardDraft,
  };
}
