"use client";

import dynamic from "next/dynamic";
import type { ReactNode } from "react";

import QuietLoading from "@/components/common/QuietLoading";
import type { Capability } from "@/lib/capability-routes";
import { useCapabilityAccess } from "./CapabilityAccessContext";

const LockedFeatureNotice = dynamic(() => import("./LockedFeatureNotice"), {
  loading: () => <QuietLoading fill />,
});

export function RequireCapability({
  capability,
  children,
}: {
  capability: Capability | null;
  children: ReactNode;
}) {
  const { has } = useCapabilityAccess();
  if (capability && !has(capability)) {
    return <LockedFeatureNotice capability={capability} />;
  }
  return <>{children}</>;
}
