import type { components } from "./components";
export interface Paths {
  readonly "/api/settings": {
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
            readonly "application/json": components["schemas"]["GetSettingsResponse"];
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
    readonly patch: {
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
          readonly "application/json": components["schemas"]["SettingsUpdate"];
        };
      };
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
  readonly "/api/settings/apply": {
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
      readonly requestBody?: {
        readonly content: {
          readonly "application/json":
            components["schemas"]["CatalogPayload"] | null;
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ApplyCatalogServiceResponse"];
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
  readonly "/api/settings/apply/provider": {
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
          readonly "application/json": components["schemas"]["ProviderEditPayload"];
        };
      };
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
  readonly "/api/settings/apply/registry": {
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
          readonly "application/json": components["schemas"]["RegistryEditPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ApplyRegistryEditResponse"];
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
  readonly "/api/settings/apply/service": {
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
          readonly "application/json": components["schemas"]["CatalogServicePayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ApplyCatalogServiceResponse"];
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
  readonly "/api/settings/auto-detect-key": {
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
          readonly "application/json": components["schemas"]["AutoDetectKeyPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["AutoDetectProviderForKeyResponse"];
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
  readonly "/api/settings/backup/desktop-ticket": {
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
          readonly "application/json": components["schemas"]["DesktopTicket"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": {
              readonly [key: string]: string;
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
  readonly "/api/settings/backup/download/{filename}": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly filename: string;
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
            readonly "application/zip": string;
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
  readonly "/api/settings/backup/export": {
    readonly post: {
      readonly parameters: {
        readonly query?: {
          readonly profile?: string;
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
            readonly "application/json": components["schemas"]["ExportBackupResponse"];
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
  readonly "/api/settings/backup/health-summary": {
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
            readonly "application/json": {
              readonly [key: string]: number | boolean;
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
  readonly "/api/settings/backup/list": {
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
            readonly "application/json": components["schemas"]["deeptutor__api__contracts__responses__settings__ListBackupsResponse"];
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
  readonly "/api/settings/backup/restore": {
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
          readonly "application/json": components["schemas"]["RestoreRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["RestoreBackupResponse"];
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
  readonly "/api/settings/backup/verify": {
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
          readonly "application/json": components["schemas"]["VerifyRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["VerifyBackupResponse"];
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
  readonly "/api/settings/beta-telemetry": {
    readonly delete: {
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
            readonly "application/json": components["schemas"]["DeleteBetaTelemetryResponse"];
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
  readonly "/api/settings/beta-telemetry/event": {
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
          readonly "application/json": components["schemas"]["BetaTelemetryEventPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["PostBetaTelemetryEventResponse"];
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
  readonly "/api/settings/beta-telemetry/export": {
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
            readonly "application/json": components["schemas"]["ExportBetaTelemetryHealthResponse"];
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
  readonly "/api/settings/billing": {
    readonly get: {
      readonly parameters: {
        readonly query: {
          readonly export?: boolean;
          readonly group_by?: string;
          readonly limit?: number;
          readonly material_id?: string | null;
          readonly model?: string | null;
          readonly month: string;
          readonly offset?: number;
          readonly provider_id?: string | null;
          readonly session_id?: string | null;
          readonly status?: string | null;
          readonly task_kind?: string | null;
          readonly timezone?: string;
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
            readonly "application/json": components["schemas"]["GetReportResponse"];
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
  readonly "/api/settings/billing/budget": {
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
          readonly "application/json": components["schemas"]["BudgetSave"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["PolicyResponse"];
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
  readonly "/api/settings/billing/budget-status": {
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
            readonly "application/json": components["schemas"]["BudgetResponse"];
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
  readonly "/api/settings/billing/policy": {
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
            readonly "application/json": components["schemas"]["PolicyResponse"];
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
  readonly "/api/settings/billing/prices": {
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
          readonly "application/json": components["schemas"]["PriceSave"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["PolicyResponse"];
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
  readonly "/api/settings/catalog": {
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
          readonly "application/json": components["schemas"]["CatalogPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["UpdateCatalogResponse"];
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
  readonly "/api/settings/chat-attachments": {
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
            readonly "application/json": components["schemas"]["GetChatAttachmentSettingsResponse"];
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
          readonly "application/json": components["schemas"]["ChatAttachmentSettingsUpdate"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["GetChatAttachmentSettingsResponse"];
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
  readonly "/api/settings/chat-response-timeout": {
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
          readonly "application/json": components["schemas"]["ChatResponseTimeoutUpdate"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["UpdateChatResponseTimeoutResponse"];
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
  readonly "/api/settings/default-knowledge-base": {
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
          readonly "application/json": components["schemas"]["DefaultKnowledgeBaseUpdate"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["UpdateDefaultKnowledgeBaseResponse"];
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
  readonly "/api/settings/diagnostics/bundle/export": {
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
          readonly "application/json": components["schemas"]["BundleOptions"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/zip": string;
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
  readonly "/api/settings/diagnostics/bundle/preview": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly include_beta_telemetry?: boolean;
          readonly include_logs?: boolean;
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
            readonly "application/json": components["schemas"]["BundlePreview"];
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
  readonly "/api/settings/display": {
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
            readonly "application/json": components["schemas"]["DisplaySettings"];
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
  readonly "/api/settings/document-parsing": {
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
            readonly "application/json": components["schemas"]["GetDocumentParsingSettingsResponse"];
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
          readonly "application/json": components["schemas"]["DocumentParsingUpdate"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["GetDocumentParsingSettingsResponse"];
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
  readonly "/api/settings/document-parsing/docling/test": {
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
          readonly "application/json": components["schemas"]["DoclingRemoteTest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ApplyCatalogServiceResponse"];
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
  readonly "/api/settings/document-parsing/install": {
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
          readonly "application/json": components["schemas"]["DocumentParsingInstall"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["StartDocumentParsingInstallResponse"];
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
  readonly "/api/settings/document-parsing/job/cancel": {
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
      readonly requestBody?: never;
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["StartDocumentParsingInstallResponse"];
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
  readonly "/api/settings/document-parsing/job/status": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly cursor?: number;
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
            readonly "application/json": components["schemas"]["DocumentParsingJobStatusResponse"];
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
  readonly "/api/settings/document-parsing/models/download": {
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
          readonly "application/json": components["schemas"]["DocumentParsingInstall"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["StartDocumentParsingModelDownloadResponse"];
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
  readonly "/api/settings/document-parsing/test": {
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
          readonly "application/json": components["schemas"]["DocumentParsingTest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["TestDocumentParsingResponse"];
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
  readonly "/api/settings/document-parsing/tika/test": {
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
          readonly "application/json": components["schemas"]["TikaRemoteTest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ApplyCatalogServiceResponse"];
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
  readonly "/api/settings/fetch-models": {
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
          readonly "application/json": components["schemas"]["FetchModelsPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["FetchModelsFromProviderResponse"];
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
  readonly "/api/settings/guidance-policy": {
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
            readonly "application/json": components["schemas"]["GuidancePolicySettings"];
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
          readonly "application/json": components["schemas"]["GuidancePolicyUpdateRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["GuidancePolicyUpdateResponse"];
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
  readonly "/api/settings/learning-profile": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly scope?: "account" | "workspace" | "effective";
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
            readonly "application/json": components["schemas"]["LearningProfileResponse"];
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
          readonly "application/json": components["schemas"]["LearningProfileUpdate"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["LearningProfileResponse"];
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
  readonly "/api/settings/live-provider-catalog": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly refresh?: boolean;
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
            readonly "application/json": components["schemas"]["GetLiveProviderCatalogEndpointResponse"];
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
  readonly "/api/settings/llm-options": {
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
            readonly "application/json": components["schemas"]["LLMOptionsResponse"];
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
  readonly "/api/settings/local-runtimes/probe": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly jan_url?: string;
          readonly lightweight?: boolean;
          readonly lmstudio_url?: string;
          readonly ollama_url?: string;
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
            readonly "application/json": components["schemas"]["ProbeLocalModelRuntimesResponse"];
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
  readonly "/api/settings/local-runtimes/pull": {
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
          readonly "application/json": components["schemas"]["LocalModelPullPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "text/event-stream": string;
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
  readonly "/api/settings/local-runtimes/silent-discovery": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly refresh?: boolean;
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
            readonly "application/json": components["schemas"]["SilentLocalDiscoveryResponse"];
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
  readonly "/api/settings/mineru": {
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
            readonly "application/json": components["schemas"]["GetMineruSettingsResponse"];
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
          readonly "application/json": components["schemas"]["MinerUSettingsUpdate"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["GetMineruSettingsResponse"];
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
  readonly "/api/settings/mineru/models/download": {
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
          readonly "application/json": components["schemas"]["MinerUModelDownloadPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["StartDocumentParsingModelDownloadResponse"];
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
  readonly "/api/settings/mineru/models/download/cancel": {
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
      readonly requestBody?: never;
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["StartDocumentParsingInstallResponse"];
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
  readonly "/api/settings/mineru/models/download/status": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly cursor?: number;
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
            readonly "application/json": components["schemas"]["DocumentParsingJobStatusResponse"];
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
  readonly "/api/settings/mineru/test": {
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
          readonly "application/json": components["schemas"]["MinerUSettingsUpdate"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["StartDocumentParsingInstallResponse"];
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
  readonly "/api/settings/model-capabilities": {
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
          readonly "application/json": components["schemas"]["ModelCapabilitiesQuery"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ResolveModelCapabilitiesResponse"];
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
  readonly "/api/settings/network": {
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
            readonly "application/json": components["schemas"]["GetNetworkSettingsResponse"];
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
          readonly "application/json": components["schemas"]["NetworkSettingsUpdate"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["GetNetworkSettingsResponse"];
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
  readonly "/api/settings/network/gateway": {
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
            readonly "application/json": components["schemas"]["GatewayStatusResponse"];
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
          readonly "application/json": components["schemas"]["GatewayChange"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ChangeGatewayResponse"];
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
  readonly "/api/settings/network/local-proxies": {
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
      readonly requestBody?: never;
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["DetectLocalProxiesResponse"];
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
  readonly "/api/settings/oauth/openrouter/complete": {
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
          readonly "application/json": components["schemas"]["OpenRouterOAuthCompleteRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["OpenRouterOAuthCompleteResponse"];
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
  readonly "/api/settings/oauth/openrouter/start": {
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
      readonly requestBody?: {
        readonly content: {
          readonly "application/json":
            components["schemas"]["OpenRouterOAuthStartRequest"] | null;
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["OpenRouterOAuthStartResponse"];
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
  readonly "/api/settings/oauth/openrouter/status": {
    readonly get: {
      readonly parameters: {
        readonly query: {
          readonly state: string;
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
            readonly "application/json": components["schemas"]["OpenRouterOAuthStatusResponse"];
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
  readonly "/api/settings/onboarding/readiness": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly probe_local?: boolean;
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
            readonly "application/json": components["schemas"]["OnboardingReadinessResponse"];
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
  readonly "/api/settings/onboarding/smart-paste": {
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
          readonly "application/json": components["schemas"]["SmartPasteRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["OnboardingSmartPasteResponse"];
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
  readonly "/api/settings/onboarding/translate-error": {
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
          readonly "application/json": components["schemas"]["ErrorTranslateRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["OnboardingTranslateErrorResponse"];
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
  readonly "/api/settings/onboarding/trial/activate": {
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
      readonly requestBody?: never;
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ActivateHostedTrialResponse"];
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
  readonly "/api/settings/onboarding/web-ai-bridge/stage-reply": {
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
          readonly "application/json": components["schemas"]["WebAiStageReplyRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["OnboardingWebAiStageReplyResponse"];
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
  readonly "/api/settings/page-customization": {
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
            readonly "application/json": components["schemas"]["PageCustomization"];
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
  readonly "/api/settings/provider-funds": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly connection_id?: string | null;
          readonly profile_id?: string | null;
          readonly service?: string | null;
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
            readonly "application/json": components["schemas"]["ProviderFundsView"];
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
  readonly "/api/settings/provider-funds/manual": {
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
          readonly "application/json": components["schemas"]["ManualRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ProviderFundsView"];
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
  readonly "/api/settings/provider-funds/refresh": {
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
          readonly "application/json": components["schemas"]["RefreshRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ProviderFundsView"];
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
  readonly "/api/settings/readiness": {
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
            readonly "application/json": components["schemas"]["GetSettingsReadinessResponse"];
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
  readonly "/api/settings/services/{service}/preview": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly service: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["ServicePreviewPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/x-ndjson": string;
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
  readonly "/api/settings/study-duration": {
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
            readonly "application/json": components["schemas"]["GetForecastResponse"];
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
  readonly "/api/settings/study-duration/plan": {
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
          readonly "application/json": components["schemas"]["SavePlan"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["GetForecastResponsePolicy"];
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
  readonly "/api/settings/test-provider": {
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
          readonly "application/json": components["schemas"]["ProviderProbePayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["TestProviderConnectionResponse"];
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
  readonly "/api/settings/tests/{service}/{run_id}/cancel": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly run_id: string;
          readonly service: string;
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
            readonly "application/json": components["schemas"]["ApplyCatalogServiceResponse"];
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
  readonly "/api/settings/tests/{service}/{run_id}/events": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly run_id: string;
          readonly service: string;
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
            readonly "text/event-stream": string;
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
  readonly "/api/settings/tests/{service}/start": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly service: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody?: {
        readonly content: {
          readonly "application/json":
            components["schemas"]["CatalogPayload"] | null;
        };
      };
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
  readonly "/api/settings/ui": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: never;
        readonly path?: never;
        readonly cookie?: never;
      };
      readonly requestBody?: never;
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["GetUiSettingsResponse"];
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
          readonly "application/json": components["schemas"]["UISettingsUpdate"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["UpdateUiSettingsResponse"];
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
  readonly "/api/settings/usage": {
    readonly get: {
      readonly parameters: {
        readonly query: {
          readonly timezone?: string;
          readonly year: number;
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
            readonly "application/json": components["schemas"]["UsageStatistics"];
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
  readonly "/api/settings/vault/passphrase": {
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
          readonly "application/json": components["schemas"]["VaultPassphrase"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["VaultStatus"];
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
  readonly "/api/settings/vault/reset": {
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
          readonly "application/json": components["schemas"]["VaultReset"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["VaultStatus"];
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
  readonly "/api/settings/vault/status": {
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
            readonly "application/json": components["schemas"]["VaultStatus"];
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
  readonly "/api/settings/vault/unlock": {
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
          readonly "application/json": components["schemas"]["VaultPassphrase"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["VaultStatus"];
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
  readonly "/api/settings/video-learning": {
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
            readonly "application/json": components["schemas"]["GetVideoLearningSettingsResponse"];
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
          readonly "application/json": components["schemas"]["VideoLearningSettingsRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["GetVideoLearningSettingsResponse"];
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
  readonly "/api/settings/video-learning/test-invidious": {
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
          readonly "application/json": components["schemas"]["VideoLearningSettingsRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["StartDocumentParsingInstallResponse"];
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
  readonly "/api/settings/voice-autoplay": {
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
          readonly "application/json": components["schemas"]["VoiceAutoplayUpdate"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["UpdateVoiceAutoplayResponse"];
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
  readonly "/api/settings/voice-math-speak": {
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
          readonly "application/json": components["schemas"]["VoiceMathSpeakUpdate"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["UpdateVoiceMathSpeakResponse"];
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
  readonly "/api/settings/voice/preview": {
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
          readonly "application/json": components["schemas"]["VoicePreviewPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "audio/mpeg": unknown;
            readonly "audio/wav": unknown;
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
  readonly "/api/settings/voice/voices": {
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
          readonly "application/json": components["schemas"]["VoiceDiscoveryPayload"];
        };
      };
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
  readonly "/api/settings/workspace/data/discover": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly source_workspace_id?: string;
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
            readonly "application/json": components["schemas"]["DiscoverWorkspaceDataResponse"];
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
  readonly "/api/settings/workspace/data/operations": {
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
            readonly "application/json": components["schemas"]["WorkspaceDataOperationsResponse"];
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
  readonly "/api/settings/workspace/data/operations/{operation_id}/recover": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly operation_id: string;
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
            readonly "application/json": components["schemas"]["WorkspaceDataOperationsResponseOperationsItem"];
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
  readonly "/api/settings/workspace/data/preview": {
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
          readonly "application/json": components["schemas"]["DataMigrationPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["PreviewWorkspaceDataResponse"];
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
  readonly "/api/settings/workspace/folders": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly path?: string;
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
            readonly "application/json": components["schemas"]["ListServerFoldersResponse"];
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
  readonly "/api/settings/workspace/knowledge-bases/move": {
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
          readonly "application/json": components["schemas"]["KnowledgeMovePayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["PreviewKnowledgeMoveResponse"];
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
  readonly "/api/settings/workspace/knowledge-bases/preview-move": {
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
          readonly "application/json": components["schemas"]["KnowledgeMovePayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["PreviewKnowledgeMoveResponse"];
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
  readonly "/api/settings/workspace/registrations": {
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
            readonly "application/json": components["schemas"]["deeptutor__api__contracts__responses__settings__ListWorkspacesResponse"];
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
  readonly "/api/settings/workspace/registrations/{workspace_id}/migrate": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly workspace_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["WorkspaceMigrationPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["MigrateRegisteredWorkspaceResponse"];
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
  readonly "/api/settings/workspace/resource-usage": {
    readonly get: {
      readonly parameters: {
        readonly query: {
          readonly kind: string;
          readonly resource_id: string;
          readonly skill_workspace?: string;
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
            readonly "application/json": components["schemas"]["WorkspaceResourceUsageResponse"];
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
  readonly "/api/settings/workspace/resources": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly workspace_id?: string;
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
            readonly "application/json": components["schemas"]["WorkspaceResourceCatalogResponse"];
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
  readonly "/api/system/doctor/self-heal": {
    readonly post: {
      readonly parameters: {
        readonly query?: {
          readonly apply_safe_heal?: boolean;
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
            readonly "application/json": components["schemas"]["PostDoctorSelfHealResponse"];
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
  readonly "/api/system/hardware": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly refresh?: boolean;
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
            readonly "application/json": components["schemas"]["GetHardwareSnapshotResponse"];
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
  readonly "/api/system/memory": {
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
            readonly "application/json": components["schemas"]["GetMemoryUsageResponse"];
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
  readonly "/api/system/model-profile-registry": {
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
            readonly "application/json": components["schemas"]["GetLocalModelRegistryResponse"];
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
  readonly "/api/system/model-recommendations": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly api_cost_tier?: "unspecified" | "free" | "value" | "quality";
          readonly preference?: "balanced" | "speed" | "quality";
          readonly refresh?: boolean;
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
            readonly "application/json": components["schemas"]["GetLocalModelRecommendationsResponse"];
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
  readonly "/api/system/parser-plugins": {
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
            readonly "application/json": components["schemas"]["GetParserPluginsResponse"];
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
  readonly "/api/system/runtime": {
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
            readonly "application/json": components["schemas"]["RuntimeStatus"];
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
  readonly "/api/system/status": {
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
            readonly "application/json": components["schemas"]["GetSystemStatusResponse"];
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
  readonly "/api/system/test/embeddings": {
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
      readonly requestBody?: never;
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["TestResponse"];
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
  readonly "/api/system/test/llm": {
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
      readonly requestBody?: never;
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["TestResponse"];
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
  readonly "/api/system/test/search": {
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
      readonly requestBody?: never;
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["TestResponse"];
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
  readonly "/api/system/update": {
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
            readonly "application/json": components["schemas"]["GetUpdateStatusResponse"];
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
          readonly "application/json": components["schemas"]["ManagedUpdateRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 202: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": {
              readonly [key: string]: unknown;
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
  readonly "/api/system/update/check": {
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
      readonly requestBody?: never;
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["GetUpdateStatusResponse"];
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
  readonly "/api/system/update/job": {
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
            readonly "application/json":
              components["schemas"]["GetUpdateJobResponseOption1"] | null;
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
  readonly "/api/system/update/settings": {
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
          readonly "application/json": components["schemas"]["UpdateSettingsRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["GetUpdateStatusResponse"];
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
