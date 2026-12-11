"use client";

import { Suspense, useEffect } from "react";
import { browserStorage } from "@/shared/storage";
import { usePathname, useSearchParams } from "next/navigation";

export const SETTINGS_RETURN_KEY = "deeptutor:settings-return";

function SettingsReturnObserver() {
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const searchString = searchParams?.toString() ?? "";

  useEffect(() => {
    if (
      !pathname ||
      pathname === "/" ||
      pathname === "/settings" ||
      pathname.startsWith("/settings/")
    ) {
      return;
    }
    if (
      pathname.startsWith("/login") ||
      pathname.startsWith("/register") ||
      pathname.startsWith("/handoff") ||
      /^\/learning\/watching\/[^/]+/.test(pathname)
    ) {
      return;
    }
    // Without the workspace: returning from Settings stays in whichever
    // workspace the tab is in by then, instead of switching back.
    const query = new URLSearchParams(
      searchString || (typeof window !== "undefined" ? window.location.search : ""),
    );
    query.delete("dt_workspace");
    query.delete("workspace");
    try {
      browserStorage.writeRaw(
        "session",
        SETTINGS_RETURN_KEY,
        pathname + (query.size ? `?${query}` : "") + (typeof window !== "undefined" ? window.location.hash : ""),
      );
    } catch {
      /* Storage can be disabled. Returning home remains available. */
    }
  }, [pathname, searchString]);

  return null;
}

/** Session-only navigation state; never touches a user's configuration. */
export default function SettingsReturnTracker() {
  return (
    <Suspense fallback={null}>
      <SettingsReturnObserver />
    </Suspense>
  );
}
