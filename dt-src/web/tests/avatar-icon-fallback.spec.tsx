import { cleanup, fireEvent, render } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { UserAvatar } from "@/components/UserAvatar";
import ProviderIcon from "@/components/common/ProviderIcon";
import ResponderFace from "@/components/chat/home/ResponderFace";
import PartnerAvatar from "@/components/partners/PartnerAvatar";
import { initI18n } from "@/i18n/init";
import { avatarImageUrl } from "@/lib/profile-api";
import { assistantAvatarAsset } from "@/lib/gamification-assets";

vi.mock("@/lib/profile-api", () => ({ avatarImageUrl: vi.fn() }));
vi.mock("@/lib/gamification-assets", () => ({
  assistantAvatarAsset: vi.fn(() => "/app/dito.png"),
  userPresetAvatarAsset: () => "/app/leaf.png",
}));
vi.mock("@/lib/scholar-avatar-marker", () => ({
  getLocalScholarAvatarImage: () => "   ",
}));

initI18n("en");
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

it.each([
  ["", "u1"],
  ["  ", "u1"],
  ["/api/avatar/invalid", "  "],
])("rejects an empty account image or identity (%j, %j)", (url, id) => {
  vi.mocked(avatarImageUrl).mockReturnValue(url);
  const { container } = render(<UserAvatar userId={id} username="Alex" avatar="img:1" />);
  expect(container.querySelector("img")).toBeNull();
  expect(container.querySelector("svg")).not.toBeNull();
});

it("names the avatar as one image across fallbacks and hides an anonymous avatar", () => {
  const view = render(<UserAvatar username="Alex" avatar="local-img:2" />);
  expect(view.getByRole("img", { name: "Alex" })).toBe(view.container.firstElementChild);
  view.rerender(<UserAvatar username="Alex" role="admin" avatar="local-img:2" />);
  expect(view.getByRole("img", { name: "Alex (Administrator)" })).toBe(view.container.firstElementChild);
  view.rerender(<UserAvatar username=" " avatar="local-img:2" />);
  expect(view.queryByRole("img")).toBeNull();
  expect(view.container.firstElementChild).toHaveAttribute("aria-hidden", "true");
});

it("never mounts a blank local upload", () => {
  const { container } = render(<UserAvatar username="Alex" avatar="local-img:2" />);
  expect(container.querySelector("img")).toBeNull();
  expect(container.querySelector("svg")).not.toBeNull();
});

it.each(["img:1", "watercolor:owl", "preset:leaf"])(
  "replaces a failed %s with the icon and retries a new avatar",
  (marker) => {
    vi.mocked(avatarImageUrl).mockReturnValue("/api/avatar/u1?v=1");
    const { container, rerender } = render(
      <UserAvatar username="Alex" userId="u1" avatar={marker} size={24} />,
    );
    fireEvent.error(container.querySelector("img")!);
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("svg")).not.toBeNull();
    rerender(<UserAvatar username="Alex" userId="u1" avatar="watercolor:fox" size={24} />);
    expect(container.querySelector("img")).toHaveAttribute("src", "/avatars/watercolor/fox.webp");
  },
);

it("keeps a visible partner initial for an empty or missing custom portrait", () => {
  const { container, rerender } = render(<PartnerAvatar name="Robin" image=" " />);
  expect(container.querySelector("img")).toBeNull();
  expect(container).toHaveTextContent("R");
  rerender(<PartnerAvatar name="Robin" image="/bad.png" />);
  fireEvent.error(container.querySelector("img")!);
  expect(container.querySelector("img")).toBeNull();
  expect(container).toHaveTextContent("R");
});

it("keeps a chat icon without an installed responder portrait", () => {
  vi.mocked(assistantAvatarAsset).mockReturnValueOnce(" ");
  const { container, rerender } = render(<ResponderFace responder={{ kind: "dito" }} />);
  expect(container.querySelector("img")).toBeNull();
  expect(container.querySelector("svg")).not.toBeNull();
  rerender(<ResponderFace responder={{ kind: "dito" }} />);
  fireEvent.error(container.querySelector("img")!);
  expect(container.querySelector("img")).toBeNull();
  expect(container.querySelector("svg")).not.toBeNull();
});

it("falls back per provider icon without hiding a healthy dark variant", () => {
  const { container, rerender } = render(<ProviderIcon provider="edenai" size={16} />);
  expect(container.querySelectorAll("img")).toHaveLength(2);
  fireEvent.error(container.querySelector("img")!);
  expect(container.querySelector("img")).toHaveAttribute("src", "/provider-icons/edenai-dark.png");
  expect(container.querySelector("svg")).toHaveClass("dark:hidden");
  fireEvent.error(container.querySelector("img")!);
  expect(container.querySelector("img")).toBeNull();
  expect(container.querySelector("svg.dark\\:block")).not.toBeNull();
  rerender(<ProviderIcon provider="deepseek" />);
  expect(container.querySelector("img")).toHaveAttribute("src", "/provider-icons/deepseek-color.svg");
  rerender(<ProviderIcon provider=" " />);
  expect(container.querySelector("img")).toBeNull();
  expect(container.querySelector("svg")).not.toBeNull();
});
