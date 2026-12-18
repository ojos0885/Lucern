import type { components } from "./components";
export interface Paths {
  readonly "/api/courses": {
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
            readonly "application/json": components["schemas"]["ListCoursesResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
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
          readonly "application/json": components["schemas"]["CreateCourseRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["CreateCourseResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/courses/{course_id}/resources": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly course_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["AttachCourseResourceRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["AttachCourseResourceResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/courses/{course_id}/resources/{resource_id}": {
    readonly delete: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly course_id: string;
          readonly resource_id: string;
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
            readonly "application/json": components["schemas"]["DetachCourseResourceResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/courses/{course_id}/state": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly course_id: string;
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
            readonly "application/json": components["schemas"]["GetCourseStateResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/courses/{course_id}/study": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly overview?: boolean;
        };
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly course_id: string;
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
            readonly "application/json": components["schemas"]["CourseStudyView"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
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
        readonly path: {
          readonly course_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["PutStudySettings"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["CourseStudyView"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/courses/{course_id}/study/attempts": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly course_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["BeginStudyAttempt"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["StudyAttemptView"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/courses/{course_id}/study/attempts/{attempt_id}": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly attempt_id: string;
          readonly course_id: string;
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
            readonly "application/json": components["schemas"]["StudyAttemptView"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/courses/{course_id}/study/attempts/{attempt_id}/areas/{area_id}": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly area_id: string;
          readonly attempt_id: string;
          readonly course_id: string;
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
            readonly "application/json": components["schemas"]["AttemptImage"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/courses/{course_id}/study/attempts/{attempt_id}/draft": {
    readonly put: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly attempt_id: string;
          readonly course_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["WriteStudyDraft"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["StudyAttemptView"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/courses/{course_id}/study/attempts/{attempt_id}/hint": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly attempt_id: string;
          readonly course_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["HintStudyAttempt"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["StudyAttemptView"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/courses/{course_id}/study/attempts/{attempt_id}/leave": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly attempt_id: string;
          readonly course_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["LeaveStudyAttempt"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["StudyAttemptExit"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/courses/{course_id}/study/attempts/{attempt_id}/review": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly attempt_id: string;
          readonly course_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["ReviewStudyAttempt"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["StudyAttemptView"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/courses/{course_id}/study/attempts/{attempt_id}/submit": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly attempt_id: string;
          readonly course_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["SubmitStudyAttempt"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["StudyAttemptView"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/courses/{course_id}/study/consult": {
    readonly post: {
      readonly parameters: {
        readonly query?: {
          readonly recover_only?: boolean;
        };
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly course_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["StudyConsultation"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["StudyLookup"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/courses/{course_id}/study/notes": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly course_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["SaveStudyNote"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["StudyNote"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/courses/{course_id}/study/outline/confirm": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly course_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["ConfirmStudyOutline"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["StudyOutline"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/courses/{course_id}/study/outline/preview": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly course_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["ProposeStudyOutline"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["StudyOutline"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/courses/{course_id}/study/papers": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly language?: "zh" | "en";
        };
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly course_id: string;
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
            readonly "application/json": components["schemas"]["PaperIndex"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/courses/{course_id}/study/papers/{material_id}": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly version?: number | null;
        };
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly course_id: string;
          readonly material_id: string;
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
            readonly "application/json": components["schemas"]["PaperView"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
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
        readonly path: {
          readonly course_id: string;
          readonly material_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["ConfirmPaper"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["PaperView"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/courses/{course_id}/study/papers/preview": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly course_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["PreviewPaper"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["PaperView"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/courses/{course_id}/study/plan/confirm": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly course_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["ConfirmCourseReviewPlan"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["CourseStudyProgress"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/courses/{course_id}/study/plan/withdraw": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly course_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["WithdrawCourseReviewPlan"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["CourseStudyProgress"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/courses/{course_id}/study/progress": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly limit?: number;
          readonly offset?: number;
        };
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly course_id: string;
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
            readonly "application/json": components["schemas"]["CourseStudyProgress"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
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
        readonly path: {
          readonly course_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["UpdateCourseProgress"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["CourseProgressUpdateReceipt"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/courses/{course_id}/syllabus": {
    readonly put: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly course_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["SetSyllabusRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["SetCourseSyllabusResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/courses/{course_id}/syllabus/{unit_id}": {
    readonly patch: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly course_id: string;
          readonly unit_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["UpdateSyllabusUnitRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["UpdateSyllabusUnitResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/dashboard/learning-library/{kind}": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly limit?: number;
          readonly offset?: number;
          readonly search?: string;
        };
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly kind: string;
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
            readonly "application/json": components["schemas"]["GetLearningLibraryResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/dashboard/source-library/{kind}": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly limit?: number;
          readonly offset?: number;
          readonly search?: string;
        };
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly kind: string;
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
            readonly "application/json": components["schemas"]["GetSourceLibraryResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/dashboard/suggestions/refresh": {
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
            readonly "application/json": components["schemas"]["RefreshStarterSuggestionsResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/feynman/evaluate": {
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
          readonly "application/json": components["schemas"]["FeynmanRubricRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["FeynmanRubricResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/lab/runtime-status": {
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
            readonly "application/json": components["schemas"]["LabRuntimeStatusResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/lab/snapshots": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly limit?: number;
          readonly mode?: ("math" | "reactive" | "pyodide") | null;
          readonly offset?: number;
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
            readonly "application/json": components["schemas"]["ListLabSnapshotsResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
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
          readonly "application/json": components["schemas"]["CreateLabSnapshotRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["CreateLabSnapshotResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/lab/snapshots/{snapshot_id}": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly snapshot_id: string;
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
            readonly "application/json": components["schemas"]["GetLabSnapshotResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
    readonly delete: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly snapshot_id: string;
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
            readonly "application/json": components["schemas"]["DeleteLabSnapshotResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/lab/verify-equation": {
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
          readonly "application/json": components["schemas"]["VerifyLabEquationRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["VerifyLabEquationResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/lab/verify-steps": {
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
          readonly "application/json": components["schemas"]["VerifyLabStepsRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["VerifyLabStepsResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/learning-journal": {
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
            readonly "application/json": components["schemas"]["OverviewResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/{book_id}/modules/{module_id}/stop-line": {
    readonly patch: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly book_id: string;
          readonly module_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["ToggleStopLineCriterionRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["StopLineSpec"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/{book_id}/modules/{module_id}/stop-line/verify": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly book_id: string;
          readonly module_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["VerifyStopLineRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["VerifyStopLineResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/atlas-packs/{subject_id}": {
    readonly delete: {
      readonly parameters: {
        readonly query?: never;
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
            readonly "application/json": components["schemas"]["AtlasPackUninstallResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/atlas-packs/{subject_id}/install": {
    readonly post: {
      readonly parameters: {
        readonly query?: {
          /** @description Refresh catalog metadata before downloading */
          readonly refresh?: boolean;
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
        readonly 202: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["AtlasPackTaskModel"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/atlas-packs/catalog": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          /** @description Force refresh catalog from R2/GitHub */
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
            readonly "application/json": components["schemas"]["AtlasPackCatalogResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/atlas-packs/tasks/{task_id}": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly task_id: string;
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
            readonly "application/json": components["schemas"]["AtlasPackTaskModel"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/atlas-packs/tasks/{task_id}/cancel": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly task_id: string;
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
            readonly "application/json": components["schemas"]["AtlasPackTaskModel"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/director/sessions/{director_session_id}/advance": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly director_session_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["DirectorAdvanceRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["DirectorAdvanceResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/director/sessions/{director_session_id}/compress": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly director_session_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody?: {
        readonly content: {
          readonly "application/json":
            components["schemas"]["DirectorCompressRequest"] | null;
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["DirectorCompressResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/director/sessions/{director_session_id}/start": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly director_session_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody?: {
        readonly content: {
          readonly "application/json":
            components["schemas"]["DirectorStartRequest"] | null;
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["DirectorDailyPlanPayload"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/director/sessions/{director_session_id}/wrap-early": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly director_session_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody?: {
        readonly content: {
          readonly "application/json":
            components["schemas"]["DirectorWrapEarlyRequest"] | null;
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["DirectorWrapEarlyResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/director/today": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly budget_minutes?: number | null;
          readonly language?: "zh" | "en";
          readonly path_id?: string | null;
          readonly subject_id?: string | null;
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
            readonly "application/json": components["schemas"]["DirectorTodayResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/enrichment/bridge/{src_kc}/{dst_kc}": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly dst_kc: string;
          readonly src_kc: string;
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
            readonly "application/json": components["schemas"]["MasteryBridgeEnrichmentResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/enrichment/kp/{kp_id}": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly kp_id: string;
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
            readonly "application/json": components["schemas"]["MasteryKpEnrichmentResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/enrichment/unit/{subject_id}/{unit_id}": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly subject_id: string;
          readonly unit_id: string;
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
            readonly "application/json": components["schemas"]["MasteryUnitEnrichmentResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/exam-heatmap/evidence/{evidence_id}": {
    readonly patch: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly evidence_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["PatchExamEvidenceRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["PatchExamEvidenceResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/exam-heatmap/jobs/{job_id}": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly job_id: string;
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
            readonly "application/json": components["schemas"]["ExamParseJobStatusResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/exam-heatmap/jobs/{job_id}/cancel": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly job_id: string;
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
            readonly "application/json": components["schemas"]["ExamParseJobStatusResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/exam-heatmap/jobs/{job_id}/resume": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly job_id: string;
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
            readonly "application/json": components["schemas"]["StartExamSetParseResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/exam-heatmap/m0-pack": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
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
            readonly "application/json": components["schemas"]["M0MicroPatchPackResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/exam-heatmap/overlay": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly alpha_official?: number;
          readonly mode?: "official_only" | "user_set_only" | "blended";
          readonly path_id?: string | null;
          readonly scope_id?: string;
          readonly scope_kind?: "atlas_subject" | "custom_path";
          readonly set_id?: string | null;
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
            readonly "application/json": components["schemas"]["ExamHeatmapOverlayResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/exam-heatmap/sets": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly scope_id?: string | null;
          readonly scope_kind?: string | null;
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
            readonly "application/json": components["schemas"]["ExamPaperSetListResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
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
          readonly "application/json": components["schemas"]["CreateExamSetRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 201: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ExamPaperSetSummary"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/exam-heatmap/sets/{set_id}/inbox": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly limit?: number;
          readonly offset?: number;
          readonly tier?: string;
        };
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly set_id: string;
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
            readonly "application/json": components["schemas"]["ExamSetInboxResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/exam-heatmap/sets/{set_id}/parse": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly set_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["StartExamParseRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 202: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["StartExamSetParseResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/international/catalog": {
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
            readonly "application/json": components["schemas"]["InternationalCatalogResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/international/whiteboard/{kc_id}": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly kc_id: string;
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
            readonly "application/json": components["schemas"]["WhiteboardLessonDeck-Output"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/offline-pack/{kc_id}": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly kc_id: string;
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
            readonly "application/json": components["schemas"]["OfflineKcPackResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/progress": {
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
            readonly "application/json": components["schemas"]["ListAllProgressResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/progress/{book_id}": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly book_id: string;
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
            readonly "application/json": components["schemas"]["GetProgressResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
    readonly delete: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly book_id: string;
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
            readonly "application/json": components["schemas"]["DeleteProgressResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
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
          readonly book_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["RenamePathRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["RenameProgressResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/progress/{book_id}/board": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly book_id: string;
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
            readonly "application/json": components["schemas"]["GetProgressBoardResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/progress/{book_id}/detour/pop": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly book_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["DetourPopRequest"];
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
  readonly "/api/mastery-paths/progress/{book_id}/events": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly after_revision?: number;
        };
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly book_id: string;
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
            readonly "application/json": components["schemas"]["GetProgressEventsResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/progress/{book_id}/generate-from-notebook": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly book_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["GenerateFromNotebookRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["GenerateFromNotebookResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/progress/{book_id}/generate-from-reading": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly book_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["GenerateFromReadingRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["InitModulesResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/progress/{book_id}/import-from-book": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly book_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["ImportFromBookRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["InitModulesResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/progress/{book_id}/init-modules": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly book_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["InitModulesRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["InitModulesResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/progress/{book_id}/map": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly book_id: string;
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
            readonly "application/json": components["schemas"]["GetProgressMapResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/progress/{book_id}/objectives/{kp_id}": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly book_id: string;
          readonly kp_id: string;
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
            readonly "application/json": components["schemas"]["GetObjectiveReportResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/progress/{book_id}/redo": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly book_id: string;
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
            readonly "application/json": components["schemas"]["RedoProgressResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/progress/{book_id}/skip-question": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly book_id: string;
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
            readonly "application/json": components["schemas"]["DeleteProgressResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/proposals/{proposal_id}": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly proposal_id: string;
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
            readonly "application/json": components["schemas"]["GetLearningProposalResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/proposals/{proposal_id}/apply": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly proposal_id: string;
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
            readonly "application/json": components["schemas"]["ApplyLearningProposalResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/reading/records": {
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
            readonly "application/json": components["schemas"]["ReadingLearningRecords"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/review-strategies": {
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
          readonly "application/json": components["schemas"]["ReviewStrategyRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 201: {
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
  readonly "/api/mastery-paths/review-strategies/{template_id}": {
    readonly put: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly template_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["ReviewStrategyRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ReviewStrategyTemplate"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
    readonly delete: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly template_id: string;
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
            readonly "application/json": components["schemas"]["DeleteReviewStrategyResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/review-strategies/{template_id}/duplicate": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly template_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["DuplicateReviewStrategyRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 201: {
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
  readonly "/api/mastery-paths/stem-atlas/placement/answer": {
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
          readonly "application/json": components["schemas"]["StemPlacementAnswerRequest"];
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
  readonly "/api/mastery-paths/stem-atlas/placement/commit": {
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
          readonly "application/json": components["schemas"]["StemPlacementCommitRequest"];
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
  readonly "/api/mastery-paths/stem-atlas/placement/start": {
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
          readonly "application/json": components["schemas"]["StemPlacementStartRequest"];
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
  readonly "/api/mastery-paths/stem-atlas/subjects/{subject_id}/outline": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly edition_id?: string;
          readonly include_units?: boolean;
          readonly path_id?: string;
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
            readonly "application/json": components["schemas"]["AtlasSubjectOutlineResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/step-scaffold/{session_id}": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly session_id: string;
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
            readonly "application/json": components["schemas"]["StepScaffoldSessionResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/step-scaffold/{session_id}/hint": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly session_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["StepHintRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["StepHintResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/step-scaffold/{session_id}/reveal-worked-example": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly session_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody?: {
        readonly content: {
          readonly "application/json":
            components["schemas"]["RevealWorkedExampleRequest"] | null;
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["RevealWorkedExampleResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/step-scaffold/{session_id}/submit": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly session_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["StepSubmitRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["StepSubmitWithInterventionResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/topics": {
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
          readonly "application/json": components["schemas"]["ConfirmTopicRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["CreateTopicResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/topics/{path_id}/ask-hint": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly session_id?: string;
        };
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly path_id: string;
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
            readonly "application/json": components["schemas"]["GetTopicAskHintResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/topics/{path_id}/daily-tasks/{task_id}/toggle": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly path_id: string;
          readonly task_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody?: {
        readonly content: {
          readonly "application/json":
            components["schemas"]["DailyTaskToggleRequest"] | null;
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["DailyTaskToggleResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/topics/{path_id}/knowledge-map": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly path_id: string;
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
            readonly "application/json": components["schemas"]["KnowledgeMapResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/topics/{path_id}/learner-intake": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly path_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["LearnerIntakeRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["LearnerIntakeResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/topics/{path_id}/learner-profile": {
    readonly put: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly path_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["LearnerProfileUpdateRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ListTopicsResponseTopicsItem"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/topics/{path_id}/map": {
    readonly put: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly path_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["EditTopicMapRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["CreateTopicResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/topics/{path_id}/objectives/{kp_id}/override": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly kp_id: string;
          readonly path_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["LearnerOverrideRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["SetLearnerOverrideResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/topics/{path_id}/pacing-preferences": {
    readonly put: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly path_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["PacingPreferencesUpdateRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["WeeklyPacingPlanResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/topics/{path_id}/pacing/inject-exam-roi": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly path_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody?: {
        readonly content: {
          readonly "application/json":
            components["schemas"]["ExamRoiInjectRequest"] | null;
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["WeeklyPacingPlanResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/topics/{path_id}/pacing/recompute": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly path_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody?: {
        readonly content: {
          readonly "application/json":
            components["schemas"]["PacingRecomputeRequest"] | null;
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["WeeklyPacingPlanResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/topics/{path_id}/quick-check/grade": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly path_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["QuickCheckGradeRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["QuickCheckGradeResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/topics/{path_id}/review-settings": {
    readonly put: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly path_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["ReviewSettingsRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["CreateTopicResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/topics/{path_id}/review-strategy": {
    readonly put: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly path_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["PathReviewStrategyRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["CreateTopicResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/topics/{path_id}/sessions": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly path_id: string;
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
            readonly "application/json": components["schemas"]["ListTopicSessionsResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/topics/{path_id}/sessions/{session_id}/mode": {
    readonly put: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly path_id: string;
          readonly session_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["SetSessionModeRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["SetSessionModeResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/topics/{path_id}/step-scaffold/start": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly path_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["StepScaffoldStartRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["StepScaffoldSessionResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/topics/{path_id}/weekly-plan": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly path_id: string;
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
            readonly "application/json": components["schemas"]["WeeklyPacingPlanResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/topics/{path_id}/whiteboard-frames/{kp_id}": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly ai_live?: boolean;
          readonly language?: string;
        };
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly kp_id: string;
          readonly path_id: string;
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
            readonly "application/json": components["schemas"]["WhiteboardLessonDeck-Output"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/mastery-paths/whiteboard-audio/{subject_id}/{filename}": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly filename: string;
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
}
