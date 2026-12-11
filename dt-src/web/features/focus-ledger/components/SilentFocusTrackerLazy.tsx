"use client";

import dynamic from "next/dynamic";

const SilentFocusTrackerLazy = dynamic(
  () => import("./SilentFocusTracker"),
  { ssr: false },
);

export default SilentFocusTrackerLazy;
