"use client";

import type { OrbState } from "@/components/activity";

import type { StreamingMode } from "./model";

/**
 * Which orb animation stands in for each phase of a chat turn.
 */
const MODE_TO_ORB: Record<StreamingMode, OrbState> = {
  reasoning: "working",
  planning: "shaping",
  exploring: "working",
  responding: "solving",
  tool_using: "searching",
  reflecting: "weaving",
  quizzing: "solving",
  responded: "breathing",
  failed: "breathing",
  cancelled: "breathing",
};

const MODE_SPEED: Partial<Record<StreamingMode, number>> = {
  responded: 0.5,
  failed: 0.5,
  cancelled: 0.5,
};

export { MODE_TO_ORB, MODE_SPEED };
