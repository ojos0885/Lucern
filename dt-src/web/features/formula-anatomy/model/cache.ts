import { browserStorage } from "@/shared/storage";
import type { FormulaAnatomyResponse } from "../transport/formula-anatomy-client";
import { normalizeClientLatex } from "./formula-detect";

const STORAGE_KEY = "lucern:formula-anatomy-cache:v1";
const LAST_SIG_INDEX_KEY = "lucern:formula-anatomy-sig-index:v1";
const MAX_CACHE_ENTRIES = 60;
const TTL_MS = 7 * 24 * 60 * 60 * 1000;
const IDB_NAME = "lucern-formula-anatomy-db";
const IDB_STORE = "cards";

interface CachedFormulaRecord {
  schema: 2;
  key: string;
  storedAt: number;
  response: FormulaAnatomyResponse;
}

const memoryLru = new Map<string, CachedFormulaRecord>();
const lastSigByFormula = new Map<string, string>();

const TRANSIENT_DEGRADED_REASONS = new Set([
  "rate_limited_fallback",
  "llm_timeout_fallback",
  "llm_error_fallback",
  "llm_parse_fallback",
  "network_fallback",
]);

export function buildFormulaCacheKey(
  normalizedLatex: string,
  domainSignature: string,
  locale: "zh" | "en",
  materialId = "",
  currentPage = 0,
  workspaceId = "",
): string {
  const norm = normalizeClientLatex(normalizedLatex);
  return `${locale}::${domainSignature || "default"}::${workspaceId || ""}::${materialId || ""}::${currentPage || 0}::${norm}`;
}

function buildLookupIndexKey(
  normalizedLatex: string,
  locale: "zh" | "en",
  explicitPureMath: boolean,
  materialId?: string,
  currentPage?: number,
  workspaceId?: string,
): string {
  return `${locale}::${explicitPureMath ? "pure" : "auto"}::${workspaceId || ""}::${materialId || ""}::${currentPage || 0}::${normalizeClientLatex(normalizedLatex)}`;
}

function hydrateFromLocalStorage(): void {
  if (memoryLru.size > 0) return;
  try {
    const raw = browserStorage.readRaw("local", STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as CachedFormulaRecord[];
      if (Array.isArray(parsed)) {
        const now = Date.now();
        for (const item of parsed) {
          if (
            item &&
            item.schema === 2 &&
            typeof item.key === "string" &&
            typeof item.storedAt === "number" &&
            now - item.storedAt <= TTL_MS &&
            item.response &&
            typeof item.response.normalized_latex === "string"
          ) {
            memoryLru.set(item.key, item);
          }
        }
      }
    }
    const rawIdx = browserStorage.readRaw("local", LAST_SIG_INDEX_KEY);
    if (rawIdx) {
      const parsedIdx = JSON.parse(rawIdx) as Record<string, string>;
      if (parsedIdx && typeof parsedIdx === "object") {
        for (const [k, v] of Object.entries(parsedIdx)) {
          if (typeof v === "string") lastSigByFormula.set(k, v);
        }
      }
    }
  } catch {
    // Private browsing or corrupt storage must never block card opening.
  }
}

function persistToLocalStorage(): void {
  try {
    const entries = Array.from(memoryLru.values()).slice(-MAX_CACHE_ENTRIES);
    browserStorage.writeRaw("local", STORAGE_KEY, JSON.stringify(entries));
    const idxEntries = Array.from(lastSigByFormula.entries()).slice(-MAX_CACHE_ENTRIES * 2);
    browserStorage.writeRaw("local", LAST_SIG_INDEX_KEY, JSON.stringify(Object.fromEntries(idxEntries)));
  } catch {
    // Storage quota errors are non-fatal; in-memory LRU remains active.
  }
}

function mirrorToIndexedDb(record: CachedFormulaRecord): void {
  if (typeof indexedDB === "undefined") return;
  try {
    const req = indexedDB.open(IDB_NAME, 1);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(IDB_STORE)) {
        db.createObjectStore(IDB_STORE, { keyPath: "key" });
      }
    };
    req.onsuccess = () => {
      try {
        const db = req.result;
        const tx = db.transaction(IDB_STORE, "readwrite");
        tx.objectStore(IDB_STORE).put(record);
        tx.oncomplete = () => db.close();
        tx.onerror = () => db.close();
      } catch {
        // Ignore IDB transaction errors
      }
    };
  } catch {
    // Ignore IDB unavailability (jsdom / private mode)
  }
}

/**
 * Synchronous < 5ms cache read by explicit `(normalized_latex, domain_signature, locale)`
 * or by `(normalized_latex, locale, explicitPureMath, materialId)` via last-seen signature index.
 */
export function readCachedFormulaAnatomy(params: {
  latex: string;
  locale: "zh" | "en";
  domainSignature?: string;
  explicitPureMath?: boolean;
  materialId?: string;
  currentPage?: number;
  workspaceId?: string;
}): FormulaAnatomyResponse | null {
  hydrateFromLocalStorage();
  const norm = normalizeClientLatex(params.latex);
  if (!norm) return null;

  let targetKey: string | null = null;
  const matId = params.materialId || "";
  const page = Number(params.currentPage || 0);
  const wsId = params.workspaceId || "";
  if (params.domainSignature) {
    targetKey = buildFormulaCacheKey(norm, params.domainSignature, params.locale, matId, page, wsId);
  } else {
    const idxKey = buildLookupIndexKey(
      norm,
      params.locale,
      Boolean(params.explicitPureMath),
      matId,
      page,
      wsId,
    );
    const sig = lastSigByFormula.get(idxKey);
    if (sig) {
      targetKey = buildFormulaCacheKey(norm, sig, params.locale, matId, page, wsId);
    }
  }
  if (!targetKey) return null;

  const hit = memoryLru.get(targetKey);
  if (!hit) return null;
  if (Date.now() - hit.storedAt > TTL_MS) {
    memoryLru.delete(targetKey);
    persistToLocalStorage();
    return null;
  }
  // Refresh LRU recency
  memoryLru.delete(targetKey);
  memoryLru.set(targetKey, hit);
  return hit.response;
}

export function readCachedFormulaAnatomyTimed(params: {
  latex: string;
  locale: "zh" | "en";
  domainSignature?: string;
  explicitPureMath?: boolean;
  materialId?: string;
  currentPage?: number;
  workspaceId?: string;
}): { response: FormulaAnatomyResponse; elapsedMs: number } | null {
  const t0 = typeof performance !== "undefined" ? performance.now() : Date.now();
  const response = readCachedFormulaAnatomy(params);
  if (!response) return null;
  const elapsedMs = Math.max(
    0.1,
    Number(
      (
        (typeof performance !== "undefined" ? performance.now() : Date.now()) -
        t0
      ).toFixed(1),
    ),
  );
  return { response, elapsedMs };
}

export function writeCachedFormulaAnatomy(
  response: FormulaAnatomyResponse,
  options?: {
    explicitPureMath?: boolean;
    materialId?: string;
    currentPage?: number;
    workspaceId?: string;
  },
): void {
  if (
    response.verification.status === "degraded" ||
    TRANSIENT_DEGRADED_REASONS.has(response.degraded_reason || "")
  ) {
    return;
  }
  hydrateFromLocalStorage();
  const norm = normalizeClientLatex(response.normalized_latex);
  if (!norm) return;
  const matId = options?.materialId || "";
  const page = Number(options?.currentPage || 0);
  const wsId = options?.workspaceId || "";
  const key = buildFormulaCacheKey(norm, response.domain_signature, response.locale, matId, page, wsId);
  const record: CachedFormulaRecord = {
    schema: 2,
    key,
    storedAt: Date.now(),
    response,
  };
  memoryLru.delete(key);
  memoryLru.set(key, record);
  while (memoryLru.size > MAX_CACHE_ENTRIES) {
    const oldest = memoryLru.keys().next().value;
    if (oldest !== undefined) memoryLru.delete(oldest);
    else break;
  }
  const idxKey = buildLookupIndexKey(
    norm,
    response.locale,
    Boolean(options?.explicitPureMath),
    matId,
    page,
    wsId,
  );
  lastSigByFormula.set(idxKey, response.domain_signature);
  persistToLocalStorage();
  mirrorToIndexedDb(record);
}

export function clearFormulaAnatomyCache(): void {
  memoryLru.clear();
  lastSigByFormula.clear();
  try {
    browserStorage.removeRaw("local", STORAGE_KEY);
    browserStorage.removeRaw("local", LAST_SIG_INDEX_KEY);
  } catch {
    // Non-fatal
  }
  if (typeof indexedDB !== "undefined") {
    try {
      const req = indexedDB.open(IDB_NAME, 1);
      req.onsuccess = () => {
        try {
          const db = req.result;
          if (db.objectStoreNames.contains(IDB_STORE)) {
            const tx = db.transaction(IDB_STORE, "readwrite");
            tx.objectStore(IDB_STORE).clear();
            tx.oncomplete = () => db.close();
            tx.onerror = () => db.close();
          } else {
            db.close();
          }
        } catch {
          // Ignore IDB clear errors
        }
      };
    } catch {
      // Non-fatal
    }
  }
}
