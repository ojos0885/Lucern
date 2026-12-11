/**
 * One-slot bridges between "something outside chat wants the last turn retried"
 * (a toast action, an auth-resume prompt) and the chat UI that owns the retry
 * handlers. `lib/` cannot import `features/`, so the dependency points this
 * way: the workspace/composer registers handlers on mount, everyone else asks.
 *
 * There are two answers to "send that again", because a 401 can land in two
 * different states:
 *
 * 1. A turn was attempted and parked with its `client_submission_id` — the
 *    workspace resends that submission (server de-dupes by id).
 * 2. Nothing was attempted yet; the learner had typed into the composer when
 *    the session expired. Then "resend" means "send what is in the box".
 *
 * Both return false when there is nothing to do, so the caller can fall back to
 * navigation instead of pretending the click worked.
 */

export type ChatRetryHandler = () => boolean;
/** Sends the composer's current text. */
export type ChatDraftSender = () => boolean;
/** Presence only — lets a toast decide whether to offer the action at all. */
export type ChatDraftProbe = () => boolean;

let handler: ChatRetryHandler | null = null;
let retryProbe: ChatDraftProbe | null = null;
let draftSender: ChatDraftSender | null = null;
let draftProbe: ChatDraftProbe | null = null;

export function registerChatRetry(
  next: ChatRetryHandler,
  canRetry?: ChatDraftProbe,
): () => void {
  handler = next;
  retryProbe = canRetry ?? null;
  return () => {
    if (handler === next) handler = null;
    if (retryProbe === canRetry) retryProbe = null;
  };
}

export function hasChatRetry(): boolean {
  return handler !== null;
}

/**
 * Whether a retry would actually do something right now. Older registrations
 * pass no probe, so the answer degrades to "a handler exists" rather than to a
 * false negative.
 */
export function canChatRetry(): boolean {
  if (!handler) return false;
  if (!retryProbe) return true;
  try {
    return retryProbe();
  } catch {
    return false;
  }
}

/** Ask the chat workspace to resend. False = no handler or nothing to retry. */
export function requestChatRetry(): boolean {
  if (!handler) return false;
  try {
    return handler();
  } catch {
    return false;
  }
}

/**
 * Registered by the composer. `send` submits the current text (and clears the
 * box the way pressing Enter would); `canSend` only answers whether there is
 * text right now, so a toast never offers a button that cannot do anything.
 */
export function registerChatDraftSender(
  send: ChatDraftSender,
  canSend: ChatDraftProbe,
): () => void {
  draftSender = send;
  draftProbe = canSend;
  return () => {
    if (draftSender === send) draftSender = null;
    if (draftProbe === canSend) draftProbe = null;
  };
}

export function canChatResendDraft(): boolean {
  if (!draftProbe) return false;
  try {
    return draftProbe();
  } catch {
    return false;
  }
}

/** Send whatever is in the composer. False = no composer, or it was empty. */
export function requestChatDraftResend(): boolean {
  if (!draftSender) return false;
  try {
    return draftSender();
  } catch {
    return false;
  }
}
