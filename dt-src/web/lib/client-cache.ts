import { activeWorkspaceId } from "./workspace-scope";

type CacheEntry<T> = {
  data?: T;
  promise?: Promise<T>;
  expiresAt: number;
};

export const MAX_CLIENT_CACHE_ENTRIES = 256;

const clientCache = new Map<string, CacheEntry<unknown>>();

function touchClientCacheEntry<T>(key: string, entry: CacheEntry<T>): void {
  clientCache.delete(key);
  clientCache.set(key, entry);
}

function setClientCacheEntry<T>(key: string, entry: CacheEntry<T>): void {
  if (clientCache.has(key)) {
    clientCache.delete(key);
  } else {
    while (clientCache.size >= MAX_CLIENT_CACHE_ENTRIES) {
      const oldestKey = clientCache.keys().next().value;
      if (oldestKey === undefined) break;
      clientCache.delete(oldestKey);
    }
  }
  clientCache.set(key, entry);
}

interface CacheOptions {
  ttlMs?: number;
  scope?: string;
  force?: boolean;
}

/** Read the current scope synchronously. A subscribing view can retain expired data during a refresh. */
export function readClientCache<T>(key: string, options: { scope?: string; allowStale?: boolean } = {}): T | undefined {
  if (typeof window === "undefined") return undefined;
  const fullKey = key + ":" + (options.scope ?? "workspace=" + activeWorkspaceId());
  const cached = clientCache.get(fullKey) as CacheEntry<T> | undefined;
  if (!cached || (!options.allowStale && cached.expiresAt <= Date.now())) {
    return undefined;
  }
  touchClientCacheEntry(fullKey, cached);
  return cached.data;
}

export async function withClientCache<T>(
  key: string,
  loader: () => Promise<T>,
  options: CacheOptions = {},
): Promise<T> {
  const { ttlMs = 30_000, force = false } = options;

  if (typeof window === "undefined") {
    return loader();
  }

  const now = Date.now();
  const fullKey = key + ":" + (options.scope ?? "workspace=" + activeWorkspaceId());
  const cached = clientCache.get(fullKey) as CacheEntry<T> | undefined;
  if (!force && cached) {
    if (cached.data !== undefined && cached.expiresAt > now) {
      touchClientCacheEntry(fullKey, cached);
      return cached.data;
    }
    if (cached.promise) {
      touchClientCacheEntry(fullKey, cached);
      return cached.promise;
    }
  }

  const promise = loader()
    .then(value => {
      // Invalidated or superseded requests must not repopulate stale data.
      if (clientCache.get(fullKey)?.promise === promise) {
        setClientCacheEntry(fullKey, {
          data: value,
          expiresAt: Date.now() + ttlMs,
        });
      }
      return value;
    })
    .catch(error => {
      if (clientCache.get(fullKey)?.promise === promise) clientCache.delete(fullKey);
      throw error;
    });

  setClientCacheEntry(fullKey, {
    data: cached?.data,
    promise,
    expiresAt: now + ttlMs,
  });

  return promise;
}

export function invalidateClientCache(prefix: string): void {
  if (!prefix) {
    clientCache.clear();
    return;
  }
  const matchPrefix = prefix.endsWith(":") ? prefix : `${prefix}:`;
  for (const key of clientCache.keys()) {
    if (key === prefix || key.startsWith(matchPrefix)) {
      clientCache.delete(key);
    }
  }
}

export function invalidateClientCacheEntry(
  key: string,
  options: { scope?: string } = {},
): void {
  const fullKey = `${key}:${options.scope ?? `workspace=${activeWorkspaceId()}`}`;
  clientCache.delete(fullKey);
}

export function clearClientCache(): void {
  clientCache.clear();
}

export function getClientCacheSize(): number {
  return clientCache.size;
}
