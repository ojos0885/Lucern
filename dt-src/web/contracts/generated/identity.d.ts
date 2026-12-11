import type { components } from "./components";
export interface Paths {
  readonly "/api/auth/avatar/{user_id}": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly user_id: string;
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
            readonly "application/octet-stream": string;
            readonly "image/*": string;
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/auth/devices": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly include_revoked?: boolean;
          readonly user_id?: string | null;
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
          readonly "application/json": components["schemas"]["DeviceCredentialCreateRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 201: {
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
  readonly "/api/auth/devices/{device_credential_id}": {
    readonly delete: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly device_credential_id: string;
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
            readonly "application/json": components["schemas"]["RevokeDeviceResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/auth/family-profiles": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: never;
        readonly path?: never;
        readonly cookie?: never;
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["FamilyProfileActionRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ManageFamilyProfilesResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/auth/is_first_user": {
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
            readonly "application/json": components["schemas"]["CheckIsFirstUserResponse"];
          };
        };
      };
    };
  };
  readonly "/api/auth/login": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: never;
        readonly path?: never;
        readonly cookie?: never;
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["LoginRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["LoginResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/auth/logout": {
    readonly post: {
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
            readonly "application/json": components["schemas"]["CompleteSessionHandoffResponse"];
          };
        };
      };
    };
  };
  readonly "/api/auth/profile": {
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
            readonly "application/json": components["schemas"]["UserInfo"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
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
          readonly "application/json": components["schemas"]["UpdateProfileRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["UpdateProfileResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/auth/profile/avatar": {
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
          readonly "multipart/form-data": components["schemas"]["Body_upload_avatar_api_auth_profile_avatar_put"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["UploadAvatarResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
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
            readonly "application/json": components["schemas"]["UploadAvatarResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/auth/profile/learner-profile": {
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
            readonly "application/json": components["schemas"]["GetCurrentLearnerProfileResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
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
          readonly "application/json": components["schemas"]["LearnerProfileRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["GetCurrentLearnerProfileResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/auth/profile/password": {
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
          readonly "application/json": components["schemas"]["ChangePasswordRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["CompleteSessionHandoffResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/auth/register": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: never;
        readonly path?: never;
        readonly cookie?: never;
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["RegisterRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 201: {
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
  readonly "/api/auth/session-handoff": {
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
          readonly "application/json": components["schemas"]["SessionHandoffCreateRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["CreateSessionHandoffResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/auth/session-handoff/complete": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: never;
        readonly path?: never;
        readonly cookie?: never;
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["SessionHandoffCompleteRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["CompleteSessionHandoffResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/auth/session-handoff/exchange": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: never;
        readonly path?: never;
        readonly cookie?: never;
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["SessionHandoffExchangeRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ExchangeSessionHandoffResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/auth/status": {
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
            readonly "application/json": components["schemas"]["AuthStatusResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/auth/users": {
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
            readonly "application/json": readonly components["schemas"]["UserInfo"][];
          };
        };
        /** @description Validation Error */
        readonly 422: {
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
          readonly "application/json": components["schemas"]["AdminCreateUserRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 201: {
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
  readonly "/api/auth/users/{username}": {
    readonly delete: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly username: string;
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
            readonly "application/json": components["schemas"]["CompleteSessionHandoffResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/auth/users/{username}/learner-profile": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly username: string;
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
    readonly put: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly username: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["LearnerProfileRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["GetCurrentLearnerProfileResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/auth/users/{username}/password": {
    readonly put: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly username: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["AdminResetPasswordRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["AdminResetPasswordResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/auth/users/{username}/role": {
    readonly put: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly username: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["SetRoleRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["UpdateUserRoleResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/auth/users/batch-delete": {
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
          readonly "application/json": components["schemas"]["AdminBatchDeleteRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["BatchRemoveUsersResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/auth/users/import": {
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
          readonly "multipart/form-data": components["schemas"]["Body_admin_import_users_api_auth_users_import_post"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["AdminImportUsersResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/billing/ledger": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly limit?: number;
          readonly month?: string | null;
          readonly offset?: number;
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
            readonly "application/json": components["schemas"]["Ledger"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/billing/overview": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly month?: string | null;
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
            readonly "application/json": components["schemas"]["Overview"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/billing/tariffs": {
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
            readonly "application/json": components["schemas"]["Tariffs"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/multi-user/admin/resources": {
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
            readonly "application/json": components["schemas"]["AdminResourcesResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/multi-user/guardians": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly include_revoked?: boolean;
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
            readonly "application/json": components["schemas"]["ListGuardianRelationshipsResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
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
          readonly "application/json": components["schemas"]["GuardianAuthorizationPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 201: {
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
  readonly "/api/multi-user/guardians/{relationship_id}": {
    readonly delete: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly relationship_id: string;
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
            readonly "application/json": components["schemas"]["RevokeGuardianRelationshipResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/multi-user/learners/{learner_user_id}/credentials/reset": {
    readonly post: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly learner_user_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["GuardianCredentialResetPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ResetLearnerCredentialsResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/multi-user/learners/{learner_user_id}/guardian-report": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly learner_user_id: string;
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
            readonly "application/json": components["schemas"]["GuardianReportResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/multi-user/learners/{learner_user_id}/materials": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly learner_user_id: string;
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
            readonly "application/json": components["schemas"]["GuardianMaterialCatalogResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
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
          readonly learner_user_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["GuardianMaterialsPayload"];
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
  readonly "/api/multi-user/learners/{learner_user_id}/restrictions": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly learner_user_id: string;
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
            readonly "application/json": components["schemas"]["GetGuardianRestrictionsResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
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
          readonly learner_user_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["GuardianRestrictionsPayload"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["PutGuardianRestrictionsResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/multi-user/me/guardianships": {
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
            readonly "application/json": components["schemas"]["ListGuardianRelationshipsResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/multi-user/me/guardianships/{relationship_id}": {
    readonly delete: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly relationship_id: string;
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
            readonly "application/json": components["schemas"]["RevokeGuardianRelationshipResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/multi-user/users": {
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
            readonly "application/json": components["schemas"]["MultiUserListUsersResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/multi-user/users/{user_id}/grants": {
    readonly get: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly user_id: string;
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
            readonly "application/json": components["schemas"]["GetUserGrantsResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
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
          readonly user_id: string;
        };
        readonly cookie?: {
          readonly dt_token?: string | null;
        };
      };
      readonly requestBody: {
        readonly content: {
          readonly "application/json": components["schemas"]["GrantPayload"];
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
  readonly "/api/routing/health": {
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
            readonly "application/json": components["schemas"]["Health"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/routing/policy": {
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
            readonly "application/json": components["schemas"]["PolicyView"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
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
          readonly "application/json": components["schemas"]["PolicyUpdate"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["PolicyView"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/sync/blobs": {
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
          readonly "multipart/form-data": components["schemas"]["Body_upload_sync_blob_api_sync_blobs_post"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["UploadSyncBlobResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/sync/captures": {
    readonly get: {
      readonly parameters: {
        readonly query?: {
          readonly include_deleted?: boolean;
          readonly limit?: number;
          readonly since_lamport?: number | null;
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
            readonly "application/json": components["schemas"]["ListPocketCapturesResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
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
          readonly "application/json": components["schemas"]["PocketCaptureIn"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["CreatePocketCaptureResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/sync/captures/{capture_id}": {
    readonly delete: {
      readonly parameters: {
        readonly query?: never;
        readonly header?: {
          readonly Authorization?: string | null;
        };
        readonly path: {
          readonly capture_id: string;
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
            readonly "application/json": components["schemas"]["DeletePocketCaptureResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/sync/delta": {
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
          readonly "application/json": components["schemas"]["UnifiedDeltaSyncRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["UnifiedDeltaSyncResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/sync/encrypted-pack/export": {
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
          readonly "application/json": components["schemas"]["EncryptedSyncExportRequest"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/octet-stream": string;
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["HTTPValidationError"];
          };
        };
      };
    };
  };
  readonly "/api/sync/encrypted-pack/import": {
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
          readonly "multipart/form-data": components["schemas"]["Body_import_encrypted_sync_pack_api_sync_encrypted_pack_import_post"];
        };
      };
      readonly responses: {
        /** @description Successful Response */
        readonly 200: {
          headers: {
            readonly [name: string]: unknown;
          };
          content: {
            readonly "application/json": components["schemas"]["ImportEncryptedSyncPackResponse"];
          };
        };
        /** @description Validation Error */
        readonly 422: {
          headers: {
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
