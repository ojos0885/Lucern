"use client";

import { memo, useCallback, useEffect, useId, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { useTranslation } from "react-i18next";
import { useReducedMotion } from "@/components/reading/useReducedMotion";
import Tooltip from "@/shared/ui/Tooltip";
import {
  PET_GRID_H,
  PET_GRID_W,
  PET_SCALE,
  PET_WIDTH,
  buildPetFrame,
  petRatioFromRight,
  petRightBounds,
  petRightFromRatio,
  readComposerPetEnabled,
  readComposerPetPosition,
  resolvePetMood,
  subscribeComposerPet,
  writeComposerPetPosition,
  type ComposerPetActivityPhase,
} from "@/lib/composer-pet";
import styles from "./ComposerPet.module.css";

const TICK_MS = 100;
const DONE_MS = 2600;
const LOVE_MS = 1800;
const LAND_MS = 700;
const SLEEP_AFTER_MS = 60_000;
const DRAG_THRESHOLD_PX = 4;

/** Browser-local on/off switch, false during SSR so hydration never mismatches. */
export function useComposerPetEnabled(): boolean {
  return useSyncExternalStore(subscribeComposerPet, readComposerPetEnabled, () => false);
}

export interface ComposerPetProps {
  /** The model is working on a turn. */
  busy: boolean;
  /** The composer has a draft. */
  typing: boolean;
  /** Optional semantic activity from the live turn checklist. */
  activityPhase?: ComposerPetActivityPhase;
}

function isLateNightHour(date: Date = new Date()): boolean {
  const hour = date.getHours();
  return hour >= 0 && hour < 5;
}

/**
 * Pixel owl and lantern perched on the composer's top edge. Decorative
 * feedback that never takes focus from the input: click for a pat, or drag
 * it sideways along the edge to a new perch (remembered in this browser).
 */
export const ComposerPet = memo(function ComposerPet({
  busy,
  typing,
  activityPhase,
}: ComposerPetProps) {
  const { t } = useTranslation();
  const reducedMotion = useReducedMotion();
  const glowId = useId().replace(/:/g, "");
  const [tick, setTick] = useState(0);
  const tickRef = useRef(0);
  const [hovered, setHovered] = useState(false);
  const [justFinished, setJustFinished] = useState(false);
  const [petted, setPetted] = useState(false);
  const [petStart, setPetStart] = useState(0);
  const [sleepy, setSleepy] = useState(false);
  const [lateNight, setLateNight] = useState(() => isLateNightHour());
  // A drag ends with a click event on the same button; that one is not a pat.
  const suppressClickRef = useRef(false);

  useEffect(() => {
    const syncHour = () => setLateNight(isLateNightHour());
    const timer = window.setInterval(syncHour, 5 * 60 * 1000);
    return () => window.clearInterval(timer);
  }, []);

  // Frame clock. Paused while the tab is hidden and frozen for reduced motion.
  useEffect(() => {
    if (reducedMotion) return;
    let timer: ReturnType<typeof setInterval> | null = null;
    const start = () => {
      if (timer || document.hidden) return;
      timer = setInterval(() => {
        tickRef.current += 1;
        setTick(tickRef.current);
      }, TICK_MS);
    };
    const stop = () => {
      if (timer) clearInterval(timer);
      timer = null;
    };
    const onVisibility = () => (document.hidden ? stop() : start());
    start();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      stop();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [reducedMotion]);

  // A finished turn earns a short celebration (never when the turn failed or
  // was interrupted). Derived while rendering (the "previous prop" pattern) so
  // the owl flips the same frame busy drops.
  const [prevBusy, setPrevBusy] = useState(busy);
  if (prevBusy !== busy) {
    setPrevBusy(busy);
    setJustFinished(prevBusy && !busy && activityPhase !== "interrupted");
  }
  useEffect(() => {
    if (!justFinished) return;
    const timer = setTimeout(() => setJustFinished(false), DONE_MS);
    return () => clearTimeout(timer);
  }, [justFinished]);

  // Doze off after a quiet minute; any activity wakes it.
  const active = busy || typing || hovered || petted;
  const activityKey = `${busy}|${typing}|${hovered}|${petted}`;
  const [prevActivityKey, setPrevActivityKey] = useState(activityKey);
  if (prevActivityKey !== activityKey) {
    setPrevActivityKey(activityKey);
    setSleepy(false);
  }
  useEffect(() => {
    if (active) return;
    const timer = setTimeout(() => setSleepy(true), SLEEP_AFTER_MS);
    return () => clearTimeout(timer);
  }, [active, activityKey]);

  useEffect(() => {
    if (!petted) return;
    const timer = setTimeout(() => setPetted(false), LOVE_MS);
    return () => clearTimeout(timer);
  }, [petted, petStart]);

  const handlePat = useCallback(() => {
    if (suppressClickRef.current) {
      suppressClickRef.current = false;
      return;
    }
    setPetStart(tickRef.current);
    setPetted(true);
  }, []);

  // ── Drag along the composer's top edge ────────────────────────────────
  const perchRef = useRef<HTMLButtonElement | null>(null);
  const [ratio, setRatio] = useState<number | null>(() => readComposerPetPosition());
  const [hostWidth, setHostWidth] = useState(0);
  const [dragRight, setDragRight] = useState<number | null>(null);
  const [carried, setCarried] = useState(false);
  const [landing, setLanding] = useState(false);
  const [landStart, setLandStart] = useState(0);
  const dragRef = useRef<{ pointerId: number; startX: number; startRight: number; moved: boolean } | null>(null);

  useEffect(() => subscribeComposerPet(() => setRatio(readComposerPetPosition())), []);

  useEffect(() => {
    const host = perchRef.current?.parentElement?.parentElement;
    if (!host) return;
    const measure = () => setHostWidth(host.getBoundingClientRect().width);
    const raf = requestAnimationFrame(measure);
    if (typeof ResizeObserver === "undefined") return () => cancelAnimationFrame(raf);
    const observer = new ResizeObserver(measure);
    observer.observe(host);
    return () => {
      cancelAnimationFrame(raf);
      observer.disconnect();
    };
  }, []);

  useEffect(() => {
    if (!landing) return;
    const timer = setTimeout(() => setLanding(false), LAND_MS);
    return () => clearTimeout(timer);
  }, [landing, landStart]);

  const right = dragRight ?? (hostWidth ? petRightFromRatio(ratio, hostWidth) : null);

  const finishDrag = useCallback(
    (event: React.PointerEvent<HTMLButtonElement>) => {
      const drag = dragRef.current;
      if (!drag || drag.pointerId !== event.pointerId) return;
      dragRef.current = null;
      if (event.currentTarget.hasPointerCapture?.(event.pointerId)) {
        event.currentTarget.releasePointerCapture(event.pointerId);
      }
      if (!drag.moved) return;
      suppressClickRef.current = true;
      const settled = dragRight ?? drag.startRight;
      const nextRatio = petRatioFromRight(settled, hostWidth);
      setRatio(nextRatio);
      writeComposerPetPosition(nextRatio);
      setDragRight(null);
      setCarried(false);
      setLandStart(tickRef.current);
      setLanding(true);
    },
    [dragRight, hostWidth],
  );

  const handlePointerDown = useCallback(
    (event: React.PointerEvent<HTMLButtonElement>) => {
      if (event.button !== 0 || !hostWidth || right === null) return;
      suppressClickRef.current = false;
      dragRef.current = { pointerId: event.pointerId, startX: event.clientX, startRight: right, moved: false };
      event.currentTarget.setPointerCapture?.(event.pointerId);
    },
    [hostWidth, right],
  );

  const handlePointerMove = useCallback(
    (event: React.PointerEvent<HTMLButtonElement>) => {
      const drag = dragRef.current;
      if (!drag || drag.pointerId !== event.pointerId) return;
      const dx = event.clientX - drag.startX;
      if (!drag.moved && Math.abs(dx) < DRAG_THRESHOLD_PX) return;
      if (!drag.moved) {
        drag.moved = true;
        setCarried(true);
        setLanding(false);
      }
      const { min, max } = petRightBounds(hostWidth);
      setDragRight(Math.min(max, Math.max(min, drag.startRight - dx)));
    },
    [hostWidth],
  );

  // Keep the turn step bar clear of wherever the owl now sits.
  useEffect(() => {
    const perch = perchRef.current;
    const host = perch?.parentElement?.parentElement;
    const root = perch?.closest<HTMLElement>("[data-composer-pet-host]");
    const shell = perch?.closest<HTMLElement>('[data-composer-pet="on"]');
    if (!perch || !host || !root || !shell || right === null || carried) return;
    const hostRect = host.getBoundingClientRect();
    const rootRect = root.getBoundingClientRect();
    const petRightX = hostRect.right - right;
    const petLeftX = petRightX - PET_WIDTH;
    const onRightHalf = (petLeftX + petRightX) / 2 > (rootRect.left + rootRect.right) / 2;
    const gap = 12;
    shell.style.setProperty(
      "--composer-pet-reserve-right",
      onRightHalf ? `${Math.round(rootRect.right - petLeftX + gap)}px` : "24px",
    );
    shell.style.setProperty(
      "--composer-pet-reserve-left",
      onRightHalf ? "24px" : `${Math.round(petRightX - rootRect.left + gap)}px`,
    );
  }, [carried, hostWidth, right]);

  useEffect(
    () => () => {
      const shell = perchRef.current?.closest<HTMLElement>('[data-composer-pet="on"]');
      shell?.style.removeProperty("--composer-pet-reserve-right");
      shell?.style.removeProperty("--composer-pet-reserve-left");
    },
    [],
  );

  const mood = resolvePetMood({
    carried,
    landing,
    petted,
    busy,
    justFinished,
    typing,
    hovered,
    sleepy,
    activityPhase,
  });
  const moodStart = mood === "land" ? landStart : petStart;
  const frame = useMemo(
    () => buildPetFrame(mood, tick, moodStart, { lateNight }),
    [mood, tick, moodStart, lateNight],
  );

  const label = t("Pat the study owl");
  const tooltipLabel =
    mood === "reading"
      ? t("composerPet.tooltip.reading", { defaultValue: "Reading along with you · Click to pat" })
      : mood === "drawing"
        ? t("composerPet.tooltip.drawing", { defaultValue: "Sketching the visual · Click to pat" })
        : mood === "verifying"
          ? t("composerPet.tooltip.verifying", { defaultValue: "Checking formulas & pages · Click to pat" })
          : mood === "interrupted"
            ? t("composerPet.tooltip.interrupted", { defaultValue: "Lamp is still lit — retry anytime" })
            : mood === "idle" && lateNight
              ? t("composerPet.tooltip.lateNight", { defaultValue: "Late-night lantern lit · Click to pat, drag to move" })
              : t("Click to pat, drag to move");
  return (
    <Tooltip
      as="div"
      anchorTarget="child"
      className={styles.perchHost}
      label={tooltipLabel}
      side="top"
      suppressed={carried}
    >
      <button
        ref={perchRef}
        type="button"
        data-composer-pet-perch=""
        data-state={mood}
        className={styles.perch}
        style={right === null ? undefined : { right: `${right}px` }}
        onClick={handlePat}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={finishDrag}
        onPointerCancel={finishDrag}
        onPointerEnter={() => setHovered(true)}
        onPointerLeave={() => setHovered(false)}
        onMouseDown={(event) => event.preventDefault()}
        aria-label={label}
        tabIndex={-1}
      >
      <svg
        className={styles.sprite}
        width={PET_GRID_W * PET_SCALE}
        height={PET_GRID_H * PET_SCALE}
        viewBox={`0 0 ${PET_GRID_W} ${PET_GRID_H}`}
        shapeRendering="crispEdges"
        aria-hidden="true"
        focusable="false"
      >
        <defs>
          <radialGradient id={glowId}>
            <stop offset="0" stopColor="#ffd27a" stopOpacity="0.9" />
            <stop offset="1" stopColor="#ffb347" stopOpacity="0" />
          </radialGradient>
        </defs>
        {frame.glow > 0 ? (
          <circle cx="21.5" cy="18.5" r="6" fill={`url(#${glowId})`} opacity={frame.glow.toFixed(2)} />
        ) : null}
        {frame.runs.map((run, index) => (
          <rect
            // Runs are positional and rebuilt each frame; index keys are stable per frame shape.
            key={index}
            x={run.x}
            y={run.y}
            width={run.w}
            height={1}
            fill={run.fill ?? undefined}
            className={run.fill ? undefined : styles.ink}
            opacity={run.opacity < 1 ? run.opacity.toFixed(2) : undefined}
          />
        ))}
      </svg>
    </button>
    </Tooltip>
  );
});

export default ComposerPet;
