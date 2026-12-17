"use client";

import { lazy, Suspense, useEffect, useState } from "react";
import {
  CUSTOM_LECTURE_OPEN_EVENT,
  isCustomLectureHostActive,
  queuePendingCustomLecture,
  type OpenCustomLectureDetail,
} from "../model/custom-lecture-events";

const LazyCustomLectureTheaterHost = lazy(
  () => import("./CustomLectureTheaterHost"),
);

/**
 * Zero-cost root host shell: does not even download the Custom Lecture /
 * Whiteboard Theater chunk until the learner triggers a walkthrough from
 * chat, mistake review, question bank, or PDF reading.
 */
export default function CustomLectureHostLazy() {
  const [activated, setActivated] = useState(false);

  useEffect(() => {
    const handleEarlyOpen = (event: Event) => {
      if (isCustomLectureHostActive()) return;
      const detail = (event as CustomEvent<OpenCustomLectureDetail>).detail;
      if (detail?.request) {
        queuePendingCustomLecture(detail);
        setActivated(true);
      }
    };
    window.addEventListener(CUSTOM_LECTURE_OPEN_EVENT, handleEarlyOpen);
    return () => {
      window.removeEventListener(CUSTOM_LECTURE_OPEN_EVENT, handleEarlyOpen);
    };
  }, []);

  if (!activated) return null;

  return (
    <Suspense fallback={null}>
      <LazyCustomLectureTheaterHost />
    </Suspense>
  );
}
