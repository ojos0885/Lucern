import React from "react";
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { MessageSquare } from "lucide-react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import appEn from "@/locales/en/app.json";
import appZh from "@/locales/zh/app.json";
import {
  CHAT_ATTACHMENT_ACCEPT,
  filesToPendingAttachmentsOrdered,
  isEpubFile,
  makeQuoteReplyAttachment,
  selectAttachmentFiles,
  toOutgoingAttachment,
} from "@/features/chat/controllers/pending-attachments";
import {
  escapeCurrencyDollarsForMath,
  hasExplicitUserLatex,
  shouldRenderUserMath,
  writeUserMathRenderPreference,
} from "@/features/chat/messages/user-math-pref";
import { QuotedPassage } from "@/components/chat/home/QuotedPassage";
import { ChatMessageList } from "@/features/chat/messages/ChatMessageList";
import {
  buildImportedNoteSummary,
  decodeDocxXmlBytes,
  extractDocxXmlToMarkdown,
  extractZipEntryBytes,
  NoteImportClientError,
  parseNoteImportFile,
  saveImportedNoteRecord,
} from "@/components/notebook/note-document-importer";
import { NoteDocumentImportModal } from "@/components/notebook/NoteDocumentImportModal";
import { useNotebookLibrary } from "@/components/notebook/useNotebookLibrary";
import KbDocumentList, {
  KB_LIST_PAGE_SIZE,
} from "@/components/knowledge/KbDocumentList";
import KbDocumentsSection from "@/components/knowledge/KbDocumentsSection";
import KbFilePreview from "@/components/knowledge/KbFilePreview";
import ChatComposer from "@/components/chat/home/ChatComposer";
import { extractMathExpressions } from "@/lib/math-input";

const knowledgeApiMocks = vi.hoisted(() => ({
  listKnowledgeBaseFiles: vi.fn(),
}));

vi.mock("@/features/knowledge/api/files", async (importOriginal) => {
  const actual =
    await importOriginal<typeof import("@/features/knowledge/api/files")>();
  return {
    ...actual,
    listKnowledgeBaseFiles: knowledgeApiMocks.listKnowledgeBaseFiles,
  };
});

beforeAll(async () => {
  await initI18n("en");
});

beforeEach(() => {
  window.localStorage.clear();
  writeUserMathRenderPreference(false);
  knowledgeApiMocks.listKnowledgeBaseFiles.mockReset();
});

afterEach(() => {
  cleanup();
});

describe("Boost #5B — Chat EPUB & same-name PDF ordering (#3640)", () => {
  it("accepts .epub files and preserves exact order for duplicate-name PDFs", async () => {
    expect(CHAT_ATTACHMENT_ACCEPT).toContain(".epub");
    expect(CHAT_ATTACHMENT_ACCEPT).toContain("application/epub+zip");

    const pdfFirst = new File(["FIRST_PDF_CONTENT"], "notes.pdf", {
      type: "application/pdf",
    });
    const epubBook = new File(["EPUB_BYTES"], "textbook.epub", {
      type: "application/epub+zip",
    });
    const pdfSecond = new File(["SECOND_PDF_CONTENT_LONGER"], "notes.pdf", {
      type: "application/pdf",
    });
    const badExe = new File(["MZ"], "malware.exe", {
      type: "application/octet-stream",
    });

    expect(isEpubFile(epubBook)).toBe(true);

    const { accepted, rejected } = selectAttachmentFiles(
      [pdfFirst, epubBook, badExe, pdfSecond],
      0,
      { maxFileBytes: 1024 * 1024, maxTotalBytes: 5 * 1024 * 1024 },
    );

    expect(accepted.map((f) => f.name)).toEqual([
      "notes.pdf",
      "textbook.epub",
      "notes.pdf",
    ]);
    expect(accepted[0]).toBe(pdfFirst);
    expect(accepted[2]).toBe(pdfSecond);
    expect(rejected).toEqual([{ name: "malware.exe", reason: "unsupported" }]);

    const pending = await filesToPendingAttachmentsOrdered(accepted);
    expect(pending).toHaveLength(3);
    expect(pending[0].filename).toBe("notes.pdf");
    expect(pending[1].filename).toBe("textbook.epub");
    expect(pending[1].mimeType).toBe("application/epub+zip");
    expect(pending[2].filename).toBe("notes.pdf");
    expect(pending[0].base64).not.toBe(pending[2].base64);
  });

  it("builds structured quote-reply attachments carrying source message id", () => {
    const attachment = makeQuoteReplyAttachment("Force equals mass times acceleration", {
      sourceMessageId: 108,
      sourceRole: "assistant",
    });
    expect(attachment).not.toBeNull();
    expect(attachment?.type).toBe("quote");
    expect(attachment?.filename).toBe("quote-reply-assistant-108.md");
    expect(attachment?.quoteMeta).toEqual({
      sourceMessageId: "108",
      sourceRole: "assistant",
    });

    const wire = toOutgoingAttachment(attachment!);
    expect(wire.type).toBe("quote");
    expect(wire.filename).toBe("quote-reply-assistant-108.md");
    expect(wire.base64).toBeTruthy();
  });
});

describe("Boost #5B — Chat quote-reply bar & optional user math rendering", () => {
  it("renders QuotedPassage with source label and 1-click clear", () => {
    const onRemove = vi.fn();
    render(
      <QuotedPassage
        quote="Derivative of sin(x) is cos(x)"
        sourceLabel="Replying to assistant"
        onRemove={onRemove}
      />,
    );

    expect(screen.getByTestId("quoted-passage-bar")).toBeTruthy();
    expect(screen.getByText("Replying to assistant")).toBeTruthy();
    fireEvent.click(screen.getByTestId("clear-quote-btn"));
    expect(onRemove).toHaveBeenCalledTimes(1);
  });

  it("keeps currency $ literal by default while supporting explicit LaTeX and toggle switch", () => {
    expect(hasExplicitUserLatex("This textbook costs $5-$10 at the store.")).toBe(false);
    expect(shouldRenderUserMath("This textbook costs $5-$10 at the store.", false)).toBe(false);
    expect(hasExplicitUserLatex("Compute $\\frac{1}{2} x^2$ please")).toBe(true);
    expect(hasExplicitUserLatex("Evaluate $$\\int_0^1 x\\,dx$$")).toBe(true);
    expect(escapeCurrencyDollarsForMath("Price $5-$10 vs $x^2$")).toContain("\\$5-\\$10");

    const onQuoteReply = vi.fn();
    const { unmount } = render(
      <ChatMessageList
        messages={[
          {
            id: 1,
            role: "user",
            content: "Is the price $5-$10 or $20?",
          },
          {
            id: 2,
            parentMessageId: 1,
            role: "assistant",
            content: "Here is the explanation of Bayes theorem and conditional probability.",
          },
        ]}
        isStreaming={false}
        onCopyAssistantMessage={vi.fn().mockResolvedValue(undefined)}
        onRegenerateMessage={vi.fn()}
        onQuoteReply={onQuoteReply}
      />,
    );

    // User message math toggle defaults to off (currency-safe)
    const toggle = screen.getByTestId("user-math-render-toggle");
    expect(toggle.getAttribute("role")).toBe("switch");
    expect(toggle.getAttribute("aria-checked")).toBe("false");
    expect(screen.getByText("Is the price $5-$10 or $20?")).toBeTruthy();

    // Toggling on flips aria-checked and persists preference
    fireEvent.click(toggle);
    expect(toggle.getAttribute("aria-checked")).toBe("true");
    expect(window.localStorage.getItem("lucern:chat:user-math-render")).toBe("1");

    // Clicking quote-reply on assistant message emits excerpt + source message id
    const quoteBtn = screen.getByTestId("quote-reply-btn");
    fireEvent.click(quoteBtn);
    expect(onQuoteReply).toHaveBeenCalledWith({
      quote: "Here is the explanation of Bayes theorem and conditional probability.",
      messageId: 2,
      role: "assistant",
    });
    unmount();
  });

  it("preserves draft text and quoted reply when send fails asynchronously", async () => {
    const quote = makeQuoteReplyAttachment("Important theorem", {
      sourceMessageId: 9,
      sourceRole: "assistant",
    })!;
    const onSend = vi.fn().mockRejectedValue(new Error("network offline"));
    const onRemoveAttachment = vi.fn();
    const emptyRef = { current: null };

    render(
      <ChatComposer
        composerRef={emptyRef}
        capMenuRef={emptyRef}
        capBtnRef={emptyRef}
        spaceMenuRef={emptyRef}
        spaceBtnRef={emptyRef}
        dragCounter={{ current: 0 }}
        dragging={false}
        capMenuOpen={false}
        spaceMenuOpen={false}
        hasMessages
        attachments={[quote]}
        attachmentError={null}
        activeCap={{
          value: "",
          label: "Chat",
          description: "Chat",
          icon: MessageSquare,
          allowedTools: [],
        }}
        knowledgeBases={[]}
        llmOptions={[]}
        activeLLMDefault={null}
        llmSelection={null}
        llmOptionsLoading={false}
        llmOptionsError={false}
        selectedBookReferences={[]}
        selectedNotebookRecords={[]}
        selectedHistorySessions={[]}
        selectedAgentSessions={[]}
        selectedQuestionEntries={[]}
        notebookReferenceGroups={[]}
        selectedPersona={null}
        selectedMemoryFiles={[]}
        selectedKnowledgeBases={[]}
        isStreaming={false}
        isVisualizeMode={false}
        capabilityNeedsConfig={false}
        capabilityConfigConfirmed
        onRequestConfigConfirm={vi.fn()}
        capabilities={[]}
        onSetCapMenuOpen={vi.fn()}
        onSetSpaceMenuOpen={vi.fn()}
        onToggleKB={vi.fn()}
        onSelectLLM={vi.fn()}
        onSelectNotebookPicker={vi.fn()}
        onSelectBookPicker={vi.fn()}
        onSelectHistoryPicker={vi.fn()}
        onSelectQuestionBankPicker={vi.fn()}
        onSelectPersonaPicker={vi.fn()}
        onSelectMemoryPicker={vi.fn()}
        onClearPersona={vi.fn()}
        onToggleMemoryFile={vi.fn()}
        onSend={onSend}
        onRemoveAttachment={onRemoveAttachment}
        onRemoveHistory={vi.fn()}
        onRemoveAgent={vi.fn()}
        onRemoveBookReference={vi.fn()}
        onRemoveNotebook={vi.fn()}
        onRemoveQuestion={vi.fn()}
        onDragEnter={vi.fn()}
        onDragLeave={vi.fn()}
        onDragOver={vi.fn()}
        onDrop={vi.fn()}
        onPaste={vi.fn()}
        onAddFiles={vi.fn()}
        onSelectCapability={vi.fn()}
        onCancelStreaming={vi.fn()}
      />,
    );

    const textarea = screen.getByRole("textbox") as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: "Please clarify step 2" } });
    fireEvent.keyDown(textarea, { key: "Enter", code: "Enter" });

    await waitFor(() => {
      expect(onSend).toHaveBeenCalledTimes(1);
    });
    // Draft text is restored after rejected send AND quote bar stays mounted
    await waitFor(() => {
      expect(textarea.value).toBe("Please clarify step 2");
    });
    expect(screen.getByTestId("quoted-passage-bar")).toBeTruthy();
    expect(onRemoveAttachment).not.toHaveBeenCalled();
  });
});

describe("Boost #5B — Notebook document import (.docx / .md / text-layer PDF)", () => {
  it("converts WordprocessingML XML to structured Markdown and blocks XXE", () => {
    const xml = `<?xml version="1.0" encoding="UTF-8"?>
      <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
        <w:body>
          <w:p>
            <w:pPr><w:pStyle w:val="Heading1"/></w:pPr>
            <w:r><w:t>Vector Calculus</w:t></w:r>
          </w:p>
          <w:p>
            <w:r><w:rPr><w:b/></w:rPr><w:t>Stokes Theorem</w:t></w:r>
            <w:r><w:t> relates curl to boundary circulation.</w:t></w:r>
          </w:p>
          <w:p>
            <w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr>
            <w:r><w:t>Orientable smooth surface</w:t></w:r>
          </w:p>
        </w:body>
      </w:document>`;
    const md = extractDocxXmlToMarkdown(xml);
    expect(md).toContain("# Vector Calculus");
    expect(md).toContain("**Stokes Theorem**");
    expect(md).toContain("- Orientable smooth surface");

    expect(() =>
      extractDocxXmlToMarkdown(
        '<!DOCTYPE w:document [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><w:document/>',
      ),
    ).toThrow(NoteImportClientError);
  });

  it("imports a .md file inside NoteDocumentImportModal and lets user edit before saving", async () => {
    const onImported = vi.fn().mockResolvedValue(undefined);
    const onClose = vi.fn();

    render(
      <NoteDocumentImportModal
        open
        notebooks={[{ id: "nb-1", name: "Physics Notes" }]}
        defaultNotebookId="nb-1"
        onClose={onClose}
        onImported={onImported}
      />,
    );

    const mdFile = new File(["# Electromagnetism\n\nGauss law relates flux to charge."], "em.md", {
      type: "text/markdown",
    });
    const parsedDirect = await parseNoteImportFile(mdFile);
    expect(parsedDirect.title).toBe("Electromagnetism");

    const fileInput = screen.getByTestId("note-import-file-input") as HTMLInputElement;
    fireEvent.change(fileInput, { target: { files: [mdFile] } });

    await waitFor(() => {
      expect(screen.getByTestId("note-import-title-input")).toBeTruthy();
    });

    const titleInput = screen.getByTestId("note-import-title-input") as HTMLInputElement;
    expect(titleInput.value).toBe("Electromagnetism");
    fireEvent.change(titleInput, { target: { value: "Electromagnetism (Edited)" } });

    fireEvent.click(screen.getByTestId("note-import-save-btn"));
    await waitFor(() => {
      expect(onImported).toHaveBeenCalledTimes(1);
    });
    expect(onImported).toHaveBeenCalledWith({
      notebookId: "nb-1",
      title: "Electromagnetism (Edited)",
      markdown: "# Electromagnetism\n\nGauss law relates flux to charge.",
      sourceFormat: "markdown",
      sourceFilename: "em.md",
    });
  });
});

describe("Boost #5B — Knowledge >60 item pagination & collapsible breadcrumb (#3587)", () => {
  it("paginates directory lists larger than 60 items without rendering all rows at once", async () => {
    const largeEntries = Array.from({ length: 85 }, (_, index) => ({
      name: `lecture-${String(index + 1).padStart(3, "0")}.md`,
      type: "file" as const,
      size: 1024,
      modified: 1700000000,
    }));
    knowledgeApiMocks.listKnowledgeBaseFiles.mockResolvedValue(largeEntries);

    render(
      <KbDocumentList
        kbName="big-course"
        selectedFile={null}
        onSelect={vi.fn()}
        collapsed={false}
        onToggleCollapsed={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId("kb-list-pagination")).toBeTruthy();
    });

    const tree = screen.getByTestId("kb-document-tree");
    expect(tree.querySelectorAll(":scope > li")).toHaveLength(KB_LIST_PAGE_SIZE);
    expect(tree.querySelector(":scope > li")?.textContent).toContain("lecture-001.md");
    expect(tree.textContent).not.toContain("lecture-085.md");

    // Advance to page 2 -> remaining 25 items appear
    fireEvent.click(screen.getByTestId("kb-list-next-page"));
    await waitFor(() => {
      expect(tree.querySelector(":scope > li:last-child")?.textContent).toContain("lecture-085.md");
    });
    expect(tree.querySelectorAll(":scope > li")).toHaveLength(25);
  });

  it("collapses deeply nested course paths in KbFilePreview breadcrumb and expands on click", () => {
    render(
      <KbFilePreview
        source={{
          filename: "Course101/Module02/Week03/Slides/lecture-05.md",
          url: undefined,
          size: 2048,
        }}
      />,
    );

    const breadcrumb = screen.getByTestId("kb-path-breadcrumb");
    expect(breadcrumb.textContent).toContain("Course101");
    expect(breadcrumb.textContent).toContain("lecture-05.md");
    expect(breadcrumb.textContent).not.toContain("Module02");

    fireEvent.click(screen.getByTestId("kb-breadcrumb-expand-btn"));
    expect(breadcrumb.textContent).toContain("Module02");
    expect(breadcrumb.textContent).toContain("Week03");
    expect(screen.getByTestId("kb-breadcrumb-collapse-btn")).toBeTruthy();
  });

  it("shows course .zip safe re-import overwrite switch in KbDocumentsSection", async () => {
    knowledgeApiMocks.listKnowledgeBaseFiles.mockResolvedValue([]);
    const onUpload = vi.fn().mockResolvedValue(undefined);
    const { container } = render(
      <KbDocumentsSection
        kb={{
          name: "physics-101",
          is_default: false,
          status: "ready",
          statistics: { rag_provider: "native", rag_initialized: true },
        }}
        uploadPolicy={{
          extensions: [".md", ".pdf", ".zip"],
          accept: ".md,.pdf,.zip",
          max_file_size_bytes: 50 * 1024 * 1024,
        }}
        history={[]}
        onClearHistory={vi.fn()}
        onUpload={onUpload}
      />,
    );

    const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
    expect(fileInput).not.toBeNull();
    const courseZip = new File(["PK\x03\x04"], "course-pack.zip", {
      type: "application/zip",
    });
    fireEvent.change(fileInput, { target: { files: [courseZip] } });

    const toggle = await screen.findByTestId("kb-zip-replace-toggle");
    expect(toggle.getAttribute("role")).toBe("switch");
    expect(toggle.getAttribute("aria-checked")).toBe("false");
    fireEvent.click(toggle);
    expect(toggle.getAttribute("aria-checked")).toBe("true");
  });
});

describe("Boost #5B — i18n namespace parity (wave2Docs.* & chatQuote.*)", () => {
  it("keeps 100% key and placeholder parity between English and Chinese locales", () => {
    const enRecord = appEn as Record<string, string>;
    const zhRecord = appZh as Record<string, string>;
    const ownedEn = Object.keys(enRecord).filter(
      (k) => k.startsWith("wave2Docs.") || k.startsWith("chatQuote."),
    );
    const ownedZh = Object.keys(zhRecord).filter(
      (k) => k.startsWith("wave2Docs.") || k.startsWith("chatQuote."),
    );

    expect(ownedEn.length).toBeGreaterThanOrEqual(20);
    expect(ownedEn.sort()).toEqual(ownedZh.sort());

    const placeholders = (s: string) =>
      [...s.matchAll(/\{\{(\w+)\}\}/g)].map((m) => m[1]).sort();
    for (const key of ownedEn) {
      expect(placeholders(enRecord[key])).toEqual(placeholders(zhRecord[key]));
    }
  });
});

function buildStoreOnlyZip(
  entries: Array<{ name: string; data: Uint8Array; externalAttr?: number }>,
): ArrayBuffer {
  const encoder = new TextEncoder();
  const localParts: Uint8Array[] = [];
  const centralParts: Uint8Array[] = [];
  let offset = 0;

  for (const entry of entries) {
    const nameBytes = encoder.encode(entry.name);
    const local = new Uint8Array(30 + nameBytes.length + entry.data.length);
    const lv = new DataView(local.buffer);
    lv.setUint32(0, 0x04034b50, true);
    lv.setUint16(4, 20, true);
    lv.setUint16(8, 0, true); // STORE
    lv.setUint32(18, entry.data.length, true);
    lv.setUint32(22, entry.data.length, true);
    lv.setUint16(26, nameBytes.length, true);
    local.set(nameBytes, 30);
    local.set(entry.data, 30 + nameBytes.length);
    localParts.push(local);

    const central = new Uint8Array(46 + nameBytes.length);
    const cv = new DataView(central.buffer);
    cv.setUint32(0, 0x02014b50, true);
    cv.setUint16(4, 20, true);
    cv.setUint16(6, 20, true);
    cv.setUint16(10, 0, true);
    cv.setUint32(20, entry.data.length, true);
    cv.setUint32(24, entry.data.length, true);
    cv.setUint16(28, nameBytes.length, true);
    if (entry.externalAttr !== undefined) {
      cv.setUint32(38, entry.externalAttr >>> 0, true);
    }
    cv.setUint32(42, offset, true);
    central.set(nameBytes, 46);
    centralParts.push(central);

    offset += local.length;
  }

  const cdStart = offset;
  let cdSize = 0;
  for (const part of centralParts) cdSize += part.length;

  const eocd = new Uint8Array(22);
  const ev = new DataView(eocd.buffer);
  ev.setUint32(0, 0x06054b50, true);
  ev.setUint16(8, entries.length, true);
  ev.setUint16(10, entries.length, true);
  ev.setUint32(12, cdSize, true);
  ev.setUint32(16, cdStart, true);

  const total = cdStart + cdSize + 22;
  const out = new Uint8Array(total);
  let pos = 0;
  for (const p of [...localParts, ...centralParts, eocd]) {
    out.set(p, pos);
    pos += p.length;
  }
  return out.buffer;
}

describe("Boost #5B — Hardening regressions", () => {
  it("guards currency prose ('$5 to $10', '$5 (tax-free) and $10') and mixed currency+LaTeX bubbles", () => {
    expect(escapeCurrencyDollarsForMath("Costs $5 to $10 or $12 and $15")).toBe(
      "Costs \\$5 to \\$10 or \\$12 and \\$15",
    );
    expect(
      hasExplicitUserLatex("The shirt costs $5 (tax-free) and the pants cost $10"),
    ).toBe(false);
    expect(
      shouldRenderUserMath("The shirt costs $5 (tax-free) and the pants cost $10", false),
    ).toBe(false);

    render(
      <ChatMessageList
        messages={[
          {
            id: 201,
            role: "user",
            content: "Ticket is $5 to $10, solve $$x^2 = 4$$",
          },
        ]}
        isStreaming={false}
        onCopyAssistantMessage={vi.fn().mockResolvedValue(undefined)}
        onRegenerateMessage={vi.fn()}
        onSubmitUserReply={vi.fn()}
      />,
    );
    expect(document.body.textContent).toContain("$5 to $10");
    expect(document.querySelector(".katex")).not.toBeNull();
  });

  it("scopes quote-reply selection to the clicked message and preserves messageId on context menu", () => {
    const onQuoteReply = vi.fn();
    render(
      <ChatMessageList
        messages={[
          { id: 1, role: "user", content: "Question 1", parentMessageId: null },
          { id: 10, role: "assistant", content: "First assistant answer about optics.", parentMessageId: 1 },
          { id: 2, role: "user", content: "Question 2", parentMessageId: 10 },
          { id: 20, role: "assistant", content: "Second assistant answer about thermodynamics.", parentMessageId: 2 },
        ]}
        isStreaming={false}
        onCopyAssistantMessage={vi.fn().mockResolvedValue(undefined)}
        onRegenerateMessage={vi.fn()}
        onSubmitUserReply={vi.fn()}
        onQuoteReply={onQuoteReply}
      />,
    );

    // Right-click second assistant message and click "Quote reply" -> must include messageId: 20
    const secondBubble = document.querySelector("[data-chat-message-id='20']")!;
    expect(secondBubble).not.toBeNull();
    fireEvent.contextMenu(secondBubble);
    const ctxQuoteItem = screen.getByRole("menuitem", { name: /Quote reply/i });
    fireEvent.click(ctxQuoteItem);
    expect(onQuoteReply).toHaveBeenCalledWith(
      expect.objectContaining({
        messageId: 20,
        role: "assistant",
      }),
    );

    // Selecting text inside message 10 must NOT bleed into clicking quote-reply on message 20
    onQuoteReply.mockClear();
    const firstBubble = document.querySelector("[data-chat-message-id='10']")!;
    expect(firstBubble).not.toBeNull();
    const selectionSpy = vi.spyOn(window, "getSelection").mockReturnValue({
      isCollapsed: false,
      anchorNode: firstBubble,
      focusNode: firstBubble,
      toString: () => "optics",
    } as unknown as Selection);
    try {
      const quoteButtons = screen.getAllByTestId("quote-reply-btn");
      expect(quoteButtons).toHaveLength(2);
      fireEvent.click(quoteButtons[1]);
      expect(onQuoteReply).toHaveBeenCalledWith(
        expect.objectContaining({
          messageId: 20,
          quote: expect.stringContaining("thermodynamics"),
        }),
      );
      // Clicking quote-reply on message 10 itself SHOULD capture its own selection "optics"
      onQuoteReply.mockClear();
      fireEvent.click(quoteButtons[0]);
      expect(onQuoteReply).toHaveBeenCalledWith(
        expect.objectContaining({
          messageId: 10,
          quote: "optics",
        }),
      );
    } finally {
      selectionSpy.mockRestore();
    }
  });

  it("rejects Zip Slip entries appearing after word/document.xml and extracts DOCX SDT/tables", async () => {
    const encoder = new TextEncoder();
    const evilZip = buildStoreOnlyZip([
      {
        name: "word/document.xml",
        data: encoder.encode(
          '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Hello</w:t></w:r></w:p></w:body></w:document>',
        ),
      },
      { name: "../../evil.txt", data: encoder.encode("pwned") },
    ]);
    await expect(extractZipEntryBytes(evilZip, "word/document.xml")).rejects.toMatchObject({
      code: "invalid_archive",
    });

    const sdtMd = extractDocxXmlToMarkdown(
      '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">' +
        "<w:body><w:sdt><w:sdtContent>" +
        '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Control Heading</w:t></w:r></w:p>' +
        "</w:sdtContent></w:sdt>" +
        "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>A</w:t><w:br/><w:t>B</w:t></w:r></w:p></w:tc></w:tr></w:tbl>" +
        "</w:body></w:document>",
    );
    expect(sdtMd).toContain("# Control Heading");
    expect(sdtMd).toContain("A<br>B");
  });

  it("retains NoteDocumentImportModal edits when parent re-renders with new notebooks array", async () => {
    const initialNotebooks = [
      { id: "nb-1", name: "Physics", description: "", record_count: 0, created_at: 0, updated_at: 0 },
    ];
    const { rerender } = render(
      <NoteDocumentImportModal
        open
        notebooks={initialNotebooks}
        defaultNotebookId="nb-1"
        onClose={vi.fn()}
        onImported={vi.fn()}
      />,
    );

    const fileInput = screen.getByTestId("note-import-file-input") as HTMLInputElement;
    const mdFile = new File(["# Draft Title\n\nOriginal content."], "draft.md", {
      type: "text/markdown",
    });
    fireEvent.change(fileInput, { target: { files: [mdFile] } });

    const titleInput = (await screen.findByTestId("note-import-title-input")) as HTMLInputElement;
    fireEvent.change(titleInput, { target: { value: "My Custom Edited Title" } });

    // Parent re-renders with a brand-new array reference while modal stays open
    rerender(
      <NoteDocumentImportModal
        open
        notebooks={[...initialNotebooks]}
        defaultNotebookId="nb-1"
        onClose={vi.fn()}
        onImported={vi.fn()}
      />,
    );

    expect((screen.getByTestId("note-import-title-input") as HTMLInputElement).value).toBe(
      "My Custom Edited Title",
    );
  });

  it("shows an inline alert when course .zip replace_existing upload returns HTTP 400", async () => {
    knowledgeApiMocks.listKnowledgeBaseFiles.mockResolvedValue([]);
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ detail: "Rejected archive: symlink blocked" }), {
        status: 400,
        headers: { "Content-Type": "application/json" },
      }),
    );
    try {
      const { container } = render(
        <KbDocumentsSection
          kb={{
            name: "physics-101",
            is_default: false,
            status: "ready",
            statistics: { rag_provider: "native", rag_initialized: true },
          }}
          uploadPolicy={{
            extensions: [".md", ".pdf", ".zip"],
            accept: ".md,.pdf,.zip",
            max_file_size_bytes: 50 * 1024 * 1024,
          }}
          history={[]}
          onClearHistory={vi.fn()}
          onUpload={vi.fn()}
        />,
      );

      const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
      const courseZip = new File(["PK\x03\x04"], "course-pack.zip", {
        type: "application/zip",
      });
      fireEvent.change(fileInput, { target: { files: [courseZip] } });

      const toggle = await screen.findByTestId("kb-zip-replace-toggle");
      fireEvent.click(toggle);
      fireEvent.click(screen.getByRole("button", { name: /^Upload$/i }));

      const alert = await screen.findByTestId("kb-zip-upload-error");
      expect(alert.textContent).toContain("symlink blocked");
    } finally {
      fetchSpy.mockRestore();
    }
  });

  it("refreshes KB file cache/folders and shows status feedback after replace_existing .zip upload succeeds", async () => {
    knowledgeApiMocks.listKnowledgeBaseFiles
      .mockResolvedValueOnce([])
      .mockResolvedValueOnce([
        { name: "Course101", type: "folder" },
        { name: "Course101/Chapter01/intro.md", type: "file", size: 120 },
      ]);
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          message: "Uploaded 2 files. Processing in background.",
          files: ["Course101/Chapter01/intro.md", "Course101/Chapter02/lab.md"],
          task_id: "kb_upload_1",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );
    try {
      const { container } = render(
        <KbDocumentsSection
          kb={{
            name: "physics-101",
            is_default: false,
            status: "ready",
            statistics: { rag_provider: "native", rag_initialized: true },
          }}
          uploadPolicy={{
            extensions: [".md", ".pdf", ".zip"],
            accept: ".md,.pdf,.zip",
            max_file_size_bytes: 50 * 1024 * 1024,
          }}
          history={[]}
          onClearHistory={vi.fn()}
          onUpload={vi.fn()}
        />,
      );

      const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
      const courseZip = new File(["PK\x03\x04"], "course-pack.zip", {
        type: "application/zip",
      });
      fireEvent.change(fileInput, { target: { files: [courseZip] } });

      const toggle = await screen.findByTestId("kb-zip-replace-toggle");
      fireEvent.click(toggle);
      fireEvent.click(screen.getByRole("button", { name: /^Upload$/i }));

      const statusBanner = await screen.findByTestId("kb-zip-upload-success");
      expect(statusBanner.getAttribute("role")).toBe("status");
      expect(statusBanner.textContent).toContain("2");
      expect(knowledgeApiMocks.listKnowledgeBaseFiles).toHaveBeenCalledWith(
        "physics-101",
        { force: true },
      );

      // Selecting another file immediately exposes the newly refreshed folder in the picker
      const followupMd = new File(["# Note"], "notes.md", { type: "text/markdown" });
      fireEvent.change(fileInput, { target: { files: [followupMd] } });
      expect(await screen.findByRole("option", { name: "Course101" })).toBeTruthy();
    } finally {
      fetchSpy.mockRestore();
    }
  });

  it("renders the EPUB badge cleanly on .epub attachment chips in ChatComposer", async () => {
    const emptyRef = { current: null };
    render(
      <ChatComposer
        composerRef={emptyRef}
        capMenuRef={emptyRef}
        capBtnRef={emptyRef}
        spaceMenuRef={emptyRef}
        spaceBtnRef={emptyRef}
        dragCounter={{ current: 0 }}
        dragging={false}
        capMenuOpen={false}
        spaceMenuOpen={false}
        hasMessages
        attachments={[
          {
            type: "file",
            filename: "mechanics.epub",
            mimeType: "application/epub+zip",
            base64: "UEsDBBQ=",
          },
          {
            type: "file",
            filename: "handout.pdf",
            mimeType: "application/pdf",
            base64: "JVBERi0=",
          },
        ]}
        attachmentError={null}
        activeCap={{
          value: "",
          label: "Chat",
          description: "Chat",
          icon: MessageSquare,
          allowedTools: [],
        }}
        knowledgeBases={[]}
        llmOptions={[]}
        activeLLMDefault={null}
        llmSelection={null}
        llmOptionsLoading={false}
        llmOptionsError={false}
        selectedBookReferences={[]}
        selectedNotebookRecords={[]}
        selectedHistorySessions={[]}
        selectedAgentSessions={[]}
        selectedQuestionEntries={[]}
        notebookReferenceGroups={[]}
        selectedPersona={null}
        selectedMemoryFiles={[]}
        selectedKnowledgeBases={[]}
        isStreaming={false}
        isVisualizeMode={false}
        capabilityNeedsConfig={false}
        capabilityConfigConfirmed
        onRequestConfigConfirm={vi.fn()}
        capabilities={[]}
        onSetCapMenuOpen={vi.fn()}
        onSetSpaceMenuOpen={vi.fn()}
        onToggleKB={vi.fn()}
        onSelectLLM={vi.fn()}
        onSelectNotebookPicker={vi.fn()}
        onSelectBookPicker={vi.fn()}
        onSelectHistoryPicker={vi.fn()}
        onSelectQuestionBankPicker={vi.fn()}
        onSelectPersonaPicker={vi.fn()}
        onSelectMemoryPicker={vi.fn()}
        onClearPersona={vi.fn()}
        onToggleMemoryFile={vi.fn()}
        onSend={vi.fn()}
        onRemoveAttachment={vi.fn()}
        onRemoveHistory={vi.fn()}
        onRemoveAgent={vi.fn()}
        onRemoveBookReference={vi.fn()}
        onRemoveNotebook={vi.fn()}
        onRemoveQuestion={vi.fn()}
        onDragEnter={vi.fn()}
        onDragLeave={vi.fn()}
        onDragOver={vi.fn()}
        onDrop={vi.fn()}
        onPaste={vi.fn()}
        onAddFiles={vi.fn()}
        onSelectCapability={vi.fn()}
        onCancelStreaming={vi.fn()}
      />,
    );

    expect(await screen.findByText("mechanics.epub")).toBeTruthy();
    expect(screen.getByText("EPUB")).toBeTruthy();
    expect(screen.getByRole("button", { name: "EPUB · mechanics.epub" })).toBeTruthy();
    expect(screen.getByText("handout.pdf")).toBeTruthy();
  });

  it("decodes UTF-8 BOM / UTF-16LE / UTF-16BE DOCX XML safely and blocks UTF-16 XXE and ZIP symlinks", async () => {
    const encodeUtf16 = (text: string, endian: "le" | "be", withBom = true): Uint8Array => {
      const bomLen = withBom ? 2 : 0;
      const out = new Uint8Array(bomLen + text.length * 2);
      if (withBom) {
        out[0] = endian === "le" ? 0xff : 0xfe;
        out[1] = endian === "le" ? 0xfe : 0xff;
      }
      for (let i = 0; i < text.length; i += 1) {
        const code = text.charCodeAt(i);
        const pos = bomLen + i * 2;
        if (endian === "le") {
          out[pos] = code & 0xff;
          out[pos + 1] = code >> 8;
        } else {
          out[pos] = code >> 8;
          out[pos + 1] = code & 0xff;
        }
      }
      return out;
    };

    const validXml =
      '<?xml version="1.0" encoding="utf-16"?>' +
      '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">' +
      "<w:body><w:p><w:pPr><w:pStyle w:val=\"Heading1\"/></w:pPr>" +
      "<w:r><w:t>Quantum Optics</w:t></w:r></w:p></w:body></w:document>";

    // UTF-8 BOM
    const utf8Bom = new Uint8Array([
      0xef,
      0xbb,
      0xbf,
      ...new TextEncoder().encode(validXml.replace("utf-16", "utf-8")),
    ]);
    expect(extractDocxXmlToMarkdown(decodeDocxXmlBytes(utf8Bom))).toBe("# Quantum Optics");

    // UTF-16LE with BOM via full File import
    const utf16LeDocx = buildStoreOnlyZip([
      { name: "word/document.xml", data: encodeUtf16(validXml, "le", true) },
    ]);
    const leFile = new File([utf16LeDocx], "le.docx", {
      type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    });
    const parsedLe = await parseNoteImportFile(leFile);
    expect(parsedLe.title).toBe("Quantum Optics");
    expect(parsedLe.markdown).toBe("# Quantum Optics");

    // UTF-16BE with BOM
    const utf16BeDocx = buildStoreOnlyZip([
      { name: "word/document.xml", data: encodeUtf16(validXml, "be", true) },
    ]);
    const beFile = new File([utf16BeDocx], "be.docx", {
      type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    });
    const parsedBe = await parseNoteImportFile(beFile);
    expect(parsedBe.markdown).toBe("# Quantum Optics");

    // UTF-16LE & UTF-16BE encoded XXE DTD/ENTITY payloads must be rejected!
    const xxeXml =
      '<?xml version="1.0" encoding="utf-16"?>' +
      '<!DOCTYPE w:document [<!ENTITY boom "expanded">]>' +
      '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">' +
      "<w:body><w:p><w:r><w:t>&boom;</w:t></w:r></w:p></w:body></w:document>";
    for (const endian of ["le", "be"] as const) {
      const evilBuf = buildStoreOnlyZip([
        { name: "word/document.xml", data: encodeUtf16(xxeXml, endian, true) },
      ]);
      const evilFile = new File([evilBuf], `xxe-${endian}.docx`);
      await expect(parseNoteImportFile(evilFile)).rejects.toMatchObject({
        code: "invalid_archive",
      });
    }

    // ZIP symlink entry (Unix mode 0o120777 in upper 16 bits of externalAttr) must be rejected
    const symlinkZip = buildStoreOnlyZip([
      {
        name: "word/document.xml",
        data: new TextEncoder().encode("/etc/passwd"),
        externalAttr: 0o120777 << 16,
      },
    ]);
    await expect(extractZipEntryBytes(symlinkZip, "word/document.xml")).rejects.toMatchObject({
      code: "invalid_archive",
    });

    // Multi-line bold runs (<w:br/>) style each line separately, matching backend doc_import.py
    const multiLineBoldXml =
      '<?xml version="1.0" encoding="UTF-8"?>' +
      '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">' +
      "<w:body><w:p><w:r><w:rPr><w:b/></w:rPr>" +
      "<w:t>Line One</w:t><w:br/><w:t>Line Two</w:t>" +
      "</w:r></w:p></w:body></w:document>";
    expect(extractDocxXmlToMarkdown(multiLineBoldXml)).toBe("**Line One**\n**Line Two**");
  });

  it("saveImportedNoteRecord sends deterministic local summary (no LLM stall) and returns recordId", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          success: true,
          summary: "Gauss law relates electric flux to enclosed charge.",
          record: { id: "rec-42" },
          added_to_notebooks: ["nb-1"],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );
    try {
      expect(
        buildImportedNoteSummary("# Electromagnetism\n\n- **Gauss law** relates flux.", "em"),
      ).toBe("Electromagnetism Gauss law relates flux.");

      const saved = await saveImportedNoteRecord({
        notebookId: "nb-1",
        title: "Electromagnetism",
        markdown: "# Electromagnetism\n\nGauss law relates electric flux to enclosed charge.",
        sourceFormat: "markdown",
        sourceFilename: "em.md",
      });
      expect(saved.recordId).toBe("rec-42");
      expect(fetchSpy).toHaveBeenCalledTimes(1);
      const [, init] = fetchSpy.mock.calls[0];
      const body = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
      expect(typeof body.summary).toBe("string");
      expect(String(body.summary).length).toBeGreaterThan(0);
      expect(body.summary).toContain("Gauss law");
    } finally {
      fetchSpy.mockRestore();
    }
  });

  it("escapes multi-price prose currency amounts while keeping digit-leading formulas intact", () => {
    // Prose prices separated by words, commas, or parentheses must ALL be escaped
    expect(escapeCurrencyDollarsForMath("I paid $5 for coffee and $10 for lunch")).toBe(
      "I paid \\$5 for coffee and \\$10 for lunch",
    );
    expect(
      escapeCurrencyDollarsForMath("Costs $5, $10, and $20 — solve $x^2 + 1 = 0$"),
    ).toBe("Costs \\$5, \\$10, and \\$20 — solve $x^2 + 1 = 0$");
    expect(
      escapeCurrencyDollarsForMath("It was $5.00 (down from $10.00) so solve $x^2$"),
    ).toBe("It was \\$5.00 (down from \\$10.00) so solve $x^2$");

    // Genuine inline & display formulas (including digit-leading expressions) remain untouched
    expect(
      escapeCurrencyDollarsForMath(
        "Compute $2x + 3 = 7$, $5 + 4 = 9$, $10^3$, $5 kg$, $5$, and $$1 + 2 = 3$$",
      ),
    ).toBe("Compute $2x + 3 = 7$, $5 + 4 = 9$, $10^3$, $5 kg$, $5$, and $$1 + 2 = 3$$");

    // Default currency detection stays false on multi-price prose
    expect(hasExplicitUserLatex("I paid $5 for coffee and $10 for lunch")).toBe(false);
    expect(hasExplicitUserLatex("Costs $5, $10, and $20 — solve $x^2 + 1 = 0$")).toBe(true);
  });

  it("does not leak replace_existing zip refresh or banner across KB switches mid-upload", async () => {
    let resolveUpload!: (res: Response) => void;
    const uploadPending = new Promise<Response>((resolve) => {
      resolveUpload = resolve;
    });
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockReturnValueOnce(uploadPending);
    knowledgeApiMocks.listKnowledgeBaseFiles.mockImplementation(async (name: string) =>
      name === "kb-a"
        ? [{ name: "ChA", type: "folder" }]
        : [{ name: "ChB", type: "folder" }],
    );

    const uploadPolicy = {
      extensions: [".md", ".pdf", ".zip"],
      accept: ".md,.pdf,.zip",
      max_file_size_bytes: 50 * 1024 * 1024,
    };
    const makeKb = (name: string) => ({
      name,
      is_default: false,
      status: "ready",
      statistics: { rag_provider: "native", rag_initialized: true },
    });

    try {
      const { container, rerender } = render(
        <KbDocumentsSection
          kb={makeKb("kb-a")}
          uploadPolicy={uploadPolicy}
          history={[]}
          onClearHistory={vi.fn()}
          onUpload={vi.fn().mockResolvedValue(undefined)}
        />,
      );
      const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
      const zipFile = new File([new Uint8Array([80, 75, 5, 6])], "course.zip", {
        type: "application/zip",
      });
      fireEvent.change(fileInput, { target: { files: [zipFile] } });
      await waitFor(() => {
        expect(screen.getByText("ChA")).toBeTruthy();
      });

      fireEvent.click(screen.getByTestId("kb-zip-replace-toggle"));
      fireEvent.click(screen.getByRole("button", { name: /^Upload$/i }));

      // Switch to kb-b while kb-a's upload is still in flight
      rerender(
        <KbDocumentsSection
          kb={makeKb("kb-b")}
          uploadPolicy={uploadPolicy}
          history={[]}
          onClearHistory={vi.fn()}
          onUpload={vi.fn().mockResolvedValue(undefined)}
        />,
      );
      await waitFor(() => {
        expect(screen.getByText("ChB")).toBeTruthy();
      });

      // Now complete kb-a's upload
      resolveUpload(
        new Response(
          JSON.stringify({ files: ["ChA/a.md"], task_id: "t-a" }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );
      await waitFor(() => {
        expect(knowledgeApiMocks.listKnowledgeBaseFiles).toHaveBeenCalledWith("kb-a", {
          force: true,
        });
      });

      // kb-b must NOT display kb-a's success banner or folders!
      expect(screen.queryByTestId("kb-zip-upload-success")).toBeNull();
      expect(screen.getByText("ChB")).toBeTruthy();
      expect(screen.queryByText("ChA")).toBeNull();
    } finally {
      fetchSpy.mockRestore();
    }
  });

  it("useNotebookLibrary.refreshDetail forces fresh detail fetch for the currently open notebook", async () => {
    let fetchCount = 0;
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      if (url.endsWith("/api/notebooks") || url.includes("/api/notebooks?")) {
        return new Response(
          JSON.stringify({ notebooks: [{ id: "nb-open", name: "Physics", record_count: fetchCount }] }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/api/notebooks/nb-open")) {
        fetchCount += 1;
        const records =
          fetchCount >= 2
            ? [{ id: "rec-new", title: "Imported Thermodynamics", output: "# First Law", record_type: "co_writer" }]
            : [];
        return new Response(
          JSON.stringify({ id: "nb-open", name: "Physics", records }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response("{}", { status: 404 });
    });

    try {
      const { result } = renderHook(() => useNotebookLibrary("nb-open"));
      await waitFor(() => {
        expect(result.current.selected?.id).toBe("nb-open");
      });
      expect(result.current.selected?.records).toHaveLength(0);

      // Calling refreshDetail on the ALREADY-OPEN notebook forces a fresh server fetch
      await act(async () => {
        await result.current.refreshDetail("nb-open");
      });
      await waitFor(() => {
        expect(result.current.selected?.records).toHaveLength(1);
      });
      expect(result.current.selected?.records[0]?.title).toBe("Imported Thermodynamics");
    } finally {
      fetchSpy.mockRestore();
    }
  });

  it("extractMathExpressions keeps currency ranges like $5-$10 literal while parsing real formulas", () => {
    const mixed = "请用两句话解释二次函数 $f(x)=x^2-2x+3$ 的顶点坐标，并顺便说明参考书定价 $5-$10 区间。";
    const exprs = extractMathExpressions(mixed);
    expect(exprs.map((e) => e.raw)).toEqual(["$f(x)=x^2-2x+3$"]);

    const currencyBeforeMath = "Costs $5, solve $x+1=2$ right now.";
    expect(extractMathExpressions(currencyBeforeMath).map((e) => e.raw)).toEqual(["$x+1=2$"]);

    const priceRangeOnly = "Budget is $50 to $100 or $5-$10.";
    expect(extractMathExpressions(priceRangeOnly)).toEqual([]);

    const realFractionsAndOps = "Evaluate $1/2$ and $2x + 3 = 7$ and $10^2$.";
    expect(extractMathExpressions(realFractionsAndOps).map((e) => e.raw)).toEqual([
      "$1/2$",
      "$2x + 3 = 7$",
      "$10^2$",
    ]);
  });

  it("quote-reply collapses multi-paragraph newlines into spaces so sentences never glue together", () => {
    const onQuoteReply = vi.fn();
    render(
      <ChatMessageList
        messages={[
          { id: 1, role: "user", content: "Explain vertex" },
          {
            id: 2,
            parentMessageId: 1,
            role: "assistant",
            content: "No files attached to this session.\n\nThe vertex is $(1, 2)$.",
          },
        ]}
        isStreaming={false}
        onCopyAssistantMessage={vi.fn().mockResolvedValue(undefined)}
        onRegenerateMessage={vi.fn()}
        onQuoteReply={onQuoteReply}
      />,
    );

    fireEvent.click(screen.getByTestId("quote-reply-btn"));
    expect(onQuoteReply).toHaveBeenCalledWith({
      quote: "No files attached to this session. The vertex is $(1, 2)$.",
      messageId: 2,
      role: "assistant",
    });
  });
});

