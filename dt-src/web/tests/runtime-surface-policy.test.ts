import assert from "node:assert/strict";
import test from "node:test";
import {
  devExtensionsEnabled,
  isDesktopRuntime,
  isDesktopSingleUserMode,
  shouldShowAdminEntry,
  shouldShowExternalImChannels,
  shouldShowGeekExtensions,
} from "../lib/runtime-surface-policy";
import { visibleStudioDomains } from "../lib/studio-domains";
import { isHiddenInPrimaryNav } from "../features/pedagogy/model/surface-visibility";

function withMockWindow(
  props: {
    deeptutorDesktop?: unknown;
    desktop?: unknown;
    devExtensions?: string | null;
  },
  fn: () => void,
) {
  const prevWindow = (globalThis as Record<string, unknown>).window;
  const storage = new Map<string, string>();
  if (props.devExtensions != null) {
    storage.set("deeptutor.devExtensions", props.devExtensions);
  }
  (globalThis as Record<string, unknown>).window = {
    deeptutorDesktop: props.deeptutorDesktop,
    desktop: props.desktop,
    localStorage: {
      getItem: (key: string) => storage.get(key) ?? null,
    },
  };
  try {
    fn();
  } finally {
    if (prevWindow === undefined) {
      delete (globalThis as Record<string, unknown>).window;
    } else {
      (globalThis as Record<string, unknown>).window = prevWindow;
    }
  }
}

test("web runtime preserves admin, IM channels, and labs geek extensions", () => {
  withMockWindow({}, () => {
    assert.equal(isDesktopRuntime(), false);
    assert.equal(isDesktopSingleUserMode(false), false);
    assert.equal(shouldShowAdminEntry(true, true), true);
    assert.equal(shouldShowAdminEntry(false, true), false);
    assert.equal(shouldShowExternalImChannels(false), true);
    assert.equal(shouldShowGeekExtensions(false, true), true);
  });
});

test("desktop single-user mode hides admin, IM channels, and geek extensions", () => {
  withMockWindow({ deeptutorDesktop: { platform: "win32" } }, () => {
    assert.equal(isDesktopRuntime(), true);
    assert.equal(devExtensionsEnabled(), false);
    assert.equal(isDesktopSingleUserMode(false), true);
    assert.equal(shouldShowAdminEntry(false, true), false);
    assert.equal(shouldShowExternalImChannels(false), false);
    assert.equal(shouldShowGeekExtensions(false, true), false);

    // Studio domains filter out /agents and /space when hideGeekExtensions is set.
    const visible = visibleStudioDomains({
      allowedSurfaces: null,
      labsExtensions: true,
      hideGeekExtensions: true,
    });
    const hrefs = visible.flatMap((d) => d.visibleEntries.map((e) => e.href));
    assert.ok(!hrefs.includes("/agents"));
    assert.ok(!hrefs.includes("/space"));
    assert.ok(hrefs.includes("/chat"));
    assert.ok(hrefs.includes("/notebooks"));
  });
});

test("desktop multi-user auth mode restores enterprise surfaces", () => {
  withMockWindow({ desktop: { openPath: () => {} } }, () => {
    assert.equal(isDesktopRuntime(), true);
    assert.equal(isDesktopSingleUserMode(true), false);
    assert.equal(shouldShowAdminEntry(true, true), true);
    assert.equal(shouldShowExternalImChannels(true), true);
    assert.equal(shouldShowGeekExtensions(true, true), true);
  });
});

test("deeptutor.devExtensions opt-in restores geek extensions and channels on desktop", () => {
  withMockWindow(
    { deeptutorDesktop: {}, devExtensions: "1" },
    () => {
      assert.equal(devExtensionsEnabled(), true);
      assert.equal(isDesktopSingleUserMode(false), false);
      assert.equal(shouldShowExternalImChannels(false), true);
      assert.equal(shouldShowGeekExtensions(false, false), true);
    },
  );
});

test("retired primary nav routes stay marked hiddenInPrimaryNav while core 5 routes stay visible", () => {
  for (const retired of [
    "/learning/lab",
    "/co-writer",
    "/learning/outcomes",
    "/space",
    "/space/skills",
    "/memory",
    "/personalization",
  ]) {
    assert.equal(isHiddenInPrimaryNav(retired), true, `${retired} should be hidden from primary nav`);
  }
  for (const primary of [
    "/chat",
    "/learning/mastery",
    "/learning/practice",
    "/learning/reading/materials",
    "/notebooks",
  ]) {
    assert.equal(isHiddenInPrimaryNav(primary), false, `${primary} should stay visible in primary nav`);
  }
});
