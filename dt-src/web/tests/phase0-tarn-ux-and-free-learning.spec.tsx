import fs from "node:fs";
import path from "node:path";
import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { CockpitClosedLoopBar } from "@/components/learning/CockpitClosedLoopBar";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) => {
      if (!opts) return key;
      return Object.entries(opts).reduce(
        (acc, [k, v]) => acc.replaceAll(`{{${k}}}`, String(v)),
        key,
      );
    },
    i18n: { language: "en" },
  }),
}));

describe("Scholarly growth surfaces", () => {
  it("confirms GrowthToastHost was stripped and keeps scholarly surface tokens", () => {
    expect(
      fs.existsSync(path.resolve(__dirname, "../components/layout/GrowthToastHost.tsx")),
    ).toBe(false);
    const cssSrc = fs.readFileSync(
      path.resolve(__dirname, "../app/growth-surfaces.css"),
      "utf8",
    );
    expect(cssSrc).toContain(".dt-scholar-toast-secret");
    expect(cssSrc).toContain(".dt-scholar-toast-mythic");
  });

  it("renders CockpitClosedLoopBar as a compact summary with progressive-disclosure diagnostics drawer", () => {
    const openBootstrap = vi.fn();
    const openCheatsheet = vi.fn();
    render(
      <CockpitClosedLoopBar
        loopStats={{
          pedagogy_mode: "coach",
          due_mistakes_count: 4,
          transfer_verified_count: 7,
          captured_micro_checks: 3,
          illusions_caught_count: 1,
          cascaded_saved_count: 2,
          recommended_minutes: 15,
          recommended_href: "/learning/practice?autostart=daily",
          active_blindspot_tags: ["integration-by-parts"],
          top_roi_weaknesses: [
            {
              kc_id: "calc.ibp",
              kc_label: "Integration by parts",
              mastery_pct: 42,
              retrievability_pct: 61,
              roi_score: 0.88,
              due_cards: 2,
              lapses: 1,
              status: "weak",
              action_href: "/learning/practice?autostart=daily",
            },
          ],
        }}
        ledger={null}
        onOpenBootstrap={openBootstrap}
        onOpenCheatsheet={openCheatsheet}
      />,
    );

    expect(screen.getByTestId("cockpit-closed-loop-strip")).toBeVisible();
    expect(screen.getByTestId("cockpit-start-daily-loop")).toHaveAttribute(
      "href",
      expect.stringContaining("/learning/practice?autostart=daily"),
    );
    const drawer = screen.getByTestId("cockpit-diagnostics-drawer") as HTMLDetailsElement;
    expect(drawer.open).toBe(false);
    expect(screen.getByText("closedLoop.cockpitDiagnosticsRoiBadge")).toBeVisible();
  });
});
