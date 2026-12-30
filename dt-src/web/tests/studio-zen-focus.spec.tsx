import Link from "next/link";
import { act, cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import AppShell from "@/components/layout/AppShell";
import { resetStudioChromeForTest, setZenMode } from "@/lib/studio-chrome";

vi.mock("next/navigation", () => ({
  usePathname: () => "/learning",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn(), forward: vi.fn() }),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

vi.mock("@/hooks/useDevice", () => ({
  useDevice: () => ({ isMobile: false }),
}));

beforeEach(() => {
  resetStudioChromeForTest();
});

afterEach(() => {
  cleanup();
  resetStudioChromeForTest();
});

it("marks the desktop sidebar inert in Zen focus mode and restores on exit", () => {
  const { container } = render(
    <AppShell
      sidebar={
        <aside>
          <Link prefetch={false} href="/">DeepTutor</Link>
        </aside>
      }
    >
      <div>Workspace</div>
    </AppShell>,
  );

  const sidebar = container.querySelector(".dt-app-sidebar");
  expect(sidebar).not.toBeNull();
  expect(sidebar).not.toHaveAttribute("inert");

  act(() => {
    setZenMode(true);
  });
  expect(sidebar).toHaveAttribute("inert");
  expect(sidebar).toHaveAttribute("aria-hidden", "true");

  act(() => {
    setZenMode(false);
  });
  expect(sidebar).not.toHaveAttribute("inert");
  expect(sidebar).not.toHaveAttribute("aria-hidden");
});
