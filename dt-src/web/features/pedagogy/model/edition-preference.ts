import {
  readPrincipalLocal,
  removePrincipalLocal,
  writePrincipalLocal,
} from "@/lib/principal-storage";

const PATH_KEY_PREFIX = "dt.mastery.edition.path";
const SUBJECT_KEY_PREFIX = "dt.mastery.edition.subject";
const SAFE_EDITION_SLUG_RE = /^[a-z0-9_]{1,64}$/;
const SAFE_SCOPE_ID_RE = /^[A-Za-z0-9_.-]{1,128}$/;

export function sanitizeEditionSlug(value: string | null | undefined): string {
  const cleaned = String(value ?? "").trim().toLowerCase();
  if (!cleaned || cleaned === "default") return "";
  return SAFE_EDITION_SLUG_RE.test(cleaned) ? cleaned : "";
}

function sanitizeScopeId(value: string | null | undefined): string {
  const cleaned = String(value ?? "").trim();
  return SAFE_SCOPE_ID_RE.test(cleaned) ? cleaned : "";
}

function pathStorageKey(pathId: string): string | null {
  const safePath = sanitizeScopeId(pathId);
  return safePath ? `${PATH_KEY_PREFIX}.${safePath}` : null;
}

function subjectStorageKey(subjectId: string): string | null {
  const safeSubject = sanitizeEditionSlug(subjectId);
  return safeSubject ? `${SUBJECT_KEY_PREFIX}.${safeSubject}` : null;
}

/**
 * Read the persisted textbook edition slug for a Mastery Path (falling back
 * to the learner's last chosen edition for the same STEM subject).
 */
export function readTextbookEditionPreference(options: {
  pathId?: string;
  subjectId?: string;
}): string {
  const pKey = options.pathId ? pathStorageKey(options.pathId) : null;
  if (pKey) {
    const stored = sanitizeEditionSlug(readPrincipalLocal(pKey));
    if (stored) return stored;
  }
  const sKey = options.subjectId ? subjectStorageKey(options.subjectId) : null;
  if (sKey) {
    const stored = sanitizeEditionSlug(readPrincipalLocal(sKey));
    if (stored) return stored;
  }
  return "";
}

/**
 * Persist the learner's textbook edition choice under the active principal and
 * workspace. Passing an empty string clears the per-path override.
 */
export function writeTextbookEditionPreference(options: {
  pathId?: string;
  subjectId?: string;
  editionId: string;
}): void {
  const safeEdition = sanitizeEditionSlug(options.editionId);
  const pKey = options.pathId ? pathStorageKey(options.pathId) : null;
  const sKey = options.subjectId ? subjectStorageKey(options.subjectId) : null;

  if (!safeEdition) {
    if (pKey) removePrincipalLocal(pKey);
    return;
  }
  if (pKey) writePrincipalLocal(pKey, safeEdition);
  if (sKey) writePrincipalLocal(sKey, safeEdition);
}
