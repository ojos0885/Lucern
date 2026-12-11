import { Suspense } from "react";
import RouteLoading from "@/components/common/RouteLoading";
import { VideoLearningHub } from "@/components/watching/VideoLearningHub";

export default function WatchingPage() {
  return (
    <Suspense fallback={<RouteLoading />}>
      <VideoLearningHub />
    </Suspense>
  );
}
