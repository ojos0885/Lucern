import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeAll, expect, it, vi } from "vitest";
import { AdaptivePlacementDialog } from "@/features/pedagogy/components/AdaptivePlacementDialog";
import { initI18n } from "@/i18n/init";

const start = vi.hoisted(() => vi.fn());
vi.mock("@/features/pedagogy/transport/stem-atlas-api", () => ({ startStemPlacement: start }));
beforeAll(async () => { await initI18n("en"); });
afterEach(() => { cleanup(); start.mockReset(); });

it.each(["zero-base-launch", "start"])("indicates progress only on %s and unlocks both after failure", async (id) => {
  let fail!: (reason: Error) => void;
  start.mockReturnValueOnce(new Promise((_, reject) => { fail = reject; }));
  render(<AdaptivePlacementDialog open pathId="course-1" subjectId="u_calc" onClose={vi.fn()} onApplied={vi.fn()} />);
  const buttons = ["zero-base-launch", "start"].map((key) => screen.getByTestId("stem-placement-" + key + "-btn"));
  const clicked = screen.getByTestId("stem-placement-" + id + "-btn");
  await waitFor(() => expect(clicked).toBeEnabled());
  fireEvent.click(clicked);
  for (const button of buttons) {
    expect(button).toBeDisabled();
    expect(button.querySelectorAll(".animate-spin")).toHaveLength(button === clicked ? 1 : 0);
    fireEvent.click(button);
  }
  expect(start).toHaveBeenCalledTimes(1);
  fail(new Error("try later"));
  await waitFor(() => expect(clicked).toBeEnabled());
  for (const button of buttons) {
    expect(button).toBeEnabled();
    expect(button.querySelector(".animate-spin")).toBeNull();
  }
});
