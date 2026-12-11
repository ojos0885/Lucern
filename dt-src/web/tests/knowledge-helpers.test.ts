import test from "node:test";
import assert from "node:assert/strict";

import {
  DEFAULT_PROVIDER,
  getFileExtension,
  isMarginNoteKb,
  kbCanReindex,
  kbDetailSections,
  kbProvider,
  providerUsesEmbeddingMetadata,
  resolveDocReadinessState,
  resolveKnowledgeIndexFailure,
  taskFailureMessage,
  uploadPolicyForProvider,
  validateFiles,
  providerConnectionStatus,
  type KnowledgeBase,
} from "../lib/knowledge-helpers";

test("knowledge upload extension matching supports compound Docling suffixes", () => {
  const allowed = [".gz", ".tar.gz", ".xml", ".dclg.xml"];
  assert.equal(getFileExtension("BOOK.TAR.GZ", allowed), ".tar.gz");
  assert.equal(getFileExtension("document.DCLG.XML", allowed), ".dclg.xml");
  assert.equal(getFileExtension("plain.XML", allowed), ".xml");
});

test("PageIndex providers do not expose embedding metadata", () => {
  assert.equal(DEFAULT_PROVIDER, "native");
  assert.equal(providerUsesEmbeddingMetadata("pageindex"), false);
  assert.equal(providerUsesEmbeddingMetadata("pageindex-oss"), false);
  assert.equal(providerUsesEmbeddingMetadata("native"), true);
  assert.equal(providerUsesEmbeddingMetadata("llamaindex"), true);
  assert.equal(providerUsesEmbeddingMetadata("graphrag"), true);
});

test("kbProvider normalizes default and legacy llamaindex to native", () => {
  assert.equal(kbProvider({ name: "plain" }), "native");
  assert.equal(kbProvider({ name: "legacy", statistics: { rag_provider: "llamaindex" } }), "native");
  assert.equal(kbProvider({ name: "native-kb", metadata: { rag_provider: "native" } }), "native");
  assert.equal(kbProvider({ name: "tree", metadata: { rag_provider: "pageindex-oss" } }), "pageindex-oss");
});

test("resolveDocReadinessState distinguishes full_text_ready, smart_toc_ready, scan_unindexed, indexing, and error", () => {
  assert.equal(
    resolveDocReadinessState({ name: "full", status: "ready", metadata: { readiness_state: "full_text_ready" } }),
    "full_text_ready",
  );
  assert.equal(
    resolveDocReadinessState({ name: "toc", status: "ready", metadata: { readiness_state: "smart_toc_ready" } }),
    "smart_toc_ready",
  );
  assert.equal(
    resolveDocReadinessState({ name: "scan", status: "ready", metadata: { searchable_text_ratio: 0.01, outline_count: 0 } }),
    "scan_unindexed",
  );
  assert.equal(
    resolveDocReadinessState({ name: "scan-toc", status: "ready", metadata: { searchable_text_ratio: 0.01, outline_count: 12 } }),
    "smart_toc_ready",
  );
  assert.equal(
    resolveDocReadinessState({ name: "busy", status: "processing", progress: { stage: "processing_documents" } }),
    "indexing",
  );
  assert.equal(
    resolveDocReadinessState({ name: "broken", status: "error" }),
    "error",
  );
});

test("PageIndex OSS upload policy accepts PDF only", () => {
  const base = {
    extensions: [".pdf", ".pptx", ".txt"],
    accept: ".pdf,.pptx,.txt",
    max_file_size_bytes: 100,
  };
  assert.deepEqual(uploadPolicyForProvider(base, "pageindex-oss"), {
    extensions: [".pdf"],
    accept: ".pdf",
    max_file_size_bytes: 100,
    allow_any_extension: false,
  });
  assert.equal(uploadPolicyForProvider(base, "llamaindex"), base);
});

test("unbounded parser policy delegates unknown extensions", () => {
  const custom = new File(["payload"], "document.vendor-format");
  const result = validateFiles(
    [custom],
    {
      extensions: [],
      accept: "",
      max_file_size_bytes: 100,
      allow_any_extension: true,
    },
    ((key: string) => key) as never,
  );

  assert.deepEqual(result.validFiles, [custom]);
  assert.equal(result.invalidFiles.length, 0);
});

function kb(overrides: Partial<KnowledgeBase>): KnowledgeBase {
  return {
    name: "kb",
    status: "ready",
    statistics: { raw_documents: 1 },
    ...overrides,
  };
}

test("kbCanReindex allows failed knowledge bases with source files", () => {
  assert.equal(
    kbCanReindex(
      kb({
        status: "error",
        statistics: { raw_documents: 1, active_match: true },
      }),
    ),
    true,
  );
});

test("kbCanReindex keeps empty failed knowledge bases disabled", () => {
  assert.equal(
    kbCanReindex(
      kb({
        status: "error",
        statistics: { raw_documents: 0, active_match: false },
      }),
    ),
    false,
  );
});

test("kbCanReindex supports recovery and changing a healthy KB's model", () => {
  assert.equal(
    kbCanReindex(kb({ statistics: { raw_documents: 1, needs_reindex: true } })),
    true,
  );
  assert.equal(
    kbCanReindex(kb({ statistics: { raw_documents: 1, active_match: false } })),
    true,
  );
  assert.equal(
    kbCanReindex(kb({ statistics: { raw_documents: 1, active_match: true } })),
    true,
  );
});

test("resolveKnowledgeIndexFailure preserves actionable backend metadata", () => {
  assert.deepEqual(
    resolveKnowledgeIndexFailure(
      kb({
        status: "error",
        progress: {
          stage: "error",
          error: "Choose a chat model that supports structured output.",
          error_code: "graphrag_model_incompatible",
          retryable: false,
        },
      }),
    ),
    {
      code: "graphrag_model_incompatible",
      message: "Choose a chat model that supports structured output.",
      retryable: false,
      requiresModelChange: true,
      settingsHref: "/settings#models",
    },
  );
});

test("resolveKnowledgeIndexFailure distinguishes configuration from transient failures", () => {
  const authentication = resolveKnowledgeIndexFailure(
    kb({
      status: "error",
      progress: {
        stage: "error",
        error_code: "graphrag_model_authentication_failed",
        retryable: false,
      },
    }),
  );
  const rateLimit = resolveKnowledgeIndexFailure(
    kb({
      status: "error",
      progress: {
        stage: "error",
        error_code: "graphrag_model_rate_limited",
        retryable: true,
      },
    }),
  );

  assert.equal(authentication?.requiresModelChange, true);
  assert.equal(authentication?.settingsHref, "/settings#models");
  assert.equal(rateLimit?.requiresModelChange, false);
  assert.equal(rateLimit?.settingsHref, undefined);
  assert.equal(rateLimit?.retryable, true);
});

test("resolveKnowledgeIndexFailure routes embedding configuration failures to embedding settings", () => {
  const endpointFailure = resolveKnowledgeIndexFailure(
    kb({
      status: "error",
      progress: {
        stage: "error",
        error_code: "graphrag_embedding_endpoint_failed",
        retryable: false,
      },
    }),
  );

  assert.equal(endpointFailure?.requiresModelChange, true);
  assert.equal(endpointFailure?.settingsHref, "/settings#embedding");
});

test("taskFailureMessage keeps trace details out of the primary error", () => {
  assert.equal(
    taskFailureMessage({
      detail: "GraphRAG preflight failed.",
      details: "Traceback: sensitive internal diagnostics",
    }),
    "GraphRAG preflight failed.",
  );
});

test("engine status follows the credential and install state", () => {
  // IMA holds one account credential pair, like PageIndex.
  assert.equal(
    providerConnectionStatus({
      id: "ima",
      configured: false,
      requires_api_key: true,
    }),
    "needs_key",
  );
  assert.equal(
    providerConnectionStatus({
      id: "ima",
      configured: true,
      requires_api_key: true,
    }),
    "ready",
  );
  assert.equal(
    providerConnectionStatus({ id: "llamaindex", configured: true }),
    "ready",
  );
  assert.equal(
    providerConnectionStatus({
      id: "pageindex",
      configured: false,
      requires_api_key: true,
    }),
    "needs_key",
  );
  assert.equal(
    providerConnectionStatus({ id: "graphrag", configured: false }),
    "unavailable",
  );
  assert.equal(
    providerConnectionStatus({
      id: "lightrag-server",
      configured: true,
      setup_required: true,
    }),
    "needs_setup",
  );
});

test("an archived MarginNote library keeps its settings", () => {
  // It owns no raw documents and builds no index, so those three sections
  // would render empty against it; what it does have is the devices that
  // push objects into it.
  const marginNote: KnowledgeBase = {
    name: "MN4",
    metadata: { type: "marginnote4", db_path: "/data/mn4/MN4.db" },
  };
  assert.deepEqual(kbDetailSections(marginNote), ["settings"]);
  assert.equal(isMarginNoteKb(marginNote), true);
  assert.equal(kbProvider(marginNote), "marginnote4");
});

test("an ordinary knowledge base has no devices section", () => {
  const indexed: KnowledgeBase = {
    name: "Papers",
    statistics: { rag_provider: "llamaindex" },
  };
  assert.deepEqual(kbDetailSections(indexed), [
    "files",
    "add",
    "folders",
    "github",
    "web",
    "versions",
    "settings",
  ]);
  assert.equal(isMarginNoteKb(indexed), false);
});

test("connected knowledge bases do not expose local source-folder controls", () => {
  assert.deepEqual(
    kbDetailSections({
      name: "Obsidian",
      metadata: { type: "obsidian", vault_path: "/notes" },
    }),
    ["files", "add", "github", "web", "versions", "settings"],
  );
});
