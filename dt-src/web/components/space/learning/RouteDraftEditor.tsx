"use client";

import { useState } from "react";
import { ArrowDown, ArrowUp, Pencil, Plus, Trash2, X } from "lucide-react";

import type { ModuleInit, TopicDraft } from "@/lib/learning-api";
import { randomUuid } from "@/lib/random-uuid";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { useTranslation } from "react-i18next";

import type { Translate } from "./format";
import {
  moveRouteModule,
  moveRouteWaypoint,
  normalizeRouteModules,
  routeDraftIssues,
} from "./route-draft";

function draftId(kind: "region" | "waypoint"): string {
  return `draft_${kind}_${randomUuid()}`;
}

function MathEditableField({
  value,
  ariaLabel,
  invalid,
  maxLength = 200,
  editing,
  variant,
  onStartEdit,
  onEndEdit,
  onChange,
}: {
  value: string;
  ariaLabel: string;
  invalid?: boolean;
  maxLength?: number;
  editing: boolean;
  variant: "module" | "waypoint";
  onStartEdit: () => void;
  onEndEdit: () => void;
  onChange: (next: string) => void;
}) {
  const showInput = editing || !value.trim();
  const hasMathMarkup = /[$\\]/.test(value);

  if (showInput) {
    return (
      <div className={variant === "module" ? "min-w-0 flex-1" : "min-w-[12rem] flex-1"}>
        <input
          autoFocus={editing}
          aria-label={ariaLabel}
          aria-invalid={invalid}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          onBlur={onEndEdit}
          onKeyDown={(event) => {
            if (event.key === "Enter" || event.key === "Escape") {
              event.preventDefault();
              onEndEdit();
            }
          }}
          maxLength={maxLength}
          className={
            variant === "module"
              ? "h-9 w-full rounded-lg border border-[var(--ring)] bg-[var(--card)] px-2 text-sm font-semibold outline-none aria-[invalid=true]:border-red-500/50"
              : "h-8 w-full rounded-lg border border-[var(--ring)] bg-[var(--card)] px-2 text-xs outline-none aria-[invalid=true]:border-red-500/50"
          }
        />
        {editing && hasMathMarkup && value.trim() ? (
          <div
            data-testid="route-draft-math-preview"
            className="mt-1 rounded-md border border-[var(--border)] bg-[var(--card)] px-2 py-1 text-xs leading-5 text-[var(--foreground-secondary)]"
          >
            <InlineMathText text={value} inlineDisplayMath />
          </div>
        ) : null}
      </div>
    );
  }

  return (
    <button
      type="button"
      aria-label={ariaLabel}
      aria-invalid={invalid}
      onClick={onStartEdit}
      className={
        variant === "module"
          ? "group/field flex min-h-[36px] min-w-0 flex-1 cursor-text items-center justify-between gap-2 rounded-lg border border-transparent bg-transparent px-2 py-1 text-left text-sm font-semibold text-[var(--foreground)] transition-colors hover:border-[var(--border)] hover:bg-[var(--card)] focus-visible:border-[var(--ring)] focus-visible:outline-none aria-[invalid=true]:border-red-500/50"
          : "group/field flex min-h-[32px] min-w-[12rem] flex-1 cursor-text items-center justify-between gap-2 rounded-lg border border-transparent bg-transparent px-2 py-1 text-left text-xs leading-5 text-[var(--foreground)] transition-colors hover:border-[var(--border)] hover:bg-[var(--card)] focus-visible:border-[var(--ring)] focus-visible:outline-none aria-[invalid=true]:border-red-500/50"
      }
    >
      <span className="min-w-0 flex-1 break-words">
        <InlineMathText text={value} inlineDisplayMath />
      </span>
      <Pencil
        className="h-3 w-3 shrink-0 text-[var(--muted-foreground)] opacity-0 transition-opacity group-hover/field:opacity-70 group-focus-visible/field:opacity-70"
        aria-hidden="true"
      />
    </button>
  );
}

/**
 * Regions an outline may hold when the server has not said otherwise.
 *
 * The server scales its own limit with the material selected (a fourteen-
 * document library earns fourteen regions), and this editor must not be the
 * thing that refuses to add the fourteenth.
 */
const DEFAULT_MODULE_LIMIT = 8;
const MAX_MODULE_LIMIT = 20;

export function RouteDraftEditor({
  draft,
  onChange,
  compact = false,
  showDescription = true,
  moduleLimit,
}: {
  draft: TopicDraft;
  onChange: (draft: TopicDraft) => void;
  compact?: boolean;
  showDescription?: boolean;
  /** From the draft the server generated; falls back to the classic cap. */
  moduleLimit?: number;
}) {
  const { t } = useTranslation();
  const [editingKey, setEditingKey] = useState<string | null>(null);
  const issues = routeDraftIssues(draft);
  const cap = Math.min(
    MAX_MODULE_LIMIT,
    Math.max(DEFAULT_MODULE_LIMIT, moduleLimit || DEFAULT_MODULE_LIMIT),
  );
  const updateModule = (index: number, module: ModuleInit) => {
    const modules = [...draft.modules];
    modules[index] = module;
    onChange({ ...draft, modules: normalizeRouteModules(modules) });
  };
  const removeModule = (index: number) =>
    onChange({
      ...draft,
      modules: normalizeRouteModules(
        draft.modules.filter((_, moduleIndex) => moduleIndex !== index),
      ),
    });
  const addModule = () => {
    const index = draft.modules.length;
    const moduleId = draftId("region");
    onChange({
      ...draft,
      modules: normalizeRouteModules([
        ...draft.modules,
        {
          id: moduleId,
          name: t("New module {{n}}", { n: index + 1 }),
          order: index,
          knowledge_points: [
            {
              id: draftId("waypoint"),
              name: t("New knowledge point"),
              type: "concept",
              module_id: moduleId,
            },
          ],
        },
      ]),
    });
    setEditingKey(`mod:${moduleId}`);
  };
  const moduleHasIssue = (moduleIndex: number, code: string) =>
    issues.some(
      (issue) =>
        "moduleIndex" in issue &&
        issue.moduleIndex === moduleIndex &&
        issue.code === code,
    );
  const waypointHasIssue = (moduleIndex: number, waypointIndex: number) =>
    issues.some(
      (issue) =>
        issue.code === "blank_waypoint" &&
        issue.moduleIndex === moduleIndex &&
        issue.waypointIndex === waypointIndex,
    );

  return (
    <div>
      {!compact && (
        <>
          <h3 className="text-lg font-semibold text-[var(--foreground)]">
            {t("Review and adjust the modules")}
          </h3>
          <p className="mt-1 text-sm leading-6 text-[var(--muted-foreground)]">
            {t(
              "Modules define learning phases and knowledge points define the abilities to master. Up/down controls make the order editable by keyboard as well as pointer.",
            )}
          </p>
        </>
      )}
      {showDescription && (
        <label
          className={`${compact ? "" : "mt-5"} block text-xs font-medium text-[var(--foreground)]`}
        >
          {t("Map description")}
          <textarea
            value={draft.description}
            onChange={(event) =>
              onChange({ ...draft, description: event.target.value })
            }
            maxLength={500}
            rows={compact ? 2 : 3}
            className="mt-2 w-full resize-none rounded-lg border border-[var(--input)] bg-[var(--background)] px-3 py-2.5 text-sm leading-5 outline-none focus:border-[var(--ring)] focus:ring-2 focus:ring-ring/15"
          />
        </label>
      )}
      {issues.some((issue) => issue.code === "no_regions") && (
        <p role="alert" className="mt-4 text-xs font-medium text-red-600">
          {t("Keep at least one module.")}
        </p>
      )}
      <div className="mt-5 space-y-3">
        {draft.modules.map((module, moduleIndex) => {
          const blankRegion = moduleHasIssue(moduleIndex, "blank_region");
          const emptyRegion = moduleHasIssue(moduleIndex, "no_waypoints");
          return (
            <div
              key={module.id}
              className={`rounded-lg border bg-[var(--background)] p-3.5 ${
                blankRegion || emptyRegion
                  ? "border-red-500/45"
                  : "border-[var(--border)]"
              }`}
            >
              <div className="flex items-center gap-2">
                <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-[11px] font-semibold text-[var(--primary)]">
                  {moduleIndex + 1}
                </span>
                <MathEditableField
                  value={module.name}
                  ariaLabel={t("Module {{n}} name", { n: moduleIndex + 1 })}
                  invalid={blankRegion}
                  editing={editingKey === `mod:${module.id}`}
                  variant="module"
                  onStartEdit={() => setEditingKey(`mod:${module.id}`)}
                  onEndEdit={() =>
                    setEditingKey((current) =>
                      current === `mod:${module.id}` ? null : current,
                    )
                  }
                  onChange={(nextName) =>
                    updateModule(moduleIndex, {
                      ...module,
                      name: nextName,
                    })
                  }
                />
                <OrderButtons
                  index={moduleIndex}
                  count={draft.modules.length}
                  upLabel={t("Move module “{{name}}” up", {
                    name: module.name || moduleIndex + 1,
                  })}
                  downLabel={t("Move module “{{name}}” down", {
                    name: module.name || moduleIndex + 1,
                  })}
                  onMove={(to) =>
                    onChange(moveRouteModule(draft, moduleIndex, to))
                  }
                />
                <button
                  type="button"
                  onClick={() => removeModule(moduleIndex)}
                  disabled={draft.modules.length === 1}
                  aria-label={t("Remove module “{{name}}”", {
                    name: module.name || moduleIndex + 1,
                  })}
                  className="rounded-lg p-2 text-[var(--muted-foreground)] hover:bg-red-500/10 hover:text-red-600 disabled:opacity-30"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
              {blankRegion && (
                <p className="ml-8 mt-1 text-[11px] text-red-600">
                  {t("Module name cannot be blank.")}
                </p>
              )}
              <div className="mt-2 space-y-1.5 sm:pl-8">
                {module.knowledge_points.map((point, pointIndex) => {
                  const blankWaypoint = waypointHasIssue(
                    moduleIndex,
                    pointIndex,
                  );
                  return (
                    <div
                      key={point.id}
                      className="flex flex-wrap items-center gap-1.5 sm:flex-nowrap sm:gap-2"
                    >
                      <span className="h-2 w-2 shrink-0 rounded-full border-2 border-primary/60" />
                      <MathEditableField
                        value={point.name}
                        ariaLabel={t(
                          "Knowledge point {{point}} name in module {{region}}",
                          {
                            point: pointIndex + 1,
                            region: moduleIndex + 1,
                          },
                        )}
                        invalid={blankWaypoint}
                        editing={editingKey === `kp:${point.id}`}
                        variant="waypoint"
                        onStartEdit={() => setEditingKey(`kp:${point.id}`)}
                        onEndEdit={() =>
                          setEditingKey((current) =>
                            current === `kp:${point.id}` ? null : current,
                          )
                        }
                        onChange={(nextName) => {
                          const knowledgePoints = [...module.knowledge_points];
                          knowledgePoints[pointIndex] = {
                            ...point,
                            name: nextName,
                          };
                          updateModule(moduleIndex, {
                            ...module,
                            knowledge_points: knowledgePoints,
                          });
                        }}
                      />
                      <select
                        aria-label={t("Type for “{{name}}”", {
                          name: point.name || pointIndex + 1,
                        })}
                        value={point.type}
                        onChange={(event) => {
                          const knowledgePoints = [...module.knowledge_points];
                          knowledgePoints[pointIndex] = {
                            ...point,
                            type: event.target.value,
                          };
                          updateModule(moduleIndex, {
                            ...module,
                            knowledge_points: knowledgePoints,
                          });
                        }}
                        className="h-8 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2 text-[11px] text-[var(--muted-foreground)] outline-none"
                      >
                        <option value="concept">{t("Concept")}</option>
                        <option value="memory">{t("Memory")}</option>
                        <option value="procedure">{t("Procedure")}</option>
                        <option value="design">{t("Design")}</option>
                      </select>
                      <OrderButtons
                        index={pointIndex}
                        count={module.knowledge_points.length}
                        upLabel={t("Move “{{name}}” up", {
                          name: point.name || pointIndex + 1,
                        })}
                        downLabel={t("Move “{{name}}” down", {
                          name: point.name || pointIndex + 1,
                        })}
                        onMove={(to) =>
                          onChange(
                            moveRouteWaypoint(
                              draft,
                              moduleIndex,
                              pointIndex,
                              to,
                            ),
                          )
                        }
                      />
                      <button
                        type="button"
                        onClick={() =>
                          updateModule(moduleIndex, {
                            ...module,
                            knowledge_points: module.knowledge_points.filter(
                              (_, index) => index !== pointIndex,
                            ),
                          })
                        }
                        disabled={module.knowledge_points.length === 1}
                        aria-label={t("Remove “{{name}}”", {
                          name: point.name || pointIndex + 1,
                        })}
                        className="rounded-md p-1.5 text-[var(--muted-foreground)] hover:text-red-600 disabled:opacity-25"
                      >
                        <X className="h-3 w-3" />
                      </button>
                      {blankWaypoint && (
                        <p className="w-full pl-4 text-[11px] text-red-600">
                          {t("Knowledge point name cannot be blank.")}
                        </p>
                      )}
                    </div>
                  );
                })}
                {emptyRegion && (
                  <p role="alert" className="text-[11px] text-red-600">
                    {t("Every module needs at least one knowledge point.")}
                  </p>
                )}
                <button
                  type="button"
                  onClick={() => {
                    const waypointId = draftId("waypoint");
                    updateModule(moduleIndex, {
                      ...module,
                      knowledge_points: [
                        ...module.knowledge_points,
                        {
                          id: waypointId,
                          name: t("New knowledge point"),
                          type: "concept",
                          module_id: module.id,
                        },
                      ],
                    });
                    setEditingKey(`kp:${waypointId}`);
                  }}
                  className="mt-1 inline-flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-xs text-[var(--primary)] hover:bg-primary/[0.06]"
                >
                  <Plus className="h-3 w-3" />
                  {t("Add knowledge point")}
                </button>
              </div>
            </div>
          );
        })}
      </div>
      {draft.modules.length < cap && (
        <button
          type="button"
          onClick={addModule}
          className="mt-3 inline-flex h-9 items-center gap-2 rounded-xl border border-dashed border-[var(--border)] px-3 text-xs text-[var(--muted-foreground)] hover:border-primary/50 hover:text-[var(--foreground)]"
        >
          <Plus className="h-3.5 w-3.5" />
          {t("Add module")}
        </button>
      )}
    </div>
  );
}

function OrderButtons({
  index,
  count,
  upLabel,
  downLabel,
  onMove,
}: {
  index: number;
  count: number;
  upLabel: string;
  downLabel: string;
  onMove: (index: number) => void;
}) {
  return (
    <span className="inline-flex shrink-0 rounded-lg border border-[var(--border)] bg-[var(--card)]">
      <button
        type="button"
        onClick={() => onMove(index - 1)}
        disabled={index === 0}
        aria-label={upLabel}
        className="p-1.5 text-[var(--muted-foreground)] hover:text-[var(--foreground)] disabled:opacity-25"
      >
        <ArrowUp className="h-3 w-3" />
      </button>
      <button
        type="button"
        onClick={() => onMove(index + 1)}
        disabled={index === count - 1}
        aria-label={downLabel}
        className="border-l border-[var(--border)] p-1.5 text-[var(--muted-foreground)] hover:text-[var(--foreground)] disabled:opacity-25"
      >
        <ArrowDown className="h-3 w-3" />
      </button>
    </span>
  );
}
