import type { components } from "./components";
export interface Paths {
  readonly "/api/knowledge-bases": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path?: never;
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "multipart/form-data": components["schemas"]["Body_create_knowledge_base_api_knowledge_bases_post"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["CreateKnowledgeBaseResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/knowledge-bases/{kb_name}": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly kb_name: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody?: never;
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": unknown;
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/knowledge-bases/{kb_name}/link-folder": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly kb_name: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["LinkFolderRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["LinkedFolderInfo"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/knowledge-bases/{kb_name}/subject": {
    readonly patch: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly kb_name: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["UpdateKbSubjectRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["UpdateKbSubjectResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/knowledge-bases/{kb_name}/web-source/{source_id}/cancel": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly kb_name: string;
          readonly source_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody?: never;
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["RemoveGithubSourceResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/knowledge-bases/{kb_name}/web-source/{source_id}/pairings": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly kb_name: string;
          readonly source_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody?: never;
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": readonly components["schemas"]["BilingualPairingInfo"][];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/knowledge-bases/{kb_name}/web-source/{source_id}/retry": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly kb_name: string;
          readonly source_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody?: never;
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["RemoveGithubSourceResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/knowledge-bases/{kb_name}/web-source/{source_id}/schedule": {
    readonly put: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly kb_name: string;
          readonly source_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["WebSourceScheduleUpdate"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["WebSourceInfo"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/knowledge-bases/connect-folder": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path?: never;
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["ConnectFolderRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ConnectLinkedFolderRouteResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/knowledge-bases/connect-obsidian": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path?: never;
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["ConnectObsidianRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ConnectObsidianVaultResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/knowledge-bases/embedding-usage": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly resource_library?: boolean;
        };
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path?: never;
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody?: never;
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["GetEmbeddingUsageResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/knowledge-bases/probe-folder": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path?: never;
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["ProbeFolderRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ProbeLinkedFolderRouteResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/knowledge-bases/rag-pipelines/{provider}/preflight": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly provider: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody?: never;
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": unknown;
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/knowledge-bases/rag-pipelines/active-model": {
    readonly put: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path?: never;
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["ActiveModelUpdate"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["SetRagActiveModelResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/knowledge-bases/rag-pipelines/llamaindex/config": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path?: never;
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody?: never;
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["GetLlamaindexPipelineConfigResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
    readonly put: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path?: never;
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["LlamaIndexConfigUpdate"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["GetLlamaindexPipelineConfigResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/knowledge-bases/rag-pipelines/llamaindex/test-rerank": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path?: never;
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["LlamaIndexRerankTestRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["TestLlamaindexRerankResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/knowledge-bases/rag-pipelines/model-options": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly kinds?: string;
        };
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path?: never;
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody?: never;
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": {
              readonly [
                key: string
              ]: components["schemas"]["GetRagModelOptionsResponseValue"];
            };
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/knowledge-bases/rag-pipelines/native/config": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path?: never;
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody?: never;
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["GetLlamaindexPipelineConfigResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
    readonly put: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path?: never;
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["LlamaIndexConfigUpdate"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["GetLlamaindexPipelineConfigResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/knowledge-bases/rag-pipelines/native/test-rerank": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path?: never;
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["LlamaIndexRerankTestRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["TestLlamaindexRerankResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/knowledge-bases/rag-providers/{provider}/mode": {
    readonly put: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly provider: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["ProviderModeUpdate"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["SetRagProviderModeResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
}
