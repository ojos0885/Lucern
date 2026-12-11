import "@testing-library/jest-dom/vitest";
import React from "react";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import enApp from "@/locales/en/app.json";

// Next's real `next/dynamic` defers dynamic imports until mount and wraps them in
// React.Suspense, causing 1s cold-transform timeouts and React 19 out-of-act
// warnings under jsdom. Eagerly kicking off the real loader at module import
// time renders the exact production component synchronously once resolved while
// cleanly cancelling late resolutions on unmount.
const pendingDynamicLoaders = vi.hoisted(() => new Set<Promise<unknown>>());

vi.mock("next/dynamic", () => {
  type LoaderResult =
    | React.ComponentType<Record<string, unknown>>
    | { default: React.ComponentType<Record<string, unknown>> };
  type DynamicOptions = {
    loading?: () => React.ReactNode;
    ssr?: boolean;
  };
  const isComponent = (
    value: unknown,
  ): value is React.ComponentType<Record<string, unknown>> =>
    typeof value === "function" ||
    (typeof value === "object" && value !== null && "$$typeof" in value);
  const unwrap = (
    mod: LoaderResult | null | undefined,
  ): React.ComponentType<Record<string, unknown>> | null => {
    if (!mod) return null;
    if (isComponent(mod)) return mod;
    if (typeof mod === "object" && "default" in mod && isComponent(mod.default)) {
      return mod.default;
    }
    return null;
  };
  return {
    default: (loader: () => Promise<LoaderResult>, options?: DynamicOptions) => {
      let Resolved: React.ComponentType<Record<string, unknown>> | null = null;
      const pending = Promise.resolve()
        .then(() => loader())
        .then((mod) => {
          Resolved = unwrap(mod);
          return Resolved;
        })
        .catch(() => null);
      pendingDynamicLoaders.add(pending);

      const DynamicWrapper = (props: Record<string, unknown>) => {
        const [Comp, setComp] = React.useState<React.ComponentType<Record<string, unknown>> | null>(
          () => Resolved,
        );
        React.useEffect(() => {
          if (Comp) return;
          let active = true;
          void pending.then((loaded) => {
            if (active && loaded) setComp(() => loaded);
          });
          return () => {
            active = false;
          };
        }, [Comp]);
        if (Comp) return React.createElement(Comp, props);
        return options?.loading ? React.createElement(options.loading) : null;
      };
      DynamicWrapper.displayName = "VitestDynamic";
      return DynamicWrapper;
    },
  };
});

// Preload English catalog synchronously in test environment so unit specs calling
// initI18n("en") without awaiting ensureLanguage keep exact text assertions.
const testI18n = initI18n("en");
if (!testI18n.hasResourceBundle("en", "app")) {
  testI18n.addResourceBundle("en", "app", enApp, true, true);
}

// Next's client router throws `invariant expected app router to be mounted`
// when a component calls it outside an App Router tree. Specs mount leaves of
// the product (the chat home, the reader header, mastery cards) without one, so
// they get a router whose navigation is simply recorded. A spec that asserts
// navigation mocks this module itself and keeps its own spy.
const routerStub = {
  push: vi.fn(),
  replace: vi.fn(),
  back: vi.fn(),
  forward: vi.fn(),
  prefetch: vi.fn(),
  refresh: vi.fn(),
};

vi.mock("next/navigation", async (importOriginal) => {
  const actual = await importOriginal<typeof import("next/navigation")>();
  return {
    ...actual,
    useRouter: () => routerStub,
    usePathname: () => "/",
    useParams: () => ({}),
  };
});

// jsdom has no layout/ResizeObserver implementation. Geometry-specific tests
// replace this with a controlled observer; unrelated component tests need only
// the browser API shape so mounting the shared scroll hook remains possible.
if (typeof globalThis.ResizeObserver === "undefined") {
  globalThis.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
}

Object.defineProperty(globalThis, "IS_REACT_ACT_ENVIRONMENT", {
  configurable: true,
  value: true,
  writable: true,
});

class MemoryStorage implements Storage {
  private values = new Map<string, string>();

  get length(): number {
    return this.values.size;
  }

  clear(): void {
    this.values.clear();
  }

  getItem(key: string): string | null {
    return this.values.get(key) ?? null;
  }

  key(index: number): string | null {
    return [...this.values.keys()][index] ?? null;
  }

  removeItem(key: string): void {
    this.values.delete(key);
  }

  setItem(key: string, value: string): void {
    this.values.set(key, String(value));
  }
}

// Node 25 exposes an incomplete experimental localStorage object unless a
// backing file is configured. Install deterministic in-memory storage so the
// rendered harness behaves the same on supported CI Node 22 and local Node.
Object.defineProperty(globalThis, "localStorage", {
  configurable: true,
  value: new MemoryStorage(),
});
Object.defineProperty(globalThis, "sessionStorage", {
  configurable: true,
  value: new MemoryStorage(),
});

// jsdom deliberately ships no `fetch`. Node exposes its own global fetch
// (undici), but that implementation has no document base URL, so any relative
// request a browser would resolve — `/api/...` — fails with
// `TypeError: Failed to parse URL from /api/...`. Specs mount real product
// surfaces whose data layer builds relative URLs, so the environment restores
// the browser contract here: resolve a relative input against the jsdom
// document and hand the absolute URL to whatever fetch is installed at call
// time. A spec that stubs fetch itself replaces this wrapper wholesale, so it
// still sees the exact arguments it installed the stub for.
if (typeof globalThis.fetch === "function") {
  const platformFetch = globalThis.fetch;
  const withBase = (input: RequestInfo | URL): RequestInfo | URL =>
    typeof input === "string" && !/^[a-z][a-z\d+.-]*:/i.test(input)
      ? new URL(input, window.location.href).href
      : input;
  Object.defineProperty(globalThis, "fetch", {
    configurable: true,
    writable: true,
    value: (input: RequestInfo | URL, init?: RequestInit) =>
      platformFetch(withBase(input), init),
  });
}

Object.defineProperty(window, "matchMedia", {
  configurable: true,
  value: vi.fn((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(() => false),
  })),
});

// jsdom intentionally leaves canvas rendering unimplemented and logs an error
// every time a component probes for a 2D context. Tests that need drawing
// provide their own mock; the shared default keeps unrelated render tests quiet.
Object.defineProperty(HTMLCanvasElement.prototype, "getContext", {
  configurable: true,
  value: vi.fn(() => null),
});

const originalConsoleError = console.error;
const actWarning =
  /(?:not wrapped in act|testing environment is not configured to support act)/i;

beforeEach(async () => {
  if (pendingDynamicLoaders.size > 0) {
    await Promise.allSettled([...pendingDynamicLoaders]);
  }
  vi.spyOn(console, "error").mockImplementation((...args: unknown[]) => {
    const message = args.map(String).join(" ");
    if (actWarning.test(message)) {
      throw new Error(`Unexpected React act warning: ${message}`);
    }
    originalConsoleError(...args);
  });
});

afterEach(() => {
  cleanup();
  localStorage.clear();
  sessionStorage.clear();
  vi.restoreAllMocks();
});
