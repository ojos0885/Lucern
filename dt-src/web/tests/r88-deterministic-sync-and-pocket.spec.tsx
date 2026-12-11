import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import {
  detectSafariWebKit,
  inspectStorageDurability,
} from "@/lib/deterministic-sync";

const mockListPocketCaptures = vi.fn();
const mockCreatePocketCapture = vi.fn();
const mockDeletePocketCapture = vi.fn();
const mockRunUnifiedDeltaSync = vi.fn();
const mockConvertAnnotationToCard = vi.fn();

vi.mock("@/lib/deterministic-sync", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/deterministic-sync")>();
  return {
    ...actual,
    listPocketCaptures: (...args: unknown[]) => mockListPocketCaptures(...args),
    createPocketCapture: (...args: unknown[]) => mockCreatePocketCapture(...args),
    deletePocketCapture: (...args: unknown[]) => mockDeletePocketCapture(...args),
    runUnifiedDeltaSync: (...args: unknown[]) => mockRunUnifiedDeltaSync(...args),
  };
});

vi.mock("@/lib/closed-loop-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/closed-loop-api")>();
  return {
    ...actual,
    convertAnnotationToCard: (...args: unknown[]) => mockConvertAnnotationToCard(...args),
  };
});

describe("R88 Safari ITP 7-Day & HTTPS A2HS Storage Durability Guard", () => {
  it("distinguishes Safari WebKit from Chromium/Firefox user agents", () => {
    expect(
      detectSafariWebKit(
        "Mozilla/5.0 (iPad; CPU OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1",
      ),
    ).toBe(true);
    expect(
      detectSafariWebKit(
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0.0.0 Safari/537.36",
      ),
    ).toBe(false);
  });

  it("flags non-secure HTTP LAN origins explicitly so OPFS/SW failure is surfaced cleanly", async () => {
    const origSecure = window.isSecureContext;
    Object.defineProperty(window, "isSecureContext", {
      value: false,
      configurable: true,
    });
    try {
      const report = await inspectStorageDurability(false);
      expect(report.status).toBe("non_secure_lan");
      expect(report.opfsAvailable).toBe(false);
    } finally {
      Object.defineProperty(window, "isSecureContext", {
        value: origSecure,
        configurable: true,
      });
    }
  });
});
