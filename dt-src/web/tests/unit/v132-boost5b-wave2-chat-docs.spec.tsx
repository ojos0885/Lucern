import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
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
  extractDocxXmlToMarkdown,
  NoteImportClientError,
  parseNoteImportFile,
} from "@/components/notebook/note-document-importer";
import { NoteDocumentImportModal } from "@/components/notebook/NoteDocumentImportModal";
import KbDocumentList, {
  KB_LIST_PAGE_SIZE,
} from "@/components/knowledge/KbDocumentList";
import KbDocumentsSection from "@/components/knowledge/KbDocumentsSection";
import KbFilePreview from "@/components/knowledge/KbFilePreview";
import ChatComposer from "@/components/chat/home/ChatComposer";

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
    expect(screen.getByText("lecture-001.md")).toBeTruthy();
    expect(screen.queryByText("lecture-085.md")).toBeNull();

    // Advance to page 2 -> remaining 25 items appear
    fireEvent.click(screen.getByTestId("kb-list-next-page"));
    await waitFor(() => {
      expect(screen.getByText("lecture-085.md")).toBeTruthy();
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
