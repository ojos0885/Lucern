import { render, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import AssistantResponse from "@/components/common/AssistantResponse";
import { initI18n } from "@/i18n/init";
import { citationTargetFromHref } from "@/lib/reading-citations";

const mockReadingState = vi.hoisted(() => ({
  material: null as {
    material_id: string;
    title: string;
    unit: string;
    unit_count: number;
    revision: number;
  } | null,
}));

vi.mock("@/context/ReadingContext", () => ({
  useReading: () => ({
    material: mockReadingState.material,
  }),
}));

describe("P1-3 dual-pane inline page citation pills", () => {
  beforeEach(() => {
    initI18n("zh");
    mockReadingState.material = {
      material_id: "0123456789abcdef",
      title: "高等数学（第八版上册）",
      unit: "page",
      unit_count: 303,
      revision: 1,
    };
  });

  it("converts bare [p.55] and [第55页] into clickable #dt-material- pills in dual-pane reading even without read_material tool_result", async () => {
    const { container } = render(
      <AssistantResponse
        content="拉格朗日中值定理见 [p.55]，等价表述见 [第56页]；超界页码 [p.999] 保持纯文本。"
        readingMaterialId="0123456789abcdef"
        readingMaterialRevision={1}
        events={[]}
      />,
    );

    await waitFor(() => {
      const anchors = Array.from(container.querySelectorAll("a[href]"));
      const hrefs = anchors.map((a) => a.getAttribute("href"));
      expect(hrefs).toContain("#dt-material-0123456789abcdef-revision-1-locator-55");
      expect(hrefs).toContain("#dt-material-0123456789abcdef-revision-1-locator-56");
    });

    const anchors = Array.from(container.querySelectorAll("a[href]"));
    const hrefs = anchors.map((a) => a.getAttribute("href"));
    // Out-of-range [p.999] must NOT become a dead link
    expect(hrefs.some((h) => h?.includes("locator-999"))).toBe(false);
    expect(container.textContent).toContain("[p.999]");
    // Verify hrefs parse back via citationTargetFromHref used by ReaderPane capture-phase callback
    expect(
      citationTargetFromHref("#dt-material-0123456789abcdef-revision-1-locator-55"),
    ).toEqual({
      materialId: "0123456789abcdef",
      materialRevision: 1,
      locator: 55,
    });
  });

  it("still linkifies historical messages via RAG sources events when another book is open", async () => {
    mockReadingState.material = {
      material_id: "fedcba9876543210",
      title: "线性代数",
      unit: "page",
      unit_count: 200,
      revision: 1,
    };
    const { container } = render(
      <AssistantResponse
        content="此前教材中的结论 [p.55]，未检索到的 [p.80]。"
        readingMaterialId="0123456789abcdef"
        events={[
          {
            type: "sources",
            metadata: {
              sources: [
                {
                  source_digest:
                    "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
                  page_index: 54,
                  page: "55",
                  title: "高等数学",
                },
              ],
            },
          } as never,
        ]}
      />,
    );

    await waitFor(() => {
      const anchors = Array.from(container.querySelectorAll("a[href]"));
      const hrefs = anchors.map((a) => a.getAttribute("href"));
      expect(hrefs).toEqual(["#dt-material-0123456789abcdef-locator-55"]);
    });
    expect(container.textContent).toContain("[p.80]");
  });
});
