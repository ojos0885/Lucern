import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { GrantEditor } from "@/features/multi-user/components/GrantEditor";
import type { GrantPayload } from "@/features/multi-user/types";

const request = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", () => ({ apiFetch: request, apiUrl: (path: string) => path }));
vi.mock("react-i18next", () => {
  const t = (key: string) => key;
  return { useTranslation: () => ({ t }) };
});

function grant(materials: string[]): GrantPayload {
  return {
    version: 2,
    user_id: "learner",
    models: { llm: [] },
    skills: [],
    partners: [],
    knowledge_bases: [],
    enabled_tools: [],
    exec_enabled: false,
    learning_policy: {
      age_band: "9-12",
      locked_persona: "teacher",
      allowed_capabilities: ["chat", "immersive_reading"],
      default_capability: "immersive_reading",
      allowed_surfaces: ["reading"],
      reading: { allow_upload: false, material_ids: materials, extensions: [] },
    },
  };
}

function server() {
  let current = { grant: grant([]), revision: "initial" };
  const writes: { grant: GrantPayload; expected_revision: string }[] = [];
  const resources = {
    models: { llm: [] },
    reading_materials: [{ material_id: "atlas", title: "New atlas", filename: "atlas.pdf" }],
  };
  request.mockImplementation(async (path: string, options?: RequestInit) => {
    if (path.endsWith("/resources")) return Response.json(resources);
    expect(path).toBe("/api/multi-user/users/learner/grants");
    if (options?.method === "PUT") {
      const body = JSON.parse(String(options.body));
      writes.push(body);
      if (body.expected_revision !== current.revision) {
        return Response.json({ detail: "conflict" }, { status: 409 });
      }
      current = { grant: body.grant, revision: `saved-${writes.length}` };
    }
    return Response.json(current);
  });
  return {
    writes,
    assignBook() {
      current = { grant: grant(["atlas"]), revision: "guardian" };
    },
  };
}

afterEach(() => {
  cleanup();
  request.mockReset();
});

const save = () => screen.getByRole("button", { name: "Save assignments" });
const uploads = () => screen.getByRole("checkbox", { name: "Allow learner uploads" });

describe("grant revision checks", () => {
  it("cancels both reads when the learner changes or the editor closes", () => {
    request.mockImplementation(() => new Promise(() => {}));
    const view = render(<GrantEditor userId="learner" />);
    const signals = () => request.mock.calls.map(([, options]) => options?.signal);
    const first = signals();
    expect(first).toHaveLength(2);
    for (const signal of first) expect(signal?.aborted).toBe(false);

    view.rerender(<GrantEditor userId="other" />);
    for (const signal of first) expect(signal.aborted).toBe(true);
    const second = signals().slice(first.length);
    expect(second).toHaveLength(2);
    for (const signal of second) expect(signal?.aborted).toBe(false);
    view.unmount();
    for (const signal of second) expect(signal.aborted).toBe(true);
  });

  it("sends the loaded revision, then the revision returned by each save", async () => {
    const { writes } = server();
    render(<GrantEditor userId="learner" />);
    await screen.findByText("Ready");
    for (const expected of ["initial", "saved-1"]) {
      fireEvent.click(uploads());
      fireEvent.click(save());
      await screen.findByText("Saved just now");
      expect(writes.at(-1)?.expected_revision).toBe(expected);
      expect(writes.at(-1)?.grant).not.toHaveProperty("expected_revision");
    }
  });

  it("blocks stale retries and preserves a guardian's book after explicit reload", async () => {
    const { writes, assignBook } = server();
    render(<GrantEditor userId="learner" />);
    await screen.findByText("Ready");
    fireEvent.click(uploads());
    assignBook();
    fireEvent.click(save());
    expect(await screen.findByRole("alert")).toHaveTextContent("grantEditor.revisionConflict");
    expect(uploads()).toBeChecked();
    expect(save()).toBeDisabled();
    fireEvent.click(save());
    expect(writes).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Reload saved version" }));
    await waitFor(() => expect(screen.queryByText("grantEditor.revisionConflict")).toBeNull());
    await screen.findByText("Ready");
    expect(screen.getByRole("checkbox", { name: /New atlas/ })).toBeChecked();
    expect(uploads()).not.toBeChecked();
    fireEvent.click(uploads());
    fireEvent.click(save());
    await screen.findByText("Saved just now");
    expect(writes[1].expected_revision).toBe("guardian");
    expect(writes[1].grant.learning_policy?.reading.material_ids).toEqual(["atlas"]);
  });
});
