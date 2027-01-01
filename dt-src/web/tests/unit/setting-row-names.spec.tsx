import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { SettingRow } from "@/components/settings/shared";
import { Toggle } from "@/components/settings/Toggle";

it("names native controls and switches from their own setting title", () => {
  render(
    <>
      <SettingRow title="Backend port" control={<input type="number" />} />
      <SettingRow title="Download source" control={<select />} />
      <SettingRow title="Model notes" control={<textarea />} />
      <SettingRow title="Extract tables" control={<Toggle checked onChange={vi.fn()} />} />
      <SettingRow title="Memory" control={<button type="button" role="switch" aria-checked={false} />} />
    </>,
  );
  expect(screen.getByRole("spinbutton", { name: "Backend port" })).toBeVisible();
  expect(screen.getByRole("combobox", { name: "Download source" })).toBeVisible();
  expect(screen.getByRole("textbox", { name: "Model notes" })).toBeVisible();
  expect(screen.getByRole("switch", { name: "Extract tables", checked: true })).toBeVisible();
  expect(screen.getByRole("switch", { name: "Memory", checked: false })).toBeVisible();
});

it("keeps explicit names and preserves button text in a settings row", () => {
  render(
    <>
      <span id="specific-label">External name</span>
      <SettingRow title="Model" control={<input aria-label="Model alias" />} />
      <SettingRow title="Server" control={<input aria-labelledby="specific-label" />} />
      <SettingRow title="Connection" control={<button type="button">Test</button>} />
    </>,
  );
  expect(screen.getByRole("textbox", { name: "Model alias" })).toBeVisible();
  expect(screen.getByRole("textbox", { name: "External name" })).toBeVisible();
  expect(screen.getByRole("button", { name: "Test" })).toBeVisible();
});
