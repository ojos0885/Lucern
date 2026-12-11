import { ApiError, type AppError, type AppErrorScope } from "./errors";
import { handleAuthExpired } from "../auth/auth-expired";
import { scopedUrl } from "@/lib/workspace-scope";

export interface RequestOptions extends RequestInit {
  scope?: AppErrorScope;
  fallbackMessage?: string;
  skipAuthRedirect?: boolean;
  /** Override default request header timeout in ms (0 disables default timeout). */
  timeoutMs?: number;
}

const DEFAULT_API_TIMEOUT_MS = 45_000;
const DEFAULT_UPLOAD_TIMEOUT_MS = 120_000;

let runtimeAuthEnabled = false;

export function apiUrl(path: string): string {
  return scopedUrl(path);
}

export function wsUrl(path: string): string {
  return scopedUrl(path);
}

export function parseAuthEnabled(raw: string | undefined): boolean {
  return /^(1|true|yes|on)$/i.test((raw ?? "").trim());
}

export function setRuntimeAuthEnabled(enabled: boolean): void {
  runtimeAuthEnabled = enabled;
}

export async function apiFetch(
  input: RequestInfo | URL,
  init?: RequestInit & { skipAuthRedirect?: boolean; timeoutMs?: number },
): Promise<Response> {
  const { skipAuthRedirect, timeoutMs, ...fetchInit } = init ?? {};
  const scopedInput = typeof input === "string" ? scopedUrl(input)
    : input instanceof URL ? new URL(scopedUrl(input.toString()))
    : new Request(scopedUrl(input.url), input);

  // Apply a protective header timeout when the caller did not supply its own AbortSignal,
  // clearing the timer immediately once response headers arrive so streams/downloads aren't cut off.
  let timeoutController: AbortController | null = null;
  let timeoutId: ReturnType<typeof setTimeout> | null = null;
  let timedOut = false;
  const effectiveTimeout =
    timeoutMs !== undefined
      ? timeoutMs
      : fetchInit.signal
        ? 0
        : typeof FormData !== "undefined" && fetchInit.body instanceof FormData
          ? DEFAULT_UPLOAD_TIMEOUT_MS
          : DEFAULT_API_TIMEOUT_MS;
  if (effectiveTimeout > 0 && !fetchInit.signal && typeof AbortController !== "undefined") {
    timeoutController = new AbortController();
    fetchInit.signal = timeoutController.signal;
    timeoutId = setTimeout(() => {
      timedOut = true;
      timeoutController?.abort(new DOMException("Request timed out", "TimeoutError"));
    }, effectiveTimeout);
  }

  let response: Response;
  try {
    response = await fetch(scopedInput, { credentials: "include", ...fetchInit });
  } catch (error) {
    if (timedOut) {
      throw new DOMException("Request timed out", "TimeoutError");
    }
    throw error;
  } finally {
    if (timeoutId !== null) clearTimeout(timeoutId);
  }

  if (response.status === 428 && response.headers.get("X-Lucern-Vault") === "required"
      && typeof window !== "undefined") {
    window.dispatchEvent(new Event("lucern:vault-required"));
  }
  return handleResponseAuth(response, skipAuthRedirect);
}

/**
 * Fetch a non-sensitive public or static asset (e.g., `/pyodide/*` or allowlisted CDN
 * manifest) with `credentials: "omit"`, zero workspace query rewriting, and zero auth
 * cookie / redirect coupling.
 */
export async function fetchPublicAsset(
  url: string,
  init?: { method?: "GET" | "HEAD"; signal?: AbortSignal },
): Promise<Response> {
  return fetch(url, {
    method: init?.method ?? "GET",
    credentials: "omit",
    signal: init?.signal,
  });
}

function handleResponseAuth(response: Response, skipAuthRedirect = false): Promise<Response> | Response {
  if (
    response.status === 401 &&
    runtimeAuthEnabled &&
    !skipAuthRedirect &&
    typeof window !== "undefined"
  ) {
    // Raises the "sign in again" toast and hangs this promise forever, so
    // callers behave exactly as they did when this was a hard redirect.
    return handleAuthExpired();
  }

  return response;
}

/** Stream a multipart upload while reporting byte progress to its owner. */
export async function apiUpload(
  url: string, form: FormData, onProgress: (percent: number) => void, signal?: AbortSignal,
): Promise<Response> {
  const response = await new Promise<Response>((resolve, reject) => {
    if (signal?.aborted) { reject(signal.reason); return; }
    const upload = new XMLHttpRequest();
    const abort = () => upload.abort();
    upload.open("POST", scopedUrl(url));
    upload.withCredentials = true;
    upload.timeout = DEFAULT_UPLOAD_TIMEOUT_MS;
    upload.upload.onprogress = event => {
      if (event.lengthComputable && event.total) onProgress(Math.round(100 * event.loaded / event.total));
    };
    upload.upload.onload = () => onProgress(100);
    upload.onload = () => resolve(new Response(upload.responseText || null, { status: upload.status }));
    upload.onerror = () => reject(new TypeError("Upload failed"));
    upload.ontimeout = () => reject(new DOMException("Upload timed out", "TimeoutError"));
    upload.onabort = () => reject(new DOMException("Upload cancelled", "AbortError"));
    upload.onloadend = () => signal?.removeEventListener("abort", abort);
    signal?.addEventListener("abort", abort, { once: true });
    upload.send(form);
  });
  return handleResponseAuth(response);
}

function correlationId(response: Response): string | undefined {
  return (
    response.headers.get("x-correlation-id") ??
    response.headers.get("x-request-id") ??
    undefined
  );
}

function messageFromBody(body: unknown, fallback: string): string {
  if (!body || typeof body !== "object") return fallback;
  const value = body as Record<string, unknown>;
  if (typeof value.message === "string" && value.message.trim())
    return value.message;
  if (typeof value.detail === "string" && value.detail.trim())
    return value.detail;
  if (value.detail && typeof value.detail === "object") {
    const detail = value.detail as Record<string, unknown>;
    if (typeof detail.message === "string" && detail.message.trim())
      return detail.message;
  }
  return fallback;
}

function normalizedHttpError(
  response: Response,
  body: unknown,
  scope: AppErrorScope,
  fallbackMessage?: string,
): AppError {
  const value =
    body && typeof body === "object" ? (body as Record<string, unknown>) : {};
  const detail =
    value.detail && typeof value.detail === "object"
      ? (value.detail as Record<string, unknown>)
      : {};
  let retryable: boolean;
  if (typeof value.retryable === "boolean") {
    retryable = value.retryable;
  } else if (typeof detail.retryable === "boolean") {
    retryable = detail.retryable;
  } else {
    retryable =
      response.status === 408 ||
      response.status === 429 ||
      response.status >= 500;
  }
  return {
    code:
      (typeof value.error_code === "string" && value.error_code) ||
      (typeof detail.error_code === "string" && detail.error_code) ||
      `http_${response.status}`,
    message: messageFromBody(body, fallbackMessage || response.statusText || "Request failed"),
    retryable,
    scope,
    correlationId:
      (typeof value.correlation_id === "string" && value.correlation_id) ||
      correlationId(response),
    status: response.status,
  };
}

async function responseBody(response: Response): Promise<{ body: unknown; parsed: boolean }> {
  const text = await response.text();
  if (!text.trim()) return { body: undefined, parsed: false };
  try {
    return { body: JSON.parse(text) as unknown, parsed: true };
  } catch {
    return { body: text, parsed: false };
  }
}

function isTimeoutError(error: unknown, signal?: AbortSignal | null): boolean {
  if (error instanceof DOMException && error.name === "TimeoutError") return true;
  if (error instanceof Error && error.name === "TimeoutError") return true;
  const reason = signal?.reason;
  if (reason instanceof DOMException && reason.name === "TimeoutError") return true;
  if (reason instanceof Error && reason.name === "TimeoutError") return true;
  if (
    error instanceof DOMException &&
    error.name === "AbortError" &&
    /timed?\s*out/i.test(error.message)
  ) {
    return true;
  }
  return false;
}

function toTransportApiError(
  error: unknown,
  scope: AppErrorScope,
  signal?: AbortSignal | null,
): ApiError {
  if (isTimeoutError(error, signal)) {
    return new ApiError(
      {
        code: "request_timeout",
        message: "Request timed out",
        retryable: true,
        scope,
        status: 408,
      },
      { cause: error },
    );
  }
  const aborted =
    error instanceof DOMException && error.name === "AbortError";
  return new ApiError(
    {
      code: aborted ? "request_aborted" : "network_error",
      message: aborted
        ? "Request was cancelled"
        : "Unable to reach the server",
      retryable: !aborted,
      scope,
    },
    { cause: error },
  );
}

async function performRequest(
  input: RequestInfo | URL,
  options: RequestOptions = {},
): Promise<{ response: Response; body: unknown; parsed: boolean }> {
  const { scope = "network", fallbackMessage, ...init } = options;
  try {
    const response = await apiFetch(input, init);
    const { body, parsed } = await responseBody(response);
    if (!response.ok)
      throw new ApiError(normalizedHttpError(response, body, scope, fallbackMessage));
    return { response, body, parsed };
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw toTransportApiError(error, scope, init.signal);
  }
}

export async function requestJson<T>(
  input: RequestInfo | URL,
  options: RequestOptions = {},
): Promise<T> {
  const { response, body, parsed } = await performRequest(input, options);
  if (!parsed) {
    throw new ApiError({
      code: "invalid_response",
      message: "The server returned an invalid JSON response",
      retryable: true,
      scope: options.scope ?? "network",
      correlationId: correlationId(response),
      status: response.status,
    });
  }
  return body as T;
}

export async function requestVoid(
  input: RequestInfo | URL,
  options: RequestOptions = {},
): Promise<void> {
  await performRequest(input, options);
}

export async function requestBlob(
  input: RequestInfo | URL,
  options: RequestOptions = {},
): Promise<Blob> {
  const { scope = "network", fallbackMessage, ...init } = options;
  try {
    const response = await apiFetch(input, init);
    if (!response.ok) {
      const { body } = await responseBody(response);
      throw new ApiError(normalizedHttpError(response, body, scope, fallbackMessage));
    }
    return await response.blob();
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw toTransportApiError(error, scope, init.signal);
  }
}

/**
 * Parse a response, throwing FastAPI's ``detail`` as the message on failure.
 *
 * The status line alone ("500 Internal Server Error") tells a reader nothing;
 * the backend's own detail is what names the actual problem. Callers wanting
 * structured refusals (an error code, a log tail) parse the body themselves.
 */
export async function asJsonOrThrow(response: Response): Promise<any> {
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try {
      const body = await response.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      /* the body was not JSON; the status line is all we have */
    }
    throw new Error(detail);
  }
  return response.json();
}
