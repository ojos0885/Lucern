"use client";

import { classicSlots } from "./classic";
import type { SidebarShellProps, UiLayoutSlots } from "./types";

function useSlots(): UiLayoutSlots {
  return classicSlots;
}

// Shared code renders these and never the variants' components directly.

export function LayoutSidebarShell(props: SidebarShellProps) {
  const { SidebarShell } = useSlots();
  return <SidebarShell {...props} />;
}

export function LayoutPageBar() {
  const { PageBar } = useSlots();
  return PageBar ? <PageBar /> : null;
}

export function LayoutLearningHome() {
  const { LearningHome } = useSlots();
  return <LearningHome />;
}
