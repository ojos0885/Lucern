import { describe, expect, it } from "vitest";
import { NextRequest } from "next/server";
import { proxy } from "../proxy";
import { sanitizeSvg } from "../components/visualize/VisualizationViewer";

describe("site response headers", () => {
  it.each(["/chat", "/login", "/api/settings/readiness", "/ws/chat", "/notebook", "/auth/callback", "/partners/groups"])(
    "adds the site policy to %s", (path) => {
      const response = proxy(new NextRequest(new URL(path, "http://localhost:3000")));
      expect(response.headers.get("x-content-type-options")).toBe("nosniff");
      expect(response.headers.get("content-security-policy")).toContain("form-action 'self'");
    },
  );
});

describe("inline SVG figures", () => {
  it("keeps figure geometry, labels and local markers with separate ids for each chart", () => {
    const drawing = '<svg xmlns="http://www.w3.org/2000/svg"><defs><marker id="tip"/></defs><path d="M0 0L1 1" style="stroke:#135" marker-end="url(#tip)"/><text data-prompt="Read the chart">Axis</text></svg>';
    const first = new DOMParser().parseFromString(sanitizeSvg(drawing), "image/svg+xml");
    const second = new DOMParser().parseFromString(sanitizeSvg(drawing), "image/svg+xml");
    const id = first.querySelector("marker")?.id;
    expect(id).toBeTruthy();
    expect(first.querySelector("path")?.getAttribute("marker-end")).toBe(`url(#${id})`);
    expect(first.querySelector("path")?.getAttribute("stroke")).toBe("rgb(17, 51, 85)");
    expect(second.querySelector("marker")?.id).not.toBe(id);
    expect(first.querySelector("text")?.getAttribute("data-prompt")).toBe("Read the chart");
  });
});
