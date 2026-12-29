import type { TFunction } from "i18next";
import { copyText } from "@/lib/clipboard";
import { notify } from "@/lib/notifications";

export function notifySnapshotSaved(t: TFunction, id: string) {
  notify(t("lab.snapshot.savedToast"), {
    tone: "success",
    placement: "bottom-right",
    action: {
      label: t("lab.snapshot.copyId"),
      onClick: async () => {
        try {
          await copyText(id);
          notify(t("Copied"), { tone: "success" });
        } catch {
          notify(t("lab.snapshot.copyFailed", { id }), { tone: "error" });
        }
      },
    },
  });
}
