"use client";

import { Suspense } from "react";
import RouteLoading from '@/components/common/RouteLoading';
import KnowledgePage from "@/components/knowledge/KnowledgePage";

export default function Page() {
  return (
    <Suspense
      fallback={
        <RouteLoading />
      }
    >
      <KnowledgePage />
    </Suspense>
  );
}
