"use client";

import { WebDavSettings } from "./mobile-sync/WebDavSettings";

export function MobileSyncAndRemindersSection() {
  return (
    <div data-testid="mobile-sync-reminders-section" className="space-y-6">
      <WebDavSettings />
    </div>
  );
}
