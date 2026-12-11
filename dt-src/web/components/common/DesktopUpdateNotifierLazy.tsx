"use client";

import dynamic from "next/dynamic";

const DesktopUpdateNotifier = dynamic(() => import("./DesktopUpdateNotifier"), {
  ssr: false,
});

export default DesktopUpdateNotifier;
