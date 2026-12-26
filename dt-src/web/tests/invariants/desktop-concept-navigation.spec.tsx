import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ReadingConceptMapModal } from "@/components/reading/ReadingConceptMapModal";
import * as reading from "@/lib/reading-api";
import * as workspace from "@/lib/reading-workspace-api";

const node = (id: string, locator: number, level: number, parent_id: string): reading.ConceptMapNode => ({
  id, label: "Topic " + id, locator, level, parent_id,
  annotation_count: 0, mistake_count: 0, summary: "", kc_tags: [], heat_tier: "unreviewed",
});

const deep = [
  node("book", 1, 1, "root"),
  node("chapter", 6, 2, "book"),
  node("section", 8, 3, "chapter"),
  node("detail", 9, 4, "section"),
  node("next", 16, 2, "book"),
];

async function openMap(nodes = deep) {
  const jump = vi.fn();
  vi.spyOn(workspace, "fetchUnifiedBilinks").mockRejectedValue(new Error("no notes"));
  vi.spyOn(reading, "getMaterialConceptMap").mockResolvedValue({
    material_id: "sample", title: "Guide", mode: "outline", unit: "page", unit_count: 63,
    nodes, edges: [], generated_at: 1, has_ai_cache: false, exam_days_left: 5,
    heatmap_summary: {
      critical_nodes: 0, warning_nodes: 0, mastered_nodes: 0,
      occlusion_alert_nodes: 0, unreviewed_nodes: nodes.length,
    },
    exam_risk_summary: {
      threshold: 0.78, high_risk_nodes: 0, warning_nodes: 0,
      safe_nodes: 0, at_risk_entry_count: 0, at_risk_entry_ids: [],
    },
  });
  render(<ReadingConceptMapModal open materialId="sample" materialTitle="Guide"
    currentLocator={1} onJumpToLocator={jump} onClose={() => {}} />);
  await screen.findByTestId("concept-node-jump-book");
  return jump;
}

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

const entries = () => screen.queryAllByTestId(/^concept-node-jump-/);
const list = () => entries().map(b => b.dataset.testid?.replace("concept-node-jump-", ""));

describe("Every returned concept has a reachable source", () => {
  it.each(["tree", "outline"])("keeps all four levels reachable in %s", async mode => {
    const jump = await openMap();
    fireEvent.click(screen.getByTestId("concept-map-view-" + mode));
    await screen.findByTestId("concept-node-jump-book");
    expect(list()).toEqual(deep.map(n => n.id));
    for (const button of entries()) fireEvent.click(button);
    expect(jump.mock.calls.map(args => args[0])).toEqual(deep.map(n => n.locator));
    fireEvent.change(screen.getByTestId("concept-map-search-input"), { target: { value: "detail" } });
    expect(list()).toEqual(["detail"]);
  });

  it("keeps missing parents, loops and out-of-order nodes reachable exactly once", async () => {
    const data = [deep[2], deep[1], node("alone", 23, 2, "absent"), node("a", 25, 3, "b"),
      node("b", 28, 4, "a"), node("self", 29, 3, "self"), deep[0]];
    await openMap(data);
    expect(list().sort()).toEqual(data.map(n => n.id).sort());
    expect(list().slice(-3)).toEqual(["a", "b", "self"]);
    expect(list().indexOf("book")).toBeLessThan(list().indexOf("chapter"));
    expect(list().indexOf("chapter")).toBeLessThan(list().indexOf("section"));
  });

  it("distinguishes no review data from a low-risk prediction", async () => {
    await openMap();
    fireEvent.change(screen.getByTestId("concept-map-exam-date-input"), {
      target: { value: "2035-03-01" },
    });
    await waitFor(() => expect(reading.getMaterialConceptMap).toHaveBeenCalledTimes(2));
    expect(await screen.findByTestId("concept-map-unreviewed")).toHaveTextContent("5");
    expect(screen.getByTestId("concept-map-exam-summary")).not.toHaveTextContent(/0 high-risk|0 个高危/);
    expect(screen.queryByTestId("concept-map-cram-audio-btn")).toBeNull();
  });

  it("reports a failed inbox save on that node and allows retry", async () => {
    const save = vi.spyOn(workspace, "stageOutlineNodeToCard")
      .mockRejectedValueOnce(new Error("not available"))
      .mockResolvedValueOnce({ draft_id: "card", heading: "book", locator: 1, deduplicated: false });
    await openMap();
    const button = screen.getByTestId("concept-node-card-book");
    fireEvent.click(button);
    expect(await screen.findByRole("alert")).toBeTruthy();
    fireEvent.click(button);
    await waitFor(() => expect(button).toHaveTextContent(/inbox|收件箱/i));
    expect(screen.queryByRole("alert")).toBeNull();
    expect(save).toHaveBeenCalledTimes(2);
  });
});
