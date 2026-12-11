import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import VaultPanel from "@/features/settings/sections/VaultPanel";
import { changeVault, type VaultStatus } from "@/features/settings/vault-client";
import { apiFetch } from "@/shared/api/client";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string, options?: { kid?: string }) => options?.kid ? key + " " + options.kid : key }),
}));
vi.mock("@/features/settings/store/SettingsStore", () => ({
  useSettings: () => ({ saving: false, applying: false }),
}));

const empty: VaultStatus = { status: "unconfigured", kid: null, slots: [], reason: null, issues: [] };
const locked: VaultStatus = {
  status: "locked", kid: "ab123456", slots: ["passphrase"], reason: "vault_locked",
  issues: [{ file: "model_catalog.json", field: "api_key", reason: "wrong_device" }],
};

function pathname(input: RequestInfo | URL) {
  return new URL(String(input), window.location.origin).pathname;
}

function backend(initial: VaultStatus) {
  let current = initial;
  const fetcher = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    if (pathname(input).endsWith("/status")) return Response.json(current);
    if (pathname(input).endsWith("/save-key")) return new Response(null, { status: 428, headers: { "X-Lucern-Vault": "required" } });
    if (init?.method === "POST") {
      current = { ...locked, status: "unlocked", issues: [] };
      return Response.json(current);
    }
    throw Error("Unexpected test request");
  });
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  Reflect.deleteProperty(window, "deeptutorDesktop");
});

describe("local credential vault settings", () => {
  it("keeps a new reading workspace quiet and opens setup on a credential precondition", async () => {
    const fetcher = backend(empty);
    render(<VaultPanel management={false} />);
    await waitFor(() => expect(fetcher).toHaveBeenCalled());
    expect(screen.queryByRole("button")).toBeNull();
    await act(async () => { await apiFetch("/api/settings/save-key", { method: "POST" }); });
    fireEvent.click(await screen.findByRole("button", { name: "vault.setPhrase" }));
    const first = screen.getByLabelText("vault.newPhrase");
    fireEvent.change(first, { target: { value: "临时口令 sample" } });
    expect(fireEvent.keyDown(first, { key: "Enter", keyCode: 229, isComposing: true })).toBe(false);
    fireEvent.change(screen.getByLabelText("vault.repeatPhrase"), { target: { value: "other sample" } });
    fireEvent.submit(first.closest("form")!);
    expect(screen.getByRole("alert")).toHaveTextContent("vault.phraseMismatch");
    expect(fetcher.mock.calls.some(([path]) => pathname(path).endsWith("/passphrase"))).toBe(false);
    fireEvent.change(screen.getByLabelText("vault.repeatPhrase"), { target: { value: "临时口令 sample" } });
    fireEvent.submit(first.closest("form")!);
    expect(await screen.findByText("vault.ready")).toBeVisible();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("shows refill groups, requires the displayed key ID, and sends only a confirmed reset", async () => {
    const fetcher = backend(locked);
    render(<VaultPanel management={false} />);
    expect(await screen.findByText("vault.group.models")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "vault.manage" }));
    fireEvent.click(screen.getByRole("button", { name: "vault.reset" }));
    const id = screen.getByLabelText("vault.confirmId ab123456");
    const form = id.closest("form")!;
    fireEvent.change(id, { target: { value: "different" } });
    fireEvent.submit(form);
    expect(screen.getByRole("alert")).toHaveTextContent("vault.idMismatch");
    expect(fetcher.mock.calls.some(([path]) => pathname(path).endsWith("/reset"))).toBe(false);
    fireEvent.change(id, { target: { value: locked.kid } });
    for (const label of ["vault.newPhrase", "vault.repeatPhrase"]) {
      fireEvent.change(screen.getByLabelText(label), { target: { value: "temporary sample" } });
    }
    fireEvent.submit(form);
    expect(await screen.findByText("vault.resetDone")).toBeVisible();
    const request = fetcher.mock.calls.find(([path]) => pathname(path).endsWith("/reset"));
    expect(JSON.parse(String(request?.[1]?.body))).toEqual({
      confirmed: true, expected_kid: locked.kid, passphrase: "temporary sample",
    });
  });

  it("keeps desktop authorization failures on the trusted IPC path", async () => {
    const fetcher = backend(locked);
    const vaultUnlock = vi.fn().mockRejectedValue(new Error("denied"));
    Object.defineProperty(window, "deeptutorDesktop", {
      configurable: true, value: { vaultUnlock, vaultSetupPassphrase: vi.fn(), vaultReset: vi.fn() },
    });
    await expect(changeVault("retry", "", null)).rejects.toThrow("denied");
    expect(vaultUnlock).toHaveBeenCalledWith({ retryKeychain: true });
    expect(fetcher).not.toHaveBeenCalled();
  });
});
