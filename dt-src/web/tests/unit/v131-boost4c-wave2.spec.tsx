import React, { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  createComposerDraftSignal,
  useComposerDraftSignal,
} from "@/lib/composer-draft-signal";
import { useAutoSizedTextarea } from "@/lib/use-auto-sized-textarea";
import {
  extractVerifiedRagFigures,
  hasCandidateRagFigures,
  isVerifiedLocalFigureUrl,
} from "@/lib/rag-source-figures";
import { isSafeLocalImage } from "@/components/common/markdown-components";
import RagSourceFigures from "@/components/chat/home/RagSourceFigures";
import { TurnStageBar } from "@/features/chat/stages/TurnStageBar";
import { ChatConversationPane } from "@/features/chat/components/ChatConversationPane";
import { ComposerInput } from "@/components/chat/home/ComposerInput";
import NetworkSettingsPage from "@/features/settings/sections/NetworkSettingsSection";
import CreateKbModal from "@/components/knowledge/CreateKbModal";

// Mock SettingsStore for NetworkSettingsSection test (stable refs matching SettingsStore)
const registeredExtensions = new Map<
  string,
  { dirty: boolean; save: () => Promise<void>; payload: unknown }
>();

const mockRegisterExtension = (
  name: string,
  ext: { dirty: boolean; save: () => Promise<void>; payload: unknown } | null,
) => {
  if (ext) registeredExtensions.set(name, ext);
  else registeredExtensions.delete(name);
};
const mockPendingExtensionPayload = () => undefined;

vi.mock("@/features/settings/store/SettingsStore", () => ({
  useSettings: () => ({
    registerExtension: mockRegisterExtension,
    pendingExtensionPayload: mockPendingExtensionPayload,
    draftRevision: 0,
  }),
}));

vi.mock("next/link", () => ({
  default: ({
    href,
    children,
    ...props
  }: {
    href: string;
    children?: React.ReactNode;
  } & React.AnchorHTMLAttributes<HTMLAnchorElement>) => (
    <a href={href} {...props}>
      {children}
    </a>
  ),
}));

vi.mock("@/components/settings/NetworkGatewaySettings", () => ({
  default: () => <div data-testid="mock-network-gateway" />,
}));
vi.mock("@/components/settings/ModelNetworkEditor", () => ({
  ModelNetworkOverview: () => <div data-testid="mock-model-network" />,
}));

const mockSetSelection = vi.fn();
vi.mock("@/hooks/useEmbeddingModels", () => ({
  useEmbeddingModels: () => ({
    options: [],
    selection: null,
    setSelection: mockSetSelection,
    loading: false,
    error: null,
  }),
}));

const getNativePipelineConfigMock = vi.fn(async () => ({
  retrieval_profile: "hybrid",
  effective_retrieval_profile: "hybrid",
  top_k: 5,
  chunk_size: 512,
  chunk_overlap: 50,
}));

vi.mock("@/features/knowledge/api/engines", async (importOriginal) => {
  const actual =
    await importOriginal<typeof import("@/features/knowledge/api/engines")>();
  return {
    ...actual,
    getNativePipelineConfig: () => getNativePipelineConfigMock(),
  };
});

describe("Lucern v1.3.1 Boost #4C — Wave 2 frontend stability & security", () => {
  beforeEach(() => {
    registeredExtensions.clear();
    getNativePipelineConfigMock.mockClear();
  });

  // =========================================================================
  // Deliverable 3A: Long-session input isolation (#3494)
  // =========================================================================

  it("isolates composer typing from a 500-turn message list and reuses one persistent autosize mirror", async () => {
    const draftSignal = createComposerDraftSignal(false);
    const onMessageListRender = vi.fn();

    const FiveHundredTurnList = memo(function FiveHundredTurnList({
      turns,
      onRender,
    }: {
      turns: number;
      onRender: () => void;
    }) {
      useEffect(() => {
        onRender();
      });
      return (
        <div data-testid="mock-500-turn-list">
          {Array.from({ length: turns }, (_, idx) => (
            <div key={idx} data-turn={idx}>
              Turn {idx}
            </div>
          ))}
        </div>
      );
    });

    const EMPTY_COUNTS = {
      attachments: 0,
      knowledge: 0,
      chatHistory: 0,
      books: 0,
      reading: 0,
      notebooks: 0,
      questionBank: 0,
      persona: 0,
      memory: 0,
    };

    const noop = () => {};

    function IsolatedHarness() {
      const containerRef = useRef<HTMLDivElement | null>(null);
      const endRef = useRef<HTMLDivElement | null>(null);
      const textareaRef = useRef<HTMLTextAreaElement | null>(null);
      const stageSteps = useMemo(
        () => [
          {
            name: "writing",
            startedAt: 1700000000000,
            endedAt: 1700000001100,
            status: "done" as const,
          },
        ],
        [],
      );
      const handleInputChange = useCallback((value: string) => {
        draftSignal.set(Boolean(value.trim()));
      }, []);

      return (
        <div>
          <ChatConversationPane
            messagesContainerRef={containerRef}
            messagesEndRef={endRef}
            hasMessages
            isStreaming={false}
            isScrolledAway={false}
            returnToQuestionId={null}
            onScroll={noop}
            onClick={noop}
            onCopy={noop}
            onMouseUp={noop}
            onKeyUp={noop}
            selectedPassage={null}
            agents={[]}
            onAddPassageToChat={noop}
            onAskPassage={noop}
            onDismissPassage={noop}
            chatOutline={[]}
            onJumpToTurn={noop}
            onJumpToBottom={noop}
          >
            <FiveHundredTurnList turns={500} onRender={onMessageListRender} />
          </ChatConversationPane>
          <TurnStageBar
            steps={stageSteps}
            streaming={false}
            failed={false}
            draftSignal={draftSignal}
          />
          <ComposerInput
            textareaRef={textareaRef}
            isVisualizeMode={false}
            canSendEmpty={false}
            onSend={noop}
            onInputChange={handleInputChange}
            onPaste={noop}
            selectedCounts={EMPTY_COUNTS}
            knowledgeAvailable={false}
            personaAvailable={false}
            onSelectAttach={noop}
            onSelectNotebookPicker={noop}
            onSelectBookPicker={noop}
            onSelectHistoryPicker={noop}
            onSelectQuestionBankPicker={noop}
            onSelectPersonaPicker={noop}
            onSelectMemoryPicker={noop}
          />
        </div>
      );
    }

    const { unmount } = render(<IsolatedHarness />);
    expect(onMessageListRender).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("turn-step-checklist")).toBeInTheDocument();

    const textarea = screen.getByRole("textbox");
    // Simulate 50 continuous keystrokes + clearing back to empty + retyping
    let text = "";
    for (let i = 0; i < 50; i += 1) {
      text += String.fromCharCode(97 + (i % 26));
      fireEvent.change(textarea, { target: { value: text } });
    }

    // Message list MUST have ZERO extra re-renders while typing!
    expect(onMessageListRender).toHaveBeenCalledTimes(1);
    // Settled TurnStageBar retires as soon as draft becomes non-empty
    expect(screen.queryByTestId("turn-step-checklist")).toBeNull();
    // Persistent autosize mirror is reused (only 1 mirror node, never recreated per keystroke)
    expect(document.querySelectorAll('[data-autosize-mirror="true"]').length).toBe(1);

    // Clearing draft restores TurnStageBar and STILL causes 0 re-renders on message list
    fireEvent.change(textarea, { target: { value: "" } });
    expect(onMessageListRender).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("turn-step-checklist")).toBeInTheDocument();

    // Unmounting removes persistent autosize mirror with zero leak
    unmount();
    expect(document.querySelectorAll('[data-autosize-mirror="true"]').length).toBe(0);
  });

  it("useComposerDraftSignal only notifies subscribers on boolean transitions", () => {
    const signal = createComposerDraftSignal(false);
    const spy = vi.fn();
    const unsub = signal.subscribe(spy);
    signal.set(false);
    expect(spy).not.toHaveBeenCalled();
    signal.set(true);
    signal.set(true);
    expect(spy).toHaveBeenCalledTimes(1);
    signal.set(false);
    expect(spy).toHaveBeenCalledTimes(2);
    unsub();
  });

  // =========================================================================
  // Deliverable 3B: RagSourceFigures.tsx (#1268) & External Image Blocked
  // =========================================================================

  it("validates local verified KB figure URLs and 100% blocks external/unverified image URLs", () => {
    // Valid local verified paths
    expect(
      isVerifiedLocalFigureUrl(
        "/api/knowledge-bases/calculus/visual-assets/fig_01.png",
      ),
    ).toBe(true);
    expect(
      isVerifiedLocalFigureUrl(
        "/api/workspaces/ws_math/knowledge-bases/calc/visual-assets/asset-99.webp",
      ),
    ).toBe(true);
    expect(
      isVerifiedLocalFigureUrl(
        "/api/knowledge-bases/calc/source-page?source_path=ch1.pdf&page=12",
      ),
    ).toBe(true);
    // Real backend source_visuals.py URL with subdirectory PDF (`%2F` in source_path) & dt_workspace
    expect(
      isVerifiedLocalFigureUrl(
        "/api/knowledge-bases/MIT%E5%BE%AE%E7%A7%AF%E5%88%86/source-page?source_path=chapters%2Fch01.pdf&page=5&source_hash=deadbeef&dt_workspace=default",
      ),
    ).toBe(true);

    // External, protocol-relative, data/javascript, traversal & smuggled URLs MUST be blocked
    const forbidden = [
      "https://evil.example/tracker.png",
      "http://evil.example/a.jpg",
      "//evil.example/a.png",
      "data:image/png;base64,iVBORw0KGgo=",
      "javascript:alert(1)",
      "blob:https://evil.example/123",
      "/api/knowledge-bases/../secret/visual-assets/x.png",
      "/api/knowledge-bases/calc/visual-assets/%2e%2e/secret.png",
      "/api/knowledge-bases/calc/source-page?redirect=https://evil.example/x.png",
      "/api/knowledge-bases/calc/source-page?redirect=https%3A%2F%2Fevil.example%2Fx.png",
      "/api/knowledge-bases/calc/source-page?source_path=..%2Fsecret.pdf",
      "/api/knowledge-bases/calc/source-page?source_path=//evil.example/x.pdf",
      "/files/external/foo.png",
      "",
    ];
    for (const url of forbidden) {
      expect(isVerifiedLocalFigureUrl(url)).toBe(false);
    }

    // Markdown external image baseline remains strictly blocked
    expect(isSafeLocalImage("https://evil.example/pic.png")).toBe(false);
    expect(isSafeLocalImage("http://evil.example/pic.png")).toBe(false);
    expect(isSafeLocalImage("//evil.example/pic.png")).toBe(false);
    expect(isSafeLocalImage("https://canary.invalid/p.png")).toBe(false);
    expect(isSafeLocalImage("/api/media/fig1.png")).toBe(true);
  });

  it("renders only locally verified RagSourceFigures, blocks external URLs, and supports Escape lightbox", async () => {
    const fakeBlobUrl = "blob:http://localhost/verified-figure-1";
    const createObjectURL = vi.fn(() => fakeBlobUrl);
    const revokeObjectURL = vi.fn();
    Object.defineProperty(URL, "createObjectURL", {
      configurable: true,
      value: createObjectURL,
    });
    Object.defineProperty(URL, "revokeObjectURL", {
      configurable: true,
      value: revokeObjectURL,
    });

    const fetchedUrls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        fetchedUrls.push(String(input));
        return new Response(new Uint8Array([137, 80, 78, 71]), {
          status: 200,
          headers: { "Content-Type": "image/png" },
        });
      }),
    );

    const events = [
      {
        type: "sources",
        metadata: {
          sources: [
            {
              kb_name: "linear_algebra",
              title: "Linear Algebra Ch.3",
              caption: "Figure 3.1: Column space projection",
              page: 142,
              visual_asset_id: "fig_3_1.png",
              visual_asset_url:
                "/api/knowledge-bases/linear_algebra/visual-assets/fig_3_1.png",
              source_locator_status: "verified",
            },
            {
              kb_name: "linear_algebra",
              title: "External Malicious Figure",
              caption: "Should never load",
              visual_asset_url: "https://attacker.example/exfil.png",
            },
            {
              kb_name: "linear_algebra",
              title: "Protocol-Relative Attack",
              visual_asset_url: "//attacker.example/exfil.png",
            },
            {
              kb_name: "linear_algebra",
              title: "Unverified Asset",
              visual_asset_url:
                "/api/knowledge-bases/linear_algebra/visual-assets/unverified.png",
              source_locator_status: "unverified",
            },
          ],
        },
      },
    ];

    expect(hasCandidateRagFigures(events)).toBe(true);
    const extracted = extractVerifiedRagFigures(events);
    expect(extracted).toHaveLength(1);
    expect(extracted[0].url).toBe(
      "/api/knowledge-bases/linear_algebra/visual-assets/fig_3_1.png",
    );

    render(<RagSourceFigures events={events} />);

    await waitFor(() => {
      const img = screen.getByRole("img", {
        name: "Figure 3.1: Column space projection",
      });
      expect(img).toHaveAttribute("src", fakeBlobUrl);
    });

    // Only the verified local KB route was fetched; zero external URLs touched!
    expect(fetchedUrls).toHaveLength(1);
    expect(fetchedUrls[0]).toContain(
      "/api/knowledge-bases/linear_algebra/visual-assets/fig_3_1.png",
    );
    expect(document.body.innerHTML).not.toContain("attacker.example");
    expect(document.body.innerHTML).not.toContain("unverified.png");

    // Open lightbox and close via Escape
    const card = screen.getByRole("button", {
      name: /Figure 3\.1: Column space projection/,
    });
    fireEvent.click(card);
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("extracts backend file_name fallback for source-page subdirectory PDFs and collapses container when all figure loads fail", async () => {
    const events = [
      {
        type: "sources",
        metadata: {
          sources: [
            {
              kb_name: "physics",
              file_name: "chapters/ch01.pdf",
              page: 5,
              visual_asset_url:
                "/api/knowledge-bases/physics/source-page?source_path=chapters%2Fch01.pdf&page=5&source_hash=abc123&dt_workspace=default",
            },
          ],
        },
      },
    ];
    const extracted = extractVerifiedRagFigures(events);
    expect(extracted).toHaveLength(1);
    expect(extracted[0].title).toBe("chapters/ch01.pdf");
    expect(extracted[0].page).toBe(5);

    // If every figure returns HTTP 404, the entire RagSourceFigures wrapper collapses (no empty shell).
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("Not Found", { status: 404 })),
    );
    render(<RagSourceFigures events={events} />);
    await waitFor(() => {
      expect(
        document.querySelector('[data-rag-source-figures="true"]'),
      ).toBeNull();
    });
  });

  it("preserves safe raster MIME types (jpeg/webp/gif/avif) and rejects active or non-raster MIME types (svg+xml/text/html/missing)", async () => {
    const createdBlobs: Blob[] = [];
    let blobSeq = 0;
    const createObjectURL = vi.fn((blob: Blob) => {
      createdBlobs.push(blob);
      blobSeq += 1;
      return `blob:http://localhost/figure-${blobSeq}`;
    });
    const revokeObjectURL = vi.fn();
    Object.defineProperty(URL, "createObjectURL", {
      configurable: true,
      value: createObjectURL,
    });
    Object.defineProperty(URL, "revokeObjectURL", {
      configurable: true,
      value: revokeObjectURL,
    });

    const mimeByAsset: Record<string, string | null> = {
      "fig_jpg.jpg": "image/jpeg; charset=binary",
      "fig_webp.webp": "image/webp",
      "fig_gif.gif": "image/gif",
      "fig_avif.avif": "image/avif",
      "evil_svg.svg": "image/svg+xml",
      "evil_html.png": "text/html; charset=utf-8",
      "missing_ct.png": null,
    };

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        const match = Object.entries(mimeByAsset).find(([name]) =>
          url.includes(name),
        );
        const ct = match ? match[1] : "image/png";
        const headers = ct ? { "Content-Type": ct } : undefined;
        return new Response(new Uint8Array([1, 2, 3, 4]), {
          status: 200,
          headers,
        });
      }),
    );

    const mixedEvents = [
      {
        type: "sources",
        metadata: {
          sources: [
            {
              kb_name: "physics",
              title: "JPEG Figure",
              caption: "JPEG Figure",
              visual_asset_url: "/api/knowledge-bases/physics/visual-assets/fig_jpg.jpg",
              source_locator_status: "verified",
            },
            {
              kb_name: "physics",
              title: "WebP Figure",
              caption: "WebP Figure",
              visual_asset_url: "/api/knowledge-bases/physics/visual-assets/fig_webp.webp",
              source_locator_status: "verified",
            },
            {
              kb_name: "physics",
              title: "GIF Figure",
              caption: "GIF Figure",
              visual_asset_url: "/api/knowledge-bases/physics/visual-assets/fig_gif.gif",
              source_locator_status: "verified",
            },
            {
              kb_name: "physics",
              title: "AVIF Figure",
              caption: "AVIF Figure",
              visual_asset_url: "/api/knowledge-bases/physics/visual-assets/fig_avif.avif",
              source_locator_status: "verified",
            },
            {
              kb_name: "physics",
              title: "SVG Active Payload",
              caption: "SVG Active Payload",
              visual_asset_url: "/api/knowledge-bases/physics/visual-assets/evil_svg.svg",
              source_locator_status: "verified",
            },
            {
              kb_name: "physics",
              title: "HTML Active Payload",
              caption: "HTML Active Payload",
              visual_asset_url: "/api/knowledge-bases/physics/visual-assets/evil_html.png",
              source_locator_status: "verified",
            },
            {
              kb_name: "physics",
              title: "Missing Content-Type",
              caption: "Missing Content-Type",
              visual_asset_url: "/api/knowledge-bases/physics/visual-assets/missing_ct.png",
              source_locator_status: "verified",
            },
          ],
        },
      },
    ];

    const { unmount } = render(<RagSourceFigures events={mixedEvents} />);

    await waitFor(() => {
      expect(screen.getByRole("img", { name: "JPEG Figure" })).toBeInTheDocument();
      expect(screen.getByRole("img", { name: "WebP Figure" })).toBeInTheDocument();
      expect(screen.getByRole("img", { name: "GIF Figure" })).toBeInTheDocument();
      expect(screen.getByRole("img", { name: "AVIF Figure" })).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /SVG Active Payload/ })).toBeNull();
      expect(screen.queryByRole("button", { name: /HTML Active Payload/ })).toBeNull();
      expect(screen.queryByRole("button", { name: /Missing Content-Type/ })).toBeNull();
    });

    // Only the 4 safe raster images created Blobs, each preserving its exact raster MIME type!
    expect(createdBlobs.map((b) => b.type).sort()).toEqual([
      "image/avif",
      "image/gif",
      "image/jpeg",
      "image/webp",
    ]);
    unmount();

    // When ONLY active/non-raster MIME types are returned, zero Blobs are created and wrapper collapses
    createdBlobs.length = 0;
    createObjectURL.mockClear();
    render(
      <RagSourceFigures
        events={[
          {
            type: "sources",
            metadata: {
              sources: [
                {
                  kb_name: "physics",
                  title: "Only SVG",
                  visual_asset_url:
                    "/api/knowledge-bases/physics/visual-assets/evil_svg.svg",
                  source_locator_status: "verified",
                },
                {
                  kb_name: "physics",
                  title: "Only HTML",
                  visual_asset_url:
                    "/api/knowledge-bases/physics/visual-assets/evil_html.png",
                  source_locator_status: "verified",
                },
              ],
            },
          },
        ]}
      />,
    );
    await waitFor(() => {
      expect(
        document.querySelector('[data-rag-source-figures="true"]'),
      ).toBeNull();
    });
    expect(createObjectURL).not.toHaveBeenCalled();
  });

  it("preserves \\(...\\) and \\[...\\] LaTeX math detection in ComposerInput without $ delimiter", async () => {
    const textareaRef = React.createRef<HTMLTextAreaElement>();
    const noop = () => {};
    render(
      <ComposerInput
        textareaRef={textareaRef}
        isVisualizeMode={false}
        canSendEmpty={false}
        onSend={noop}
        onInputChange={noop}
        onPaste={noop}
        selectedCounts={{
          attachments: 0,
          knowledge: 0,
          chatHistory: 0,
          books: 0,
          reading: 0,
          notebooks: 0,
          questionBank: 0,
          persona: 0,
          memory: 0,
        }}
        knowledgeAvailable={false}
        personaAvailable={false}
        onSelectAttach={noop}
        onSelectNotebookPicker={noop}
        onSelectBookPicker={noop}
        onSelectHistoryPicker={noop}
        onSelectQuestionBankPicker={noop}
        onSelectPersonaPicker={noop}
        onSelectMemoryPicker={noop}
      />,
    );
    const ta = screen.getByRole("textbox");
    fireEvent.change(ta, { target: { value: "Solve \\(x^2 + 1 = 0\\)" } });
    // Inline math preview renders for \(...\) without requiring `$`
    await waitFor(() => {
      expect(
        document.querySelector('[data-testid="composer-math-preview"], .katex'),
      ).toBeTruthy();
    });
  });

  // =========================================================================
  // Deliverable 2: NetworkSettingsSection SSRF Fake-IP & LAN Whitelist UI
  // =========================================================================

  it("renders SSRF Fake-IP toggle, LAN whitelist, and metadata hard-block notice inside NetworkSettingsSection", async () => {
    const savedBodies: Array<Record<string, unknown>> = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.includes("/api/settings/network") && init?.method === "PUT") {
          const parsed = JSON.parse(String(init.body || "{}")) as Record<
            string,
            unknown
          >;
          savedBodies.push(parsed);
          return new Response(
            JSON.stringify({
              settings: {
                backend_port: 8001,
                frontend_port: 3782,
                public_api_base: "",
                cors_origins: [],
                ssrf_allow_proxy_fake_ip: parsed.ssrf_allow_proxy_fake_ip,
                ssrf_lan_whitelist: parsed.ssrf_lan_whitelist,
              },
              effective: {
                backend_url: "http://localhost:8001",
                frontend_url: "http://localhost:3782",
                browser_api_base: "http://localhost:8001",
                api_base_source: "default_backend_url",
                cors_mode: "permissive",
                cors_origins: [],
                allow_remote_http_origins: true,
                ssrf_allow_proxy_fake_ip: parsed.ssrf_allow_proxy_fake_ip,
                ssrf_lan_whitelist: parsed.ssrf_lan_whitelist,
              },
              auth: {
                enabled: false,
                cookie_secure: false,
                cookie_samesite: "lax",
                cross_site_cookie_ready: false,
              },
              restart_required: true,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        return new Response(
          JSON.stringify({
            settings: {
              backend_port: 8001,
              frontend_port: 3782,
              public_api_base: "",
              cors_origins: [],
              ssrf_allow_proxy_fake_ip: false,
              ssrf_lan_whitelist: [],
            },
            effective: {
              backend_url: "http://localhost:8001",
              frontend_url: "http://localhost:3782",
              browser_api_base: "http://localhost:8001",
              api_base_source: "default_backend_url",
              cors_mode: "permissive",
              cors_origins: [],
              allow_remote_http_origins: true,
              ssrf_allow_proxy_fake_ip: false,
              ssrf_lan_whitelist: [],
            },
            auth: {
              enabled: false,
              cookie_secure: false,
              cookie_samesite: "lax",
              cross_site_cookie_ready: false,
            },
            restart_required: true,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }),
    );

    render(<NetworkSettingsPage />);

    const fakeIpSwitch = await screen.findByRole("switch", {
      name: /198\.18\.0\.0\/15/,
    });
    expect(fakeIpSwitch).not.toBeChecked();
    expect(screen.queryByTestId("network-apply")).toBeNull();
    expect(screen.getByText(/169\.254\.0\.0\/16/)).toBeInTheDocument();
    expect(screen.getByText(/fd00:ec2::254/)).toBeInTheDocument();
    expect(screen.getByText(/100\.100\.100\.200/)).toBeInTheDocument();

    fireEvent.click(fakeIpSwitch);
    const whitelistInput = screen.getByLabelText(/LAN self-hosted service whitelist/i);
    fireEvent.change(whitelistInput, {
      target: { value: "192.168.1.0/24\n10.0.0.5" },
    });

    await waitFor(() => {
      expect(registeredExtensions.get("network")?.dirty).toBe(true);
    });

    await act(async () => {
      await registeredExtensions.get("network")?.save();
    });

    expect(savedBodies).toHaveLength(1);
    expect(savedBodies[0].ssrf_allow_proxy_fake_ip).toBe(true);
    expect(savedBodies[0].ssrf_lan_whitelist).toEqual([
      "192.168.1.0/24",
      "10.0.0.5",
    ]);
    await waitFor(() => expect(registeredExtensions.get("network")?.dirty).toBe(false));
    fireEvent.click(fakeIpSwitch);
    fireEvent.change(whitelistInput, { target: { value: "" } });
    await waitFor(() => expect(registeredExtensions.get("network")?.dirty).toBe(true));
    expect(savedBodies).toHaveLength(1);
    // A toolbar click and a simultaneous keyboard save share a single write.
    await act(async () => {
      const network = registeredExtensions.get("network")!;
      await Promise.all([network.save(), network.save()]);
    });
    expect(savedBodies).toHaveLength(2);
    expect(savedBodies[1]).toMatchObject({
      ssrf_allow_proxy_fake_ip: false,
      ssrf_lan_whitelist: [],
    });
    expect(screen.queryByTestId("network-apply")).toBeNull();
    expect(registeredExtensions.get("network")?.dirty).toBe(false);
  });

  // =========================================================================
  // Deliverable 4B: CreateKbModal does NOT preload retriever config on open
  // =========================================================================

  it("defers getNativePipelineConfig until Advanced retrieval engine section is opened in CreateKbModal", async () => {
    render(
      <CreateKbModal
        isOpen
        onClose={vi.fn()}
        onCreate={vi.fn(async () => {})}
        onConnectLinkedFolder={vi.fn(async () => {})}
        onConnectObsidian={vi.fn(async () => {})}
        uploadPolicy={{
          extensions: [".pdf", ".md", ".txt"],
          accept: ".pdf,.md,.txt",
          max_file_size_bytes: 50 * 1024 * 1024,
        }}
        providers={[
          {
            id: "native",
            name: "Native Hybrid",
            description: "Local hybrid search",
            configured: true,
            requires_api_key: false,
            modes: ["hybrid", "vector"],
            default_mode: "hybrid",
            linkable: true,
          },
        ]}
      />,
    );

    // Wait a tick and verify ZERO calls to getNativePipelineConfig on modal open
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 30));
    });
    expect(getNativePipelineConfigMock).not.toHaveBeenCalled();

    // Expanding the Advanced Retrieval Engine <details> triggers lazy fetch
    const summary = screen.getByText(/Advanced: Retrieval engine/i);
    const details = summary.closest("details") as HTMLDetailsElement;
    expect(details).toBeTruthy();
    details.open = true;
    fireEvent(details, new Event("toggle"));

    await waitFor(() => {
      expect(getNativePipelineConfigMock).toHaveBeenCalledTimes(1);
    });
  });

  // Sanity test for useAutoSizedTextarea direct hook behavior
  it("useAutoSizedTextarea updates height only when changed and cleans up mirror", () => {
    function Demo() {
      const ref = useRef<HTMLTextAreaElement | null>(null);
      const [val, setVal] = useState("");
      useAutoSizedTextarea(ref, val, { min: 28, max: 200 });
      return (
        <textarea
          ref={ref}
          data-testid="demo-ta"
          value={val}
          onChange={(e) => setVal(e.target.value)}
        />
      );
    }
    const { unmount } = render(<Demo />);
    const ta = screen.getByTestId("demo-ta");
    fireEvent.change(ta, { target: { value: "hello world" } });
    fireEvent.change(ta, { target: { value: "hello world again" } });
    expect(document.querySelectorAll('[data-autosize-mirror="true"]').length).toBe(1);
    unmount();
    expect(document.querySelectorAll('[data-autosize-mirror="true"]').length).toBe(0);
  });
});
