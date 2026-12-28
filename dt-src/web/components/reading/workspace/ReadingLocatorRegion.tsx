"use client";

import {
  useEffect,
  useMemo,
  useState,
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

export function ReadingRangeRegion({ store, material, children }: {
  store: ReadingLocatorStore;
  material: MaterialDetail | null;
  children: (locator: number, range: SearchScopeRange | null) => ReactNode;
}) {
  const [prevStore, setPrevStore] = useState(store);
  const [debouncedLocator, setDebouncedLocator] = useState(() => store.get());

  if (prevStore !== store) {
    setPrevStore(store);
    setDebouncedLocator(store.get());
  }

  useEffect(() => {
    let timer: number | null = null;
    const unsubscribe = store.subscribe(() => {
      if (timer !== null) {
        window.clearTimeout(timer);
      }
      timer = window.setTimeout(() => {
        timer = null;
        setDebouncedLocator(store.get());
      }, 300);
    });
    // Restore can land in a sibling's layout effect before the subscription.
    // Keep later section lookup and composer updates debounced.
    setDebouncedLocator(store.get());
    return () => {
      if (timer !== null) {
        window.clearTimeout(timer);
      }
      unsubscribe();
    };
  }, [store]);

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
