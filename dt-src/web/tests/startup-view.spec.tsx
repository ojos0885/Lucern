import { beforeEach, describe, expect, it } from "vitest";
import {
  consumeColdStartupDestination,
  getLastStudyPath,
  getStartupViewMode,
  recordLastStudyPath,
  resetStartupViewForTests,
  setStartupViewMode,
} from "@/lib/startup-view";

describe("startup-view cold boot routing and last study path tracking", () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
    resetStartupViewForTests();
  });

  it("defaults to chat and never redirects when mode is chat", () => {
    expect(getStartupViewMode()).toBe("chat");
    expect(consumeColdStartupDestination({ pathname: "/chat" })).toBeNull();
  });

  it("redirects cold /chat boot once to /learning when mode is learning, leaving subsequent visits on /chat", () => {
    setStartupViewMode("learning");
    expect(consumeColdStartupDestination({ pathname: "/chat" })).toBe("/learning");
    // Second visit within the same browser session must NOT hijack explicit /chat navigation
    expect(consumeColdStartupDestination({ pathname: "/chat" })).toBeNull();
  });

  it("stays on /chat during first-run model setup even if startup view is learning", () => {
    setStartupViewMode("learning");
    expect(
      consumeColdStartupDestination({ pathname: "/chat", needsModelSetup: true }),
    ).toBeNull();
  });

  it("records trackable study routes and resumes the last study page on cold launch", () => {
    setStartupViewMode("last");
    recordLastStudyPath("/settings/general"); // utility route ignored
    expect(getLastStudyPath()).toBe("/learning");

    recordLastStudyPath("/learning/reading/ws-calculus");
    expect(getLastStudyPath()).toBe("/learning/reading/ws-calculus");
    expect(consumeColdStartupDestination({ pathname: "/chat" })).toBe(
      "/learning/reading/ws-calculus",
    );
  });
});
