"use client";

import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowLeftRight,
  CheckCircle2,
  FolderSync,
  Loader2,
  ShieldCheck,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { Dialog } from "@/shared/ui/Dialog";
import type {
  WikiObsidianStatusResponse,
  WikiObsidianSyncResponse,
} from "../model/types";
import {
  fetchObsidianMirrorStatus,
  syncObsidianMirror,
} from "../transport/wiki-client";

export interface WikiObsidianSyncPanelProps {
  open: boolean;
  onClose: () => void;
  onSynced?: () => void;
}

export function WikiObsidianSyncPanel({
  open,
  onClose,
  onSynced,
}: WikiObsidianSyncPanelProps) {
  const { t } = useTranslation();
  const [loading, setLoading] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<WikiObsidianStatusResponse | null>(null);
  const [vaultPath, setVaultPath] = useState("");
  const [direction, setDirection] = useState<
    "bidirectional" | "push" | "pull"
  >("bidirectional");
  const [dryRun, setDryRun] = useState(false);
  const [lastResult, setLastResult] = useState<WikiObsidianSyncResponse | null>(
    null,
  );

  const loadStatus = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchObsidianMirrorStatus();
      setStatus(data);
      setVaultPath(
        (prev) =>
          prev ||
          data.selected_vault_path ||
          data.vaults[0]?.vault_path ||
          "",
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!open) return;
    void loadStatus();
  }, [open, loadStatus]);

  const handleSync = async () => {
    const cleanVault = vaultPath.trim();
    if (!cleanVault || syncing) return;
    setSyncing(true);
    setError(null);
    try {
      const result = await syncObsidianMirror({
        vault_path: cleanVault,
        direction,
        dry_run: dryRun,
      });
      setLastResult(result);
      await loadStatus();
      if (!dryRun) {
        onSynced?.();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSyncing(false);
    }
  };

  return (
    <Dialog
      open={open}
      onClose={onClose}
      size="lg"
      closeLabel={t("Close", { defaultValue: "Close" })}
      title={t("v1_1_wiki.obsidian.title", {
        defaultValue: "Obsidian Mirror Sync",
      })}
      description={t("v1_1_wiki.obsidian.subtitle", {
        defaultValue:
          "3-way safe mirror under <vault>/Lucern/Wiki/ with read-only mastery firewall.",
      })}
    >
      <div data-testid="wiki-obsidian-sync-panel" className="space-y-4">
        <div className="flex items-start gap-2.5 rounded-xl border border-[var(--border)] bg-[var(--info-surface)] px-3.5 py-2.5 text-[12.5px] text-[var(--info-foreground)]">
          <ShieldCheck size={16} className="mt-0.5 shrink-0" aria-hidden="true" />
          <div className="space-y-0.5">
            <div className="font-medium">
              {t("v1_1_wiki.obsidian.firewallTitle", {
                defaultValue: "Zero-trust frontmatter firewall active",
              })}
            </div>
            <p className="leading-relaxed">
              {t("v1_1_wiki.obsidian.firewallDesc", {
                defaultValue:
                  "Only personal notes in the user fence merge back. Mastery and spaced-review fields from Obsidian are ignored and restored from your verified record.",
              })}
            </p>
          </div>
        </div>

        {loading ? (
          <div className="flex items-center gap-2 py-6 text-[13px] text-[var(--muted-foreground)]">
            <Loader2 size={15} className="animate-spin" aria-hidden="true" />
            <span>{t("Loading…", { defaultValue: "Loading…" })}</span>
          </div>
        ) : null}

        {error ? (
          <div
            role="alert"
            className="rounded-xl border border-[var(--destructive)] bg-[var(--background)] px-3.5 py-2.5 text-[13px] text-[var(--destructive)]"
          >
            {error}
          </div>
        ) : null}

        <div className="space-y-3 rounded-xl border border-[var(--border)] bg-[var(--background)] p-4">
          <label className="flex flex-col gap-1.5">
            <span className="text-[12.5px] font-medium text-[var(--foreground-secondary)]">
              {t("v1_1_wiki.obsidian.vaultLabel", {
                defaultValue: "Obsidian Vault Path",
              })}
            </span>
            {status && status.vaults.length > 0 ? (
              <select
                data-testid="wiki-obsidian-vault-select"
                value={vaultPath}
                onChange={(event) => setVaultPath(event.target.value)}
                className="min-h-[44px] rounded-lg border border-[var(--input)] bg-[var(--card)] px-3 text-[13px] text-[var(--foreground)]"
              >
                {status.vaults.map((v) => (
                  <option key={v.vault_path} value={v.vault_path}>
                    {v.name} ({v.vault_path})
                  </option>
                ))}
              </select>
            ) : (
              <input
                type="text"
                data-testid="wiki-obsidian-vault-input"
                value={vaultPath}
                onChange={(event) => setVaultPath(event.target.value)}
                placeholder={t("v1_1_wiki.obsidian.vaultPlaceholder", {
                  defaultValue: "Select or enter configured host vault path",
                })}
                className="min-h-[44px] rounded-lg border border-[var(--input)] bg-[var(--card)] px-3 text-[13px] text-[var(--foreground)]"
              />
            )}
          </label>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label className="flex flex-col gap-1.5">
              <span className="text-[12.5px] font-medium text-[var(--foreground-secondary)]">
                {t("v1_1_wiki.obsidian.directionLabel", {
                  defaultValue: "Sync Direction",
                })}
              </span>
              <select
                data-testid="wiki-obsidian-direction-select"
                value={direction}
                onChange={(event) =>
                  setDirection(
                    event.target.value as "bidirectional" | "push" | "pull",
                  )
                }
                className="min-h-[44px] rounded-lg border border-[var(--input)] bg-[var(--card)] px-3 text-[13px] text-[var(--foreground)]"
              >
                <option value="bidirectional">
                  {t("v1_1_wiki.obsidian.dirBidirectional", {
                    defaultValue: "Bidirectional (3-Way Safe Merge)",
                  })}
                </option>
                <option value="push">
                  {t("v1_1_wiki.obsidian.dirPush", {
                    defaultValue: "Push Lucern -> Obsidian",
                  })}
                </option>
                <option value="pull">
                  {t("v1_1_wiki.obsidian.dirPull", {
                    defaultValue: "Pull Obsidian User Notes -> Lucern",
                  })}
                </option>
              </select>
            </label>

            <label className="flex min-h-[44px] cursor-pointer items-center gap-2.5 self-end rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 text-[13px] text-[var(--foreground)]">
              <input
                type="checkbox"
                checked={dryRun}
                onChange={(event) => setDryRun(event.target.checked)}
                className="h-4 w-4 accent-[var(--primary)]"
              />
              <span>
                {t("v1_1_wiki.obsidian.dryRunLabel", {
                  defaultValue: "Dry run preview only",
                })}
              </span>
            </label>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <div className="text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
              {status
                ? t("v1_1_wiki.obsidian.statusLine", {
                    count: status.synced_pages,
                    subdir: status.mirror_subdir || "Lucern/Wiki",
                    defaultValue: "{{count}} pages tracked in {{subdir}}",
                  })
                : null}
            </div>
            <button
              type="button"
              data-testid="wiki-obsidian-sync-btn"
              disabled={syncing || !vaultPath.trim()}
              onClick={() => void handleSync()}
              className="inline-flex min-h-[44px] items-center gap-2 rounded-xl bg-[var(--primary)] px-4 text-[13px] font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-50"
            >
              {syncing ? (
                <Loader2 size={14} className="animate-spin" aria-hidden="true" />
              ) : (
                <ArrowLeftRight size={14} aria-hidden="true" />
              )}
              <span>
                {dryRun
                  ? t("v1_1_wiki.obsidian.previewBtn", {
                      defaultValue: "Preview Sync",
                    })
                  : t("v1_1_wiki.obsidian.syncNowBtn", {
                      defaultValue: "Sync Now",
                    })}
              </span>
            </button>
          </div>
        </div>

        {status && status.pending_conflicts.length > 0 ? (
          <div
            data-testid="wiki-obsidian-conflicts"
            className="space-y-2 rounded-xl border border-[var(--warning)] bg-[var(--warning-surface)] p-3.5 text-[12.5px] text-[var(--warning-foreground)]"
          >
            <div className="flex items-center gap-1.5 font-semibold">
              <AlertTriangle size={14} aria-hidden="true" />
              <span>
                {t("v1_1_wiki.obsidian.conflictHeader", {
                  count: status.pending_conflicts.length,
                  defaultValue:
                    "{{count}} dual-edit conflicts saved to .conflict-*.md",
                })}
              </span>
            </div>
            <ul className="space-y-1">
              {status.pending_conflicts.map((item) => (
                <li key={item.page_key} className="font-mono">
                  {item.page_key} → {item.conflict_file_rel}
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        {lastResult ? (
          <div
            data-testid="wiki-obsidian-result"
            className="space-y-2 rounded-xl border border-[var(--border)] bg-[var(--card)] p-3.5 text-[12.5px]"
          >
            <div className="flex items-center gap-1.5 font-semibold text-[var(--foreground)]">
              <CheckCircle2
                size={14}
                className="text-[var(--success)]"
                aria-hidden="true"
              />
              <span>
                {lastResult.dry_run
                  ? t("v1_1_wiki.obsidian.dryRunDone", {
                      defaultValue: "Dry-run sync summary",
                    })
                  : t("v1_1_wiki.obsidian.syncDone", {
                      defaultValue: "Sync completed",
                    })}
              </span>
            </div>
            <div className="grid grid-cols-3 gap-2 tabular-nums text-[var(--foreground-secondary)]">
              <div className="rounded-lg bg-[var(--background)] px-2.5 py-2">
                <FolderSync size={12} className="mb-0.5" aria-hidden="true" />
                {t("v1_1_wiki.obsidian.pushedCount", {
                  count: lastResult.pushed_files.length,
                  defaultValue: "Pushed: {{count}}",
                })}
              </div>
              <div className="rounded-lg bg-[var(--background)] px-2.5 py-2">
                {t("v1_1_wiki.obsidian.pulledCount", {
                  count: lastResult.pulled_user_edits.length,
                  defaultValue: "Pulled edits: {{count}}",
                })}
              </div>
              <div className="rounded-lg bg-[var(--background)] px-2.5 py-2">
                {t("v1_1_wiki.obsidian.reviewCount", {
                  count: lastResult.pending_reviews.length,
                  defaultValue: "Proposals: {{count}}",
                })}
              </div>
            </div>
            {lastResult.ignored_frontmatter_keys.length > 0 ? (
              <p className="rounded-lg bg-[var(--warning-surface)] px-2.5 py-1.5 text-[var(--warning-foreground)]">
                {t("v1_1_wiki.obsidian.ignoredFrontmatter", {
                  keys: lastResult.ignored_frontmatter_keys.join(", "),
                  defaultValue:
                    "Ignored protected frontmatter keys: {{keys}}",
                })}
              </p>
            ) : null}
          </div>
        ) : null}
      </div>
    </Dialog>
  );
}
