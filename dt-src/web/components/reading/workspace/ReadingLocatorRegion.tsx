"use client";

import {
  useMemo,
  useSyncExternalStore,
  type ComponentProps,
  type ReactNode,
} from "react";
import { ReadingActionsProvider } from "@/components/reading/ReadingActionsProvider";
import type { MaterialDetail } from "@/lib/reading-api";
import type { ReadingLocatorStore } from "./reading-locator";
import {
  chapterPageRangeFromOutline,
  resolveSectionPageRange,
  type SearchScopeRange,
} from "@/lib/search-scope";
import { useSectionHeaderSpan } from "./useSectionHeaderSpan";

function useLocator(store: ReadingLocatorStore) {
  return useSyncExternalStore(store.subscribe, store.get, store.get);
}

export function LocatedReadingActions({ store, ...props }:
  Omit<ComponentProps<typeof ReadingActionsProvider>, "locator" | "locatorStore"> & { store: ReadingLocatorStore }) {
  return <ReadingActionsProvider {...props} locatorStore={store} />;
}

export function ReadingLocatorRegion({ store, children }: {
  store: ReadingLocatorStore;
  children: (locator: number) => ReactNode;
}) {
  return children(useLocator(store));
}

// Read a restored page immediately when the subscription starts. Only later
// scroll changes should defer chapter lookups and composer updates.
function createSettledLocator(store: ReadingLocatorStore) {
  let page = store.get();
  const get = () => page;
  const subscribe = (notify: () => void) => {
    let timer: number | undefined;
    const sync = () => {
      const next = store.get();
      if (page === next) return;
      page = next;
      notify();
    };
    const unsubscribe = store.subscribe(() => {
      window.clearTimeout(timer);
      timer = window.setTimeout(sync, 300);
    });
    sync();
    return () => {
      window.clearTimeout(timer);
      unsubscribe();
    };
  };
  return { get, subscribe };

}

export function ReadingRangeRegion({ store, material, children }: {
  store: ReadingLocatorStore;
  material: MaterialDetail | null;
  children: (locator: number, range: SearchScopeRange | null) => ReactNode;
}) {
  const settled = useMemo(() => createSettledLocator(store), [store]);
  const debouncedLocator = useSyncExternalStore(settled.subscribe, settled.get, settled.get);
  const headerSpan = useSectionHeaderSpan(material, debouncedLocator);

  // The pages "this section" means for the retrieval-scope chip: a chapter the
  // reader tapped into (its publisher-defined span), else the outline entry
  // around the reader's viewport, else the running-header span, else the single
  // page in view. Only PDF units address pages, so anything else stays
  // unresolved and the turn asks.
  const chapterRange = useMemo<SearchScopeRange | null>(() => {
    if (!material || material.unit !== "page") return null;
    return chapterPageRangeFromOutline(
      material.outline ?? [],
      debouncedLocator,
      material.unit_count ?? 0,
    );
  }, [material, debouncedLocator]);
  const scopePageRange = useMemo<SearchScopeRange | null>(() => {
    if (!material || material.unit !== "page") return null;
    return resolveSectionPageRange({
      outline: material.outline ?? [],
      locator: debouncedLocator,
      unitCount: material.unit_count ?? 0,
      headerRange: headerSpan,
      chapterRange,
    });
  }, [material, debouncedLocator, headerSpan, chapterRange]);

  return children(debouncedLocator, scopePageRange);
}
