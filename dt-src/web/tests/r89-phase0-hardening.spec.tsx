import fs from "node:fs";
import path from "node:path";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import {
  readPrincipalLocal,
  writePrincipalLocal,
} from "@/lib/principal-storage";
import {
  readCaptureCursor,
  readPocketOutbox,
  writeCaptureCursor,
  writePocketOutbox,
} from "@/lib/deterministic-sync";
import { updateRecoveryPrincipal } from "@/lib/recovery-principal";

describe("Phase 0 Hardening Regressions (RT-10, RT-25, RT-28b, RT-29)", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    cleanup();
    updateRecoveryPrincipal({ enabled: false, authenticated: false });
  });

  it("RT-10 & RT-28b: isolates localStorage keys by principal and blocks signed-out access", () => {
    // Legacy unscoped value exists before multi-user login.
    window.localStorage.setItem("dt.examTriage.prefs", JSON.stringify({ examDate: "2026-06-01" }));

    // Multi-user Alice must NOT see legacy unscoped value and writes only under ::user:alice.
    updateRecoveryPrincipal({ enabled: true, authenticated: true, user_id: "alice" });
    expect(readPrincipalLocal("dt.examTriage.prefs")).toBeNull();
    writePrincipalLocal("dt.examTriage.prefs", JSON.stringify({ examDate: "2026-12-01" }));
    writePocketOutbox([{ id: "cap-alice", title: "Alice photo" }]);
    writeCaptureCursor(42);

    // Multi-user Bob must NOT see Alice's preferences, outbox, or sync cursor.
    updateRecoveryPrincipal({ enabled: true, authenticated: true, user_id: "bob" });
    expect(readPrincipalLocal("dt.examTriage.prefs")).toBeNull();
    expect(readPocketOutbox()).toEqual([]);
    expect(readCaptureCursor()).toBe(0);

    // Signed-out multi-user session must neither read nor write.
    updateRecoveryPrincipal({ enabled: true, authenticated: false });
    expect(readPrincipalLocal("dt.examTriage.prefs")).toBeNull();
    writeCaptureCursor(999);
    expect(readCaptureCursor()).toBe(0);

    // Single-user local mode migrates seamlessly from legacy unscoped key.
    updateRecoveryPrincipal({ enabled: false, authenticated: false });
    expect(readPrincipalLocal("dt.examTriage.prefs")).toContain("2026-06-01");
  });

  it("RT-25: manifest.webmanifest icons resolve to real files on disk", () => {
    const publicDir = path.resolve(process.cwd(), "public");
    const manifestPath = path.join(publicDir, "manifest.webmanifest");
    const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf8")) as {
      icons: Array<{ src: string }>;
    };
    expect(manifest.icons.length).toBeGreaterThanOrEqual(2);
    for (const icon of manifest.icons) {
      const diskPath = path.join(publicDir, icon.src.replace(/^\/+/, ""));
      expect(fs.existsSync(diskPath), `Missing manifest icon on disk: ${icon.src}`).toBe(true);
    }
  });

  it("RT-29: iPad shell, spatial mindmap, and vector ink were cleanly stripped to side branches", () => {
    const repoRoot = path.resolve(process.cwd(), "..", "..");
    expect(fs.existsSync(path.join(repoRoot, "apps/ipad-shell"))).toBe(false);
    expect(fs.existsSync(path.resolve(process.cwd(), "components/reading/mindmap"))).toBe(false);
    expect(fs.existsSync(path.resolve(process.cwd(), "components/reading/ink"))).toBe(false);
  });
});
