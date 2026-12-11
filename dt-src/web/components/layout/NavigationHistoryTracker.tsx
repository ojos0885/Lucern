"use client";

import { Suspense, useEffect, useRef } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  goBackInApp,
  goForwardInApp,
  markNextNavigationReplace,
  markPopstateEvent,
  recordNavigation,
} from "@/lib/navigation-history";
import {
  matchesShortcut,
  navBackShortcut,
  navForwardShortcut,
} from "@/lib/shortcuts";

function isModalOpen(): boolean {
  return Boolean(
    document.querySelector(
      '[role="dialog"][aria-modal="true"], [role="alertdialog"][aria-modal="true"]',
    ),
  );
}

function NavigationHistoryObserver() {
  const pathname = usePathname() ?? "";
  const searchParams = useSearchParams();
  const router = useRouter();
  const searchString = searchParams?.toString() ?? "";
  const lastMouseNavRef = useRef<{ button: number; ts: number }>({
    button: -1,
    ts: 0,
  });

  useEffect(() => {
    recordNavigation(pathname, searchString);
  }, [pathname, searchString]);

  useEffect(() => {
    const prevReplaceState = window.history.replaceState;
    window.history.replaceState = function (data, unused, url) {
      if (url != null && url !== "") {
        try {
          const nextUrl = new URL(String(url), window.location.href);
          if (nextUrl.pathname !== window.location.pathname) {
            markNextNavigationReplace(nextUrl.pathname);
          }
        } catch {
          /* Ignore malformed URLs passed to history.replaceState. */
        }
      }
      return prevReplaceState.call(this, data, unused, url);
    };
    return () => {
      window.history.replaceState = prevReplaceState;
    };
  }, []);

  useEffect(() => {
    const onPopState = (event: PopStateEvent) => {
      const state = event.state as { __dtNavId?: unknown } | null;
      markPopstateEvent(
        typeof state?.__dtNavId === "string" ? state.__dtNavId : undefined,
      );
    };

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.isComposing || event.keyCode === 229) {
        return;
      }
      if (
        event.target instanceof Element &&
        event.target.closest(
          'input, textarea, select, [contenteditable="true"], [contenteditable=""], [contenteditable="plaintext-only"], math-field, .cm-editor, .bn-editor',
        )
      ) {
        return;
      }
      if (isModalOpen()) return;
      if (matchesShortcut(event, navBackShortcut())) {
        event.preventDefault();
        goBackInApp(router.push, { pathname: window.location.pathname });
        return;
      }
      if (matchesShortcut(event, navForwardShortcut())) {
        event.preventDefault();
        goForwardInApp(router.push);
      }
    };

    const handleHardwareMouseNav = (event: MouseEvent) => {
      if (event.button !== 3 && event.button !== 4) return;
      // Prevent Electron/Chromium native WebContents history from backing into splash.html.
      event.preventDefault();
      if (isModalOpen()) return;
      const now = Date.now();
      if (
        lastMouseNavRef.current.button === event.button &&
        now - lastMouseNavRef.current.ts < 80
      ) {
        return;
      }
      lastMouseNavRef.current = { button: event.button, ts: now };
      if (event.button === 3) {
        goBackInApp(router.push, { pathname: window.location.pathname });
      } else {
        goForwardInApp(router.push);
      }
    };

    const desktop = (
      window as Window & {
        deeptutorDesktop?: {
          onNavigateHistory?: (cb: (direction: "back" | "forward") => void) => () => void;
        };
      }
    ).deeptutorDesktop;
    const offDesktopNav = desktop?.onNavigateHistory?.((direction) => {
      if (isModalOpen()) return;
      if (direction === "back") {
        goBackInApp(router.push, { pathname: window.location.pathname });
      } else if (direction === "forward") {
        goForwardInApp(router.push);
      }
    });

    window.addEventListener("popstate", onPopState);
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("mouseup", handleHardwareMouseNav);
    window.addEventListener("auxclick", handleHardwareMouseNav);
    return () => {
      offDesktopNav?.();
      window.removeEventListener("popstate", onPopState);
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("mouseup", handleHardwareMouseNav);
      window.removeEventListener("auxclick", handleHardwareMouseNav);
    };
  }, [router]);

  return null;
}

export default function NavigationHistoryTracker() {
  return (
    <Suspense fallback={null}>
      <NavigationHistoryObserver />
    </Suspense>
  );
}
