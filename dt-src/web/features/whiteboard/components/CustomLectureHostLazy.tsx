"use client";

import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  CUSTOM_LECTURE_OPEN_EVENT,
  consumePendingCustomLecture,
  setCustomLectureHostActive,
  type OpenCustomLectureDetail,
} from "../model/custom-lecture-events";

const LazyCustomLectureTheaterHost = lazy(
  () => import("./CustomLectureTheaterHost"),
);

/** Keep the request above Suspense. The theater may suspend and retry its
 * initial render, so a render must never drain the pending click. */
export default function CustomLectureHostLazy() {
  const { t } = useTranslation();
  const [detail, setDetail] = useState<OpenCustomLectureDetail | null>(null);
  const [open, setOpen] = useState(false);
  const close = useCallback(() => setOpen(false), []);

  useEffect(() => {
    const show = (next: OpenCustomLectureDetail | null) => {
      if (!next?.request) return;
      setDetail({ ...next });
      setOpen(true);
    };
    const onOpen = (event: Event) => show((event as CustomEvent<OpenCustomLectureDetail>).detail);
    window.addEventListener(CUSTOM_LECTURE_OPEN_EVENT, onOpen);
    setCustomLectureHostActive(true);
    show(consumePendingCustomLecture());
    return () => {
      window.removeEventListener(CUSTOM_LECTURE_OPEN_EVENT, onOpen);
      setCustomLectureHostActive(false);
    };
  }, []);

  if (!detail) return null;
  return (
    <Suspense fallback={
      <div role="status" className="fixed inset-x-0 top-16 z-popover mx-auto w-fit rounded-lg border border-border bg-card px-4 py-2 text-sm text-foreground shadow-sm">
        {t("whiteboard.customLecture.loading")}
      </div>
    }>
      <LazyCustomLectureTheaterHost detail={detail} open={open} onClose={close} />
    </Suspense>
  );
}
