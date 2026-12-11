"use client";

import { Suspense, useEffect } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import RouteLoading from "@/components/common/RouteLoading";

import { isDesktopRuntime } from "@/lib/runtime-surface-policy";

function VideoBrowserRedirect() {
  const router = useRouter();
  const params = useSearchParams();

  useEffect(() => {
    const next = new URLSearchParams(params.toString());
    if (isDesktopRuntime() || window.learningBrowser) next.set("tab", "browser");
    else if (next.get("tab") === "browser") next.delete("tab");
    const query = next.toString();
    router.replace(query ? `/learning/watching?${query}` : "/learning/watching");
  }, [params, router]);

  return <RouteLoading />;
}

export default function Page() {
  return (
    <Suspense fallback={<RouteLoading />}>
      <VideoBrowserRedirect />
    </Suspense>
  );
}
