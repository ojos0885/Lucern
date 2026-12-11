"use client";

import dynamic from "next/dynamic";

const PracticeReminderRuntimeLazy = dynamic(
  () => import("./PracticeReminderRuntime"),
  { ssr: false },
);

export default PracticeReminderRuntimeLazy;
