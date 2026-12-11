import dynamic from "next/dynamic";
import { createElement } from "react";
import type { UiLayoutSlots } from "../types";
import { ClassicSidebarShell } from "./ClassicSidebarShell";

/**
 * Studio v2.1 unified shell slots.
 */
export const classicSlots: UiLayoutSlots = {
  SidebarShell: ClassicSidebarShell,
  PageBar: dynamic(
    () =>
      import("@/components/layout/StudioWorkspaceHeader").then(
        (module) => module.StudioWorkspaceHeader,
      ),
    {
      ssr: false,
      loading: () => {
        if (
          typeof window !== "undefined" &&
          /^(\/learning\/reading\/(?!folders\/|materials$)[^/]+|\/learning\/watching\/|\/learning\/video-browser(\/|$))/.test(
            window.location.pathname,
          )
        ) {
          return null;
        }
        return createElement("div", {
          "aria-hidden": true,
          className:
            "hidden h-11 shrink-0 border-b border-border/70 md:block",
        });
      },
    },
  ),
  LearningHome: dynamic(() =>
    import("./ClassicLearningDashboard").then((module) => module.ClassicLearningDashboard),
  ),
};
