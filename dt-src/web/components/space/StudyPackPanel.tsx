"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, Check, Download, FileUp, Loader2, Package, ShieldCheck, Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";
import { PAGE_SECTION_TITLE_CLASS } from "@/components/layout/FeaturePage";
import {
  exportStudyPackBundle,
  importStudyPackBundle,
  listStudyPackBuiltins,
  type BuiltinStudyPackMeta,
} from "@/lib/practice-export-api";
import { scopedUrl } from "@/lib/workspace-scope";

/**
 * Declarative Study Packs (`tarn-study-pack/v1`) Panel mounted in `/space` (R71 Batch C · C.2).
 */
export function StudyPackPanel() {
  const { t, i18n } = useTranslation();
  const lang = (i18n.language || "zh").toLowerCase().startsWith("zh") ? "zh" : "en";
  const [builtins, setBuiltins] = useState<BuiltinStudyPackMeta[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const [lastMasteryHref, setLastMasteryHref] = useState("");
  const [applyDailyQuota, setApplyDailyQuota] = useState(false);
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    try {
      const res = await listStudyPackBuiltins(lang);
      setBuiltins(Array.isArray(res?.builtins) ? res.builtins : []);
      setLoaded(true);
    } catch {
      setLoaded(false);
    }
  }, [lang]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const handleInstallBuiltin = async (packId: string) => {
    setBusyId(packId);
    setError("");
    setNotice("");
    setLastMasteryHref("");
    try {
      const res = await importStudyPackBundle(
        applyDailyQuota ? { pack_id: packId, apply_daily_quota: true } : { pack_id: packId },
      );
      await refresh();
      setLastMasteryHref(res.mastery_href || "");
      setNotice(
        t("study_pack_installed_msg", {
          title: res.title,
          count: res.seeded_questions,
          defaultValue: `已安装「${res.title}」：已配好导师人格与知识图谱，并将 ${res.seeded_questions} 道起手题放入限流新题池。`,
        }),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyId(null);
    }
  };

  const handleExportCurrent = async () => {
    setBusyId("export");
    setError("");
    setNotice("");
    try {
      const bundle = await exportStudyPackBundle({
        title: "Lucern Workspace Study Pack",
      });
      const blob = new Blob([JSON.stringify(bundle, null, 2)], {
        type: "application/json;charset=utf-8",
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${String(bundle.pack_id || "lucern-study-pack")}.lucernpack.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      setNotice(
        t("study_pack_exported_msg", {
          defaultValue: "已导出声明式学习包（不含任何 API Key 或个人隐私记录）。",
        }),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyId(null);
    }
  };

  const handleUploadPack = async (file: File | null) => {
    if (!file) return;
    setBusyId("upload");
    setError("");
    setNotice("");
    setLastMasteryHref("");
    try {
      const raw = JSON.parse(await file.text()) as Record<string, unknown>;
      const res = await importStudyPackBundle(
        applyDailyQuota ? { pack: raw, apply_daily_quota: true } : { pack: raw },
      );
      await refresh();
      setLastMasteryHref(res.mastery_href || "");
      setNotice(
        t("study_pack_installed_msg", {
          title: res.title,
          count: res.seeded_questions,
          defaultValue: `已导入「${res.title}」：${res.seeded_questions} 道起手题已安全放入限流新题池。`,
        }),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyId(null);
    }
  };

  if (!loaded || builtins.length === 0) return null;

  return (
    <section className="mt-9" data-testid="study-pack-panel">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className={`flex items-center gap-1.5 ${PAGE_SECTION_TITLE_CLASS}`}>
            <Package size={15} className="text-[var(--primary)]" aria-hidden="true" />
            <span>{t("study_pack_section_title", { defaultValue: "便携学习包" })}</span>
          </h2>
          <p className="mt-0.5 flex items-center gap-1 text-[11.5px] text-[var(--muted-foreground)]">
            <ShieldCheck size={12.5} className="shrink-0 text-[var(--primary)]" aria-hidden="true" />
            <span>
              {t("study_pack_section_desc", {
                defaultValue:
                  "一键复用导师人格 + 知识大纲 + 起手题与冲刺节奏，支持安全分享导出（严格剔除 API Key 与个人记忆）。",
              })}
            </span>
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            data-testid="study-pack-export-btn"
            disabled={busyId !== null}
            onClick={() => void handleExportCurrent()}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--muted)] disabled:opacity-50"
          >
            {busyId === "export" ? (
              <Loader2 size={13} className="animate-spin" />
            ) : (
              <Download size={13} className="text-[var(--primary)]" aria-hidden="true" />
            )}
            <span>{t("study_pack_export_btn", { defaultValue: "导出当前学习包" })}</span>
          </button>
          <label className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--muted)]">
            <FileUp size={13} className="text-[var(--primary)]" aria-hidden="true" />
            <span>{t("study_pack_import_json_btn", { defaultValue: "导入 .tarnpack.json" })}</span>
            <input
              data-testid="study-pack-upload-input"
              type="file"
              accept=".json"
              className="hidden"
              onChange={(e) => {
                void handleUploadPack(e.target.files?.[0] ?? null);
                e.target.value = "";
              }}
            />
          </label>
        </div>
      </div>

      <label className="mb-3 inline-flex cursor-pointer items-center gap-2 text-xs text-[var(--muted-foreground)]">
        <input
          type="checkbox"
          data-testid="study-pack-apply-quota-checkbox"
          checked={applyDailyQuota}
          onChange={(e) => setApplyDailyQuota(e.target.checked)}
          className="h-3.5 w-3.5 rounded border-[var(--border)] accent-[var(--primary)]"
        />
        <span>
          {t("study_pack_apply_quota_label", {
            defaultValue: "同时应用学习包推荐每日新卡配额（不勾选则保留当前每日复习配额）",
          })}
        </span>
      </label>

      {notice && (
        <div
          role="status"
          data-testid="study-pack-notice"
          className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[color-mix(in_srgb,var(--primary)_30%,var(--border))] bg-[color-mix(in_srgb,var(--primary)_6%,var(--card))] px-3.5 py-2 text-xs font-medium text-[var(--foreground)]"
        >
          <span className="inline-flex items-center gap-1.5">
            <Check size={14} className="text-[var(--primary)]" aria-hidden="true" />
            <span>{notice}</span>
          </span>
          {lastMasteryHref && (
            <Link
              href={scopedUrl(lastMasteryHref)}
              data-testid="study-pack-mastery-link"
              className="inline-flex items-center gap-1 rounded-lg bg-[var(--primary)] px-2.5 py-1 text-[11.5px] font-semibold text-[var(--primary-foreground)] transition hover:opacity-90"
            >
              <span>{t("study_pack_open_mastery", { defaultValue: "打开知识图谱" })}</span>
              <ArrowRight size={12} aria-hidden="true" />
            </Link>
          )}
        </div>
      )}
      {error && (
        <p role="alert" className="mb-3 rounded-xl border border-[var(--destructive)] bg-[color-mix(in_srgb,var(--destructive)_8%,transparent)] px-3.5 py-2 text-xs text-[var(--destructive)]">
          {error}
        </p>
      )}

      <div className="grid gap-3 md:grid-cols-3">
        {builtins.map((pack) => (
          <div
            key={pack.pack_id}
            data-testid={`study-pack-card-${pack.pack_id}`}
            className="flex flex-col justify-between rounded-xl border border-[var(--border)] bg-[var(--card)] p-4"
          >
            <div>
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1 rounded-full bg-[color-mix(in_srgb,var(--primary)_10%,transparent)] px-2 py-0.5 text-[10.5px] font-semibold text-[var(--primary)]">
                  <Sparkles size={11} aria-hidden="true" />
                  <span>{pack.domain}</span>
                </span>
                {pack.installed && (
                  <span className="rounded-full bg-emerald-500/12 px-2 py-0.5 text-[10.5px] font-medium text-emerald-700 dark:text-emerald-300">
                    {t("study_pack_installed_tag", { defaultValue: "已安装" })}
                  </span>
                )}
              </div>
              <h3 className="mt-2 text-[13.5px] font-semibold text-[var(--foreground)]">
                {pack.title}
              </h3>
              <p className="mt-1 text-[11.5px] leading-relaxed text-[var(--muted-foreground)]">
                {pack.description}
              </p>
              <p className="mt-2 text-[11px] text-[var(--muted-foreground)]">
                {t("study_pack_stats", {
                  kcs: pack.kc_count,
                  questions: pack.question_count,
                  defaultValue: `${pack.kc_count} 个知识节点 · ${pack.question_count} 道限流起手题`,
                })}
              </p>
            </div>
            <button
              type="button"
              data-testid={`study-pack-install-${pack.pack_id}`}
              disabled={busyId !== null}
              onClick={() => void handleInstallBuiltin(pack.pack_id)}
              className="mt-3 inline-flex h-8 w-full items-center justify-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 text-xs font-semibold text-[var(--primary-foreground)] transition hover:opacity-90 disabled:opacity-50"
            >
              {busyId === pack.pack_id ? (
                <Loader2 size={13} className="animate-spin" />
              ) : (
                <Package size={13} aria-hidden="true" />
              )}
              <span>
                {pack.installed
                  ? t("study_pack_reinstall_btn", { defaultValue: "重新同步起手题" })
                  : t("study_pack_install_btn", { defaultValue: "一键安装开箱包" })}
              </span>
            </button>
          </div>
        ))}
      </div>
    </section>
  );
}
