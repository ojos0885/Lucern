import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const engineApiMocks = vi.hoisted(() => ({
  getLlamaIndexConfig: vi.fn(),
  updateLlamaIndexConfig: vi.fn(),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string) => key,
    i18n: { language: "en" },
  }),
}));

vi.mock("@/features/knowledge/api/engines", () => ({
  getLlamaIndexConfig: engineApiMocks.getLlamaIndexConfig,
  updateLlamaIndexConfig: engineApiMocks.updateLlamaIndexConfig,
  getNativePipelineConfig: engineApiMocks.getLlamaIndexConfig,
  updateNativePipelineConfig: engineApiMocks.updateLlamaIndexConfig,
  getEngineModelOptions: vi.fn(),
  getEnginePreflight: vi.fn(),
  setEngineActiveModel: vi.fn(),
}));

import { LlamaIndexForm } from "@/features/knowledge/components/engines/EngineDetail";

describe("R82 RAG Tier 2 — Cloud Rerank API & Visual-on-Hit UI", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("applies cloud rerank preset, saves write-only API key, and updates visual_on_hit mode", async () => {
    engineApiMocks.getLlamaIndexConfig.mockResolvedValueOnce({
      version: 1,
      retrieval_profile: "hybrid",
      top_k: 5,
      vector_top_k_multiplier: 2,
      bm25_top_k_multiplier: 2,
      reranker_model: "",
      reranker_api_url: "",
      reranker_api_key_set: false,
      rerank_top_k: 50,
      visual_on_hit: "auto",
      vector_index_type: "flat",
      hnsw_m: 32,
      hnsw_ef_construction: 200,
      hnsw_ef_search: 64,
      chunk_size: 512,
      chunk_overlap: 50,
      image_description_concurrency: 4,
      image_description_timeout_seconds: 60,
    });

    engineApiMocks.updateLlamaIndexConfig.mockResolvedValueOnce({
      version: 1,
      retrieval_profile: "hybrid",
      top_k: 5,
      vector_top_k_multiplier: 2,
      bm25_top_k_multiplier: 2,
      reranker_model: "BAAI/bge-reranker-v2-m3",
      reranker_api_url: "https://api.siliconflow.cn/v1/rerank",
      reranker_api_key_set: true,
      rerank_top_k: 50,
      visual_on_hit: "always",
      vector_index_type: "flat",
      hnsw_m: 32,
      hnsw_ef_construction: 200,
      hnsw_ef_search: 64,
      chunk_size: 512,
      chunk_overlap: 50,
      image_description_concurrency: 4,
      image_description_timeout_seconds: 60,
    });

    const onChanged = vi.fn();
    render(<LlamaIndexForm onChanged={onChanged} onError={vi.fn()} />);

    fireEvent.click(await screen.findByTestId("llamaindex-rerank-preset-siliconflow"));
    const urlInput = screen.getByTestId("llamaindex-reranker-api-url") as HTMLInputElement;
    expect(urlInput.value).toBe("https://api.siliconflow.cn/v1/rerank");

    fireEvent.change(screen.getByTestId("llamaindex-reranker-api-key"), {
      target: { value: "sk-sf-live-123" },
    });
    fireEvent.click(screen.getByTestId("llamaindex-visual-on-hit-always"));

    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() => {
      expect(engineApiMocks.updateLlamaIndexConfig).toHaveBeenCalledWith(
        expect.objectContaining({
          reranker_model: "BAAI/bge-reranker-v2-m3",
          reranker_api_url: "https://api.siliconflow.cn/v1/rerank",
          reranker_api_key: "sk-sf-live-123",
          visual_on_hit: "always",
        }),
      );
    });
    expect(await screen.findByTestId("llamaindex-reranker-api-key-saved")).toBeTruthy();
    expect((screen.getByTestId("llamaindex-reranker-api-key") as HTMLInputElement).value).toBe("");
    expect(onChanged).toHaveBeenCalledTimes(1);
  });

  it("supports explicit clearing of a saved write-only API key", async () => {
    engineApiMocks.getLlamaIndexConfig.mockResolvedValueOnce({
      version: 1,
      retrieval_profile: "hybrid",
      top_k: 5,
      vector_top_k_multiplier: 2,
      bm25_top_k_multiplier: 2,
      reranker_model: "rerank-v3.5",
      reranker_api_url: "https://api.cohere.com/v2/rerank",
      reranker_api_key_set: true,
      rerank_top_k: 50,
      visual_on_hit: "auto",
      vector_index_type: "flat",
      hnsw_m: 32,
      hnsw_ef_construction: 200,
      hnsw_ef_search: 64,
      chunk_size: 512,
      chunk_overlap: 50,
      image_description_concurrency: 4,
      image_description_timeout_seconds: 60,
    });
    engineApiMocks.updateLlamaIndexConfig.mockResolvedValueOnce({
      version: 1,
      retrieval_profile: "hybrid",
      top_k: 5,
      vector_top_k_multiplier: 2,
      bm25_top_k_multiplier: 2,
      reranker_model: "rerank-v3.5",
      reranker_api_url: "https://api.cohere.com/v2/rerank",
      reranker_api_key_set: false,
      rerank_top_k: 50,
      visual_on_hit: "auto",
      vector_index_type: "flat",
      hnsw_m: 32,
      hnsw_ef_construction: 200,
      hnsw_ef_search: 64,
      chunk_size: 512,
      chunk_overlap: 50,
      image_description_concurrency: 4,
      image_description_timeout_seconds: 60,
    });

    render(<LlamaIndexForm onChanged={vi.fn()} onError={vi.fn()} />);
    fireEvent.click(await screen.findByTestId("llamaindex-reranker-api-key-clear"));
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() => {
      expect(engineApiMocks.updateLlamaIndexConfig).toHaveBeenCalledWith(
        expect.objectContaining({
          clear_reranker_api_key: true,
        }),
      );
    });
    expect(screen.queryByTestId("llamaindex-reranker-api-key-saved")).toBeNull();
  });
});
