"use client";
import dynamic from "next/dynamic";
import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { ModelsWorkspace } from "@/components/settings/ModelsWorkspace";
import { SettingsPageHeader } from "@/components/settings/shared";
import { ImageDescriptionModelSetting } from "@/features/settings/sections/ImageDescriptionModelSetting";
import { apiFetch, apiUrl } from "@/lib/api";

const LazyOfflineMultimodalPacksCard = dynamic(
  () =>
    import("./OfflineMultimodalPacksCard").then(
      (m) => m.OfflineMultimodalPacksCard,
    ),
  { ssr: false },
);

type VisionSelection = { profile_id: string; model_id: string } | null;

export default function MultimodalSettingsPage() {
  const { t } = useTranslation();
  const [visionModel, setVisionModel] = useState<VisionSelection>(null);
  const [visionLoaded, setVisionLoaded] = useState(false);
  const [savingVision, setSavingVision] = useState(false);

  useEffect(() => {
    let alive = true;
    void apiFetch(apiUrl("/api/settings/document-parsing"))
      .then((res) => (res.ok ? res.json() : null))
      .then((data: { image_description_model?: VisionSelection } | null) => {
        if (!alive || !data) return;
        setVisionModel(data.image_description_model ?? null);
        setVisionLoaded(true);
      })
      .catch(() => {
        if (alive) setVisionLoaded(true);
      });
    return () => {
      alive = false;
    };
  }, []);

  const handleVisionChange = useCallback(async (selection: VisionSelection) => {
    setVisionModel(selection);
    setSavingVision(true);
    try {
      await apiFetch(apiUrl("/api/settings/document-parsing"), {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ image_description_model: selection }),
      });
    } catch {
      // Non-fatal: user can retry selection.
    } finally {
      setSavingVision(false);
    }
  }, []);

  return (
    <div>
      <SettingsPageHeader
        title={t("Vision & Multimodal")}
        description={t(
          "Configure your vision model for scanned PDFs, screenshots and handwriting, plus image and video generation models.",
        )}
      />
      {visionLoaded && (
        <div className="mb-6">
          <ImageDescriptionModelSetting
            value={visionModel}
            disabled={savingVision}
            onChange={(selection) => void handleVisionChange(selection)}
          />
        </div>
      )}
      <LazyOfflineMultimodalPacksCard />
      <ModelsWorkspace page="multimodal" />
    </div>
  );
}
