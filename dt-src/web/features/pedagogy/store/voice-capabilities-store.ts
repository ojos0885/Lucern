import type { VoiceCapabilitiesResponse } from "../model/types";
import { fetchVoiceCapabilities } from "../transport/voice-structurer-api";

const VOICE_CAPABILITIES_TTL_MS = 60_000;

let cachedCapabilities: VoiceCapabilitiesResponse | null = null;
let cachedAtMs = 0;
let inFlightRequest: Promise<VoiceCapabilitiesResponse | null> | null = null;
let cacheGeneration = 0;

export function getCachedVoiceCapabilities(): VoiceCapabilitiesResponse | null {
  if (!cachedCapabilities) return null;
  if (Date.now() - cachedAtMs >= VOICE_CAPABILITIES_TTL_MS) {
    return null;
  }
  return cachedCapabilities;
}

export function getStaleVoiceCapabilities(): VoiceCapabilitiesResponse | null {
  return cachedCapabilities;
}

export function invalidateVoiceCapabilities(): void {
  cacheGeneration += 1;
  cachedCapabilities = null;
  cachedAtMs = 0;
  inFlightRequest = null;
}

export function prewarmVoiceCapabilities(
  force = false,
): Promise<VoiceCapabilitiesResponse | null> {
  if (!force) {
    const fresh = getCachedVoiceCapabilities();
    if (fresh) {
      return Promise.resolve(fresh);
    }
    if (inFlightRequest) {
      return inFlightRequest;
    }
  }

  const requestGen = cacheGeneration;
  const request = fetchVoiceCapabilities()
    .then((caps) => {
      if (requestGen === cacheGeneration) {
        cachedCapabilities = caps;
        cachedAtMs = Date.now();
      }
      return caps;
    })
    .catch(() => {
      return null;
    })
    .finally(() => {
      if (inFlightRequest === request) {
        inFlightRequest = null;
      }
    });

  inFlightRequest = request;
  return request;
}
