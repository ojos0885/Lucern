"use client";

import { Suspense } from "react";
import BackgroundTaskMonitor from "@/components/common/BackgroundTaskMonitor";
import NavigationHistoryTracker from "@/components/layout/NavigationHistoryTracker";
import SettingsReturnTracker from "@/components/settings/SettingsReturnTracker";

export default function RootEffects() {
  return (
    <>
      <SettingsReturnTracker />
      <NavigationHistoryTracker />
      <Suspense fallback={null}>
        <BackgroundTaskMonitor />
      </Suspense>
    </>
  );
}
