import type { components } from "./components";
export interface Paths {
  readonly "/api/practice/closed-book/retests": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly include_upcoming?: boolean;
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
            readonly "application/json": components["schemas"]["GetClosedBookRetestsResponse"];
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
  readonly "/api/practice/closed-book/submit": {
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
          readonly "application/json": components["schemas"]["ClosedBookSubmitRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["PostSubmitClosedBookResponse"];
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
  readonly "/api/practice/materials/{material_id}/study-target": {
    readonly put: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly material_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["MaterialStudyTarget"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["SetMaterialTargetResponse"];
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
  readonly "/api/question-notebook/categories": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly course_id?: string;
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
            readonly "application/json": readonly components["schemas"]["CategoryItem"][];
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
          readonly "application/json": components["schemas"]["CategoryCreateRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 201: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["CategoryItem"];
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
  readonly "/api/question-notebook/categories/{category_id}": {
    readonly delete: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly category_id: number;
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
            readonly "application/json": components["schemas"]["deeptutor__api__contracts__responses__practice__DeleteEntryResponse"];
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
        readonly path: {
          readonly category_id: number;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["CategoryRenameRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["RenameCategoryResponse"];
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
  readonly "/api/question-notebook/entries": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly assessment_type?: string;
          readonly bookmarked?: boolean | null;
          readonly category_id?: number | null;
          readonly course_id?: string;
          readonly grade_band?: string;
          readonly is_correct?: boolean | null;
          readonly knowledge_point_id?: string;
          readonly limit?: number;
          readonly mastery_path_id?: string;
          readonly material_id?: string;
          readonly mistakes_only?: boolean;
          readonly module_id?: string;
          readonly offset?: number;
          readonly resolved?: boolean | null;
          readonly result?: string;
          readonly score_trend?: string;
          readonly search?: string;
          readonly section_id?: string;
          readonly sort?: string;
          readonly source?:
            | (
                | "deep_question"
                | "mastery_path"
                | "immersive_reading"
                | "book"
                | "partner_chat"
                | "import"
              )
            | "";
          readonly subject_id?: string;
          /** @description Only entries filed under no category — the triage inbox. Ignored when category_id is set. */
          readonly uncategorized?: boolean;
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
            readonly "application/json": components["schemas"]["NotebookEntryListResponse"];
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
  readonly "/api/question-notebook/entries/{entry_id}/categories": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["CategoryAddRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["AddEntryToCategoryResponse"];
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
  readonly "/api/question-notebook/entries/{entry_id}/categories/{category_id}": {
    readonly delete: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly category_id: number;
          readonly entry_id: number;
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
            readonly "application/json": components["schemas"]["RemoveEntryFromCategoryResponse"];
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
  readonly "/api/question-notebook/entries/{entry_id}/triage": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["MistakeTriageUpsertRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["MistakeTriageUpsertResponse"];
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
  readonly "/api/question-notebook/entries/categories/bulk": {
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
          readonly "application/json": components["schemas"]["BulkCategoryRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["BulkLinkEntriesResponse"];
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
  readonly "/api/question-notebook/entries/lookup/by-question": {
    readonly get: {
      readonly parameters: {
        readonly query: {
          /** @description Return 204 No Content instead of 404 when the entry is absent — used by the quiz viewer to probe not-yet-saved questions without logging noisy 404s. */
          readonly missing_ok?: boolean;
          readonly origin_ref?: string;
          readonly origin_type?:
            "conversation" | "external_import" | "document_analysis";
          readonly question_id: string;
          readonly session_id?: string;
          readonly turn_id?: string | null;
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
            readonly "application/json": components["schemas"]["LookupEntryResponse"];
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
  readonly "/api/question-notebook/materials": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly course_id?: string;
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
            readonly "application/json": readonly components["schemas"]["QuestionBankMaterial"][];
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
  readonly "/api/question-notebook/mistakes/index": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly chapter_key?: string;
          readonly high_confidence_only?: boolean;
          readonly limit?: number;
          readonly material_id?: string;
          readonly reason_dim?:
            | ""
            | "formula_theorem_gap"
            | "reasoning_derail_step_k"
            | "calculation_slip";
          readonly subject_id?: string;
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
            readonly "application/json": components["schemas"]["MistakesIndexResponse"];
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
  readonly "/api/question-notebook/practice/{entry_id}/diagnose-steps": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["StepDiagnosePayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["DiagnoseEntryDerivationStepsResponse"];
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
  readonly "/api/question-notebook/practice/{entry_id}/grade-submission": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["SubjectiveGradePayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["GradeEntrySubmissionResponse"];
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
  readonly "/api/question-notebook/practice/{entry_id}/micro-remediate": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["MicroRemediatePayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["CreateEntryMicroRemediationResponse"];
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
  readonly "/api/question-notebook/practice/{entry_id}/transfer-challenge": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["TransferChallengePayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["CreateEntryTransferChallengeResponse"];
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
  readonly "/api/question-notebook/practice/{entry_id}/transfer-verify": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["TransferVerifyPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["VerifyEntryTransferChallengeResponse"];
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
  readonly "/api/question-notebook/practice/analytics": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly all_workspaces?: boolean;
          readonly course_id?: string;
          readonly days?: number;
          readonly grade_band?: string;
          readonly kc_id?: string;
          readonly misconception_code?: string;
          readonly module_id?: string;
          readonly subject_id?: string;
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
            readonly "application/json": components["schemas"]["PracticeAnalytics"];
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
  readonly "/api/question-notebook/practice/analytics/fsrs-bento": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly all_workspaces?: boolean;
          readonly subject_id?: string;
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
            readonly "application/json": components["schemas"]["PracticeFsrsBentoResponse"];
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
  readonly "/api/question-notebook/practice/annotations/batch-cards/commit": {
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
          readonly "application/json": components["schemas"]["AnnotationBatchCommitPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["AnnotationsBatchCardsCommitResponse"];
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
  readonly "/api/question-notebook/practice/annotations/batch-cards/preview": {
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
          readonly "application/json": components["schemas"]["AnnotationBatchPreviewPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["AnnotationsBatchCardsPreviewResponse"];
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
  readonly "/api/question-notebook/practice/annotations/to-card": {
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
          readonly "application/json": components["schemas"]["AnnotationToCardPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["AnnotationToRecallCardResponse"];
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
  readonly "/api/question-notebook/practice/artifacts/{artifact_id}/image/{image_id}": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly artifact_id: string;
          readonly image_id: string;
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
  readonly "/api/question-notebook/practice/audio-brief/generate": {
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
            components["schemas"]["AudioBriefGenerateRequest"] | null;
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["GenerateAudioBriefEndpointResponse"];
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
  readonly "/api/question-notebook/practice/calc-drill/curriculum": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly track?: string;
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
            readonly "application/json": components["schemas"]["CalcCurriculumResponse"];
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
  readonly "/api/question-notebook/practice/calc-drill/dispatch": {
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
          readonly "application/json": components["schemas"]["CalcDispatchRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["CalcDispatchResponse"];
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
  readonly "/api/question-notebook/practice/calc-drill/levels/{level_no}/grade": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly level_no: number;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["CalcGradeRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["CalcGradeResponse"];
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
  readonly "/api/question-notebook/practice/calc-drill/levels/{level_no}/session": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly level_no: number;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody?: {
        readonly content: {
          readonly "application/json":
            components["schemas"]["CalcSessionRequest"] | null;
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["CalcSessionResponse"];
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
  readonly "/api/question-notebook/practice/calc-drill/weakness-radar": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly track?: string;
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
            readonly "application/json": components["schemas"]["CalcWeaknessRadarResponse"];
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
  readonly "/api/question-notebook/practice/capture-turn-question": {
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
          readonly "application/json": components["schemas"]["CaptureTurnQuestionPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["CaptureChatTurnQuestionResponse"];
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
  readonly "/api/question-notebook/practice/chapter-checkpoint/{checkpoint_id}/submit": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly checkpoint_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["ChapterCheckpointSubmitRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["SubmitChapterBossCheckpointEndpointResponse"];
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
  readonly "/api/question-notebook/practice/chapter-checkpoint/start": {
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
          readonly "application/json": components["schemas"]["ChapterCheckpointStartRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["StartChapterBossCheckpointEndpointResponse"];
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
  readonly "/api/question-notebook/practice/closed-loop/stats": {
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
            readonly "application/json": components["schemas"]["ClosedLoopStatsResponse"];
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
  readonly "/api/question-notebook/practice/cognitive-ledger": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly language?: string;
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
            readonly "application/json": components["schemas"]["ReadCognitiveHabitLedgerResponse"];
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
  readonly "/api/question-notebook/practice/cold-start-diagnostic/generate": {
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
          readonly "application/json": components["schemas"]["ColdStartDiagnosticGenerateRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ColdStartDiagnosticStatusResponse"];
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
  readonly "/api/question-notebook/practice/cold-start-diagnostic/skip": {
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
          readonly "application/json": components["schemas"]["ColdStartDiagnosticSkipRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["SkipColdStartDiagnosticEndpointResponse"];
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
  readonly "/api/question-notebook/practice/cold-start-diagnostic/status": {
    readonly get: {
      readonly parameters: {
        readonly query: {
          readonly material_id: string;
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
            readonly "application/json": components["schemas"]["ColdStartDiagnosticStatusResponse"];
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
  readonly "/api/question-notebook/practice/cold-start-diagnostic/submit": {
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
          readonly "application/json": components["schemas"]["ColdStartDiagnosticSubmitRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ColdStartDiagnosticSubmitResponse"];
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
  readonly "/api/question-notebook/practice/course-bootstrap": {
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
          readonly "application/json": components["schemas"]["CourseBootstrapPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["RunCourseBootstrapResponse"];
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
  readonly "/api/question-notebook/practice/daily-session/prepare": {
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
          readonly "application/json": components["schemas"]["DailySessionPrepareRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["DailySessionPrepareResponse"];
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
  readonly "/api/question-notebook/practice/drafts": {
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
          readonly "application/json": components["schemas"]["DraftSaveRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["DraftItem"];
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
  readonly "/api/question-notebook/practice/encoding-ladder/{ladder_id}/submit": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly ladder_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["EncodingLadderSubmitRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["EncodingLadderSubmitResponse"];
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
  readonly "/api/question-notebook/practice/encoding-ladder/start": {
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
          readonly "application/json": components["schemas"]["EncodingLadderStartRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["EncodingLadderStartResponse"];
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
  readonly "/api/question-notebook/practice/entries/{entry_id}/isomorphic-variant": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody?: {
        readonly content: {
          readonly "application/json":
            components["schemas"]["IsomorphicVariantRequest"] | null;
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json":
              | components["schemas"]["IsomorphicVariantAssessment"]
              | components["schemas"]["IsomorphicVariantQuestion"]
              | components["schemas"]["IsomorphicVariantUnavailable"];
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
  readonly "/api/question-notebook/practice/entries/{entry_id}/kc": {
    readonly put: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["EntryKcRetagRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["RetagEntryKcEndpointResponse"];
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
  readonly "/api/question-notebook/practice/entries/{entry_id}/taxonomy": {
    readonly patch: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["EntryKcRetagRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["RetagEntryKcEndpointResponse"];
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
  readonly "/api/question-notebook/practice/evidence/batch": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly entry_ids?: string;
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
            readonly "application/json": components["schemas"]["EvidenceBatchResponse"];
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
  readonly "/api/question-notebook/practice/evidence/summary": {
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
            readonly "application/json": components["schemas"]["EvidenceSummary"];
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
  readonly "/api/question-notebook/practice/evidence/summary/grouped": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly group_by?: string;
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
            readonly "application/json": components["schemas"]["EvidenceGroupedSummary"];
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
  readonly "/api/question-notebook/practice/exam-cheatsheet": {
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
          readonly "application/json": components["schemas"]["ExamCheatsheetPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["BuildExamCheatsheetResponse"];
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
  readonly "/api/question-notebook/practice/exam-triage/analyze": {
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
          readonly "application/json": components["schemas"]["ExamTriageAnalyzeRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["AnalyzeExamTriageEndpointResponse"];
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
  readonly "/api/question-notebook/practice/exam-triage/apply-stop-bleeding": {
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
          readonly "application/json": components["schemas"]["ExamTriageAnalyzeRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ApplyExamStopBleedingEndpointResponse"];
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
  readonly "/api/question-notebook/practice/exam-triage/cram-queue": {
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
          readonly "application/json": components["schemas"]["ExamTriageCramRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["BuildExamCramQueueEndpointResponse"];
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
  readonly "/api/question-notebook/practice/experiments/{experiment_id}": {
    readonly put: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly experiment_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["ExperimentUpdatePayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["UpdateLocalExperimentResponse"];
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
  readonly "/api/question-notebook/practice/export/blank-self-test": {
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
            components["schemas"]["BlankSelfTestExportRequest"] | null;
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "text/html": string;
            readonly "text/markdown": string;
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
  readonly "/api/question-notebook/practice/fsrs-profile": {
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
            readonly "application/json": components["schemas"]["PersonalizedFsrsProfileResponse"];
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
  readonly "/api/question-notebook/practice/fsrs-profile/disperse-siblings": {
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
          readonly "application/json": components["schemas"]["DisperseSiblingsRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["FsrsOperationResponse"];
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
  readonly "/api/question-notebook/practice/fsrs-profile/easy-days": {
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
          readonly "application/json": components["schemas"]["EasyDaysUpdateRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["FsrsOperationResponse"];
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
  readonly "/api/question-notebook/practice/fsrs-profile/hard-remedy": {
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
          readonly "application/json": components["schemas"]["HardMisuseRemedyRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["FsrsOperationResponse"];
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
  readonly "/api/question-notebook/practice/fsrs-profile/hard-remedy/undo": {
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
          readonly "application/json": components["schemas"]["HardMisuseUndoRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["FsrsOperationResponse"];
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
  readonly "/api/question-notebook/practice/fsrs-profile/refit": {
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
            readonly "application/json": components["schemas"]["PersonalizedFsrsProfileResponse"];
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
  readonly "/api/question-notebook/practice/fsrs-profile/reset": {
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
            readonly "application/json": components["schemas"]["PersonalizedFsrsProfileResponse"];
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
  readonly "/api/question-notebook/practice/fsrs-profile/schedule-break": {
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
          readonly "application/json": components["schemas"]["ScheduleBreakRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["FsrsOperationResponse"];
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
  readonly "/api/question-notebook/practice/history": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly all_workspaces?: boolean;
          readonly course_id?: string;
          readonly cursor?: string | null;
          readonly date_from?: number | null;
          readonly date_to?: number | null;
          readonly grade_band?: string;
          readonly group_by?: string;
          readonly has_handwriting?: boolean | null;
          readonly include_undone?: boolean;
          readonly kc_id?: string;
          readonly language?: string;
          readonly limit?: number;
          readonly material_id?: string;
          readonly module_id?: string;
          readonly search?: string;
          readonly session_run_id?: string;
          readonly source?: string;
          readonly subject_id?: string;
          readonly verdict?: string;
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
            readonly "application/json": components["schemas"]["PracticeHistoryPageResponse"];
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
  readonly "/api/question-notebook/practice/import/commit": {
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
          readonly "application/json": components["schemas"]["CommitRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ImportCommitResponse"];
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
  readonly "/api/question-notebook/practice/import/preview": {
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
          readonly "multipart/form-data": components["schemas"]["Body_import_preview_api_question_notebook_practice_import_preview_post"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ImportPreviewResponse"];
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
  readonly "/api/question-notebook/practice/import/smart-commit": {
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
          readonly "application/json": components["schemas"]["SmartImportCommitPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["SmartImportCommitResponse"];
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
  readonly "/api/question-notebook/practice/import/smart-extract": {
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
          readonly "application/json": components["schemas"]["SmartImportExtractPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["SmartImportExtractResponse"];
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
  readonly "/api/question-notebook/practice/import/template": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly format?: "csv" | "xlsx";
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
            readonly "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": string;
            readonly "text/csv": string;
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
  readonly "/api/question-notebook/practice/inbox": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly language?: string;
          readonly limit?: number;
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
            readonly "application/json": components["schemas"]["GetCardInboxEndpointResponse"];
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
  readonly "/api/question-notebook/practice/inbox/image-occlusion": {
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
          readonly "application/json": components["schemas"]["ImageOcclusionStageRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["StageImageOcclusionEndpointResponse"];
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
  readonly "/api/question-notebook/practice/inbox/stage": {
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
          readonly "application/json": components["schemas"]["CardInboxStageRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["StageCardToInboxEndpointResponse"];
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
  readonly "/api/question-notebook/practice/kaoyan/auto-plan": {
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
          readonly "application/json": components["schemas"]["KaoyanAutoPlanPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["KaoyanAutoPlanResponse"];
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
  readonly "/api/question-notebook/practice/kc/backfill": {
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
            components["schemas"]["KcBackfillRequest"] | null;
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["TriggerKcBackfillEndpointResponse"];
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
  readonly "/api/question-notebook/practice/kc/registry": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly limit?: number;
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
            readonly "application/json": components["schemas"]["GetKcRegistryEndpointResponse"];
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
  readonly "/api/question-notebook/practice/leeches/{entry_id}/split": {
    readonly post: {
      readonly parameters: {
        readonly query?: {
          readonly language?: string;
        };
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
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
            readonly "application/json": components["schemas"]["SplitLeechEndpointResponse"];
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
  readonly "/api/question-notebook/practice/leeches/{entry_id}/split/commit": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["ConfirmSplitRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["CommitSplitEndpointResponse"];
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
  readonly "/api/question-notebook/practice/leeches/{entry_id}/suspend": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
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
            readonly "application/json": components["schemas"]["PracticeSuspendCardResponse"];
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
  readonly "/api/question-notebook/practice/mastery-placement/generate": {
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
          readonly "application/json": components["schemas"]["MasteryPlacementGeneratePayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["MasteryPlacementGenerateResponse"];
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
  readonly "/api/question-notebook/practice/mastery-placement/submit": {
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
          readonly "application/json": components["schemas"]["MasteryPlacementSubmitPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["MasteryPlacementSubmitResponse"];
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
  readonly "/api/question-notebook/practice/micro-check/commit": {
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
          readonly "application/json": components["schemas"]["MicroCheckCommitPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["MicroCheckCommitResponse"];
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
  readonly "/api/question-notebook/practice/micro-check/generate": {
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
          readonly "application/json": components["schemas"]["MicroCheckGeneratePayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["MicroCheckGenerateResponse"];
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
  readonly "/api/question-notebook/practice/momentum": {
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
            readonly "application/json": components["schemas"]["UndoReviewResponseMomentumState"];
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
  readonly "/api/question-notebook/practice/pedagogy-mode": {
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
            readonly "application/json": components["schemas"]["ReadPedagogyModeResponse"];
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
          readonly "application/json": components["schemas"]["PedagogyModePayload"];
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
  readonly "/api/question-notebook/practice/quality-audit": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly include_suspended?: boolean;
          readonly limit?: number;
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
            readonly "application/json": components["schemas"]["PracticeQualityAuditResponse"];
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
  readonly "/api/question-notebook/practice/questions/{entry_id}": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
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
            readonly "application/json": components["schemas"]["PracticeQuestion"];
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
  readonly "/api/question-notebook/practice/questions/{entry_id}/alchemy-sandbox": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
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
            readonly "application/json": components["schemas"]["PracticeAlchemySandboxResponse"];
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
  readonly "/api/question-notebook/practice/questions/{entry_id}/appeal": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["AppealRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 201: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["AppealItem"];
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
  readonly "/api/question-notebook/practice/questions/{entry_id}/appeals": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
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
            readonly "application/json": readonly components["schemas"]["AppealItem"][];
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
  readonly "/api/question-notebook/practice/questions/{entry_id}/attempts": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly language?: string;
        };
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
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
            readonly "application/json": components["schemas"]["QuestionAttemptArchiveResponse"];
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
  readonly "/api/question-notebook/practice/questions/{entry_id}/check": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["AnswerRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["CheckResponse"];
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
  readonly "/api/question-notebook/practice/questions/{entry_id}/evidence": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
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
            readonly "application/json": components["schemas"]["EvidenceResponse"];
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
  readonly "/api/question-notebook/practice/questions/{entry_id}/feynman-defuse": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["FeynmanDefuseRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["PracticeFeynmanDefuseResponse"];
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
  readonly "/api/question-notebook/practice/questions/{entry_id}/fluency-override": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["FluencyOverrideRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["PracticeOverrideFluencyResponse"];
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
  readonly "/api/question-notebook/practice/questions/{entry_id}/hint": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly level?: number;
        };
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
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
            readonly "application/json": components["schemas"]["HintResponse"];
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
  readonly "/api/question-notebook/practice/questions/{entry_id}/hint-state": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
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
            readonly "application/json": components["schemas"]["HintStateResponse"];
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
  readonly "/api/question-notebook/practice/questions/{entry_id}/mastery-mark": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["MasteryMarkRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["EvidenceResponse"];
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
  readonly "/api/question-notebook/practice/questions/{entry_id}/recall-draft": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["AnswerRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["PracticeGradeRecallDraftResponse"];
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
  readonly "/api/question-notebook/practice/questions/{entry_id}/reference": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody?: {
        readonly content: {
          readonly "application/json":
            components["schemas"]["ReferenceRequest"] | null;
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ReferenceAnswerResponse"];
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
  readonly "/api/question-notebook/practice/questions/{entry_id}/reveal": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody?: {
        readonly content: {
          readonly "application/json":
            components["schemas"]["RevealRequest"] | null;
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HintResponse"];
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
  readonly "/api/question-notebook/practice/questions/{entry_id}/review": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["ReviewRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ReviewResponse"];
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
  readonly "/api/question-notebook/practice/questions/{entry_id}/step-audit": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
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
            readonly "application/json": components["schemas"]["PracticeStepAuditResponse"];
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
  readonly "/api/question-notebook/practice/questions/{entry_id}/suspend": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["SuspendCardPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["PracticeSuspendCardResponse"];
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
  readonly "/api/question-notebook/practice/questions/{entry_id}/triad-lock": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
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
            readonly "application/json": components["schemas"]["PracticeTriadLockResponse"];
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
  readonly "/api/question-notebook/practice/questions/{entry_id}/undo": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly entry_id: number;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["UndoRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["UndoReviewResponse"];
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
  readonly "/api/question-notebook/practice/queue": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly all_workspaces?: boolean;
          readonly allow_manual_review_override?: boolean;
          readonly category_id?: number | null;
          readonly course_id?: string;
          readonly grade_band?: string;
          readonly kc_id?: string;
          readonly limit?: number;
          readonly misconception_code?: string;
          readonly module_id?: string;
          readonly subject_id?: string;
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
            readonly "application/json": readonly components["schemas"]["PracticeQuestion"][];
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
  readonly "/api/question-notebook/practice/reading-brief": {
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
          readonly "application/json": components["schemas"]["ReadingBriefPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["CreateReadingActiveBriefResponse"];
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
  readonly "/api/question-notebook/practice/reading-unit/complete": {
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
          readonly "application/json": components["schemas"]["ReadingUnitCompleteRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ReadingUnitCompleteResponse"];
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
  readonly "/api/question-notebook/practice/reminder-calendar-sync": {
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
            components["schemas"]["ReminderCalendarSyncRequest"] | null;
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["SyncReminderCalendarEndpointResponse"];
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
  readonly "/api/question-notebook/practice/reminder-prefs": {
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
            readonly "application/json": components["schemas"]["GetReminderPrefsEndpointResponse"];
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
          readonly "application/json": components["schemas"]["ReminderPrefsUpdateRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["GetReminderPrefsEndpointResponse"];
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
  readonly "/api/question-notebook/practice/reminders/calendar.ics": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly language?: ("en" | "zh") | null;
          readonly timezone?: string | null;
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
            readonly "text/calendar": string;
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
  readonly "/api/question-notebook/practice/reminders/config": {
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
            readonly "application/json": components["schemas"]["GetDueRemindersConfigEndpointResponse"];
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
          readonly "application/json": components["schemas"]["ReminderConfigUpdateRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["GetDueRemindersConfigEndpointResponse"];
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
  readonly "/api/question-notebook/practice/reminders/test": {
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
            components["schemas"]["ReminderTestRequest"] | null;
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["TestDueRemindersEndpointResponse"];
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
  readonly "/api/question-notebook/practice/round-recap": {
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
          readonly "application/json": components["schemas"]["RoundRecapRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["PracticeRoundRecapResponse"];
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
  readonly "/api/question-notebook/practice/slide-micro-check": {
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
          readonly "application/json": components["schemas"]["VideoSlideMicroCheckPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["CreateVideoSlideMicroCheckResponse"];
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
  readonly "/api/question-notebook/practice/source-snippet": {
    readonly get: {
      readonly parameters: {
        readonly query: {
          readonly locator?: number;
          readonly material_id: string;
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
            readonly "application/json": components["schemas"]["ReadInlineSourceSnippetResponse"];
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
  readonly "/api/question-notebook/practice/sprint/grade-recall": {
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
          readonly "application/json": components["schemas"]["SprintGradeRecallPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["SprintGradeRecallResponse"];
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
  readonly "/api/question-notebook/practice/staged-cards": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly limit?: number;
          readonly status?: string;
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
            readonly "application/json": components["schemas"]["GetStagedCardsResponse"];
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
  readonly "/api/question-notebook/practice/staged-cards/{draft_id}/decide": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly draft_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["StagedCardDecisionPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["DecideOneStagedCardResponse"];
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
  readonly "/api/question-notebook/practice/staged-cards/{draft_id}/undo-auto": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly draft_id: string;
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
            readonly "application/json": components["schemas"]["UndoAutoEnqueuedCardEndpointResponse"];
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
  readonly "/api/question-notebook/practice/staged-cards/batch-decide": {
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
          readonly "application/json": components["schemas"]["StagedCardBatchDecisionPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["DecideManyStagedCardsResponse"];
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
  readonly "/api/question-notebook/practice/step-check": {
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
          readonly "application/json": components["schemas"]["StepCheckRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["StepCheckResponse"];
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
  readonly "/api/question-notebook/practice/study-target": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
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
            readonly "application/json": components["schemas"]["GetPracticeStudyTargetResponse"];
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
          readonly "application/json": components["schemas"]["StudyTargetPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["GetPracticeStudyTargetResponse"];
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
  readonly "/api/question-notebook/practice/study-target/vacation": {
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
          readonly "application/json": components["schemas"]["VacationModePayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["VacationModeResponse"];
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
  readonly "/api/question-notebook/practice/study-target/vacation/resume": {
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
            components["schemas"]["VacationResumePayload"] | null;
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["VacationResumeResponse"];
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
  readonly "/api/question-notebook/practice/subjects/{subject_id}/diagnosis": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly all_workspaces?: boolean;
          readonly days?: number;
          readonly language?: string;
          readonly module_id?: string;
          readonly timezone?: string;
        };
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly subject_id: string;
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
            readonly "application/json": components["schemas"]["SubjectDiagnosisResponse"];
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
  readonly "/api/question-notebook/practice/subjects/{subject_id}/launch-prereq-detour": {
    readonly post: {
      readonly parameters: {
        readonly query?: {
          readonly all_workspaces?: boolean;
        };
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly subject_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["LaunchPrereqDetourRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["LaunchPrereqDetourResponse"];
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
  readonly "/api/question-notebook/practice/subjects/overview": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly all_workspaces?: boolean;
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
            readonly "application/json": components["schemas"]["SubjectsOverviewResponse"];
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
  readonly "/api/question-notebook/practice/summary": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly all_workspaces?: boolean;
          readonly course_id?: string;
          readonly grade_band?: string;
          readonly kc_id?: string;
          readonly misconception_code?: string;
          readonly module_id?: string;
          readonly subject_id?: string;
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
            readonly "application/json": components["schemas"]["PracticeSummary"];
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
  readonly "/api/question-notebook/practice/sync/webdav/config": {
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
            readonly "application/json": components["schemas"]["GetWebdavSyncConfigEndpointResponse"];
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
          readonly "application/json": components["schemas"]["WebDavConfigUpdateRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["GetWebdavSyncConfigEndpointResponse"];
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
  readonly "/api/question-notebook/practice/sync/webdav/rollback": {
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
          readonly "application/json": components["schemas"]["WebDavRollbackRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["RollbackWebdavSyncEndpointResponse"];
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
  readonly "/api/question-notebook/practice/sync/webdav/test": {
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
            components["schemas"]["WebDavTestRequest"] | null;
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["TestWebdavSyncEndpointResponse"];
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
  readonly "/api/question-notebook/practice/today": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly course_id?: string;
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
            readonly "application/json": components["schemas"]["TodaySummary"];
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
  readonly "/api/question-notebook/practice/today-queue": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly grade_band?: string;
          readonly kc_id?: string;
          readonly misconception_code?: string;
          readonly module_id?: string;
          readonly subject_id?: string;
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
            readonly "application/json": components["schemas"]["GetUnifiedTodayLearningQueueResponse"];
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
  readonly "/api/question-notebook/practice/workbench-bootstrap": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly all_workspaces?: boolean;
          readonly course_id?: string;
          readonly grade_band?: string;
          readonly include_today?: boolean;
          readonly kc_id?: string;
          readonly misconception_code?: string;
          readonly module_id?: string;
          readonly staged_limit?: number;
          readonly staged_status?: string;
          readonly subject_id?: string;
          readonly timezone?: string;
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
            readonly "application/json": components["schemas"]["ReviewWorkbenchBootstrapResponse"];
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
  readonly "/api/question-notebook/practice/worksheet/grade-return": {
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
          readonly "application/json": components["schemas"]["WorksheetGradeReturnRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["GradeA4WorksheetReturnEndpointResponse"];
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
  readonly "/api/question-notebook/practice/worksheet/parse-photo": {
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
          readonly "multipart/form-data": components["schemas"]["Body_parse_a4_worksheet_photo_endpoint_api_question_notebook_practice_worksheet_parse_photo_post"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ParseA4WorksheetPhotoEndpointResponse"];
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
  readonly "/api/question-notebook/stats": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly course_id?: string;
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
            readonly "application/json": components["schemas"]["QuestionBankStats"];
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
  readonly "/api/question-notebook/taste-feedback": {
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
          readonly "application/json": components["schemas"]["TasteFeedbackUpsertRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["TasteFeedbackUpsertResponse"];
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
  readonly "/api/question-notebook/taste-feedback/export": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly subject_id?: string;
          readonly verdict?: "" | "gem" | "awkward";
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
            readonly "application/json": components["schemas"]["TasteFeedbackExportResponse"];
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
