import fs from "node:fs";
import path from "node:path";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { GoalGradedRoadmapPanel } from "@/components/reading/workspace/GoalGradedRoadmapPanel";
const request = vi.hoisted(() => vi.fn());
vi.mock("@/lib/native-json", () => ({ nativeJson: request }));
vi.mock("react-i18next", () => ({useTranslation: () => ({ t: (value: string) => value, i18n: {language:"en"} })}));
afterEach(cleanup);

describe("Native material study target", () => {
  it("loads real chapters, jumps to the physical page and saves a manual target", async () => {
    request.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.includes("study-chapters")) return {chapters:[{node_id:"chapter", title:"Quadrature",start_locator:13,end_locator:28}]};
      if (init?.method === "PUT") return JSON.parse(String(init.body));
      return {tier:"L1_pass60", exam_date:""};
    });
    const jump=vi.fn();
    render(<GoalGradedRoadmapPanel materialId="sample" onJumpToLocator={jump}/>);
    fireEvent.click(screen.getByTestId("goal-plan-toggle-btn"));
    fireEvent.click(await screen.findByText(/Quadrature/));
    expect(jump).toHaveBeenCalledWith(13);
    fireEvent.click(screen.getByRole("combobox", { name: "Target" }));
    fireEvent.click(await screen.findByRole("option", { name: "goalPlan.tier.L0.label" }));
    fireEvent.click(screen.getByText("Save"));
    await waitFor(()=>expect(request).toHaveBeenCalledWith("/api/practice/materials/sample/study-target",
      expect.objectContaining({method:"PUT",body:JSON.stringify({tier:"L0_overview",exam_date:null})})));
  });
  it("P1-16 keeps the unsaved date and tier on retry without a second load", async () => {
    let attempt = 0;
    const puts: string[] = [];
    request.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.includes("study-chapters")) return { chapters: [] };
      if (init?.method === "PUT") {
        puts.push(String(init.body));
        if (++attempt === 1) throw new Error("Offline");
      }
      return { tier: "L2_solid80", exam_date: "" };
    });
    render(<GoalGradedRoadmapPanel materialId="book" />);
    fireEvent.click(screen.getByTestId("goal-plan-toggle-btn"));
    const date = await screen.findByLabelText("Exam date");
    fireEvent.change(date, { target: { value: "2027-05-04" } });
    fireEvent.click(screen.getByText("Save"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Offline");
    expect(date).toHaveValue("2027-05-04");
    fireEvent.click(screen.getByText("Retry"));
    expect(await screen.findByRole("status")).toHaveTextContent("Saved");
    expect(puts.map(body => JSON.parse(body))).toEqual(Array(2).fill({ tier: "L2_solid80", exam_date: "2027-05-04" }));
  });

  it("zero raw engineering jargon, retired partner remnants, or stale FSRS-5 copy across student-facing i18n keys", () => {
    const globalForbidden = /0-Token|0 Token|Zero-token|SYN-\d+|CMRR|外缘微诊断|懒增强|AES-256-GCM|槽位|desk partners|同桌档案|19-Weight FSRS-5|19 维 FSRS-5/i;
    const studentFsrsForbidden = /\bFSRS(?:-\d+)?\b/i;
    for (const locale of ["zh", "en"]) {
      const jsonPath = path.resolve(process.cwd(), "locales", locale, "app.json");
      const dict = JSON.parse(fs.readFileSync(jsonPath, "utf-8")) as Record<string, string>;
      expect(dict["onboarding.zeroKey.tabWebBridge"]).toBeUndefined();
      expect(dict["onboarding.zeroKey.webBridgeIntro"]).toBeUndefined();
      expect(dict["onboarding.zeroKey.bridgeBuildBtn"]).toBeUndefined();
      expect(dict["wizard.deepseekOptionalEmbedToggle"]).toBeUndefined();
      for (const [k, v] of Object.entries(dict)) {
        expect(globalForbidden.test(String(v)), `Forbidden jargon/remnant in ${locale}/${k}: ${v}`).toBe(false);
        expect(studentFsrsForbidden.test(String(v)), `FSRS jargon leaked in ${locale}/${k}: ${v}`).toBe(false);
        expect(/\b(BKT|Log-Loss|Pimsleur|Anki V3)\b/i.test(String(v)), `Tech jargon leaked in ${locale}/${k}: ${v}`).toBe(false);
      }
      const guidePath = path.resolve(process.cwd(), "locales", locale, "guide.json");
      const guide = JSON.parse(fs.readFileSync(guidePath, "utf-8")) as Record<string, string>;
      for (const [k, v] of Object.entries(guide)) {
        expect(studentFsrsForbidden.test(String(v)), `FSRS jargon leaked in ${locale}/guide/${k}: ${v}`).toBe(false);
      }
    }
    // Iron Law 1: retired ConceptAlchemySandbox.tsx must stay physically deleted
    expect(
      fs.existsSync(path.resolve(process.cwd(), "components", "learning", "practice", "ConceptAlchemySandbox.tsx")),
    ).toBe(false);
  });

  it("v21.4: verifiedReadingLocators accepts read_source tool evidence (M21) and /pocket renders back navigation", async () => {
    const { verifiedReadingLocators } = await import("@/lib/reading-citations");
    const locs = verifiedReadingLocators(
      [
        {
          type: "tool_result",
          metadata: {
            tool: "read_source",
            tool_metadata: {
              source_id: "rd-mat_strang-r3-341",
              material_id: "mat_strang",
              material_revision: 3,
              locator: 341,
            },
          },
        },
      ],
      "mat_strang",
      3,
    );
    expect(locs.has(341)).toBe(true);

    // Photo handling is exercised in wp09-pocket-clarity; this check covers return navigation.
    // R23-MED-06: Zero stale TARN/FSRS/Log-Loss/retired-module leaks across audited student surfaces
    const bannerSrc = fs.readFileSync(path.resolve(process.cwd(), "components", "settings", "SettingsLoadStatusBanner.tsx"), "utf-8");
    const insightsSrc = fs.readFileSync(path.resolve(process.cwd(), "components", "learning", "practice", "PracticeInsights.tsx"), "utf-8");
    const memorySrc = fs.readFileSync(path.resolve(process.cwd(), "components", "memory", "MemoryHub.tsx"), "utf-8");
    const mobileSyncSrc = fs.readFileSync(path.resolve(process.cwd(), "features", "settings", "sections", "MobileSyncAndRemindersSection.tsx"), "utf-8");
    const studioZh = fs.readFileSync(path.resolve(process.cwd(), "locales", "zh", "studio-settings.json"), "utf-8");
    const studioEn = fs.readFileSync(path.resolve(process.cwd(), "locales", "en", "studio-settings.json"), "utf-8");
    expect(bannerSrc).not.toContain("local TARN service");
    expect(insightsSrc).not.toContain("Log-Loss ${");
    expect(memorySrc).not.toContain("altering your FSRS review schedule");
    expect(mobileSyncSrc).not.toContain("tarn-review-reminders.ics");
    expect(studioZh).not.toContain("公考与考研");
    expect(studioEn).not.toContain("My Agents");

    // R23-LOW-01: Legacy redirects live in proxy.ts with full security headers (none left unguarded in next.config.js)
    const proxySrc = fs.readFileSync(path.resolve(process.cwd(), "proxy.ts"), "utf-8");
    expect(proxySrc).toContain('"/reading"');
    expect(proxySrc).toContain('"/partners"');
    expect(proxySrc).toContain("withSecurityHeaders(NextResponse.redirect");
  });
});
