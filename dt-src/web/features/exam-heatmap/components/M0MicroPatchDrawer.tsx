"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  ArrowRight,
  Clock,
  Layers,
  Loader2,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  fetchM0MicroPack,
  type M0MicroPatchItem,
  type M0MicroPatchPackResponse,
} from "@/features/exam-heatmap/transport/exam-heatmap-api";
import { scopedUrl } from "@/lib/workspace-scope";
import { Dialog } from "@/shared/ui/Dialog";
import { InlineMathText } from "@/shared/ui/InlineMathText";

export interface M0MicroPatchDrawerProps {
  open: boolean;
  subjectId?: string;
  workspaceId?: string;
  onClose: () => void;
  onSelectAnchorKc?: (atlasKcId: string) => void;
}

function wrapFormulaLatex(raw: string): string {
  const trimmed = raw.trim();
  if (!trimmed) return "";
  if (
    trimmed.startsWith("$") ||
    trimmed.startsWith("\\(") ||
    trimmed.startsWith("\\[")
  ) {
    return trimmed;
  }
  return `$${trimmed}$`;
}

export function M0MicroPatchDrawer({
  open,
  subjectId = "u_calc",
  workspaceId,
  onClose,
  onSelectAnchorKc,
}: M0MicroPatchDrawerProps) {
  const { t } = useTranslation();
  const router = useRouter();
  const requestKey = `${subjectId}:${workspaceId ?? ""}`;
  const [state, setState] = useState<{
    loadedKey: string;
    pack: M0MicroPatchPackResponse | null;
    error: string;
  }>({
    loadedKey: "",
    pack: null,
    error: "",
  });

  useEffect(() => {
    if (!open) return;
    let alive = true;
    void fetchM0MicroPack(subjectId, workspaceId)
      .then((res) => {
        if (alive) {
          setState({ loadedKey: requestKey, pack: res, error: "" });
        }
      })
      .catch((err) => {
        if (alive) {
          setState({
            loadedKey: requestKey,
            pack: null,
            error:
              err instanceof Error
                ? err.message
                : t("examHeatmap.m0.loadError", {
                    defaultValue: "Could not load M0 micro-patch pack.",
                  }),
          });
        }
      });
    return () => {
      alive = false;
    };
  }, [open, requestKey, subjectId, t, workspaceId]);

  const loading = open && state.loadedKey !== requestKey;
  const pack = state.loadedKey === requestKey ? state.pack : null;
  const error = state.loadedKey === requestKey ? state.error : "";
  const items = pack?.items ?? [];

  const handlePracticeDrill = (item: M0MicroPatchItem) => {
    if (item.micro_drill_level_no) {
      const target = `/learning/practice?tab=calc300&level=${item.micro_drill_level_no}`;
      router.push(
        workspaceId && workspaceId !== "*"
          ? scopedUrl(target, workspaceId)
          : scopedUrl(target),
      );
      onClose();
    } else if (item.anchor_atlas_kc_id && onSelectAnchorKc) {
      onSelectAnchorKc(item.anchor_atlas_kc_id);
      onClose();
    }
  };

  return (
    <Dialog
      open={open}
      onClose={onClose}
      size="lg"
      title={t("examHeatmap.m0.title", {
        defaultValue: "M0 Prerequisite Micro-Patches",
      })}
      description={
        pack
          ? t("examHeatmap.m0.subtitleLoaded", {
              count: items.length,
              minutes: pack.total_est_minutes ?? 0,
              defaultValue:
                "{{count}} essential bridge cards · ~{{minutes}} min total",
            })
          : t("examHeatmap.m0.subtitle", {
              defaultValue:
                "Bridge high-frequency calculus gaps before starting main chapters.",
            })
      }
      closeLabel={t("examHeatmap.common.close", { defaultValue: "Close" })}
    >
      <div data-testid="m0-micro-patch-drawer" className="space-y-3">
        {loading ? (
          <div className="flex items-center justify-center gap-2 py-12 text-[13px] text-[var(--muted-foreground)]">
            <Loader2 size={16} className="animate-spin" aria-hidden="true" />
            <span>
              {t("examHeatmap.m0.loading", {
                defaultValue: "Loading M0 micro-patches...",
              })}
            </span>
          </div>
        ) : error ? (
          <div className="rounded-xl border border-[var(--destructive)] bg-[var(--warning-surface)] p-4 text-[13px] text-[var(--destructive)]">
            {error}
          </div>
        ) : items.length > 0 ? (
          items.map((item) => {
            const formulas = item.formula_sheet_latex ?? [];
            const consumers = item.consumer_u_calc_kc_ids ?? [];
            return (
              <article
                key={item.m0_pack_id}
                data-testid={`m0-card-${item.m0_pack_id}`}
                className="space-y-3 rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-1.5 text-[12px]">
                      <span className="inline-flex items-center rounded-full bg-[var(--accent)] px-2 py-0.5 font-semibold tabular-nums text-[var(--accent-foreground)]">
                        {t("examHeatmap.m0.stepBadge", {
                          order: item.order,
                          defaultValue: "M0 · #{{order}}",
                        })}
                      </span>
                      <span className="inline-flex items-center gap-1 tabular-nums text-[var(--muted-foreground)]">
                        <Clock size={12} aria-hidden="true" />
                        {t("examHeatmap.m0.estMinutes", {
                          minutes: item.est_minutes,
                          defaultValue: "~{{minutes}} min",
                        })}
                      </span>
                      <span
                        className={`inline-flex items-center rounded-full px-2 py-0.5 font-medium ${
                          item.anchor_atlas_kc_id
                            ? "bg-[var(--info-surface)] text-[var(--info-foreground)]"
                            : "bg-[var(--secondary)] text-[var(--foreground-secondary)]"
                        }`}
                      >
                        {item.anchor_atlas_kc_id
                          ? t("examHeatmap.m0.strategyAtlas", {
                              defaultValue: "Linked Prerequisite",
                            })
                          : t("examHeatmap.m0.strategyInline", {
                              defaultValue: "Inline Supplement",
                            })}
                      </span>
                    </div>
                    <h3 className="font-serif text-[14.5px] font-semibold text-[var(--foreground)]">
                      <InlineMathText text={item.title_zh} inlineDisplayMath />
                    </h3>
                  </div>
                </div>

                {formulas.length > 0 ? (
                  <div className="space-y-1.5 rounded-xl border border-[var(--border)] bg-[var(--background)] p-3">
                    <div className="flex items-center gap-1.5 text-[12px] font-semibold text-[var(--foreground-secondary)]">
                      <Layers size={12} aria-hidden="true" />
                      <span>
                        {t("examHeatmap.m0.formulaSheetHeading", {
                          defaultValue: "Core Formulas",
                        })}
                      </span>
                    </div>
                    <ul className="space-y-1.5 text-[13px] text-[var(--foreground)]">
                      {formulas.map((tex, idx) => (
                        <li key={idx} className="overflow-x-auto py-0.5">
                          <InlineMathText
                            text={wrapFormulaLatex(tex)}
                            inlineDisplayMath
                          />
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : null}

                {item.pitfall_zh ? (
                  <div className="flex items-start gap-2 rounded-lg bg-[var(--warning-surface)] px-3 py-2 text-[12.5px] text-[var(--warning-foreground)]">
                    <AlertTriangle
                      size={14}
                      className="mt-0.5 shrink-0"
                      aria-hidden="true"
                    />
                    <div className="min-w-0 flex-1">
                      <InlineMathText text={item.pitfall_zh} inlineDisplayMath />
                    </div>
                  </div>
                ) : null}

                <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                  <div className="flex flex-wrap items-center gap-1.5 text-[12px] text-[var(--muted-foreground)]">
                    {item.anchor_atlas_kc_id ? (
                      <span className="rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-0.5 font-mono">
                        {item.anchor_atlas_kc_id}
                      </span>
                    ) : null}
                    {consumers.slice(0, 2).map((kid) => (
                      <span
                        key={kid}
                        className="rounded-md bg-[var(--muted)] px-2 py-0.5 font-mono"
                      >
                        {kid}
                      </span>
                    ))}
                  </div>
                  {item.micro_drill_level_no ||
                  (item.anchor_atlas_kc_id && onSelectAnchorKc) ? (
                    <button
                      type="button"
                      data-testid={`m0-practice-btn-${item.m0_pack_id}`}
                      onClick={() => handlePracticeDrill(item)}
                      className="inline-flex min-h-8 items-center gap-1 rounded-lg bg-[var(--primary)] px-3 py-1 text-[12.5px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
                    >
                      <span>
                        {item.micro_drill_level_no
                          ? t("examHeatmap.m0.drillBtn", {
                              level: item.micro_drill_level_no,
                              defaultValue: "Quick Drill #{{level}}",
                            })
                          : t("examHeatmap.m0.jumpKcBtn", {
                              defaultValue: "Open Prerequisite",
                            })}
                      </span>
                      <ArrowRight size={12} aria-hidden="true" />
                    </button>
                  ) : null}
                </div>
              </article>
            );
          })
        ) : (
          <p className="py-10 text-center text-[13px] text-[var(--muted-foreground)]">
            {t("examHeatmap.m0.empty", {
              defaultValue: "No M0 micro-patches available for this subject.",
            })}
          </p>
        )}
      </div>
    </Dialog>
  );
}
