"use client";

import Link from "next/link";
import { m, type MotionStyle } from "framer-motion";
import { createElement, useId, useState, type ReactNode } from "react";
import { ArrowUpRight, Shapes, SlidersHorizontal, Wand2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Tooltip } from "@/shared/ui/Tooltip";
import type { ComposerResourceCatalog } from "@/hooks/useComposerResources";
import type { ResourceSelection } from "@/features/chat/ChatStateAdapter";
import type { WorkspaceResourceOption } from "@/lib/workspaces-api";
import type { CapabilityDef } from "@/features/capabilities/presentation";
import { useCapabilityLabel } from "@/features/ui-layout/tokens";
import {
  TrayFoot,
  TrayList,
  TrayMenu,
  TrayOption,
  TrayReuse,
  TraySearch,
  type TrayPlacement,
} from "./ComposerTrayMenu";
import AnswerModeMenu, { type AnswerModeProps } from "./AnswerModeMenu";
import { SkillDeckIcon, modeIcon } from "./ComposerIcons";
import type { ComposerControls } from "@/lib/page-customization";
import { useTrayFold } from "./ComposerTrayFold";
import { CREATE_KINDS, CREATION_KIND_ORDER, creationKindDef, type CreationKind } from "@/lib/creations";

/** Long lists get a search box; short ones are faster to scan. */
const SEARCH_FROM = 7;

export interface TrayResources {
  catalog: ComposerResourceCatalog;
  selection: ResourceSelection;
  onChange: (selection: ResourceSelection) => void;
}

/** The turn's mode; `""` is a plain conversation, which is no mode at all. */
export interface TrayMode {
  capabilities: CapabilityDef[];
  value: string;
  onChange: (value: string) => void;
}

/** Create mode: which artifact kind this conversation is authoring, if any. */
export interface TrayCreate {
  value: string | null;
  onChange: (value: CreationKind | null) => void;
}

/**
 * The layer under the composer: how Dito works this turn, what it can reach
 * in this conversation, and who answers.
 *
 * A mode comes first. Picking none is plain conversation, so the control
 * names itself until one is chosen and then folds to two marks — its own and
 * the mode's — while the mode also opens the message. Skills and connectors
 * rest as marks from the start; each unfolds while pointed at.
 *
 * Skills and connectors are both narrowing, never granting: the first row of
 * each list is "everything this workspace allows", and picking some limits
 * the conversation to those. What is picked shows at the start of the
 * message itself, so the tray only has to say how many. The far side is
 * about people, not tools: who DeepTutor works with (partners) and who
 * answers at all.
 *
 * A grip at the middle of its lower edge folds it up behind the box, by a
 * drag or a click, until only that edge shows.
 */
export function ComposerTray({
  controls,
  placement,
  mode,
  resources,
  create,
  answer,
  end,
}: {
  /** Lists open toward the page's free space: below on the home screen, above in a conversation. */
  placement: TrayPlacement;
  controls?: ComposerControls;
  mode?: TrayMode;
  resources?: TrayResources;
  create?: TrayCreate;
  answer?: AnswerModeProps;
  /** A surface's own control for the far end, where who answers sits. */
  end?: ReactNode;
}) {
  const { t } = useTranslation();
  const rowId = useId();
  const fold = useTrayFold(Boolean(answer?.open));
  const gripLabel = fold.away ? t("Expand") : t("Collapse");
  const showMode = Boolean(mode);
  const showTools = Boolean(
    (resources && controls?.skills !== false) ||
      (create && controls?.create !== false),
  );
  const showAnswer = Boolean(answer && controls?.preferences !== false);
  const showEnd = Boolean(end);
  if (!showMode && !showTools && !showAnswer && !showEnd) {
    return null;
  }
  return (
    <m.div
      className="dt-composer-tray"
      data-placement={placement}
      data-folded={fold.away || undefined}
      data-dragging={fold.dragging || undefined}
      style={{ "--dt-tray-reveal": fold.reveal } as MotionStyle}
      {...fold.sheet}
    >
      <Tooltip
        label={gripLabel}
        side={placement === "up" ? "top" : "bottom"}
        suppressed={fold.dragging}
        className="dt-tray-grip-anchor"
      >
        <button
          type="button"
          className="dt-tray-grip"
          aria-label={gripLabel}
          aria-expanded={!fold.away}
          aria-controls={rowId}
          onKeyDown={fold.onGripKeyDown}
        />
      </Tooltip>
      <div id={rowId} className="dt-tray-bar" inert={fold.away}>
        {showMode && mode && <ModeMenu {...mode} placement={placement} />}
        {showTools && (
          <AdvancedToolsMenu
            resources={controls?.skills !== false ? resources : undefined}
            create={controls?.create !== false ? create : undefined}
            placement={placement}
          />
        )}
        {showAnswer && answer && (
          <AnswerModeMenu
            {...answer}
            placement={placement}
          />
        )}
        {end}
      </div>
    </m.div>
  );
}

function ModeMenu({ capabilities, value, onChange, placement }: TrayMode & { placement: TrayPlacement }) {
  const { t } = useTranslation();
  const capabilityLabel = useCapabilityLabel();
  const modes = capabilities.filter((cap) => cap.value !== "" && !cap.legacy);
  const chosen = modes.find((cap) => cap.value === value);
  const ChosenIcon = chosen && modeIcon(chosen);
  const row = (cap: CapabilityDef, close: () => void) => {
    const selected = cap.value === chosen?.value;
    const Icon = modeIcon(cap);
    return (
      <TrayOption
        key={cap.value}
        selected={selected}
        // The chosen mode again is the way back to plain conversation.
        onSelect={() => {
          onChange(selected ? "" : cap.value);
          close();
        }}
        leading={<Icon size={22} strokeWidth={1.5} />}
        title={capabilityLabel(cap)}
        meta={t(cap.description)}
      />
    );
  };
  return (
    <TrayMenu
      icon={<Shapes size={14} strokeWidth={1.7} className="shrink-0" />}
      label={t("Mode")}
      value={chosen ? capabilityLabel(chosen) : undefined}
      valueIcon={ChosenIcon && createElement(ChosenIcon, { size: 15, strokeWidth: 1.7, className: "shrink-0" })}
      active={Boolean(chosen)}
      fold={Boolean(chosen)}
      placement={placement}
    >
      {(close) => (
        <TrayList label={t("Mode")} bare>{modes.map((cap) => row(cap, close))}</TrayList>
      )}
    </TrayMenu>
  );
}

/**
 * Learning skills selector under a quiet "Advanced tools" trigger.
 * External developer MCP connectors live on `side/dev-cli-agents-and-mcp`.
 */
function AdvancedToolsMenu({
  resources,
  create,
  placement,
}: { resources?: TrayResources; create?: TrayCreate; placement: TrayPlacement }) {
  const { t } = useTranslation();
  const totalSelected = resources?.selection.skills.length ?? 0;
  const selectedCreation = creationKindDef(create?.value);
  const creationLabel = selectedCreation && t(selectedCreation.labelKey);
  return (
    <TrayMenu
      icon={<SlidersHorizontal size={14} strokeWidth={1.7} className="shrink-0" />}
      label={t("Advanced tools")}
      value={creationLabel ?? (totalSelected ? t("composer.tray.referenced", { count: totalSelected }) : undefined)}
      active={Boolean(creationLabel) || totalSelected > 0}
      fold
      placement={placement}
    >
      {(close) => (
        <>
          {create && <CreateOptions {...create} onClose={close} />}
          {resources && (
            <SkillList
              options={resources.catalog.skills}
              selected={resources.selection.skills}
              onChange={(skills) => resources.onChange({ ...resources.selection, skills })}
              onNavigate={close}
            />
          )}
        </>
      )}
    </TrayMenu>
  );
}

function SkillList({
  options,
  selected,
  onChange,
  onNavigate,
}: {
  options: WorkspaceResourceOption[];
  selected: string[];
  onChange: (skills: string[]) => void;
  onNavigate: () => void;
}) {
  const { t } = useTranslation();
  const [query, setQuery] = useState("");
  const needle = query.trim().toLocaleLowerCase();
  const rows = options.filter((option) =>
    `${option.name} ${option.description ?? ""}`.toLocaleLowerCase().includes(needle),
  );
  return (
    <>
      {options.length >= SEARCH_FROM && (
        <TraySearch value={query} onChange={setQuery} placeholder={t("composer.tray.searchSkills")} />
      )}
      <TrayList label={t("Skills")} multi>
        {!needle && (
          <TrayOption
            selected={!selected.length}
            onSelect={() => onChange([])}
            leading={<SkillDeckIcon size={16} strokeWidth={1.6} />}
            title={t("composer.tray.allSkills")}
            meta={t("composer.tray.allSkillsHint")}
          />
        )}
        {rows.map((option) => {
          const checked = selected.includes(option.id);
          return (
            <TrayOption
              key={option.id}
              selected={checked}
              onSelect={() =>
                onChange(checked ? selected.filter((id) => id !== option.id) : [...selected, option.id])
              }
              leading={<Wand2 size={14} strokeWidth={1.7} />}
              title={option.name}
              meta={option.description}
            />
          );
        })}
        {!rows.length && (
          <p className="dt-tray-empty">{t(options.length ? "navigation.noResults" : "composer.tray.noSkills")}</p>
        )}
      </TrayList>
      <TrayFoot>
        <TrayReuse kinds={["skills"]} />
        <Link href="/space/skills" prefetch={false} onClick={onNavigate}>
          {t("composer.tray.manageSkills")}
          <ArrowUpRight size={13} strokeWidth={1.9} />
        </Link>
      </TrayFoot>
    </>
  );
}

/**
 * Create mode: picking Skill or Persona drops a lead chip ("create skill" /
 * "create persona") that turns every following turn into authoring that
 * artifact — see `ComposerLead` and `ChatComposer`'s `createToken`. Picking
 * the kind already chosen clears it, the same toggle `ModeMenu` uses.
 */
function CreateOptions({ value, onChange, onClose }: TrayCreate & { onClose: () => void }) {
  const { t } = useTranslation();
  return (
        <TrayList label={t("Create")} bare>
          {CREATION_KIND_ORDER.map((kind) => {
            const def = CREATE_KINDS[kind];
            const Icon = def.icon;
            const selected = kind === value;
            return (
              <TrayOption
                key={kind}
                selected={selected}
                onSelect={() => {
                  onChange(selected ? null : kind);
                  onClose();
                }}
                leading={<Icon size={22} strokeWidth={1.5} />}
                title={t(def.labelKey)}
                meta={t(def.hintKey)}
              />
            );
          })}
        </TrayList>
  );
}
