"use client";

import { useState, type FormEvent } from "react";
import { AlertTriangle, GitBranchPlus, Loader2, RefreshCw } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Dialog } from "@/shared/ui/Dialog";
import type {
  ExpandBranchRequest,
  KnowledgeSheetDeck,
  SheetBudgetWarning,
  SheetNode,
} from "./types";

export interface BranchExpandPopoverProps {
  open: boolean;
  deck: KnowledgeSheetDeck;
  pageId: string;
  node: SheetNode | null;
  clientAiRev: number;
  conflictRev?: number | null;
  budgetWarning?: SheetBudgetWarning | null;
  busy?: boolean;
  onExpand: (req: ExpandBranchRequest) => Promise<void> | void;
  onReloadLatest: () => Promise<void> | void;
  onClose: () => void;
}

export function BranchExpandPopover({
  open,
  deck,
  pageId,
  node,
  clientAiRev,
  conflictRev,
  budgetWarning,
  busy = false,
  onExpand,
  onReloadLatest,
  onClose,
}: BranchExpandPopoverProps) {
  const { t } = useTranslation();
  const [instruction, setInstruction] = useState("");
  const [depthDelta, setDepthDelta] = useState<1 | 2>(1);
  const [includeExamples, setIncludeExamples] = useState(true);
  const [includeFigures, setIncludeFigures] = useState(true);
  const [useTemplate, setUseTemplate] = useState(false);
  const [prevNodeId, setPrevNodeId] = useState<string | null>(node?.id ?? null);
  const [prevOpen, setPrevOpen] = useState(open);

  if (open !== prevOpen || (node?.id ?? null) !== prevNodeId) {
    setPrevOpen(open);
    setPrevNodeId(node?.id ?? null);
    if (open) {
      setInstruction("");
      setDepthDelta(1);
      setIncludeExamples(true);
      setIncludeFigures(true);
    }
  }

  const page = deck.pages.find((p) => p.pageId === pageId);
  const archetype = page?.primaryArchetype ?? "brace_taxonomy";

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!node || !instruction.trim() || busy) return;
    void onExpand({
      mode: useTemplate ? "template" : "model",
      page_id: pageId,
      target_node_id: node.id,
      instruction: instruction.trim(),
      depth_delta: depthDelta,
      include_examples: includeExamples,
      include_figures: includeFigures,
      client_ai_rev: clientAiRev,
    });
  };

  return (
    <Dialog
      open={open && Boolean(node)}
      onClose={onClose}
      busy={busy}
      size="md"
      title={t("knowledgeSheet.expandBranchTitle", {
        title: node?.title ?? "",
        defaultValue: `局部扩写分支：${node?.title ?? ""}`,
      })}
      description={
        archetype === "contrast_matrix"
          ? t("knowledgeSheet.expandBranchDescMatrix", {
              defaultValue: "仅针对当前对照条目补充判据、公式与对照单元格，绝不改动其他分支。",
            })
          : t("knowledgeSheet.expandBranchDesc", {
              defaultValue: "仅针对当前子树增量补充推论、前提红线或微例题，保留所有用户编辑。",
            })
      }
      closeLabel={t("knowledgeSheet.closeLabel", { defaultValue: "关闭" })}
    >
      <form
        className="ks-expand-form"
        data-testid="ks-branch-expand-form"
        onSubmit={handleSubmit}
      >
        {typeof conflictRev === "number" && conflictRev > 0 ? (
          <div
            className="ks-occ-banner"
            role="alert"
            data-testid="ks-occ-conflict-banner"
          >
            <div className="ks-occ-banner-text">
              <AlertTriangle size={14} aria-hidden="true" />
              <span>
                {t("knowledgeSheet.occConflictMessage", {
                  rev: conflictRev,
                  defaultValue: `AI 底座已更新至版本 v${conflictRev}，请刷新后再继续扩写。`,
                })}
              </span>
            </div>
            <button
              type="button"
              className="ks-mini-action"
              data-testid="ks-occ-reload-btn"
              onClick={() => void onReloadLatest()}
            >
              <RefreshCw size={11} aria-hidden="true" />
              <span>
                {t("knowledgeSheet.occReloadBtn", { defaultValue: "一键刷新" })}
              </span>
            </button>
          </div>
        ) : null}

        {budgetWarning?.suggestion === "split_subpage" ? (
          <div
            className="ks-budget-advisory"
            role="status"
            data-testid="ks-budget-split-advisory"
          >
            <AlertTriangle size={14} aria-hidden="true" />
            <span>
              {t("knowledgeSheet.budgetSplitAdvisory", {
                ratio: Math.round((budgetWarning.overflow_ratio || 1) * 100),
                defaultValue: `当前页面密度已达 ${Math.round((budgetWarning.overflow_ratio || 1) * 100)}%，建议将该分支拆分为独立专题子页以保证 A4 排版清晰。`,
              })}
            </span>
          </div>
        ) : null}

        <label className="ks-expand-label">
          <span>
            {t("knowledgeSheet.expandInstructionLabel", {
              defaultValue: "扩写指令",
            })}
          </span>
          <textarea
            className="ks-expand-textarea"
            data-testid="ks-expand-instruction-input"
            data-autofocus="true"
            rows={3}
            maxLength={1000}
            value={instruction}
            onChange={(e) => setInstruction(e.target.value)}
            placeholder={t("knowledgeSheet.expandInstructionPlaceholder", {
              defaultValue: "例如：补充临界条件对比、易错前提与 1 道典型微例题",
            })}
          />
        </label>

        <div className="ks-expand-options">
          <label className="ks-expand-check">
            <input
              type="checkbox"
              data-testid="ks-expand-template"
              checked={useTemplate}
              onChange={(e) => setUseTemplate(e.target.checked)}
            />
            <span>{t("knowledgeSheet.offlineTemplate", { defaultValue: "使用离线模板" })}</span>
          </label>
          <label className="ks-expand-depth">
            <span>
              {t("knowledgeSheet.expandDepthLabel", { defaultValue: "展开深度" })}
            </span>
            <select
              className="ks-select"
              data-testid="ks-expand-depth-select"
              value={depthDelta}
              onChange={(e) => setDepthDelta(Number(e.target.value) === 2 ? 2 : 1)}
            >
              <option value={1}>
                {t("knowledgeSheet.expandDepth1", { defaultValue: "+1 层子推论" })}
              </option>
              <option value={2}>
                {t("knowledgeSheet.expandDepth2", { defaultValue: "+2 层细化推导" })}
              </option>
            </select>
          </label>

          <label className="ks-expand-check">
            <input
              type="checkbox"
              data-testid="ks-expand-include-examples"
              checked={includeExamples}
              onChange={(e) => setIncludeExamples(e.target.checked)}
            />
            <span>
              {t("knowledgeSheet.expandIncludeExamples", {
                defaultValue: "补充微例题",
              })}
            </span>
          </label>

          <label className="ks-expand-check">
            <input
              type="checkbox"
              data-testid="ks-expand-include-figures"
              checked={includeFigures}
              onChange={(e) => setIncludeFigures(e.target.checked)}
            />
            <span>
              {t("knowledgeSheet.expandIncludeFigures", {
                defaultValue: "匹配原书插图",
              })}
            </span>
          </label>
        </div>

        <div className="ks-expand-footer">
          <button
            type="button"
            className="ks-pill-btn"
            disabled={busy}
            onClick={onClose}
          >
            {t("knowledgeSheet.cancel", { defaultValue: "取消" })}
          </button>
          <button
            type="submit"
            className="ks-pill-btn is-print"
            data-testid="ks-expand-submit-btn"
            disabled={busy || !instruction.trim() || Boolean(conflictRev)}
          >
            {busy ? (
              <Loader2
                size={13}
                className="animate-spin motion-reduce:animate-none"
                aria-hidden="true"
              />
            ) : (
              <GitBranchPlus size={13} aria-hidden="true" />
            )}
            <span>
              {busy
                ? t("knowledgeSheet.expandingBranch", { defaultValue: "正在局部扩写…" })
                : t("knowledgeSheet.expandSubmitBtn", { defaultValue: "仅扩写此分支" })}
            </span>
          </button>
        </div>
      </form>
    </Dialog>
  );
}
