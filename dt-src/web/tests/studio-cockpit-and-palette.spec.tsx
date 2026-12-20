import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { LearningCockpitHero } from "@/components/learning/LearningCockpitHero";
import { CommandPalette } from "@/components/sidebar/CommandPalette";
import continueFixtures from "@/contracts/examples/continue-learning.json";
import { apiFetch } from "@/lib/api";
import { invalidateClientCache } from "@/lib/client-cache";
import { updateRecoveryPrincipal } from "@/lib/recovery-principal";
import { resetStudioChromeForTest } from "@/lib/studio-chrome";
import type { LearningSources } from "@/lib/learning-dashboard";

vi.mock("@/lib/api", () => ({
  apiFetch: vi.fn(),
  apiUrl: (path: string) => path,
}));

const routerPush = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: routerPush }),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, values?: Record<string, unknown>) => {
      if (key === "studio.cockpit.dueCount") return `${values?.count ?? 0} due`;
      return key.replace(/\{\{(\w+)\}\}/g, (_, k: string) => String(values?.[k] ?? ""));
    },
    i18n: { language: "en" },
  }),
}));

vi.mock("@/hooks/useAuthStatus", () => ({
  useAuthStatus: () => ({ learningPolicy: null }),
}));

vi.mock("@/hooks/useModules", () => ({
  useModules: () => ({ available: () => true }),
}));

vi.mock("@/features/capabilities/useCapabilityCatalog", () => ({
  useCapabilityFilter: () => null,
}));

vi.mock("@/hooks/useLearningIndex", () => ({
  useLearningIndex: () => ({
    sources: { books: [], mastery: [], reading: [], watching: [], practice: [] },
  }),
}));


vi.mock("@/lib/use-animated-number", () => ({
  useAnimatedNumber: (val: number) => val,
}));

Element.prototype.scrollIntoView = vi.fn();

beforeEach(() => {
  localStorage.clear();
  invalidateClientCache("navigation:");
  updateRecoveryPrincipal(null);
  document.documentElement.removeAttribute("data-theme");
  document.documentElement.removeAttribute("data-theme-mode");
  resetStudioChromeForTest();
  routerPush.mockReset();
});

afterEach(() => {
  cleanup();
  updateRecoveryPrincipal(null);
  invalidateClientCache("navigation:");
  resetStudioChromeForTest();
});

it("offers resume and review actions with separate activity and material counts", () => {
  const sources: LearningSources = {
    books: [
      {
        id: "book-1",
        title: "Probability Textbook",
        updated_at: 100,
        status: "ready",
        metadata: {},
        reading: { percent: 45, visited_pages: 10 },
      } as never,
    ],
    mastery: [
      {
        path_id: "p-1",
        name: "Bayes Rule",
        metadata: { status: "active", goal: "Bayes Rule" },
        updated_at: 90,
        map: { counts: { mastered: 2, total: 4 } },
        reviews: [{ due: true }, { due: true }],
      } as never,
    ],
    reading: [],
    watching: [],
  };

  render(<LearningCockpitHero sources={sources} />);

  // Card 1: Continue learning
  expect(screen.getByText("Probability Textbook")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "studio.cockpit.resumeAction" })).toHaveAttribute(
    "href",
    "/learning/reading/materials?dt_workspace=",
  );

  // Card 2: Attention queue (2 due reviews)
  expect(screen.getAllByText("2 due").length).toBeGreaterThan(0);
  expect(screen.getByText("studio.cockpit.readinessGauge")).toBeInTheDocument();
  expect(screen.queryByText("studio.cockpit.coverageGauge")).toBeNull();
  expect(screen.getByText("Learning history").nextElementSibling).toHaveTextContent(/^\d+$/);
  expect(screen.getByText("Textbooks and materials").nextElementSibling).toHaveTextContent(/^\d+$/);

  const reviewQueue = screen.getByText("studio.cockpit.openReviewQueue", { selector: "summary" });
  fireEvent.click(reviewQueue);
  expect(reviewQueue.closest("details")).toHaveProperty("open", true);
  expect(screen.queryByRole("button", { name: "studio.cockpit.tabExams" })).toBeNull();
});

it("supports theme/zen/pdf-ink actions, blocks IME Enter, and closes single-layer Esc in CommandPalette", () => {
  const onClose = vi.fn();
  const trigger = document.createElement("button");
  document.body.appendChild(trigger);
  trigger.focus();

  const { unmount } = render(
    <CommandPalette
      open
      onClose={onClose}
      allowedSurfaces={null}
      sessions={[]}
      onNewChat={vi.fn()}
    />,
  );

  const input = screen.getByRole("combobox");
  fireEvent.change(input, { target: { value: "warm paper" } });

  // IME composing Enter must NOT trigger execution
  const imeEnter = new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true });
  Object.defineProperty(imeEnter, "isComposing", { value: true });
  input.dispatchEvent(imeEnter);
  expect(onClose).not.toHaveBeenCalled();

  // Regular Enter executes the Warm Paper theme action
  fireEvent.keyDown(input, { key: "Enter" });
  expect(onClose).toHaveBeenCalledTimes(1);
  expect(document.documentElement).toHaveAttribute("data-theme", "light");
  unmount();

  // Esc closes palette and stops propagation without crashing focus restore
  onClose.mockClear();
  const second = render(
    <CommandPalette
      open
      onClose={onClose}
      allowedSurfaces={null}
      sessions={[]}
      onNewChat={vi.fn()}
    />,
  );
  const input2 = screen.getByRole("combobox");
  const escEvent = new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true });
  input2.dispatchEvent(escEvent);
  expect(onClose).toHaveBeenCalledTimes(1);
  expect(escEvent.defaultPrevented).toBe(true);
  second.unmount();
  trigger.remove();
});

it("prefers B02 continue-learning over newly imported unread textbooks (GitHub #5)", async () => {
  localStorage.clear();
  invalidateClientCache("navigation:");
  updateRecoveryPrincipal({ enabled: false, authenticated: true, user_id: "local-owner" });
  vi.mocked(apiFetch).mockResolvedValueOnce({
    ok: true,
    json: async () => continueFixtures.video_saved,
  } as Response);

  const sources: LearningSources = {
    books: [],
    mastery: [],
    reading: [
      {
        id: "unread-col",
        workspace_id: "sample-workspace",
        title: "Newly Imported Unread Textbook",
        created_at: 2000,
        updated_at: 2000,
        last_studied_at: null,
        tab_count: 1,
        tabs: [
          {
            material: {
              material_id: "unread-pdf",
              content_id: "unread-c",
              filename: "prob.pdf",
              title: "Newly Imported Unread Textbook",
              source_kind: "file",
              source_url: "",
              mime: "application/pdf",
              render_mode: "pdf",
              cover_url: "",
              duration_seconds: 0,
              status: "ready",
              progress: 1,
              error_code: "",
              error_detail: "",
              created_at: 2000,
              updated_at: 2000,
              last_opened_at: 0,
            },
            tab_order: 0,
            pinned: false,
            opened: false,
            added_at: 2000,
          },
        ],
      } as never,
    ],
    watching: [],
  };

  render(<LearningCockpitHero sources={sources} />);
  expect(await screen.findByText("MIT Conditional Probability")).toBeInTheDocument();
  expect(screen.getAllByText("01:04").length).toBeGreaterThan(0);
  expect(
    screen.getByRole("link", { name: "studio.cockpit.resumeAction" }),
  ).toHaveAttribute("href", "/learning/reading/sample-workspace?material=aaaaaaaa");
  expect(screen.queryByText("Newly Imported Unread Textbook")).not.toBeInTheDocument();
});
