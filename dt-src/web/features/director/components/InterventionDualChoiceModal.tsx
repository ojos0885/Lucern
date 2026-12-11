"use client";

import {
  ArrowRight,
  BookOpenCheck,
  Compass,
  Lock,
  ShieldAlert,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import type { InterventionDualChoicePrompt } from "@/features/director/transport/director-api";
import { Dialog } from "@/shared/ui/Dialog";

export interface InterventionDualChoiceModalProps {
  open: boolean;
  prompt: InterventionDualChoicePrompt | null;
  strictLockEnabled?: boolean;
  onClose: () => void;
  onChooseWorkedDemo: () => void;
  onChooseDetour: (kcId: string, m0PackId?: string | null) => void;
}

export function InterventionDualChoiceModal({
  open,
  prompt,
  strictLockEnabled = false,
  onClose,
  onChooseWorkedDemo,
  onChooseDetour,
}: InterventionDualChoiceModalProps) {
  const { t } = useTranslation();

  if (!prompt) return null;

  const workedDemoOption = prompt.options.find(
    (opt) => opt.id === "worked_demo",
  );
  const detourOption = prompt.options.find((opt) => opt.id === "detour_1hop");

  const workedDemoLocked = Boolean(
    prompt.worked_demo_locked ||
      prompt.requires_pin ||
      strictLockEnabled ||
      (workedDemoOption && !workedDemoOption.enabled),
  );

  const detourKcId = (detourOption?.kc_id || prompt.detour_kc_id || "").trim();
  const detourPackId =
    detourOption?.m0_pack_id ?? prompt.detour_m0_pack_id ?? null;
  const detourEnabled = Boolean(
    prompt.detour_available &&
      (detourKcId || detourPackId) &&
      (!detourOption || detourOption.enabled),
  );

  return (
    <Dialog
      open={open}
      onClose={onClose}
      size="md"
      title={t("director.intervention.title", {
        defaultValue: "先换个视角，别在卡点硬耗",
      })}
      description={t("director.intervention.subtitle", {
        count: prompt.consecutive_misses,
        defaultValue:
          "这一步已连续卡住 {{count}} 次。你可以选择看完整拆解示范，或先回补一步前置基础。",
      })}
      closeLabel={t("director.intervention.closeLabel", {
        defaultValue: "关闭",
      })}
      footer={
        <button
          type="button"
          data-testid="intervention-keep-trying-btn"
          onClick={onClose}
          className="inline-flex min-h-[40px] items-center rounded-xl border border-[var(--border)] bg-[var(--background)] px-3.5 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)]"
        >
          {t("director.intervention.continueTryingBtn", {
            defaultValue: "先关闭，我自己再想一下",
          })}
        </button>
      }
    >
      <div data-testid="intervention-dual-choice-modal" className="space-y-3">
        {/* Choice 1: Worked Demo (respects strict_lock / requires_pin) */}
        <div
          className={`rounded-xl border p-4 ${
            workedDemoLocked
              ? "border-[var(--border)] bg-[var(--muted)]"
              : "border-[var(--border)] bg-[var(--background)]"
          }`}
        >
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0 flex-1 space-y-1">
              <div className="flex items-center gap-2 text-[14px] font-semibold text-[var(--foreground)]">
                {workedDemoLocked ? (
                  <Lock
                    size={15}
                    className="shrink-0 text-[var(--muted-foreground)]"
                    aria-hidden="true"
                  />
                ) : (
                  <BookOpenCheck
                    size={15}
                    className="shrink-0 text-[var(--primary)]"
                    aria-hidden="true"
                  />
                )}
                <span>
                  {t("director.intervention.workedDemoTitle", {
                    defaultValue: "看本题完整示范推导",
                  })}
                </span>
              </div>
              <p className="text-[12.5px] leading-relaxed text-[var(--muted-foreground)]">
                {workedDemoLocked
                  ? t("director.intervention.workedDemoLockedDesc", {
                      defaultValue:
                        "当前已开启严格防剧透锁（需家长/教师 PIN 解锁），暂不支持直接展开完整示范。",
                    })
                  : t("director.intervention.workedDemoDesc", {
                      defaultValue:
                        "逐步看清思路再换一道同型变式练习；示范浏览不会计入独立掌握度。",
                    })}
              </p>
              {workedDemoLocked ? (
                <div
                  data-testid="intervention-strict-lock-hint"
                  className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--warning-surface)] px-2.5 py-1 text-[12px] font-medium text-[var(--warning-foreground)]"
                >
                  <ShieldAlert size={13} aria-hidden="true" />
                  <span>
                    {t("director.intervention.strictLockPinBadge", {
                      defaultValue: "严格锁定已启用 · 需要 PIN",
                    })}
                  </span>
                </div>
              ) : null}
            </div>

            <button
              type="button"
              data-testid="intervention-worked-demo-btn"
              disabled={workedDemoLocked}
              onClick={() => {
                if (workedDemoLocked) return;
                onChooseWorkedDemo();
              }}
              className="inline-flex min-h-[40px] shrink-0 items-center gap-1.5 rounded-xl bg-[var(--primary)] px-3.5 text-[13px] font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-45"
            >
              <span>
                {workedDemoLocked
                  ? t("director.intervention.lockedBtnLabel", {
                      defaultValue: "已锁定",
                    })
                  : t("director.intervention.openWorkedDemoBtn", {
                      defaultValue: "查看示范",
                    })}
              </span>
              {!workedDemoLocked ? (
                <ArrowRight size={13} aria-hidden="true" />
              ) : null}
            </button>
          </div>
        </div>

        {/* Choice 2: 1-Hop Detour to Prerequisite KC / M0 Warmup */}
        {detourEnabled ? (
          <div className="rounded-xl border border-[var(--primary)] bg-[var(--accent)] p-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0 flex-1 space-y-1">
                <div className="flex items-center gap-2 text-[14px] font-semibold text-[var(--accent-foreground)]">
                  <Compass
                    size={15}
                    className="shrink-0 text-[var(--primary)]"
                    aria-hidden="true"
                  />
                  <span>
                    {t("director.intervention.detourTitle", {
                      defaultValue: "先做 1 跳前置热身回补",
                    })}
                  </span>
                </div>
                <p className="text-[12.5px] leading-relaxed text-[var(--foreground-secondary)]">
                  {t("director.intervention.detourDesc", {
                    target: detourKcId || detourPackId || "",
                    defaultValue:
                      "先花 3–5 分钟疏通前置节点（{{target}}），再回来解这一步会顺畅很多。",
                  })}
                </p>
              </div>

              <button
                type="button"
                data-testid="intervention-detour-btn"
                onClick={() => onChooseDetour(detourKcId, detourPackId)}
                className="inline-flex min-h-[40px] shrink-0 items-center gap-1.5 rounded-xl border border-[var(--primary)] bg-[var(--card)] px-3.5 text-[13px] font-semibold text-[var(--primary)] transition-colors hover:bg-[var(--primary)] hover:text-[var(--primary-foreground)]"
              >
                <span>
                  {t("director.intervention.openDetourBtn", {
                    defaultValue: "去前置热身",
                  })}
                </span>
                <ArrowRight size={13} aria-hidden="true" />
              </button>
            </div>
          </div>
        ) : null}
      </div>
    </Dialog>
  );
}
