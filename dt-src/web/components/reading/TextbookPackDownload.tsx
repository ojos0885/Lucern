"use client";

import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useAtlasPackInstaller } from "@/features/pedagogy/hooks/useAtlasPackInstaller";
import {
  formatPackSizeMb,
  isAtlasPackTaskTerminal,
  type AtlasPackCatalogItem,
} from "@/features/pedagogy/transport/atlas-packs-api";
import { Button } from "@/shared/ui/Button";

export function TextbookPackDownload({ pack, onInstalled }: {
  pack: AtlasPackCatalogItem;
  onInstalled: (subjectId: string) => void;
}) {
  const { t } = useTranslation();
  const [pending, setPending] = useState(false);
  const [failed, setFailed] = useState(false);
  const inFlight = useRef(false);
  const sid = pack.subject_id;
  const { tasksBySubject, startInstall, cancelInstall, trackActiveTask } = useAtlasPackInstaller({
    onTaskTerminal: (task) => {
      if (task.status === "completed") onInstalled(sid);
    },
  });
  useEffect(() => {
    if (pack.active_task && !isAtlasPackTaskTerminal(pack.active_task.status)) {
      trackActiveTask(sid, pack.active_task);
    }
  }, [pack.active_task, sid, trackActiveTask]);
  const task = tasksBySubject[sid] ?? pack.active_task;
  const busy = task && !isAtlasPackTaskTerminal(task.status);
  async function act() {
    if (inFlight.current) return;
    inFlight.current = true;
    setPending(true);
    setFailed(false);
    try {
      if (task && busy) await cancelInstall(sid, task.task_id);
      else await startInstall(sid);
    } catch {
      setFailed(true);
    } finally {
      inFlight.current = false;
      setPending(false);
    }
  }
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-muted px-3 py-2 text-xs">
      <span role="status" className="min-w-0 flex-1">
        {failed || task?.status === "failed"
          ? t("atlasPacks.stage.failed")
          : task && busy
            ? t(`atlasPacks.stage.${task.status}`, { pct: Math.round(task.progress_pct ?? 0) })
            : t("phase1_ui.textbookBridge.packRequired")}
      </span>
      <Button type="button" data-testid="bridge-pack-action" disabled={pending} onClick={() => void act()}>
        {busy ? t("atlasPacks.cancelBtn") : t("atlasPacks.downloadBtn", { size: formatPackSizeMb(pack.size_bytes) })}
      </Button>
    </div>
  );
}
